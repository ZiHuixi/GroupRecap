"""Spawn fills the existing exact counter; it does not own result projection."""
import pytest

from app.measure.artifacts import ArtifactStore, CURRENT_BUILD, close_readers
from app.measure.datasets.pair_counts import MemoryCounts, personal_pair_counts
from app.measure.datasets.pair_parallel import populate_parallel


def _fail_shard(*args):
    raise SystemExit(7)


def fixture():
    for n in range(120):
        yield 'p'+str(n%7), tuple('word'+str((n%9+k)%23) for k in range(12)), n%3+1
    yield 'empty', (), 1
    yield 'single', ('singleword',), 3


@pytest.mark.parametrize('workers',(1,2,4))
def test_spawn_preserves_complete_mapping_order_aliases_and_summaries(tmp_path, workers):
    expected = MemoryCounts()
    for pid,words,weight in fixture(): expected.update_tokens(pid,words,weight)
    label = lambda word: 'alias' if word in ('word1','word2') else word
    expected = expected.freeze(label)
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store,'parallel'))
    try:
        with personal_pair_counts() as counts:
            stats = populate_parallel(counts,fixture(),workers)
            assert stats.groups == 122
            actual = counts.freeze(label)
        assert list(actual)==list(expected)
        for pid in expected:
            assert list(actual[pid].items()) == list(expected[pid].items())
            assert actual.summary(pid) == expected.summary(pid)
        assert not list(tmp_path.glob('pair-parallel-*'))
        assert not list(tmp_path.glob('*.tmp'))
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()


def test_failed_child_never_seals_partial_result_and_cleans_processes(tmp_path, monkeypatch):
    import app.measure.datasets.pair_parallel as module
    monkeypatch.setattr(module,'_count_shard',_fail_shard)
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store,'failure'))
    try:
        with personal_pair_counts() as counts:
            with pytest.raises(RuntimeError,match='子进程未完成'):
                populate_parallel(counts,fixture(),2)
        assert not list(tmp_path.iterdir())
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()


def test_parent_cancellation_during_spawn_cleans_all_children(tmp_path, monkeypatch):
    import app.measure.datasets.pair_parallel as module
    import multiprocessing
    original = multiprocessing.get_context
    started = []
    class Context:
        def __init__(self): self.base = original('spawn')
        def Event(self): return self.base.Event()
        def Process(self, **kwargs):
            process = self.base.Process(**kwargs)
            started.append(process)
            return process
    monkeypatch.setattr(module.multiprocessing,'get_context',lambda name:Context())
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store,'cancel'))
    try:
        with personal_pair_counts() as counts:
            with pytest.raises(InterruptedError):
                populate_parallel(counts,fixture(),2,should_stop=lambda:bool(started))
        assert not list(tmp_path.iterdir())
        assert all(process._closed for process in started)
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()


@pytest.mark.parametrize('workers',(0,9,True,1.5))
def test_parallel_validates_requested_workers_before_consuming_input(workers):
    with pytest.raises(ValueError): populate_parallel(None,None,workers)


def test_parallel_rejects_reusing_existing_counts(tmp_path):
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store,'reuse'))
    try:
        with personal_pair_counts() as counts:
            counts.update('person',())
            with pytest.raises(ValueError,match='空的工作计数器'):
                populate_parallel(counts,fixture(),2)
    finally:
        CURRENT_BUILD.reset(token)


def test_production_metric_uses_scoped_worker_policy_and_keeps_full_result(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.infra.analysis_execution import execution_scope
    from app.measure.metric_language import cooccurrence
    import app.measure.datasets.pair_parallel as module
    rows = tuple(('person-'+str(n%3),1,'',('alpha','beta','gamma')) for n in range(20000))
    data = SimpleNamespace(rows=rows,word_labels={})
    expected = cooccurrence(data,frequencies=(('alpha',20000),('beta',20000)),top=2)
    used = []
    original = module.populate_parallel
    def populate(counts,grouped,workers):
        used.append(workers)
        return original(counts,grouped,workers)
    monkeypatch.setattr(module,'populate_parallel',populate)
    monkeypatch.setattr('app.infra.analysis_execution.os.cpu_count',lambda:8)
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store,'production-parallel'))
    try:
        with execution_scope({'maxWorkers':2},supervised=True):
            actual = cooccurrence(data,frequencies=(('alpha',20000),('beta',20000)),top=2)
        if __import__('os').name == 'nt':
            assert used == [2]
        assert actual[:4] == expected[:4]
        assert list(actual[4]) == list(expected[4])
        for pid in expected[4]:
            assert list(actual[4][pid].items()) == list(expected[4][pid].items())
            assert actual[4].summary(pid) == expected[4].summary(pid)
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()


def test_cancel_during_sql_merge_detaches_shards_before_cleanup(tmp_path):
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store,'cancel-merge'))
    cancelled = False
    def trace(sql):
        nonlocal cancelled
        if sql.startswith('INSERT INTO counts SELECT'): cancelled = True
    try:
        with personal_pair_counts() as counts:
            counts.db.set_trace_callback(trace)
            with pytest.raises(InterruptedError):
                populate_parallel(counts,fixture(),2,should_stop=lambda:cancelled)
        assert not list(tmp_path.iterdir())
    finally:
        CURRENT_BUILD.reset(token)


def test_empty_and_single_word_people_need_no_spawn(tmp_path, monkeypatch):
    import app.measure.datasets.pair_parallel as module
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store,'no-pairs'))
    try:
        with personal_pair_counts() as counts:
            stats = populate_parallel(counts,[('empty',(),1),('single',('word',),2)],4)
            actual = counts.freeze(str)
        assert stats.workers == 0 and stats.estimated_pairs == 0
        assert list(actual) == ['empty','single']
        assert actual.summary('empty') is None and actual.summary('single') is None
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()


