# -*- coding: utf-8 -*-
"""Unicode 表情符号（4 项）：个数榜 / 最常用 / 情绪分类 / 多样性。

直接扫描已筛选的消息，以稳定成员标识累计完整计数。Unicode emoji 的口径是「一个
字形算一次」，与 QQ 自带表情（face）、商城表情（market_face）、表情包
（sticker）三类互斥，不重复计数。
"""

from __future__ import annotations

from collections import Counter
from typing import Dict

from app.measure.toolkit.emoji import BW, FLAG_OK, cat_of, clusters, norm
from ..people import write_people, write_projection
from ..context import InsightContext, entropy, gini, ratio, register_item
from ..projection import best_of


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
    by_person = _by_key(ctx)
    scored = {pid: int(sum(counts.values())) for pid, counts in by_person.items()}
    write_people(ctx, out, scored, unit="个")
    positive = sum(value > 0 for value in scored.values())
    if positive:
        distinct = set().union(*(set(counts) for counts in by_person.values()))
        out.facts("main", note="全群 %d 个 emoji 字形，%d 种" % (sum(scored.values()), len(distinct)), total=positive)


def _global_counts(ctx):
    counts, users = Counter(), Counter()
    for personal in _by_key(ctx).values():
        counts.update(personal)
        users.update(personal.keys())
    return counts, users


@register_item("emoji.top", layer="stats", native=True)
def _top(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_top(ctx, pid), unit="次")
    counts, users = _global_counts(ctx)
    for glyph, count in counts.items():
        out.group("main", glyph, v=count, x={"label": glyph, "users": users[glyph]})
    if counts:
        out.facts("main", note="全群共 %d 种 emoji" % len(counts), total=len(counts))


@register_item("emoji.mood", layer="stats", native=True)
def _mood(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_mood(ctx, pid), unit="次")
    counts, _ = _global_counts(ctx)
    categories = Counter()
    for glyph, count in counts.items():
        categories[cat_of(glyph)] += count
    total = sum(categories.values())
    for category, count in categories.items():
        out.group("main", category, v=count, x={"x": category})
    if total:
        out.facts("main", note="共 %d 次 emoji，分 10 类情绪（哭/笑/怒/惊/爱/赞/食/兽/物/杂）" % total)


@register_item("emoji.diversity", layer="stats", native=True)
def _diversity(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_diversity(ctx, pid), unit="",
                     fmt=lambda value: "%.2f 比特" % value)
    counts, _ = _global_counts(ctx)
    values = sorted(counts.values(), reverse=True)
    total, distinct = sum(values), len(values)
    if not total:
        return
    first10, first30 = sum(values[:10]), sum(values[:30])
    for key, label, count in (("top10", "前 10 名", first10),
                              ("next20", "11–30 名", first30 - first10),
                              ("rest", "其余 %d 种" % max(distinct - 30, 0), total - first30)):
        out.group("main", key, v=count, x={"x": label})
    coverage, concentration, spread = ratio(first30, total), gini(values), entropy(values)
    out.facts("main", occurrences=total, distinct=distinct, top30Share=coverage,
              gini=concentration, entropy=spread,
              note="%d 种 emoji 共 %d 次；前 30 名覆盖 %.1f%%（基尼 %.3f，熵 %.3f 比特）"
                   % (distinct, total, coverage * 100, concentration, spread))
