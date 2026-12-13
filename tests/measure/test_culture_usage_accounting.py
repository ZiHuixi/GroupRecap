"""Personal counts must use the same eligible messages as candidate admission."""
from types import SimpleNamespace

from app.measure.metric_culture import candidate_use
from app.measure.recipe_culture import culture_recipe
from app.measure.emit import Emit
from app.declare.registry import ITEMS_BY_ID


def test_authoritative_usage_does_not_rematch_ineligible_or_unnormalized_text():
    dataset = SimpleNamespace(
        mode="meme",
        candidates=({"text": "今天猫猫真可爱", "count": 2, "verdict": "梗"},),
        suppressed=(), stats={}, verdicts={"梗": 1},
        rows=(("a", 1, 8, "今天，猫猫真可爱！", 0),
              ("a", 2, 8, "今天猫猫真可爱", 0),
              ("b", 3, 8, "今天猫猫真可爱", 1)),
        usage={"今天猫猫真可爱": {"a": 2}},
    )
    result = candidate_use(dataset)
    assert result["best"]["a"] == ("今天猫猫真可爱", 2)
    assert "b" not in result["best"]
    assert sum(row[1] for row in result["best"].values()) == 2


def test_empty_authoritative_entry_is_not_repopulated_by_fallback():
    dataset = SimpleNamespace(
        mode="meme", candidates=({"text": "空证据", "count": 0, "verdict": "梗"},),
        suppressed=(), stats={}, verdicts={}, rows=(("a", 1, 3, "空证据", 0),),
        usage={"空证据": {}},
    )
    assert not candidate_use(dataset)["best"]


def test_numeric_samples_survive_authoritative_usage_without_double_counts():
    dataset = SimpleNamespace(
        mode="numeric", candidates=({"text": "666", "count": 1},),
        suppressed=(), stats={}, verdicts={}, rows=(("a", 1, 5, "真好666", 0),),
        usage={"666": {"a": 1}},
    )
    result = candidate_use(dataset)
    assert result["best"]["a"] == ("666", 1)
    assert result["examples"]["666"] == ("真好666",)


def test_complete_usage_avoids_a_second_scan_of_the_message_corpus():
    class UnneededRows:
        def __iter__(self):
            raise AssertionError('Complete mining evidence already supplies personal counts')

    dataset = SimpleNamespace(
        mode="meme", candidates=({"text": "固定表达", "count": 2, "verdict": "梗"},),
        suppressed=(), stats={}, verdicts={}, rows=UnneededRows(),
        usage={"固定表达": {"a": 2}},
    )
    assert candidate_use(dataset)["best"]["a"] == ("固定表达", 2)


def _evidence_dataset():
    labels = ("梗", "通用短语", "接龙", "模板", "长尾")
    return SimpleNamespace(
        mode="meme",
        candidates=tuple(dict(text="合格表达%d" % index, count=4, senders=2,
                              days=2, reuse_episodes=2, verdict=label,
                              variants=[dict(text="原文甲%d" % index, count=2),
                                        dict(text="原文乙%d" % index, count=2)])
                         for index, label in enumerate(labels)),
        suppressed=({"text": "已被所有权抑制", "count": 8, "verdict": "模板"},),
        stats={"candidates": 5, "verdictCounts": {"梗": 1}},
        verdicts={label: 1 for label in labels},
        rows=(("a", 1, 1, "已被所有权抑制", 0),),
        usage={"合格表达%d" % index: {"a": 1, "b": 3} for index in range(5)},
    )


def _render(item_id, metric):
    ctx = SimpleNamespace(keys_of=lambda: ("a", "b", "c"),
                          sort_key=lambda pid: pid, count_of=lambda pid: 20)
    out = Emit(ITEMS_BY_ID[item_id], ("a", "b", "c"))
    culture_recipe(item_id.split(".")[1], metric, ctx, out)
    return out.commit()[0]


