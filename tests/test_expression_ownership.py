"""Expression ownership follows observed positions, never substring totals."""
from types import SimpleNamespace

from app.measure.toolkit.memes import (
    MemeOptions, _Doc, _collect, _expression_ownership, _shared_expression_groups, mine_memes,
)


BASE = 1_800_000_000_000


def _docs(texts):
    return [_Doc(norm=text, sender='person-%d' % (index % 4),
                 ts=BASE + index * 86_400_000, source_index=index)
            for index, text in enumerate(texts)]


def _ownership(texts, candidates, **options):
    docs = _docs(texts)
    support, absorbed = _expression_ownership(
        docs, _collect(docs, candidates), MemeOptions(**options), [], {})
    return docs, support, absorbed


def test_distinct_complete_expressions_keep_their_reusable_shared_trunk():
    first, second, fragment = '今晚星光格外明亮', '此刻星光格外明亮', '星光格外明亮'
    _, support, absorbed = _ownership([first] * 6 + [second] * 8,
                                     [first, second, fragment])
    assert set(support) == {first, second, fragment}
    assert support[fragment]['n'] == 14
    assert absorbed[first] == [dict(text=fragment, n=6, senders=4, occurrences=6,
                                   first_ts=BASE, last_ts=BASE + 5 * 86_400_000)]
    assert absorbed[second][0]['n'] == 8
    assert sum(row['n'] for rows in absorbed.values() for row in rows) == 14


def test_internal_fragments_still_belong_to_the_single_shared_trunk():
    first, second, trunk, fragment = ('今晚星光格外明亮', '此刻星光格外明亮',
                                      '星光格外明亮', '星光格外明')
    _, support, absorbed = _ownership([first] * 6 + [second] * 8,
                                     [first, second, trunk, fragment])
    assert support[trunk]['n'] == 14
    assert fragment not in support
    assert absorbed[trunk][0]['text'] == fragment
    assert absorbed[trunk][0]['n'] == 14


def test_one_dominant_owner_prevents_minor_variants_from_reviving_fragments():
    first, second, fragment = '今晚星光格外明亮', '此刻星光格外明亮', '星光格外明亮'
    _, support, _ = _ownership([first] * 60 + [second] * 6,
                               [first, second, fragment])
    assert fragment not in support


def test_independent_messages_recompute_people_dates_and_personal_attribution():
    whole, fragment = '今晚星光格外明亮', '星光格外明亮'
    docs, support, absorbed = _ownership([whole] * 8 + [fragment] * 6,
                                       [whole, fragment])
    row = support[fragment]
    assert row['n'] == row['occurrences'] == row['docHits'] == 6
    assert row['ts'] == [doc.ts for doc in docs[8:]]
    assert row['sender_counts'] == {'person-0': 2, 'person-1': 2, 'person-2': 1, 'person-3': 1}
    assert sum(row['sender_counts'].values()) == row['n']
    assert row['cover'] == [(1., True)] * 6
    assert absorbed[whole][0]['n'] == 8


def test_independent_occurrence_in_the_same_message_survives_without_subtraction():
    whole, fragment = '今晚星光格外明亮', '星光格外明亮'
    texts = [whole + '旁白' + fragment + fragment] * 6
    _, support, absorbed = _ownership(texts, [whole, fragment])
    assert support[whole]['n'] == support[fragment]['n'] == 6
    assert support[fragment]['occurrences'] == 12
    assert absorbed[whole][0]['n'] == absorbed[whole][0]['occurrences'] == 6


def test_equal_sender_timestamps_do_not_merge_distinct_messages():
    whole, fragment = '今晚星光格外明亮', '星光格外明亮'
    docs = _docs([whole] * 6 + [fragment] * 6)
    for doc in docs:
        doc.sender, doc.ts = 'same', BASE
    support, _ = _expression_ownership(
        docs, _collect(docs, [whole, fragment]), MemeOptions(), [], {})
    assert support[fragment]['n'] == 6
    assert support[fragment]['sender_counts'] == {'same': 6}


