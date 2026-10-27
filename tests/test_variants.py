# -*- coding: utf-8 -*-
"""拼词变体归并（variants.py）单元测试。

分层说明（写测试前必须知道的分层）
--------------------------------
variants.py 是三层：**字面/拼音特征层**（levenshtein/dice/jaccard/
sim_pinyin）→ **成对打分层**（pair_components/combine，含长度比闸门）
→ **聚类层**（UnionFind + mine_variants）。

测试必须按层分别锁定，尤其注意：

* pair_components 的返回值里 **ctx 可能是 None**（两侧上下文都不足时），
  此时 ctx_w=0.0、combine 会把 ctx 这一项整体剔除。断言分数时不要
  写死一个 0.5 的 ctx 默认值。
* 长度比闸门（LEN_RATIO_GATE）**先于一切打分**：过闸时直接返回
  {'gate': 'len_ratio', ...} 且 py/lit/ctx 全 0，不抛异常。
* 空串**不是**崩溃点：pair_components 对任一侧空串返回 `{"gate": "empty", ...}`
  而不是除零（曾经会抛 ZeroDivisionError，见 BUGS-FOUND.md VAR-1，已修）。
* mine_variants 的簇成员依赖 pypinyin 后端，**不要断言具体簇长什么样**；
  只断言结构、计数不变量与确定性。

全部输入为合成 token 序列，不读 exports/，不依赖时间与文件系统。
"""

from __future__ import annotations

import json
from collections import Counter

import pytest

from app.core.variants import (
    DEFAULT_WEIGHTS,
    LEN_RATIO_GATE,
    UnionFind,
    VariantCluster,
    VariantOptions,
    VariantPair,
    VariantResult,
    bigrams,
    build_neighbors,
    build_pool,
    combine,
    ctx_confidence,
    dice,
    dist_of,
    format_table,
    is_ascii_word,
    is_clean_word,
    jaccard,
    js_similarity,
    levenshtein,
    mine_variants,
    norm_lev,
    normalize_literal,
    pair_components,
)


def _pyf():
    """带兜底的拼音特征器（没有 pypinyin 时也能跑）。"""

    from app.core.variants import PinyinFeaturizer

    return PinyinFeaturizer(use_fallback=True)


# ------------------------------------------------------------------ 特征层


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ("kitten", "sitting", 3),
        ("abc", "abc", 0),
        ("", "abc", 3),
        ("abc", "", 3),
        ("", "", 0),
        ("ab", "abc", 1),
    ],
)
def test_levenshtein_table(a: str, b: str, expected: int) -> None:
    assert levenshtein(a, b) == expected


def test_levenshtein_is_symmetric() -> None:
    assert levenshtein("sitting", "kitten") == levenshtein("kitten", "sitting")


def test_norm_lev_normalizes_by_longer_string() -> None:
    assert norm_lev("", "") == 1.0
    assert norm_lev("", "abc") == 0.0
    assert norm_lev("abc", "abc") == 1.0
    assert norm_lev("ab", "abc") == pytest.approx(2.0 / 3.0)


def test_bigrams_edge_cases() -> None:
    assert bigrams("") == []
    assert bigrams("a") == ["a"]
    assert bigrams("abc") == ["ab", "bc"]


def test_dice_and_jaccard_are_symmetric_and_bounded() -> None:
    for metric in (dice, jaccard):
        assert metric("abc", "abc") == 1.0
        assert metric("abc", "xyz") == 0.0
        assert metric("", "abc") == 0.0
        assert metric("ab", "abc") == pytest.approx(2.0 / 3.0)
        assert metric("abc", "abd") == metric("abd", "abc")
        for left, right in (("abc", "abd"), ("ab", "abc")):
            assert 0.0 <= metric(left, right) <= 1.0


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("真的破房了", "破房"),
        ("破防", "破防"),
        ("太绷", "绷"),
        ("ABC", "abc"),
    ],
)
def test_normalize_literal_strips_frames(raw: str, expected: str) -> None:
    assert normalize_literal(raw) == expected


def test_normalize_literal_is_idempotent() -> None:
    for raw in ("真的破房了", "破防", "太绷"):
        once = normalize_literal(raw)
        assert normalize_literal(once) == once


def test_word_cleanliness_predicates() -> None:
    assert is_ascii_word("abc") is True
    assert is_ascii_word("ab1") is False
    assert is_ascii_word("破防") is False

    assert is_clean_word("破防") is True
    assert is_clean_word("ab") is True
    assert is_clean_word("a1") is True
    assert is_clean_word("a") is False
    assert is_clean_word("12") is False
    assert is_clean_word("破 防") is False
    assert is_clean_word("") is False


