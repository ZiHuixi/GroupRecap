"""Lifecycle observations assembled from shared calendar and gap metrics."""

import hashlib
from collections import Counter

from .context import date_label, median, quantile
from .people import write_projection
from .people import write_people
from .context import sample_min
from .metric_activity import ARCHETYPES
from .evidence import classification_examples


SPAN_BUCKETS = (
    ("d1", "1 天", 1, 1),
    ("d2_7", "2–7 天", 2, 7),
    ("d8_30", "8–30 天", 8, 30),
    ("d31_90", "31–90 天", 31, 90),
    ("d91_180", "91–180 天", 91, 180),
    ("d181_365", "181–365 天", 181, 365),
    ("d366_plus", "366 天以上", 366, None),
)
QUIET_BUCKETS = (
    ("d0", "0 天", 0, 0),
    ("d1_7", "1–7 天", 1, 7),
    ("d8_30", "8–30 天", 8, 30),
    ("d31_90", "31–90 天", 31, 90),
    ("d91_180", "91–180 天", 91, 180),
    ("d181_plus", "181 天以上", 181, None),
)


def calendar_recipe(operation, metric, ctx, out):
    def own(pid):
        row = metric.personal.get(pid)
        if not row:
            return 0.0, "", None, 0
        if operation == "curve":
            return (
                float(row["peak"]),
                "%s · %d 条" % (date_label(row["peak_day"]), row["peak"]),
                {"day": row["peak_day"], "days": row["active"]},
                row["messages"],
            )
        if operation == "activePeople":
            return (
                float(row["active"]),
                "开口 %d 天（数据共 %d 天）" % (row["active"], ctx.day_count),
                {"days": row["active"], "span": ctx.day_count,
                 **{key: row[key] for key in ("streakDays", "streakStart", "streakEnd")}},
                row["active"],
            )
        if operation == "concentration":
            return (
                round(row["day_share"], 4),
                "他开口的日子平均占 %.1f%%" % (row["day_share"] * 100),
                {"days": row["active"]},
                row["active"],
            )
        if operation == "span":
            return (
                float(row["span"]),
                "%s → %s · %d 天"
                % (date_label(row["first"]), date_label(row["last"]), row["span"]),
                {"first": row["first"], "last": row["last"]},
                row["span"],
            )
        if operation == "halfLife":
            return (
                float(row["quiet"]),
                "最后一次 %s，距数据末尾 %d 天" % (date_label(row["last"]), row["quiet"]),
                {"last": row["last"], "end": ctx.end_day},
                row["quiet"],
            )
        if operation == "monthlyPeople":
            return (
                float(row["months"]),
                "跨 %d 个月" % row["months"],
                {"months": row["months"]},
                row["months"],
            )
        raise ValueError("Unknown calendar recipe")

    write_projection(
        ctx,
        out,
        own,
        unit={
            "curve": "条",
            "activePeople": "天",
            "concentration": "",
            "span": "天",
            "halfLife": "天",
            "monthlyPeople": "个月",
        }[operation],
    )
    if operation == "curve":
        if not metric.volume:
            return
        for day, value, moving in zip(metric.days, metric.volume, metric.moving_average):
            out.group("main", date_label(day), v=value, x={"label": moving})
        peak = max(metric.volume)
        low = min((value for value in metric.volume if value > 0), default=0)
        out.facts(
            "main",
            note="峰值 %s %d 条、最冷清 %d 条；纵轴是每日条数，label 是 7 日滑动均值"
            % (date_label(metric.days[metric.volume.index(peak)]), peak, low),
        )
    elif operation == "activePeople":
        if not any(metric.active_people):
            return
        for day, value in zip(metric.days, metric.active_people):
            out.group("main", date_label(day), v=value)
        nonzero = [value for value in metric.active_people if value > 0]
        out.facts(
            "main",
            note="每日开口人数：中位 %d、最高 %d、最低（有人的日子）%d"
            % (
                median(nonzero) if nonzero else 0,
                max(metric.active_people),
                min(nonzero) if nonzero else 0,
            ),
        )
    elif operation == "concentration":
        for day, (share, total) in metric.concentration.items():
            out.group("main", date_label(day), v=round(share * 100, 2), x={"label": total})
        if metric.concentration:
            out.facts(
                "main",
                note="只算当天 ≥10 条的日子；前 20%% 的人占当天条数的比例中位 %.1f%%"
                % (median([row[0] for row in metric.concentration.values()]) * 100),
            )
    elif operation in ("span", "halfLife"):
        values = [
            row["span" if operation == "span" else "quiet"] for row in metric.personal.values()
        ]
        if not values:
            return
        for key, label, lower, upper in SPAN_BUCKETS if operation == "span" else QUIET_BUCKETS:
            extra = {"label": label, "minDays": lower}
            if upper is not None:
                extra["maxDays"] = upper
            out.group(
                "main",
                key,
                v=sum(lower <= value and (upper is None or value <= upper) for value in values),
                x=extra,
            )
        if operation == "span":
            out.facts(
                "main",
                people=len(values),
                medianDays=quantile(values, 0.5),
                note="活跃跨度 = 末次发言 − 首次发言 + 1 天（含首末两天）；p50 %.0f 天、只活跃一天的有 %d 人"
                % (quantile(values, 0.5), values.count(1)),
            )
        else:
            threshold = ctx.param("threshold.life.half_life_days")
            quiet = sum(value > threshold for value in values)
            out.facts(
                "main",
                people=len(values),
                medianDays=median(values),
                quietPeople=quiet,
                thresholdDays=threshold,
                note="末次发言距数据末尾的天数：中位 %.0f 天；超过 %d 天没说话的有 %d 人"
                % (median(values), threshold, quiet),
            )
    elif operation == "monthlyPeople":
        for month, count in metric.monthly_people.items():
            out.group("main", month, v=count)
        if metric.monthly_people:
            sizes = list(metric.monthly_people.values())
            out.facts(
                "main", note="每月开口的人数：最高 %d 人、最低 %d 人" % (max(sizes), min(sizes))
            )


