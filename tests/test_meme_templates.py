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