def test_diagnostic_verdict_never_excludes_qualified_candidates_or_their_usage():
    result = candidate_use(_evidence_dataset())
    assert len(result["shown"]) == 5
    assert result["personal_totals"] == {"a": 5, "b": 5}
    assert "已被所有权抑制" not in {row["text"] for row in result["shown"]}
    hot = _render("meme.hot", result)
    assert len(hot["main"]["rows"]) == 5
    assert hot["personal"]["rows"]["a"]["v"] == 1
    assert hot["personal"]["rows"]["b"]["v"] == 3
    assert sum(row["count"] for row in result["personal_top"]["a"]) == 5
    assert "verdict" not in str(hot)
    stats = _render("meme.stats", result)
    assert "verdict" not in str(stats)


def test_usage_overview_counts_overlapping_group_evidence_and_actual_personal_use():
    result = candidate_use(_evidence_dataset())
    assert result["evidence"] == {"多人使用": 5, "跨日使用": 5,
                                  "多轮复用": 5, "有字面变体": 5}
    overview = _render("meme.verdicts", result)
    assert sum(row["v"] for row in overview["main"]["rows"].values()) == 20
    assert overview["main"]["facts"]["total"] == 5
    assert "非互斥，不可相加" in overview["main"]["facts"]["note"]
    # a's entire actual usage could be on one day. Group evidence never claims
    # that a personally used the expression on multiple days or occasions.
    personal = overview["personal"]["rows"]["a"]
    assert personal["v"] == 5
    assert personal["d"] == "使用过 5 种表达"
    assert personal["x"] == {"total": 5}
    assert overview["personal"]["rows"]["c"]["x"] == {"total": 0}


def test_usage_dimensions_require_distinct_attested_variants_and_independent_thresholds():
    dataset = _evidence_dataset()
    dataset.candidates = (
        dict(text="边界表达", count=2, senders=1, days=1, reuse_episodes=1,
             variants=[dict(text="同一原文", count=1), dict(text="同一原文", count=1),
                       dict(text="没有命中", count=0)]),
    )
    dataset.usage = {"边界表达": {"a": 2}}
    result = candidate_use(dataset)
    assert all(value == 0 for value in result["evidence"].values())
    assert result["personal_totals"] == {"a": 1}


def test_shared_core_absorbs_only_short_forms_with_identical_scope_and_containing_positions():
    from app.measure.datasets.culture import _shared_short_aliases

    core = dict(text='星光格外明亮', count=3, source='shared')
    short = SimpleNamespace(candidates=[dict(text='星光格外明亮啊', count=2,
        variants=[dict(text='星光格外明亮啊', count=2)])])
    rows = (('a', 1, 8, '星光格外明亮啊', 0), ('b', 2, 8, '星光格外明亮啊', 0),
            ('c', 3, 8, '星光格外明亮呢', 0))
    assert _shared_short_aliases([core], short, rows) == {'星光格外明亮啊'}
    assert not _shared_short_aliases([dict(core, count=2)], short, rows)  # different source scope
    assert not _shared_short_aliases([core], short, rows + (('d', 4, 8, '星光格外明亮啊', 1),))
    independent = SimpleNamespace(candidates=[dict(text='星光格外', count=4,
        variants=[dict(text='星光格外', count=4)])])
    assert not _shared_short_aliases([core], independent, rows + (('d', 4, 4, '星光格外', 0),))


def test_literal_fragments_require_full_position_evidence_and_respect_corrections():
    from app.measure.datasets.culture_groups import absorb_literal_fragments

    whole, part = '星光明亮如水', '明亮如水'
    rows = [('a', 1, 7, '星光，明亮如水', 0), ('a', 1, 4, part, 0)]
    candidates = [dict(text=whole, source='A2', count=1, contains=[]),
                  dict(text=part, source='short', count=1, senders=1)]
    mining = SimpleNamespace(_candidate_evidence={whole: {0: ((0, 6),)}})
    usage = {whole: {'a': 1}, part: {'a': 1}}

    def reconcile(hits, settings=None):
        short = SimpleNamespace(_candidate_evidence={part: hits})
        return absorb_literal_fragments(candidates, usage, rows, mining, short, settings or {})

    inside = dict(text=part, span=(3, 7))
    kept, people = reconcile({0: [inside, inside]})
    assert [row['text'] for row in kept] == [whole] and people == {whole: {'a': 1}}
    assert kept[0]['contains'][0]['occurrences'] == 1
    assert not candidates[0]['contains']
    # Equal counts, same sender and same timestamp do not identify the same message.
    assert reconcile({1: [dict(text=part, span=(0, 4))]}) == (candidates, usage)
    assert reconcile({}) == (candidates, usage)
    assert reconcile({0: [inside]}, {'addedMemes': [part]}) == (candidates, usage)
    rows[0] = ('a', 1, 12, '星光，明亮如水，明亮如水', 0)
    assert reconcile({0: [inside, dict(text=part, span=(8, 12))]}) == (candidates, usage)


