# -*- coding: utf-8 -*-
"""H 生命周期（10 项）。"""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..people import write_projection

from ..context import (
    InsightContext,
    date_label,
    dist_payload,
    local_day,
    median,
    quantile,
    ratio,
    register_item,
)

from ..projection import (
    hand,
    own_indices,
)

def _month_series(ctx: InsightContext) -> List[Tuple[str, int]]:
    """自然月 YYYY-MM 与条数；跨年月份不合并。"""

    counts: Counter = Counter()
    for day in ctx.days:
        counts[date_label(day)[:7]] += 1
    return sorted(counts.items())


@register_item("life.curve", layer="stats", native=True)
def _curve(ctx: InsightContext, out) -> None:
    """每日条数及七日滑动均值，完整日期作为身份。"""
    write_projection(ctx, out, lambda key: _own_curve(ctx, key), unit="条")
    if not ctx.day_totals or ctx.day_count <= 0:
        return
    values = [ctx.day_totals.get(ctx.start_day + offset, 0) for offset in range(ctx.day_count)]
    for index, value in enumerate(values):
        chunk = values[max(0, index - 6):index + 1]
        out.group("main", date_label(ctx.start_day + index), v=value, x={"label": round(sum(chunk) / len(chunk), 2)})
    peak = max(values)
    low = min(value for value in values if value > 0) if any(values) else 0
    out.facts("main", note="峰值 %s %d 条、最冷清 %d 条；纵轴是每日条数，label 是 7 日滑动均值" % (date_label(ctx.start_day + values.index(peak)), peak, low))


@register_item("life.activePeople", layer="stats", native=True)
def _active_people(ctx: InsightContext, out) -> None:
    """按完整日期记录每日开口人数。"""
    write_projection(ctx, out, lambda key: _own_active_people(ctx, key), unit="天")
    if not ctx.day_people or ctx.day_count <= 0:
        return
    values = [len(ctx.day_people.get(ctx.start_day + offset) or ()) for offset in range(ctx.day_count)]
    for index, value in enumerate(values):
        out.group("main", date_label(ctx.start_day + index), v=value)
    nonzero = [value for value in values if value > 0]
    out.facts("main", note="每日开口人数：中位 %d、最高 %d、最低（有人的日子）%d" % (median(nonzero) if nonzero else 0, max(values), min(nonzero) if nonzero else 0))


@register_item("life.concentration", layer="stats", native=True)
def _concentration(ctx: InsightContext, out) -> None:
    """每日发言集中度和个人在活跃日的平均份额。"""
    write_projection(ctx, out, lambda key: _own_concentration(ctx, key), unit="")
    shares = []
    for day, counts in ctx.day_key_counts.items():
        total = sum(counts.values())
        if total < 10:
            continue
        ordered = sorted(counts.values(), reverse=True)
        top = max(1, int(round(len(ordered) * .2)))
        share = ratio(sum(ordered[:top]), total)
        shares.append(share)
        out.group("main", date_label(day), v=round(share * 100.0, 2), x={"label": total})
    if shares:
        out.facts("main", note="只算当天 ≥10 条的日子；前 20%% 的人占当天条数的比例中位 %.1f%%" % (median(shares) * 100.0))


@register_item("life.silence", layer="stats", native=True)
def _silence(ctx: InsightContext, out) -> None:
    """最长相邻消息间隔，身份和时间保持类型化引用。"""
    write_projection(ctx, out, lambda key: _own_silence(ctx, key), unit="小时")
    threshold = ctx.param("threshold.life.silence_seconds")
    gaps = [(ctx.ts[index] - ctx.ts[index - 1], index) for index in range(1, ctx.n)
            if ctx.ts[index] - ctx.ts[index - 1] >= threshold * 1000]
    if not gaps:
        return
    longest, at = max(gaps, key=lambda item: item[0])
    hours = longest / 3_600_000.0
    out.group("main", ".", v=round(hours, 2), d="%.1f 小时" % hours if hours < 48 else "%.1f 天" % (hours / 24.0),
              x={"pid": ctx.keys[at], "sourcePid": ctx.keys[at - 1], "ts": ctx.ts[at - 1], "end_ts": ctx.ts[at]})
    out.facts("main", note="相邻两条消息间隔 ≥%g 小时的段：共 %d 段" % (threshold / 3600, len(gaps)))


