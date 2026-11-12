"""QQ 自带表情（4 项）：次数榜 / 最常用 / 情绪分类 / 多样性。

数据源是 NormalizedMessage.faces（Face 明细：名字 + id + faceType）。
face_count 只是条数，判不出「最常用的是哪个」——名字才是这一域的原料。

名字写法在导出里不统一：绝大多数是 /汪汪（斜杠），少数是 [汪汪]（方括号）。
统计时先归一化成不带括号的裸名，否则同一个表情会被拆成两条。
"""

from collections import Counter
from typing import Dict
from .people import write_people, write_projection
from .context import InsightContext
from .metric_emotes import Inventory
from .projection import best_of


def _face_counts(metric: Inventory) -> Counter:
    return metric.counts


def _face_people(metric: Inventory) -> Dict[str, int]:
    return metric.users


def _by_key(metric: Inventory) -> Dict[str, Counter]:
    return metric.personal


def _own_top(metric: Inventory, key: str):
    """这个人最常用的那一个自带表情。"""
    counts = _by_key(metric).get(key)
    if not counts:
        return None
    label, count = best_of(counts)
    return (count, "/" + label, {"label": label, "distinct": len(counts)})


def _own_mood(metric: Inventory, key: str):
    """这个人最常用的那类情绪（哭/笑/怒/惊/爱/赞/惨/其他）。"""
    counts = _by_key(metric).get(key)
    if not counts:
        return None
    buckets = metric.personal_categories[key]
    mood, value = best_of(buckets)
    return (value, mood, {"mood": mood, "total": int(sum(buckets.values()))})


def _own_diversity(metric: Inventory, key: str):
    """这个人的自带表情有多散：熵（比特）。"""
    counts = _by_key(metric).get(key)
    if not counts:
        return None
    values = [float(count) for count in counts.values()]
    spread = round(metric.personal_spread[key], 3)
    text = "%d 种 · 熵 %.2f 比特" % (len(counts), spread)
    return (spread, text, {"distinct": len(counts), "total": int(sum(counts.values()))})


def _count(metric, ctx: InsightContext, out) -> None:
    """按自带表情次数：谁发的 QQ 小黄脸最多。"""
    scored: Dict[str, float] = {}
    for key, counts in metric.dataset.personal_kinds.items():
        if counts["face"] > 0:
            scored[key] = float(counts["face"])
    write_people(ctx, out, scored, unit="次")
    positive_count = sum((1 for value in scored.values() if value is not None and value > 0))
    if not positive_count:
        return None
    total = int(sum(scored.values()))
    out.facts(
        "main",
        note="全群 %d 次 QQ 自带表情，%d 种" % (total, len(_face_counts(metric))),
        total=positive_count,
    )


def _top(metric, ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_top(metric, pid), unit="次")
    counts, people = (_face_counts(metric), _face_people(metric))
    for label, count in counts.items():
        out.group("main", label, v=count, x={"label": "/" + label, "users": people.get(label, 0)})
    if counts:
        out.facts(
            "main",
            note="共 %d 种自带表情、%d 次" % (len(counts), sum(counts.values())),
            total=len(counts),
        )


def _mood(metric, ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_mood(metric, pid), unit="次")
    buckets = metric.categories
    for mood, count in buckets.items():
        out.group("main", mood, v=count, x={"x": mood})
    if buckets:
        out.facts(
            "main",
            note="按表情名字里的关键词归类（哭/笑/怒/惊/爱 是主五类，赞/惨兜动作类），归不进的进「其他」；共 %d 次"
            % sum(buckets.values()),
        )


def _diversity(metric, ctx: InsightContext, out) -> None:
    write_projection(
        ctx,
        out,
        lambda pid: _own_diversity(metric, pid),
        unit="",
        fmt=lambda value: "%.2f 比特" % value,
    )
    counts = _face_counts(metric)
    values = sorted(counts.values(), reverse=True)
    total, people = (sum(values), len(ctx.per))
    if not total or not people:
        return
    first3, first10 = (sum(values[:3]), sum(values[:10]))
    for key, label, count in (
        ("top3", "前 3 名", first3),
        ("next7", "4–10 名", first10 - first3),
        ("rest", "11 名以后", total - first10),
    ):
        out.group("main", key, v=count, x={"x": label})
    out.facts(
        "main",
        occurrences=total,
        distinct=len(counts),
        perPerson=total / people,
        gini=metric.concentration,
        note="%d 种自带表情、%d 次、人均 %.2f 次；基尼 %.3f（越接近 0 越平均）"
        % (len(counts), total, total / people, metric.concentration),
    )