def test_short_fragment_can_belong_to_multiple_shared_cores():
    from app.measure.datasets.culture_groups import absorb_literal_fragments

    term = '星光'
    cores = ['一起看星光', '星光照花园']
    rows = [('a', 1, 6, '一起看星光吧', 0), ('b', 2, 6, '星光照花园了', 0)]
    source = [dict(text=name, source='shared', count=1, senders=1, contains=[]) for name in cores]
    source.append(dict(text=term, source='short', count=2, senders=2))
    usage = {cores[0]: {'a': 1}, cores[1]: {'b': 1}, term: {'a': 1, 'b': 1}}
    mining = SimpleNamespace(_candidate_evidence={name: {i: ((0, 5),)} for i, name in enumerate(cores)})
    short = SimpleNamespace(_candidate_evidence={term: {
        0: [dict(text=term, span=(3, 5))], 1: [dict(text=term, span=(0, 2))]}})
    kept, people = absorb_literal_fragments(source, usage, rows, mining, short, {})
    assert [row['text'] for row in kept] == cores
    assert [row['contains'][0]['n'] for row in kept] == [1, 1]
    assert term not in people
    # A grouped representative can cover a different set of original spellings.
    source[1]['_shared_body_group'] = ('星光照花园了', '星光照花园呀')
    assert absorb_literal_fragments(source, usage, rows, mining, short, {}) == (source, usage)


def test_normalized_short_variant_requires_an_actual_nested_span():
    from app.measure.datasets.culture_groups import absorb_literal_fragments

    whole, term, form = '今晚追星光', '星芒', '星，光'
    rows = [('a', 1, 10, '今晚追星，光和星，光', 0)]
    source = [dict(text=whole, source='A1', count=1, contains=[]),
              dict(text=term, source='short', count=1, senders=1, variants=[dict(text=form, count=1)])]
    usage = {name: {'a': 1} for name in (whole, term)}
    mining = SimpleNamespace(_candidate_evidence={whole: {0: ((0, 5),)}})
    hit = dict(text=form, span=(7, 10))
    short = SimpleNamespace(_candidate_evidence={term: {0: [hit]}})
    assert absorb_literal_fragments(source, usage, rows, mining, short, {}) == (source, usage)
    hit['span'] = (3, 6)
    kept, people = absorb_literal_fragments(source, usage, rows, mining, short, {})
    assert [row['text'] for row in kept] == [whole] and term not in people


def test_short_residual_rechecks_support_and_keeps_same_message_outside_span():
    from app.measure.datasets.culture_groups import absorb_literal_fragments
    from app.measure.toolkit.shortmeme import ShortMemeOptions

    term, whole = '星光', '今晚一起看星光'
    texts = [whole + '呀', whole + term, term, term]
    rows = [(str(i), i * 86400000, len(body), body, 0) for i, body in enumerate(texts)]
    mining = SimpleNamespace(_candidate_evidence={whole: {i: [(0, len(whole))] for i in range(2)}})
    matches = {i: [dict(text=term, span=(j, j+2), left='', right='')
                   for j in range(len(body)) if body.startswith(term, j)] for i, body in enumerate(texts)}
    # The long miner trims the final particle, the short miner admits both spellings.
    matches[0].append(dict(text=term + '呀', span=(5, 8), left='', right=''))
    short = SimpleNamespace(_candidate_evidence={term: matches},
        _source_documents={i: dict(body=body) for i, body in enumerate(texts)},
        _source_options=ShortMemeOptions(min_occ=3))
    source = [dict(text=whole, count=2, source='A1', contains=[]),
              dict(text=term, count=4, senders=4, source='short',
                   variants=[dict(text=term, count=4), dict(text=term + '呀', count=1)])]
    usage = {whole: {'0': 1, '1': 1}, term: {str(i): 1 for i in range(4)}}
    evidence = {}
    kept, people = absorb_literal_fragments(source, usage, rows, mining, short, {}, evidence)
    assert kept[0]['contains'][0]['n'] == 2
    assert kept[1]['count'] == kept[1]['occurrences'] == kept[1]['days'] == 3
    assert kept[1]['totalMessages'] == 4 and kept[1]['embeddedMessages'] == 2
    assert people[term] == {'1': 1, '2': 1, '3': 1}
    assert evidence[term][1] == ((7, 9, term),)
    short._source_options = ShortMemeOptions(min_occ=4)
    kept, people = absorb_literal_fragments(source, usage, rows, mining, short, {}, {})
    assert len(kept) == 1 and term not in people


