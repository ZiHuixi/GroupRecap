# -*- coding: utf-8 -*-
"""QQ 自带表情（4 项）：次数榜 / 最常用 / 情绪分类 / 多样性。

数据源是 NormalizedMessage.faces（Face 明细：名字 + id + faceType）。
face_count 只是条数，判不出「最常用的是哪个」——名字才是这一域的原料。

名字写法在导出里不统一：绝大多数是 /汪汪（斜杠），少数是 [汪汪]（方括号）。
统计时先归一化成不带括号的裸名，否则同一个表情会被拆成两条。
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any, Dict, List, Optional

from ..people import write_people

from ..context import (
    InsightContext,
    dist_payload,
    entropy,
    gini,
    rank_payload,
    ratio,
    register_item,
)
from ..projection import best_of, hand

#: 名字两边的 / 或 [] 都剥掉，用于归一化。
_WRAP_RE = re.compile(r"^[\[\]/]+|[\[\]/]+$")

#: 五类情绪的关键词表（用户口径：哭/笑/怒/惊/爱）。按顺序匹配，先命中先归类。
#:
#: 实测 111 种自带表情里有 74% 归不进五类，原因是 QQ 表情名大量是「动作/状态」
#: （/敬礼 /托腮 /发呆 /敲敲 /裂开），不是情绪。所以这里除情绪词外还收了一批
#: 高频「非情绪但可归」的名字 —— 归不进的仍然进「其他」，不硬凑。
MOODS: tuple = (
    ("哭", ("哭", "泪", "悲", "委屈", "难", "酸", "泣", "崩", "裂", "伤心", "可怜", "快哭", "泪奔", "大哭")),
    ("笑", ("笑", "哈", "乐", "喜", "开心", "偷笑", "逗", "萌", "滑稽", "阴险", "呲牙", "调皮", "偷笑", "大笑", "太好笑", "笑哭", "偷笑")),
    ("怒", ("怒", "气", "火", "骂", "凶", "恨", "炸", "嗔", "咬牙", "发怒", "生气", "暴躁", "白眼", "鄙视", "菜刀", "玩火")),
    ("惊", ("惊", "吓", "呆", "懵", "疑", "问", "晕", "震", "慌", "震惊", "裂开", "宕机", "我方了", "无语", "无语", "小问号")),
    ("爱", ("爱", "心", "亲", "抱", "吻", "甜", "比心", "玫瑰", "喜欢", "贴贴", "害羞", "羞羞", "可爱", "求抱", "抱抱", "亲亲", "色", "心动")),
    ("赞", ("赞", "牛", "棒", "强", "顶", "OK", "ok", "敬礼", "崇拜", "大佬", "牛啊", "牛气", "支持", "收到", "对的对的", "对")),
    ("惨", ("惨", "苦", "累", "困", "饿", "秃", "热", "冷", "痛", "累", "早八", "干饭", "续标识", "硬撑", "擦汗", "汗", "发抖", "晕")),
)

#: 归不进五类时的兜底标签。
OTHER_LABEL = "其他"


def _bare(name: str) -> str:
    """把 /汪汪 与 [汪汪] 归一成 汪汪。"""

    return _WRAP_RE.sub("", str(name or "")).strip()


def _face_counts(ctx: InsightContext) -> Counter:
    """全群每个自带表情的出现次数（归一化名字）。"""

    cached = ctx._cache.get("face.counts")
    if cached is not None:
        return cached
    counts: Counter = Counter()
    for msg in ctx.messages:
        for face in msg.faces:
            label = _bare(face.name)
            if label:
                counts[label] += 1
    ctx._cache["face.counts"] = counts
    return counts


def _face_people(ctx: InsightContext) -> Dict[str, int]:
    """每个自带表情有几个人用过。"""

    cached = ctx._cache.get("face.people")
    if cached is not None:
        return cached
    people: Dict[str, set] = {}
    for msg in ctx.messages:
        key = ctx.identity.key_of(msg.sender)
        if not key:
            continue
        for face in msg.faces:
            label = _bare(face.name)
            if label:
                people.setdefault(label, set()).add(key)
    result = {label: len(keys) for label, keys in people.items()}
    ctx._cache["face.people"] = result
    return result


def _mood_of(label: str) -> str:
    """按关键词把表情名字归进五类情绪。"""

    for mood, words in MOODS:
        for word in words:
            if word in label:
                return mood
    return OTHER_LABEL


def _by_key(ctx: InsightContext) -> Dict[str, Counter]:
    """每个人的自带表情计数（归一化名字）。"""

    cached = ctx._cache.get("face.by_key")
    if cached is not None:
        return cached
    result: Dict[str, Counter] = {}
    for msg in ctx.messages:
        if not msg.faces:
            continue
        key = ctx.identity.key_of(msg.sender)
        if not key:
            continue
        for face in msg.faces:
            label = _bare(face.name)
            if label:
                result.setdefault(key, Counter())[label] += 1
    ctx._cache["face.by_key"] = result
    return result


def _own_top(ctx: InsightContext, key: str):
    """这个人最常用的那一个自带表情。"""

    counts = _by_key(ctx).get(key)
    if not counts:
        return None
    label, count = best_of(counts)
    return count, "/" + label, {"label": label, "distinct": len(counts)}


def _own_mood(ctx: InsightContext, key: str):
    """这个人最常用的那类情绪（哭/笑/怒/惊/爱/赞/惨/其他）。"""

    counts = _by_key(ctx).get(key)
    if not counts:
        return None
    buckets: Counter = Counter()
    for label, count in counts.items():
        buckets[_mood_of(label)] += count
    mood, value = best_of(buckets)
    return value, mood, {"mood": mood, "total": int(sum(buckets.values()))}


def _own_diversity(ctx: InsightContext, key: str):
    """这个人的自带表情有多散：熵（比特）。"""

    counts = _by_key(ctx).get(key)
    if not counts:
        return None
    values = [float(count) for count in counts.values()]
    spread = round(entropy(values), 3)
    text = "%d 种 · 熵 %.2f 比特" % (len(counts), spread)
    return spread, text, {"distinct": len(counts), "total": int(sum(counts.values()))}


@register_item("face.count", layer="stats", attach=True, native=True)
def _count(ctx: InsightContext, out) -> None:
    """按自带表情次数：谁发的 QQ 小黄脸最多。"""

    scored: Dict[str, float] = {}
    for key, bucket in ctx.per.items():
        if bucket.faces > 0:
            scored[key] = float(bucket.faces)
    write_people(ctx, out, scored, unit="次")
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    total = int(sum(scored.values()))
    out.facts("main", note="全群 %d 次 QQ 自带表情，%d 种" % (total, len(_face_counts(ctx))), total=positive_count)


@register_item("face.top", layer="stats")
def _top(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """最常用自带表情：哪个小黄脸用得最多。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_top(ctx, key), unit="次")
    counts = _face_counts(ctx)
    if not counts:
        return None
    people = _face_people(ctx)
    rows: List[Dict[str, Any]] = []
    top = counts.most_common()
    for index, (label, count) in enumerate(top):
        rows.append(
            {
                "rank": index + 1,
                "key": label,
                "label": "/" + label,
                "value": count,
                "display": "%d 次 · %d 人用过" % (count, people.get(label, 0)),
            }
        )
    total = int(sum(counts.values()))
    covered = int(sum(count for _label, count in top))
    return rank_payload(
        rows,
        unit="次",
        note="共 %d 种自带表情、%d 次；前 %d 名占 %.1f%%"
        % (len(counts), total, len(rows), ratio(covered, total) * 100.0),
        total=len(rows),
    )


