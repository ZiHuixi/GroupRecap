# -*- coding: utf-8 -*-
"""A 时间作息（7 项）。"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..context import (
    InsightContext,
    compare_payload,
    cosine,
    day_label,
    dist_payload,
    fmt_num,
    hour_text,
    js_divergence,
    median,
    pct,
    rank_payload,
    rank_rows,
    ratio,
    record_payload,
    register_item,
    sample_min,
    series_payload,
    stat_payload,
    weekday_of,
    _month_of_day,
)
from ..projection import argmax, hand, own_indices

#: 熬夜代价要至少这么多「熬夜日」才有意义（少于它变化率是噪声）。
NIGHT_MIN_DAYS = 3
#: 作息漂移要至少这么多个月才有相邻月可比。
DRIFT_MIN_MONTHS = 2

#: 作息原型曲线（24 维，人工给的 5 条）。归一化后与个人小时分布做余弦相似度。
#: 这五条不是拟合出来的，是按「什么样的作息长什么样」直接画的：
#: 晨型 6–8 点最高、夜型 0–2 点最高、双峰午晚两个峰、全天几乎平、脉冲只有一两个尖峰。
_ARCHETYPES: Dict[str, List[float]] = {
    "晨型": [1, 0.6, 0.3, 0.2, 0.2, 1, 6, 9, 8, 6, 5, 5, 6, 5, 5, 5, 5, 5, 6, 6, 5, 4, 3, 2],
    "夜型": [9, 8, 6, 4, 2, 1, 1, 1, 2, 3, 4, 4, 5, 4, 4, 4, 4, 4, 5, 6, 7, 8, 9, 9],
    "双峰": [2, 1, 1, 1, 1, 1, 2, 3, 4, 4, 4, 5, 9, 8, 6, 5, 5, 5, 6, 8, 9, 8, 6, 4],
    "全天": [5, 4, 3, 3, 3, 3, 4, 5, 6, 6, 6, 6, 7, 6, 6, 6, 6, 6, 7, 7, 7, 7, 6, 6],
    "脉冲": [2, 1, 1, 1, 1, 1, 1, 2, 3, 3, 3, 3, 4, 4, 4, 4, 4, 5, 6, 8, 10, 9, 5, 3],
}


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


@register_item("time.rhythm", layer="stats")
def _rhythm(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """把每个人的作息归成晨型 / 夜型 / 双峰 / 全天 / 脉冲。

    做法：个人 24 维小时分布归一化后，与 5 条原型曲线算余弦相似度取最像的一条。
    发言少于「够样本」阈值的人不判定 —— 3 条消息也能凑出一个形状，但那是噪声。
    """

    floor = sample_min(ctx)
    ctx.declare_floor(floor)
    scored: Dict[str, Any] = {}
    labels: Dict[str, str] = {}
    archetypes = {name: _norm(curve) for name, curve in _ARCHETYPES.items()}
    for key, bucket in ctx.per.items():
        if bucket.count < floor:
            continue
        vector = _norm([float(v) for v in ctx.hour_vector(key)])
        best = ""
        best_score = -2.0
        for name, curve in archetypes.items():
            score = cosine(vector, curve)
            if score > best_score:
                best, best_score = name, score
        if not best:
            continue
        labels[key] = best
        scored[key] = round(best_score, 3)

    #: 台账：类型标签不可比（sort="none"），所以 v 恒 null，
    #: 展示串进 d，标签与相似度进 x；不够样本的人靠 min_n 写成「数据不足」。
    ctx.offer(
        scored,
        unit="",
        min_n=floor,
        text_of=lambda key: (
            "%s · 相似度 %.2f" % (labels[key], scored[key]) if key in labels else None
        ),
        extra_of=lambda key: (
            {"label": labels[key], "score": scored[key], "messages": ctx.count_of(key)}
            if key in labels
            else None
        ),
    )
    #: 不用 rank_rows：它只能把数值格式化成展示串，而这里每个标签要带
    #: 一个类型名（晨型 / 夜型…），自己拼行更直接。
    rows = []
    ordered = sorted(scored.items(), key=lambda kv: (-kv[1], ctx.sort_key(kv[0])))
    for index, (key, value) in enumerate(ordered):
        rows.append(
            {
                "rank": index + 1,
                "key": key,
                "name": ctx.name_of(key),
                "uin": ctx.uin_of(key),
                "value": value,
                "display": "%s · 相似度 %.2f" % (labels[key], value),
                "label": labels[key],
                "count": ctx.count_of(key),
            }
        )
    if not rows:
        return None
    groups: Counter = Counter(labels.values())
    note = "；".join("%s %d 人" % (name, groups.get(name, 0)) for name in _ARCHETYPES if groups.get(name))
    return rank_payload(rows, unit="", note="按与原型曲线的相似度排序（" + note + "）", total=len(rows))


def _norm(vector: Sequence[float]) -> List[float]:
    total = sum(vector)
    if total <= 0:
        return [0.0] * len(vector)
    return [value / total for value in vector]


@register_item("time.night", layer="stats", attach=True)
def _night(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """0–5 点发言占个人总条数的比例。"""

    floor = sample_min(ctx)
    ctx.declare_floor(floor)
    scored = {key: ratio(bucket.nights, bucket.count) for key, bucket in ctx.per.items() if bucket.count >= floor}
    rows = rank_rows(ctx, scored, unit="", fmt=lambda v: pct(v), top=30, min_n=floor)
    if not rows:
        return None
    share = ratio(sum(b.nights for b in ctx.per.values()), ctx.total)
    return rank_payload(rows, unit="", note="全群 %.1f%% 的消息发生在 0–5 点" % (share * 100.0), total=len(rows))


@register_item("time.weekend", layer="stats", attach=True)
def _weekend(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """周末偏移：个人周末发言占比 vs 全群周末占比。"""

    floor = sample_min(ctx)
    ctx.declare_floor(floor)
    group_weekend = ratio(sum(b.weekends for b in ctx.per.values()), ctx.total)
    scored: Dict[str, Any] = {}
    labels: Dict[str, str] = {}
    for key, bucket in ctx.per.items():
        if bucket.count < floor:
            continue
        share = ratio(bucket.weekends, bucket.count)
        scored[key] = share - group_weekend
        if share > 0.40:
            labels[key] = "周末型"
        elif share < 0.20:
            labels[key] = "工作日型"
        else:
            labels[key] = "均衡"
    ctx.offer(
        {key: round(value, 4) for key, value in scored.items()},
        unit="",
        min_n=floor,
        text_of=lambda key: (
            "%s · 周末 %.1f%%"
            % (labels[key], ratio(ctx.per[key].weekends, ctx.per[key].count) * 100.0)
            if key in labels
            else None
        ),
        extra_of=lambda key: {"label": labels[key]} if key in labels else None,
    )
    rows = []
    ordered = sorted(scored.items(), key=lambda kv: (-abs(kv[1]), ctx.sort_key(kv[0])))
    for index, (key, value) in enumerate(ordered):
        bucket = ctx.per[key]
        rows.append(
            {
                "rank": index + 1,
                "key": key,
                "name": ctx.name_of(key),
                "uin": ctx.uin_of(key),
                "value": round(value, 4),
                "display": "%s · 周末 %.1f%%" % (labels[key], ratio(bucket.weekends, bucket.count) * 100.0),
                "label": labels[key],
            }
        )
    if not rows:
        return None
    groups: Counter = Counter(labels.values())
    note = "；".join("%s %d 人" % (name, groups.get(name, 0)) for name in ("周末型", "均衡", "工作日型") if groups.get(name))
    return rank_payload(rows, unit="", note="全群周末占比 %.1f%%（%s）" % (group_weekend * 100.0, note), total=len(rows))


@register_item("time.golden", layer="stats")
def _golden(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """全群最密集的 15 分钟是哪一段。

    做法：按分钟分桶后滑 15 分钟窗口，要求窗口首末桶的时间跨度 ≤30 分钟
    （「真的连续一刻钟」），取条数最大的一段。为什么不是直接取 15 个相邻分钟桶：
    群里常有「某分钟 24 条、前后各空 40 分钟」的爆发，那种窗口不叫黄金一刻钟。
    """

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_golden(ctx, key), unit="条")
    if not ctx.minute_counts:
        return None
    best = _densest_window(ctx.minute_counts)  # (条数, 起始分钟, 结束分钟)
    count, start_minute, end_minute = best
    if count <= 0:
        return None
    start_ms = start_minute * 60_000
    end_ms = end_minute * 60_000 + 59_999
    return record_payload(
        count,
        "%d 条" % count,
        ts=start_ms,
        text="%s – %s" % (hour_text(start_ms), hour_text(end_ms)[-5:]),
        unit="条",
        note="窗口首末时间跨度不超过 30 分钟，只数真正连续的 15 分钟",
    )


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


@register_item("time.lunch", layer="stats")
def _lunch(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """12–13 点是不是真的比前后小时安静。"""

    hours = [0] * 24
    for hour in ctx.hours:
        hours[hour] += 1
    lunch = (hours[12] + hours[13]) / 2.0
    around = (hours[10] + hours[11] + hours[14] + hours[15]) / 4.0
    if around <= 0:
        return None
    index = lunch / around
    if index < 0.95:
        verdict = "午休确实塌陷"
    elif index > 1.05:
        verdict = "午休反而是小高峰"
    else:
        verdict = "午休与前后基本持平"
    return stat_payload(
        round(index, 3),
        "%.2f" % index,
        note="%s：12–13 点平均 %.0f 条/小时，10/11/14/15 点平均 %.0f 条/小时" % (verdict, lunch, around),
    )


@register_item("time.allNight", layer="stats")
def _all_night(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """熬夜代价：熬到 0–5 点的那一天，第二天是不是话变少了。

    对照取「前一天」而不是「次日再比一次」：深夜发言本身会把次日条数抬起来
    （人还在线），拿前一天做基准才能抵掉这个偏差。
    """

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_all_night(ctx, key), unit="", fmt=lambda v: pct(v), min_n=ctx.param('threshold.time.night_min_days'))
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
    return compare_payload(
        {"label": "熬夜日的次日", "value": round(after_avg, 1), "display": "%.1f 条" % after_avg},
        {"label": "熬夜日的前一天", "value": round(before_avg, 1), "display": "%.1f 条" % before_avg},
        unit="条",
        delta="%+.1f%%" % (delta * 100.0),
        note="%d 个「有 0–5 点发言」的日子；对照取前一天，避开深夜发言抬高次日的偏差" % days_counted,
    )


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


@register_item("time.drift", layer="stats")
def _drift(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """月度作息漂移：每月 24 维分布归一化后，算相邻月的 JS 散度。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_drift(ctx, key), unit="", fmt=lambda v: "%.3f" % v, min_n=ctx.param('threshold.time.drift_min_months'))
    by_month: Dict[int, List[int]] = defaultdict(lambda: [0] * 24)
    for index, hour in enumerate(ctx.hours):
        by_month[_month_of_day(ctx.days[index])][hour] += 1
    months = sorted(by_month)
    if len(months) < 2:
        return None
    points: List[Dict[str, Any]] = []
    for pos in range(1, len(months)):
        value = js_divergence(by_month[months[pos - 1]], by_month[months[pos]])
        points.append(
            {
                "x": "%02d→%02d 月" % (months[pos - 1], months[pos]),
                "value": round(value, 4),
                "display": "%.3f" % value,
            }
        )
    if not points:
        return None
    return series_payload(
        points,
        unit="",
        note="JS 散度：0 表示两个月作息一模一样，越大越漂；实测 0.14–0.62",
        axis="x",
    )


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


