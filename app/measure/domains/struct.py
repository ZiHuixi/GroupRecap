# -*- coding: utf-8 -*-
"""N 结构统计（9 项）。"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

from ..context import (
    InsightContext,
    dist_payload,
    entropy,
    fmt_num,
    gini,
    median,
    ratio,
    register_item,
    repeat_events,
    stat_payload,
)

from ..projection import hand, own_tokens

#: 长度熵的桶宽（字）。
LENGTH_BUCKET = 10

#: 词频 Zipf：只拟合前这么多词。
ZIPF_TOP = 500

#: 个人版 Zipf：词种少于这个数就拟合不出斜率，写 null（样本不足）而不是 0。
ZIPF_PERSON_MIN = 8


def _undirected_edges(ctx: InsightContext) -> int:
    """@ + 回复合并后，去掉自环、按 (a, b) 去重，算有多少条边。"""

    edges: set = set()
    for (source, target) in ctx.pair_edges:
        if source and target and source != target:
            edges.add((source, target) if source < target else (target, source))
    return len(edges)


@register_item("struct.gini", layer="stats")
def _gini(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """发言是不是高度集中。"""

    counts = [float(bucket.count) for bucket in ctx.per.values() if bucket.count]
    if len(counts) < 2:
        return None
    value = gini(counts)
    note = "%d 个人的发言条数基尼系数；0 = 绝对平均，1 = 全是一个人说的" % len(counts)
    return stat_payload(round(value, 4), "%.4f" % value, unit="", note=note)


@register_item("struct.pareto", layer="stats")
def _pareto(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """前 20% 的人占了多少条。"""

    counts = sorted((float(bucket.count) for bucket in ctx.per.values() if bucket.count), reverse=True)
    if len(counts) < 5:
        return None
    total = sum(counts)
    top = max(1, int(round(len(counts) * 0.2)))
    share = ratio(sum(counts[:top]), total)
    note = "%d 人里前 %d 人（前 20%%）说了 %d 条，占 %.1f%%" % (
        len(counts),
        top,
        int(sum(counts[:top])),
        share * 100.0,
    )
    return stat_payload(
        round(share * 100.0, 1),
        "%.1f%%" % (share * 100.0),
        unit="%",
        note=note,
        detail=[
            {"label": "人数", "value": len(counts), "display": "%d 人" % len(counts)},
            {"label": "前 20%", "value": top, "display": "%d 人" % top},
            {"label": "他们占的条数", "value": int(sum(counts[:top])), "display": "%d 条" % int(sum(counts[:top]))},
        ],
    )


@register_item("struct.entropy", layer="stats")
def _entropy(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """发言在 24 小时里摊得匀不匀。"""

    hour: List[float] = [0.0] * 24
    for value in ctx.hours:
        hour[value] += 1.0
    if not any(hour):
        return None
    value = entropy(hour)
    ceiling = math.log(24.0, 2)
    note = "24 维小时分布的香农熵；上限 %.3f bit（完全摊平）" % ceiling
    return stat_payload(
        round(value, 4),
        "%.3f bit" % value,
        unit="bit",
        note=note,
        detail=[
            {"label": "实测", "value": round(value, 4), "display": "%.3f bit" % value},
            {"label": "理论上限", "value": round(ceiling, 4), "display": "%.3f bit" % ceiling},
            {"label": "占比", "value": round(ratio(value, ceiling), 4), "display": "%.1f%%" % (ratio(value, ceiling) * 100.0)},
        ],
    )


@register_item("struct.hhi", layer="stats")
def _hhi(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """发言集中度指数。"""

    counts = [float(bucket.count) for bucket in ctx.per.values() if bucket.count]
    total = sum(counts)
    if len(counts) < 2 or not total:
        return None
    value = sum((item / total) ** 2 for item in counts)
    note = "赫芬达尔指数（份额平方和）；越接近 0 越分散，1 表示一个人说了全部"
    return stat_payload(round(value, 4), "%.4f" % value, unit="", note=note)


@register_item("struct.density", layer="stats")
def _density(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """@ 网络里实际连了多少条边。"""

    nodes = len([key for key in ctx.per if key])
    if nodes < 2:
        return None
    edges = _undirected_edges(ctx)
    possible = nodes * (nodes - 1) / 2.0
    value = ratio(edges, possible)
    note = "%d 人、%d 条边；完全图会有 %.0f 条边" % (nodes, edges, possible)
    return stat_payload(
        round(value, 5),
        "%.2f%%" % (value * 100.0),
        unit="%",
        note=note,
        detail=[
            {"label": "人数", "value": nodes, "display": "%d 人" % nodes},
            {"label": "实际边数", "value": edges, "display": "%d 条" % edges},
            {"label": "完全图边数", "value": int(possible), "display": "%d 条" % int(possible)},
        ],
    )


@register_item("struct.lengthEntropy", layer="stats")
def _length_entropy(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """消息长度分得散不散。"""

    if not ctx.chars:
        return None
    buckets: Counter = Counter()
    for chars in ctx.chars:
        buckets[chars // ctx.param('threshold.struct.length_bucket')] += 1
    values = [float(value) for value in buckets.values()]
    if len(values) < 2:
        return None
    value = entropy(values)
    note = "按 %d 字一桶算长度的香农熵；桶数 %d" % (ctx.param('threshold.struct.length_bucket'), len(values))
    return stat_payload(
        round(value, 4),
        "%.3f bit" % value,
        unit="bit",
        note=note,
        detail=[{"label": "桶数", "value": len(values), "display": "%d 桶" % len(values)}],
    )


@register_item("struct.textEntropy", layer="stats")
def _text_entropy(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """用词多样性。"""

    if not ctx.word_freq:
        return None
    values = [float(value) for value in ctx.word_freq.values()]
    if len(values) < 10:
        return None
    value = entropy(values)
    distinct = len(values)
    note = "%d 个不同词、共 %d 次出现的香农熵；越高越不重复" % (distinct, int(sum(values)))
    return stat_payload(
        round(value, 3),
        "%.2f bit" % value,
        unit="bit",
        note=note,
        detail=[
            {"label": "不同词", "value": distinct, "display": "%d 个" % distinct},
            {"label": "出现次数", "value": int(sum(values)), "display": "%d 次" % int(sum(values))},
        ],
    )


@register_item("struct.zipf", layer="stats")
def _zipf(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """词频分布是不是符合幂律。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_zipf(ctx, key), unit="", fmt=lambda value: "斜率 %.2f" % value, min_n=ctx.param('threshold.struct.zipf_person_min'))

    if not ctx.word_freq:
        return None
    items = sorted(ctx.word_freq.items(), key=lambda kv: (-kv[1], kv[0]))[:ctx.param('threshold.struct.zipf_top')]
    if len(items) < 50:
        return None
    xs = [math.log(index + 1.0) for index in range(len(items))]
    ys = [math.log(float(value)) for _word, value in items]
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    covariance = sum((xs[index] - mean_x) * (ys[index] - mean_y) for index in range(len(xs)))
    variance = sum((value - mean_x) ** 2 for value in xs)
    slope = covariance / variance if variance else 0.0
    intercept = mean_y - slope * mean_x
    bins = [
        {"label": "第 %d 名" % (index + 1), "value": value, "display": "%d 次" % value}
        for index, (_word, value) in enumerate(items)
    ]
    note = "前 %d 个词的 log-log 线性拟合：斜率 %.2f、截距 %.2f（理想幂律斜率约 −1）" % (
        len(items),
        slope,
        intercept,
    )
    payload = dist_payload(bins, unit="次", note=note)
    payload["slope"] = round(slope, 3)
    payload["intercept"] = round(intercept, 3)
    return payload