def silence_recipe(operation, metric, ctx, out):
    returns = (ctx.metrics.evaluate(ctx, "member.returns", {"days": ctx.param("threshold.life.return_days")})
               if operation == "revival" else {})
    def own(pid):
        if operation == "silence":
            count, longest = metric.personal_gaps.get(pid, (0, 0))
            if not count:
                return 0.0, "", None, 0
            hours = longest / 3600000
            label = "%.1f 小时" % hours if hours < 48 else "%.1f 天" % (hours / 24)
            return round(hours, 2), label, {"gaps": count, "hours": round(hours, 2)}, count
        count = metric.revived.get(pid, 0)
        longest = metric.longest_by_person.get(pid, 0)
        return (
            float(count),
            "救活 %d 次沉默，最长 %.1f 小时" % (count, longest),
            {"times": count, "hours": round(longest, 1), "personalReturnCount": returns.get(pid, 0),
             "returnDays": ctx.param("threshold.life.return_days")},
            count,
        )

    write_projection(ctx, out, own, unit="小时" if operation == "silence" else "次")
    threshold = ctx.param("threshold.life.silence_seconds")
    if operation == "silence":
        out.facts("main", records=[dict(row) for row in metric.records])
        if metric.longest is None:
            return
        gap, pid, source, before, after = metric.longest
        hours = gap / 3600000
        out.group(
            "main",
            ".",
            v=round(hours, 2),
            d="%.1f 小时" % hours if hours < 48 else "%.1f 天" % (hours / 24),
            x={"pid": pid, "sourcePid": source, "ts": before, "end_ts": after},
        )
        out.facts(
            "main",
            note="相邻两条消息间隔 ≥%g 小时的段：共 %d 段" % (threshold / 3600, metric.count),
        )
    else:
        for pid, count in metric.revived.items():
            key = hashlib.sha256(pid.encode("utf8")).hexdigest()[:24]
            out.group(
                "main",
                key,
                v=count,
                d="%d 次 · 最长 %.1f 小时" % (count, metric.longest_by_person[pid]),
                x={
                    "from": pid,
                    "longestHours": metric.longest_by_person[pid],
                    "hours": round(metric.hours[pid], 1),
                },
            )
        if metric.revived:
            out.facts(
                "main",
                note="每次 ≥%g 小时的沉默之后，第一个开口的人计 1 次；共 %d 次沉默。to 是这个人救活过的最长一段沉默"
                % (threshold / 3600, metric.count),
            )


def rhythm_recipe(metric, ctx, out):
    floor = sample_min(ctx)
    people = {pid: row for pid, row in metric.items() if row[2] >= floor}
    write_people(
        ctx,
        out,
        {pid: row[1] for pid, row in people.items()},
        min_n=floor,
        text_of=lambda pid: "%s · 相似度 %.2f" % people[pid][:2] if pid in people else None,
        extra_of=lambda pid: (
            {"label": people[pid][0], "score": people[pid][1], "messages": people[pid][2]}
            if pid in people
            else None
        ),
    )
    if people:
        counts = Counter(row[0] for row in people.values())
        note = "；".join(
            "%s %d 人" % (label, counts[label]) for label in ARCHETYPES if counts[label]
        )
        out.facts("main", note="按与原型曲线的相似度分类（" + note + "）", total=len(people),
                  typeGroups=classification_examples({pid:row[0] for pid,row in people.items()}, score={pid:row[1] for pid,row in people.items()}))


def weekend_recipe(metric, ctx, out):
    baseline, people = metric
    floor = sample_min(ctx)
    eligible = {pid: row for pid, row in people.items() if row[3] >= floor}
    labels = {
        pid: "周末型" if row[1] > 0.4 else "工作日型" if row[1] < 0.2 else "均衡"
        for pid, row in eligible.items()
    }
    write_people(
        ctx,
        out,
        {pid: round(row[0], 4) for pid, row in eligible.items()},
        min_n=floor,
        text_of=lambda pid: (
            "%s · 周末 %.1f%%" % (labels[pid], eligible[pid][1] * 100) if pid in eligible else None
        ),
        extra_of=lambda pid: {"label": labels[pid]} if pid in labels else None,
    )
    if eligible:
        counts = Counter(labels.values())
        note = "；".join(
            "%s %d 人" % (label, counts[label])
            for label in ("周末型", "均衡", "工作日型")
            if counts[label]
        )
        out.facts(
            "main", note="全群周末占比 %.1f%%（%s）" % (baseline * 100, note), total=len(eligible),
            typeGroups=classification_examples(labels, score={pid:abs(row[0]) for pid,row in eligible.items()})
        )


def lunch_recipe(metric, ctx, out):
    lunch, around, index = metric
    if index is None:
        return
    verdict = (
        "午休确实塌陷"
        if index < 0.95
        else "午休反而是小高峰"
        if index > 1.05
        else "午休与前后基本持平"
    )
    out.group("main", ".", v=round(index, 3), d="%.2f" % index)
    out.facts(
        "main",
        lunch=lunch, around=around,
        note="%s：12–13 点平均 %.0f 条/小时，10/11/14/15 点平均 %.0f 条/小时"
        % (verdict, lunch, around),
    )
