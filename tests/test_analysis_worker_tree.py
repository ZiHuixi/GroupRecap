"""Supervisor lifecycle with fake processes and real tiny input/owner leases.

No analysis process, QQ runtime or NapCat process is started by these tests.
"""
import json
from pathlib import Path
import queue
import time
from types import SimpleNamespace

import pytest

from app.corpus import Corpus
from app.corpus.store import corpus_path
from app.infra import analysis_worker as worker
from app.infra.jobs import Job, JobRegistry
from app.napcat.locking import Lease
from app.napcat.runtime import atomic_json
from tests.test_analysis_worker import setup_store


class LeaseSpy:
    def __init__(self, path, calls):
        self.path = Path(path)
        self.delegate = Lease(path)
        self.calls = calls

    @property
    def handle(self):
        return self.delegate.handle

    def acquire(self):
        return self.delegate.acquire()

    def release(self):
        if self.handle is not None:
            self.calls.append('worker-lease.release' if self.path.name == 'worker.lock' else 'owner-lease.release')
        self.delegate.release()


class FakeEvent:
    def __init__(self, harness, label):
        self.harness, self.label, self.value = harness, label, False

    def set(self):
        if self.label == 'gate':
            assert self.harness.assigned, 'The spawn gate opened before Job assignment'
        self.value = True
        self.harness.calls.append(self.label + '.set')

    def is_set(self):
        return self.value

    def wait(self, _timeout=None):
        return self.value


class FakeQueue:
    def __init__(self, harness):
        self.harness, self.closed = harness, False
        self.records = [] if harness.mode == 'cancel' else [dict(kind='done' if harness.published else 'error')]

    def empty(self):
        return not self.records

    def get(self, timeout=None):
        if self.harness.mode == 'cancel':
            self.harness.job.cancel_flag.set()
        if self.records:
            return self.records.pop(0)
        raise queue.Empty()

    def close(self):
        self.closed = True
        self.harness.calls.append('ipc.close')

    def join_thread(self):
        self.harness.calls.append('ipc.join')

    def cancel_join_thread(self):
        self.harness.calls.append('ipc.cancel-join')


class FakeProcess:
    def __init__(self, harness):
        self.harness, self.pid, self.exitcode = harness, None, None
        self.alive, self.closed = False, False
        self.sentinel = 7

    def start(self):
        self.harness.calls.append('root.start')
        if self.harness.mode == 'start-failure':
            raise OSError('Synthetic start failure')
        self.pid = 101
        self.alive = self.harness.mode in ('cancel', 'assign-failure')
        self.exitcode = None if self.alive else (0 if self.harness.published else 17)

    def is_alive(self):
        return self.alive

    def join(self, timeout=None):
        assert self.pid is not None, 'Cannot join a process that never started'
        self.harness.calls.append('root.join')

    def terminate(self):
        self.harness.calls.append('root.terminate')
        self.alive, self.exitcode = False, 1

    kill = terminate

    def close(self):
        assert not self.alive
        self.closed = True
        self.harness.calls.append('root.close')


class FakeJob:
    def __init__(self, harness, process):
        assert process.pid is not None
        self.harness, self.handle, self.closed = harness, 8, False
        harness.calls.append('job.assign')
        if harness.mode == 'assign-failure':
            raise OSError('Synthetic assignment failure')
        harness.assigned = True

    def terminate(self, *_args):
        self.harness.calls.append('job.terminate')
        if self.harness.mode == 'terminate-failure':
            raise OSError('Synthetic whole-tree terminate failure')
        self.harness.process.alive, self.harness.process.exitcode = False, 1

    def wait_empty(self, timeout=None):
        self.harness.calls.append('job.wait-empty')
        if self.harness.mode == 'query-failure':
            raise OSError('Synthetic accounting failure')
        return self.harness.mode != 'wait-failure'

    def usage(self):
        return dict(activeProcesses=int(self.harness.process.alive), totalProcesses=3,
            cpuSeconds=0., peakCommitBytes=1, memoryLimitBytes=3 * 1024**3)

    def close(self):
        self.harness.calls.append('job.close')
        self.handle, self.closed = None, True


