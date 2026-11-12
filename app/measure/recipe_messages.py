"""Message behaviour displays: all readings come from reusable metrics."""

from .context import fmt_num, hour_text, pct, sample_min, _PARTICLES
from .people import write_people, write_unavailable, write_projection

LENGTH_LABELS = tuple("%02d 点" % hour for hour in range(24))


def message_recipe(operation, metric, ctx, out):
    floor = (
        sample_min(ctx)
        if operation in ("deadAir", "short", "lengthDist", "avgChars")
        else max(5, sample_min(ctx))
        if operation in ("latency", "typing", "imageTextRatio")
        else 0
    )
    scored, positive = {}, 0
    if operation in ("latency", "typing"):
        scored = {pid: row[0] for pid, row in metric.items() if row[1] >= floor}
        write_people(
            ctx,
            out,
            scored,
            unit="秒",
            fmt=lambda value: "%.0f 秒" % value,
            min_n=floor,
            n_of=lambda pid: metric.get(pid, (0, 0))[1],
        )
        if scored:
            note = (
                "按被回复者的回复时延中位数排序（越快越靠前）；只算 24 小时以内的回复，样本至少 %d 次；最快 %.0f 秒"
                % (floor, min(scored.values()))
                if operation == "latency"
                else "本人前后两次发言相隔不超过 60 秒时的平均间隔；至少 %d 个间隔，中间可有他人发言，不代表打字速度或回复速度"
                % floor
            )
            out.facts("main", note=note, total=len(scored))
        return
    if operation == "deadAir":
        if metric["n"] < 2:
            write_people(ctx, out, {}, absent=None)
            return
        scored = {
            pid: value for pid, value in metric["scores"].items() if ctx.count_of(pid) >= floor
        }
        write_people(ctx, out, scored, fmt=pct, min_n=floor,
                     extra_of=lambda pid: dict(quietHours=round(metric["quietHours"].get(pid,0),2),
                                               quietSegments=metric["quietSegments"].get(pid,0)))
        positive = sum(value > 0 for value in scored.values())
        if positive:
            out.facts(
                "main",
                note="发言后 %d 分钟内没有别人说话的比例；末尾观察不足不参与。全群 %.1f%%；附加沉默总时长只计互不重叠的相邻消息间隔，归到上一位发言者作索引，不代表他造成冷场"
                % (ctx.param("threshold.msg.dead_air_seconds") // 60, metric["overall"] * 100),
                total=positive,
                quietHours=round(sum(metric["quietHours"].values()),2),
            )
        return
    if operation == "flood":
        segments, longest = metric.segments, metric.longest
        write_people(
            ctx, out, longest, unit="条", extra_of=lambda pid: {
                "longest": longest.get(pid, 0), "segments": segments.get(pid, 0),
                "messages": metric.totals.get(pid, 0), **dict(metric.examples.get(pid, {}))}
        )
        if segments:
            out.facts(
                "main",
                note="单人连续 ≥%d 条且相邻 ≤%d 秒算一段"
                % (
                    ctx.param("threshold.msg.flood_min_run"),
                    ctx.param("threshold.msg.flood_max_gap_seconds"),
                ),
                total=sum(segments.values()),
            )
        return
    if operation == "longPost":
        from heapq import nlargest
        out.facts("main", records=[dict(pid=pid, ts=ts, value=chars, text=text[:12000], truncated=len(text)>12000)
            for pid,ts,chars,text,images in nlargest(12,ctx.message_facts.rows,key=lambda r:r[2]) if chars])
        scored = {pid: n for pid, n in metric["counts"].items() if n}
        write_people(ctx, out, scored, unit="条")
        if scored:
            pid, ts, chars, text, images = metric["longest"]
            out.facts(
                "main",
                note="清洗后 ≥%d 字的条数；全群共 %d 条，最长 %d 字"
                % (ctx.param("threshold.msg.long_post_chars"), metric["total"], chars),
                total=metric["total"],
                record={
                    "who": ctx.name_of(pid),
                    "chars": chars,
                    "time": hour_text(ts),
                    "text": text[:160],
                },
            )
        return
    if operation == "short":
        scored = {
            pid: value for pid, value in metric["ratios"].items() if metric["denominators"].get(pid, 0) >= floor
        }
        write_people(ctx, out, scored, fmt=pct, min_n=floor,
                     n_of=lambda pid: metric["denominators"].get(pid, 0))
        positive = sum(value > 0 for value in scored.values())
        if positive:
            out.facts(
                "main",
                note="非空文本中长度 ≤%d 字的条数占比；全群 %.1f%%；纯图片等无正文消息不计入分母"
                % (ctx.param("threshold.msg.short_max_chars"), metric["overall"] * 100),
                total=positive,
            )
        return
    if operation == "particle":
        for word, value in metric["particles"].items():
            top = sorted(metric["particle_people"].get(word,{}).items(),key=lambda r:(-r[1],r[0]))[:3]
            out.group("main", word, v=value, d="%s 次" % fmt_num(value),
                      x={"label": word,"senders":[dict(pid=pid,count=n) for pid,n in top]})
        if metric["particles"]:
            out.facts("main", note="句尾落在「%s」这 12 个字里的次数" % "".join(_PARTICLES))
        return
    if operation == "lengthDist":
        if not metric["histogram"]:
            return
        scored = {pid: value for pid, value in metric["ks"].items() if ctx.count_of(pid) >= floor}
        write_people(ctx, out, scored, fmt=lambda v: "KS %.3f" % v, min_n=floor)
        positive = sum(value > 0 for value in scored.values())
        if positive:
            bins = [
                {
                    "label": "%d–%d 字" % (pos * 10, pos * 10 + 9) if pos < 11 else "110 字以上",
                    "value": metric["histogram"].get(pos, 0),
                    "display": fmt_num(metric["histogram"].get(pos, 0)),
                }
                for pos in range(12)
            ]
            out.facts(
                "main",
                note="KS 距离越大说明这个人的长度分布越不像全群",
                total=positive,
                groupBins=bins,
            )
        return
    if operation == "lengthHour":
        group, personal = metric

        def own(pid):
            rows = [(pos, row) for pos, row in enumerate(personal.get(pid, ())) if row]
            if not rows:
                return 0.0, "", None, 0
            pos, (value, n) = max(rows, key=lambda row: row[1][0])
            total = sum(row[1][1] for row in rows)
            return (
                value,
                "%s · %.1f 字" % (LENGTH_LABELS[pos], value),
                {"bucket": LENGTH_LABELS[pos], "total": total},
                total,
            )

        write_projection(ctx, out, own, unit="字", fmt=lambda value: "%.1f 字" % value)
        rows = [(LENGTH_LABELS[pos], row[0]) for pos, row in enumerate(group) if row]
        if len(rows) >= 2:
            for label, value in rows:
                out.group("main", label, v=value, d="%.1f 字" % value, x={"x": label})
            values = [row[1] for row in rows]
            out.facts(
                "main",
                note="各小时消息字数平均值（极差 %.1f 字）；仅描述观察差异，不推断时间造成字数变化"
                % (max(values) - min(values)),
            )
        return
    field = {
        "count": "count",
        "chars": "chars",
        "avgChars": "average",
        "punct": "punctuation",
        "imageTextRatio": "visual",
    }[operation]
    scored = {
        pid: float(value)
        for pid, value in metric[field].items()
        if not floor or ctx.count_of(pid) >= floor
    }
    unit = {"count": "条", "chars": "字", "avgChars": "字/条", "punct": "", "imageTextRatio": "%"}[
        operation
    ]
    fmt = {
        "avgChars": lambda v: "%.1f 字/条" % v,
        "punct": lambda v: "%.1f‰" % v,
        "imageTextRatio": lambda v: "%.1f%%" % (v * 100),
    }.get(operation)
    if operation == "imageTextRatio" and not scored:
        ctx.declare_floor(floor)
        write_unavailable(ctx, out)
        return
    write_people(ctx, out, scored, unit=unit, fmt=fmt, min_n=floor)
    positive = sum(value > 0 for value in scored.values())
    if not positive:
        return
    if operation == "count":
        note = "全群 %d 条；人均 %.1f 条" % (
            metric["total"],
            metric["total"] / max(len(metric["count"]), 1),
        )
    elif operation == "chars":
        note = "全群 %d 字" % metric["total_chars"]
    elif operation == "avgChars":
        note = "发言少于 %d 条的人不判定（否则 1 条 200 字会霸榜）" % floor
    elif operation == "punct":
        note = (
            "每千字标点数（，。！？… 等中文标点合计）；只算发言 ≥500 字的人；全群 %.1f‰"
            % metric["punctuation_group"]
        )
    else:
        note = "图、贴纸与 QQ 表情出现次数 ÷ 总消息条数；全群 %.1f%%（一条可含多个资源）" % (
            metric["visual_group"] * 100
        )
    out.facts("main", note=note, total=len(scored) if operation == "imageTextRatio" else positive)