def test_template_union_requires_every_position_and_respects_review_and_incomplete_evidence():
    from app.measure.datasets.culture_review import absorb_family_fragments

    first, second, part = '一起去看星光', '一起去看晚霞', '一起去看'
    rows = [('a', 1, 6, first, 0), ('b', 2, 6, second, 0), ('a', 3, 4, part, 0)]
    source = [dict(text=first, count=2, source='family'), dict(text=part, count=2, source='shared')]
    usage = {name: {'a': 1, 'b': 1} for name in (first, part)}
    variants = {name: [dict(message=i, spans=[(0, 6)])] for i, name in enumerate([first, second])}
    mining = SimpleNamespace(family_records=[dict(candidateText=first, _memberEvidence=variants)],
        _source_documents={i: dict(message=i) for i in range(2)},
        _candidate_evidence={part: {0: [(0, 4)], 1: [(0, 4)]}})

    def reconcile(settings=None):
        return absorb_family_fragments(source, usage, rows, mining, None, settings or {})

    kept, people = reconcile()
    assert kept == [dict(source[0], contains=[dict(text=part, n=2)])]
    assert people == {first: usage[first]}
    assert reconcile({'addedMemes': [part]}) == (source, usage)
    mining._candidate_evidence[part] = {2: [(0, 4)], 1: [(0, 4)]}
    assert reconcile() == (source, usage)
    mining._candidate_evidence[part] = {0: [(0, 4)]}
    assert reconcile() == (source, usage)
    mining._candidate_evidence[part][1] = [(0, 4)]
    variants[second][0]['spans'] = [(1, 6)]
    assert reconcile() == (source, usage)


def test_template_does_not_absorb_a_second_use_in_the_same_message():
    from app.measure.datasets.culture_review import absorb_family_fragments

    whole, part = '一起去看星光', '星光'
    rows = [('a', 1, 8, whole + part, 0)]
    source = [dict(text=whole, count=1, source='family'), dict(text=part, count=1, source='short')]
    usage = {name: {'a': 1} for name in (whole, part)}
    evidence = {whole: [dict(message=0, spans=[(0, 6)])]}
    mining = SimpleNamespace(family_records=[dict(candidateText=whole, _memberEvidence=evidence)],
                             _source_documents={0: dict(message=0)})
    hits = [dict(text=part, span=(4, 6))]
    short = SimpleNamespace(_candidate_evidence={part: {0: hits}})
    assert absorb_family_fragments(source, usage, rows, mining, short, {})[1] == {whole: {'a': 1}}
    hits.append(dict(text=part, span=(6, 8)))
    assert absorb_family_fragments(source, usage, rows, mining, short, {}) == (source, usage)