def test_subthreshold_outer_expression_cannot_swallow_an_independent_candidate():
    longer, whole, fragment = '此刻今晚星光格外明亮', '今晚星光格外明亮', '星光格外明亮'
    _, support, absorbed = _ownership([longer] * 5 + [whole] * 6 + [fragment] * 6,
                                     [longer, whole, fragment])
    assert longer not in support
    assert support[whole]['n'] == 11
    assert support[fragment]['n'] == 6
    assert absorbed[whole][0]['n'] == 11


def test_partial_overlap_is_not_containment():
    left, right = '今晚星光格外明亮', '格外明亮照着远山'
    _, support, absorbed = _ownership(['今晚星光格外明亮照着远山'] * 6, [left, right])
    assert support[left]['n'] == support[right]['n'] == 6
    assert not absorbed


def test_repeated_complete_sentence_is_preserved_beyond_the_phrase_window():
    whole = '今天我们继续沿着山间的小路去寻找从来没有见过的风景'
    messages = [SimpleNamespace(text=doc.norm, sender=doc.sender, timestamp_ms=doc.ts)
                for doc in _docs([whole] * 8)]
    result = mine_memes(messages, key_of=str, cut=list,
                        options=MemeOptions(max_len=8, max_tokens=8))
    assert [row.text for row in result.candidates] == [whole]
    assert result.candidates[0].count == result.candidates[0].occurrences == 8
    assert result.candidates[0].self_ratio == result.candidates[0].end_ratio == 1.
    assert result.candidates[0].contains
    assert not result.suppressed
    assert sum(result.candidate_usage[whole].values()) == 8


def test_independent_phrase_remains_a_peer_after_score_ordering():
    whole, fragment = '今晚星光格外明亮', '星光格外明亮'
    messages = [SimpleNamespace(text=doc.norm, sender=doc.sender, timestamp_ms=doc.ts)
                for doc in _docs([whole] * 8 + [fragment] * 6)]
    result = mine_memes(messages, key_of=str, cut=list,
                        options=MemeOptions(max_tokens=15))
    rows = {row.text: row for row in result.candidates}
    assert rows[whole].count == 8
    assert rows[fragment].count == 6
    assert rows[fragment].first_ts == BASE + 8 * 86_400_000
    assert rows[fragment].last_ts == BASE + 13 * 86_400_000
    assert rows[fragment].senders == 4
    assert sum(result.candidate_usage[fragment].values()) == 6
    assert not result.suppressed


def test_shared_expression_collects_complete_bodies_without_adding_support():
    from app.measure.datasets.culture import CultureDataset
    from app.measure.metric_culture import candidate_use

    core = '星光格外明亮'
    texts = ['今晚' + core + '照着北方的山谷'] * 6 + ['此刻' + core + '映着南方的小河'] * 8
    messages = [SimpleNamespace(text=doc.norm, sender=doc.sender, timestamp_ms=doc.ts)
                for doc in _docs(texts)]
    result = mine_memes(messages, key_of=str, cut=list,
                        options=MemeOptions(max_tokens=15))
    rows = [row for row in result.candidates if core in row.text]
    assert len(rows) == 1
    candidate = rows[0]
    assert candidate.text == core
    assert candidate.source == 'shared'
    assert candidate.count == candidate.occurrences == 14
    assert sum(result.candidate_usage[core].values()) == 14
    assert {row['text'] for row in candidate.variants} == set(texts)
    assert {row['count'] for row in candidate.variants} == {6, 8}
    assert set(texts) <= {row['text'] for row in candidate.contains}
    assert all(set(row) == {'text', 'count'} for row in candidate.variants)
    assert all(set(row) == {'text', 'n', 'senders', 'occurrences', 'first_ts', 'last_ts'}
               for row in candidate.contains)
    culture_rows = tuple((doc.sender, doc.ts, len(doc.norm), doc.norm, 0) for doc in _docs(texts))
    dataset = CultureDataset.build(result, culture_rows, 'meme')
    published, = (row for row in dataset.candidates if row['text'] == core)
    assert published['count'] == 14
    assert sum(dataset.usage[core].values()) == 14
    assert 'variants' not in published
    assert candidate_use(dataset)['evidence']['有字面变体'] == 0
    assert len({row['text'] for row in candidate.contains}) == len(candidate.contains)


