"""Four-category recipe projections over shared expression facts."""

from .context import date_label, ratio
from .people import write_people, write_projection
from .projection import best_of

WEEK_NAMES = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
KIND_CAPABILITIES = {
    "face": "emote.builtin_face",
    "market": "emote.market_face",
    "sticker": "emote.sticker",
}


def _kind_labels(ctx):
    provider = getattr(ctx, "provider", None)
    caps = getattr(ctx, "capabilities", None)
    face_label = getattr(provider, "face_label", "") or "自带表情"
    all_kinds = (
        ("face", face_label),
        ("market", "商城表情"),
        ("sticker", "表情包"),
        ("emoji", "Unicode emoji"),
    )
    if caps is None:
        return all_kinds
    return tuple(
        (kind, label)
        for kind, label in all_kinds
        if kind not in KIND_CAPABILITIES or KIND_CAPABILITIES[kind] in caps
    )


def emote_recipe(operation, metric, ctx, out):
    counts, people = (metric.kinds, metric.people_kinds)
    total = sum(counts.values())

    def own(pid):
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
        return (float(value), "%s · %d 次" % (label, value), extra, value)

    if operation not in ("overview", "count"):
        write_projection(
            ctx,
            out,
            own,
            unit="次",
        )
    if operation == "count":
        kind_labels = _kind_labels(ctx)
        scored = {
            pid: float(sum(row.values()))
            for pid, row in metric.personal_kinds.items()
            if sum(row.values())
        }
        write_people(ctx, out, scored, unit="次", extra_of=lambda pid: {
            "kinds": {kind: metric.personal_kinds.get(pid, {}).get(kind, 0) for kind in ("face", "market", "sticker", "emoji")},
            "total": int(scored.get(pid, 0)),
            "distinctFace": len(metric.personal_names["face"].get(pid, {})),
            "distinctEmoji": len(metric.personal_names["emoji"].get(pid, {})),
        })
        if scored:
            out.facts(
                "main",
                note="%d 类合计 %d 次（按稳定成员标识统计）" % (len(kind_labels), sum(scored.values())),
                total=len(scored),
            )
    elif operation == "overview" and total:
        kind_labels = _kind_labels(ctx)
        out.group("main", ".", v=total)
        for kind, label in kind_labels:
            out.detail(
                "main",
                kind,
                v=counts.get(kind, 0),
                x={
                    "label": label,
                    "people": people[kind],
                    "share": ratio(counts.get(kind, 0), total),
                    "participants": metric.people,
                    "penetration": ratio(people[kind], metric.people),
                },
            )
        out.detail(
            "main", "total", v=total, x={"label": "合计", "share": ratio(total, metric.messages)}
        )
        out.facts("main", note="各类表情互斥计数，一条消息可以带多个表情")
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
