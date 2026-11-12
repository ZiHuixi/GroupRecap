# -*- coding: utf-8 -*-
"""Time measurements write canonical facts directly through Emit."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..context import (
    InsightContext,
    hour_text,
    js_divergence,
    pct,
    ratio,
    register_item,
    _month_of_day,
)
from ..projection import own_indices
from ..people import write_projection



def _densest_window(counts: Counter) -> Tuple[int, int, int]:
    """在分钟桶上滑 15 分钟窗口，返回 (条数, 起始分钟, 结束分钟)。

    窗口首末桶的时间跨度要求 ≤30 分钟（「真的连续一刻钟」），取条数最大的一段。
    群级与个人台账共用这一条算法，避免两处口径漂移。
    """

    if not counts:
        return 0, 0, 0
    minutes = sorted(counts)
    best = (0, 0, 0)
    left = 0
    acc = 0
    for right, minute in enumerate(minutes):
        acc += counts[minute]
        while minutes[right] - minutes[left] > 30:
            acc -= counts[minutes[left]]
            left += 1
        if minutes[right] - minutes[left] <= 15 and acc > best[0]:
            best = (acc, minutes[left], minutes[right])
    return best


@register_item('time.golden')
def _golden(ctx: InsightContext, out) -> None:
    """全群最密集的 15 分钟是哪一段。

    做法：按分钟分桶后滑 15 分钟窗口，要求窗口首末桶的时间跨度 ≤30 分钟
    （「真的连续一刻钟」），取条数最大的一段。为什么不是直接取 15 个相邻分钟桶：
    群里常有「某分钟 24 条、前后各空 40 分钟」的爆发，那种窗口不叫黄金一刻钟。
    """

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    write_projection(ctx, out, lambda key: _own_golden(ctx, key), unit="条")
    if not ctx.minute_counts:
        return None
    best = _densest_window(ctx.minute_counts)  # (条数, 起始分钟, 结束分钟)
    count, start_minute, end_minute = best
    if count <= 0:
        return None
    start_ms = start_minute * 60_000
    end_ms = end_minute * 60_000 + 59_999
    out.group("main", ".", v=count, d="%d 条" % count,
              x={"ts": start_ms, "time": hour_text(start_ms),
                 "text": "%s – %s" % (hour_text(start_ms), hour_text(end_ms)[-5:])})
    out.facts("main", note="窗口首末时间跨度不超过 30 分钟，只数真正连续的 15 分钟")


def _own_golden(ctx: InsightContext, key: str) -> Optional[Tuple[int, str, Dict[str, Any]]]:
    """个人版黄金 15 分钟：他自己最密集的一刻钟。"""

    best = _densest_window(ctx.minute_counts_of(key))
    count, start_minute, end_minute = best
    if count <= 0:
        return None
    start_ms = start_minute * 60_000
    end_ms = end_minute * 60_000 + 59_999
    text = "%s – %s" % (hour_text(start_ms), hour_text(end_ms)[-5:])
    return count, text, {"start": start_minute, "count": int(count)}


@register_item('time.allNight')
def _all_night(ctx: InsightContext, out) -> None:
    """熬夜代价：熬到 0–5 点的那一天，第二天是不是话变少了。

    对照取「前一天」而不是「次日再比一次」：深夜发言本身会把次日条数抬起来
    （人还在线），拿前一天做基准才能抵掉这个偏差。
    """

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    write_projection(ctx, out, lambda key: _own_all_night(ctx, key), unit="", fmt=lambda v: pct(v), min_n=ctx.param('threshold.time.night_min_days'))
    totals = ctx.day_totals
    if not totals:
        return None
    #: 「这一天有没有 0–5 点的发言」只能靠 hour + day 的组合判断，上下文里
    #: 存了每条消息的 hour 与 day，所以直接扫一遍（8 万条 <10ms）。
    after_sum = 0
    before_sum = 0
    night_flags: Dict[Any, int] = defaultdict(int)
    for index, day in enumerate(ctx.days):
        hour = ctx.hours[index]
        if ctx.in_night(hour):
            night_flags[day] += 1
    if not night_flags:
        return None
    for day in night_flags:
        after_sum += totals.get(day + 1, 0)
        before_sum += totals.get(day - 1, 0)
    days_counted = len(night_flags)
    after_avg = after_sum / days_counted
    before_avg = before_sum / days_counted
    delta = ratio(after_avg - before_avg, before_avg) if before_avg else 0.0
    out.group("main", "left", v=round(after_avg, 1), d="%.1f 条" % after_avg, x={"label": "熬夜日的次日"})
    out.group("main", "right", v=round(before_avg, 1), d="%.1f 条" % before_avg, x={"label": "熬夜日的前一天"})
    out.facts("main", delta="%+.1f%%" % (delta * 100.0),
              note="%d 个「有深夜（%d–%d 点，终点不含）发言」的日子；对照取前一天，避开深夜发言抬高次日的偏差" %
              (days_counted, ctx.param("night.start_hour"), ctx.param("night.end_hour")))


def _own_all_night(ctx: InsightContext, key: str) -> Optional[Tuple[Any, Optional[str], Optional[Dict[str, Any]], Optional[int]]]:
    """个人版熬夜代价：他自己的「熬夜日次日 vs 前一天」条数变化率。"""

    counts = ctx.day_by_key.get(key) or {}
    night_days = set()
    for index in own_indices(ctx, key):
        if ctx.in_night(ctx.hours[index]):
            night_days.add(ctx.days[index])
    if not night_days:
        return None
    after_sum = 0
    before_sum = 0
    for day in night_days:
        after_sum += counts.get(day + 1, 0)
        before_sum += counts.get(day - 1, 0)
    days = len(night_days)
    after_avg = after_sum / float(days)
    before_avg = before_sum / float(days)
    delta = ratio(after_avg - before_avg, before_avg) if before_avg else 0.0
    text = "熬夜后 %.1f 条 → 前一天 %.1f 条" % (after_avg, before_avg)
    return round(delta, 4), text, {"nights": days, "after": round(after_avg, 1), "before": round(before_avg, 1)}, days


@register_item('time.drift')
def _drift(ctx: InsightContext, out) -> None:
    """月度作息漂移：每月 24 维分布归一化后，算相邻月的 JS 散度。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    write_projection(ctx, out, lambda key: _own_drift(ctx, key), unit="", fmt=lambda v: "%.3f" % v, min_n=ctx.param('threshold.time.drift_min_months'))
    by_month: Dict[int, List[int]] = defaultdict(lambda: [0] * 24)
    for index, hour in enumerate(ctx.hours):
        by_month[_month_of_day(ctx.days[index])][hour] += 1
    months = sorted(by_month)
    if len(months) < 2:
        return None
    for pos in range(1, len(months)):
        value = js_divergence(by_month[months[pos - 1]], by_month[months[pos]])
        key = "%02d→%02d 月" % (months[pos - 1], months[pos])
        out.group("main", key, v=round(value, 4), d="%.3f" % value, x={"x": key})
    out.facts("main", note="JS 散度：0 表示两个月作息一模一样，越大越漂；实测 0.14–0.62", axis="x")


def _own_drift(ctx: InsightContext, key: str) -> Optional[Tuple[Any, Optional[str], Optional[Dict[str, Any]], Optional[int]]]:
    """个人版作息漂移：他自己相邻月的 JS 散度取平均，d 记漂得最狠的那次。"""

    by_month: Dict[int, List[int]] = defaultdict(lambda: [0] * 24)
    for index in own_indices(ctx, key):
        by_month[_month_of_day(ctx.days[index])][ctx.hours[index]] += 1
    months = sorted(by_month)
    if len(months) < ctx.param('threshold.time.drift_min_months'):
        return None
    total = 0.0
    worst = (0.0, months[0])
    for pos in range(1, len(months)):
        value = js_divergence(by_month[months[pos - 1]], by_month[months[pos]])
        total += value
        if value > worst[0]:
            worst = (value, months[pos])
    average = total / float(len(months) - 1)
    text = "最漂 %02d 月（%.3f）" % (worst[1], worst[0])
    return round(average, 4), text, {"months": len(months), "worst": round(worst[0], 4)}, len(months)