def test_shared_group_requires_every_expansion_position_not_just_message_overlap():
    core, whole = '星光格外明亮', '今晚星光格外明亮'
    docs = _docs([whole + '旁白' + core] * 6)
    original = _collect(docs, [whole, core])
    retained = {text: dict(entry) for text, entry in original.items()}
    retained[core]['shared_trunk'] = True
    # The retained core is the independent occurrence after the aside.
    retained[core]['positions'] = {index: [spans[-1]]
                                   for index, spans in original[core]['positions'].items()}
    from collections import defaultdict
    groups = _shared_expression_groups(docs, original, retained, defaultdict(list))
    assert not groups
    assert whole in retained


def test_arbitrary_short_phrase_cannot_collect_containing_sentences():
    core, whole = '星光格外明亮', '今晚星光格外明亮'
    docs = _docs([whole] * 6)
    original = _collect(docs, [whole, core])
    retained = {text: dict(entry) for text, entry in original.items()}
    from collections import defaultdict
    assert not _shared_expression_groups(docs, original, retained, defaultdict(list))
    assert set(retained) == {whole, core}


def test_shared_group_bounds_examples_and_does_not_expand_the_core_message_union():
    core = '星光格外明亮'
    texts = [core + str(index) for index in range(30)]
    docs = _docs(texts)
    original = _collect(docs, [core, *texts])
    retained = {text: dict(entry) for text, entry in original.items()}
    retained[core]['shared_trunk'] = True
    from collections import defaultdict
    groups = _shared_expression_groups(docs, original, retained, defaultdict(list))
    assert list(retained) == [core]
    assert len(groups[core]) == 24
    assert retained[core]['n'] == 30
    assert all(core in variant['text'] for variant in groups[core])


def test_window_entering_a_core_is_absorbed_only_at_its_verified_expansion_positions():
    from collections import defaultdict
    core, window = '星光格外明亮', '今晚星光格外'
    bodies = ['今晚' + core + '照着北方山谷', '此刻' + core + '映着南方小河']
    texts = [bodies[0]] * 6 + [bodies[1]] * 6
    docs = _docs(texts)
    original = _collect(docs, [core, window, *bodies])
    retained = {text: dict(entry) for text, entry in original.items()}
    retained[core]['shared_trunk'] = True
    _shared_expression_groups(docs, original, retained, defaultdict(list))
    assert set(retained) == {core}
    # An extra window in the same messages, outside the core and its verified
    # expansion, proves independent use and must keep the window as a peer.
    docs = _docs([text + '旁白' + window for text in texts])
    original = _collect(docs, [core, window, *bodies])
    retained = {text: dict(entry) for text, entry in original.items()}
    retained[core]['shared_trunk'] = True
    _shared_expression_groups(docs, original, retained, defaultdict(list))
    assert set(retained) == {core, window}


def test_other_phrase_in_an_expansion_cannot_be_absorbed_through_cooccurrence():
    from collections import defaultdict
    core, other = '星光格外明亮', '远处山谷回声'
    bodies = ['今晚' + core + other, '此刻' + core + '流向南方小河']
    docs = _docs([bodies[0]] * 6 + [bodies[1]] * 6)
    original = _collect(docs, [core, other, *bodies])
    retained = {text: dict(entry) for text, entry in original.items()}
    retained[core]['shared_trunk'] = True
    _shared_expression_groups(docs, original, retained, defaultdict(list))
    assert set(retained) == {core, other}
