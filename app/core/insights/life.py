# -*- coding: utf-8 -*-
"""H 生命周期（10 项）。"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .base import (
    InsightContext,
    _month_of_day,
    compare_payload,
    date_label,
    day_label,
    dist_payload,
    entropy,
    fmt_num,
    local_day,
    median,
    pairs_payload,
    pct,
    quantile,
    rank_payload,
    rank_rows,
    ratio,
    record_payload,
    register_item,
    series_payload,
    sample_min,
)

#: 相邻两条消息隔多久算「群沉默了」（§1.12 第 084 项：12 小时）。
SILENCE_SECONDS = 12 * 3600

#: 「半衰期」：末次发言距数据末尾多少天，超过这个天数算「已经走了」。
HALF_LIFE_DAYS = 30

#: 阶段拐点最少要有这么多个观测点（10 个月的样本做拐点不可信）。
#: 8 个月已经能看出「先高后低」这类阶段差，再少就纯噪声。
PHASE_MIN_POINTS = 8

#: 拐点的最小环比变化率（低于 20% 的波动不算转折，避免把每个月都标成拐点）。
PHASE_MIN_CHANGE = 0.20


def _month_series(ctx: InsightContext) -> List[Tuple[int, int]]:
    """「(月份, 条数)」按月份升序。"""

    counts: Counter = Counter()
    for day in ctx.days:
        counts[_month_of_day(day)] += 1
    return sorted(counts.items())


@register_item("life.curve", layer="stats")
def _curve(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """每一天发了多少条，一眼看出群的起伏。"""

    if not ctx.day_totals:
        return None
    span = ctx.day_count
    if span <= 0:
        return None
    values = [ctx.day_totals.get(ctx.start_day + offset, 0) for offset in range(span)]
    #: 7 日滑动均值（补零之后再滑，否则首尾会被抬高）。
    smoothed: List[float] = []
    window = 7
    for index in range(len(values)):
        left = max(0, index - window + 1)
        chunk = values[left:index + 1]
        smoothed.append(round(sum(chunk) / len(chunk), 2))
    points = [
        {"x": day_label(ctx.start_day + offset), "y": values[offset], "label": smoothed[offset]}
        for offset in range(span)
    ]
    peak = max(values)
    peak_day = ctx.start_day + values.index(peak)
    low = min(value for value in values if value > 0) if any(values) else 0
    note = "峰值 %s %d 条、最冷清 %d 条；纵轴是每日条数，label 是 7 日滑动均值" % (
        date_label(peak_day),
        peak,
        low,
    )
    return series_payload(points, unit="条", note=note, axis="x")


@register_item("life.activePeople", layer="stats")
def _active_people(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """每天有多少人开口，数人不数条。"""

    if not ctx.day_people:
        return None
    span = ctx.day_count
    if span <= 0:
        return None
    values = [len(ctx.day_people.get(ctx.start_day + offset) or ()) for offset in range(span)]
    points = [
        {"x": day_label(ctx.start_day + offset), "y": values[offset]}
        for offset in range(span)
    ]
    nonzero = [value for value in values if value > 0]
    note = "每日开口人数：中位 %d、最高 %d、最低（有人的日子）%d" % (
        median(nonzero) if nonzero else 0,
        max(values) if values else 0,
        min(nonzero) if nonzero else 0,
    )
    return series_payload(points, unit="人", note=note, axis="x")


@register_item("life.concentration", layer="stats")
def _concentration(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """每天说话的人里，前 20%% 占了多少条。"""

    if not ctx.day_key_counts:
        return None
    span = ctx.day_count
    if span <= 0:
        return None
    points: List[Dict[str, Any]] = []
    shares: List[float] = []
    for offset in range(span):
        day = ctx.start_day + offset
        #: `day_key_counts` 是「天 → {人: 条数}」；`day_by_key` 是按人索引的，用错永远是空。
        counts = ctx.day_key_counts.get(day) or {}
        total = sum(counts.values())
        if total < 10:
            continue
        ordered = sorted(counts.values(), reverse=True)
        top = max(1, int(round(len(ordered) * 0.2)))
        share = ratio(sum(ordered[:top]), total)
        shares.append(share)
        points.append({"x": day_label(day), "y": round(share * 100.0, 2), "label": total})
    if not points:
        return None
    note = "只算当天 ≥10 条的日子；前 20%% 的人占当天条数的比例中位 %.1f%%" % (
        median(shares) * 100.0,
    )
    return series_payload(points, unit="%", note=note, axis="x")


@register_item("life.silence", layer="stats")
def _silence(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """连续多少天没人说话，最长一次多久。"""

    if ctx.n < 2:
        return None
    gaps: List[Tuple[int, int]] = []
    for index in range(1, ctx.n):
        gap = ctx.ts[index] - ctx.ts[index - 1]
        if gap >= SILENCE_SECONDS * 1000:
            gaps.append((gap, index))
    if not gaps:
        return None
    longest, at = max(gaps, key=lambda item: item[0])
    before = ctx.keys[at - 1]
    after = ctx.keys[at]
    #: longest 是毫秒差，小时数要除 3_600_000；除 3600 会报成 1000 倍（两天的沉默显示 48000 小时）。
    hours = longest / 3_600_000.0
    note = "相邻两条消息间隔 ≥%d 小时的段：共 %d 段" % (SILENCE_SECONDS // 3600, len(gaps))
    return record_payload(
        round(hours, 2),
        "%.1f 小时" % hours if hours < 48 else "%.1f 天" % (hours / 24.0),
        who=ctx.name_of(after),
        ts=ctx.ts[at - 1],
        text="%s → %s" % (ctx.name_of(before), ctx.name_of(after)),
        unit="小时",
        note=note,
    )


@register_item("life.revival", layer="stats")
def _revival(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """沉默很久之后谁第一个把群救活。"""

    if ctx.n < 2:
        return None
    #: 这一项是**配对**：救活者 ↔ 他救活的那段沉默。
    #: 沉默段不是人，所以 to 字段放的是「这段沉默多久」——与 cross.cardCrowd 的写法一致。
    revived: Counter = Counter()
    longest: Dict[str, float] = {}
    total_hours: Counter = Counter()
    gaps = 0
    for index in range(1, ctx.n):
        gap = ctx.ts[index] - ctx.ts[index - 1]
        if gap < SILENCE_SECONDS * 1000:
            continue
        gaps += 1
        key = ctx.keys[index]
        if not key:
            continue
        hours = gap / 3_600_000.0
        revived[key] += 1
        total_hours[key] += hours
        if hours > longest.get(key, 0.0):
            longest[key] = hours
    if not revived:
        return None
    rows: List[Dict[str, Any]] = []
    ordered = sorted(revived.items(), key=lambda kv: (-kv[1], ctx.sort_key(kv[0])))
    for index, (key, value) in enumerate(ordered[:20]):
        rows.append(
            {
                "rank": index + 1,
                "from": key,
                "fromName": ctx.name_of(key),
                "to": "%.1f 小时" % longest[key],
                "toName": "%.1f 小时" % longest[key],
                "value": value,
                "display": "%d 次 · 最长 %.1f 小时" % (value, longest[key]),
                "hours": round(total_hours[key], 1),
            }
        )
    note = "每次 ≥%d 小时的沉默之后，第一个开口的人计 1 次；共 %d 次沉默。to 是这个人救活过的最长一段沉默" % (
        SILENCE_SECONDS // 3600,
        gaps,
    )
    return pairs_payload(rows, unit="次", note=note)


@register_item("life.span", layer="stats", attach=True)
def _span(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """第一次说话的人，多少天后还在说。"""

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
    quiet = sum(1 for item in values if item > HALF_LIFE_DAYS)
    note = "末次发言距数据末尾的天数：中位 %.0f 天；超过 %d 天没说话的有 %d 人" % (
        median(values),
        HALF_LIFE_DAYS,
        quiet,
    )
    return dist_payload(bins, unit="人", note=note)


@register_item("life.monthlyPeople", layer="stats")
def _monthly_people(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """按月看人数，不看条数。"""

    by_month: Dict[int, set] = defaultdict(set)
    for index, day in enumerate(ctx.days):
        key = ctx.keys[index]
        if key:
            by_month[_month_of_day(day)].add(key)
    if not by_month:
        return None
    points = [
        {"x": "%02d 月" % (month + 1), "y": len(keys)}
        for month, keys in sorted(by_month.items())
    ]
    note = "每月开口的人数：最高 %d 人、最低 %d 人" % (
        max(point["y"] for point in points),
        min(point["y"] for point in points),
    )
    return series_payload(points, unit="人", note=note, axis="x")


@register_item("life.cohort", layer="stats")
def _cohort(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """建群就在的人和后来加入的人，行为差多少。"""

    if not ctx.per:
        return None
    first_days = sorted({min(days) for days in ctx.day_by_key.values() if days})
    if not first_days:
        return None
    #: 按首次发言日排序，均分三段（老 / 中 / 新），各取约 1/3 的人。
    ordered = sorted(ctx.day_by_key.keys(), key=lambda key: (min(ctx.day_by_key[key]), ctx.sort_key(key)))
    size = len(ordered) // 3
    if size <= 0:
        return None
    groups = {
        "早期": ordered[:size],
        "中期": ordered[size:size * 2],
        "晚期": ordered[size * 2:],
    }
    rows: Dict[str, Dict[str, Any]] = {}
    for name, keys in groups.items():
        total = sum(ctx.count_of(key) for key in keys)
        people = len(keys) or 1
        chars = sum(ctx.per[key].chars for key in keys)
        night = sum(ctx.per[key].nights for key in keys)
        row = {
            "label": name,
            "value": total,
            "display": "%d 人 / %d 条 / 人均 %.0f 条" % (people, total, total / people),
            "people": people,
            "average": round(total / people, 1),
            "averageChars": round(chars / people, 1),
            "nightShare": round(ratio(night, total) * 100.0, 1),
        }
        rows[name] = row
    early = rows["早期"]
    late = rows["晚期"]
    delta = "人均 %.0f → %.0f 条" % (early["average"], late["average"])
    note = "按首次发言日排序均分三段（每段约 1/3 的人），对比最早与最晚那批的行为差异"
    middle = rows["中期"]
    note = note + "；中期那批人均 %.0f 条作参照" % middle["average"]
    return compare_payload(early, late, unit="条", note=note, delta=delta)


@register_item("life.phase", layer="stats")
def _phase(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """群的活跃度有没有明显的阶段性转折。"""

    series = _month_series(ctx)
    if len(series) < PHASE_MIN_POINTS:
        return None
    values = [float(value) for _month, value in series]
    #: 拐点判据用**环比变化率**而不是绝对条数：绝对条数的标准差会被群的规模放大，
    #: 规模越大越难触发（本群 300 天 / 10 个月时 2 倍标准差 = 3,000 条，永远没有拐点）。
    #: 变化率无量纲，跨群可比，也符合「活跃度转折」这个说法本身。
    changes: List[float] = [0.0]
    for index in range(1, len(values)):
        changes.append(ratio(values[index] - values[index - 1], values[index - 1] or 1))
    deviation = (sum(value ** 2 for value in changes) / len(changes)) ** 0.5
    threshold = max(PHASE_MIN_CHANGE, 2.0 * deviation)
    points: List[Dict[str, Any]] = []
    for index, (month, value) in enumerate(series):
        points.append(
            {
                "x": "%02d 月" % (month + 1),
                "y": value,
                "label": "环比 %+.1f%%" % (changes[index] * 100.0),
                "change": round(changes[index] * 100.0, 1),
            }
        )
    turning = [point for point in points if abs(point["change"]) / 100.0 >= threshold]
    note = "每月条数环比变化率超过 %.0f%% 的位置算拐点：%d 个（阈值取 2 倍标准差与 %.0f%% 中的大者）" % (
        threshold * 100.0,
        len(turning),
        PHASE_MIN_CHANGE * 100.0,
    )
    return series_payload(points, unit="条", note=note, axis="x")
