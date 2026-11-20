from collections.abc import Mapping, Sequence
from dataclasses import fields, is_dataclass
from types import SimpleNamespace

import pytest

from app.measure.artifacts import ArtifactStore, ColumnSequence, CURRENT_BUILD, close_readers
from app.measure.toolkit.meme_storage import (
    PHRASE_WORKSPACE, Owners, WorkingPositions, WorkingSupportColumn,
    phrase_working_set, working_database,
)
from app.measure.toolkit.memes import (
    MemeOptions, _Doc, _collect, _expression_ownership, _shared_expression_groups,
    build_stage1, mine_memes_cached,
)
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
def test_full_private_phrase_evidence_matches_memory_and_restart(tmp_path, minimum, monkeypatch):
    from app.measure.toolkit import meme_storage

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
    sender_queries = []
    read_sender_support = meme_storage.working_sender_support

    def counted(positions):
        sender_queries.append(positions.text)
        return read_sender_support(positions)

    monkeypatch.setattr(meme_storage, 'working_sender_support', counted)
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'private-parity'))
    def pairs(label, values):
        rows = store.indexed_rows('private-parity', label, values)
        return ColumnSequence(rows, 0), ColumnSequence(rows, 1)
    try:
        stage = build_stage1(messages, key_of=str, cut=segmenter.cut, pair_factory=pairs)
        actual = mine_memes_cached(stage, cut=segmenter.cut, options=options, retain_all=True)
        assert plain(actual) == plain(expected)
        assert sender_queries
        assert set(sender_queries) <= {row.text for row in actual.candidates}
        assert len(sender_queries) < actual.stats['candidates']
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
            def read():
                return [(index, spans, coverage.intervals) for index, spans, _, coverage in
                        owners.weighted_rows((index, spans, 1) for index, spans in positions.items())]

            actual = read()
            assert [row[0] for row in actual] == list(positions)
            assert all(row[2] == ((1, 4, 'owner'),) for row in actual)
            assert len([s for s in statements if s.startswith('SELECT')]) == 3
            statements.clear()
            assert read() == actual
            assert not statements

            owners.add(300, [(0, 5, 'new owner')])
            statements.clear()
            updated = read()
            assert len([s for s in statements if s.startswith('SELECT')]) == 1
            assert updated[299] == (300, positions[300], ((1, 4, 'owner'), (0, 5, 'new owner')))
            assert updated[:299] == actual[:299]
            assert updated[300:] == actual[300:]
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


@pytest.mark.parametrize('seed_family', [False, True])
@pytest.mark.parametrize('replay', [False, True])
def test_body_ownership_matches_independent_message_evidence(tmp_path, monkeypatch, seed_family, replay):
    core, partial = '星光格外明亮', '星光格外明'
    left, right = '今晚' + core + '照着山谷', '此刻' + core + '映着小河'
    mixed = left + '旁白' + core + core
    texts = [left, right, mixed, left, right, mixed, right, left] * 30
    docs = [_Doc(text, str(index % 17), (index * 37) % 89, index * 3)
            for index, text in enumerate(texts)]
    families = [dict(id='family', _memberEvidence={left: [dict(message=0, spans=[(0, len(left))])]})] if seed_family else []
    candidates = [core, partial, left, right, mixed[:2], '旁白' + core]

    def calculate():
        original = _collect(docs, candidates)
        retained, absorbed = _expression_ownership(
            docs, original, MemeOptions(), families, {'family': True} if seed_family else {})
        assert len(retained[left]['positions']) == texts.count(left) + texts.count(mixed) - int(seed_family)
        groups = _shared_expression_groups(docs, original, retained, absorbed)
        sender_order = {text: tuple(entry['sender_counts']) for text, entry in retained.items()}
        return plain(retained), plain(absorbed), groups, sender_order

    expected = calculate()
    assert expected[2]  # Exercise folding, not only the ownership pass.
    if replay:
        from app.measure.toolkit import memes
        monkeypatch.setattr(memes._ResidualSpans, 'limit', 0)
        monkeypatch.setattr(memes, '_MAX_PENDING_ABSORBED_PAIRS', 1)
    token = CURRENT_BUILD.set((ArtifactStore(tmp_path), 'body-ownership-parity'))
    try:
        assert phrase_working_set(calculate)() == expected
    finally:
        CURRENT_BUILD.reset(token)