# ------------------------------------------------------------------ 上下文分布


def test_dist_of_returns_none_for_empty_and_normalizes() -> None:
    assert dist_of(Counter()) is None
    assert dist_of({"a": 1, "b": 1}) == {"a": 0.5, "b": 0.5}
    assert dist_of({"a": 2}) == {"a": 1.0}


def test_js_similarity_none_cases_and_identity() -> None:
    assert js_similarity({}, {}) is None
    assert js_similarity({"a": 1}, {}) is None
    assert js_similarity({"a": 2}, {"a": 2}) == pytest.approx(1.0)
    assert js_similarity({"a": 1}, {"b": 1}) == pytest.approx(0.0)


def test_js_similarity_is_symmetric_and_bounded() -> None:
    left = {"a": 3, "b": 1}
    right = {"a": 1, "c": 2}
    one_way = js_similarity(left, right)
    assert one_way == pytest.approx(js_similarity(right, left))
    assert 0.0 <= one_way <= 1.0


def test_ctx_confidence_boundaries() -> None:
    assert ctx_confidence({}, {}) == 0.0
    assert ctx_confidence({"a": 2}, {"b": 2}) == pytest.approx(0.1)
    assert ctx_confidence({"a": 20}, {"b": 30}) == pytest.approx(1.0)


def test_build_neighbors_collects_left_and_right_context() -> None:
    left, right = build_neighbors([["甲", "破防", "乙"]], ["破防"])
    assert left["破防"] == Counter({"甲": 1})
    assert right["破防"] == Counter({"乙": 1})


def test_build_neighbors_marks_sentence_boundaries() -> None:
    left, right = build_neighbors([["破防"]], ["破防"])
    assert left["破防"] == Counter({"<BOS>": 1})
    assert right["破防"] == Counter({"<EOS>": 1})


def test_build_neighbors_empty_input() -> None:
    assert build_neighbors([], ["破防"]) == ({}, {})


# ------------------------------------------------------------------ 成对打分


def test_pair_components_identical_words_score_one() -> None:
    pyf = _pyf()
    left = {"破防": Counter({"甲": 10, "乙": 8})}
    right = {"破防": Counter({"丙": 9, "丁": 7})}
    comp = pair_components("破防", "破防", pyf, left, right)
    assert comp["py"] == pytest.approx(1.0)
    assert comp["lit"] == pytest.approx(1.0)
    assert comp["ctx"] == pytest.approx(1.0)
    assert comp["ctx_w"] == pytest.approx(1.0)
    assert "gate" not in comp


def test_pair_components_empty_side_returns_gate_instead_of_dividing() -> None:
    """空串必须走闸门，不能让长度比除法先崩（BUGS-FOUND VAR-1 的回归用例）。"""

    comp = pair_components("", "破防", _pyf(), {}, {})
    assert comp["gate"] == "empty"
    assert comp["py"] == 0.0
    assert comp["lit"] == 0.0
    assert comp["ctx"] is None
    assert comp["ctx_w"] == 0.0

    # 两侧都空时先被 a == b 短路成满分（这仍然是合理语义：同一个词）
    assert pair_components("", "", _pyf(), {}, {})["py"] == pytest.approx(1.0)


def test_pair_components_len_ratio_gate_short_circuits() -> None:
    assert LEN_RATIO_GATE == 3.0
    comp = pair_components("a", "破防破防", _pyf(), {}, {})
    assert comp["gate"] == "len_ratio"
    assert comp["py"] == 0.0
    assert comp["lit"] == 0.0
    assert comp["ctx"] is None
    assert comp["ctx_w"] == 0.0


def test_pair_components_ctx_is_none_when_context_missing() -> None:
    # 两侧都没有上下文时 ctx 无法计算，必须显式给 None 而不是 0.0
    # （注意：a == b 会在函数开头短路成全 1，所以这里必须用两个不同的词）
    comp = pair_components("破防", "破房", _pyf(), {}, {})
    assert comp["ctx"] is None
    assert comp["ctx_w"] == 0.0
    assert "gate" not in comp


def test_combine_skips_weightless_terms() -> None:
    comp = {"py": 1.0, "lit": 1.0, "ctx": None, "ctx_w": 0.0}
    assert combine(comp, DEFAULT_WEIGHTS, ("py", "lit", "ctx")) == pytest.approx(1.0)
    assert combine(comp, DEFAULT_WEIGHTS, ()) == 0.0


