# -*- coding: utf-8 -*-
"""拼词候选（wordpair.py）单元测试。

核心坑（写在这里，防止后来者再踩一次）
--------------------------------------
mine_word_pairs 的熵闸门是 **strict** 的：候选必须同时满足
pmi >= min_pmi 与 min(h_left, h_right) >= min_entropy，而
WordPairResult.candidates 只取 strict 的子集（再剔除 func_risk，
再按 top_n 截断）。于是：

* **同一句话重复 N 次 -> 左右邻接熵恒为 0 -> strict 全灭 -> candidates 永远为空。**
  这类输入只会出现在 near_miss 里。夹具必须让候选词**两侧都接 >= 3 种不同
  token**，否则整个用例永远跑在空集合上（测了个寂寞）。
* stats["suggested"] **必须**和 candidates 同源（都是截断后的一批）。它曾经
  统计 clean 全量、与列表长度对不上，现已改成先截断后统计（见 BUGS-FOUND.md WP-1）。
* 超长 token 是**子句边界**，不是「被忽略」。丢掉它会让两侧本来不相邻的 token
  贴在一起产出假候选（WP-3）。

全部夹具都是纯合成 token 序列：不依赖 jieba 词典的具体切分、不读
exports/ 下的真实导出，也不用时间戳/绝对路径。
"""

from __future__ import annotations

import json
import math

import pytest

from app.measure.toolkit.wordpair import (
    FUNC_MULTI,
    WordPairCandidate,
    WordPairOptions,
    WordPairResult,
    _score,
    entropy,
    format_table,
    is_punct,
    mine_word_pairs,
    pick_examples,
    probe,
    tokenize,
)

# ------------------------------------------------------------------ 夹具工具


def _cut2(text: str):
    """无 jieba 依赖的确定性切词器：每 2 个字符一个 token。"""

    return [text[i : i + 2] for i in range(0, len(text), 2)]


#: 左邻接的 6 种不同 token（熵 = log2(6) 约 2.585，远高于默认 0.8）
LEFT_CTX = ["甲乙", "丙丁", "戊己", "庚辛", "壬癸", "子丑"]
#: 右邻接的 6 种不同 token
RIGHT_CTX = ["号楼", "面层", "站区", "图库", "文山", "书海"]


def _noise(n: int = 120):
    """纯 ASCII 噪声句：抬高总 pair 数，让 PMI 落在可解释的区间。

    这些 token 不含 CJK，会被 CJK.search(ab) 过滤，不会混进 rows。
    """

    out = []
    for i in range(n):
        out.append(
            "z%02d" % (i % 50)
            + "y%02d" % ((i + 1) % 50)
            + "x%02d" % ((i + 2) % 50)
            + "w%02d" % ((i + 3) % 50)
        )
    return out


def _corpus(pairs, repeats: int = 60, noise: int = 120):
    """构造「左右各 6 种邻接」的语料，pairs 是 [(左词, 右词), ...]。"""

    out = []
    for k in range(repeats):
        for left, right in pairs:
            out.append(LEFT_CTX[k % 6] + left + right + RIGHT_CTX[k % 6])
    return out + _noise(noise)


# ------------------------------------------------------------------ tokenize


def test_tokenize_splits_clauses_on_punctuation() -> None:
    clauses = tokenize("甲乙，丙丁。戊己", _cut2)
    assert clauses == [["甲乙"], ["丙丁"], ["戊己"]]


def test_tokenize_drops_blank_punct_and_overlong_tokens() -> None:
    def cut(_text: str):
        return ["甲乙", "", "，", "一二三四五六七", "丙丁"]

    # max_token_len=6：7 字的 token **当子句边界**处理（不是被忽略后让两侧贴合）；
    # 空串与纯标点直接被丢弃，不产生边界（它们本来就在标点/空白上切过）。
    assert tokenize("任意", cut, max_token_len=6) == [["甲乙"], ["丙丁"]]
    # 放宽到 8 字后同一个 token 被保留
    assert tokenize("任意", cut, max_token_len=8) == [["甲乙", "一二三四五六七", "丙丁"]]


def test_tokenize_overlong_token_does_not_glue_neighbours() -> None:
    """超长 token 两侧的词不得因此变成相邻对（BUGS-FOUND WP-3 的回归用例）。"""

    def cut(_text: str):
        return ["甲乙", "终末", "超长超长超长啥", "地上", "号楼"]

    clauses = tokenize("任意", cut, max_token_len=6)
    assert clauses == [["甲乙", "终末"], ["地上", "号楼"]]
    # 关键不变量：不存在跨过超长 token 的相邻对
    pairs = [(toks[i], toks[i + 1]) for toks in clauses for i in range(len(toks) - 1)]
    assert ("终末", "地上") not in pairs


