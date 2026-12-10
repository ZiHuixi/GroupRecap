"""QQ 自带表情：次数与热榜。

数据源是 NormalizedMessage.faces（Face 明细：名字 + id + faceType）。
face_count 只是条数，判不出「最常用的是哪个」——名字才是这一域的原料。

名字写法在导出里不统一：绝大多数是 /汪汪（斜杠），少数是 [汪汪]（方括号）。
统计时先归一化成不带括号的裸名，否则同一个表情会被拆成两条。
"""

from collections import Counter
from typing import Dict
from .people import write_people, write_projection
from .context import InsightContext
from .metric_emotes import Inventory, ranked_emote_choices
from .projection import best_of


def _face_counts(metric: Inventory) -> Counter:
    return metric.counts


def _face_people(metric: Inventory) -> Dict[str, int]:
    return metric.users


def _artwork(ids, label):
    matches = ids.get(label)
    return {'faceId': best_of(matches)[0]} if matches else {}


def _by_key(metric: Inventory) -> Dict[str, Counter]:
    return metric.personal


def _own_top(metric: Inventory, key: str):
    """这个人最常用的那一个自带表情。"""
    counts = _by_key(metric).get(key)
    if not counts:
        return None
    label, count = best_of(counts)
    ids = metric.dataset.personal_face_ids.get(key, {})
    top = [dict(choice, **_artwork(ids, choice['label'])) for choice in ranked_emote_choices(counts)]
    return count, '/' + label, dict(label=label, distinct=len(counts), top=top, **_artwork(ids, label))


def _face_meta(ctx: InsightContext):
    provider = getattr(ctx, "provider", None)
    collection = getattr(provider, "face_collection", "") or "qq-faces"
    label = getattr(provider, "face_label", "") or "自带表情"
    return collection, label


def _count(metric, ctx: InsightContext, out) -> None:
    """按自带表情次数：谁发的平台自带表情最多。"""
    scored: Dict[str, float] = {}
    for key, counts in metric.dataset.personal_kinds.items():
        if counts["face"] > 0:
            scored[key] = float(counts["face"])
    write_people(ctx, out, scored, unit="次")
    positive_count = sum((1 for value in scored.values() if value is not None and value > 0))
    if not positive_count:
        return None
    total = int(sum(scored.values()))
    collection, label = _face_meta(ctx)
    out.facts(
        "main",
        note="全群 %d 次%s，%d 种" % (total, label, len(_face_counts(metric))),
        total=positive_count,
        collection=collection,
        faceLabel=label,
    )


def _top(metric, ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_top(metric, pid), unit="次")
    counts, people = (_face_counts(metric), _face_people(metric))
    for label, count in counts.items():
        out.group("main", label, v=count, x={"label": "/" + label, "users": people.get(label, 0), **_artwork(metric.dataset.face_ids, label)})
    if counts:
        collection, face_label = _face_meta(ctx)
        out.facts(
            "main",
            note="共 %d 种%s、%d 次" % (len(counts), face_label, sum(counts.values())),
            total=len(counts),
            collection=collection,
            faceLabel=face_label,
        )
