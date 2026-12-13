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
            total = sum((row[1] for row in metric.values()))
            overall = sum((row[0] * row[1] for row in metric.values())) / total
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
        write_people(
            ctx,
            out,
            counts,
            unit="次",
            extra_of=lambda pid: (
                {
                    "target": max(targets[pid], key=targets[pid].get),
                    "targetTimes": max(targets[pid].values()),
                }
                if pid in targets
                else None
            ),
        )
        out.facts(
            "main",
            note="同一个人连着回复同一个人的次数（中间没换目标才算）"
            if operation == "chain"
            else "回复的对象是自己；共 %d 条" % sum(counts.values()),
            total=sum(counts.values()),
        )
    elif operation in ("closest", "interact"):
        if operation == "closest":
            pairs, personal = (metric["pairs"], metric["nearest"])
        else:
            pairs, personal = metric

        def own(pid):
            n, partner = personal.get(pid, (0, ""))
            if not partner:
                return (0, "", None, 0)
            extra = {"partner": partner, "total": n}
            if operation == "closest":
                sent = metric["dataset"].combined.get((pid, partner), 0)
                extra.update(sent=sent, received=n - sent)
            return n, None, extra, n

        write_projection(ctx, out, own, unit="次")
        for (a, b), n in pairs.items():
            extra = {"a": a, "b": b}
            if operation == "closest":
                forward = metric["dataset"].combined.get((a, b), 0)
                extra.update(forward=forward, backward=n - forward)
            out.group("main", fingerprint([a, b]), v=n, x=extra)
        if pairs:
            note = (
                "按双方发起的 @ 和引用回复合计排名，包含单向记录。同一条消息对同一人只计一次。"
                if operation == "closest"
                else "互动动作（戳一戳、拍一拍…）的发起与受者合并计权"

            )
            out.facts("main", note=note)
    elif operation == "oneArrow":
        rows, best = metric
        for (a, b), (n, back, score) in rows.items():
            out.group(
                "main",
                fingerprint([a, b]),
                v=round(score, 3),
                x={"from": a, "to": b, "back": back, "forward": n, "share": n / (n + back)},
            )
        write_people(
            ctx,
            out,
            {pid: row[0] for pid, row in best.items()},
            unit="分",
            extra_of=lambda pid: (
                {"to": best[pid][1], "back": best[pid][2], "forward": best[pid][3]}
                if pid in best
                else None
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
        write_people(
            ctx,
            out,
            scored,
            unit="%",
            fmt=lambda v: "%.1f%%" % (v * 100),
            min_n=minimum,
            extra_of=lambda pid: {"count": round(scored.get(pid, 0) * ctx.count_of(pid))},
        )
        out.facts(
            "main",
            note="发出的消息里有多少条是「回复」；只算发言 ≥%d 条的人" % minimum,
            total=len(scored),
        )
