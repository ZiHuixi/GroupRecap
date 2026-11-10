# -*- coding: utf-8 -*-
"""表情总览（11 项）：四类账本 / 构成比 / 渗透率 / 分时分布。

数据源是 ``ctx.emoji``（``app/core/emoji.py:mine_emoji`` 的返回值）。它已经把
byHour / byMonth / byWeek / heat / ribbon / cats / bare / multi 全部预算好了，
这一域**不重扫消息**，只做读数搬运与口径转换。

四类口径（用户 m32290 定案）：
  * QQ 自带表情（face）：``NormalizedMessage.face_count``
  * 商城表情（market_face）：``market_face_count``
  * 表情包（sticker）：``sticker_count``
  * Unicode emoji：``emoji.overview.occ``
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from ..people import write_people

from ..context import (
    InsightContext,
    _month_of_day,
    calendar_payload,
    date_label,
    dist_payload,
    pct,
    ratio,
    register_item,
    series_payload,
    stat_payload,
    weekday_of,
)

from app.measure.toolkit.emoji import BW, FLAG_OK, clusters, norm
from .emoji import _by_key as _emoji_by_key
from ..projection import best_of, hand, own_messages

#: 星期名（emoji.byWeek 的下标即周一=0）。
WEEK_NAMES = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
#: 四类的展示名（顺序与 emote.overview 的检查行一致）。
KIND_LABELS = (("face", "QQ 自带表情"), ("market", "商城表情"), ("sticker", "表情包"), ("emoji", "Unicode emoji"))


def _four(ctx: InsightContext) -> Dict[str, int]:
    """四类表情的条数（一条消息带多个算多个）。"""

    face = sum(bucket.faces for bucket in ctx.per.values())
    market = sum(bucket.market_faces for bucket in ctx.per.values())
    sticker = sum(bucket.stickers for bucket in ctx.per.values())
    emoji = 0
    if ctx.emoji:
        emoji = int(ctx.emoji.get("overview", {}).get("occ", 0) or 0)
    return {"face": face, "market": market, "sticker": sticker, "emoji": emoji}


def _four_people(ctx: InsightContext) -> Dict[str, int]:
    """四类各有几个人用过。"""

    face = sum(1 for bucket in ctx.per.values() if bucket.faces > 0)
    market = sum(1 for bucket in ctx.per.values() if bucket.market_faces > 0)
    sticker = sum(1 for bucket in ctx.per.values() if bucket.stickers > 0)
    emoji = 0
    if ctx.emoji:
        emoji = int(ctx.emoji.get("overview", {}).get("people", 0) or 0)
    return {"face": face, "market": market, "sticker": sticker, "emoji": emoji}


@register_item("emote.overview", layer="stats")
def _overview(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """四类表情的账本。"""

    counts = _four(ctx)
    people = _four_people(ctx)
    total = sum(counts.values())
    if not total:
        return None
    checks: List[Dict[str, Any]] = []
    for key, label in KIND_LABELS:
        checks.append(
            {
                "label": label,
                "value": counts[key],
                "display": "%d 次 · %d 人用过 · 占 %.1f%%"
                % (counts[key], people[key], ratio(counts[key], total) * 100.0),
                "ok": counts[key] > 0,
            }
        )
    checks.append(
        {
            "label": "合计",
            "value": total,
            "display": "%d 次（占全群消息 %.1f%%）" % (total, ratio(total, ctx.total) * 100.0),
            "ok": True,
        }
    )
    return stat_payload(total, "%d 次表情" % total, unit="次", note="四类互斥计数，一条消息可以带多个表情", detail=checks)


@register_item("emote.mix", layer="stats")
def _mix(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """四类构成比。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_mix(ctx, key), unit="次")
    counts = _four(ctx)
    total = sum(counts.values())
    if not total:
        return None
    points = [
        {
            "x": label,
            "value": counts[key],
            "display": "%d 次 · %.1f%%" % (counts[key], ratio(counts[key], total) * 100.0),
        }
        for key, label in KIND_LABELS
    ]
    points.sort(key=lambda point: -point["value"])
    top = points[0]
    return dist_payload(points, unit="次", note="共 %d 次表情，占比最高的是 %s（%.1f%%）" % (total, top["x"], ratio(top["value"], total) * 100.0))