def test_tokenize_skips_clauses_that_end_up_empty() -> None:
    # 全是标点的子句被丢掉，不会留下空列表
    assert tokenize("，，。。", _cut2) == []


def test_tokenize_with_jieba_preserves_every_character() -> None:
    """不锁定 jieba 的具体切分（词典会变），只锁「不丢字」这个不变量。"""

    jieba = pytest.importorskip("jieba")
    clauses = tokenize("终末地上号", jieba.lcut)
    assert clauses, "至少应切出一个子句"
    assert "".join(clauses[0]) == "终末地上号"


# ------------------------------------------------------------------ is_punct


@pytest.mark.parametrize(
    ("token", "expected"),
    [
        ("，", True),
        ("。！？", True),
        ("", True),
        ("   ", True),
        ("a", False),
        ("a，", False),
        ("1", False),
    ],
)
def test_is_punct_table(token: str, expected: bool) -> None:
    assert is_punct(token) is expected


# ------------------------------------------------------------------ entropy


def test_entropy_empty_and_single_value_are_zero() -> None:
    assert entropy({}) == 0.0
    assert entropy({"a": 5}) == 0.0
    assert entropy({"a": 1, "b": 0}) == 0.0  # 只有一项有质量


def test_entropy_uniform_four_values_is_two_bits() -> None:
    assert entropy({"a": 1, "b": 1, "c": 1, "d": 1}) == pytest.approx(2.0)


@pytest.mark.parametrize(
    "counter",
    [
        {"a": 1, "b": 1},
        {"a": 2, "b": 1, "c": 1},
        {"a": 7, "b": 3, "c": 11, "d": 2},
    ],
)
def test_entropy_matches_shannon_formula(counter) -> None:
    total = sum(counter.values())
    expected = -sum((v / total) * math.log2(v / total) for v in counter.values())
    assert entropy(counter) == pytest.approx(expected, abs=1e-12)


def test_entropy_is_bounded_by_log2_of_support() -> None:
    counter = {"a": 5, "b": 3, "c": 2}
    assert 0.0 < entropy(counter) <= math.log2(len(counter))


# ------------------------------------------------------------------ _score


def test_score_matches_documented_value() -> None:
    # weight=log2(41)=5.358, strength=6.9/12, freedom=min(1, 1.0/3)=0.333…
    assert _score(40, 6.9, 1.0, 1.2) == 2.395


def test_score_bounds() -> None:
    assert _score(0, 0.0, 0.0, 0.0) == 0.0
    # freq=1 -> weight=1；PMI 拉满 -> strength=1；两侧熵 >= 3 -> freedom=1
    assert _score(1, 12.0, 3.0, 3.0) == 1.0
    # 负 PMI 被 max(0, pmi) 夹住，不会产生负分
    assert _score(1, -5.0, 0.0, 0.0) == 0.16


def test_score_is_monotone_in_frequency() -> None:
    scores = [_score(f, 6.0, 1.5, 1.5) for f in (20, 40, 80)]
    assert scores == sorted(scores)
    assert len(set(scores)) == 3


# ------------------------------------------------------------------ 主流程


def test_mine_word_pairs_finds_pair_with_rich_context() -> None:
    corpus = _corpus([("终末", "地上")])
    result = mine_word_pairs(corpus, _cut2, options=WordPairOptions())

    assert isinstance(result, WordPairResult)
    assert result.stats["corpus"] == len(corpus)

    ab = {c.ab: c for c in result.candidates}
    assert "终末地上" in ab

    cand = ab["终末地上"]
    assert cand.freq == 60
    assert cand.a == "终末" and cand.b == "地上"
    assert cand.pmi > 3.0
    assert cand.h_left > 0.8 and cand.h_right > 0.8
    assert cand.func_risk is False
    assert cand.both_multi is True
    assert cand.examples, "命中候选必须带例句"


def test_mine_word_pairs_zero_entropy_never_reaches_candidates() -> None:
    """文档化的关键行为：同一句重复 -> 邻接熵恒 0 -> 只能进 near_miss。"""

    corpus = ["甲乙终末地上号楼"] * 40
    result = mine_word_pairs(corpus, _cut2, options=WordPairOptions())

    assert result.candidates == []
    assert result.suggested == []
    assert result.stats["rows"] >= 1, "行应该被算出来，只是没通过严格闸门"
    assert result.stats["strict"] == 0
    assert result.near_miss, "未达标的候选必须能在 near_miss 里被看到"
    for cand in result.near_miss:
        assert cand.h_left == 0.0
        assert cand.h_right == 0.0