@register_item("life.revival", layer="stats", native=True)
def _revival(ctx: InsightContext, out) -> None:
    """救活者及其救活次数、累计沉默时长和最长间隔。"""
    write_projection(ctx, out, lambda key: _own_revival(ctx, key), unit="次")
    threshold = ctx.param("threshold.life.silence_seconds")
    revived, total_hours = Counter(), Counter()
    longest = {}
    gaps = 0
    for index in range(1, ctx.n):
        gap = ctx.ts[index] - ctx.ts[index - 1]
        if gap < threshold * 1000:
            continue
        gaps += 1
        key = ctx.keys[index]
        if not key:
            continue
        hours = gap / 3_600_000.0
        revived[key] += 1
        total_hours[key] += hours
        longest[key] = max(longest.get(key, 0), hours)
    for pid, value in revived.items():
        key = hashlib.sha256(pid.encode("utf8")).hexdigest()[:24]
        out.group("main", key, v=value, d="%d 次 · 最长 %.1f 小时" % (value, longest[pid]),
                  x={"from": pid, "longestHours": longest[pid], "hours": round(total_hours[pid], 1)})
    if revived:
        out.facts("main", note="每次 ≥%g 小时的沉默之后，第一个开口的人计 1 次；共 %d 次沉默。to 是这个人救活过的最长一段沉默" % (threshold / 3600, gaps))


@register_item("life.span", layer="stats", attach=True)
def _span(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """第一次说话的人，多少天后还在说。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_span(ctx, key), unit="天")

    if not ctx.day_by_key:
        return None
    span = ctx.day_count
    if span <= 0:
        return None
    values: List[int] = []
    one_day = 0
    for key, days in ctx.day_by_key.items():
        first = min(days)
        last = max(days)
        length = last - first + 1
        values.append(length)
        if length <= 1:
            one_day += 1
    if not values:
        return None
    bins: List[Dict[str, Any]] = []
    edges = (1, 7, 30, 90, 180, 365, 10 ** 9)
    labels = ("只活跃 1 天", "1–7 天", "8–30 天", "31–90 天", "91–180 天", "181–365 天", "一年以上")
    for label, left, right in zip(labels, edges[:-1], edges[1:]):
        value = sum(1 for item in values if left <= item < right)
        bins.append(
            {
                "label": label,
                "value": value,
                "display": "%d 人 · %.1f%%" % (value, ratio(value, len(values)) * 100.0),
            }
        )
    note = "活跃跨度 = 末次发言 − 首次发言；p50 %.0f 天、只活跃一天的有 %d 人" % (
        quantile([float(item) for item in values], 0.5),
        one_day,
    )
    return dist_payload(bins, unit="人", note=note)


@register_item("life.halfLife", layer="stats", attach=True)
def _half_life(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """一半活跃的人多久换一批。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_half_life(ctx, key), unit="天")

    if not ctx.per:
        return None
    tail_day = ctx.end_day
    values: List[float] = []
    for key, bucket in ctx.per.items():
        if not bucket.last_ts:
            continue
        last_day = local_day(bucket.last_ts)
        values.append(float(tail_day - last_day))
    if not values:
        return None
    bins: List[Dict[str, Any]] = []
    edges = (1, 7, 30, 90, 180, 10 ** 9)
    labels = ("最后一天还在", "1–7 天前", "8–30 天前", "31–90 天前", "91–180 天前", "半年以上没说话")
    for label, left, right in zip(labels, edges[:-1], edges[1:]):
        value = sum(1 for item in values if left <= item < right)
        bins.append(
            {
                "label": label,
                "value": value,
                "display": "%d 人 · %.1f%%" % (value, ratio(value, len(values)) * 100.0),
            }
        )
    quiet = sum(1 for item in values if item > ctx.param('threshold.life.half_life_days'))
    note = "末次发言距数据末尾的天数：中位 %.0f 天；超过 %d 天没说话的有 %d 人" % (
        median(values),
        ctx.param('threshold.life.half_life_days'),
        quiet,
    )
    return dist_payload(bins, unit="人", note=note)


@register_item("life.monthlyPeople", layer="stats", native=True)
def _monthly_people(ctx: InsightContext, out) -> None:
    """自然月的开口人数，跨年月份保持独立。"""
    write_projection(ctx, out, lambda key: _own_monthly_people(ctx, key), unit="个月")
    by_month = defaultdict(set)
    for index, day in enumerate(ctx.days):
        if ctx.keys[index]:
            by_month[date_label(day)[:7]].add(ctx.keys[index])
    for month, keys in by_month.items():
        out.group("main", month, v=len(keys))
    if by_month:
        sizes = [len(keys) for keys in by_month.values()]
        out.facts("main", note="每月开口的人数：最高 %d 人、最低 %d 人" % (max(sizes), min(sizes)))


