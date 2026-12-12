"""Supplemental readings attached to the common calendar distributions."""


def golden_recipe(metric, ctx, out):
    from .context import hour_text
    from .people import write_projection
    from .evidence import window_samples
    group, personal, windows = metric
    def own(pid):
        row = personal.get(pid)
        if not row or not row[0]:
            return None
        count, start, end = row
        text = "%s – %s" % (hour_text(start * 60000), hour_text(end * 60000 + 59999)[-5:])
        return count, text, {"start": start, "count": int(count)}
    write_projection(ctx, out, own, unit="条")
    out.facts("main", records=window_samples(ctx.message_facts.rows,
        [dict(value=n, ts=start*60000, end_ts=(start+15)*60000) for n, start in windows]))
    count, start, end = group
    if count:
        out.group("main", ".", v=count, d="%d 条" % count, x=dict(ts=start*60000,
            time=hour_text(start*60000), text="%s – %s" % (hour_text(start*60000), hour_text(end*60000+59999)[-5:])))
        out.facts("main", note="按分钟桶滑动连续 15 分钟窗口，终点不含；同样密集时取最早的一段")


def distribution_details(ctx, dimension):
    if dimension == "month":
        months, excluded, group, personal = ctx.metrics.evaluate(ctx, "activity.monthChanges", {
            "start_day": max(ctx.start_day, ctx.coverage_days[0]),
            "end_day": min(ctx.end_day, ctx.coverage_days[1]),
            "start_limit": ctx.param("threshold.cmp.month_start_max_day"),
            "floor": ctx.param("threshold.cmp.change_min_month"),
            "combined": ctx.param("threshold.cmp.change_min_total"),
        })
        def cell(row):
            result = dict(previous=row.previous, current=row.current, before=row.before,
                          after=row.after, state=row.state, reason=row.reason, n=row.n, minN=row.minimum)
            if row.value is not None:
                result["percent"] = row.value
            return result
        return ({row.current: {"change": cell(row)} for row in group},
                {pid: {"changes": [cell(row) for row in rows]} for pid, rows in personal.items()},
                {"comparisonMonths": list(months), "excludedFirstMonth": excluded})
    if dimension == "hour":
        def cell(row, expressions):
            return dict(images=row.get("images", 0), expressions=expressions,
                        people=len(row.get("members", ())), members=sorted(row.get("members", ())),
                        types=[dict(kind=kind, count=n) for kind, n in sorted(row.get("kinds", {}).items())])
        group = {str(hour): cell(ctx.temporal.hour_details.get(hour, {}),
                                 ctx.emote_facts.temporal["hour"].get(hour, 0)) for hour in range(24)}
        personal = {}
        # Both tables may be disk-backed. Read each person's rows once, not once per hour.
        for pid in ctx.keys_of():
            details = ctx.temporal.person_hour_details.get(pid, {})
            expressions = ctx.emote_facts.personal_temporal["hour"].get(pid, {})
            personal[pid] = {"hoursByIndex": {
                str(hour): cell(details.get(hour, {}), expressions.get(hour, 0))
                for hour in sorted(details.keys() | expressions.keys())
            }}
        return group, personal, {}
    return {}, {}, {}