def test_mine_word_pairs_min_freq_gate() -> None:
    corpus = _corpus([("终末", "地上")], repeats=60)
    strict = mine_word_pairs(corpus, _cut2, options=WordPairOptions(min_freq=60))
    assert [c.ab for c in strict.candidates] == ["终末地上"]

    blocked = mine_word_pairs(corpus, _cut2, options=WordPairOptions(min_freq=61))
    assert blocked.candidates == []
    assert blocked.stats["rawHits"] == 0


def test_mine_word_pairs_top_n_truncates_but_stats_keep_full_count() -> None:
    corpus = _corpus([("终末", "地上"), ("绷住", "不了")], repeats=60)
    result = mine_word_pairs(corpus, _cut2, options=WordPairOptions(top_n=1))

    assert len(result.candidates) == 1
    assert result.stats["clean"] == 2, "clean 是截断前的全量计数"
    # suggested 与 candidates 同源：必须在截断之后统计（BUGS-FOUND WP-1）
    assert result.stats["suggested"] == len(result.suggested)


def test_mine_word_pairs_score_cutoff_controls_suggested() -> None:
    corpus = _corpus([("终末", "地上"), ("绷住", "不了")], repeats=60)

    default = mine_word_pairs(corpus, _cut2, options=WordPairOptions())
    assert default.candidates, "应该有候选"
    assert default.suggested == [], "默认 4.5 的截断点不该放进 3.x 分的候选"
    assert default.cutoff == 4.5

    loose = mine_word_pairs(corpus, _cut2, options=WordPairOptions(score_cutoff=1.0))
    assert len(loose.suggested) == len(loose.candidates)
    assert loose.as_dict()["cutoff"] == 1.0


def test_mine_word_pairs_skips_words_already_in_dictionary() -> None:
    corpus = _corpus([("终末", "地上")])
    result = mine_word_pairs(
        corpus, _cut2, options=WordPairOptions(), known_words={"终末地上"}
    )

    assert result.stats["inDict"] == 1
    assert result.stats["rows"] == 0
    assert "终末地上" not in {c.ab for c in result.candidates}


def test_mine_word_pairs_separates_grammar_risk_from_candidates() -> None:
    """a 侧是多字虚词（FUNC_MULTI）时只进 grammar，不进 candidates。"""

    assert "时候" in FUNC_MULTI
    corpus = _corpus([("时候", "破防")])
    result = mine_word_pairs(corpus, _cut2, options=WordPairOptions())

    assert "时候破防" in {c.ab for c in result.grammar}
    assert result.grammar[0].func_risk is True
    assert "时候破防" not in {c.ab for c in result.candidates}
    assert result.stats["clean"] + result.stats["grammar"] == result.stats["strict"]


def test_mine_word_pairs_stats_invariants() -> None:
    corpus = _corpus([("终末", "地上")])
    stats = mine_word_pairs(corpus, _cut2, options=WordPairOptions()).stats

    assert stats["corpus"] == len(corpus)
    assert stats["tokens"] > 0
    assert stats["pairs"] <= stats["tokens"]
    assert stats["distinctPairs"] <= stats["pairs"]
    assert stats["rawHits"] <= stats["distinctPairs"]
    assert stats["rows"] <= stats["rawHits"]
    assert stats["strict"] <= stats["rows"]
    assert stats["clean"] + stats["grammar"] == stats["strict"]

    for key in (
        "corpus",
        "tokens",
        "pairs",
        "distinctPairs",
        "rawHits",
        "inDict",
        "rows",
        "strict",
        "clean",
        "grammar",
        "suggested",
    ):
        assert key in stats, "缺少 stats 字段 %s" % key


def test_mine_word_pairs_empty_corpus_is_safe() -> None:
    result = mine_word_pairs([], _cut2)
    assert result.candidates == []
    assert result.stats["corpus"] == 0
    assert result.stats["tokens"] == 0


# ------------------------------------------------------------------ 数据类


def _candidate(**overrides) -> WordPairCandidate:
    base = dict(
        a="终末",
        b="地上",
        ab="终末地上",
        freq=60,
        pmi=3.7,
        h_left=2.58,
        h_right=2.58,
        len_a=2,
        len_b=2,
        both_multi=True,
        func_risk=False,
        examples=["我 今天 去 终末 地上 号 了"],
        score=3.182,
    )
    base.update(overrides)
    return WordPairCandidate(**base)


