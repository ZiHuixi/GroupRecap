# -*- coding: utf-8 -*-
"""表情总览（11 项）：四类账本 / 构成比 / 渗透率 / 分时分布。

直接扫描已筛选的消息，四类数量按每次出现累计。全群与个人的时间统计
统一使用四类数量；消息下标始终是筛选后消息的下标。

四类口径（用户 m32290 定案）：
  * QQ 自带表情（face）：``NormalizedMessage.face_count``
  * 商城表情（market_face）：``market_face_count``
  * 表情包（sticker）：``sticker_count``
  * Unicode emoji：Unicode 切簇后的有效字形数量
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from ..people import write_people, write_projection

from ..context import InsightContext, date_label, ratio, register_item, weekday_of

from app.measure.toolkit.emoji import BW, FLAG_OK, clusters, norm
from .emoji import _by_key as _emoji_by_key
from ..projection import best_of, own_messages

#: 星期名（emoji.byWeek 的下标即周一=0）。
WEEK_NAMES = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
#: 四类的展示名（顺序与 emote.overview 的检查行一致）。
KIND_LABELS = (("face", "QQ 自带表情"), ("market", "商城表情"), ("sticker", "表情包"), ("emoji", "Unicode emoji"))


def _observations(ctx):
    cached = ctx._cache.get("emote.observations")
    if cached is not None:
        return cached
    rows = []
    for index, message in enumerate(ctx.messages):
        glyphs = []
        for cluster, kind in clusters(message.text or ""):
            glyph = norm(cluster)
            if glyph and glyph[0] not in BW and (kind != "flag" or FLAG_OK):
                glyphs.append(glyph)
        counts = {"face": message.face_count, "market": message.market_face_count,
                  "sticker": message.sticker_count, "emoji": len(glyphs)}
        if sum(counts.values()):
            rows.append((index, counts, glyphs))
    ctx._cache["emote.observations"] = rows
    return rows


def _four(ctx):
    return {kind: sum(counts[kind] for _, counts, _ in _observations(ctx)) for kind, _ in KIND_LABELS}


def _four_people(ctx):
    return {kind: len({ctx.keys[index] for index, counts, _ in _observations(ctx) if counts[kind] and ctx.keys[index]})
            for kind, _ in KIND_LABELS}


@register_item("emote.overview", layer="stats", native=True)
def _overview(ctx, out):
    counts, people = _four(ctx), _four_people(ctx)
    total = sum(counts.values())
    if not total:
        return
    out.group("main", ".", v=total)
    for kind, label in KIND_LABELS:
        out.detail("main", kind, v=counts[kind], x={"label": label, "people": people[kind], "share": ratio(counts[kind], total)})
    out.detail("main", "total", v=total, x={"label": "合计", "share": ratio(total, ctx.total)})
    out.facts("main", note="四类互斥计数，一条消息可以带多个表情")


@register_item("emote.mix", layer="stats", native=True)
def _mix(ctx, out):
    write_projection(ctx, out, lambda pid: _own_mix(ctx, pid), unit="次")
    counts = _four(ctx)
    if not sum(counts.values()):
        return
    for kind, label in KIND_LABELS:
        out.group("main", kind, v=counts[kind], x={"label": label})
    out.facts("main", note="四类表情合计 %d 次" % sum(counts.values()))


@register_item("emote.people", layer="stats", native=True)
def _people(ctx, out):
    write_projection(ctx, out, lambda pid: _own_people(ctx, pid), unit="类")
    people = _four_people(ctx)
    if not sum(people.values()):
        return
    total = len(ctx.per)
    for kind, label in KIND_LABELS:
        out.group("main", kind, v=people[kind], x={"label": label, "share": ratio(people[kind], total)})
    out.facts("main", note="分母是全部 %d 个发言人；同一个人可以使用多类表情" % total, people=total)


@register_item("emote.count", layer="stats", attach=True, native=True)
def _count(ctx: InsightContext, out) -> None:
    """按表情总数：四类加起来谁发得最多。"""

    emoji_by = _emoji_by_key(ctx)
    scored: Dict[str, Any] = {}
    for key, bucket in ctx.per.items():
        value = bucket.faces + bucket.market_faces + bucket.stickers
        value += sum(emoji_by.get(key, {}).values())
        if value > 0:
            scored[key] = float(value)
    write_people(ctx, out, scored, unit="次")
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    total = int(sum(scored.values()))
    out.facts("main", note="四类合计 %d 次（按稳定成员标识统计）" % total, total=positive_count)


@register_item("emote.bare", layer="stats", native=True)
def _bare(ctx, out):
    counts = Counter()
    for index, _, glyphs in _observations(ctx):
        if len(glyphs) == 1 and ctx.messages[index].text.strip() == glyphs[0]:
            counts[ctx.keys[index]] += 1
    if not counts:
        return
    total = sum(counts.values())
    out.group("main", ".", v=total, x={"people": len(counts), "share": ratio(total, ctx.total)})
    out.facts("main", byPerson=[{"pid": pid, "count": count} for pid, count in sorted(counts.items()) if pid],
              note="单个 Unicode emoji 裸发 %d 条（占全群 %.1f%%），%d 个人干过" % (total, ratio(total, ctx.total)*100, len(counts)))


@register_item("emote.multi", layer="stats", native=True)
def _multi(ctx, out):
    write_projection(ctx, out, lambda pid: _own_multi(ctx, pid), unit="条")
    repeats = mixed = 0
    for _, _, glyphs in _observations(ctx):
        if len(glyphs) >= 2:
            if len(set(glyphs)) == 1:
                repeats += 1
            else:
                mixed += 1
    if repeats+mixed:
        out.group("main", "repeat", v=repeats, x={"label": "同一个表情重复"})
        out.group("main", "mix", v=mixed, x={"label": "不同表情混搭"})
        out.facts("main", note="一条消息里 ≥2 个 Unicode emoji 的共 %d 条" % (repeats+mixed))


def _visual_rows(ctx, pid=None):
    for index, counts, _ in _observations(ctx):
        if pid is None or ctx.keys[index] == pid:
            day = ctx.days[index]
            yield sum(counts.values()), ctx.hours[index], weekday_of(day), day


def _time_counts(ctx, dimension, pid=None):
    counts = Counter()
    for value, hour, weekday, day in _visual_rows(ctx, pid):
        key = hour if dimension == "hour" else weekday if dimension == "week" else date_label(day)[:7] if dimension == "month" else day
        counts[key] += value
    return counts


def _time_distribution(ctx, out, dimension, personal_fn, keys, label_of):
    write_projection(ctx, out, lambda pid: personal_fn(ctx, pid), unit="次")
    counts = _time_counts(ctx, dimension)
    if not counts:
        return
    for key in keys(counts):
        out.group("main", str(key), v=counts[key], x={"label": label_of(key)})
    peak = min(counts, key=lambda key: (-counts[key], key))
    out.facts("main", note="四类表情逐次累计；最多的是 %s（%d 次）" % (label_of(peak), counts[peak]))


@register_item("emote.byHour", layer="stats", native=True)
def _by_hour(ctx, out):
    _time_distribution(ctx, out, "hour", _own_by_hour, lambda _: range(24), lambda hour: "%02d 点" % hour)


@register_item("emote.byMonth", layer="stats", native=True)
def _by_month(ctx, out):
    _time_distribution(ctx, out, "month", _own_by_month, lambda counts: sorted(counts), str)


@register_item("emote.byWeek", layer="stats", native=True)
def _by_week(ctx, out):
    _time_distribution(ctx, out, "week", _own_by_week, lambda _: range(7), lambda weekday: WEEK_NAMES[weekday])


@register_item("emote.heat", layer="stats", native=True)
def _heat(ctx, out):
    write_projection(ctx, out, lambda pid: _own_heat(ctx, pid), unit="次")
    counts = Counter()
    for value, hour, weekday, _ in _visual_rows(ctx):
        counts[weekday, hour] += value
    for (weekday, hour), count in counts.items():
        out.group("main", "%d:%02d" % (weekday, hour), v=count, x={"x": WEEK_NAMES[weekday], "y": "%02d 点" % hour})
    if counts:
        weekday, hour = min(counts, key=lambda key: (-counts[key], key))
        out.facts("main", note="四类表情逐次累计；最热的一格是 %s %02d 点（%d 次）" % (WEEK_NAMES[weekday], hour, counts[weekday, hour]))


@register_item("emote.ribbon", layer="stats", native=True)
def _ribbon(ctx, out):
    write_projection(ctx, out, lambda pid: _own_ribbon(ctx, pid), unit="次")
    counts = _time_counts(ctx, "day")
    if not counts:
        return
    for day in range(ctx.start_day, ctx.end_day+1):
        out.group("main", date_label(day), v=counts[day])
    out.facts("main", note="%d 天里共 %d 次表情（四类逐次累计）" % (ctx.day_count, sum(counts.values())))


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


def _own_time(ctx, pid, dimension, label_of, field):
    counts = _time_counts(ctx, dimension, pid)
    if not counts:
        return None
    key = min(counts, key=lambda key: (-counts[key], key))
    value = counts[key]
    return float(value), "%s · %d 次" % (label_of(key), value), {field: key, "total": sum(counts.values()), "buckets": len(counts)}, value


def _own_by_hour(ctx, pid):
    return _own_time(ctx, pid, "hour", lambda hour: "%02d 点" % hour, "hour")


def _own_by_month(ctx, pid):
    return _own_time(ctx, pid, "month", str, "month")


def _own_by_week(ctx, pid):
    return _own_time(ctx, pid, "week", lambda weekday: WEEK_NAMES[weekday], "weekday")


def _own_heat(ctx, pid):
    counts = Counter()
    for value, hour, weekday, _ in _visual_rows(ctx, pid):
        counts[weekday, hour] += value
    if not counts:
        return None
    weekday, hour = min(counts, key=lambda key: (-counts[key], key))
    value = counts[weekday, hour]
    return float(value), "%s %02d 点 · %d 次" % (WEEK_NAMES[weekday], hour, value), {"weekday": weekday, "hour": hour}, value


def _own_ribbon(ctx, pid):
    counts = _time_counts(ctx, "day", pid)
    if not counts:
        return None
    day = min(counts, key=lambda key: (-counts[key], key))
    value = counts[day]
    return float(value), "%s · %d 次" % (date_label(day), value), {"day": day, "days": len(counts)}, value