@register_item("time.hour", layer="stats")
def _hour_dist(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """24 小时分布：哪个小时最吵、哪个最静。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_hour(ctx, key), unit="条")
    hours = [0] * 24
    for hour in ctx.hours:
        hours[hour] += 1
    if not sum(hours):
        return None
    peak = max(range(24), key=lambda h: (hours[h], -h))
    quiet = min(range(24), key=lambda h: (hours[h], h))
    points = []
    for hour, count in enumerate(hours):
        points.append(
            {
                "x": "%02d 点" % hour,
                "value": count,
                "display": "%d 条" % count,
            }
        )
    return dist_payload(
        points,
        unit="条",
        note="最吵 %02d 点（%d 条），最静 %02d 点（%d 条）" % (peak, hours[peak], quiet, hours[quiet]),
    )


@register_item("time.weekday", layer="stats")
def _weekday_dist(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """7 星期分布：一周里哪天最吵。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_weekday(ctx, key), unit="条")
    names = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
    counts = [0] * 7
    for day in ctx.days:
        counts[weekday_of(day)] += 1
    if not sum(counts):
        return None
    peak = max(range(7), key=lambda w: (counts[w], -w))
    points = [
        {"x": names[index], "value": count, "display": "%d 条" % count}
        for index, count in enumerate(counts)
    ]
    return dist_payload(
        points,
        unit="条",
        note="最吵 %s（%d 条）" % (names[peak], counts[peak]),
    )