def test_candidate_as_dict_keys_and_rounding() -> None:
    payload = _candidate().as_dict()

    assert set(payload) == {
        "a",
        "b",
        "ab",
        "freq",
        "pmi",
        "h_left",
        "h_right",
        "len_a",
        "len_b",
        "both_multi",
        "func_risk",
        "examples",
        "score",
        "left_positions",
        "right_positions",
    }
    assert payload["pmi"] == 3.7      # round(3.7, 2)
    assert payload["score"] == 3.182  # round(3.182, 3)
    assert payload["examples"] == ["我 今天 去 终末 地上 号 了"]


def test_candidate_as_dict_returns_a_copy_of_examples() -> None:
    cand = _candidate()
    payload = cand.as_dict()
    payload["examples"].append("污染")
    assert cand.examples == ["我 今天 去 终末 地上 号 了"]


def test_result_suggested_filters_by_cutoff() -> None:
    low = _candidate(score=3.0)
    high = _candidate(a="绷住", b="不了", ab="绷住不了", score=5.0)
    result = WordPairResult(candidates=[low, high], cutoff=4.5)

    assert [c.ab for c in result.suggested] == ["绷住不了"]


def test_result_as_dict_is_json_serializable() -> None:
    result = WordPairResult(
        candidates=[_candidate()],
        grammar=[_candidate(a="时候", b="破防", ab="时候破防", func_risk=True)],
        stats={"corpus": 1},
        cutoff=4.5,
    )
    payload = result.as_dict()

    assert set(payload) == {
        "stats",
        "cutoff",
        "candidates",
        "suggested",
        "grammar",
        "near_miss",
    }
    assert payload["cutoff"] == 4.5
    text = json.dumps(payload, ensure_ascii=False)
    assert "终末地上" in text


# ------------------------------------------------------------------ probe


def test_probe_exact_partial_and_miss() -> None:
    cand = _candidate()

    assert probe("终末地上", [cand]) is cand
    assert probe("  终末地上  ", [cand]) is cand     # 两端空白被剥掉
    assert probe("终末地上号", [cand]) is cand      # 包含关系
    assert probe("终末", [cand]) is cand            # 被包含
    assert probe("完全不同", [cand]) is None


def test_probe_empty_input_and_empty_pool() -> None:
    assert probe("", [_candidate()]) is None
    assert probe("   ", [_candidate()]) is None
    assert probe("终末地上", []) is None


# ------------------------------------------------------------------ format_table


def test_format_table_header_is_stable() -> None:
    head = format_table([])
    assert head == "  # a        b        a+b               次    PMI  Hleft Hright  score"


def test_format_table_row_layout_and_limit() -> None:
    a = _candidate()
    b = _candidate(a="绷住", b="不了", ab="绷住不了", freq=42, score=2.1)
    table = format_table([a, b], limit=2)
    lines = table.splitlines()

    assert len(lines) == 3
    assert lines[1].split()[0] == "1"
    assert lines[1].split()[1] == "终末"
    assert lines[2].split()[0] == "2"

    assert len(format_table([a, b], limit=1).splitlines()) == 2
    assert len(format_table([a, b], limit=0).splitlines()) == 1


# ------------------------------------------------------------------ pick_examples


def test_pick_examples_only_returns_snippets_containing_target() -> None:
    cands = ["我今天去终末地上号了好开心", "明天再终末地上号吧", "完全无关的一句话"]
    picked = pick_examples(cands, "终末地上号", width=6, limit=3)

    assert picked, "至少命中一条"
    assert all("终末地上号" in s for s in picked)
    assert len(picked) <= 3


def test_pick_examples_deduplicates_identical_snippets() -> None:
    picked = pick_examples(["abc终末地上号def"] * 3, "终末地上号", width=4, limit=5)
    assert len(picked) == 1


def test_pick_examples_adds_ellipsis_when_truncated() -> None:
    text = "AAAAA" + "终末地上号" + "BBBBB"
    picked = pick_examples([text], "终末地上号", width=2, limit=1)
    assert len(picked) == 1
    assert picked[0].startswith("…")
    assert picked[0].endswith("…")
    assert "终末地上号" in picked[0]


def test_pick_examples_handles_missing_target() -> None:
    assert pick_examples(["没有那个词"], "终末地上号") == []
    assert pick_examples([], "终末地上号") == []


# ------------------------------------------------------------------ 选项


def test_word_pair_options_defaults_are_frozen() -> None:
    opt = WordPairOptions()
    assert opt == WordPairOptions(
        min_freq=20,
        min_pmi=3.0,
        min_entropy=0.8,
        max_token_len=6,
        n_examples=3,
        example_pool=24,
        top_n=30,
        score_cutoff=4.5,
    )
    with pytest.raises(Exception):
        opt.min_freq = 1  # type: ignore[misc]
