"""Culture metric evidence projected as report facts."""

from .people import write_people, write_projection, write_unavailable
from .recipe_topic import thaw
from ..declare.analysis import fingerprint

_STAT_LABELS = {
    "messages": "输入消息数",
    "documents": "参与统计的消息数",
    "stageA1": "阶段 A1 候选",
    "stageA2": "阶段 A2 候选",
    "copypastaFamilies": "复制粘贴家族数",
    "candidates": "候选总数",
    "kept": "保留",
    "suppressed": "被子串抑制",
    "texts": "文本条数",
    "vocabulary": "候选词数",
    "scannedSpans": "扫描片段数",
    "passed": "通过筛选数",
    "inDict": "已在词典中的数量",
    "distinct": "不同数字串数",
    "familyCount": "待审核表达家族数",
    "familyCandidateCount": "表达家族候选总数",
    "familiesTruncated": "家族输出达到上限",
    "candidateTermsTotal": "家族检索原始表达数",
    "candidateTermsScanned": "家族检索已扫描表达数",
    "candidateTermsTruncated": "家族检索达到上限",
}


def culture_recipe(op, m, ctx, out):
    if op in ("hot", "short", "numeric"):

        def own(pid):
            row = m["best"].get(pid)
            if row is None:
                return (0.0, "", None, 0)
            text, n = row
            extra = {"text": text, "candidates": len(m["shown"])}
            if op == "hot":
                extra["top"] = [dict(row) for row in m["personal_top"].get(pid, ())]
            return (float(n), text, extra, n)

        write_projection(ctx, out, own, unit="次")
        for row in m["shown"]:
            if row["text"]:
                out.group(
                    "main",
                    row["text"],
                    v=row["count"],
                    x={
                        "label": row["text"],
                        **(
                            {"samples": list(m["examples"].get(row["text"], ()))}
                            if op == "numeric"
                            else {}
                        ),
                        **{k: v for k, v in thaw(row).items() if k not in ("text", "count")},
                    }
                    if op != "hot"
                    else {
                        "label": row["text"],
                        **thaw(row),
                        "senderSamples": [dict(sender) for sender in m["sender_samples"].get(row["text"], ())],
                    },
                )
        if m["shown"]:
            if op == "hot":
                out.facts(
                    "main",
                    total=len(m["shown"]),
                    note="共 %d 种通过独立支持筛选的表达候选；按命中消息数排列，不自动判定为梗"
                    % len(m["shown"]),
                )
            else:
                out.facts(
                    "main",
                    total=len(m["shown"]),
                    note="共 %d 个数字串（出现 ≥%d 次），裸发率越高越像梗"
                    % (len(m["shown"]), int(m["stats"].get("min_occ", 10))),
                )
    elif op == "verdicts":

        def own(pid):
            n = m["personal_totals"].get(pid, 0)
            return (
                float(n),
                "使用过 %d 种表达" % n,
                {"total": n},
                n,
            )

        write_projection(ctx, out, own, unit="种")
        for label, n in m["evidence"].items():
            out.group("main", label, v=n, x={"label": label})
        out.facts(
            "main",
            total=len(m["candidates"]),
            note="共 %d 种表达候选；多人使用（≥2人）、跨日使用（≥2天）、多轮复用（≥2轮）、有字面变体（≥2种原文）分别计候选种数。维度非互斥，不可相加；不自动判定为梗。"
            % len(m["candidates"]),
        )
    elif op in ("stats", "shortStats", "numericStats"):
        for key, n in m["stats"].items():
            if isinstance(n, (int, float)):
                out.detail("main", key, v=int(n), x={"label": _STAT_LABELS.get(key, key), "ok": True})
        if op == "stats":
            out.detail(
                "main",
                "actualSuppressed",
                v=len(m["suppressed"]),
                x={"label": "实际被抑制的候选", "ok": True},
            )
            out.facts(
                "main",
                note="表达候选挖掘：保留使用证据与筛选统计，不自动判定为梗；相同输入与参数的预处理结果可以复用",
                allCandidates=thaw(m["candidates"]),
                suppressedCandidates=thaw(m["suppressed"]),
                families=thaw(m["stats"].get("families", ())),
            )
        else:
            out.detail(
                "main", "output", v=len(m["candidates"]), x={"label": "输出条数", "ok": True}
            )
            out.facts(
                "main",
                note="短表达通道：按原文连续边界发现候选，结合跨日复用与使用人数判断"
                if op == "shortStats"
                else "数字串清单不自动判定为梗，裸发率只是一列读数",
            )
    elif op in ("repeatFollowers", "repeatInitiators"):
        counts = m["followers" if op == "repeatFollowers" else "initiators"]
        if not counts:
            return write_unavailable(ctx, out)
        example = {}
        if op == "repeatInitiators":
            for event in m["events"]:
                pid = event["initiator"]
                if pid not in example or event["count"] > example[pid][0]:
                    example[pid] = (event["count"], event["text"])
        write_people(
            ctx,
            out,
            counts,
            unit="次",
            extra_of=lambda pid: {"text": example[pid][1]} if pid in example else None,
        )
        out.facts(
            "main",
            note=(
                "共 %d 人接着复读过；按本人跟随条数计，包含两条形成的跟随及同人重复"
                if op == "repeatFollowers"
                else "共 %d 人起过头；按达到门槛的事件段数计，不证明原创"
            )
            % len(counts),
            total=len(counts),
        )
    elif op in ("repeat", "chain"):

        def own(pid):
            n = m["initiators"].get(pid, 0)
            followed = m["followers"].get(pid, 0)
            if not n and (not followed):
                return (0.0, "", None, 0)
            return (
                float(n),
                "起头 %d 段；本人接着复读 %d 次" % (n, followed),
                {"segments": n, "followed": followed},
                n or followed,
            )

        write_projection(ctx, out, own, unit="段")
        for row in m["events"]:
            key = fingerprint([row["text"], row["ts"], row["first_index"], row["index"]])
            extra = thaw(row)
            v = extra.pop("count")
            extra.pop("first_index")
            extra.pop("index")
            extra["label"] = row["text"]
            if op == "repeat":
                extra.pop("text")
            out.group("main", key, v=v, x=extra)
        if m["events"]:
            out.facts(
                "main",
                note=(
                    "共 %d 段复读事件（窗口内相同文本连续出现达到所设门槛）"
                    if op == "repeat"
                    else "共 %d 段接龙"
                )
                % len(m["events"]),
                total=len(m["events"]),
            )
    else:
        raise ValueError(op)
