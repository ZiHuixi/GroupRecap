"""Complete, bounded templates own only their observed full-message evidence."""
from types import SimpleNamespace

import pytest

from app.measure.toolkit.meme_families import build_families, prune_families
from app.measure.toolkit.memes import MemeOptions, mine_memes
from app.measure.toolkit.segment import Segmenter


def _docs(texts):
    return [SimpleNamespace(norm=text, sender=str(index % 4),
                            ts=1_800_000_000_000 + index * 86_400_000)
            for index, text in enumerate(texts)]


def _mine(texts, **options):
    messages = [SimpleNamespace(text=doc.norm, sender=doc.sender, timestamp_ms=doc.ts)
                for doc in _docs(texts)]
    return mine_memes(messages, key_of=str, cut=Segmenter().cut,
                      options=MemeOptions(**options))


@pytest.mark.parametrize('texts', [
    ['红队的参赛者今天三点开始正式排队', '蓝队的参赛者今天四点开始正式排队',
     '白队的参赛者今天五点开始正式排队'],
    ['请把红色灯牌送到北门集合地点', '请把蓝色灯牌送到南门集合地点',
     '请把白色灯牌送到西门集合地点'],
    ['周一发布新的版本周二收集所有反馈', '周三发布新的版本周四收集所有反馈',
     '周五发布新的版本周六收集所有反馈'],
])
def test_two_separated_slots_produce_one_complete_candidate(texts):
    result = _mine(texts * 2)
    families = result.family_records
    assert len(families) == 1
    family = families[0]
    assert family['evidence']['relation'] == 'multi_slot'
    candidate = next(row for row in result.candidates if row.source == 'family')
    assert candidate.text in texts
    assert candidate.template == family['template']
    assert {row['text'] for row in candidate.variants} == set(texts)
    assert candidate.count == candidate.occurrences == 6
    assert candidate.senders == 4
    assert candidate.days == candidate.reuse_episodes == 6
    assert sum(result.candidate_usage[candidate.text].values()) == 6
    assert candidate.verdict == '模板'


def test_ordered_anchors_do_not_merge_coincidental_or_distant_texts():
    unrelated = [
        '红队的参赛者今天来讨论电影的历史',
        '关于城市发展四点开始正式排队',
        '开始正式排队以后再说参赛者今天',
    ]
    assert not build_families(_docs(unrelated * 2))
    # The gaps have no common bounded full-message template, despite sharing
    # two literal fragments and appearing together in every message.
    distant = ['会议已经结束' + '甲' * 20 + '明天继续工作',
               '会议已经结束' + '乙' * 20 + '明天继续工作']
    assert not build_families(_docs(distant * 3))


def test_independent_fragment_support_survives_with_its_own_statistics():
    variants = ['红队的参赛者今天三点开始正式排队', '蓝队的参赛者今天四点开始正式排队',
                '白队的参赛者今天五点开始正式排队']
    result = _mine(variants * 2 + ['开始正式排队'] * 6)
    whole = next(row for row in result.candidates if row.source == 'family')
    fragment = next(row for row in result.candidates if row.text == '开始正式排队')
    assert whole.count == fragment.count == 6
    assert whole.first_ts < fragment.first_ts
    assert fragment.first_ts == 1_800_000_000_000 + 6 * 86_400_000
    assert sum(result.candidate_usage[fragment.text].values()) == 6
    # Without independent uses, the same fragment is carried by the family.
    only_family = _mine(variants * 2)
    assert all(row.text != '开始正式排队' for row in only_family.candidates + only_family.suppressed)


def test_member_exclusion_recomputes_candidate_and_per_person_union():
    variants = ['红队的参赛者今天三点开始正式排队', '蓝队的参赛者今天四点开始正式排队',
                '白队的参赛者今天五点开始正式排队']
    result = _mine(variants * 3)
    prune_families(result, {variants[0]})
    whole = next(row for row in result.candidates if row.source == 'family')
    assert whole.count == 6
    assert whole.text != variants[0]
    assert {row['text'] for row in whole.variants} == set(variants[1:])
    assert sum(result.candidate_usage[whole.text].values()) == 6
    assert result.stats['families'][0]['candidateText'] == whole.text


