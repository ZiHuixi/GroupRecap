# -*- coding: utf-8 -*-
"""Unicode 表情符号（4 项）：个数榜 / 最常用 / 情绪分类 / 多样性。

数据源 ``ctx.emoji``（``mine_emoji`` 返回值）。Unicode emoji 的口径是「一个
字形算一次」，与 QQ 自带表情（face）、商城表情（market_face）、表情包
（sticker）三类互斥，不重复计数。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .base import (
    InsightContext,
    dist_payload,
    entropy,
    gini,
    rank_payload,
    rank_rows,
    ratio,
    register_item,
    stat_payload,
)


@register_item("emoji.count", layer="stats", attach=True)
def _count(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """按 emoji 个数：谁打的 Unicode emoji 字符最多。"""

    if not ctx.emoji:
        return None
    rows_in = ctx.emoji.get("people") or []
    if not rows_in:
        return None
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
    rows = rank_rows(ctx, scored, unit="个", top=30)
    if not rows:
        return None
    total = int(ctx.emoji.get("overview", {}).get("occ", 0) or 0)
    return rank_payload(rows, unit="个", note="全群 %d 个 emoji 字形，%d 种" % (total, int(ctx.emoji.get("overview", {}).get("distinct", 0) or 0)), total=len(rows))


@register_item("emoji.top", layer="stats")
def _top(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """最常用 emoji：哪个 emoji 用得最多。"""

    if not ctx.emoji:
        return None
    all_rows = ctx.emoji.get("overview", {}).get("all") or []
    if not all_rows:
        return None
    rows: List[Dict[str, Any]] = []
    for index, row in enumerate(all_rows[:30]):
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
