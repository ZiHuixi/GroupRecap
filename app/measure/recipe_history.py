"""Named history and role projections; no message traversal."""

from collections import Counter


from .people import write_people, write_projection

from .datasets.events import KIND_LABELS

from .projection import best_of

from ..declare.analysis import fingerprint


def _necro(metric, ctx, out) -> None:
    write_projection(
        ctx,
        out,
        lambda pid: _own_necro(metric, ctx, pid),
        unit="天",
        fmt=lambda value: "%.2f 天" % value,
    )
    if metric[0] is None:
        return
    best, at, reference, count, source, target, ts, text = metric[0]
    out.facts("main", records=[dict(row) for row in metric[2]])
    if reference >= 0:
        out.group(
            "main",
            ".",
            v=round(best, 2),
            x={
                "pid": source,
                "replyPid": target,
                "ts": ts,
                "sample": text.strip()[:80],
                "days": best,
            },
        )
        out.facts("main", note="被回复的消息距自己发出多久；共 %d 次有效回溯" % count)


def _types(metric, ctx, out) -> None:
    write_projection(ctx, out, lambda pid: _own_types(metric, pid), unit="条")
    points = []
    for month, row in metric["monthly"].items():
        total, counts, shares = row["total"], row["counts"], dict(row["shares"])
        out.group("main", month, v=total, x={**shares, "counts": dict(counts)})
        points.append(shares)
    if points:
        top = sorted(KIND_LABELS, key=lambda pair: -sum(point[pair[0]] for point in points))[:4]
        out.facts(
            "main",
            note="每条是当月各类型占比（%）；占比最高的四类："
            + "、".join(
                "%s %.1f%%" % (label, sum(point[key] for point in points) / len(points))
                for key, label in top
            ),
        )


def _system(metric, ctx, out) -> None:
    write_projection(ctx, out, lambda pid: _own_system(metric, pid), unit="次")
    counts = metric["systems"]
    for label, count in counts.items():
        out.group("main", label, v=count, x={"label": label})
    if counts:
        total = sum(counts.values())
        out.facts(
            "main",
            note="报告范围内 %d 条消息里系统事件 %d 条，占 %.1f%%"
            % (metric["event_count"], total, total / max(metric["event_count"], 1) * 100),
        )


def _own_necro(metric, ctx, pid):
    row = metric[1].get(pid)
    if row is None:
        return 0.0, "", None, 0
    best, at, ref, n, source, reply, ts, text = row
    return (
        round(best, 2),
        "%s 隔了 %.1f 天才回他" % (ctx.name_of(reply), best),
        {"ref": ref, "times": n, "replyPid": reply},
        n,
    )


def _own_types(metric, pid):
    counts = metric["personal_types"].get(pid, {})
    if not counts:
        return 0.0, "", None, 0
    name, value = best_of(counts)
    return (
        float(value),
        "%s · %d 条" % (dict(KIND_LABELS).get(name, name), value),
        {"kind": name, "kinds": len(counts), "total": sum(counts.values())},
        value,
    )


def _own_system(metric, pid):
    counts = metric["personal_systems"].get(pid, {})
    if not counts:
        return 0.0, "", None, 0
    name, value = best_of(counts)
    return (
        float(value),
        "「%s」%d 次" % (name, value),
        {"event": name, "total": sum(counts.values())},
        value,
    )


def _recall(metric, ctx, out):
    counts = metric["recalls"]
    write_people(ctx, out, counts, unit="次")
    if counts:
        out.facts(
            "main",
            note="全群撤回 %d 次（撤回提示是系统消息，不进正文统计）" % sum(counts.values()),
            total=len(counts),
        )


def _qa_role(metric, ctx, out) -> None:
    """谁专门问、谁专门答。"""
    pairs, scored, qa_of, partner_of, floor = (
        metric[k] for k in ("pairs", "scored", "roles", "partners", "floor")
    )
    write_people(
        ctx,
        out,
        {key: float(qa_of.get(key, Counter()).get("answer", 0)) for key in out.roster},
        unit="次",
        extra_of=lambda key: {
            "asked": qa_of.get(key, Counter()).get("ask", 0),
            "answered": qa_of.get(key, Counter()).get("answer", 0),
            "partner": partner_of[key][0] if key in partner_of else "",
            "partnerTimes": partner_of[key][1] if key in partner_of else 0,
        },
    )
    for (source, target), value in pairs.items():
        out.group(
            "main",
            fingerprint([source, target]),
            v=value,
            x={"from": source, "to": target, "eligible": (source, target) in scored},
        )
    note = "提问 = 含问号或句首/句尾疑问词；回答 = 回复别人的提问；同一对 ≥%d 次才上榜" % floor
    out.facts(
        "main",
        note=note,
        minimumPairCount=floor,
        fallbackToAll=not any((value >= floor for value in pairs.values())),
    )


def _newcomers(metric, ctx, out):
    people = metric["people"]
    all_messages = sum(row["messages"] for row in people.values())
    active = sum(row["messages"] > 0 for row in people.values())
    total_events = sum(row["events"] for row in people.values())
    out.group("main", ".", v=len(people), x={
        "events": total_events,
        "activePeople": active,
        "silentPeople": len(people) - active,
        "messages": all_messages,
        "activeShare": active / len(people) if people else 0.0,
        "knownPeople": len(people),
        "unresolvedPeople": metric["unresolvedEvents"],
    }, state="ok" if people else "not_applicable")
    out.facts("main", note="仅统计有结构化目标身份的加群事件；首次出现不等于入群，入群不等于首次入群。")
    for pid, row in sorted(people.items(), key=lambda pair: ctx.sort_key(pair[0])):
        out.person("people", pid, v=row["messages"], n=row["messages"],
                   d="%d 条 · %d 天活跃" % (row["messages"], row["days"]),
                   x={key: row[key] for key in ("joined", "joinTs", "days", "events")})
    out.facts("people", note="发言数只计最早可证实入群事件之后的消息；无发言成员仍计入群级人数。")


def history_recipe(op, metric, ctx, out):
    if op == "newcomers":
        return _newcomers(metric, ctx, out)
    {"necro": _necro, "types": _types, "system": _system, "recall": _recall, "qaRole": _qa_role}[
        op
    ](metric, ctx, out)
