# -*- coding: utf-8 -*-
"""M 行为画像（5 项）。"""

from __future__ import annotations

import hashlib
import math
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

from ..people import write_people, write_unavailable

from ..context import (
    InsightContext,
    date_label,
    fmt_num,
    local_day,
    pairs_payload,
    person_payload,
    ratio,
    register_item,
    sample_min,
)

#: 「装死者」：两次发言隔这么多天算一次装死（§1.12 第 135 项）。
GHOST_DAYS = 30

#: 相似度双子：只比发言够多的人。
TWIN_MIN_MESSAGES = 100

#: 相似度双子：只取前 N 个活跃的人两两比较（O(n²) 要有上界）。
TWIN_TOP = 60

#: 「空气人」：发言少于这么多条，且被 @ 少于这么多次。
AIR_MAX_MESSAGES = 30


def _digest(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()


@register_item("person.ghost", layer="stats", attach=True, native=True)
def _ghost(ctx: InsightContext, out) -> None:
    """隔很久才冒一次泡的人。"""

    counts: Counter = Counter()
    for key, days in ctx.day_by_key.items():
        ordered = sorted(days)
        gaps = 0
        for index in range(1, len(ordered)):
            if ordered[index] - ordered[index - 1] >= ctx.param('threshold.person.ghost_days'):
                gaps += 1
        if gaps:
            counts[key] = gaps
    if not counts:
        write_unavailable(ctx, out)
        return
    write_people(ctx, out, dict(counts), unit="次")
    note = "相邻两次发言隔 ≥%d 天算一次装死；共 %d 人装死过 %d 次" % (
        ctx.param('threshold.person.ghost_days'),
        len(counts),
        sum(counts.values()),
    )
    out.facts("main", note=note, total=sum(counts.values()))


def _behaviour_vector(ctx: InsightContext, key: str) -> Optional[List[float]]:
    """9 维行为向量（都是「比例」或「人均值」，量纲接近）。"""

    bucket = ctx.per.get(key)
    if bucket is None or not bucket.count:
        return None
    days = ctx.day_by_key.get(key) or {}
    vector = [
        float(bucket.count),
        ratio(bucket.chars, bucket.count),
        ratio(bucket.images + bucket.stickers, bucket.count),
        ratio(bucket.faces + bucket.market_faces, bucket.count),
        ratio(bucket.nights, bucket.count),
        ratio(bucket.replies_sent, bucket.count),
        ratio(bucket.at_sent, bucket.count),
        ratio(bucket.links, bucket.count),
        float(len(days)),
    ]
    return vector


@register_item("person.twin", layer="stats")
def _twin(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """行为最像的两个人。"""

    ctx.declare_floor(ctx.param('threshold.person.twin_min_messages'))
    keys = [key for key in ctx.per if ctx.per[key].count >= ctx.param('threshold.person.twin_min_messages')]
    keys.sort(key=lambda key: (-ctx.per[key].count, ctx.sort_key(key)))
    keys = keys[:ctx.param('threshold.person.twin_top')]
    if len(keys) < 2:
        return None
    vectors = {key: _behaviour_vector(ctx, key) for key in keys}
    vectors = {key: value for key, value in vectors.items() if value is not None}
    if len(vectors) < 2:
        return None
    #: 每一维先标准化（除以全体的标准差），否则「条数」这一维会压死其它维。
    width = len(next(iter(vectors.values())))
    means = [0.0] * width
    for vector in vectors.values():
        for index in range(width):
            means[index] += vector[index]
    means = [value / len(vectors) for value in means]
    deviations = [0.0] * width
    for vector in vectors.values():
        for index in range(width):
            deviations[index] += (vector[index] - means[index]) ** 2
    deviations = [max((value / len(vectors)) ** 0.5, 1e-9) for value in deviations]
    normalized = {
        key: [(vector[index] - means[index]) / deviations[index] for index in range(width)]
        for key, vector in vectors.items()
    }
    ordered = sorted(normalized)
    #: 台账要比榜单宽：榜单只比前 %d 人，个人页要覆盖每个够样本的人，
    #: 所以把剩下的人也按同一套均值/标准差折算进来，只用来算「最近邻」。
    wider = dict(normalized)
    for key in ctx.per:
        if key in wider or ctx.per[key].count < ctx.param('threshold.person.twin_min_messages'):
            continue
        vector = _behaviour_vector(ctx, key)
        if vector is None:
            continue
        wider[key] = [(vector[index] - means[index]) / deviations[index] for index in range(width)]
    nearest: Dict[str, float] = {}
    partner: Dict[str, str] = {}
    for left in wider:
        for right in wider:
            if left == right:
                continue
            distance = math.sqrt(
                sum((wider[left][index] - wider[right][index]) ** 2 for index in range(width))
            )
            if left not in nearest or distance < nearest[left]:
                nearest[left] = distance
                partner[left] = right
    ctx.offer(
        {key: round(value, 3) for key, value in nearest.items()},
        unit="",
        min_n=ctx.param('threshold.person.twin_min_messages'),
        absent=None,
        extra_of=lambda key: (
            {"like": partner[key], "likeName": ctx.name_of(partner[key])}
            if partner.get(key)
            else None
        ),
    )
    rows: List[Dict[str, Any]] = []
    for left_index in range(len(ordered)):
        left = ordered[left_index]
        for right_index in range(left_index + 1, len(ordered)):
            right = ordered[right_index]
            distance = math.sqrt(
                sum((normalized[left][index] - normalized[right][index]) ** 2 for index in range(width))
            )
            rows.append(
                {
                    "from": left,
                    "fromName": ctx.name_of(left),
                    "to": right,
                    "toName": ctx.name_of(right),
                    "value": round(distance, 3),
                    "display": "距离 %.2f" % distance,
                }
            )
    if not rows:
        return None
    rows.sort(key=lambda row: (row["value"], ctx.sort_key(row["from"])))
    rows = rows
    for index, row in enumerate(rows):
        row["rank"] = index + 1
    note = "9 维行为向量（条数/字数/图/表情/夜聊/回复/@/链接/活跃天数）标准化后的欧氏距离；只比发言 ≥%d 条的前 %d 人" % (
        ctx.param('threshold.person.twin_min_messages'),
        ctx.param('threshold.person.twin_top'),
    )
    return pairs_payload(rows, unit="", note=note)


@register_item("person.robotLike", layer="stats", attach=True, native=True)
def _robot_like(ctx: InsightContext, out) -> None:
    """发言规律得像定时任务的人。"""

    floor = max(5, sample_min(ctx))
    ctx.declare_floor(floor)
    distinct: Dict[str, set] = defaultdict(set)
    for index, msg in enumerate(ctx.messages):
        key = ctx.keys[index]
        if key:
            distinct[key].add(_digest(msg.text.strip()))
    scored: Dict[str, float] = {}
    for key, bucket in ctx.per.items():
        if bucket.count < floor:
            continue
        scored[key] = 1.0 - ratio(len(distinct.get(key) or ()), bucket.count)
    if not scored:
        write_unavailable(ctx, out)
        return
    write_people(ctx, out, scored, unit="%", fmt=lambda value: "%.1f%%" % (value * 100.0), min_n=floor)
    note = "用「重复率」当代理：正文几乎不变的账号最像机器人；只算发言 ≥%d 条的人" % floor
    out.facts("main", note=note, total=len(scored))


@register_item("person.rename", layer="stats", attach=True)
def _rename(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """谁改过名、都叫过什么。"""

    renamed: Dict[str, float] = {}
    names_of: Dict[str, Dict[str, Any]] = {}
    for key in ctx.per:
        sender = ctx.identity.get(key)
        if sender is None:
            continue
        aliases = [item for item in (sender.aliases or ()) if item]
        renamed[key] = float(len(aliases))
        if len(aliases) >= 2:
            names_of[key] = {"names": aliases[:8]}
    #: 台账给全员：没改过名的写 0（「只有 1 个名字」是事实，不是缺失）。
    ctx.offer(renamed, unit="个", extra_of=lambda key: names_of.get(key))
    rows: List[Dict[str, Any]] = []
    for key in ctx.per:
        sender = ctx.identity.get(key)
        if sender is None:
            continue
        aliases = [item for item in (sender.aliases or ()) if item]
        if len(aliases) < 2:
            continue
        rows.append(
            {
                "key": key,
                "name": sender.display_name or ctx.name_of(key),
                "uin": sender.uin,
                "value": len(aliases),
                "display": "%d 个名字" % len(aliases),
                "names": aliases[:8],
                "messageCount": ctx.count_of(key),
            }
        )
    if not rows:
        return None
    rows.sort(key=lambda row: (-row["value"], -row["messageCount"], ctx.sort_key(row["key"])))
    rows = rows
    for index, row in enumerate(rows):
        row["rank"] = index + 1
    note = "名字来自群名片、昵称、备注的并集；共 %d 人换过名" % len(rows)
    return person_payload(rows, note=note)


@register_item("person.air", layer="stats", attach=True)
def _air(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """在群里但完全没存在感的人。"""

    #: 台账口径：「是不是空气人」不是连续量，所以值给 1/0，
    #: 具体的条数进 x; 这样沉默的 65% 也有格可看。
    flags: Dict[str, float] = {}
    detail: Dict[str, Dict[str, Any]] = {}
    for key, bucket in ctx.per.items():
        air = bucket.count <= ctx.param('threshold.person.air_max_messages') and not bucket.replied and not bucket.at_received
        flags[key] = 1.0 if air else 0.0
        if air:
            detail[key] = {"count": bucket.count, "days": len(ctx.day_by_key.get(key) or ())}
    ctx.offer(
        flags,
        unit="",
        absent=0.0,
        fmt=lambda value: "是" if value else "否",
        extra_of=lambda key: detail.get(key),
    )
    rows: List[Dict[str, Any]] = []
    for key, bucket in ctx.per.items():
        if bucket.count > ctx.param('threshold.person.air_max_messages'):
            continue
        if bucket.replied or bucket.at_received:
            continue
        rows.append(
            {
                "key": key,
                "name": ctx.name_of(key),
                "uin": ctx.uin_of(key),
                "value": bucket.count,
                "display": "%d 条 · 没人 @ 也没人回" % bucket.count,
                "activeDays": len(ctx.day_by_key.get(key) or ()),
            }
        )
    if not rows:
        return None
    rows.sort(key=lambda row: (row["value"], ctx.sort_key(row["key"])))
    rows = rows
    for index, row in enumerate(rows):
        row["rank"] = index + 1
    note = "发言 ≤%d 条、被 @ 与被回复都是 0；共 %d 人" % (ctx.param('threshold.person.air_max_messages'), len(rows))
    return person_payload(rows, note=note)


@register_item("person.roster", layer="stats")
def _roster(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """成员名册：每个成员的名字、号、发言量、首次出现。"""

    roster: Dict[str, float] = {}
    detail: Dict[str, Dict[str, Any]] = {}
    for key, bucket in ctx.per.items():
        roster[key] = float(bucket.count)
        detail[key] = {
            "chars": bucket.chars,
            "days": ctx.active_days(key),
            "first": _first_day(ctx, bucket.first_ts),
        }
    ctx.offer(roster, unit="条", extra_of=lambda key: detail.get(key))
    rows: List[Dict[str, Any]] = []
    for key, bucket in sorted(ctx.per.items(), key=lambda kv: -kv[1].count):
        sender = ctx.identity.get(key)
        if sender is None:
            continue
        rows.append(
            {
                "key": key,
                "name": ctx.name_of(key),
                "uin": ctx.uin_of(key),
                "value": bucket.count,
                "display": "%d 条 · 首次 %s" % (bucket.count, _first_day(ctx, bucket.first_ts)),
                "chars": bucket.chars,
                "days": ctx.active_days(key),
                "aliases": list(getattr(sender, "aliases", ()) or ()),
                "title": getattr(sender, "title", "") or "",
            }
        )
    if not rows:
        return None
    return person_payload(rows, note="共 %d 人（按发言条数降序；aliases 是导出里出现过的全部名字）" % len(rows))


def _first_day(ctx: InsightContext, ts: int) -> str:
    """毫秒时间戳 → 「MM-DD」。"""

    if not ts:
        return ""
    return date_label(local_day(ts))


@register_item("person.avatar", layer="stats")
def _avatar(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """头像映射：成员和头像的对应关系。"""

    #: 台账口径：这项是标签不是量（sort="none"，v 恒 null），
    #: 显示靠 d 列 —— 有号的写号，没号的写「只有 uid」。
    ctx.offer(
        {},
        unit="",
        text_of=lambda key: ("号 %s" % ctx.uin_of(key)) if ctx.uin_of(key) else "只有 uid",
    )
    rows: List[Dict[str, Any]] = []
    for key in sorted(ctx.per, key=lambda item: -ctx.per[item].count):
        sender = ctx.identity.get(key)
        if sender is None:
            continue
        uin = ctx.uin_of(key)
        rows.append(
            {
                "key": key,
                "name": ctx.name_of(key),
                "uin": uin,
                "value": 1 if uin else 0,
                "display": ("号 %s" % uin) if uin else "（无号，只有 uid）",
            }
        )
    if not rows:
        return None
    with_uin = sum(1 for row in rows if row["value"])
    return person_payload(
        rows,
        note="%d 人里 %d 个能对上号（头像接口按号取图，没有号的走首字占位）" % (len(rows), with_uin),
    )