class Harness:
    def __init__(self, tmp_path, monkeypatch, mode, published=False):
        self.paths, self.database, self.dataset = setup_store(tmp_path)
        self.supervisor = worker.AnalysisSupervisor(self.paths, self.database, JobRegistry())
        self.calls, self.leases = [], []
        self.mode, self.published, self.assigned = mode, published, False
        self.clock = 0.
        self.job = Job('synthetic-tree')
        self.job.persist = self.supervisor.persist
        self.supervisor.registry.put(self.job)
        self.supervisor.persist(self.job)
        self.descriptor = dict(operation='native', analysisId=self.job.analysis_id,
            previousId='synthetic-parent', uploadId='synthetic-input',
            dataRoot=str(self.paths.root), dataset=self.dataset.as_dict(),
            ownerToken=self.supervisor.owner_token, settings={}, privacy={'mode': 'private'})
        atomic_json(self.request_path, self.descriptor)
        self.database.reserve_analysis_input(self.job.analysis_id, 'synthetic-input')
        with Corpus(corpus_path(self.paths.root / 'napcat', self.dataset.corpus_id)) as corpus:
            corpus.pin(self.job.analysis_id, self.dataset)
        if published:
            (self.paths.analyses / (self.job.analysis_id + '.json')).write_text('{}')
        self.events = FakeQueue(self)
        self.cancel, self.gate = FakeEvent(self, 'cancel'), FakeEvent(self, 'gate')
        self.process, self.owner = FakeProcess(self), None
        context_events = iter((self.cancel, self.gate))
        context = SimpleNamespace(Queue=lambda **_kwargs: self.events,
            Event=lambda: next(context_events), Process=lambda **_kwargs: self.process)
        monkeypatch.setattr(worker, 'multiprocessing', SimpleNamespace(get_context=lambda _method: context))
        monkeypatch.setattr(worker, 'WindowsJob', self.create_owner)
        monkeypatch.setattr(worker, 'Lease', self.create_lease)
        monkeypatch.setattr(worker, 'time', SimpleNamespace(time=time.time, monotonic=self.monotonic))

    @property
    def request_path(self):
        return self.supervisor.root / (self.job.analysis_id + '.request.json')

    def request(self):
        return json.loads(self.request_path.read_text(encoding='utf-8'))

    def create_owner(self, process, **_kwargs):
        self.assigned_memory_bytes = _kwargs['memory_bytes']
        self.owner = FakeJob(self, process)
        return self.owner

    def create_lease(self, path):
        lease = LeaseSpy(path, self.calls)
        self.leases.append(lease)
        return lease

    def monotonic(self):
        # Advance cancellation grace deterministically; no real waiting.
        self.clock += 2.
        return self.clock

    def run(self):
        self.supervisor.run(self.descriptor, self.job)

    def pins(self):
        with Corpus(corpus_path(self.paths.root / 'napcat', self.dataset.corpus_id), readonly=True) as corpus:
            return corpus.db.execute('SELECT count(*) FROM dataset_pins WHERE owner=?',
                (self.job.analysis_id,)).fetchone()[0]

    def input_references(self):
        return self.database.analysis_input_references('synthetic-input')

    def held_worker_leases(self):
        return [lease for lease in self.leases if lease.path.name == 'worker.lock' and lease.handle is not None]

    def simulate_owner_exit(self):
        # Only fake processes exist; release our owned OS file leases explicitly.
        for lease in self.leases:
            lease.release()
        self.supervisor.owner_lease.release()

    def dispose(self):
        self.supervisor.close()
        self.simulate_owner_exit()


@pytest.fixture
def make_harness(tmp_path, monkeypatch):
    created = []
    def make(mode='root-dead', *, published=False):
        harness = Harness(tmp_path, monkeypatch, mode, published)
        created.append(harness)
        return harness
    yield make
    for harness in created:
        harness.dispose()


@pytest.mark.parametrize('reported, code', [
    (None, 'analysis.worker.exit_unconfirmed'),
    (False, 'analysis.worker.failed'),
    (True, 'analysis.worker.memory_allocation'),
])
def test_analysis_exit_classification_preserves_evidence_and_status(make_harness, reported, code):
    harness = make_harness()
    # A single-process task has no cheaper configuration to retry with.
    harness.descriptor['execution'] = {'maxWorkers': 1, 'maxMemoryGiB': 3}
    harness.events.records = [dict(kind='progress', stage='publish', diagnosticStage='review_index',
                                   message='保存审核索引', progress=.9)]
    if reported is not None:
        harness.events.records.append(dict(kind='error', stage='review_index', memoryAllocation=reported))
    harness.run()
    diagnostic = harness.job.snapshot()['diagnostic']
    assert diagnostic['code'] == code
    assert diagnostic['stage'] == 'review_index'
    assert diagnostic['evidence']['exitCode'] == 17
    assert diagnostic['evidence']['maxMemoryGiB'] == 3
    assert diagnostic['evidence']['peakJobCommitBytes'] == 1
    assert diagnostic['operationId'] == harness.job.operation_id
    saved = json.loads((harness.supervisor.root / 'synthetic-tree.state.json').read_text(encoding='utf-8'))
    assert saved['diagnostic'] == diagnostic
    assert harness.job.events[-1][1]['diagnostic'] == diagnostic