@register_item("struct.repeatPower", layer="stats")
def _repeat_power(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """复读次数分布的长尾有多长。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_repeat_power(ctx, key), unit="段")

    events = repeat_events(ctx)
    if not events:
        return None
    lengths = sorted(int(getattr(event, "count", 0) or 0) for event in events)
    lengths = [value for value in lengths if value > 0]
    if not lengths:
        return None
    edges = (2, 3, 5, 10, 20, 50, 10 ** 9)
    labels = ("2 条", "3–4 条", "5–9 条", "10–19 条", "20–49 条", "50 条以上")
    bins = [
        {
            "label": label,
            "value": sum(1 for item in lengths if left <= item < right),
            "display": "%d 段" % sum(1 for item in lengths if left <= item < right),
        }
        for label, left, right in zip(labels, edges[:-1], edges[1:])
    ]
    note = "复读事件共 %d 段，长度中位 %.0f 条、最长 %d 条" % (
        len(lengths),
        median([float(item) for item in lengths]),
        max(lengths),
    )
    return dist_payload(bins, unit="段", note=note)


# ---------------------------------------------------------------- 个人投影
# 这一域两项是「群的结构」。个人版把「结构」落在「他自己那份词汇/复读形状」上。


def _own_zipf(ctx: InsightContext, key: str):
    """他自己词频的 Zipf 斜率（越接近 −1 越像自然语言）。"""

    counts: Counter = Counter()
    for row in own_tokens(ctx, key):
        for token in row:
            if len(token) >= 2:
                counts[token] += 1
    items = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:ctx.param('threshold.struct.zipf_top')]
    if not items:
        return None
    xs = [math.log(index + 1.0) for index in range(len(items))]
    ys = [math.log(float(value)) for _token, value in items]
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    covariance = sum((xs[index] - mean_x) * (ys[index] - mean_y) for index in range(len(xs)))
    variance = sum((value - mean_x) ** 2 for value in xs)
    slope = covariance / variance if variance else 0.0
    label = "斜率 %.2f · %d 个词" % (slope, len(items))
    return round(slope, 3), label, {"words": len(items), "distinct": len(counts)}, len(items)


def _own_repeat_power(ctx: InsightContext, key: str):
    """他自己参与（或起头）的复读段落有多长。"""

    events = repeat_events(ctx)
    if not events:
        return 0.0, "", None, 0
    lengths: List[int] = []
    for event in events:
        count = int(getattr(event, "count", 0) or 0)
        if count <= 0:
            continue
        initiator = getattr(event, "initiator_key", "")
        participants = getattr(event, "participants", ()) or ()
        names = {ctx.name_of(key)}
        if initiator == key or names & set(participants):
            lengths.append(count)
    if not lengths:
        return 0.0, "", None, 0
    best = max(lengths)
    label = "最长一段 %d 条 · 参与 %d 段" % (best, len(lengths))
    return float(best), label, {"segments": len(lengths), "longest": best}, len(lengths)