def test_combine_renormalizes_over_used_terms() -> None:
    """combine 是**加权平均**（按用到的权重之和重归一），不是加权和。

    所以只启用 py 时结果恒等于 py 本身，与 py 的权重数值无关。
    """

    comp = {"py": 0.2, "lit": 0.6, "ctx": None, "ctx_w": 0.0}
    weights = {"py": 0.34, "lit": 0.33, "ctx": 0.33}

    only_py = combine(comp, weights, ("py",))
    assert only_py == pytest.approx(0.2)

    both = combine(comp, weights, ("py", "lit"))
    expected = (weights["py"] * 0.2 + weights["lit"] * 0.6) / (weights["py"] + weights["lit"])
    assert both == pytest.approx(expected)


# ------------------------------------------------------------------ UnionFind


def test_unionfind_self_find_registers_element() -> None:
    uf = UnionFind()
    assert uf.find(7) == 7
    assert uf.groups() == [[7]]


def test_unionfind_union_self_is_noop() -> None:
    uf = UnionFind()
    assert uf.union(1, 1) is False


def test_unionfind_transitive_merge() -> None:
    uf = UnionFind()
    assert uf.union(1, 2) is True
    assert uf.union(2, 3) is True
    assert uf.find(1) == uf.find(2) == uf.find(3)
    assert uf.groups() == [[1, 2, 3]]


def test_unionfind_empty_groups() -> None:
    assert UnionFind().groups() == []


# ------------------------------------------------------------------ 词池


def test_build_pool_orders_by_frequency_desc() -> None:
    freqs = {"破防": 10, "破房": 30, "绷住": 5, "绷不住了": 50, "a1": 99}
    pool = build_pool(freqs, VariantOptions(min_freq=5, top_k=10))
    assert pool == ["a1", "绷不住了", "破房", "破防", "绷住"]


def test_build_pool_min_freq_and_top_k() -> None:
    freqs = {"破防": 10, "破房": 30, "绷住": 5}
    assert build_pool(freqs, VariantOptions(min_freq=5, top_k=2)) == ["破房", "破防"]
    assert build_pool(freqs, VariantOptions(min_freq=31, top_k=10)) == []


def test_build_pool_len_and_cleanliness_gates() -> None:
    freqs = {"a1": 9, "中文": 8, "123": 7, "ab": 6, " ": 5}
    pool = build_pool(freqs, VariantOptions(min_freq=5, top_k=10))
    assert pool == ["a1", "中文", "ab"]


# ------------------------------------------------------------------ 主流程


WF = {
    "破防": 50,
    "破房": 30,
    "破防了": 20,
    "绷住": 15,
    "绷不住了": 12,
    "今天": 100,
}
TOKENS = [
    ["我", "今天", "破防", "了"],
    ["你", "真的", "破房"],
    ["破防", "绷住"],
    ["今天", "绷住", "了"],
]


def _mine(**overrides):
    opts = VariantOptions(min_freq=5, top_k=20)
    return mine_variants(WF, TOKENS, options=overrides.pop("options", opts), **overrides)


def test_mine_variants_returns_well_formed_result() -> None:
    result = _mine()

    assert isinstance(result, VariantResult)
    assert isinstance(result.pool, list)
    assert isinstance(result.clusters, list)
    assert isinstance(result.stats, dict)


def test_mine_variants_pool_and_stats_agree() -> None:
    result = _mine()
    assert len(result.pool) == result.stats["pool"]
    assert result.pool == build_pool(WF, VariantOptions(min_freq=5, top_k=20))


def test_mine_variants_tier_counts_are_consistent() -> None:
    result = _mine()
    auto = result.stats["auto"]
    confirm = result.stats["confirm"]
    assert auto + confirm == result.stats["clusters"]
    assert len(result.clusters) == result.stats["clusters"]
    for cluster in result.clusters:
        assert cluster.tier in {"auto", "confirm"}


def test_mine_variants_suggested_only_contains_auto_clusters() -> None:
    result = _mine()
    assert len(result.suggested) == result.stats["auto"]
    for cluster in result.suggested:
        assert cluster.tier == "auto"


def test_mine_variants_is_deterministic() -> None:
    assert _mine().as_dict() == _mine().as_dict()


def test_mine_variants_result_is_json_serializable() -> None:
    payload = _mine().as_dict()
    assert set(payload) == {"pinyinBackend", "poolSize", "clusters", "stats"}
    text = json.dumps(payload, ensure_ascii=False)
    assert "破防" in text