def test_interrupted_owner_reports_last_persisted_stage_and_frozen_configuration(make_harness):
    harness = make_harness()
    harness.job.stage = 'publish'
    harness.job.progress_detail = {'diagnosticStage': 'review_index'}
    harness.supervisor.persist(harness.job)
    atomic_json(harness.request_path, dict(harness.descriptor, providerId='napcat',
        execution={'maxWorkers': 4, 'maxMemoryGiB': 6}))
    harness.simulate_owner_exit()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(worker, 'Lease', Lease)
        owner = worker.AnalysisSupervisor(harness.paths, harness.database, JobRegistry())
        try:
            job = owner.registry.get(harness.job.analysis_id)
            diagnostic = job.snapshot()['diagnostic']
            assert job.stage == 'interrupted'
            assert diagnostic['stage'] == 'review_index'
            assert diagnostic['providerId'] == 'napcat'
            assert diagnostic['operationId'] == harness.job.operation_id
            assert diagnostic['recoveryState'] == 'archive_available'
            assert diagnostic['evidence'] == {'maxWorkers': 4, 'maxMemoryGiB': 6}
        finally:
            owner.close()


@pytest.mark.parametrize('published', [False, True])
def test_already_exited_root_still_cleans_entire_job_before_releasing_inputs(make_harness, published):
    harness = make_harness(published=published)
    harness.run()
    calls = harness.calls
    assert calls.index('root.start') < calls.index('job.assign') < calls.index('gate.set')
    assert calls.index('job.terminate') < calls.index('job.wait-empty') < calls.index('root.close')
    assert calls.index('root.close') < calls.index('job.close') < calls.index('worker-lease.release')
    assert 'root.terminate' not in calls
    assert harness.events.closed and harness.job.done
    assert not harness.supervisor.quarantined
    assert not harness.request().get('cleanupPending', False)
    assert harness.pins() == int(published)
    assert harness.input_references() == int(published)
    assert harness.job.stage == ('done' if published else 'error')


def test_cancel_grace_uses_whole_job_termination_instead_of_root_only(make_harness):
    harness = make_harness('cancel')
    harness.run()
    assert harness.cancel.value
    assert harness.calls.index('cancel.set') < harness.calls.index('job.terminate')
    assert 'root.terminate' not in harness.calls
    assert harness.job.done and harness.job.cancelled
    assert harness.pins() == 0 and harness.input_references() == 0


@pytest.mark.parametrize('memory_gib', (3, 4, 6))
def test_supervisor_assigns_the_frozen_execution_budget_to_entire_job(make_harness, memory_gib):
    harness = make_harness()
    harness.descriptor['execution'] = {'maxWorkers': 4, 'maxMemoryGiB': memory_gib}
    harness.database.set_setting('analysis_execution', {'maxWorkers': 8, 'maxMemoryGiB': 3})
    harness.run()
    assert harness.assigned_memory_bytes == memory_gib * 1024**3
    assert harness.calls.index('job.assign') < harness.calls.index('gate.set')


@pytest.mark.parametrize('mode', ['start-failure', 'assign-failure'])
def test_startup_failure_keeps_gate_closed_and_releases_unstarted_inputs(make_harness, mode):
    harness = make_harness(mode)
    harness.run()
    assert not harness.gate.value
    assert harness.job.done and harness.job.error
    assert not harness.supervisor.quarantined
    if mode == 'assign-failure':
        assert 'root.terminate' in harness.calls
    else:
        assert 'root.join' not in harness.calls
    assert not harness.held_worker_leases()
    assert harness.pins() == 0 and harness.input_references() == 0


def attempt_guarded(operation, *arguments):
    # Either explicit refusal or an inert return is an acceptable guard API.
    try:
        operation(*arguments)
    except (ValueError, RuntimeError):
        pass