@register_item("face.mood", layer="stats")
def _mood(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """自带表情情绪：按哭/笑/怒/惊/爱 5 类分（另有赞/惨两档兜住动作类表情）。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_mood(ctx, key), unit="次")
    counts = _face_counts(ctx)
    if not counts:
        return None
    buckets: Counter = Counter()
    for label, count in counts.items():
        buckets[_mood_of(label)] += count
    total = sum(buckets.values())
    if not total:
        return None
    order = [mood for mood, _words in MOODS] + [OTHER_LABEL]
    points = [
        {
            "x": mood,
            "value": buckets.get(mood, 0),
            "display": "%d 次 · %.1f%%" % (buckets.get(mood, 0), ratio(buckets.get(mood, 0), total) * 100.0),
        }
        for mood in order
        if buckets.get(mood, 0) > 0
    ]
    if len(points) < 2:
        return None
    return dist_payload(
        points,
        unit="次",
        note="按表情名字里的关键词归类（哭/笑/怒/惊/爱 是主五类，赞/惨兜动作类），归不进的进「其他」；共 %d 次" % total,
    )


@register_item("face.diversity", layer="stats")
def _diversity(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """自带表情多样性：用过几种、是不是只反复用那几个。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_diversity(ctx, key), unit="", fmt=lambda v: "%.2f 比特" % v)
    counts = _face_counts(ctx)
    if not counts:
        return None
    ordered = counts.most_common()
    values = [float(count) for _label, count in ordered]
    total = int(sum(values))
    people = len(ctx.per)
    if not total or not people:
        return None
    per_person = total / float(people)
    top3 = sum(values[:3])
    top10 = sum(values[:10])
    points = [
        {"x": "前 3 名", "value": int(top3), "display": "%.1f%%" % (ratio(top3, total) * 100.0)},
        {"x": "4–10 名", "value": int(top10 - top3), "display": "%.1f%%" % (ratio(top10 - top3, total) * 100.0)},
        {"x": "11 名以后", "value": int(total - top10), "display": "%.1f%%" % (ratio(total - top10, total) * 100.0)},
    ]
    return dist_payload(
        points,
        unit="次",
        note="%d 种自带表情、%d 次、人均 %.2f 次；基尼 %.3f（越接近 0 越平均）"
        % (len(counts), total, per_person, gini(values)),
    )