@register_item("emote.people", layer="stats")
def _people(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """四类渗透率：每一类各有百分之几的人用过。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_people(ctx, key), unit="类")
    people = _four_people(ctx)
    if not sum(people.values()):
        return None
    total = max(len(ctx.per), 1)
    points = [
        {
            "x": label,
            "value": people[key],
            "display": "%d 人 · %.1f%%" % (people[key], ratio(people[key], total) * 100.0),
        }
        for key, label in KIND_LABELS
    ]
    points.sort(key=lambda point: -point["value"])
    return dist_payload(points, unit="人", note="分母是全部 %d 个发言人" % total)


@register_item("emote.count", layer="stats", attach=True, native=True)
def _count(ctx: InsightContext, out) -> None:
    """按表情总数：四类加起来谁发得最多。"""

    emoji_by: Dict[str, int] = {}
    if ctx.emoji:
        for row in ctx.emoji.get("people", []):
            name = str(row.get("name", ""))
            if name:
                emoji_by[name] = int(row.get("n", 0) or 0)
    scored: Dict[str, Any] = {}
    for key, bucket in ctx.per.items():
        value = bucket.faces + bucket.market_faces + bucket.stickers
        name = ctx.name_of(key)
        value += emoji_by.get(name, 0)
        if value > 0:
            scored[key] = float(value)
    write_people(ctx, out, scored, unit="次")
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    total = int(sum(scored.values()))
    out.facts("main", note="四类合计 %d 次（Unicode emoji 按人名对齐）" % total, total=positive_count)


@register_item("emote.bare", layer="stats")
def _bare(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """裸表情率：只发表情、一个字不打的消息占多少。"""

    if not ctx.emoji:
        return None
    bare = ctx.emoji.get("bare") or {}
    total = int(bare.get("total", 0) or 0)
    if not total:
        return None
    people = int(bare.get("people", 0) or 0)
    top = bare.get("top") or []
    who = "、".join("%s %d 条" % (row[0], row[1]) for row in top[:3]) if top else ""
    note = "裸发 %d 条（占全群 %.1f%%），%d 个人干过" % (total, ratio(total, ctx.total) * 100.0, people)
    if who:
        note += "；最多的是 %s" % who
    return stat_payload(total, "%d 条裸表情" % total, unit="条", note=note)


@register_item("emote.multi", layer="stats")
def _multi(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """多表情消息：一条里塞了几个表情。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_multi(ctx, key), unit="条")
    if not ctx.emoji:
        return None
    multi = ctx.emoji.get("multi") or {}
    repeat_count = int(multi.get("repeatCount", 0) or 0)
    mix_count = int(multi.get("mixCount", 0) or 0)
    total = repeat_count + mix_count
    if not total:
        return None
    points = [
        {"x": "同一个表情重复", "value": repeat_count, "display": "%d 条 · %.1f%%" % (repeat_count, ratio(repeat_count, total) * 100.0)},
        {"x": "不同表情混搭", "value": mix_count, "display": "%d 条 · %.1f%%" % (mix_count, ratio(mix_count, total) * 100.0)},
    ]
    return dist_payload(points, unit="条", note="一条消息里 ≥2 个表情的共 %d 条（四类基本互斥，此项信息量低）" % total)


def _hour_points(ctx: InsightContext) -> Optional[List[Dict[str, Any]]]:
    if not ctx.emoji:
        return None
    by_hour = ctx.emoji.get("byHour") or []
    if not by_hour:
        return None
    return [
        {"x": "%02d 点" % hour, "value": int(count), "display": "%d 次" % int(count)}
        for hour, count in enumerate(by_hour)
    ]


