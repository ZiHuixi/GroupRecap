"""Unicode 表情符号（4 项）：个数榜 / 最常用 / 情绪分类 / 多样性。

从共享表情指标读取计数，以稳定成员标识投影群级与个人输出。Unicode emoji 的口径是「一个
字形算一次」，与 QQ 自带表情（face）、商城表情（market_face）、表情包
（sticker）三类互斥，不重复计数。
"""

from __future__ import annotations
from collections import Counter
from typing import Dict
from .people import write_people, write_projection
from .context import InsightContext, ratio
from .metric_emotes import Inventory
from .projection import best_of


def _by_key(metric: Inventory) -> Dict[str, Counter]:
    return metric.personal


def _own_top(metric: Inventory, key: str):
    """这个人最常用的那一个 emoji 字形。"""
    counts = _by_key(metric).get(key)
    if not counts:
        return None
    glyph, count = best_of(counts)
    total = int(sum(counts.values()))
    return (count, glyph, {"glyph": glyph, "distinct": len(counts), "total": total})


def _own_mood(metric: Inventory, key: str):
    """这个人的 emoji 按九类情绪归类后，出现最多的那一类。"""
    counts = _by_key(metric).get(key)
    if not counts:
        return None
    cats = metric.personal_categories[key]
    mood, value = best_of(cats)
    return (value, mood, {"cat": mood, "total": int(sum(cats.values()))})


def _own_diversity(metric: Inventory, key: str):
    """这个人的 emoji 有多散：熵（比特），越高越不挑。"""
    counts = _by_key(metric).get(key)
    if not counts:
        return None
    values = [float(count) for count in counts.values()]
    total = int(sum(counts.values()))
    spread = round(metric.personal_spread[key], 3)
    text = "%d 种 · 熵 %.2f 比特" % (len(counts), spread)
    return (spread, text, {"distinct": len(counts), "total": total})


def _count(metric, ctx: InsightContext, out) -> None:
    by_person = _by_key(metric)
    scored = {pid: int(sum(counts.values())) for pid, counts in by_person.items()}
    write_people(ctx, out, scored, unit="个")
    positive = sum((value > 0 for value in scored.values()))
    if positive:
        distinct = set().union(*(set(counts) for counts in by_person.values()))
        out.facts(
            "main",
            note="全群 %d 个 emoji 字形，%d 种" % (sum(scored.values()), len(distinct)),
            total=positive,
        )


def _global_counts(metric):
    return (metric.counts, metric.users)


def _top(metric, ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_top(metric, pid), unit="次")
    counts, users = _global_counts(metric)
    for glyph, count in counts.items():
        out.group("main", glyph, v=count, x={"label": glyph, "users": users[glyph],
                   "members":sorted(metric.dataset.users["emoji"].get(glyph,()), key=lambda pid:(-metric.personal[pid].get(glyph,0),pid))[:6]})
    if counts:
        out.facts("main", note="全群共 %d 种 emoji" % len(counts), total=len(counts))


def _mood(metric, ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_mood(metric, pid), unit="次")
    counts, _ = _global_counts(metric)
    categories = metric.categories
    total = sum(categories.values())
    for category, count in categories.items():
        out.group("main", category, v=count, x={"x": category})
    if total:
        out.facts(
            "main", note="共 %d 次 emoji；按 Unicode Emoji 16.0 字形分组，不据此推断成员情绪" % total
        )


def _diversity(metric, ctx: InsightContext, out) -> None:
    write_projection(
        ctx,
        out,
        lambda pid: _own_diversity(metric, pid),
        unit="",
        fmt=lambda value: "%.2f 比特" % value,
    )
    counts, _ = _global_counts(metric)
    values = sorted(counts.values(), reverse=True)
    total, distinct = (sum(values), len(values))
    if not total:
        return
    first10, first30 = (sum(values[:10]), sum(values[:30]))
    for key, label, count in (
        ("top10", "前 10 名", first10),
        ("next20", "11–30 名", first30 - first10),
        ("rest", "其余 %d 种" % max(distinct - 30, 0), total - first30),
    ):
        out.group("main", key, v=count, x={"x": label})
    coverage, concentration, spread = (ratio(first30, total), metric.concentration, metric.spread)
    out.facts(
        "main",
        occurrences=total,
        distinct=distinct,
        top30Share=coverage,
        gini=concentration,
        entropy=spread,
        note="%d 种 emoji 共 %d 次；前 30 名覆盖 %.1f%%（基尼 %.3f，熵 %.3f 比特）"
        % (distinct, total, coverage * 100, concentration, spread),
    )
