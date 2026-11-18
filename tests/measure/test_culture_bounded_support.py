"""Exact reconciliation retains evidence on disk rather than message ID sets."""
from collections import Counter
from types import SimpleNamespace
import tracemalloc

import pytest

from app.measure.artifacts import ArtifactStore, CURRENT_BUILD
from app.measure.datasets.culture import _overlapping_shared_groups, _shared_short_aliases


def overlap_case(repeats):
    names = ('长夜星光明亮', '星光明亮如水')
    bodies = (['长夜星光明亮如水'] * 3 + ['长夜星光明亮如水远方'] * 3
              + ['长夜星光明亮银河'] * 2 + ['星光明亮如水河岸'] * 2)
    candidates, usage = [], {}
    for name in names:
        selected = [(index, body) for index, body in enumerate(bodies) if name in body]
        candidates.append(dict(text=name, source='shared', count=len(selected) * repeats,
            senders=4, variants=[dict(text=body, count=count * repeats)
                for body, count in Counter(body for _index, body in selected).items()]))
        usage[name] = {sender: count * repeats for sender, count in Counter(
            'm' + str(index % 4) for index, _body in selected).items()}

    def rows():
        for repeat in range(repeats):
            for index, body in enumerate(bodies):
                position = repeat * len(bodies) + index
                # Descending negative timestamps exercise exact ordering and
                # Python's floor division for pre-epoch local dates.
                yield ('m' + str(index % 4), -position * 86_400_000, len(body), body, 0)
    return candidates, rows(), usage


def test_overlap_streams_unindexable_input_and_all_timestamp_observations():
    candidates, rows, usage = overlap_case(3)
    grouped, people = _overlapping_shared_groups(candidates, rows, usage)
    assert len(grouped) == 1
    row = grouped[0]
    assert row['count'] == row['occurrences'] == row['days'] == row['bursts'] == 30
    assert row['first_ts'] == -29 * 86_400_000 and row['last_ts'] == 0
    assert row['burst_share'] == 1 / 30
    assert people[row['text']] == {'m0': 9, 'm1': 9, 'm2': 6, 'm3': 6}


def test_repeated_overlap_support_does_not_retain_per_message_python_objects():
    candidates, rows, usage = overlap_case(4000)
    tracemalloc.start()
    try:
        grouped, _people = _overlapping_shared_groups(candidates, rows, usage)
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert grouped[0]['count'] == 40000
    # All 40,000 observations and their two overlapping literal scopes are
    # present; only SQLite's bounded page cache holds the observation table.
    assert peak < 8 * 1024**2


def test_alias_streams_repeated_positions_and_counts_every_message_once():
    core = dict(text='星光格外明亮', source='shared', count=40000)
    short = SimpleNamespace(candidates=[dict(text='星光格外明亮啊', count=40000,
        variants=[dict(text='星光格外明亮啊', count=40000)])])
    rows = (('m', index, 14, '星光格外明亮啊星光格外明亮啊', 0) for index in range(40000))
    tracemalloc.start()
    try:
        assert _shared_short_aliases([core], short, rows) == {'星光格外明亮啊'}
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 4 * 1024**2


def test_alias_rejects_an_independent_position_even_when_another_position_is_contained():
    core = dict(text='星光格外明亮', source='shared', count=1)
    short = SimpleNamespace(candidates=[dict(text='星光格外', count=1)])
    assert not _shared_short_aliases([core], short,
        [('m', 1, 11, '星光格外明亮然后星光格外', 0)])


def test_cancelled_overlap_cleans_its_disposable_observation_database(tmp_path):
    checks = 0
    def stopped():
        nonlocal checks
        checks += 1
        return checks >= 3
    store = ArtifactStore(tmp_path, should_stop=stopped)
    token = CURRENT_BUILD.set((store, 'overlap'))
    try:
        candidates, rows, usage = overlap_case(100)
        with pytest.raises(InterruptedError):
            _overlapping_shared_groups(candidates, rows, usage)
    finally:
        CURRENT_BUILD.reset(token)
    assert not list(tmp_path.iterdir())


def test_observation_database_counts_toward_disk_budget_and_cleans_on_failure(tmp_path, monkeypatch):
    from app.measure import artifacts
    from app.measure.datasets.culture_support import observation_db
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'test'))
    try:
        with pytest.raises(OSError, match='32 GiB'):
            with observation_db() as db:
                db.execute('CREATE TABLE evidence(value TEXT)')
                db.execute('INSERT INTO evidence VALUES(?)', ('full evidence',))
                db.commit()
                files = list(tmp_path.iterdir())
                assert len(files) == 1 and files[0].is_file()
                monkeypatch.setattr(artifacts, 'DISK_WORK_BYTES', files[0].stat().st_size - 1)
                store._space_checked = -1
        assert not list(tmp_path.iterdir())
    finally:
        CURRENT_BUILD.reset(token)


def test_failed_sqlite_connection_removes_observation_file(tmp_path, monkeypatch):
    import sqlite3
    from app.measure.datasets import culture_support
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'test'))
    def failed(*_args, **_kwargs):
        raise sqlite3.OperationalError('Synthetic connection failure')
    monkeypatch.setattr(culture_support.sqlite3, 'connect', failed)
    try:
        with pytest.raises(sqlite3.OperationalError, match='Synthetic'):
            with culture_support.observation_db():
                raise AssertionError('Connection setup must fail before entering')
        assert not list(tmp_path.iterdir())
    finally:
        CURRENT_BUILD.reset(token)
