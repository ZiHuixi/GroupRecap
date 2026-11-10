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
    local_day,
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


@register_item("person.twin", layer="stats", native=True)
def _twin(ctx: InsightContext, out) -> None:
    """行为最像的两个人。"""

    ctx.declare_floor(ctx.param('threshold.person.twin_min_messages'))
    keys = [key for key in ctx.per if ctx.per[key].count >= ctx.param('threshold.person.twin_min_messages')]
    keys.sort(key=lambda key: (-ctx.per[key].count, ctx.sort_key(key)))
    keys = keys[:ctx.param('threshold.person.twin_top')]
    if len(keys) < 2:
        write_unavailable(ctx, out)
        return
    vectors = {key: _behaviour_vector(ctx, key) for key in keys}
    vectors = {key: value for key, value in vectors.items() if value is not None}
    if len(vectors) < 2:
        write_unavailable(ctx, out)
        return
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
    write_people(ctx, out, {pid: round(value, 3) for pid, value in nearest.items()},
                 min_n=ctx.param("threshold.person.twin_min_messages"), absent=None,
                 extra_of=lambda pid: {"like": partner[pid], "vector": _behaviour_vector(ctx, pid)} if pid in partner else None)
    from app.declare.analysis import fingerprint
    for left_index, left in enumerate(ordered):
        for right in ordered[left_index+1:]:
            distance = math.sqrt(sum((normalized[left][dim]-normalized[right][dim])**2 for dim in range(width)))
            out.group("main", fingerprint([left, right]), v=round(distance, 3), x={"from": left, "to": right})
    note = "9 维行为向量（条数/字数/图/表情/夜聊/回复/@/链接/活跃天数）标准化后的欧氏距离；只比发言 ≥%d 条的前 %d 人" % (
        ctx.param('threshold.person.twin_min_messages'),
        ctx.param('threshold.person.twin_top'),
    )
    out.facts("main", note=note, referencePeople=keys, means=means, deviations=deviations)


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


@register_item("person.rename", layer="stats", attach=True, native=True)
def _rename(ctx: InsightContext, out) -> None:
    values, details = {}, {}
    for pid in out.roster:
        sender = ctx.identity.get(pid)
        if sender is not None:
            aliases = [name for name in sender.aliases or () if name]
            values[pid] = len(aliases)
            details[pid] = {"names": aliases, "eligible": len(aliases) >= 2, "messageCount": ctx.count_of(pid)}
    write_people(ctx, out, values, unit="个", extra_of=details.get)
    out.facts("main", note="名字来自群名片、昵称、备注的并集；共 %d 人有多个名字"
              % sum(detail["eligible"] for detail in details.values()))


@register_item("person.air", layer="stats", attach=True, native=True)
def _air(ctx: InsightContext, out) -> None:
    flags, detail = {}, {}
    for pid, bucket in ctx.per.items():
        air = bucket.count <= ctx.param("threshold.person.air_max_messages") and not bucket.replied and not bucket.at_received
        flags[pid] = 1.0 if air else 0.0
        if air:
            detail[pid] = {"count": bucket.count, "days": len(ctx.day_by_key.get(pid) or ())}
    write_people(ctx, out, flags, unit="", fmt=lambda value: "是" if value else "否", extra_of=detail.get)
    if detail:
        out.facts("main", note="发言 ≤%d 条、被 @ 与被回复都是 0；共 %d 人" % (ctx.param("threshold.person.air_max_messages"), len(detail)))


@register_item("person.roster", layer="stats", native=True)
def _roster(ctx: InsightContext, out) -> None:
    values, details = {}, {}
    for pid in out.roster:
        bucket = ctx.per.get(pid)
        sender = ctx.identity.get(pid)
        first_ts = bucket.first_ts if bucket else 0
        values[pid] = ctx.count_of(pid)
        details[pid] = {"chars": bucket.chars if bucket else 0, "days": ctx.active_days(pid), "first": _first_day(ctx, first_ts),
                        "first_ts": first_ts, "aliases": list(sender.aliases or ()) if sender else [],
                        "title": getattr(sender, "title", "") or ""}
    write_people(ctx, out, values, unit="条", extra_of=details.get)
    if values:
        out.facts("main", note="共 %d 人；aliases 是导出里出现过的全部名字" % len(values))


def _first_day(ctx: InsightContext, ts: int) -> str:
    """毫秒时间戳 → 上海日历日期。"""

    if not ts:
        return ""
    return date_label(local_day(ts))


@register_item("person.avatar", layer="stats", native=True)
def _avatar(ctx: InsightContext, out) -> None:
    details = {pid: {"uin": ctx.uin_of(pid), "hasAddress": bool(ctx.uin_of(pid))} for pid in out.roster}
    write_people(ctx, out, {}, unit="", extra_of=details.get)
    if details:
        out.facts("main", note="%d 人里 %d 个能对上号（头像资源由交付层按隐私设置提供）"
                  % (len(details), sum(detail["hasAddress"] for detail in details.values())))
