"""Relationship readings with explicit subjects and evidence."""

from .context import sample_min
from .people import write_people, write_projection, write_unavailable
from ..declare.analysis import fingerprint


def relation_recipe(operation, metric, ctx, out):
    if operation == "ignored":
        floor = max(5, sample_min(ctx))
        ctx.declare_floor(floor)
        scored = {pid: row[0] for pid, row in metric.items() if row[1] >= floor}
        write_people(
            ctx,
            out,
            scored,
            unit="%",
            fmt=lambda v: "%.1f%%" % (v * 100),
            min_n=floor,
            n_of=lambda pid: metric.get(pid, (0, 0))[1],
        )
        if scored:
            total = sum(row[1] for row in metric.values())
            overall = sum(row[0] * row[1] for row in metric.values()) / total
            out.facts(
                "main",
                note="被 @ 后 %d 分钟内未开口的比例；末尾观察不足的事件不参与；不推断是否看见或故意不回应。全群 %.1f%%"
                % (ctx.param("threshold.rel.ignored_seconds") // 60, overall * 100),
                total=total,
            )
    elif operation in ("chain", "selfReply"):
        counts = metric.reply_chain if operation == "chain" else metric.self_reply
        if not counts:
            write_unavailable(ctx, out)
            return
        targets = metric.chain_targets if operation == "chain" else {}
        write_people(ctx, out, counts, unit="次", extra_of=lambda pid: (
            {"target": max(targets[pid], key=targets[pid].get),
             "targetTimes": max(targets[pid].values())} if pid in targets else None))
        out.facts(
            "main",
            note="同一个人连着回复同一个人的次数（中间没换目标才算）"
            if operation == "chain"
            else "回复的对象是自己；共 %d 条" % sum(counts.values()),
            total=sum(counts.values()),
        )
    elif operation in ("closest", "intimate", "interact"):
        if operation == "closest":
            pairs, personal = metric["pairs"], metric["nearest"]
        else:
            pairs, personal = metric

        def own(pid):
            n, partner = personal.get(pid, (0, ""))
            return (n, None, {"partner": partner, "total": n}, n) if partner else (0, "", None, 0)

        write_projection(ctx, out, own, unit="次")
        for (a, b), n in pairs.items():
            out.group("main", fingerprint([a, b]), v=n, x={"a": a, "b": b})
        if pairs:
            note = (
                "@ 与回复合并计权；双向合计后按次数排"
                if operation == "closest"
                else "互动动作（戳一戳、拍一拍…）的发起与受者合并计权"
                if operation == "interact"
                else "两个人交替发言、相邻两条间隔 ≤%d 秒的次数"
                % ctx.param("threshold.rel.intimate_seconds")
            )
            out.facts("main", note=note)
    elif operation == "oneArrow":
        rows, best = metric
        for (a, b), (n, back, score) in rows.items():
            out.group("main", fingerprint([a, b]), v=round(score, 3),
                      x={"from": a, "to": b, "back": back, "forward": n,
                         "share": n / (n + back)})
        write_people(
            ctx,
            out,
            {pid: row[0] for pid, row in best.items()},
            unit="分",
            extra_of=lambda pid: (
                {"to": best[pid][1], "back": best[pid][2], "forward": best[pid][3]} if pid in best else None
            ),
        )
        if best:
            out.facts(
                "main",
                note="单向 ≥%d 次、至少是反向的 %.0f 倍；分数 = (正向−反向) × 正向 ÷ 双向合计。同时展示原次数与方向份额，不代表感情"
                % (
                    ctx.param("threshold.rel.one_arrow_min"),
                    ctx.param("threshold.rel.one_arrow_factor"),
                ),
            )
    elif operation == "hobby":
        candidates, rows, best = metric
        if len(candidates) < 2:
            write_unavailable(ctx, out)
            return
        for (a, b), (score, shared) in rows.items():
            out.group(
                "main",
                fingerprint([a, b]),
                v=score,
                x={"from": a, "to": b, "sharedPids": list(shared), "sharedCount": len(shared)},
            )
        write_people(
            ctx,
            out,
            {pid: row[0] for pid, row in best.items()},
            extra_of=lambda pid: {"with": best[pid][1]} if pid in best else None,
        )
        if best:
            out.facts(
                "main",
                referencePeople=list(candidates),
                note="只比发言最多的 %d 人，且 @ 对象 ≥%d 个才参与；相似度 = 共同对象 ÷ 并集"
                % (
                    ctx.param("threshold.rel.hobby_top"),
                    ctx.param("threshold.rel.hobby_min_edges"),
                ),
            )
    elif operation == "pet":
        floor = max(5, sample_min(ctx))
        ctx.declare_floor(floor)
        scored = metric["pet"]
        if not scored:
            write_unavailable(ctx, out)
            return
        write_people(ctx, out, scored, unit="次/条", fmt=lambda v: "%.2f 次/条" % v, min_n=floor)
        out.facts(
            "main",
            note="(被 @ 次数 + 被互动次数) ÷ 发言条数；只展示收到这些互动的成员，不给零值成员贴群欺标签",
            total=len(scored),
        )
    elif operation == "replyTendency":
        minimum = ctx.param("threshold.rel.tendency_min_messages")
        ctx.declare_floor(minimum)
        scored = metric["tendency"]
        if not scored:
            write_unavailable(ctx, out)
            return
        write_people(ctx, out, scored, unit="%", fmt=lambda v: "%.1f%%" % (v * 100), min_n=minimum,
                     extra_of=lambda pid: {"count": round(scored.get(pid, 0) * ctx.count_of(pid))})
        out.facts(
            "main",
            note="发出的消息里有多少条是「回复」；只算发言 ≥%d 条的人" % minimum,
            total=len(scored),
        )
    elif operation == "cold":
        minimum = ctx.param("threshold.rel.tendency_min_messages")
        flags = metric["cold"]
        details = {pid: {"count": metric["counts"][pid]} for pid, flag in flags.items() if flag}
        write_people(
            ctx, out, flags, min_n=minimum, fmt=lambda v: "是" if v else "否", extra_of=details.get
        )
        if details:
            out.facts(
                "main",
                note="发言 ≥%d 条，但被回复、被 @、被互动都是 0；共 %d 人"
                % (minimum, len(details)),
                total=len(details),
            )