@pytest.mark.parametrize('mode', ['wait-failure', 'terminate-failure', 'query-failure'])
def test_uncertain_tree_cleanup_retains_all_ownership_and_rejects_more_work(make_harness, mode):
    harness = make_harness(mode)
    harness.run()
    supervisor = harness.supervisor
    assert supervisor.quarantined and supervisor.closing.is_set()
    assert harness.request()['cleanupPending'] is True
    assert harness.held_worker_leases()
    assert not harness.events.closed and not harness.process.closed and not harness.owner.closed
    assert harness.job.done and harness.job.error
    assert harness.pins() == 1 and harness.input_references() == 1
    assert supervisor.owner_lease.handle is not None
    attempt_guarded(supervisor.release_failed, harness.job.analysis_id)
    attempt_guarded(supervisor.forget, harness.job.analysis_id)
    assert harness.request_path.exists()
    assert harness.pins() == 1 and harness.input_references() == 1
    with pytest.raises(ValueError):
        supervisor.submit(dict(harness.descriptor, analysisId='synthetic-next'))
    supervisor.close()
    assert supervisor.owner_lease.handle is not None
    assert harness.held_worker_leases()


def test_another_instance_protects_pending_task_and_parent_while_owner_lives(make_harness):
    harness = make_harness('wait-failure')
    harness.run()
    second = worker.AnalysisSupervisor(harness.paths, harness.database, JobRegistry())
    try:
        assert second.references_parent(harness.job.analysis_id)
        assert second.references_parent('synthetic-parent')
        attempt_guarded(second.release_failed, harness.job.analysis_id)
        attempt_guarded(second.forget, harness.job.analysis_id)
        assert harness.request_path.exists()
        assert harness.pins() == 1 and harness.input_references() == 1
    finally:
        second.close()
    assert harness.supervisor.owner_lease.handle is not None
    assert harness.held_worker_leases()


def test_new_owner_recovers_pending_cleanup_after_previous_service_exits(make_harness):
    harness = make_harness('wait-failure')
    harness.run()
    harness.simulate_owner_exit()
    recovered = worker.AnalysisSupervisor(harness.paths, harness.database, JobRegistry())
    try:
        assert not harness.request().get('cleanupPending', False)
        assert harness.pins() == 0 and harness.input_references() == 0
        assert not recovered.references_parent(harness.job.analysis_id)
        assert not recovered.references_parent('synthetic-parent')
    finally:
        recovered.close()


def test_state_pending_flag_protects_and_recovers_when_request_write_fails(make_harness, monkeypatch):
    harness = make_harness('wait-failure')
    original = worker.atomic_json
    failed_writes = []
    def fail_request_pending(path, value):
        if Path(path) == harness.request_path and value.get('cleanupPending'):
            failed_writes.append(True)
            raise OSError('Synthetic request-only atomic write failure')
        return original(path, value)
    monkeypatch.setattr(worker, 'atomic_json', fail_request_pending)
    harness.run()
    state_path = harness.request_path.with_name(harness.job.analysis_id + '.state.json')
    assert failed_writes
    assert not harness.request().get('cleanupPending', False)
    assert json.loads(state_path.read_text(encoding='utf-8'))['cleanupPending'] is True
    assert harness.supervisor.quarantined and harness.held_worker_leases()
    second = worker.AnalysisSupervisor(harness.paths, harness.database, JobRegistry())
    try:
        assert second.references_parent(harness.job.analysis_id)
        assert second.references_parent('synthetic-parent')
        attempt_guarded(second.release_failed, harness.job.analysis_id)
        attempt_guarded(second.forget, harness.job.analysis_id)
        assert harness.request_path.exists()
        assert harness.pins() == 1 and harness.input_references() == 1
    finally:
        second.close()
    harness.simulate_owner_exit()
    recovered = worker.AnalysisSupervisor(harness.paths, harness.database, JobRegistry())
    try:
        assert not harness.request().get('cleanupPending', False)
        assert not json.loads(state_path.read_text(encoding='utf-8')).get('cleanupPending', False)
        assert harness.pins() == 0 and harness.input_references() == 0
    finally:
        recovered.close()


