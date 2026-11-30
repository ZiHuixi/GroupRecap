# -*- coding: utf-8 -*-
"""新词发现（words.py）单元测试。

写之前先记住这几条实测出来的硬事实，否则用例会写「测了个寂寞」：

* **邻接熵闸门是硬的**。「笑死」在「笑死我了」这种 100% 固定右邻接的语料里
  右熵恒为 0，任何基于熵的方案都捞不出来；所以**同一句话重复 N 次**永远
  进不了 `discovered`，只能在 `merged` 里看到。要测新词发现必须让候选词
  左右两侧都接 >= 3 种不同 token（见 `_corpus`）。
* `discover()` 的三个入参必须等长，已经改成显式 ValueError。旧实现是
  在循环里 `texts[idx]` 抛 IndexError，看起来像数据坏了一半。
* `freq_dict`（已知词表）是**子串剪枝**用的：左右两半都是已知多字词的候选
  直接丢。不传等于把这道闸门整个关掉 —— 现在构造时给了 segmenter 就会
  自动补上 `segmenter.known_words`，但显式传 `{}` 仍表示「不剪枝」。
* `finalize_word_frequency` 里单字必须过独立性闸门（ratio >= 0.01 且
  independent >= 5），否则「的」「不」会霸榜；非单字没有这道闸门。
* 排序是 `(-freq, -len(word), word)`：同频先看长度降序再看字典序。

全部夹具都是合成文本，不读 exports/ 下的真实导出，也不断言 jieba 词典的
具体内容（词典版本会变，只会让用例假红）。
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import asdict

import pytest

from app.measure.toolkit.segment import SegmentOptions, Segmenter
from app.measure.toolkit.words import (
    MAX_NGRAM,
    SENTENCE_FINAL_PARTICLES,
    WORD_LEAD_STOP,
    WORD_TAIL_STOP,
    WordEntry,
    WordMiner,
    WordMiningOptions,
    WordMiningResult,
    _alternation,
    _greedy_merge,
    _ngram_frequencies,
    analyze_single_chars,
    calculate_entropy,
    counted_word_resolver,
    finalize_word_frequency,
    is_plausible_word,
)

# ---------------------------------------------------------------- 夹具与工具

#: 左邻接的 12 种不同 token（熵 ≈ log2(12) = 3.58，远高于默认 0.5）
LEFT_CTX = ["今天", "昨天", "刚才", "老板", "兄弟", "老铁", "各位", "我们", "他们", "这个", "那个", "服了"]
#: 右邻接的 12 种不同 token
RIGHT_CTX = ["啊", "呀", "吧", "呢", "吗", "哦", "哈", "嘛", "呗", "啦", "哇", "咯"]


@pytest.fixture(scope="module")
def segmenter() -> Segmenter:
    return Segmenter(SegmentOptions(use_stopwords=False))


def _corpus(candidate: str, *, times: int = 60) -> list:
    """把 candidate 嵌进**左右邻接都足够多样**的句子里。

    这是测新词发现的唯一正确姿势：两侧都有 12 种邻接，熵才过得去。
    """

    return [LEFT_CTX[i % len(LEFT_CTX)] + candidate + RIGHT_CTX[i % len(RIGHT_CTX)] for i in range(times)]


def _result(
    freq=None,
    *,
    single=None,
    contributors=None,
    samples=None,
    discovered=None,
    merged=None,
) -> WordMiningResult:
    """手搓一个 WordMiningResult，绕开分词器直测 finalize 的闸门。"""

    return WordMiningResult(
        discovered=set(discovered or ()),
        merged=dict(merged or {}),
        word_freq=Counter(freq or {}),
        word_contributors=dict(contributors or {}),
        word_samples=dict(samples or {}),
        single_char_stats=dict(single or {}),
    )


class _FakeIdentity:
    """只实现 finalize 用到的 name_of。"""

    def name_of(self, key: str) -> str:
        return "名字-" + key if key else ""


# ------------------------------------------------------------------ 邻接熵


def test_entropy_of_empty_and_single_family_is_zero() -> None:
    assert calculate_entropy({}) == 0.0
    assert calculate_entropy({"a": 5}) == 0.0


def test_entropy_is_log2_of_family_size_for_uniform() -> None:
    assert calculate_entropy({"a": 1, "b": 1}) == pytest.approx(1.0)
    assert calculate_entropy({"a": 1, "b": 1, "c": 1, "d": 1}) == pytest.approx(2.0)


def test_entropy_ignores_zero_and_negative_buckets() -> None:
    assert calculate_entropy({"a": 0, "b": 2}) == 0.0
    assert calculate_entropy({"a": 2, "b": -3}) == pytest.approx(0.0)


def test_entropy_is_maximal_for_flat_distribution() -> None:
    skew = calculate_entropy({"a": 90, "b": 10})
    flat = calculate_entropy({"a": 50, "b": 50})
    assert flat > skew


# ------------------------------------------------------------------ 合法性剪枝


def test_plausible_word_rejects_too_short_and_too_long() -> None:
    assert is_plausible_word("喵") is False, "单字不算新词"
    assert is_plausible_word("") is False
    assert is_plausible_word("一" * (MAX_NGRAM + 1)) is False


def test_plausible_word_rejects_leading_and_trailing_function_words() -> None:
    lead = next(iter(WORD_LEAD_STOP))
    tail = next(iter(WORD_TAIL_STOP))
    assert is_plausible_word(lead + "喵喵") is False
    assert is_plausible_word("喵喵" + tail) is False


def test_plausible_word_rejects_bad_characters() -> None:
    assert is_plausible_word("a b") is False
    assert is_plausible_word("a_b") is False


def test_plausible_word_rejects_doubled_halves_only_when_long_enough() -> None:
    """「上号上号」是复制粘贴痕迹；「绝绝」这种叠字黑话要留下。"""

    assert is_plausible_word("上号上号") is False
    assert is_plausible_word("绝绝") is True, "长度 < 4 的叠字不按重复判"


def test_plausible_word_rejects_known_word_splits() -> None:
    """左右两半都是已知**多字**词 -> 是两条独立成分被熵粘起来，不是新词。"""

    assert is_plausible_word("白开水面包", {"白开水": 5, "面包": 3}) is False


def test_plausible_word_keeps_single_char_splits() -> None:
    """单字必然在词典里，按子串剪枝会把「蚌埠住」这类真词误杀，所以只查多字。"""

    assert is_plausible_word("喝白开水", {"喝": 5, "白开水": 5}) is True


def test_plausible_word_without_dict_skips_substring_pruning() -> None:
    assert is_plausible_word("白开水面包") is True


# ------------------------------------------------------------------ 新词发现


def test_discover_finds_word_with_diverse_neighbours(segmenter: Segmenter) -> None:
    texts = _corpus("蚌埠住了")
    tokens = [segmenter.cut(text) for text in texts]
    miner = WordMiner(WordMiningOptions(new_word_min_freq=5), segmenter)
    result = miner.discover(texts, tokens)

    assert "蚌埠住了" in result.discovered
    assert result.scanned_messages == len(texts)
    assert result.word_freq["蚌埠住了"] > 0, "新词要出现在最终词频里"


def test_discover_rejects_fixed_right_neighbour(segmenter: Segmenter) -> None:
    """「笑死我了」型语料：右邻接恒为「我」，熵恒为 0，捞不出来。

    固定上下文会限制邻接熵；这里检查算法保留这一边界。
    """

    texts = ["今天笑死我了"] * 300
    tokens = [segmenter.cut(text) for text in texts]
    miner = WordMiner(WordMiningOptions(new_word_min_freq=10), segmenter)

    assert "笑死" not in miner.discover(texts, tokens).discovered


def test_discover_respects_min_freq(segmenter: Segmenter) -> None:
    texts = _corpus("蚌埠住了", times=10)
    tokens = [segmenter.cut(text) for text in texts]
    high = WordMiner(WordMiningOptions(new_word_min_freq=100), segmenter)
    low = WordMiner(WordMiningOptions(new_word_min_freq=5), segmenter)

    assert "蚌埠住了" not in high.discover(texts, tokens).discovered
    assert "蚌埠住了" in low.discover(texts, tokens).discovered


def test_discover_uses_segmenter_dictionary_as_freq_dict(segmenter: Segmenter) -> None:
    """给了 segmenter 就该自动拿它的词典做子串剪枝，不该取决于调用姿势。"""

    candidate = "版本真的"
    assert is_plausible_word(candidate, segmenter.known_words) is False
    assert is_plausible_word(candidate, {}) is True

    texts = _corpus(candidate)
    tokens = [segmenter.cut(text) for text in texts]
    miner = WordMiner(WordMiningOptions(new_word_min_freq=5), segmenter)

    assert candidate not in miner.discover(texts, tokens).discovered
    # 显式传空表 = 主动关掉子串剪枝，候选才过
    assert candidate in miner.discover(texts, tokens, freq_dict={}).discovered


@pytest.mark.parametrize("candidate", ["卡西米尔", "影之刃"])
def test_discovery_uses_actual_candidate_segmentation_for_dictionary_pruning(
    candidate: str, segmenter: Segmenter
) -> None:
    texts = _corpus(candidate)
    tokens = [segmenter.cut(text) for text in texts]
    miner = WordMiner(WordMiningOptions(new_word_min_freq=5, enable_merge=False), segmenter)

    result = miner.discover(texts, tokens)

    assert candidate in result.discovered
    assert result.word_freq[candidate] == len(texts)


def test_reprocess_prefers_supported_word_inside_overlapping_token_and_candidate(segmenter):
    text = "玩影之刃吗"
    tokens = segmenter.cut_filtered(text)
    miner = WordMiner(segmenter=segmenter)

    result = miner._reprocess([text], [tokens], {"影之刃", "玩影之刃"}, {},
                              term_support={"影之刃": 120, "玩影之刃": 36})

    assert result.word_freq["影之刃"] == 1
    assert result.word_freq.get("玩影之刃", 0) == 0


def test_reprocess_assigns_each_independent_span_and_keeps_standalone_forms(segmenter):
    terms = {"雪原城", "雪原", "雪原城的", "冰刃"}
    texts = ["冰刃，雪原城的入口，冰刃，雪原城，雪原"]
    tokens = [["冰刃", "雪原", "城", "的", "入口", "冰刃", "雪原", "城", "雪原"]]
    result = WordMiner(segmenter=segmenter)._reprocess(
        texts, tokens, terms, {}, term_support={"雪原城": 42, "雪原": 47, "雪原城的": 22, "冰刃": 20},
    )
    assert result.word_freq == {"雪原城": 2, "雪原": 1, "冰刃": 2, "的": 1, "入口": 1}


def test_latin_discovery_counts_only_whole_occurrences_and_replays_their_offsets(segmenter):
    text = "Claude，Black，2laX，前la，LA"
    texts = [text] * 4
    tokens = segmenter.cut_filtered(text)
    options = WordMiningOptions(max_ngram=2, new_word_min_freq=4, pmi_threshold=0,
                                entropy_threshold=0, enable_merge=False)
    result = WordMiner(options, segmenter).discover(texts, [tokens] * len(texts))

    assert result.discovery_evidence["la"]["freq"] == 4
    assert result.word_freq == {"claude": 4, "black": 4, "2lax": 4, "前": 4, "la": 8, "，": 16}
    resolve = counted_word_resolver(result, (), ())
    positions = [start for start, word in resolve(text, tokens, (), segmenter.cut(text)) if word.lower() == "la"]
    assert positions == [text.index("前la") + 1, text.index("LA")]


def test_discovery_recovers_lower_frequency_name_from_shared_fragment():
    class NameSegmenter:
        known_words = {"珀芮": 1}

        def cut(self, word):
            return ["珀芮", "泽恩"] if word == "珀芮泽恩" else [word]

    common = _corpus("芮泽塔", times=40)
    rare = _corpus("珀芮泽恩", times=12)
    texts = common + rare
    tokens = [["芮", "泽塔"] for _ in common] + [["珀芮", "泽恩"] for _ in rare]
    miner = WordMiner(WordMiningOptions(enable_merge=False), NameSegmenter())
    result = miner.discover(texts, tokens)

    assert result.word_freq["芮泽塔"] == len(common)
    assert result.word_freq["珀芮泽恩"] == len(rare)
    assert result.word_freq["芮泽"] == 0


@pytest.mark.parametrize("text,word", [
    ("预约终末地吧", "终末地"),
    ("玩影之刃吗", "影之刃"),
    ("协议卡西米尔大c", "卡西米尔"),
])
def test_reprocess_keeps_discovered_words_across_filtered_token_gaps(text, word):
    from app.measure.toolkit.segment import load_stopwords

    segmenter = Segmenter(stopwords=set(load_stopwords()))
    tokens = segmenter.cut_filtered(text)
    result = WordMiner(segmenter=segmenter)._reprocess(
        [text], [tokens], {word}, {}, term_support={word: 10}
    )

    assert result.word_freq[word] == 1
    assert result.word_freq.get("终末", 0) == 0
    assert result.word_freq.get("之刃", 0) == 0
    assert result.word_freq.get("西米尔", 0) == 0


def test_discover_on_empty_input_returns_empty(segmenter: Segmenter) -> None:
    result = WordMiner(WordMiningOptions(), segmenter).discover([], [])

    assert result.discovered == set()
    assert result.merged == {}
    assert not result.word_freq
    assert result.scanned_messages == 0
    assert result.regex_hits == 0


def test_discover_validates_lengths(segmenter: Segmenter) -> None:
    """三个入参必须等长 —— 旧实现是在循环里抛 IndexError。"""

    miner = WordMiner(WordMiningOptions(), segmenter)

    with pytest.raises(ValueError, match="tokens_per_text"):
        miner.discover(["一条"], [["一"], ["条"]])
    with pytest.raises(ValueError, match="senders_per_text"):
        miner.discover(["一条"], [["一条"]], senders_per_text=["u1", "u2"])


# ------------------------------------------------------------------ 词组合并


def test_merge_keeps_particle_ending(segmenter: Segmenter) -> None:
    """右半边单字只放行句末语气词：「破防了」留，「中早八」丢。"""

    miner = WordMiner(WordMiningOptions(merge_min_freq=2), segmenter)
    merged = miner._merge_word_pairs([["破防", "了"]] * 5)
    assert "破防了" in merged
    assert merged["破防了"][0] == "破防"
    assert merged["破防了"][2] == 5
    assert merged["破防了"][3] == pytest.approx(1.0)


def test_merge_rejects_single_char_left_half(segmenter: Segmenter) -> None:
    """单字左半边几乎全是切分边界残留（「中」+「上号」）。"""

    miner = WordMiner(WordMiningOptions(merge_min_freq=2), segmenter)
    assert miner._merge_word_pairs([["中", "上号"]] * 5) == {}


def test_merge_rejects_non_particle_right_half(segmenter: Segmenter) -> None:
    miner = WordMiner(WordMiningOptions(merge_min_freq=2), segmenter)
    assert miner._merge_word_pairs([["版本", "八"]] * 5) == {}
    assert "八" not in SENTENCE_FINAL_PARTICLES


def test_merge_rejects_digit_tokens(segmenter: Segmenter) -> None:
    miner = WordMiner(WordMiningOptions(merge_min_freq=2), segmenter)
    assert miner._merge_word_pairs([["版本", "123"]] * 5) == {}


def test_merge_respects_max_len(segmenter: Segmenter) -> None:
    miner = WordMiner(WordMiningOptions(merge_min_freq=2, merge_max_len=3), segmenter)
    assert miner._merge_word_pairs([["版本号", "真的"]] * 5) == {}


def test_merge_respects_probability_threshold(segmenter: Segmenter) -> None:
    miner = WordMiner(WordMiningOptions(merge_min_freq=2, merge_min_prob=0.9), segmenter)
    tokens = [["版本", "号"], ["版本", "真的"]] + [["版本", "号"]] * 8
    assert miner._merge_word_pairs(tokens) == {}


def test_merge_is_skipped_when_disabled(segmenter: Segmenter) -> None:
    texts = _corpus("版本真的")
    tokens = [segmenter.cut(text) for text in texts]
    miner = WordMiner(WordMiningOptions(enable_merge=False), segmenter)
    assert miner.discover(texts, tokens).merged == {}


def test_doubled_phrase_is_merged_but_not_discovered(segmenter: Segmenter) -> None:
    """整句重复 N 次：熵闸门全灭，但词组合并能捞到相邻对。"""

    texts = ["这个版本真的坐牢"] * 60
    tokens = [segmenter.cut(text) for text in texts]
    result = WordMiner(WordMiningOptions(top_n=50), segmenter).discover(texts, tokens)

    assert result.discovered == set()
    assert result.merged, "词组合并要能捞到东西"
    assert all(len(key) <= WordMiningOptions().merge_max_len for key in result.merged)


# --------------------------------------------------------------- 词频重算


def test_reprocess_counts_contributors_and_samples(segmenter: Segmenter) -> None:
    texts = _corpus("蚌埠住了", times=40)
    tokens = [segmenter.cut(text) for text in texts]
    senders = ["u1"] * 20 + ["u2"] * 20
    result = WordMiner(WordMiningOptions(new_word_min_freq=5), segmenter).discover(
        texts, tokens, senders_per_text=senders
    )

    assert result.word_contributors["蚌埠住了"]["u1"] == 20
    assert result.word_contributors["蚌埠住了"]["u2"] == 20
    assert result.word_samples["蚌埠住了"], "要有例句存档"
    assert all(len(rows) <= 30 for rows in result.word_samples.values()), "例句上限 30 条"


def test_reprocess_reports_regex_hits(segmenter: Segmenter) -> None:
    """regex_hits 是「命中了新词的消息数」，用来核对那条 15.5x 的交替正则优化。"""

    texts = _corpus("蚌埠住了")
    tokens = [segmenter.cut(text) for text in texts]
    result = WordMiner(WordMiningOptions(new_word_min_freq=5), segmenter).discover(texts, tokens)

    assert 0 < result.regex_hits <= result.scanned_messages


def test_alternation_prefers_longer_branch() -> None:
    pattern = _alternation(["上号", "上号上号"])
    assert pattern.pattern.startswith("上号上号"), "长词必须排在前面"
    assert pattern.search("上号上号") is not None


def test_alternation_of_nothing_never_matches() -> None:
    pattern = _alternation([])
    assert pattern.search("上号上号") is None


def test_greedy_merge_takes_longest_match_first() -> None:
    assert _greedy_merge(["上", "号", "了"], {"上号"}, 2) == ["上号", "了"]
    assert _greedy_merge(["上", "号", "上", "号"], {"上号", "上号上号"}, 4) == ["上号上号"]
    assert _greedy_merge([], {"上号"}, 2) == []


def test_greedy_merge_leaves_unknown_tokens_alone() -> None:
    assert _greedy_merge(["甲", "乙", "丙"], set(), 2) == ["甲", "乙", "丙"]


# -------------------------------------------------------------- 单字独立性


def test_analyze_single_chars_counts_solo_and_boundary() -> None:
    stats = analyze_single_chars(["喵", "喵喵喵", "好 喵"])
    total, independent, ratio = stats["喵"]

    assert total == 5
    assert independent == pytest.approx(2.0)
    assert ratio == pytest.approx(0.4)


def test_analyze_single_chars_ignores_digits_and_letters() -> None:
    stats = analyze_single_chars(["abc"])
    assert set(stats) == {"a", "b", "c"}
    assert all(values[1] == 0.0 for values in stats.values())


def test_analyze_single_chars_on_empty_input() -> None:
    assert analyze_single_chars([]) == {}


# ------------------------------------------------------------ finalize 闸门


def test_finalize_rejects_single_chars_without_independence() -> None:
    """「的」高频但从不独立出现 -> 必须被挡掉，否则它会霸榜。"""

    result = _result(
        {"喵": 5, "的": 500, "好": 3},
        single={"喵": (5, 5, 1.0), "的": (500, 1, 0.002), "好": (3, 5, 1.6)},
    )
    words = [entry.word for entry in finalize_word_frequency(result)]

    assert words == ["喵", "好"]
    assert "的" not in words


def test_finalize_drops_single_chars_without_stats() -> None:
    result = _result({"喵": 5})
    assert finalize_word_frequency(result) == []


def test_finalize_enforces_word_length_bounds() -> None:
    result = _result({"喵喵喵喵喵喵喵喵喵喵喵": 9}, single={})
    assert finalize_word_frequency(result) == []

    short = _result({"喵": 5}, single={"喵": (5, 5, 1.0)})
    assert finalize_word_frequency(short, WordMiningOptions(min_word_len=2)) == []


def test_finalize_drops_junk_but_keeps_emoji() -> None:
    result = _result(
        {"123": 5, "!!!": 5, "😂": 5, "喵": 5},
        single={"😂": (5, 5, 1.0), "喵": (5, 5, 1.0)},
    )
    assert sorted(entry.word for entry in finalize_word_frequency(result)) == ["喵", "😂"]


def test_finalize_respects_min_freq() -> None:
    result = _result({"低": 1, "高": 9}, single={"低": (1, 99, 99.0), "高": (9, 99, 11.0)})
    assert [entry.word for entry in finalize_word_frequency(result, WordMiningOptions(min_freq=5))] == ["高"]


def test_finalize_sorts_by_freq_then_length_then_text() -> None:
    result = _result({"bb": 5, "aa": 5, "cccc": 5, "aaa": 5})
    assert [entry.word for entry in finalize_word_frequency(result)] == ["cccc", "aaa", "aa", "bb"]


def test_finalize_truncates_to_top_n() -> None:
    result = _result({("甲" * (i + 2)): 10 - i for i in range(1, 8)})
    assert len(finalize_word_frequency(result, WordMiningOptions(top_n=3))) == 3


def test_finalize_fills_rank_sender_and_sample(segmenter: Segmenter) -> None:
    texts = _corpus("蚌埠住了", times=40)
    tokens = [segmenter.cut(text) for text in texts]
    senders = ["u1"] * 20 + ["u2"] * 20
    mining = WordMiner(WordMiningOptions(new_word_min_freq=5), segmenter).discover(
        texts, tokens, senders_per_text=senders
    )
    entries = finalize_word_frequency(mining, identity=_FakeIdentity(), sample_count=3)

    assert entries, "至少要产出一行"
    assert [entry.rank for entry in entries] == list(range(1, len(entries) + 1))
    target = next(entry for entry in entries if entry.word == "蚌埠住了")
    assert isinstance(target, WordEntry)
    assert target.top_sender in ("u1", "u2")
    assert target.top_sender_name == "名字-" + target.top_sender
    assert len(target.sample) <= 80, "例句要截断，别把整条消息塞进报告"
    assert target.is_single_char is False


def test_finalize_without_identity_leaves_names_blank() -> None:
    result = _result({"喵喵": 3}, contributors={"喵喵": Counter({"u1": 2, "u2": 1})})
    entry = finalize_word_frequency(result)[0]

    assert entry.top_sender == "u1"
    assert entry.top_sender_name == ""


def test_finalize_is_json_serializable() -> None:
    """WordEntry 是 frozen+slots 的 dataclass：没有 __dict__，要用 asdict 展。"""

    result = _result({"喵喵": 3}, contributors={"喵喵": Counter({"u1": 1})}, samples={"喵喵": ["例句"]})
    payload = [asdict(entry) for entry in finalize_word_frequency(result)]

    assert set(payload[0]) == {
        "rank", "word", "freq", "length", "is_single_char", "top_sender", "top_sender_name", "sample"
    }
    assert json.loads(json.dumps(payload, ensure_ascii=False)) == payload


@pytest.mark.parametrize("candidate,max_ngram", [("星际鲸落者", 5), ("星际鲸落使者", 6)])
def test_discovery_includes_configured_maximum_length(candidate, max_ngram):
    texts = _corpus(candidate)
    result = WordMiner(WordMiningOptions(max_ngram=max_ngram, new_word_min_freq=5,
                                         enable_merge=False)).discover(
        texts, [[text] for text in texts], freq_dict={})
    assert candidate in result.discovered
    evidence = result.discovery_evidence[candidate]
    assert evidence["freq"] == evidence["documentFreq"] == len(texts)
    assert evidence["minPMI"] >= 2
    assert evidence["leftEntropy"] >= .5 and evidence["rightEntropy"] >= .5
    assert evidence["leftAccessorVariety"] > 1 and evidence["rightAccessorVariety"] > 1
    # Discovery cannot silently split existing tokens or overwrite manual rules.
    assert candidate in result.unapplied_discovered
    assert candidate not in result.applied_terms


def test_merge_honors_six_character_limit_and_applied_diagnostics():
    texts = ["宇宙星鲸落者"] * 4
    tokens = [["宇宙星", "鲸落者"]] * 4
    options = WordMiningOptions(new_word_min_freq=100, merge_min_freq=2, merge_max_len=6)
    result = WordMiner(options).discover(texts, tokens)
    assert result.merged["宇宙星鲸落者"][2] == 4
    assert result.word_freq == Counter({"宇宙星鲸落者": 4})
    assert result.applied_terms == {"宇宙星鲸落者": 4}


def test_single_message_repetition_does_not_manufacture_document_support():
    word = "星际鲸落"
    text = "，".join(_corpus(word))
    miner = WordMiner(WordMiningOptions(new_word_min_freq=5, enable_merge=False))
    assert word not in miner.discover([text], [[text]], freq_dict={}).discovered
    repeated = miner.discover([text, text], [[text], [text]], freq_dict={})
    assert word in repeated.discovered
    assert repeated.discovery_evidence[word]["freq"] == 120
    assert repeated.discovery_evidence[word]["documentFreq"] == 2


def test_merge_requires_message_support_when_frequency_threshold_exceeds_one():
    tokens = ["破防", "了"] * 40
    miner = WordMiner(WordMiningOptions(merge_min_freq=2))
    assert miner._merge_word_pairs([tokens]) == {}
    assert miner._merge_word_pairs([tokens, tokens])["破防了"][2] == 80
    permissive = WordMiner(WordMiningOptions(merge_min_freq=1))
    assert permissive._merge_word_pairs([["破防", "了"]])["破防了"][2] == 1


def test_weighted_ngram_counts_match_expanded_occurrence_reference():
    sentences = ["春日星际鲸落", "春日星际鲸落", "鲸落鲸落", "鲸落鲸落", "夏夜鲸落"]
    actual_ngrams, actual_chars = _ngram_frequencies(Counter(sentences), 5)
    expected = Counter(sentence[i:i + n] for sentence in sentences
                       for n in range(2, 6) for i in range(len(sentence) - n + 1))
    assert actual_ngrams == expected
    assert actual_chars == Counter("".join(sentences))


def test_accessor_variety_excludes_sentence_boundaries():
    word = "星际鲸落"
    texts = [word, "春" + word, word + "秋", "夏" + word + "冬"] * 4
    result = WordMiner(WordMiningOptions(new_word_min_freq=2, enable_merge=False,
                                         pmi_threshold=0)).discover(
        texts, [[text] for text in texts], freq_dict={})
    assert result.discovery_evidence[word]["leftAccessorVariety"] == 2
    assert result.discovery_evidence[word]["rightAccessorVariety"] == 2