@register_item("life.cohort", layer="stats", native=True)
def _cohort(ctx: InsightContext, out) -> None:
    """按首次发言分三批，保留各批完整统计。"""
    write_projection(ctx, out, lambda key: _own_cohort(ctx, key), fmt=lambda value: "%+.0f%%" % value)
    ordered = sorted(ctx.day_by_key, key=lambda key: (min(ctx.day_by_key[key]), ctx.sort_key(key)))
    size = len(ordered) // 3
    if size <= 0:
        return
    groups = (("left", "早期", ordered[:size]), ("middle", "中期", ordered[size:size * 2]), ("right", "晚期", ordered[size * 2:]))
    averages = {}
    for row_id, label, keys in groups:
        total = sum(ctx.count_of(key) for key in keys)
        people = len(keys)
        chars = sum(ctx.per[key].chars for key in keys)
        night = sum(ctx.per[key].nights for key in keys)
        averages[row_id] = round(total / people, 1)
        out.group("main", row_id, v=total, d="%d 人 / %d 条 / 人均 %.0f 条" % (people, total, total / people),
                  x={"label": label, "people": people, "average": averages[row_id], "averageChars": round(chars / people, 1), "nightShare": round(ratio(night, total) * 100.0, 1)})
    out.facts("main", delta="人均 %.0f → %.0f 条" % (averages["left"], averages["right"]),
              note="按首次发言日排序均分三段（每段约 1/3 的人），对比最早与最晚那批的行为差异；中期那批人均 %.0f 条作参照" % averages["middle"])


@register_item("life.phase", layer="stats", native=True)
def _phase(ctx: InsightContext, out) -> None:
    """自然月的活跃度环比变化及拐点。"""
    write_projection(ctx, out, lambda key: _own_phase(ctx, key), unit="%")
    series = _month_series(ctx)
    if len(series) < ctx.param("threshold.life.phase_min_points"):
        return
    values = [float(value) for month, value in series]
    changes = [0.0] + [ratio(values[index] - values[index - 1], values[index - 1] or 1) for index in range(1, len(values))]
    deviation = (sum(value ** 2 for value in changes) / len(changes)) ** .5
    threshold = max(ctx.param("threshold.life.phase_min_change"), 2.0 * deviation)
    turning = 0
    for index, (month, value) in enumerate(series):
        change = round(changes[index] * 100.0, 1)
        is_turning = abs(change) / 100.0 >= threshold
        turning += is_turning
        out.group("main", month, v=value, x={"label": "环比 %+.1f%%" % (changes[index] * 100.0), "change": change, "turning": is_turning})
    out.facts("main", threshold=threshold, note="每月条数环比变化率超过 %.0f%% 的位置算拐点：%d 个（阈值取 2 倍标准差与 %.0f%% 中的大者）" % (threshold * 100.0, turning, ctx.param("threshold.life.phase_min_change") * 100.0))


# ---------------------------------------------------------------- 个人投影
# 这一域十项都是「群的生命周期」形状。个人版一律换成同一个问题：
# 「他自己的活跃轨迹长什么样」，仍是一个可排序标量进 v。


def _own_curve(ctx: InsightContext, key: str):
    """他自己的活跃曲线：哪天发得最多。"""

    days = ctx.day_by_key.get(key) or {}
    if not days:
        return 0.0, "", None, 0
    best_day, peak = max(days.items(), key=lambda item: (item[1], -item[0]))
    label = "%s · %d 条" % (date_label(best_day), peak)
    return float(peak), label, {"day": best_day, "days": len(days)}, int(sum(days.values()))


def _own_active_people(ctx: InsightContext, key: str):
    """他自己开口过多少天（群级数的是「每天几个人」，个人版数「他把多少天点亮了」）。"""

    days = ctx.day_by_key.get(key) or {}
    if not days:
        return 0.0, "", None, 0
    label = "开口 %d 天（数据共 %d 天）" % (len(days), ctx.day_count)
    return float(len(days)), label, {"days": len(days), "span": ctx.day_count}, len(days)


def _own_concentration(ctx: InsightContext, key: str):
    """他自己在「他开口的那些天」里占当天的份额。"""

    days = ctx.day_by_key.get(key) or {}
    if not days:
        return 0.0, "", None, 0
    shares = []
    for day, mine in days.items():
        total = sum((ctx.day_key_counts.get(day) or {}).values())
        if total > 0:
            shares.append(ratio(mine, total))
    if not shares:
        return 0.0, "", None, 0
    value = sum(shares) / len(shares)
    label = "他开口的日子平均占 %.1f%%" % (value * 100.0)
    return round(value, 4), label, {"days": len(shares)}, len(shares)