def test_template_mixed_usage_recounts_only_independent_short_positions():
    from app.measure.datasets.culture_review import absorb_family_fragments
    from app.measure.toolkit.shortmeme import ShortMemeOptions

    first, second, part = '今晚一起看星光', '明晚一起看星光', '星光'
    bodies = [first, second + part, part, part]
    rows = [(str(i), i * 86400000, len(body), body, 0) for i, body in enumerate(bodies)]
    variants = {name: [dict(message=i, spans=[(0, 7)])] for i, name in enumerate((first, second))}
    mining = SimpleNamespace(family_records=[dict(candidateText=first, _memberEvidence=variants)],
                             _source_documents={i: dict(message=i) for i in range(2)})
    hits = {i: [dict(text=part, span=(j, j+2), left='', right='')
                for j in range(len(body)) if body.startswith(part, j)] for i, body in enumerate(bodies)}
    short = SimpleNamespace(_candidate_evidence={part: hits}, _source_options=ShortMemeOptions(min_occ=3),
                            _source_documents={i: dict(body=body) for i, body in enumerate(bodies)})
    source = [dict(text=first, count=2, source='family'), dict(text=part, count=4, source='short')]
    usage = {first: {'0': 1, '1': 1}, part: {str(i): 1 for i in range(4)}}
    evidence = {}
    kept, people = absorb_family_fragments(source, usage, rows, mining, short, {}, evidence)
    row = kept[1]
    assert row['totalMessages'] == 4 and row['embeddedMessages'] == 2
    assert row['count'] == row['senders'] == row['days'] == row['occurrences'] == row['bursts'] == 3
    assert row['first_ts'] == 86400000 and row['top_share'] == 1/3
    assert row['variants'] == [dict(text=part, count=3)]
    assert people[part] == {'1': 1, '2': 1, '3': 1}
    assert set(evidence[part]) == {1, 2, 3} and evidence[part][1] == ((7, 9, part),)
    assert people[first] == usage[first] and len(usage[part]) == 4
    short._source_options = ShortMemeOptions(min_occ=4)
    kept, people = absorb_family_fragments(source, usage, rows, mining, short, {}, {})
    assert len(kept) == 1 and part not in people


def test_template_and_literal_count_a_shared_embedded_message_only_once():
    from app.measure.datasets.culture_review import absorb_family_fragments
    from app.measure.toolkit.shortmeme import ShortMemeOptions

    whole, part = '今晚一起看星光', '星光'
    bodies = ['漫天星光' + whole, part, part, part]
    rows = [(str(i), i, len(body), body, 0) for i, body in enumerate(bodies)]
    original = {i: [dict(text=part, span=(j, j+2), left='', right='')
                    for j in range(len(body)) if body.startswith(part, j)] for i, body in enumerate(bodies)}
    short = SimpleNamespace(_candidate_evidence={part: original}, _source_options=ShortMemeOptions(min_occ=3),
                            _source_documents={i: dict(body=body) for i, body in enumerate(bodies)})
    mining = SimpleNamespace(_source_documents={0: dict(message=0)}, family_records=[
        dict(candidateText=whole, _memberEvidence={whole: [dict(message=0, spans=[(4, 11)])]})])
    source = [dict(text=whole, count=1, source='family'),
              dict(text=part, count=4, source='short', totalMessages=4, embeddedMessages=1,
                   supportScope='review_positions')]
    usage = {whole: {'0': 1}, part: {str(i): 1 for i in range(4)}}
    evidence = {part: {i: [(*hits[-1]['span'], part)] for i, hits in original.items()}}
    kept, people = absorb_family_fragments(source, usage, rows, mining, short, {}, evidence)
    assert kept[1]['embeddedMessages'] == 1 and kept[1]['count'] == 3
    assert set(evidence[part]) == {1, 2, 3} and '0' not in people[part]


def test_ungrouped_long_windows_recheck_multiple_owners_and_retain_independent_uses():
    from app.measure.datasets.culture_review import absorb_family_fragments

    part = '星光格外明亮'
    left, right = '今晚' + part, '此刻' + part
    rows = [(str(i), i, len(body), body, 0) for i, body in enumerate((left, right, part, part))]
    hits = {left: {0: [(0, 8)]}, right: {1: [(0, 8)]},
            part: {0: [(2, 8)], 1: [(2, 8)], 2: [(0, 6)], 3: [(0, 6)]}}
    mining = SimpleNamespace(_candidate_evidence=hits, family_options=SimpleNamespace(min_count=2))
    source = [dict(text=name, count=1, source='A1', contains=[dict(text=part, n=1)])
              for name in (left, right)]
    source.append(dict(text=part, count=4, source='A2', score=99))
    usage = {left: {'0': 1}, right: {'1': 1}, part: {str(i): 1 for i in range(4)}}
    evidence = {}
    kept, people = absorb_family_fragments(source, usage, rows, mining, None, {}, evidence)
    assert kept[2]['count'] == kept[2]['embeddedMessages'] == 2 and 'score' not in kept[2]
    assert kept[2]['totalMessages'] == 4 and people[part] == {'2': 1, '3': 1}
    assert set(evidence[part]) == {2, 3}
    mining.family_options.min_count = 3
    kept, people = absorb_family_fragments(source, usage, rows, mining, None, {}, {})
    assert len(kept) == 2 and part not in people
    assert absorb_family_fragments(source, usage, rows, mining, None, {'addedMemes': [part]}, {}) == (source, usage)
    hits[right] = {}
    assert absorb_family_fragments(source, usage, rows, mining, None, {}, {}) == (source, usage)


