"""Network and social readings projected into report contracts."""

import hashlib, json
from .context import pct, ratio, fmt_num, sample_min
from .people import write_people, write_projection, write_unavailable
from .projection import best_of


def relation_key(a, b):
    return hashlib.sha256(
        json.dumps([a, b], ensure_ascii=False, separators=(",", ":")).encode("utf8")
    ).hexdigest()[:24]


def social_recipe(operation, metric, ctx, out):
    if operation == "pagerank":
        scores = metric["scores"]
        if not scores:
            write_unavailable(ctx, out)
            return
        write_people(ctx, out, scores, fmt=lambda v: "%.4f" % v)
        out.facts(
            "main",
            note="@ 有向图（%d 人 / %d 条边）上的 PageRank，阻尼 %.2f、%d 轮；分高说明「被重要的人 @」"
            % (
                metric["nodes"],
                metric["edges"],
                ctx.param("threshold.social.pagerank_damping"),
                ctx.param("threshold.social.pagerank_rounds"),
            ),
            total=metric["nodes"],
        )
    elif operation == "focus":
        floor = sample_min(ctx)
        ctx.declare_floor(floor)
        rows = metric["focus"]
        scored = {pid: round(row[0], 3) for pid, row in rows.items()
                  if ctx.count_of(pid) >= floor and row[2] >= 3}
        write_people(
            ctx,
            out,
            scored,
            min_n=floor,
            fmt=pct,
            absent=None,
            extra_of=lambda pid: {"target": rows[pid][1], "contacts": rows[pid][2]} if pid in scored else None,
        )
        if scored:
            out.facts(
                "main",
                note="合并统计 @ 和引用回复，同条消息对同一人只计一次。至少发起 3 次才参与，有 %d 人的互动至少一半指向同一人。"
                % sum((rows[pid][0] >= 0.5 for pid in scored)),
                total=len(scored),
            )
    elif operation == "cited":
        floor = sample_min(ctx)
        ctx.declare_floor(floor)
        scored = {
            pid: value for pid, value in metric["scores"].items() if ctx.count_of(pid) >= floor
        }
        write_people(ctx, out, scored, min_n=floor)
        positive = sum((v > 0 for v in scored.values()))
        if positive:
            overall = metric["overall"]
            out.facts(
                "main",
                note="全群每百条发言平均被引用 %.1f 次。同一条可被多次引用。"
                % (overall * 100),
                total=positive,
            )
    elif operation == "triad":
        if not metric["nodes"]:
            return
        n, e, t = (metric["nodes"], metric["edges"], metric["triangleIncidences"])
        out.group("main", ".", v=t, d=fmt_num(t, " 个"))
        out.facts(
            "main",
            examples=[list(row) for row in metric["examples"]],
            triangles=metric["triangles"],
            nodes=n,
            edges=e,
            note="把 @ 与回复合并成无向图：%d 人 / %d 条边 / %d 次三角形顶点参与（每个三点闭环计 3 次，独立闭环 %d 个）"
            % (n, e, t, metric["triangles"]),
        )
    elif operation in ("balance", "arrow"):
        rows = metric[operation]

        def own(pid):
            row = rows.get(pid)
            if not row:
                return None if operation == "balance" else (0.0, "", None, 0)
            if operation == "balance":
                score, total, partner, forward, back = row
                return (
                    round(score, 4),
                    "和 %s 对等 %.0f%%（%d ↔ %d）"
                    % (ctx.name_of(partner), score * 100, forward, back),
                    {"partner": partner, "partnerName": ctx.name_of(partner), "total": total},
                    total,
                )
            value, target = row
            return (
                value,
                "对 %s 单向 %d 次" % (ctx.name_of(target), value),
                {"target": target, "targetName": ctx.name_of(target)},
                value,
            )

        write_projection(
            ctx,
            out,
            own,
            unit="%" if operation == "balance" else "次",
            absent=None if operation == "balance" else 0.0,
            fmt=(lambda v: "对等 %.0f%%" % (v * 100)) if operation == "balance" else None,
        )
        matched = 0
        if operation == "balance":
            for pair, (total, score, a, b, forward, back) in metric["balancedPairs"].items():
                out.group(
                    "main",
                    relation_key(*pair),
                    v=total,
                    d="对等 %.0f%%（%d ↔ %d）" % (score * 100, forward, back),
                    x={
                        "a": a,
                        "b": b,
                        "balance": round(score, 3),
                        "forward": forward,
                        "backward": back,
                    },
                )
                matched += 1
        else:
            for (a, b), value in metric["arrowPairs"].items():
                out.group(
                    "main",
                    relation_key(a, b),
                    v=value,
                    d="%d 次 · 对方一次没回" % value,
                    x={"a": a, "b": b},
                )
                matched += 1
        if matched:
            out.facts(
                "main",
                note=(
                    "双方各发起至少 2 次互动，较少一方达到另一方的 80%% 才计入。共 %d 对"
                    if operation == "balance"
                    else "单向 ≥10 次、反向 0 次；共 %d 对"
                )
                % matched,
            )
    elif operation in ("at", "reply"):
        edges = metric.at if operation == "at" else metric.replies
        nodes = dict.fromkeys((pid for pair in edges for pid in pair))
        if not edges:
            return
        for pid in nodes:
            out.group("main", pid, v=metric.count.get(pid, 0))
        for (a, b), n in edges.items():
            out.edge("main", relation_key(a, b), a, b, v=n)
        out.facts(
            "main",
            note="%s：%d 人 / %d 条边 / %d 次互动"
            % (
                "@ 元素建的有向边" if operation == "at" else "回复元素反查原消息建的边",
                len(nodes),
                len(edges),
                sum(edges.values()),
            ),
        )
    elif operation == "isolated":
        if not ctx.per:
            return
        degree, threshold = (metric["degree"], metric["degreeThreshold"])
        picked = sum((degree.get(pid, 0) <= threshold for pid in ctx.per))
        minimum = min((degree.get(pid, 0) for pid in ctx.per), default=0)
        write_people(
            ctx,
            out,
            {pid: float(degree.get(pid, 0)) for pid in ctx.per},
            unit="个",
            extra_of=lambda pid: {"messages": ctx.count_of(pid)},
        )
        out.facts(
            "main",
            note="互动度数（@ + 回复的对手数）≤ 全群 10%% 分位（%.0f）的人，共 %d 人；按度数升序"
            % (threshold, picked),
            total=picked,
            minimumDegree=minimum,
            minimumPeople=sum((degree.get(pid, 0) == minimum for pid in ctx.per)),
            examples=sorted(
                (pid for pid in ctx.per if degree.get(pid, 0) == minimum), key=ctx.sort_key
            )[:6],
        )
    elif operation in ("interactSent", "interactRecv"):
        counts = (
            metric.interaction_sent if operation == "interactSent" else metric.interaction_received
        )
        if not counts:
            write_unavailable(ctx, out)
            return
        write_people(ctx, out, {pid: float(n) for pid, n in counts.items()}, unit="次")
        out.facts(
            "main",
            note=("全群发出互动 %d 次" if operation == "interactSent" else "全群被互动 %d 次")
            % sum(counts.values()),
            total=len(counts),
        )
    elif operation == "interactVerbs":
        verbs = metric.verbs

        def own(pid):
            mine = metric.personal_verbs.get(pid, {})
            if not mine:
                return (0, "", None, 0)
            verb, value = best_of(mine)
            return (
                value,
                "%s %d 次" % (verb, value),
                {"verb": verb, "verbs": len(mine), "total": sum(mine.values())},
                sum(mine.values()),
            )

        write_projection(ctx, out, own, unit="次")
        total = sum(verbs.values())
        for verb, value in verbs.items():
            out.group(
                "main",
                verb,
                v=value,
                d="%d 次 · %.1f%%" % (value, ratio(value, total) * 100),
                x={"x": verb},
            )
        if total:
            facts = {"note": "共 %d 次互动，%d 种动作" % (total, len(verbs))}
            tails = getattr(metric, "interact_tails", None)
            if tails:
                top_tails = sorted(tails.items(), key=lambda kv: (-kv[1], kv[0]))[:8]
                facts["tailExamples"] = [
                    {"text": tail, "count": count} for tail, count in top_tails
                ]
            out.facts("main", **facts)
    elif operation == "forward":
        counts = metric["forwards"]
        values = {pid: int(counts.get(pid, 0)) for pid in out.roster}
        write_people(ctx, out, values, unit="份", extra_of=lambda pid: {
            "messages": int(metric["forward_messages"].get(pid, 0)),
            "share": ratio(metric["forward_messages"].get(pid, 0), ctx.count_of(pid)),
            "containedMessages": int(metric["forward_contained"].get(pid, 0)),
            "unexpanded": int(metric["forward_unknown"].get(pid, 0)),
        })
        total = sum(values.values())
        people = sum(n > 0 for n in values.values())
        contained = sum(metric["forward_contained"].values())
        unknown = sum(metric["forward_unknown"].values())
        note = "每个顶层合并聊天记录记一份，不把内含消息归于搬运者；未提供内含数量的份数单独标记。"
        out.facts("main", note=note, total=people)
        out.group("summary", ".", v=total, x={"people": people,
                  "messages": sum(metric["forward_messages"].values()),
                  "containedMessages": contained, "unexpanded": unknown})
        out.facts("summary", note=note)
        for key, label, value in (("people", "参与搬运人数", people),
                                  ("contained", "已知内含消息数", contained),
                                  ("unknown", "内含数量未知的份数", unknown)):
            out.detail("summary", key, v=value, x={"label": label})
    else:
        field, unit, note = {
            "forward": ("forwards", "条", "全群合并转发 %d 条"),
            "replySent": ("sent", "条", "全群回复 %d 条"),
            "replyRecv": ("received", "次", "全群被回复 %d 次"),
            "atSent": ("mentions_sent", "次", "全群 @ 了 %d 次"),
            "atRecv": ("mentioned", "次", "全群被 @ 了 %d 次"),
            "linkCount": ("links", "条", "全群带链接的消息 %d 条"),
        }[operation]
        counts = (
            metric[field]
            if isinstance(metric, dict) or hasattr(metric, "keys")
            else getattr(metric, field)
        )
        scored = {pid: float(n) for pid, n in counts.items() if pid in ctx.per and n > 0}
        write_people(
            ctx,
            out,
            scored,
            unit=unit,
            extra_of=(lambda pid: {"share": ratio(counts.get(pid, 0), ctx.count_of(pid))})
            if operation == "replySent"
            else None,
        )
        if scored:
            out.facts("main", note=note % sum(scored.values()), total=len(scored))