def test_dense_interval_index_deduplicates_owners_and_never_joins_partial_ranges():
    from random import Random
    from app.measure.toolkit.meme_ownership import OwnerCoverage, SpanEnvelope

    rng = Random(23)
    intervals = [(start := rng.randrange(150), start + rng.randrange(1, 50), str(i % 11))
                 for i in range(180)]
    intervals += [(12, 16, 'same'), (12, 16, 'same'), (12, 19, 'other')]
    coverage = OwnerCoverage(intervals)
    envelope = SpanEnvelope((left, right) for left, right, _ in intervals)
    for left in range(-1, 170):
        for right in (left + 1, left + 15, left + 51):
            expected = {owner for start, end, owner in intervals if start <= left and right <= end}
            assert coverage.matching(left, right) == expected
            assert coverage.covers(left, right) == envelope.covers(left, right) == bool(expected)

    # Overlapping ranges don't establish containment by an individual interval.
    assert not SpanEnvelope([(0, 8), (3, 12)]).covers(1, 10)


def test_unrelated_literal_candidates_need_no_owner_reads_or_writes(tmp_path, monkeypatch):
    texts = ('甲乙丙丁', '秋冬春夏', '日月星辰')
    docs = [_Doc(text, str(index % 3), index, index)
            for index, text in enumerate(texts * 50)]
    expected, _ = _expression_ownership(
        docs, _collect(docs, texts), MemeOptions(), [], {})
    assert set(expected) == set(texts)

    def cannot_cover(*args):
        raise AssertionError('Unrelated literal candidates cannot own each other')

    monkeypatch.setattr(Owners, 'weighted_rows', cannot_cover)
    monkeypatch.setattr(Owners, 'add', cannot_cover)
    token = CURRENT_BUILD.set((ArtifactStore(tmp_path), 'unrelated-ownership'))
    try:
        @phrase_working_set
        def calculate():
            retained, absorbed = _expression_ownership(
                docs, _collect(docs, texts), MemeOptions(), [], {})
            assert plain(retained) == plain(expected)
            assert not absorbed
        calculate()
    finally:
        CURRENT_BUILD.reset(token)


def test_absorbed_body_summary_is_exact_with_cache_and_oversized_rows(tmp_path):
    from app.measure.toolkit.meme_storage import EvidenceFacts

    token = CURRENT_BUILD.set((ArtifactStore(tmp_path), 'absorption-facts'))
    try:
        with working_database() as db:
            db.execute('CREATE TABLE body_senders(body,sender,weight,first_ts,last_ts)')
            db.executemany('INSERT INTO body_senders VALUES(?,?,?,?,?)', [
                (1, 'a', 2, -5, 6), (1, 'b', 3, 0, 12), (2, 'a', 4, 1, 20)])
            facts = EvidenceFacts((), body_db=db)
            facts.body_cache.limit = 450  # One author fits, two authors need streaming.
            statements = []
            db.set_trace_callback(statements.append)
            expected = dict(text='表达', n=9, senders=2, occurrences=14, first_ts=-5, last_ts=20)
            assert facts.summarize('表达', iter([(1, 2), (2, 1)])) == expected
            statements.clear()
            assert facts.summarize('表达', iter([(2, 1), (1, 2)])) == expected
            assert any('WHERE body IN (1)' in sql for sql in statements)
            assert all('WHERE body IN (2)' not in sql for sql in statements)
    finally:
        CURRENT_BUILD.reset(token)


@pytest.mark.parametrize('stride', [1, 11])
def test_working_positions_stream_in_one_query_and_remain_immutable(tmp_path, stride):
    docs = [_Doc('甲固定短语固定短语' if n % (stride * 2) == 0 else
                 '固定短语' if n % stride == 0 else '无关正文', 'sender', n)
            for n in range(601)]
    expected = _collect(docs, ['固定短语'])['固定短语']['positions']
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'position-stream'))
    @phrase_working_set
    def check():
        positions = _collect(docs, ['固定短语'])['固定短语']['positions']
        assert isinstance(positions, WorkingPositions)
        statements = []
        positions.db.set_trace_callback(statements.append)
        assert list(positions.items()) == [(n, tuple(spans)) for n, spans in expected.items()]
        assert len([s for s in statements if s.startswith('SELECT')]) == 1
        assert positions[0] == ((1, 5), (5, 9))
        with pytest.raises(KeyError):
            positions[700]
        with pytest.raises(TypeError):
            positions[0] = ()
    try:
        check()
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
        rows = owners.weighted_rows((n, [(0, 3)], 1) for n in range(600))
        index, spans, weight, coverage = next(rows)
        assert (index, spans, weight) == (0, [(0, 3)], 1)
        assert not coverage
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
