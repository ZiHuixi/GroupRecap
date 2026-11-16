from types import SimpleNamespace

from app.measure.toolkit.meme_families import build_families, prune_families
from app.measure.toolkit.memes import MemeOptions, _collect, _stage_a2
from app.measure.toolkit.segment import Segmenter
from app.measure.toolkit.shortmeme import ShortMemeOptions, mine_short_memes


def _doc(text, sender, ts):
    return SimpleNamespace(norm=text, sender=sender, ts=ts)


def test_candidate_support_is_per_message_and_raw_occurrences_are_separate():
    rows = _collect([_doc("哈哈固定短语固定短语", "a", 1)], ["固定短语"])
    assert rows["固定短语"]["n"] == 1
    assert rows["固定短语"]["occurrences"] == 2
    assert rows["固定短语"]["sender_counts"] == {"a": 1}


def test_a2_counts_exact_and_extended_documents_without_an_exclusion_pool():
    docs = [_doc("固定短语模板", "a", 1), _doc("这是固定短语模板", "b", 2)]
    tokens = [(["固定短语", "模板"], docs[0]), (["这是", "固定短语", "模板"], docs[1])]
    found = _stage_a2(docs, ["固定短语模板"], lambda text: text.split(),
                      MemeOptions(min_count=2, min_len=4, max_len=30, max_tokens=3), tokens)
    assert found["固定短语模板"] == 2