@register_item("emote.byHour", layer="stats")
def _by_hour(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """表情分时：一天里哪个小时表情最多。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_by_hour(ctx, key), unit="次")
    points = _hour_points(ctx)
    if not points:
        return None
    peak = max(points, key=lambda point: point["value"])
    return dist_payload(points, unit="次", note="最多的是 %s（%s）" % (peak["x"], peak["display"]))


@register_item("emote.byMonth", layer="stats")
def _by_month(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """表情分月。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_by_month(ctx, key), unit="次")
    if not ctx.emoji:
        return None
    by_month = ctx.emoji.get("byMonth") or []
    used = [index for index, count in enumerate(by_month) if int(count)]
    if len(used) < 2:
        return None
    points = [
        {"x": "%02d 月" % (index + 1), "value": int(by_month[index]), "display": "%d 次" % int(by_month[index])}
        for index in used
    ]
    peak = max(points, key=lambda point: point["value"])
    return dist_payload(points, unit="次", note="最多的是 %s（%s）" % (peak["x"], peak["display"]))


@register_item("emote.byWeek", layer="stats")
def _by_week(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """表情分星期。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_by_week(ctx, key), unit="次")
    if not ctx.emoji:
        return None
    by_week = ctx.emoji.get("byWeek") or []
    if not by_week:
        return None
    points = [
        {"x": WEEK_NAMES[index], "value": int(count), "display": "%d 次" % int(count)}
        for index, count in enumerate(by_week)
    ]
    peak = max(points, key=lambda point: point["value"])
    return dist_payload(points, unit="次", note="最多的是 %s（%s）" % (peak["x"], peak["display"]))


@register_item("emote.heat", layer="stats")
def _heat(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """表情热力：星期 × 小时。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_heat(ctx, key), unit="次")
    if not ctx.emoji:
        return None
    heat = ctx.emoji.get("heat") or []
    if not heat:
        return None
    cells: List[Dict[str, Any]] = []
    for weekday, row in enumerate(heat):
        for hour, count in enumerate(row):
            value = int(count or 0)
            if not value:
                continue
            cells.append(
                {
                    "x": WEEK_NAMES[weekday],
                    "y": "%02d 点" % hour,
                    "value": value,
                    "display": "%d 次" % value,
                }
            )
    if not cells:
        return None
    peak = max(cells, key=lambda cell: cell["value"])
    return calendar_payload(cells, unit="次", note="最热的一格是 %s %s（%s）" % (peak["x"], peak["y"], peak["display"]))


