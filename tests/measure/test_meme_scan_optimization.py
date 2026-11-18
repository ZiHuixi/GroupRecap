from array import array
from collections import Counter
import random
import pytest
from collections.abc import Mapping, Sequence

from app.measure.artifacts import ArtifactStore, ColumnSequence, CURRENT_BUILD, SelectedRows, aligned_columns
from app.measure.toolkit.memes import MemeOptions, MemeStage1, _Doc, _stage_a2, _TokenDocs, cjk_ratio_ok


def test_selected_document_views_read_once_and_survive_restart(tmp_path):
    store = ArtifactStore(tmp_path)
    expected = [(_Doc('测试正文' + '长' * n, str(n), n, n), ('测试', str(n))) for n in range(12)]
    rows = store.indexed_rows('test', 'pairs', expected)
    stage = MemeStage1(ColumnSequence(rows, 0), ColumnSequence(rows, 1))
    docs, tokens = stage.narrow(MemeOptions(min_len=7, doc_cap=12))
    selected = [row for row in expected if 7 <= len(row[0].norm) <= 12]
    assert isinstance(docs.rows, SelectedRows)
    assert list(aligned_columns(docs, tokens)) == selected
    assert docs[0] == selected[0][0] and docs[-1] == selected[-1][0]
    store.save('selection', (docs, tokens))
    restored, _charge = store.load('selection')
    assert list(aligned_columns(*restored)) == selected
    assert not list(SelectedRows(rows, array('q')))
    all_docs, _tokens = stage.narrow(MemeOptions(min_len=4, doc_cap=300))
    assert all_docs.rows is rows


def test_aligned_columns_use_one_underlying_iteration():
    class Rows:
        reads = 0
        def __iter__(self):
            for n in range(100):
                self.reads += 1
                yield n, str(n)
    rows = Rows()
    assert list(aligned_columns(ColumnSequence(rows, 0), ColumnSequence(rows, 1))) == [(n, str(n)) for n in range(100)]
    assert rows.reads == 100


def test_projected_stage_documents_preserve_cleaning_bounds_and_source_indices(tmp_path):
    from dataclasses import replace
    from types import SimpleNamespace
    from app.measure.toolkit.memes import build_stage1, stage_row_charge
    from app.measure.toolkit.text_clean import strip_urls
    messages = [SimpleNamespace(text=text, sender=str(index), timestamp_ms=index,
                                image_count=index == 2)
                for index, text in enumerate(('https://example.com一条聊天正文', '', '带图的消息正文',
                                              '同上', 'https://example.com一条聊天正文', '不同长度的聊天正文'))]
    options = MemeOptions(min_len=5, doc_cap=6)
    expected = build_stage1((SimpleNamespace(**dict(vars(message), text=strip_urls(message.text)))
                             for message in messages), key_of=str, cut=list)
    store = ArtifactStore(tmp_path)
    def pages(label, values):
        rows = store.rows('projected', label, values, force=True, row_charge=stage_row_charge)
        return ColumnSequence(rows, 0), ColumnSequence(rows, 1)
    calls = []
    def cut(text):
        calls.append(text)
        return list(text)
    actual = build_stage1(messages, key_of=str, cut=cut, options=options, strip_input_urls=True,
                          narrow=True, pair_factory=pages)
    assert list(aligned_columns(*actual.narrow(options))) == list(aligned_columns(*expected.narrow(options)))
    assert actual.messages == expected.messages == 6
    assert [doc.source_index for doc in actual.docs] == [0, 4]
    assert list(doc.sender for doc in actual.docs) == ['0', '4']
    assert calls == ['一条聊天正文']
    with pytest.raises(ValueError, match='different length bounds'):
        actual.narrow(replace(options, doc_cap=7))


def test_weighted_scan_cancellation_removes_scratch(tmp_path):
    from app.measure.toolkit.meme_storage import weighted_tokens
    store = ArtifactStore(tmp_path, should_stop=lambda: True)
    token = CURRENT_BUILD.set((store, 'cancel'))
    try:
        with pytest.raises(InterruptedError):
            with weighted_tokens([(('测试',), None)] * 5000):
                pass
        assert not list(tmp_path.glob('*.tmp'))
    finally:
        CURRENT_BUILD.reset(token)


def test_disk_support_collection_does_not_point_query_each_document(tmp_path):
    from app.measure.toolkit.memes import _collect
    values = [_Doc(text, str(n % 5), n, n) for n, text in enumerate(
        ['今天测试成功', '测试成功测试成功', '没有命中', '今天测试成功'] * 20)]
    candidates = ['今天测试成功', '测试成功', '没有命中', '缺失表达']
    expected = _collect(values, candidates)
    class SequentialOnly:
        def __iter__(self):
            return iter(values)
        def __getitem__(self, key):
            raise AssertionError('support collection performed a random document query')
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'support'))
    def plain(value):
        if isinstance(value, Mapping):
            return {key: plain(row) for key, row in value.items()}
        if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
            return [plain(row) for row in value]
        return value
    try:
        assert plain(_collect(SequentialOnly(), candidates)) == plain(expected)
    finally:
        CURRENT_BUILD.reset(token)


def test_weighted_candidate_discovery_matches_exhaustive_message_counts(tmp_path):
    rng = random.Random(51)
    opt = MemeOptions(min_count=3, min_len=2, max_len=30, max_tokens=8)
    for case in range(6):
        unique = [tuple(rng.choices(('今天', '大家', '测试', '工作', 'AI', '😀'), k=rng.randrange(1, 14))) for _ in range(30)]
        tokens = [rng.choice(unique) for _ in range(400)]
        # Oracle enumerates every n-gram without the implementation's prefix pruning.
        counts = Counter()
        for row in tokens:
            for k in range(2, opt.max_tokens + 1):
                counts.update(set(tuple(row[i:i+k]) for i in range(len(row)-k+1)))
        expected = {}
        for gram, count in counts.items():
            text = ''.join(gram)
            if count >= opt.min_count and opt.min_len <= len(text) <= opt.max_len and cjk_ratio_ok(text, opt.min_cjk_ratio):
                expected[text] = max(expected.get(text, 0), count)
        docs = [_Doc(''.join(row), str(n % 7), n, n) for n, row in enumerate(tokens)]
        token_counts = Counter()
        assert _stage_a2(docs, [], None, opt, _TokenDocs(tokens, docs), token_counts) == expected
        assert token_counts == Counter(token for row in tokens for token in set(row))
        store = ArtifactStore(tmp_path / str(case))
        token = CURRENT_BUILD.set((store, 'weighted'))
        try:
            actual = _stage_a2(docs, [], None, opt, _TokenDocs(tokens, docs))
            assert actual == expected
            assert not list(store.root.glob('*.tmp'))
        finally:
            CURRENT_BUILD.reset(token)
