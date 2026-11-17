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


def test_weighted_tokens_match_repeated_messages_and_integer_storage(tmp_path):
    import sqlite3
    memory = MemoryCounts()
    tokens = ('甲词', '乙词', '丙词')
    memory.update_tokens('p', tokens, 9)
    memory.update_tokens('p', ('乙词', '丁词'), 4)
    memory.update_tokens('empty', (), 3)
    expected = memory.freeze(str)
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'weighted'))
    db = sqlite3.connect(':memory:')
    try:
        disk = DiskCounts(db)
        disk.update_tokens('p', tokens, 9)
        disk.update_tokens('p', ('乙词', '丁词'), 4)
        disk.update_tokens('empty', (), 3)
        assert {row[0] for row in db.execute('SELECT typeof(pid) FROM counts')} <= {'integer'}
        actual = disk.freeze(str)
        assert plain(actual) == plain(expected)
        assert list(actual['p']) == list(expected['p'])
        assert actual.summary('p') == expected.summary('p')
        assert len(list(tmp_path.glob('*.pairs.sqlite3'))) == 1
        assert not list(tmp_path.glob('*.mapping.sqlite3'))
    finally:
        db.close()
        CURRENT_BUILD.reset(token)
        close_readers()


def test_specialized_pairs_restore_after_cache_directory_move(tmp_path):
    import shutil
    from app.measure.datasets.pair_counts import personal_pair_counts
    source = tmp_path/'source'
    store = ArtifactStore(source)
    token = CURRENT_BUILD.set((store, 'move'))
    try:
        with personal_pair_counts() as counts:
            counts.update_tokens('p', ('甲词', '乙词', '丙词'), 2)
            counts.update('empty', ())
            result = counts.freeze(str)
        expected = plain(result)
        expected_summary = result.summary('p')
        store.save('result', result)
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()
    destination = tmp_path/'destination'
    shutil.move(str(source), str(destination))
    loaded, _ = ArtifactStore(destination).load('result')
    assert plain(loaded) == expected
    assert loaded.rows.path.parent == destination
    assert loaded.summary('p') == expected_summary
    assert loaded['p'][('甲词', '乙词')] == 2
    assert loaded.summary('empty') is None and loaded.summary('missing') is None
    with pytest.raises(KeyError): loaded['missing']
    close_readers()


def test_pair_seal_failure_never_publishes_partial_file(tmp_path, monkeypatch):
    from app.measure.datasets.pair_counts import personal_pair_counts
    import app.measure.datasets.pair_counts as module
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'failure'))
    monkeypatch.setattr(module.os, 'replace', lambda *args: (_ for _ in ()).throw(OSError('synthetic')))
    try:
        with pytest.raises(OSError):
            with personal_pair_counts() as counts:
                counts.update_tokens('p', ('甲词', '乙词'))
                counts.freeze(str)
        assert not list(tmp_path.glob('*.tmp'))
        assert not list(tmp_path.glob('*.pairs.sqlite3'))
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()


def test_corrupt_specialized_pair_file_invalidates_source_head(tmp_path):
    from app.measure.datasets.pair_counts import personal_pair_counts
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'corrupt'))
    try:
        with personal_pair_counts() as counts:
            counts.update_tokens('p', ('甲词', '乙词'))
            result = counts.freeze(str)
        store.save('result', result)
        close_readers()
        result.rows.path.write_bytes(b'synthetic corruption')
        assert store.load('result') is None
        assert not list(tmp_path.glob('*.source.zst'))
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()


def test_specialized_pair_iteration_observes_cancellation(tmp_path):
    from app.measure.datasets.pair_counts import personal_pair_counts
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'read-cancel'))
    try:
        with personal_pair_counts() as counts:
            counts.update_tokens('p', tuple(str(n) for n in range(30)))
            result = counts.freeze(str)
        rows = result['p']
        store.should_stop = lambda: True
        with pytest.raises(InterruptedError): list(rows.items())
        with pytest.raises(InterruptedError): list(result.items())
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()


@pytest.mark.parametrize('weight', (0, -1, True, 1.5))
def test_weighted_pairs_reject_invalid_counts(weight):
    with pytest.raises(ValueError): MemoryCounts().update_tokens('p', ('a', 'b'), weight)


@pytest.mark.parametrize('disk', (False, True))
def test_weighted_sets_preserve_all_pairs_order_collisions_and_empty_people(tmp_path, disk):
    import random
    from app.measure.datasets.pair_groups import weighted_personal_rows
    from app.measure.datasets.pair_counts import personal_pair_counts
    randomizer = random.Random(2301)
    patterns = [(), ('single',), ('a','b'), ('a','c','d'), ('b','c'), ('c','d')]
    source = [(str(randomizer.randrange(8)), randomizer.choice(patterns)) for _ in range(9000)]
    expected = MemoryCounts()
    label = lambda word: 'alias' if word in ('a','c') else word
    for pid,tokens in source: expected.update_tokens(pid,tokens)
    expected = expected.freeze(label)
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store,'weighted-sets')) if disk else None
    scans = []
    def rows():
        for row in source:
            scans.append(None)
            yield row
    try:
        with personal_pair_counts() as actual:
            with weighted_personal_rows(rows()) as grouped:
                groups = list(grouped)
                assert len(groups) <= len(patterns)*8
                assert sum(n for _,_,n in groups) == len(source)
                for pid,tokens,n in groups: actual.update_tokens(pid,tokens,n)
            actual = actual.freeze(label)
        assert len(scans) == len(source)
        assert list(actual) == list(expected)
        assert plain(actual) == plain(expected)
        for pid in actual:
            assert list(actual[pid].items()) == list(expected[pid].items())
            assert actual.summary(pid) == expected.summary(pid)
        assert not list(tmp_path.glob('*.tmp'))
    finally:
        if token is not None: CURRENT_BUILD.reset(token)
        close_readers()


def test_weighted_sets_cancel_and_release_scratch(tmp_path):
    from app.measure.datasets.pair_groups import weighted_personal_rows
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store,'cancel-sets'))
    def rows():
        yield 'p', ('a','b')
        store.should_stop = lambda: True
        for _ in range(500): yield 'p', ('c','d')
    try:
        with pytest.raises(InterruptedError):
            with weighted_personal_rows(rows()): pytest.fail('partial sets escaped cancellation')
        assert not list(tmp_path.glob('*.tmp'))
    finally:
        CURRENT_BUILD.reset(token)