def test_mine_variants_cluster_payload_rounds_scores() -> None:
    result = _mine()
    for cluster in result.clusters:
        payload = cluster.as_dict()
        assert set(payload) == {"members", "size", "score", "minPair", "tier", "freq", "pairs"}
        assert payload["size"] == len(payload["members"])
        assert isinstance(payload["score"], float)
        for pair in cluster.pairs:
            assert set(pair.as_dict()) == {"a", "b", "score", "py", "lit", "ctx", "ctx_w"}


def test_mine_variants_common_word_gate() -> None:
    known = {"今天": 5000, "破防": 5000, "破房": 5000}
    blocked = _mine(known_words=known)
    assert blocked.stats["commonWordSkipped"] == 3
    assert blocked.stats["clusters"] == 0

    opts = VariantOptions(min_freq=5, top_k=20, skip_when_both_common=False)
    allowed = mine_variants(WF, TOKENS, options=opts, known_words=known)
    assert allowed.stats["commonWordSkipped"] == 0
    assert allowed.stats["clusters"] >= 1


def test_mine_variants_empty_input() -> None:
    result = mine_variants({}, [])
    assert result.pool == []
    assert result.clusters == []
    for key in ("pairsAboveConfirm", "lenRatioGated", "clusters", "auto", "confirm"):
        assert result.stats[key] == 0, "空输入时 %s 应为 0" % key


def test_format_table_summarizes_clusters() -> None:
    table = format_table(_mine())
    lines = table.splitlines()
    assert lines[0].startswith("共 ")
    assert "auto" in lines[0] and "confirm" in lines[0]
    header = lines[1]
    for column in ("#", "簇", "分数", "级别"):
        assert column in header


def test_format_table_limit_caps_rows() -> None:
    result = _mine()
    assert len(format_table(result, limit=0).splitlines()) == 2
    assert len(format_table(result, limit=1).splitlines()) <= 3


# ------------------------------------------------------------------ 数据类


def test_pair_and_cluster_as_dict_projections() -> None:
    pair = VariantPair(a="破防", b="破房", score=0.65549, py=1.0, lit=0.33333, ctx=None, ctx_w=0.0)
    payload = pair.as_dict()
    assert payload["a"] == "破防"
    assert payload["score"] == 0.6555   # round(score, 4)
    assert payload["ctx"] is None

    cluster = VariantCluster(members=["破防", "破房"], score=0.6555, tier="auto", min_pair=0.6555, pairs=[pair], freq={"破防": 50, "破房": 30})
    cpayload = cluster.as_dict()
    assert cpayload["size"] == 2
    assert cpayload["tier"] == "auto"
    assert cpayload["freq"] == {"破防": 50, "破房": 30}


def test_variant_options_defaults_and_immutability() -> None:
    opts = VariantOptions()
    assert opts.top_k == 200
    assert opts.min_freq == 5
    assert opts.max_len == 8
    assert opts.auto_threshold == pytest.approx(0.6)
    assert opts.confirm_threshold == pytest.approx(0.5)
    assert opts.use == ("py", "lit", "ctx")
    with pytest.raises(Exception):
        opts.top_k = 1  # type: ignore[misc]


def test_variant_options_weights_are_per_instance() -> None:
    assert VariantOptions().weights is not VariantOptions().weights


def test_variant_options_weights_are_read_only() -> None:
    """frozen 只拦属性赋值，拦不住容器内部；weights 必须是只读视图（BUGS-FOUND VAR-3）。"""

    opts = VariantOptions()
    with pytest.raises(TypeError):
        opts.weights["py"] = 999  # type: ignore[index]
    assert opts.weights["py"] == pytest.approx(DEFAULT_WEIGHTS["py"])


def test_variant_options_is_hashable() -> None:
    """配置对象要能进 set / 当 lru_cache 的 key（BUGS-FOUND VAR-3）。

    默认 __hash__ 一算就炸：字段里有 Mapping。
    """

    a, b = VariantOptions(), VariantOptions()
    assert hash(a) == hash(b)
    assert len({a, b}) == 1
    assert len({a, VariantOptions(top_k=1)}) == 2


def test_format_table_tolerates_missing_stats_keys() -> None:
    """手工构造的 VariantResult 没有 auto/confirm 时也不能崩（BUGS-FOUND VAR-2）。"""

    table = format_table(VariantResult([], [], {}, "x"))
    assert table.splitlines()[0] == "共 0 簇（auto 0 / confirm 0）"


def test_default_weights_cover_the_three_terms() -> None:
    assert set(DEFAULT_WEIGHTS) == {"py", "lit", "ctx"}
    assert sum(DEFAULT_WEIGHTS.values()) == pytest.approx(1.0, abs=1e-6)
