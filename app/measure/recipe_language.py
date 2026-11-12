"""Language story projections; tokenization and formulae belong to metrics."""

from .context import ratio, sample_min
from .people import write_people, write_projection, write_unavailable
from ..declare.analysis import fingerprint


def language_recipe(operation, metric, ctx, out):
    if operation == "cloud":
        for output, row in metric.items():
            out.facts(output, truncated=row["truncated"], totalOccurrences=row["totalOccurrences"])
            for word, n, sample, sender in row["entries"]:
                extra = {"sample": sample}
                if sender:
                    extra["topSenderPid"] = sender
                out.group(output, word, v=n, x=extra)
    elif operation == "density":
        scores, overall = metric
        write_people(ctx, out, scores, fmt=lambda v: "%.3f 词/字" % v)
        positive = sum(v > 0 for v in scores.values())
        if positive:
            out.facts(
                "main",
                note="非标点分词数 ÷ 汉字数；全群 %.3f；只算 ≥%d 字的人（分词率不能证明实词或虚词偏好）"
                % (overall, ctx.param("threshold.word.density_min_chars")),
                total=positive,
            )
    elif operation == "repeatInMsg":
        hits = {pid: n for pid, n in metric.items() if n}
        write_people(ctx, out, hits, unit="条")
        if hits:
            out.facts(
                "main",
                note="一条消息里同一个词出现 ≥%d 次的条数；全群共 %d 条"
                % (ctx.param("threshold.word.repeat_in_msg_min"), sum(hits.values())),
                total=sum(hits.values()),
            )
    elif operation == "punctOnly":
        if not metric.rows:
            write_unavailable(ctx, out)
            return
        floor = sample_min(ctx)
        ctx.declare_floor(floor)
        hits = {pid: n for pid, n in metric.punct_only.items() if n}
        scored = {pid: n for pid, n in hits.items() if ctx.count_of(pid) >= floor}
        write_people(ctx, out, scored, unit="条", min_n=floor)
        if scored:
            total = sum(hits.values())
            out.facts(
                "main",
                note="整条消息去掉标点后什么都不剩；全群共 %d 条、占 %.1f%%"
                % (total, ratio(total, ctx.total) * 100),
                total=total,
            )
    elif operation in ("abbrev", "kaomoji"):
        counts = metric.abbreviations if operation == "abbrev" else metric
        for word, n in counts.items():
            out.group("main", word, v=n, x={"word": word, "label": word})
        if counts:
            note = (
                "全大写或 ≤5 字母的字母词：%d 种、共 %d 次" % (len(counts), sum(counts.values()))
                if operation == "abbrev"
                else "括号里 1–%d 个字符、不含汉字与字母数字的片段：%d 种、共 %d 次"
                % (ctx.param("threshold.word.kaomoji_max_chars"), len(counts), sum(counts.values()))
            )
            out.facts("main", note=note)
    elif operation == "emojiPos":

        def own(pid):
            counts = metric.personal_positions.get(pid, {})
            if not counts:
                return 0, "", None, 0
            pos = min(counts, key=lambda key: (-counts[key], key))
            return (
                counts[pos],
                "%s · %d 条" % (pos, counts[pos]),
                {"pos": pos, "total": sum(counts.values()), "kinds": len(counts)},
                sum(counts.values()),
            )

        write_projection(ctx, out, own, unit="条")
        if metric.positions:
            for label in ("单独", "句尾", "句中"):
                out.group("main", label, v=metric.positions.get(label, 0), x={"label": label})
            out.facts(
                "main",
                note="带表情的消息里：整条几乎只有表情算「单独」，落在最后 6 个字符内算「句尾」，其余「句中」",
            )
    elif operation == "habit":
        floor = sample_min(ctx)
        ctx.declare_floor(floor)
        preferences = {
            pid: list(rows) for pid, rows in metric.items() if rows and ctx.count_of(pid) >= floor
        }
        scores = {pid: max(row["score"] for row in rows) for pid, rows in preferences.items()}
        # thaw values for the mutable JSON emission contract.
        preferences = {pid: [dict(row) for row in rows] for pid, rows in preferences.items()}
        write_people(
            ctx,
            out,
            scores,
            min_n=floor,
            extra_of=lambda pid: {"preferences": preferences[pid]} if pid in preferences else None,
        )
        if preferences:
            out.facts("main", note="个人词频平方 × 全群词频倒数；只算发言 ≥%d 条的人" % floor)
    elif operation == "punctPersona":
        floor = sample_min(ctx)
        ctx.declare_floor(floor)
        persona, vectors = metric
        if not persona:
            write_people(ctx, out, {}, min_n=floor, absent=None)
            return
        write_people(
            ctx,
            out,
            {},
            min_n=floor,
            text_of=persona.get,
            extra_of=lambda pid: (
                {"label": persona[pid], "vector": list(vectors[pid])} if pid in persona else None
            ),
        )
        from collections import Counter

        counts = Counter(persona.values())
        out.facts(
            "main",
            note="17 种标点的每千字密度向量做 k-means（k=2）：%s；只算发言 ≥%d 条的人"
            % (" / ".join("%s %d 人" % row for row in counts.most_common()), floor),
        )
    elif operation == "pairs":

        def own(pid):
            mine = metric.get(pid, {})
            if not mine:
                return 0, "", None, 0
            best = max(mine, key=mine.get)
            return (
                len(mine),
                "推动 %d 条拼词，最常用「%s」" % (len(mine), best),
                {"pairs": len(mine), "best": best},
                None,
            )

        write_projection(ctx, out, own, unit="条")
        for row in ctx.word_pairs or ():
            a, b = str(row.get("a", "")), str(row.get("b", ""))
            ab = str(row.get("ab", "")) or a + b
            out.group(
                "main",
                fingerprint([a, b, ab]),
                v=int(row.get("freq", 0) or 0),
                x={
                    "a": a,
                    "b": b,
                    "ab": ab,
                    "pmi": float(row.get("pmi", 0) or 0),
                    "score": float(row.get("score", 0) or 0),
                },
            )
        if ctx.word_pairs:
            out.facts("main", note="按 PMI + 左右熵筛出的拼词建议；合并后词表里就会多出这个词")
