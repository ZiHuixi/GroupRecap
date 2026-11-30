"""Durable ownership and input pins, including two local app instances."""
import json
import time

from app.corpus import Corpus
from app.corpus.store import corpus_id, corpus_path
from app.infra.analysis_worker import AnalysisSupervisor
from app.infra.db import Database
from app.infra.jobs import Job, JobRegistry
from app.infra.paths import init
from app.napcat.runtime import atomic_json
from tests.test_corpus import raw


def setup_store(tmp_path):
    paths = init(override=str(tmp_path/'data'))
    db = Database(paths.db)
    db.initialize()
    with Corpus(corpus_path(paths.root/'napcat',corpus_id('123','456')),account='123',group='456') as corpus:
        corpus.ingest([raw()])
        corpus.project()
        dataset = corpus.freeze(0,2**53)
    return paths,db,dataset


def test_live_queued_owner_survives_second_app_and_remote_cancel_releases_pin(tmp_path):
    paths,db,dataset = setup_store(tmp_path)
    first = AnalysisSupervisor(paths,db,JobRegistry())
    second = None
    first.semaphore.acquire()
    try:
        job = first.submit(dict(operation='native',analysisId='queued',dataset=dataset.as_dict(),settings={},privacy={'mode':'private'}))
        descriptor = json.loads((paths.root/'jobs/queued.request.json').read_text(encoding='utf-8'))
        assert descriptor['execution'] == {'maxWorkers':2,'maxMemoryGiB':3}
        db.set_setting('analysis_execution',{'maxWorkers':4,'maxMemoryGiB':6})
        assert json.loads((paths.root/'jobs/queued.request.json').read_text(encoding='utf-8'))['execution'] == {'maxWorkers':2,'maxMemoryGiB':3}
        with Corpus(corpus_path(paths.root/'napcat',dataset.corpus_id),readonly=True) as corpus:
            assert corpus.db.execute('SELECT dataset_id FROM dataset_pins WHERE owner=?',('queued',)).fetchone()[0] == dataset.dataset_id
        second = AnalysisSupervisor(paths,db,JobRegistry())
        assert not second.refresh('queued').done
        second.cancel('queued')
        deadline = time.monotonic()+5
        while not job.done and time.monotonic()<deadline:
            time.sleep(.02)
        for thread in first.threads:
            thread.join(timeout=5)
        assert job.done and job.cancelled
        assert second.refresh('queued').cancelled
        assert not (paths.analyses/'queued.json').exists()
        with Corpus(corpus_path(paths.root/'napcat',dataset.corpus_id),readonly=True) as corpus:
            assert corpus.db.execute('SELECT count(*) FROM dataset_pins WHERE owner=?',('queued',)).fetchone()[0] == 0
        assert db.analysis_input_references('queued') == 0
    finally:
        first.semaphore.release()
        first.close()
        if second:
            second.close()


def test_dead_owner_request_without_state_is_recovered_and_unpinned(tmp_path):
    paths,db,dataset = setup_store(tmp_path)
    db.save_analysis_summary(dict(analysisId='interrupted',createdAt='2026-11-24T00:00:00+08:00',
                                  group={},privacy={},addressing='uin'))
    with Corpus(corpus_path(paths.root/'napcat',dataset.corpus_id)) as corpus:
        corpus.pin('interrupted',dataset)
    atomic_json(paths.root/'jobs/interrupted.request.json',dict(analysisId='interrupted',dataset=dataset.as_dict(),ownerToken='a'*32))
    supervisor = AnalysisSupervisor(paths,db,JobRegistry())
    try:
        state = supervisor.refresh('interrupted')
        assert state.done and state.stage == 'interrupted'
        with Corpus(corpus_path(paths.root/'napcat',dataset.corpus_id),readonly=True) as corpus:
            assert corpus.db.execute('SELECT count(*) FROM dataset_pins').fetchone()[0] == 0
        assert json.loads((paths.root/'jobs/interrupted.state.json').read_text(encoding='utf-8'))['done']
        with db.analysis_summaries() as summaries:
            assert not list(summaries)
    finally:
        supervisor.close()


def test_progress_and_recovered_registry_have_bounded_history():
    job = Job('active')
    for n in range(1000):
        job.push('progress',{'ordinal':n})
    assert len(job.events) == 256 and job.event_base == 744
    registry = JobRegistry(max_jobs=3)
    registry.put(job)
    for n in range(50):
        registry.put(Job(str(n),done=True))
    assert len(registry.all()) == 3 and registry.get('active') is job


def test_input_reference_lock_is_reentrant_and_serializes_another_app(tmp_path):
    import threading
    from app.infra.input_lock import InputLock
    first,second = InputLock(tmp_path/'inputs.lock'),InputLock(tmp_path/'inputs.lock')
    acquired = threading.Event()
    def work():
        with second:
            acquired.set()
    with first:
        with first:
            thread = threading.Thread(target=work)
            thread.start()
            assert not acquired.wait(.1)
    thread.join(timeout=2)
    assert acquired.is_set()
def test_queue_budget_is_shared_by_instances_started_before_submission(tmp_path):
    import pytest
    paths,db,dataset = setup_store(tmp_path)
    first = AnalysisSupervisor(paths,db,JobRegistry())
    second = AnalysisSupervisor(paths,db,JobRegistry())
    first.semaphore.acquire()
    queued = []
    try:
        for index in range(8):
            ident = 'shared-queue-'+str(index)
            queued.append(ident)
            first.submit(dict(operation='native',analysisId=ident,dataset=dataset.as_dict(),settings={},privacy={'mode':'private'}))
        with pytest.raises(ValueError,match='队列已满'):
            second.submit(dict(operation='native',analysisId='overflow',dataset=dataset.as_dict(),settings={},privacy={'mode':'private'}))
    finally:
        for ident in queued:
            first.cancel(ident)
        first.semaphore.release()
        first.close()
        second.close()
