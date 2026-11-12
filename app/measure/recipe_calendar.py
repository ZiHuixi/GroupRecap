"""Calendar comparisons projected into named report facts."""

from .context import hour_text, pct
from .people import write_projection


def time_recipe(operation, metric, ctx, out):
    if operation == "golden":
        group, personal, windows = metric
    else:
        group, personal = metric

    def own(pid):
        row = personal.get(pid)
        if not row:
            return None
        if operation == "golden":
            count, start, end = row
            if not count:
                return None
            text = "%s – %s" % (hour_text(start * 60000), hour_text(end * 60000 + 59999)[-5:])
            return count, text, {"start": start, "count": int(count)}
        if operation == "allNight":
            n, after, before, delta = row
            return (
                round(delta, 4),
                "熬夜后 %.1f 条 → 前一天 %.1f 条" % (after, before),
                {"nights": n, "after": round(after, 1), "before": round(before, 1)},
                n,
            )
        months, pairs = row
        if months < ctx.param("threshold.time.drift_min_months") or not pairs:
            return None
        worst = max(pairs, key=lambda row: row[2])
        average = sum(pair[2] for pair in pairs) / len(pairs)
        return (
            round(average, 4),
            "最漂 %s（%.3f）" % (worst[1], worst[2]),
            {"months": months, "worst": round(worst[2], 4)},
            months,
        )

    minimum = (
        ctx.param("threshold.time.night_min_days")
        if operation == "allNight"
        else ctx.param("threshold.time.drift_min_months")
        if operation == "drift"
        else 0
    )
    write_projection(
        ctx,
        out,
        own,
        unit="条" if operation == "golden" else "",
        fmt=pct
        if operation == "allNight"
        else (lambda v: "%.3f" % v)
        if operation == "drift"
        else None,
        min_n=minimum,
    )
    if operation == "golden":
        from .evidence import window_samples
        out.facts("main", records=window_samples(ctx.message_facts.rows,
            [dict(value=n, ts=start*60000, end_ts=(start+15)*60000) for n,start in windows]))
        count, start, end = group
        if count:
            out.group(
                "main",
                ".",
                v=count,
                d="%d 条" % count,
                x={
                    "ts": start * 60000,
                    "time": hour_text(start * 60000),
                    "text": "%s – %s"
                    % (hour_text(start * 60000), hour_text(end * 60000 + 59999)[-5:]),
                },
            )
            out.facts("main", note="按分钟桶滑动连续 15 分钟窗口，终点不含；同样密集时取最早的一段")
    elif operation == "allNight" and group:
        n, after, before, delta = group
        out.group(
            "main", "left", v=round(after, 1), d="%.1f 条" % after, x={"label": "熬夜日的次日"}
        )
        out.group(
            "main", "right", v=round(before, 1), d="%.1f 条" % before, x={"label": "熬夜日的前一天"}
        )
        out.facts(
            "main",
            delta="%+.1f%%" % (delta * 100),
            note="%d 个「有深夜（%d–%d 点，终点不含）发言」的日子；对照取前一天，避开深夜发言抬高次日的偏差"
            % (n, ctx.param("night.start_hour"), ctx.param("night.end_hour")),
        )
    elif operation == "drift" and group[1]:
        for before, after, value in group[1]:
            key = before + "→" + after
            out.group("main", key, v=round(value, 4), d="%.3f" % value, x={"x": key})
        out.facts(
            "main",
            note="JS 散度：0 表示两个月分布相同；只比较相邻且各有消息的自然月，跨年保留年份。",
            axis="x",
        )


def cohort_recipe(metric, ctx, out):
    groups, personal = metric

    def own(pid):
        row = personal.get(pid)
        if not row:
            return 0.0, "", None, 0
        mine, average, people, delta = row
        return (
            round(delta * 100, 1),
            "他 %d 条 / 同批人均 %.0f 条" % (mine, average),
            {"mine": mine, "cohort": round(average, 1), "people": people},
            mine,
        )

    write_projection(ctx, out, own, fmt=lambda value: "%+.0f%%" % value)
    if not groups:
        return
    for (key, label), (people, total, average, chars, night) in zip(
        (("left", "早期"), ("middle", "中期"), ("right", "晚期")), groups
    ):
        out.group(
            "main",
            key,
            v=total,
            d="%d 人 / %d 条 / 人均 %.0f 条" % (people, total, average),
            x={
                "label": label,
                "people": people,
                "average": round(average, 1),
                "averageChars": round(chars, 1),
                "nightShare": round(night * 100, 1),
            },
        )
    averages = [round(row[2], 1) for row in groups]
    out.facts(
        "main",
        delta="人均 %.0f → %.0f 条" % (averages[0], averages[2]),
        note="按首次发言日排序均分三段（每段约 1/3 的人），对比最早与最晚那批的行为差异；中期那批人均 %.0f 条作参照"
        % averages[1],
    )


def phase_recipe(metric, ctx, out):
    rows, threshold, personal, month_count, excluded = metric

    def own(pid):
        pairs = personal.get(pid, ())
        if not pairs:
            return None
        before, after, change = max(pairs, key=lambda row: abs(row[2]))
        return (
            round(change * 100, 1),
            "%s → %s 变化 %+.0f%%" % (before, after, change * 100),
            {"from": before, "to": after, "months": month_count},
            month_count,
        )

    write_projection(ctx, out, own, unit="%")
    for month, count, change in rows:
        extra = (
            {"label": "无可比较基线", "turning": False}
            if change is None
            else {
                "label": "环比 %+.1f%%" % (change * 100),
                "change": round(change * 100, 1),
                "turning": abs(change) >= threshold,
            }
        )
        out.group("main", month, v=count, x=extra)
    if rows:
        out.facts(
            "main",
            threshold=threshold,
            note="只比较相邻自然月，空月按 0，零基线不计算变化；首月起始日须在 %d 日以内。拐点阈值取变化率均方根的 2 倍与 %.0f%% 中的大者：%d 个。"
            % (
                ctx.param("threshold.cmp.month_start_max_day"),
                ctx.param("threshold.life.phase_min_change") * 100,
                sum(change is not None and abs(change) >= threshold for _, _, change in rows),
            ),
        )


def month_change_cell(row):
    cell = {
        "n": row.n,
        "x": {"from": row.previous, "to": row.current, "before": row.before, "after": row.after},
    }
    if row.value is not None:
        cell["v"] = row.value
    else:
        cell.update(state=row.state, reasonCode=row.reason)
        if row.minimum:
            cell["minN"] = row.minimum
    return cell