@register_item("emote.ribbon", layer="stats")
def _ribbon(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """表情逐日丝带。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_ribbon(ctx, key), unit="次")
    if not ctx.emoji:
        return None
    ribbon = ctx.emoji.get("ribbon") or {}
    days = ribbon.get("day") or []
    if not days:
        return None
    points = [
        {"x": index, "value": int(count), "display": "%d 次" % int(count)}
        for index, count in enumerate(days)
    ]
    total = sum(int(count) for count in days)
    return series_payload(points, unit="次", note="%d 天里共 %d 次表情" % (len(points), total))


# ------------------------------------------------------------------ 个人投影（期 2）
#
# 群级项讲「全群哪个小时表情最多」「全群四类各占多少」，个人版一律换成
# 「他自己那一份」：次数照数、主峰取最大。一条消息的表情量 = QQ 自带表情 +
# 商城表情 + 表情包三类之和（与 emote.overview 的前三类口径一致）。


def _own_emoji_counts(ctx: InsightContext, key: str) -> Dict[str, int]:
    """这个人四类表情各用了多少次。"""

    faces = market = stickers = 0
    for message in own_messages(ctx, key):
        faces += message.face_count
        market += message.market_face_count
        stickers += message.sticker_count
    emoji = int(sum(_emoji_by_key(ctx).get(key, {}).values()))
    return {"face": faces, "market": market, "sticker": stickers, "emoji": emoji}


def _own_visual_rows(ctx: InsightContext, key: str) -> List[Tuple[int, int, int, int]]:
    """这个人每条的 (QQ 三类表情量, 小时, 星期, 日)，只留表情量 > 0 的。"""

    rows: List[Tuple[int, int, int, int]] = []
    for message in own_messages(ctx, key):
        value = message.face_count + message.market_face_count + message.sticker_count
        if value <= 0:
            continue
        day = ctx.days[message.index]
        rows.append((value, ctx.hours[message.index], weekday_of(day), day))
    return rows


def _own_mix(ctx: InsightContext, key: str):
    counts = _own_emoji_counts(ctx, key)
    total = sum(counts.values())
    if not total:
        return None
    kind, value = best_of(counts)
    label = "%s %d 次（共 %d 次）" % (dict(KIND_LABELS)[kind], value, total)
    return (float(value), label, {"kind": kind, "total": total, "kinds": sum(1 for v in counts.values() if v)}, value)


def _own_people(ctx: InsightContext, key: str):
    counts = _own_emoji_counts(ctx, key)
    used = sum(1 for value in counts.values() if value)
    if not used:
        return None
    names = "、".join(label for kind, label in KIND_LABELS if counts[kind])
    label = "用过 %d 类表情（%s）" % (used, names)
    return (float(used), label, {"kinds": used}, used)


def _own_multi(ctx: InsightContext, key: str):
    count = 0
    for message in own_messages(ctx, key):
        text = message.text
        if not text:
            continue
        glyphs = 0
        for cluster, kind in clusters(text):
            glyph = norm(cluster)
            if not glyph or glyph[0] in BW or (kind == "flag" and not FLAG_OK):
                continue
            glyphs += 1
        if glyphs >= 2:
            count += 1
    if not count:
        return None
    emoji = int(sum(_emoji_by_key(ctx).get(key, {}).values()))
    label = "一条里 ≥2 个 emoji 的 %d 条" % count
    return (float(count), label, {"messages": count, "emoji": emoji}, count)


def _own_by_hour(ctx: InsightContext, key: str):
    rows: Counter = Counter()
    for value, hour, _weekday, _day in _own_visual_rows(ctx, key):
        rows[hour] += value
    if not rows:
        return None
    hour, value = min(rows.items(), key=lambda kv: (-kv[1], kv[0]))
    label = "%02d 点 · %d 次" % (hour, value)
    return (float(value), label, {"hour": hour, "total": int(sum(rows.values()))}, value)


def _own_by_month(ctx: InsightContext, key: str):
    rows: Counter = Counter()
    for message in own_messages(ctx, key):
        value = message.face_count + message.market_face_count + message.sticker_count
        if value > 0:
            rows[_month_of_day(ctx.days[message.index])] += value
    if not rows:
        return None
    month, value = min(rows.items(), key=lambda kv: (-kv[1], kv[0]))
    label = "%02d 月 · %d 次" % (month, value)
    return (float(value), label, {"month": month, "months": len(rows)}, value)


def _own_by_week(ctx: InsightContext, key: str):
    rows: Counter = Counter()
    for value, _hour, weekday, _day in _own_visual_rows(ctx, key):
        rows[weekday] += value
    if not rows:
        return None
    weekday, value = min(rows.items(), key=lambda kv: (-kv[1], kv[0]))
    label = "%s · %d 次" % (WEEK_NAMES[weekday], value)
    return (float(value), label, {"weekday": weekday, "total": int(sum(rows.values()))}, value)


def _own_heat(ctx: InsightContext, key: str):
    grid: List[List[int]] = [[0] * 24 for _ in range(7)]
    for value, hour, weekday, _day in _own_visual_rows(ctx, key):
        grid[weekday][hour] += value
    best = (0, 0, 0)
    for weekday, row in enumerate(grid):
        for hour, value in enumerate(row):
            if value > best[0]:
                best = (value, weekday, hour)
    if not best[0]:
        return None
    label = "%s %02d 点 · %d 次" % (WEEK_NAMES[best[1]], best[2], best[0])
    return (float(best[0]), label, {"weekday": best[1], "hour": best[2]}, best[0])


def _own_ribbon(ctx: InsightContext, key: str):
    rows: Counter = Counter()
    for value, _hour, _weekday, day in _own_visual_rows(ctx, key):
        rows[day] += value
    if not rows:
        return None
    day, value = min(rows.items(), key=lambda kv: (-kv[1], kv[0]))
    label = "%s · %d 次" % (date_label(day), value)
    return (float(value), label, {"day": day, "days": len(rows)}, value)