@register_item("time.month", layer="stats")
def _month_dist(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """12 月分布：一年里哪个月最吵。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_month(ctx, key), unit="条")
    #: _month_of_day 返回 1..12，不是 0..11。原来直接拿它当下标，
    #: 语料覆盖到 12 月时就会 IndexError —— 这一项在全年数据上必崩。
    counts = [0] * 12
    for day in ctx.days:
        month = _month_of_day(day)
        if 1 <= month <= 12:
            counts[month - 1] += 1
    if not sum(counts):
        return None
    used = [index for index, count in enumerate(counts) if count]
    if len(used) < 2:
        return None
    peak = max(range(12), key=lambda m: (counts[m], -m))
    points = [
        {"x": "%02d 月" % (index + 1), "value": counts[index], "display": "%d 条" % counts[index]}
        for index in used
    ]
    return dist_payload(
        points,
        unit="条",
        note="最吵 %02d 月（%d 条）" % (peak + 1, counts[peak]),
    )


def _own_hour(ctx: InsightContext, key: str) -> Optional[Tuple[int, str, Dict[str, Any]]]:
    """个人版 24 小时分布：他自己最吵的那个小时。"""

    vector = ctx.hour_vector(key)
    peak, value = argmax(vector)
    if not value:
        return None
    text = "%02d 点 · 共 %d 条" % (peak, sum(vector))
    return int(value), text, {"hour": peak, "total": int(sum(vector))}


def _own_weekday(ctx: InsightContext, key: str) -> Optional[Tuple[int, str, Dict[str, Any]]]:
    """个人版 7 星期分布：他自己最吵的那个星期几。"""

    names = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
    vector = ctx.weekday_vector(key)
    peak, value = argmax(vector)
    if not value:
        return None
    text = "%s · 共 %d 条" % (names[peak], sum(vector))
    return int(value), text, {"weekday": peak, "total": int(sum(vector))}


def _own_month(ctx: InsightContext, key: str) -> Optional[Tuple[int, str, Dict[str, Any]]]:
    """个人版 12 月分布：他自己最吵的那个月。"""

    vector = ctx.month_vector(key)
    peak, value = argmax(vector)
    if not value:
        return None
    text = "%02d 月 · 共 %d 条" % (peak + 1, sum(vector))
    return int(value), text, {"month": peak + 1, "total": int(sum(vector))}


@register_item("time.early", layer="stats", attach=True)
def _early(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """5–8 点发言占比：看谁起得早。"""

    floor = sample_min(ctx)
    ctx.declare_floor(floor)
    scored: Dict[str, Any] = {}
    for key, bucket in ctx.per.items():
        if bucket.count < floor:
            continue
        vector = ctx.hour_vector(key)
        if not vector:
            continue
        early = sum(vector[5:8])
        scored[key] = ratio(early, bucket.count)
    rows = rank_rows(ctx, scored, unit="", fmt=lambda v: pct(v), top=30, min_n=floor)
    if not rows:
        return None
    total_early = sum(sum(ctx.hour_vector(key)[5:8]) for key in ctx.per)
    share = ratio(total_early, ctx.total)
    return rank_payload(
        rows,
        unit="",
        note="全群 5–8 点的消息占 %.1f%%（发言少于 %d 条的人不判定）" % (share * 100.0, floor),
        total=len(rows),
    )
