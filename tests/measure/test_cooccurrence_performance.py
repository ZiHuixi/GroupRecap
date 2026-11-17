"""Exact pair facts survive batching, label collisions and cache restart."""
from collections import Counter
from collections.abc import Mapping, Sequence
from types import SimpleNamespace

import pytest

from app.measure.artifacts import ArtifactStore, CURRENT_BUILD, close_readers
from app.measure.datasets.pair_counts import DiskCounts, MemoryCounts, PersonalPairs
from app.measure.metric_language import cooccurrence


def plain(value):
    if isinstance(value, Mapping):
        return {key: plain(row) for key, row in value.items()}
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return tuple(plain(row) for row in value)
    return value


def expected_summary(rows):
    if not rows:
        return None
    pair, count = min(rows.items(), key=lambda row: (-row[1], row[0]))
    return pair, count, len(rows)


def test_disk_labels_are_resolved_once_and_all_pairs_keep_dict_order(tmp_path):
    # Above the old label LRU: revisiting keys in a different edge ordering must
    # not trigger another compressed lookup per edge. No source pair is dropped.
    import sqlite3
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'distinct-labels'))
    db = sqlite3.connect(':memory:')
    lookups = Counter()
    def label(word):
        lookups[word] += 1
        return word.upper()
    try:
        counts = DiskCounts(db)
        source = [('w'+str(i), 'z'+str(i%3)) for i in range(17000)]
        counts.update('person', source)
        counts.update('person', reversed(source))
        counts.update('empty', ())
        actual = counts.freeze(label)
        expected = {(a.upper(), b.upper()): 2 for a,b in source}
        assert list(actual['person'].items()) == list(expected.items())
        assert list(actual) == ['person', 'empty']
        assert actual.summary('person') == expected_summary(expected)
        assert actual.summary('empty') is None and not actual['empty']
        assert len(lookups) == 17003 and set(lookups.values()) == {1}
    finally:
        db.close()
        CURRENT_BUILD.reset(token)
        close_readers()


def test_alias_collisions_keep_first_position_and_last_count_not_sum(tmp_path):
    import sqlite3
    memory = MemoryCounts()
    source = [('first', 'target'), ('middle', 'target'), ('last', 'target'), ('last', 'target')]
    label = lambda word: 'same' if word in ('first', 'last') else word
    memory.update('p', source)
    memory.update('empty', ())
    expected = memory.freeze(label)
    assert list(expected['p'].items()) == [(('same', 'target'), 2), (('middle', 'target'), 1)]
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'collision'))
    db = sqlite3.connect(':memory:')
    try:
        disk = DiskCounts(db)
        disk.update('p', source[:2])
        disk.flush()
        disk.update('p', source[2:])
        disk.update('empty', ())
        actual = disk.freeze(label)
        assert plain(actual) == plain(expected)
        assert list(actual['p'].items()) == list(expected['p'].items())
        assert actual.summary('p') == expected.summary('p')
        store.save('collision-result', actual)
    finally:
        CURRENT_BUILD.reset(token)
        db.close()
        close_readers()
    restored, _ = ArtifactStore(tmp_path).load('collision-result')
    assert isinstance(restored, PersonalPairs)
    assert plain(restored) == plain(expected)
    assert restored.summary('p') == expected.summary('p')
    assert not list(tmp_path.glob('*.tmp'))


def test_metric_all_pairs_and_exact_summary_survive_close_and_restart(tmp_path):
    words = tuple('词'+str(i) for i in range(95))
    dataset = SimpleNamespace(rows=[('p', 1, '', words), ('p', 2, '', words),
        ('q', 3, '', ('AI', '工具', '测试')), ('empty', 4, '', ())], word_labels={'ai': 'AI'})
    frequencies = [(word, 2) for word in words]+[('AI', 1), ('工具', 1), ('测试', 1)]
    expected = cooccurrence(dataset, frequencies=frequencies, top=10)
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'metric-all-pairs'))
    try:
        actual = cooccurrence(dataset, frequencies=frequencies, top=10)
        assert plain(actual) == plain(expected)
        for pid in expected[4]:
            assert actual[4].summary(pid) == expected_summary(expected[4][pid])
        store.save('metric-complete', actual)
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()
    restored, _ = ArtifactStore(tmp_path).load('metric-complete')
    assert plain(restored) == plain(expected)
    assert len(restored[4]['p']) == 4465
    assert restored[4].summary('p') == expected_summary(expected[4]['p'])
    assert restored[4].summary('missing') is None
    close_readers()


def test_personal_recipe_reads_summary_without_loading_any_pair_rows(monkeypatch):
    import app.measure.recipe_topic as domain
    class SummaryOnly:
        def summary(self, pid):
            return (('甲词', '乙词'), 7, 1000000) if pid == 'p' else None
        def get(self, *args):
            raise AssertionError('Personal reading must not deserialize full pair mappings')
    captured = {}
    def projection(ctx, out, own, **kwargs):
        captured['p'], captured['empty'] = own('p'), own('empty')
    monkeypatch.setattr(domain, 'write_projection', projection)
    domain.topic_recipe('cooccur', (frozenset(), {}, {}, 0, SummaryOnly()),
        SimpleNamespace(param=lambda key: 5), None)
    assert captured['p'] == (7, '「甲词 + 乙词」同条 7 次',
                             {'left': '甲词', 'right': '乙词', 'pairs': 1000000}, 7)
    assert captured['empty'] is None


def test_label_phase_cancellation_closes_scratch_and_never_returns_partial_metric(tmp_path):
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'cancel-labels'))
    class Labels(dict):
        def get(self, key, default=None):
            store.should_stop = lambda: True
            return key
    try:
        dataset = SimpleNamespace(rows=[('p',1,'',('甲词','乙词','丙词'))], word_labels=Labels(dummy=1))
        with pytest.raises(InterruptedError):
            cooccurrence(dataset, frequencies=(('甲词',1),('乙词',1)), top=2)
        assert not list(tmp_path.glob('*.tmp'))
        assert not list(tmp_path.glob('*.source.zst'))
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()