def test_normalized_spelling_union_requires_a_shared_position_and_preserves_separate_records():
    from app.measure.datasets.culture_review import reconcile_spellings

    key, form = '看x星光', '看Ｘ星光'
    rows = [('a', 1, 4, form, 0), ('b', 2, 4, key, 0), ('c', 3, 4, form, 0)]
    source = [dict(text=key, count=2, source='A2'), dict(text=form, count=2, source='short')]
    usage = {key: {'a': 1, 'b': 1}, form: {'a': 1, 'c': 1}}
    mining = SimpleNamespace(_candidate_evidence={key: {0: [(0, 4)], 1: [(0, 4)]}})
    hits = {i: [dict(text=form, span=(0, 4))] for i in (0, 2)}
    short = SimpleNamespace(_candidate_evidence={form: hits})
    evidence = {}
    kept, people = reconcile_spellings(source, usage, rows, mining, short, {}, evidence)
    assert len(kept) == 1 and kept[0]['count'] == kept[0]['occurrences'] == 3
    assert {v['text']: v['count'] for v in kept[0]['variants']} == {form: 2, key: 1}
    assert people == {key: {'a': 1, 'b': 1, 'c': 1}} and set(evidence[key]) == {0, 1, 2}
    assert reconcile_spellings(source, usage, rows, mining, short, {'addedMemes': [form]}, {}) == (source, usage)
    # Same sender and message but two different positions do not authorize a union.
    rows[0] = ('a', 1, 8, key + form, 0)
    hits[0][0]['span'] = (4, 8)
    assert reconcile_spellings(source, usage, rows, mining, short, {}, {}) == (source, usage)


def test_short_miner_can_own_a_longer_raw_spelling():
    from app.measure.datasets.culture_review import reconcile_spellings

    term, whole = '看x星光', '今晚看X星光'
    rows = [('a', 1, 6, whole, 0), ('b', 2, 4, term, 0)]
    source = [dict(text=term, count=2, source='A2'), dict(text=whole, count=1, source='short')]
    usage = {term: {'a': 1, 'b': 1}, whole: {'a': 1}}
    mining = SimpleNamespace(_candidate_evidence={term: {0: [(2, 6)], 1: [(0, 4)]}},
                             family_options=SimpleNamespace(min_count=1))
    short = SimpleNamespace(_candidate_evidence={whole: {0: [dict(text=whole, span=(0, 6))]}})
    evidence = {}
    kept, people = reconcile_spellings(source, usage, rows, mining, short, {}, evidence)
    assert kept[0]['count'] == kept[0]['embeddedMessages'] == 1 and kept[0]['totalMessages'] == 2
    assert people[term] == {'b': 1} and evidence[term] == {1: ((0, 4, term),)}


def _overlapping_windows():
    from collections import Counter

    first, second = '长夜星光明亮', '星光明亮如水'
    common = ['长夜星光明亮如水'] * 3 + ['长夜星光明亮如水远方'] * 3
    bodies = common + ['长夜星光明亮银河'] * 2 + ['星光明亮如水河岸'] * 2
    rows = tuple(('m%d' % (i % 4), i * 86_400_000, len(body), body, 0)
                 for i, body in enumerate(bodies))
    candidates, usage = [], {}
    for name in (first, second):
        supported = [row for row in rows if name in row[3]]
        candidates.append(dict(text=name, source='shared', count=len(supported), senders=4,
                               verdict='梗', variants=[dict(text=body, count=n) for body, n in
                                                     Counter(row[3] for row in supported).items()]))
        usage[name] = dict(Counter(row[0] for row in supported))
    return candidates, rows, usage


