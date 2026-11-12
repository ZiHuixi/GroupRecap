"""Record stories use metric evidence without walking message histories."""

from .context import hour_text, sample_min
from .people import write_people, write_projection, write_unavailable
from .projection import best_of


def record_recipe(operation, metric, ctx, out):
    def own(pid):
        if operation == "longest":
            row = metric["personal_longest"].get(pid)
            if not row or not row[2]:
                return 0.0, "", None, 0
            _, ts, chars, *_ = row
            return (
                float(chars),
                "%d 字 · %s" % (chars, hour_text(ts)),
                {"chars": chars, "ts": ts},
                chars,
            )
        if operation == "busiestMinute":
            row = metric["personal_minutes"].get(pid)
            if not row:
                return 0.0, "", None, 0
            minute, value, total = row
            return (
                float(value),
                "%s · %d 条" % (hour_text(minute * 60000), value),
                {"minute": minute, "total": total},
                value,
            )
        if operation == "sameSecond":
            value, second = metric["personal_seconds"].get(pid, (0, 0))
            if value < 2:
                return 0.0, "", None, 0
            return (
                float(value),
                "%s · %d 人同秒" % (hour_text(second * 1000), value),
                {"second": second, "people": value},
                value,
            )
        mine = metric["personal"].get(pid, {})
        if not mine:
            return 0.0, "", None, 0
        text, value = best_of(mine)
        return (
            float(value),
            "%s · %d 次" % (text[:20], value),
            {"text": text[:40], "matching": len(mine), "group": len(metric["repeated"])},
            value,
        )

    if operation in ("longest", "busiestMinute", "sameSecond", "topText"):
        write_projection(
            ctx,
            out,
            own,
            unit="字"
            if operation == "longest"
            else "人"
            if operation == "sameSecond"
            else "次"
            if operation == "topText"
            else "条",
            fmt=(lambda value: "%d 字" % value) if operation == "longest" else None,
        )
    if operation == "longest":
        out.facts("main", records=[dict(row) for row in metric["longest_records"]])
        row = metric["longest"]
        if row and row[2]:
            pid, ts, chars, text, _ = row
            out.group(
                "main",
                ".",
                v=chars,
                x={"pid": pid, "ts": ts, "text": text.strip().replace("\n", " ")[:160]},
            )
            out.facts("main", note="全群一共 %d 条消息，最长这条 %d 字" % (metric["total"], chars))
    elif operation == "busiestMinute":
        out.facts("main", records=[dict(row, members=list(row["members"])) for row in metric["minute_records"]])
        minute, count, people = metric["minute"]
        if count:
            out.group(
                "main",
                ".",
                v=count,
                x={"people": people, "ts": minute * 60000, "text": hour_text(minute * 60000)},
            )
            out.facts("main", note="这一分钟里有 %d 个人同时说话" % people)
    elif operation == "sameSecond":
        out.facts("main", records=[dict(row, members=list(row["members"])) for row in metric["second_records"]])
        second, members = metric["second"]
        if len(members) >= 2:
            out.group(
                "main",
                ".",
                v=len(members),
                x={
                    "members": sorted(members, key=ctx.sort_key),
                    "ts": second * 1000,
                    "text": hour_text(second * 1000),
                },
            )
            out.facts(
                "main",
                note="同一秒里不同发送者的最大人数；共 %d 秒出现过多人同秒"
                % metric["multi_seconds"],
            )
    elif operation == "copyPaste":
        if not metric["copies"]:
            write_unavailable(ctx, out)
            return
        write_people(ctx, out, metric["copies"], unit="条")
        text, count = metric["biggest"]
        out.facts(
            "main",
            note="正文 ≥%d 字且被发过 ≥%d 次的段子：%d 组；最大一组 %d 条「%s」"
            % (
                ctx.param("threshold.rec.copy_min_chars"),
                ctx.param("threshold.rec.copy_min_hits"),
                metric["groups"],
                count,
                text[:40],
            ),
            total=metric["groups"],
        )
    elif operation == "repetitive":
        floor = max(5, sample_min(ctx))
        ctx.declare_floor(floor)
        scored = {
            pid: value for pid, value in metric["ratios"].items() if ctx.count_of(pid) >= floor
        }
        if not scored:
            write_unavailable(ctx, out)
            return
        write_people(ctx, out, scored, unit="%", fmt=lambda v: "%.1f%%" % (v * 100), min_n=floor)
        out.facts(
            "main",
            note="文本重复率 = 1 − 不同非空正文数 ÷ 非空正文条数；无正文媒体不参与；只算发言 ≥%d 条的人" % floor,
            total=len(scored),
        )
    elif operation == "topText":
        for text, count in metric["repeated"].items():
            out.group("main", text, v=count, x={"label": text[:40]})
        if metric["repeated"]:
            out.facts(
                "main",
                note="完全相同（去掉首尾空白）的正文：%d 种被发过不止一次"
                % len(metric["repeated"]),
                total=len(metric["repeated"]),
            )
    elif operation == "emojiBomb":
        best, row = metric["bomb"]
        maxima = metric["personal_bombs"]
        if best < 2 or not maxima:
            write_unavailable(ctx, out)
            return
        write_people(ctx, out, maxima, unit="个")
        pid, ts, chars, text, _ = row
        out.facts(
            "main",
            note="一个人一条消息里最多塞过多少表情；只算 Unicode 表情字符，不含贴纸与 QQ 表情",
            total=len(maxima),
            best={"pid": pid, "count": best, "text": text.strip()[:60], "ts": ts},
        )
    elif operation == "imageBurst":
        bursts, best, pid, maxima = metric
        if not bursts:
            write_unavailable(ctx, out)
            return
        write_people(ctx, out, maxima, unit="张", extra_of=lambda pid: dict(windows=bursts.get(pid,0)))
        out.facts(
            "main",
            note="%d 秒内连发 ≥%d 张图算一次；最猛的一次 %d 张（%s）"
            % (
                ctx.param("threshold.rec.burst_window_seconds"),
                ctx.param("threshold.rec.burst_min_images"),
                best,
                ctx.name_of(pid),
            ),
            total=sum(bursts.values()),
        )
    elif operation == "floodKing":
        runs, longest, (best, pid) = metric.segments, metric.longest, metric.best
        if not runs:
            write_unavailable(ctx, out)
            return
        write_people(ctx, out, runs, unit="段")
        out.facts(
            "main",
            note="与最长连续发言共用事件规则：连续 ≥%d 条、相邻 ≤%d 秒；这里按段数排序，最长 %d 连（%s）"
            % (ctx.param("threshold.msg.flood_min_run"), ctx.param("threshold.msg.flood_max_gap_seconds"), best, ctx.name_of(pid)),
            total=sum(runs.values()),
        )
    elif operation == "sameMillisecond":
        if not metric["equal_total"]:
            write_unavailable(ctx, out)
            return
        write_people(ctx, out, metric["equal"], unit="次")
        out.facts(
            "main",
            note="相邻两条消息时间戳完全相同：共 %d 次（导出精度可能影响这个数）"
            % metric["equal_total"],
            total=metric["equal_total"],
        )