def test_under_requested_threshold_family_stays_review_only():
    texts = ['今天我们一起去看天上的星星', '今天我们马上去看天上的星星'] * 3
    result = _mine(texts, min_count=8)
    assert result.family_records
    assert 'candidateText' not in result.family_records[0]
    assert all(row.source != 'family' for row in result.candidates)


def test_shared_sender_and_timestamp_are_distinct_message_observations():
    variants = ['今天我们一起去看天上的星星', '今天我们马上去看天上的星星']
    docs = [SimpleNamespace(norm=text, sender='same', ts=1_800_000_000_000)
            for text in variants * 3]
    family = build_families(docs)[0]
    assert family['count'] == 6
    assert family['senders'] == 1


def test_two_variants_in_one_message_count_once_and_preserve_occurrences():
    variants = ['红队的参赛者今天三点开始正式排队', '蓝队的参赛者今天四点开始正式排队',
                '白队的参赛者今天五点开始正式排队']
    result = _mine(variants * 2 + ['说明' + variants[0] + variants[1]])
    whole = next(row for row in result.candidates if row.source == 'family')
    assert whole.count == 7
    assert whole.occurrences == 8
    assert whole.senders == 4
    assert whole.days == whole.reuse_episodes == 7
    assert sum(member['count'] for member in whole.variants) == 8
    assert sum(result.candidate_usage[whole.text].values()) == 7


def test_independent_occurrence_in_same_message_is_not_swallowed_by_family_span():
    variants = ['红队的参赛者今天三点开始正式排队', '蓝队的参赛者今天四点开始正式排队',
                '白队的参赛者今天五点开始正式排队']
    # Vary the intervening text and exceed the family-discovery length cap;
    # the independent use must not become part of another repeated full frame.
    extended = [variant + '甲乙丙丁戊己'[index] * 45 + '开始正式排队'
                for index, variant in enumerate(variants * 2)]
    result = _mine(variants * 2 + extended)
    whole = next(row for row in result.candidates if row.source == 'family')
    fragment = next(row for row in result.candidates if row.text == '开始正式排队')
    assert whole.count == 12
    assert fragment.count == fragment.occurrences == 6
    assert sum(result.candidate_usage[whole.text].values()) == 12
    assert sum(result.candidate_usage[fragment.text].values()) == 6


def test_exclusion_deduplicates_remaining_variants_inside_one_message():
    variants = ['红队的参赛者今天三点开始正式排队', '蓝队的参赛者今天四点开始正式排队',
                '白队的参赛者今天五点开始正式排队']
    result = _mine(variants * 3 + [variants[1] + variants[2]])
    prune_families(result, {variants[0]})
    whole = next(row for row in result.candidates if row.source == 'family')
    assert whole.count == 7
    assert whole.occurrences == 8
    assert sum(result.candidate_usage[whole.text].values()) == 7


def test_retrieval_index_is_capped_before_postings_are_built(monkeypatch):
    from collections import defaultdict
    from app.measure.toolkit import meme_families

    monkeypatch.setattr(meme_families, 'MAX_INDEX_DOCS', 6)
    monkeypatch.setattr(meme_families, 'MAX_DOCS', 6)
    observed = defaultdict(list)
    for doc in _docs(['固定前缀模板片段%02d固定后缀表达' % index for index in range(20)]):
        observed[doc.norm].append(doc)
    signatures, total, scanned, truncated, _work_truncated = meme_families._multi_signatures(observed)
    assert total == 20
    assert scanned == 6
    assert truncated
    assert len(set().union(*signatures.values())) <= 6


def test_subtype_templates_share_one_validated_literal_skeleton():
    # Neither participant names nor the domain vocabulary are special cases.
    # One subtype varies its group; the other varies its course level.
    texts = ['青山邀请你参加年度培训甲组初级课程', '白云邀请你参加年度培训乙组初级课程',
             '红日邀请你参加年度培训丙组初级课程', '青山邀请你参加年度培训乙组进阶课程',
             '白云邀请你参加年度培训乙组高级课程', '红日邀请你参加年度培训乙组特级课程']
    families = build_families(_docs(texts * 2))
    assert len(families) == 1
    family = families[0]
    assert family['template'] == '【槽位】邀请你参加年度培训【槽位】课程'
    assert {member['text'] for member in family['members']} == set(texts)
    assert family['count'] == 12
    public = lambda rows: [{key: value for key, value in row.items() if not key.startswith('_')}
                           for row in rows]
    assert public(build_families(list(reversed(_docs(texts * 2))))) == public(families)