def _own_silence(ctx: InsightContext, key: str):
    """他自己最长的一段沉默：相邻两条消息的最大间隔。"""

    indices = own_indices(ctx, key)
    if len(indices) < 2:
        return 0.0, "", None, 0
    gaps = []
    for position in range(1, len(indices)):
        gap = ctx.ts[indices[position]] - ctx.ts[indices[position - 1]]
        gaps.append(gap)
    longest = max(gaps)
    hours = longest / 3_600_000.0
    label = "%.1f 小时" % hours if hours < 48 else "%.1f 天" % (hours / 24.0)
    return round(hours, 2), label, {"gaps": len(gaps), "hours": round(hours, 2)}, len(gaps)


def _own_revival(ctx: InsightContext, key: str):
    """他自己救活过几次沉默（群安静 ≥12 小时后他第一个开口）。"""

    revived = 0
    longest = 0.0
    for index in range(1, ctx.n):
        if ctx.keys[index] != key:
            continue
        gap = ctx.ts[index] - ctx.ts[index - 1]
        if gap < ctx.param("threshold.life.silence_seconds") * 1000:
            continue
        revived += 1
        hours = gap / 3_600_000.0
        if hours > longest:
            longest = hours
    if not revived:
        return 0.0, "", None, 0
    label = "救活 %d 次沉默，最长 %.1f 小时" % (revived, longest)
    return float(revived), label, {"times": revived, "hours": round(longest, 1)}, revived


def _own_span(ctx: InsightContext, key: str):
    """他自己的活跃跨度：末次发言 − 首次发言（含首末两天）。"""

    days = ctx.day_by_key.get(key) or {}
    if not days:
        return 0.0, "", None, 0
    keys = list(days)
    length = max(keys) - min(keys) + 1
    label = "%s → %s · %d 天" % (date_label(min(keys)), date_label(max(keys)), length)
    return float(length), label, {"first": min(keys), "last": max(keys)}, length


def _own_half_life(ctx: InsightContext, key: str):
    """他自己距数据末尾多少天没说话（越大越像已经走了）。"""

    days = ctx.day_by_key.get(key) or {}
    if not days:
        return 0.0, "", None, 0
    last = max(days)
    quiet = ctx.end_day - last
    label = "最后一次 %s，距今 %d 天" % (date_label(last), quiet)
    return float(quiet), label, {"last": last, "end": ctx.end_day}, quiet


def _own_monthly_people(ctx: InsightContext, key: str):
    """他自己活跃过多少个月（群级数每月几个人，个人版数他跨了几个月）。"""

    days = ctx.day_by_key.get(key) or {}
    if not days:
        return 0.0, "", None, 0
    months = {date_label(day)[:7] for day in days}
    label = "跨 %d 个月" % len(months)
    return float(len(months)), label, {"months": len(months)}, len(months)


def _own_cohort(ctx: InsightContext, key: str):
    """他和「同批人」的人均条数比：正数说明他比同批更话多。"""

    start = min(ctx.day_by_key.get(key) or [0])
    if not start:
        return 0.0, "", None, 0
    ordered = sorted(ctx.day_by_key, key=lambda item: (min(ctx.day_by_key[item]), ctx.sort_key(item)))
    size = len(ordered) // 3
    if size <= 0:
        return 0.0, "", None, 0
    groups = (ordered[:size], ordered[size:size * 2], ordered[size * 2:])
    cohort = groups[-1]
    for group in groups:
        if key in group:
            cohort = group
            break
    if not cohort:
        return 0.0, "", None, 0
    people = len(cohort) or 1
    average = sum(ctx.count_of(item) for item in cohort) / float(people)
    mine = float(ctx.count_of(key))
    delta = ratio(mine - average, average) if average else 0.0
    label = "他 %d 条 / 同批人均 %.0f 条" % (int(mine), average)
    return round(delta * 100.0, 1), label, {"mine": int(mine), "cohort": round(average, 1), "people": people}, int(mine)


def _own_phase(ctx: InsightContext, key: str):
    """他自己的月度起伏：相邻月条数变化率最大的那一次。"""

    days = ctx.day_by_key.get(key) or {}
    if not days:
        return 0.0, "", None, 0
    months: Counter = Counter()
    for day, count in days.items():
        months[date_label(day)[:7]] += int(count)
    if len(months) < 2:
        return 0.0, "", None, 0
    ordered = sorted(months.items())
    worst = 0.0
    worst_pair = (ordered[0][0], ordered[-1][0])
    for position in range(1, len(ordered)):
        before = float(ordered[position - 1][1] or 1)
        change = ratio(float(ordered[position][1]) - before, before)
        if abs(change) > abs(worst):
            worst = change
            worst_pair = (ordered[position - 1][0], ordered[position][0])
    label = "%s → %s 变化 %+.0f%%" % (worst_pair[0], worst_pair[1], worst * 100.0)
    return round(worst * 100.0, 1), label, {"from": worst_pair[0], "to": worst_pair[1], "months": len(months)}, len(months)