def test_shared_overlapping_windows_keep_all_independent_continuations_in_one_union():
    from app.measure.datasets.culture import _overlapping_shared_groups

    candidates, rows, usage = _overlapping_windows()
    grouped, attribution = _overlapping_shared_groups(candidates, rows, usage)
    assert len(grouped) == 1
    row = grouped[0]
    assert row['text'] == '长夜星光明亮如水'
    assert row['count'] == row['occurrences'] == 10
    assert sum(attribution[row['text']].values()) == 10
    assert sum(variant['count'] for variant in row['variants']) == 10
    assert {variant['text'] for variant in row['variants']} == {record[3] for record in rows}
    assert row['days'] == row['reuse_episodes'] == 10


def test_shared_group_requires_reproducing_counts_complete_bodies_and_sender_scope():
    from app.measure.datasets.culture import _overlapping_shared_groups

    candidates, rows, usage = _overlapping_windows()
    wrong = dict(usage, **{candidates[0]['text']: {'other-member': 8}})
    assert _overlapping_shared_groups(candidates, rows, wrong) == (candidates, {})
    extra = rows + (('unexpected', 1, 8, rows[0][3], 0),)
    assert _overlapping_shared_groups(candidates, extra, usage) == (candidates, {})
    incomplete = [dict(candidates[0], variants=candidates[0]['variants'][:-1]), candidates[1]]
    assert _overlapping_shared_groups(incomplete, rows, usage) == (incomplete, {})


def test_repeated_full_message_cooccurrence_cannot_replace_overlapping_positions():
    from app.measure.datasets.culture import _overlapping_shared_groups

    candidates, rows, usage = _overlapping_windows()
    first, second = (candidate['text'] for candidate in candidates)
    replaced = [(first + '，另一个故事，' + second + ('远方' if i >= 3 else ''))
                for i in range(6)]
    rows = tuple((row[0], row[1], len(replaced[i]), replaced[i], row[4]) if i < 6 else row
                 for i, row in enumerate(rows))
    from collections import Counter
    for candidate in candidates:
        candidate['variants'] = [dict(text=body.replace('，', ''), count=n) for body, n in Counter(
            row[3] for row in rows if candidate['text'] in row[3]).items()]
    assert _overlapping_shared_groups(candidates, rows, usage) == (candidates, {})

def test_shared_overlap_group_cannot_grow_through_a_transitive_chain():
    from app.measure.datasets.culture import _overlapping_shared_groups
    from collections import Counter

    body = '甲乙丙丁戊己庚辛壬癸子丑寅'
    bodies = [body] * 3 + [body + '远方'] * 3
    rows = tuple(('m%d' % (index % 3), index, len(text), text, 0)
                 for index, text in enumerate(bodies))
    names = ('甲乙丙丁戊己庚', '丁戊己庚辛壬癸', '庚辛壬癸子丑寅')
    candidates = [dict(text=name, source='shared', count=6, senders=3,
                       variants=[dict(text=text, count=count) for text, count in Counter(bodies).items()])
                  for name in names]
    usage = {name: {'m0': 2, 'm1': 2, 'm2': 2} for name in names}
    grouped, _ = _overlapping_shared_groups(candidates, rows, usage)
    assert len(grouped) == 2
    assert body in {row['text'] for row in grouped}
    assert sum(row['text'] in names for row in grouped) == 1


def test_repeated_core_positions_require_explicit_occurrence_scope():
    from app.measure.datasets.culture import _overlapping_shared_groups

    candidates, rows, usage = _overlapping_windows()
    # Matching message totals alone cannot certify an overlapping miner's
    # ownership when it has two literal occurrences in each shared body.
    bodies = {row[3]: row[3] + row[3] for row in rows}
    rows = tuple((pid, ts, length * 2, bodies[text], images)
                 for pid, ts, length, text, images in rows)
    for candidate in candidates:
        candidate['variants'] = [dict(variant, text=bodies[variant['text']])
                                 for variant in candidate['variants']]
    assert _overlapping_shared_groups(candidates, rows, usage) == (candidates, {})

    # Even authoritative occurrence totals cannot make a message union an
    # occurrence union. Repeated positions need a separate ownership model.
    for candidate in candidates:
        candidate['occurrences'] = 2 * candidate['count']
    assert _overlapping_shared_groups(candidates, rows, usage) == (candidates, {})
