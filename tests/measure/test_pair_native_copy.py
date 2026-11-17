"""Native SQLite publication preserves every pair and cleans interrupted copies."""
import sqlite3

import pytest

from app.measure.artifacts import ArtifactStore, CURRENT_BUILD, close_readers
from app.measure.datasets.pair_counts import MemoryCounts, personal_pair_counts


def observations():
    yield 'p', [('first', 'target'), ('middle', 'target')], 2
    yield 'q', [('tail', 'target'), ('first', 'target')], 3
    yield 'p', [('last', 'target')], 7
    yield 'p', [('last', 'target'), ('middle', 'target')], 1
    yield 'empty', (), 1


@pytest.mark.parametrize('collision', (False, True))
def test_native_copy_preserves_all_rows_order_collisions_and_summaries(tmp_path, monkeypatch, collision):
    label = lambda word: 'same' if collision and word in ('first', 'last') else word
    memory = MemoryCounts()
    for pid, pairs, weight in observations():
        memory.update_weighted(pid, pairs, weight)
    expected = memory.freeze(label)
    traces = []
    original = sqlite3.connect
    def connect(*args, **kwargs):
        db = original(*args, **kwargs)
        def trace(sql):
            if sql.startswith(('ATTACH ', 'DETACH ', 'INSERT INTO pairs SELECT')):
                traces.append(sql)
        db.set_trace_callback(trace)
        return db
    monkeypatch.setattr(sqlite3, 'connect', connect)
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'native-copy'))
    try:
        with personal_pair_counts() as counts:
            for pid, pairs, weight in observations():
                counts.update_weighted(pid, pairs, weight)
                counts.flush()
            actual = counts.freeze(label)
        assert list(actual) == list(expected)
        for pid in expected:
            assert list(actual[pid].items()) == list(expected[pid].items())
            assert actual.summary(pid) == expected.summary(pid)
        if collision:
            assert list(actual['p'].items()) == [(('same', 'target'), 8), (('middle', 'target'), 3)]
        assert not actual['empty'] and actual.summary('empty') is None
        inserts = [sql for sql in traces if sql.startswith('INSERT INTO pairs SELECT')]
        assert len(inserts) == 1
        assert ('pair_work.aliases' in inserts[0]) == collision
        assert any(sql.startswith('DETACH ') for sql in traces)
        store.save('published', actual)
        close_readers()
        restored, _ = ArtifactStore(tmp_path).load('published')
        for pid in expected:
            assert list(restored[pid].items()) == list(expected[pid].items())
            assert restored.summary(pid) == expected.summary(pid)
        assert not list(tmp_path.glob('*.tmp'))
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()


@pytest.mark.parametrize('collision', (False, True))
def test_cancel_inside_native_insert_detaches_and_never_publishes(tmp_path, monkeypatch, collision):
    original = sqlite3.connect
    cancelled, detached = False, False
    def connect(*args, **kwargs):
        db = original(*args, **kwargs)
        def trace(sql):
            nonlocal cancelled, detached
            if sql.startswith('INSERT INTO pairs SELECT'):
                cancelled = True
            if sql.startswith('DETACH DATABASE pair_work'):
                detached = True
        db.set_trace_callback(trace)
        return db
    monkeypatch.setattr(sqlite3, 'connect', connect)
    store = ArtifactStore(tmp_path, should_stop=lambda: cancelled)
    token = CURRENT_BUILD.set((store, 'native-cancel'))
    try:
        with pytest.raises(InterruptedError):
            with personal_pair_counts() as counts:
                counts.update_tokens('p', tuple('word' + str(n) for n in range(100)))
                counts.freeze((lambda word: 'same') if collision else str)
        assert cancelled and detached
        assert not list(tmp_path.iterdir())
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()


@pytest.mark.parametrize('exception', (OSError, KeyboardInterrupt))
def test_native_copy_failure_detaches_and_removes_partial_files(tmp_path, monkeypatch, exception):
    original = sqlite3.connect
    detached = []
    class Connection:
        def __init__(self, db): self.db = db
        def __getattr__(self, key): return getattr(self.db, key)
        def execute(self, sql, args=()):
            if sql.startswith('INSERT INTO pairs SELECT'):
                raise exception('synthetic publication interruption')
            if sql.startswith('DETACH DATABASE pair_work'):
                detached.append(True)
            return self.db.execute(sql, args)
    monkeypatch.setattr(sqlite3, 'connect', lambda *args, **kwargs: Connection(original(*args, **kwargs)))
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'native-failure'))
    try:
        with pytest.raises(exception):
            with personal_pair_counts() as counts:
                counts.update_tokens('p', ('first', 'second', 'third'))
                counts.freeze(str)
        assert detached == [True]
        assert not list(tmp_path.iterdir())
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()
