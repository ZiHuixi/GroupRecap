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

from typing import Any, Dict, List, Optional

from .base import (
    InsightContext,
    calendar_payload,
    dist_payload,
    pct,
    rank_payload,
    rank_rows,
    ratio,
    register_item,
    series_payload,
    stat_payload,
)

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


@register_item("emote.count", layer="stats", attach=True)
def _count(ctx: InsightContext) -> Optional[Dict[str, Any]]:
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
    rows = rank_rows(ctx, scored, unit="次", top=30)
    if not rows:
        return None
    total = int(sum(scored.values()))
    return rank_payload(rows, unit="次", note="四类合计 %d 次（Unicode emoji 按人名对齐）" % total, total=len(rows))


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

    points = _hour_points(ctx)
    if not points:
        return None
    peak = max(points, key=lambda point: point["value"])
    return dist_payload(points, unit="次", note="最多的是 %s（%s）" % (peak["x"], peak["display"]))


@register_item("emote.byMonth", layer="stats")
def _by_month(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """表情分月。"""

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