def test_common_skeleton_retrieves_rare_long_and_empty_edge_variants():
    from app.measure.toolkit.meme_families import family_occurrences

    core = ['青山邀请你参加年度专项培训甲组初级课程', '白云邀请你参加年度专项培训乙组高级课程',
            '红日邀请你参加年度专项培训丙组特级课程']
    rare = ['abcdefghi邀请你参加年度专项培训丁组进阶课程', '邀请你参加年度专项培训甲组初级课程']
    unrelated = '青山邀请你参加户外聚会甲组初级课程'
    docs = _docs(core * 2 + rare + [unrelated] * 3 + [core[0] + '说明' + rare[1]])
    families = build_families(docs)
    family = next(row for row in families if '年度专项培训' in row['template'])
    assert {member['text'] for member in family['members']} == set(core + rare)
    assert family['count'] == 9
    assert family_occurrences(family) == 10
    # The empty edge variant owns its separate uses, not the same suffix inside
    # every named variant; message totals remain a union throughout exclusion.
    assert next(member['count'] for member in family['members'] if member['text'] == rare[1]) == 2
    mining = SimpleNamespace(family_records=families, stats={})
    prune_families(mining, {core[0]})
    retained = next(row for row in mining.family_records if '年度专项培训' in row['template'])
    assert retained['count'] == 7
    assert family_occurrences(retained) == 7


def test_merge_validates_complete_union_instead_of_similarity_chaining():
    from app.measure.toolkit.meme_families import _common_signature, _consolidate_structures
    from collections import defaultdict

    a = '青山参加年度培训活动甲组初级课程'
    bridge = '白云参加年度培训活动乙组初级课程'
    c = '白云参加城市游览活动乙组初级课程'
    first, second = _common_signature((a, bridge)), _common_signature((bridge, c))
    assert first is not None and second is not None
    assert _common_signature((a, bridge, c)) is None
    observed = defaultdict(list)
    for doc in _docs([a, bridge, c] * 3):
        observed[doc.norm].append(doc)
    structures = {(a, bridge): (first, sum(map(len, first))),
                  (bridge, c): (second, sum(map(len, second)))}
    merged, _checks, _truncated = _consolidate_structures(structures, observed)
    assert all(len(members) < 3 for members in merged)


def test_family_merge_caps_stop_alignment_work_and_keep_diagnostics(monkeypatch):
    from collections import defaultdict
    from app.measure.toolkit import meme_families

    texts = ['青山邀请你参加年度培训甲组初级课程', '白云邀请你参加年度培训乙组高级课程']
    observed = defaultdict(list)
    for doc in _docs(texts * 3):
        observed[doc.norm].append(doc)
    signature = meme_families._common_signature(tuple(texts))
    structures = {tuple(texts): (signature, sum(map(len, signature)))}
    monkeypatch.setattr(meme_families, 'MAX_MERGE_CHECKS', 0)
    monkeypatch.setattr(meme_families, '_common_signature',
                        lambda _members: pytest.fail('alignment continued after work cap'))
    result, checks, truncated = meme_families._consolidate_structures(structures, observed)
    assert result == structures and checks == 0 and truncated
    monkeypatch.setattr(meme_families, 'MAX_MERGE_STRUCTURES', 0)
    result, checks, truncated = meme_families._consolidate_structures(structures, observed)
    assert result == structures and checks == 0 and truncated


def test_build_reports_family_merge_truncation(monkeypatch):
    from app.measure.toolkit import meme_families

    monkeypatch.setattr(meme_families, 'MAX_MERGE_CHECKS', 0)
    families = build_families(_docs(['今天我们一起去看天上的星星', '今天我们马上去看天上的星星'] * 3))
    assert families
    assert families.diagnostics['familyMergeTruncated']
    assert families.diagnostics['workTruncated']
    assert families.diagnostics['familyMergeChecks'] == 0