def test_spawn_start_exception_closes_started_and_unstarted_handles(tmp_path, monkeypatch):
    import app.measure.datasets.pair_parallel as module
    original = module.multiprocessing.get_context
    processes = []
    class Context:
        def __init__(self): self.base = original('spawn')
        def Event(self): return self.base.Event()
        def Process(self, **kwargs):
            process = self.base.Process(**kwargs)
            processes.append(process)
            if len(processes)==2:
                process.start = lambda: (_ for _ in ()).throw(OSError('synthetic start failure'))
            return process
    monkeypatch.setattr(module.multiprocessing,'get_context',lambda name:Context())
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store,'spawn-fail'))
    try:
        with personal_pair_counts() as counts:
            with pytest.raises(OSError): populate_parallel(counts,fixture(),2)
        assert all(process._closed for process in processes)
        assert not list(tmp_path.iterdir())
    finally:
        CURRENT_BUILD.reset(token)


def test_keyboard_interrupt_during_merge_detaches_and_closes_children(tmp_path):
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store,'keyboard'))
    class InterruptedConnection:
        def __init__(self, wrapped): self.wrapped = wrapped
        def __getattr__(self,key): return getattr(self.wrapped,key)
        def execute(self, sql, args=()):
            if sql.startswith('INSERT INTO counts SELECT'): raise KeyboardInterrupt()
            return self.wrapped.execute(sql,args)
    try:
        with personal_pair_counts() as counts:
            counts.db = InterruptedConnection(counts.db)
            with pytest.raises(KeyboardInterrupt): populate_parallel(counts,fixture(),2)
        assert not list(tmp_path.iterdir())
    finally:
        CURRENT_BUILD.reset(token)


def test_worker_rejects_malformed_private_input_without_publishing(tmp_path):
    import sqlite3
    from multiprocessing import get_context
    from app.measure.datasets.pair_parallel import _count_shard
    source = tmp_path/'input.sqlite3'
    with sqlite3.connect(source) as db:
        db.executescript('CREATE TABLE sets(person,first,weight,words); CREATE TABLE assignment(person,shard);')
        db.execute('INSERT INTO sets VALUES(1,0,1,?)',(b'malformed pickle',))
        db.execute('INSERT INTO assignment VALUES(1,0)')
    target = tmp_path/'output.sqlite3'
    with pytest.raises(SystemExit) as result:
        _count_shard(str(source),str(target),0,get_context('spawn').Event())
    assert result.value.code == 3
    assert not target.exists() and not list(tmp_path.glob('*.tmp'))


def test_large_repeated_pairs_worker_checks_cancel_between_groups(tmp_path):
    import pickle
    import sqlite3
    from app.measure.datasets.pair_parallel import _count_shard
    source = tmp_path/'input.sqlite3'
    with sqlite3.connect(source) as db:
        db.executescript('CREATE TABLE sets(person,first,weight,words); CREATE TABLE assignment(person,shard);')
        db.executemany('INSERT INTO sets VALUES(1,?,1,?)',((n,pickle.dumps((0,1))) for n in range(5000)))
        db.execute('INSERT INTO assignment VALUES(1,0)')
    class Cancelled:
        calls = 0
        def is_set(self):
            self.calls += 1
            return self.calls > 300
    target = tmp_path/'output.sqlite3'
    with pytest.raises(SystemExit) as result:
        _count_shard(str(source),str(target),0,Cancelled())
    assert result.value.code == 2
    assert not target.exists() and not list(tmp_path.glob('*.tmp'))


def test_spawn_start_failure_after_child_creation_still_cleans_child(tmp_path, monkeypatch):
    import app.measure.datasets.pair_parallel as module
    original = module.multiprocessing.get_context
    processes = []
    class FailedStart:
        def __init__(self,process): self.process = process
        def __getattr__(self,key): return getattr(self.process,key)
        def start(self):
            self.process.start()
            raise KeyboardInterrupt()
    class Context:
        def __init__(self): self.base = original('spawn')
        def Event(self): return self.base.Event()
        def Process(self, **kwargs):
            process = FailedStart(self.base.Process(**kwargs))
            processes.append(process)
            return process
    monkeypatch.setattr(module.multiprocessing,'get_context',lambda name:Context())
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store,'spawn-fail-started'))
    try:
        with personal_pair_counts() as counts:
            with pytest.raises(KeyboardInterrupt): populate_parallel(counts,fixture(),2)
        assert all(process._closed for process in processes)
        assert not list(tmp_path.iterdir())
    finally:
        CURRENT_BUILD.reset(token)


@pytest.mark.parametrize('stays_alive',(False,True))
def test_cleanup_bounds_waits_and_never_closes_a_live_handle(stays_alive):
    from app.measure.datasets.pair_parallel import _close_children
    class Cancel:
        value = False
        def set(self): self.value = True
    class Process:
        pid = 1
        alive = True
        closed = terminated = killed = False
        waits = []
        def join(self, timeout): self.waits.append(timeout)
        def is_alive(self): return self.alive
        def terminate(self): self.terminated = True
        def kill(self):
            self.killed = True
            self.alive = stays_alive
        def close(self):
            assert not self.alive
            self.closed = True
    cancel,process = Cancel(),Process()
    if stays_alive:
        with pytest.raises(RuntimeError,match='无法退出'): _close_children([process],cancel)
    else:
        _close_children([process],cancel)
    assert cancel.value and process.terminated and process.killed
    assert all(0 <= timeout <= 2 for timeout in process.waits)
    assert process.closed is not stays_alive
