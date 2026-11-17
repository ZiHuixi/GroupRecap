from collections.abc import Mapping, Sequence
from dataclasses import fields, is_dataclass
from types import SimpleNamespace

import pytest

from app.measure.artifacts import ArtifactStore, ColumnSequence, CURRENT_BUILD, close_readers
from app.measure.toolkit.meme_storage import (
    PHRASE_WORKSPACE, Owners, WorkingPositions, WorkingSupportColumn,
    phrase_working_set, time_bounds, working_database,
)
from app.measure.toolkit.memes import MemeOptions, _Doc, _collect, build_stage1, mine_memes_cached
from app.measure.toolkit.segment import Segmenter


def plain(value):
    if is_dataclass(value):
        return {f.name: plain(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, Mapping):
        return {key: plain(row) for key, row in value.items()}
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return [plain(row) for row in value]
    return value


@pytest.mark.parametrize('minimum', [2, 6])
def test_full_private_phrase_evidence_matches_memory_and_restart(tmp_path, minimum):
    texts = ['今天又是美好的一天', '美好的一天美好的一天', '独立使用美好的一天',
             '红队的参赛者今天三点开始正式排队', '蓝队的参赛者今天四点开始正式排队',
             '白队的参赛者今天五点开始正式排队', '开始正式排队',
             '苹果香蕉水果真好吃', '苹果香蕉水果特别好吃', '苹果香蕉水果',
             '', '今天去看文档project123', '明天再去看文档project456',
             '今天我们一起去看天上的星星', '今天我们马上去看天上的星星'] * 45
    messages = [SimpleNamespace(text=text, sender=str(n % 11), timestamp_ms=1700000000000+n*3600000)
                for n, text in enumerate(texts)]
    segmenter = Segmenter()
    options = MemeOptions(min_count=minimum)
    expected = mine_memes_cached(build_stage1(messages, key_of=str, cut=segmenter.cut),
                                 cut=segmenter.cut, options=options, retain_all=True)
    assert expected.family_documents
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'private-parity'))
    def pairs(label, values):
        rows = store.indexed_rows('private-parity', label, values)
        return ColumnSequence(rows, 0), ColumnSequence(rows, 1)
    try:
        stage = build_stage1(messages, key_of=str, cut=segmenter.cut, pair_factory=pairs)
        actual = mine_memes_cached(stage, cut=segmenter.cut, options=options, retain_all=True)
        assert plain(actual) == plain(expected)
        assert PHRASE_WORKSPACE.get() is None
        assert not list(tmp_path.glob('*.tmp'))
        store.save('result', actual)
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()
    restored, _ = ArtifactStore(tmp_path).load('result')
    assert plain(restored) == plain(expected)
    close_readers()


def test_owner_reads_are_batched_and_preserve_input_order(tmp_path):
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'owner-batches'))
    try:
        with working_database() as db:
            owners = Owners(db)
            for n in range(600):
                owners.add(n, [(1, 4, 'owner')])
            statements = []
            db.set_trace_callback(statements.append)
            positions = {n: [(1, 2), (2, 3)] for n in range(599, -1, -1)}
            actual = list(owners.rows(positions))
            assert [row[0] for row in actual] == list(positions)
            assert all(row[2] == [(1, 4, 'owner')] for row in actual)
            assert len([s for s in statements if s.startswith('SELECT')]) == 3
    finally:
        CURRENT_BUILD.reset(token)


def test_phrase_workspace_is_closed_and_reset_on_failure(tmp_path):
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'failure'))
    @phrase_working_set
    def fail():
        assert PHRASE_WORKSPACE.get() is not None
        raise InterruptedError()
    try:
        with pytest.raises(InterruptedError):
            fail()
        assert PHRASE_WORKSPACE.get() is None
        assert not list(tmp_path.glob('*.tmp'))
    finally:
        CURRENT_BUILD.reset(token)


def test_working_positions_stream_in_one_query_and_remain_immutable(tmp_path):
    import pickle
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'position-stream'))
    try:
        with working_database() as db:
            db.execute('CREATE TABLE hits(candidate INTEGER,doc INTEGER,spans BLOB)')
            db.executemany('INSERT INTO hits VALUES(?,?,?)',
                           ((1, n, pickle.dumps([(n, n+2)])) for n in range(600, -1, -1)))
            positions = WorkingPositions(db, 1)
            statements = []
            db.set_trace_callback(statements.append)
            assert list(positions.items()) == [(n, ((n, n+2),)) for n in range(601)]
            assert len([s for s in statements if s.startswith('SELECT')]) == 1
            assert positions[34] == ((34, 36),)
            with pytest.raises(KeyError):
                positions[700]
            with pytest.raises(TypeError):
                positions[34] = ()
    finally:
        CURRENT_BUILD.reset(token)


def test_owner_batch_read_observes_cancellation_and_cleans_up(tmp_path):
    cancelled = False
    store = ArtifactStore(tmp_path, should_stop=lambda: cancelled)
    token = CURRENT_BUILD.set((store, 'cancel-batch'))
    @phrase_working_set
    def read():
        nonlocal cancelled
        owners = Owners(PHRASE_WORKSPACE.get())
        rows = owners.rows({n: [(0, 3)] for n in range(600)})
        assert next(rows) == (0, [(0, 3)], [])
        cancelled = True
        list(rows)
    try:
        with pytest.raises(InterruptedError):
            read()
        assert PHRASE_WORKSPACE.get() is None
        assert not list(tmp_path.glob('*.tmp'))
    finally:
        CURRENT_BUILD.reset(token)


def test_working_support_columns_are_lazy_ordered_and_match_complete_support(tmp_path):
    docs = [_Doc(norm=text, sender=str(n), ts=stamp, source_index=n)
            for n, (text, stamp) in enumerate([
                ('固定短语固定短语', 30), ('前面固定短语后面', 10), ('固定短语', 20)])]
    expected = _collect(docs, ['固定短语'])
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'lazy-support'))
    @phrase_working_set
    def collect():
        actual = _collect(docs, ['固定短语'])
        stamps, covers = actual['固定短语']['ts'], actual['固定短语']['cover']
        assert isinstance(stamps, WorkingSupportColumn)
        assert isinstance(covers, WorkingSupportColumn)
        statements = []
        PHRASE_WORKSPACE.get().set_trace_callback(statements.append)
        assert time_bounds(stamps) == (10, 30)
        assert not statements  # Bounds were computed during the initial scan.
        assert list(stamps) == [30, 10, 20]
        assert stamps[-1] == 20 and stamps[::-1] == (20, 10, 30)
        assert covers[0] == (.5, True)
        assert covers[1] == (.5, False)
        assert plain(actual) == plain(expected)
        with pytest.raises(IndexError):
            stamps[3]
        with pytest.raises(IndexError):
            covers[-4]
    try:
        collect()
        assert not list(tmp_path.glob('*.tmp'))
    finally:
        CURRENT_BUILD.reset(token)