def _long_copy_variants():
    # The body has internal insertions/replacements as well as an optional
    # closing paragraph. No arbitrary token window contains the complete copy.
    first = '我们约好下次休息一起乘坐清晨第一班列车去远处看看从未见过的景色'
    second = '还要带上相机记录沿途每一处美丽风景'
    third = '最后记得给留在家中的朋友寄一张明信片'
    ending = ('如果路上忽然下雨就找一间安静的小店坐一会等天气晴朗再继续出发'
              '晚上回到住处以后整理照片把这次旅行的故事写下来慢慢分享给大家')
    return [
        '你们已经准备好了' + first + second + '顺路' + third + ending,
        '你们明天就要出发了' + first + second + '记住' + third + ending,
        '今天终于出发了' + first + '朋友' + second + '请务必' + third + '早点回来',
        '明天终于出发了' + first + '朋友' + second + '请务必' + third + '早点回来',
        '下个月大家一起出发了' + first + second + '顺路' + third + ending,
    ]


def test_long_copy_bodies_merge_complete_variants_and_rare_closing_expansions():
    variants = _long_copy_variants()
    texts = variants[:4] * 3 + variants[4:]
    result = _mine(texts)
    whole = next(row for row in result.candidates if row.source == 'family')
    assert whole.count == whole.occurrences == 13
    assert whole.senders == 4
    assert whole.days == whole.reuse_episodes == 13
    assert {row['text'] for row in whole.variants} == set(variants)
    assert sum(result.candidate_usage[whole.text].values()) == 13
    assert all(len(row.text) > 60 for row in result.candidates + result.suppressed)
    public = lambda rows: [{key: value for key, value in row.items() if not key.startswith('_')}
                           for row in rows]
    assert public(build_families(_docs(texts))) == public(build_families(list(reversed(_docs(texts)))))


def test_long_copy_owns_only_its_spans_and_preserves_independent_phrase_evidence():
    variants = _long_copy_variants()
    fragment = '寄一张明信片'
    extended = [variants[index % 4] + '甲乙丙丁戊己'[index] * 100 + fragment
                for index in range(6)]
    result = _mine(variants[:4] * 3 + extended + [fragment] * 6)
    whole = next(row for row in result.candidates if row.source == 'family')
    independent = next(row for row in result.candidates if row.text == fragment)
    assert whole.count == whole.occurrences == 18
    assert independent.count == independent.occurrences == 12
    assert independent.first_ts == 1_800_000_000_000 + 12 * 86_400_000
    assert sum(result.candidate_usage[independent.text].values()) == 12


def test_long_copy_requires_substantial_shared_body_and_bounded_internal_gaps():
    common = '我们约好下次休息一起乘坐清晨第一班列车去远处看看从未见过的景色'
    # A common opening cannot unify mostly unrelated long posts.
    unrelated = [common + '甲' * 100, common + '乙' * 100]
    assert not build_families(_docs(unrelated * 3))
    suffix = '还要带上相机记录沿途每一处美丽风景最后记得给朋友寄一张明信片'
    distant = [common + '甲' * 12 + suffix, common + '乙' * 12 + suffix]
    assert not build_families(_docs(distant * 3))
    assert not build_families(_docs([text + '甲' * 300 for text in _long_copy_variants()] * 2))


def test_long_copy_family_cannot_merge_through_a_similarity_bridge():
    from app.measure.toolkit.meme_families import _common_signature, _consolidate_structures

    prefix = '我们约好下次休息一起乘坐清晨第一班列车去远处看看从未见过的景色'
    middle = '还要带上相机记录沿途每一处美丽风景最后记得给朋友寄一张明信片'
    suffix = '晚上回到住处以后整理照片把这次旅行的故事写下来慢慢分享给大家'
    prefix = prefix[:30]
    middle += '一起分享旅途中的新鲜见闻'
    a, bridge, c = prefix + middle, prefix + middle + suffix, middle + suffix
    assert _common_signature((a, bridge, c)) is None
    first, second = _common_signature((a, bridge)), _common_signature((bridge, c))
    assert first and second
    observed = {text: [object()] * 3 for text in (a, bridge, c)}
    structures = {(a, bridge): (first, sum(map(len, first))),
                  (bridge, c): (second, sum(map(len, second)))}
    merged, _checks, _truncated = _consolidate_structures(structures, observed)
    assert all(len(members) < 3 for members in merged)