def script_attempts(harness, monkeypatch, scripts, *, publish_on=None, exit_code=None):
    """Give each supervisor attempt fresh fake IPC, process and events."""
    import itertools
    records, started, labels = iter(scripts), [], itertools.cycle(('cancel', 'gate'))

    def queue_factory(**_kwargs):
        harness.events = FakeQueue(harness)
        harness.events.records = list(next(records))
        return harness.events

    def process_factory(**kwargs):
        process = FakeProcess(harness)
        harness.process = process
        started.append(kwargs['args'][0]['execution']['maxWorkers'])
        original = process.start

        def start():
            original()
            if exit_code is not None:
                process.exitcode = exit_code
            if started and len(started) == publish_on:
                (harness.paths.analyses / (harness.job.analysis_id + '.json')).write_text('{}')
        process.start = start
        return process

    context = SimpleNamespace(Queue=queue_factory, Event=lambda: FakeEvent(harness, next(labels)),
                              Process=process_factory)
    monkeypatch.setattr(worker, 'multiprocessing', SimpleNamespace(get_context=lambda _method: context))
    return started


MEMORY_FAILURE = [dict(kind='error', stage='measure', memoryAllocation=True)]


def test_memory_failure_retries_once_with_one_process_and_can_succeed(make_harness, monkeypatch):
    harness = make_harness()
    harness.descriptor['execution'] = {'maxWorkers': 4, 'maxMemoryGiB': 4}
    started = script_attempts(harness, monkeypatch, [MEMORY_FAILURE, [dict(kind='done')]], publish_on=2)
    harness.run()
    assert started == [4, 1]
    assert harness.job.stage == 'done' and not harness.job.snapshot().get('diagnostic')
    calls = harness.calls
    first_start = calls.index('root.start')
    assert calls.index('job.terminate', first_start) < calls.index('root.start', first_start + 1)
    assert harness.assigned_memory_bytes == 4 * 1024**3
    assert not harness.supervisor.quarantined and not harness.held_worker_leases()


def test_failed_serial_retry_reports_both_configurations_and_never_loops(make_harness, monkeypatch):
    harness = make_harness()
    harness.descriptor['execution'] = {'maxWorkers': 8, 'maxMemoryGiB': 3}
    started = script_attempts(harness, monkeypatch, [MEMORY_FAILURE, MEMORY_FAILURE])
    harness.run()
    diagnostic = harness.job.snapshot()['diagnostic']
    assert started == [8, 1]
    assert diagnostic['code'] == 'analysis.worker.memory_allocation'
    assert diagnostic['evidence']['initialMaxWorkers'] == 8
    assert diagnostic['evidence']['maxWorkers'] == 1
    assert diagnostic['evidence']['fallbackAttempted'] == 'serial'
    assert '缩小分析日期范围' in diagnostic['nextAction']


@pytest.mark.parametrize('failure', [
    [dict(kind='error', stage='measure', memoryAllocation=False)],
    [],
])
def test_non_memory_failures_are_not_retried(make_harness, monkeypatch, failure):
    harness = make_harness()
    harness.descriptor['execution'] = {'maxWorkers': 4, 'maxMemoryGiB': 3}
    started = script_attempts(harness, monkeypatch, [failure])
    harness.run()
    assert started == [4]
    assert harness.job.snapshot()['diagnostic']['code'] in (
        'analysis.worker.failed', 'analysis.worker.exit_unconfirmed')
    assert 'fallbackAttempted' not in harness.job.snapshot()['diagnostic']['evidence']


@pytest.mark.parametrize('how', ['kernel_notice', 'quota_status'])
def test_kernel_limit_notice_or_quota_status_are_explicit_memory_evidence(make_harness, monkeypatch, how):
    harness = make_harness()
    harness.descriptor['execution'] = {'maxWorkers': 1, 'maxMemoryGiB': 3}
    if how == 'kernel_notice':
        monkeypatch.setattr(FakeJob, 'memory_limit_hit', lambda self: 'job', raising=False)
        monkeypatch.setattr(FakeJob, 'peak_process_commit_bytes', lambda self: 2 * 1024**3, raising=False)
        script_attempts(harness, monkeypatch, [[]])
    else:
        script_attempts(harness, monkeypatch, [[]], exit_code=0xc0000044)
    harness.run()
    diagnostic = harness.job.snapshot()['diagnostic']
    assert diagnostic['code'] == 'analysis.worker.memory_allocation'
    assert diagnostic['evidence']['totalProcesses'] == 3
    if how == 'kernel_notice':
        assert diagnostic['evidence']['memoryLimitHit'] == 'job'
        assert diagnostic['evidence']['peakProcessCommitBytes'] == 2 * 1024**3
    else:
        assert diagnostic['evidence'].get('memoryLimitHit') != 'job'
