# -*- coding: utf-8 -*-
"""Unicode 表情符号（4 项）：个数榜 / 最常用 / 情绪分类 / 多样性。

数据源 ``ctx.emoji``（``mine_emoji`` 返回值）。Unicode emoji 的口径是「一个
字形算一次」，与 QQ 自带表情（face）、商城表情（market_face）、表情包
（sticker）三类互斥，不重复计数。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from collections import Counter

from app.measure.toolkit.emoji import BW, FLAG_OK, cat_of, clusters, norm
from ..people import write_people, write_unavailable

from ..context import (
    InsightContext,
    dist_payload,
    entropy,
    gini,
    rank_payload,
    ratio,
    register_item,
    stat_payload,
)
from ..projection import best_of, hand


def _by_key(ctx: InsightContext) -> Dict[str, Counter]:
    """每个人的 emoji 字形计数。

    口径与 ``mine_emoji`` 逐条一致（``clusters`` 切簇 → ``norm`` 归一 → 剔掉黑白
    符号与国旗），否则个人页的 emoji 总数会和「按 emoji 个数」榜对不上。一次分析
    只扫一遍全体消息，三个 emoji 项共用这份缓存。
    """

    cached = ctx._cache.get("emoji.by_key")
    if cached is not None:
        return cached
    result: Dict[str, Counter] = {}
    for msg in ctx.messages:
        text = msg.text
        if not text:
            continue
        key = ctx.identity.key_of(msg.sender)
        if not key:
            continue
        bucket = result.get(key)
        if bucket is None:
            bucket = Counter()
            result[key] = bucket
        for cluster, kind in clusters(text):
            glyph = norm(cluster)
            if not glyph or glyph[0] in BW or (kind == "flag" and not FLAG_OK):
                continue
            bucket[glyph] += 1
    ctx._cache["emoji.by_key"] = result
    return result


def _own_top(ctx: InsightContext, key: str):
    """这个人最常用的那一个 emoji 字形。"""

    counts = _by_key(ctx).get(key)
    if not counts:
        return None
    glyph, count = best_of(counts)
    total = int(sum(counts.values()))
    return count, glyph, {"glyph": glyph, "distinct": len(counts), "total": total}


def _own_mood(ctx: InsightContext, key: str):
    """这个人的 emoji 按九类情绪归类后，出现最多的那一类。"""

    counts = _by_key(ctx).get(key)
    if not counts:
        return None
    cats: Counter = Counter()
    for glyph, count in counts.items():
        cats[cat_of(glyph)] += count
    mood, value = best_of(cats)
    return value, mood, {"cat": mood, "total": int(sum(cats.values()))}


def _own_diversity(ctx: InsightContext, key: str):
    """这个人的 emoji 有多散：熵（比特），越高越不挑。"""

    counts = _by_key(ctx).get(key)
    if not counts:
        return None
    values = [float(count) for count in counts.values()]
    total = int(sum(counts.values()))
    spread = round(entropy(values), 3)
    text = "%d 种 · 熵 %.2f 比特" % (len(counts), spread)
    return spread, text, {"distinct": len(counts), "total": total}


@register_item("emoji.count", layer="stats", attach=True, native=True)
def _count(ctx: InsightContext, out) -> None:
    """按 emoji 个数：谁打的 Unicode emoji 字符最多。"""

    if not ctx.emoji:
        write_unavailable(ctx, out)
        return
    rows_in = ctx.emoji.get("people") or []
    if not rows_in:
        write_unavailable(ctx, out)
        return
    scored: Dict[str, Any] = {}
    for row in rows_in:
        name = str(row.get("name", ""))
        count = int(row.get("n", 0) or 0)
        if not name or count <= 0:
            continue
        key = None
        for candidate, bucket in ctx.per.items():
            if ctx.name_of(candidate) == name:
                key = candidate
                break
        if key is None:
            continue
        scored[key] = float(count)
    write_people(ctx, out, scored, unit="个")
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    total = int(ctx.emoji.get("overview", {}).get("occ", 0) or 0)
    out.facts("main", note="全群 %d 个 emoji 字形，%d 种" % (total, int(ctx.emoji.get("overview", {}).get("distinct", 0) or 0)), total=positive_count)


@register_item("emoji.top", layer="stats")
def _top(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """最常用 emoji：哪个 emoji 用得最多。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_top(ctx, key), unit="次")
    if not ctx.emoji:
        return None
    all_rows = ctx.emoji.get("overview", {}).get("all") or []
    if not all_rows:
        return None
    rows: List[Dict[str, Any]] = []
    for index, row in enumerate(all_rows):
        glyph = str(row[0])
        count = int(row[1])
        people = int(row[2]) if len(row) > 2 else 0
        rows.append(
            {
                "rank": index + 1,
                "key": glyph,
                "label": glyph,
                "value": count,
                "display": "%d 次 · %d 人用过" % (count, people),
            }
        )
    if not rows:
        return None
    return rank_payload(rows, unit="次", note="全群共 %d 种 emoji，这里列前 %d 名" % (int(ctx.emoji.get("overview", {}).get("distinct", 0) or 0), len(rows)), total=len(rows))


@register_item("emoji.mood", layer="stats")
def _mood(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """emoji 情绪分类：按 10 类情绪分。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_mood(ctx, key), unit="次")
    if not ctx.emoji:
        return None
    cats = ctx.emoji.get("cats") or {}
    if not cats:
        return None
    total = sum(int(value or 0) for value in cats.values())
    if not total:
        return None
    points = [
        {
            "x": name,
            "value": int(value or 0),
            "display": "%d 次 · %.1f%%" % (int(value or 0), ratio(int(value or 0), total) * 100.0),
        }
        for name, value in cats.items()
        if int(value or 0) > 0
    ]
    if not points:
        return None
    points.sort(key=lambda point: -point["value"])
    return dist_payload(points, unit="次", note="共 %d 次 emoji，分 10 类情绪（哭/笑/怒/惊/爱/赞/食/兽/物/杂）" % total)


@register_item("emoji.diversity", layer="stats")
def _diversity(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """emoji 多样性：用过多少种、集中度如何。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_diversity(ctx, key), unit="", fmt=lambda v: "%.2f 比特" % v)
    if not ctx.emoji:
        return None
    all_rows = ctx.emoji.get("overview", {}).get("all") or []
    distinct = int(ctx.emoji.get("overview", {}).get("distinct", 0) or 0)
    if not all_rows or not distinct:
        return None
    counts = [int(row[1]) for row in all_rows]
    total = sum(counts)
    if not total:
        return None
    covered = sum(counts)
    share = ratio(covered, total)
    points = [
        {"x": "前 10 名", "value": sum(counts[:10]), "display": "%.1f%%" % (ratio(sum(counts[:10]), total) * 100.0)},
        {"x": "11–30 名", "value": sum(counts[10:30]), "display": "%.1f%%" % (ratio(sum(counts[10:30]), total) * 100.0)},
        {"x": "其余 %d 种" % max(distinct - 30, 0), "value": max(total - sum(counts[:30]), 0), "display": "%.1f%%" % (ratio(max(total - sum(counts[:30]), 0), total) * 100.0)},
    ]
    return dist_payload(
        points,
        unit="次",
        note="%d 种 emoji 共 %d 次；前 30 名覆盖 %.1f%%（基尼 %.3f，熵 %.3f 比特）"
        % (distinct, total, share * 100.0, gini([float(v) for v in counts]), entropy([float(v) for v in counts])),
    )
