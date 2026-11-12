"""Four-category recipe projections over shared expression facts."""

from .context import date_label, ratio
from .people import write_people, write_projection
from .projection import best_of

WEEK_NAMES = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
KIND_LABELS = (
    ("face", "QQ 自带表情"),
    ("market", "商城表情"),
    ("sticker", "表情包"),
    ("emoji", "Unicode emoji"),
)


def emote_recipe(operation, metric, ctx, out):
    counts, people = metric.kinds, metric.people_kinds
    total = sum(counts.values())

    def own(pid):
        mine = metric.personal_kinds.get(pid, {})
        if operation in ("mix", "people"):
            used = sum(value > 0 for value in mine.values())
            if not used:
                return None
            if operation == "people":
                names = "、".join(label for kind, label in KIND_LABELS if mine.get(kind, 0))
                return float(used), "用过 %d 类表情（%s）" % (used, names), {"kinds": used}, used
            kind, value = best_of(mine)
            mine_total = sum(mine.values())
            return (
                float(value),
                "%s %d 次（共 %d 次）" % (dict(KIND_LABELS)[kind], value, mine_total),
                {"kind": kind, "total": mine_total, "kinds": used},
                value,
            )
        if operation == "multi":
            value = metric.personal_multi.get(pid, 0)
            return (
                (
                    float(value),
                    "一条里 ≥2 个 emoji 的 %d 条" % value,
                    {"messages": value, "emoji": mine.get("emoji", 0)},
                    value,
                )
                if value
                else None
            )
        dimension = {
            "byHour": "hour",
            "byWeek": "week",
            "byMonth": "month",
            "ribbon": "day",
            "heat": "heat",
        }.get(operation)
        vector = metric.personal_temporal[dimension].get(pid, {})
        if not vector:
            return None
        key = min(vector, key=lambda k: (-vector[k], k))
        value = vector[key]
        if dimension == "heat":
            weekday, hour = key
            return (
                float(value),
                "%s %02d 点 · %d 次" % (WEEK_NAMES[weekday], hour, value),
                {"weekday": weekday, "hour": hour},
                value,
            )
        label = (
            "%02d 点" % key
            if dimension == "hour"
            else WEEK_NAMES[key]
            if dimension == "week"
            else date_label(key)
            if dimension == "day"
            else key
        )
        field = {"hour": "hour", "week": "weekday", "month": "month", "day": "day"}[dimension]
        extra = (
            {field: key, "total": sum(vector.values()), "buckets": len(vector)}
            if dimension != "day"
            else {"day": key, "days": len(vector)}
        )
        return float(value), "%s · %d 次" % (label, value), extra, value

    if operation not in ("overview", "count", "bare"):
        write_projection(
            ctx,
            out,
            own,
            unit="类" if operation == "people" else "条" if operation == "multi" else "次",
        )
    if operation == "count":
        scored = {
            pid: float(sum(row.values()))
            for pid, row in metric.personal_kinds.items()
            if sum(row.values())
        }
        write_people(ctx, out, scored, unit="次")
        if scored:
            out.facts(
                "main",
                note="四类合计 %d 次（按稳定成员标识统计）" % sum(scored.values()),
                total=len(scored),
            )
    elif operation == "overview" and total:
        out.group("main", ".", v=total)
        for kind, label in KIND_LABELS:
            out.detail(
                "main",
                kind,
                v=counts.get(kind, 0),
                x={
                    "label": label,
                    "people": people[kind],
                    "share": ratio(counts.get(kind, 0), total),
                },
            )
        out.detail(
            "main", "total", v=total, x={"label": "合计", "share": ratio(total, metric.messages)}
        )
        out.facts("main", note="四类互斥计数，一条消息可以带多个表情")
    elif operation == "mix" and total:
        for kind, label in KIND_LABELS:
            out.group("main", kind, v=counts.get(kind, 0), x={"label": label})
        out.facts("main", note="四类表情合计 %d 次" % total)
    elif operation == "people" and sum(people.values()):
        for kind, label in KIND_LABELS:
            out.group(
                "main",
                kind,
                v=people[kind],
                x={"label": label, "share": ratio(people[kind], metric.people)},
            )
        out.facts(
            "main",
            note="分母是全部 %d 个发言人；同一个人可以使用多类表情" % metric.people,
            people=metric.people,
        )
    elif operation == "bare" and metric.bare:
        total_bare = sum(metric.bare.values())
        out.group(
            "main",
            ".",
            v=total_bare,
            x={"people": len(metric.bare), "share": ratio(total_bare, metric.messages)},
        )
        out.facts(
            "main",
            byPerson=[
                {"pid": pid, "count": count} for pid, count in sorted(metric.bare.items()) if pid
            ],
            note="单个 Unicode emoji 裸发 %d 条（占全群 %.1f%%），%d 个人干过"
            % (total_bare, ratio(total_bare, metric.messages) * 100, len(metric.bare)),
        )
    elif operation == "multi" and metric.multi:
        for key, label in (("repeat", "同一个表情重复"), ("mix", "不同表情混搭")):
            out.group("main", key, v=metric.multi.get(key, 0), x={"label": label})
        out.facts(
            "main", note="一条消息里 ≥2 个 Unicode emoji 的共 %d 条" % sum(metric.multi.values())
        )
    elif operation in ("byHour", "byWeek", "byMonth", "ribbon", "heat"):
        dimension = {
            "byHour": "hour",
            "byWeek": "week",
            "byMonth": "month",
            "ribbon": "day",
            "heat": "heat",
        }[operation]
        vector = metric.temporal[dimension]
        if not vector:
            return
        peak = min(vector, key=lambda k: (-vector[k], k))
        if dimension == "heat":
            for (weekday, hour), value in vector.items():
                out.group(
                    "main",
                    "%d:%02d" % (weekday, hour),
                    v=value,
                    x={"x": WEEK_NAMES[weekday], "y": "%02d 点" % hour},
                )
            weekday, hour = peak
            out.facts(
                "main",
                note="四类表情逐次累计；最热的一格是 %s %02d 点（%d 次）"
                % (WEEK_NAMES[weekday], hour, vector[peak]),
            )
        elif dimension == "day":
            for day in range(ctx.start_day, ctx.end_day + 1):
                out.group("main", date_label(day), v=vector.get(day, 0))
            out.facts(
                "main",
                note="%d 天里共 %d 次表情（四类逐次累计）" % (ctx.day_count, sum(vector.values())),
            )
        else:
            label_of = (
                (lambda hour: "%02d 点" % hour)
                if dimension == "hour"
                else (lambda weekday: WEEK_NAMES[weekday])
                if dimension == "week"
                else str
            )
            keys = (
                range(24)
                if dimension == "hour"
                else range(7)
                if dimension == "week"
                else sorted(vector)
            )
            for key in keys:
                out.group("main", str(key), v=vector.get(key, 0), x={"label": label_of(key)})
            out.facts(
                "main",
                note="四类表情逐次累计；最多的是 %s（%d 次）" % (label_of(peak), vector[peak]),
            )
