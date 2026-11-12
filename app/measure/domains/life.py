# -*- coding: utf-8 -*-
"""H 生命周期（10 项）。"""

from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..people import write_projection

from ..context import (
    InsightContext,
    date_label,
    ratio,
    register_item,
)


def _month_series(ctx: InsightContext) -> List[Tuple[str, int]]:
    """自然月 YYYY-MM 与条数；跨年月份不合并。"""

    counts: Counter = Counter()
    for day in ctx.days:
        counts[date_label(day)[:7]] += 1
    return sorted(counts.items())


@register_item('life.cohort')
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


@register_item('life.phase')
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