def test_single_slot_family_collects_variants_and_reports_reuse_evidence():
    docs = []
    texts = ("今天我们一起去看天上的星星", "今天我们马上去看天上的星星")
    for index in range(12):
        docs.append(_doc(texts[index % 2], "sender-%d" % (index % 4),
                         1_800_000_000_000 + (index // 4) * 86_400_000 + index * 1000))
    families = build_families(docs)
    match = next(row for row in families if set(m["text"] for m in row["members"]) == set(texts))
    assert match["template"] == "今天我们【槽位】去看天上的星星"
    assert match["count"] == 12
    assert match["senders"] == 4
    assert match["days"] == 3
    assert match["reviewStatus"] == "needs_review"
    assert match["evidence"]["judgment"] == "reused"


def test_family_exclusion_recomputes_union_evidence_without_exposing_private_rows():
    docs = []
    texts = ("今天我们一起去看天上的星星", "今天我们马上去看天上的星星")
    for index in range(12):
        docs.append(_doc(texts[index % 2], "sender-%d" % (index % 4),
                         1_800_000_000_000 + (index // 4) * 86_400_000 + index * 1000))
    records = build_families(docs)
    mining = SimpleNamespace(family_records=records, stats={})
    prune_families(mining, {texts[0]})
    assert mining.family_records == []
    assert mining.stats["familyCount"] == 0


def test_family_build_is_deterministic_and_bounds_candidate_term_pool():
    docs = [_doc("重复模板候选文本" + str(index), "a", index) for index in range(5100)]
    first = build_families(docs)
    second = build_families(list(reversed(docs)))
    assert first == second


def test_burst_evidence_takes_priority_over_many_calendar_days():
    docs = []
    texts = ("今天我们一起去看天上的星星", "今天我们马上去看天上的星星")
    # A dense episode followed by isolated later messages creates multiple
    # days/episodes, while most family support remains in one single burst.
    base = 1_800_000_000_000
    for index in range(49):
        docs.append(_doc(texts[index % 2], "sender-%d" % (index % 8), base + index * 1000))
    for day in range(1, 4):
        docs.append(_doc(texts[day % 2], "later-%d" % day, base + day * 86_400_000))
    family = next(row for row in build_families(docs)
                  if set(member["text"] for member in row["members"]) == set(texts))
    assert family["evidence"]["burstShare"] > 0.6
    assert family["evidence"]["judgment"] == "burst"


def test_short_temporal_evidence_uses_only_admitted_token_spans():
    texts, tokens, senders, links, stamps = [], [], [], [], []
    base = 1_800_000_000_000
    for index in range(12):
        texts.append("固定短语")
        tokens.append(("固定", "短语"))
        senders.append("member-%d" % (index % 4))
        links.append(False)
        stamps.append(base + (index // 4) * 86_400_000 + index * 1000)
    # The raw body contains the phrase, but tokenizer boundaries do not admit
    # the candidate. It must not add users, days, or reuse episodes.
    for index in range(40):
        texts.append("更长的固定短语表达")
        tokens.append(("更长的固定短语表达",))
        senders.append("outsider-%d" % index)
        links.append(False)
        stamps.append(base + (10 + index) * 86_400_000)
    result = mine_short_memes(
        texts, tokens, senders, links, timestamps_per_text=stamps,
        options=ShortMemeOptions(min_freq=2, min_occ=2, min_senders=2,
                                 min_frame_share=0, max_link_ratio=1),
    )
    evidence = result.temporal_evidence["固定短语"]
    assert result.candidate_usage["固定短语"] == {"member-%d" % index: 3 for index in range(4)}
    assert evidence["days"] == 3
    assert evidence["reuse_episodes"] == 3


def test_short_expression_variants_are_aggregated_before_frequency_and_temporal_gates():
    texts, tokens, senders, links, stamps = [], [], [], [], []
    base = 1_800_000_000_000
    for index in range(12):
        if index < 6:
            texts.append("笑死")
            tokens.append(("笑", "死"))
        elif index < 10:
            texts.append("笑死了")
            tokens.append(("笑", "死了"))
        else:
            # Both spellings occur in one message, but support must count once.
            texts.append("笑死笑死了")
            tokens.append(("笑", "死", "笑", "死了"))
        senders.append("member-%d" % index)
        links.append(False)
        stamps.append(base + (index // 4) * 86_400_000 + index * 1000)
    result = mine_short_memes(
        texts, tokens, senders, links, timestamps_per_text=stamps,
        options=ShortMemeOptions(min_freq=10, min_occ=10, min_senders=4,
                                 min_frame_share=0, max_link_ratio=1),
    )
    assert len(result.items) == 1
    item = result.items[0]
    assert item.text == "笑死"
    assert item.occ == 12
    assert item.senders == 12
    assert {row["text"] for row in item.variants} == {"笑死", "笑死了"}
    assert result.candidate_usage[item.text] == {"member-%d" % index: 1 for index in range(12)}
    assert result.temporal_evidence[item.text]["days"] == 3


def test_single_character_fragments_are_not_short_expression_candidates():
    result = mine_short_memes(
        ["笑", "笑", "笑", "笑"], [("笑",)] * 4,
        ["a", "b", "c", "d"], [False] * 4,
        options=ShortMemeOptions(min_freq=1, min_occ=1, min_senders=1,
                                 min_frame_share=0, max_link_ratio=1),
    )
    assert result.items == []


def test_default_span_captures_real_tokenizer_variants_of_laughing_expression():
    segmenter = Segmenter()
    texts = ["笑死"] * 4 + ["笑死我"] * 2 + ["笑死我了"] * 6
    tokens = [segmenter.cut(text) for text in texts]
    result = mine_short_memes(
        texts, tokens, ["member-%d" % i for i in range(12)], [False] * 12,
        options=ShortMemeOptions(min_freq=10, min_occ=10, min_senders=4,
                                 min_frame_share=0, max_link_ratio=1),
    )
    assert len(result.items) == 1
    item = result.items[0]
    assert item.occ == 12
    assert {row["text"] for row in item.variants} == {"笑死", "笑死我", "笑死我了"}


def test_internal_fragments_cannot_reuse_full_expression_support():
    segmenter = Segmenter()
    texts = ["笑死了"] * 24 + ["笑死我了"] * 16
    result = mine_short_memes(
        texts, [segmenter.cut(text) for text in texts],
        ["member-%d" % (i % 4) for i in range(len(texts))], [False] * len(texts),
    )
    assert [item.text for item in result.items] == ["笑死"]
    assert result.items[0].occ == 40
    assert sum(result.candidate_usage["笑死"].values()) == 40


def test_independent_fragment_in_same_message_survives_with_its_own_evidence():
    segmenter = Segmenter()
    texts = ["笑死了"] * 24 + ["笑死了，死了"] * 12
    senders = ["laugher-%d" % (i % 4) for i in range(24)] + ["other"] * 12
    stamps = [1_800_000_000_000 + i * 86_400_000 for i in range(36)]
    result = mine_short_memes(
        texts, [segmenter.cut(text) for text in texts], senders, [False] * 36,
        timestamps_per_text=stamps,
        options=ShortMemeOptions(min_senders=1),
    )
    items = {item.text: item for item in result.items}
    assert items["笑死"].occ == 36
    assert items["死了"].occ == 12
    assert items["死了"].senders == 1
    assert items["死了"].variants == [{"text": "死了", "count": 12}]
    assert result.candidate_usage["死了"] == {"other": 12}
    assert result.temporal_evidence["死了"]["days"] == 12
