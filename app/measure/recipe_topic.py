"""Topic recipes expose evidence without rescanning text or tokens."""

from .context import sample_min, median
from .people import write_people, write_projection
from .projection import best_of


def thaw(value):
    from collections.abc import Mapping

    if isinstance(value, Mapping):
        return {key: thaw(row) for key, row in value.items()}
    if isinstance(value, (tuple, list, frozenset)):
        return [thaw(row) for row in value]
    return value


def topic_recipe(operation, metric, ctx, out):
    if operation == "surge":
        candidates, personal = metric

        def own(pid):
            row = personal.get(pid)
            if not row:
                return None
            word, day, peak, z = row["word"], row["day"], row["count"], row["z"]
            return (
                float(peak),
                "「%s」%s 那天 %d 次（z=%.1f）" % (word, day, peak, z),
                {"word": word, "day": day, "z": round(z, 2)},
                peak,
            )

        write_projection(ctx, out, own, unit="条")
        if candidates:
            best = max(candidates, key=lambda row: row["z"])
            out.group(
                "main",
                ".",
                v=best["count"],
                x={"text": best["word"], "day": best["day"], "z": best["z"]},
            )
            out.facts(
                "main",
                note="总量 ≥%d 次的词里，单日偏离日均 ≥%.1f 个标准差算突增；共 %d 个词突增过"
                % (
                    ctx.param("threshold.topic.surge_min_total"),
                    ctx.param("threshold.topic.surge_z"),
                    len(candidates),
                ),
                candidates=thaw(candidates),
            )
    elif operation == "question":
        asked = {pid: n for pid, n in metric.question_count.items() if pid}
        floor = max(3, sample_min(ctx) // 2)
        write_people(ctx, out, asked, unit="次", min_n=floor, n_of=lambda pid: asked.get(pid, 0),
                     extra_of=lambda pid: {"text":"\n\n".join(metric.question_examples.get(pid,()))})
        out.facts(
            "main",
            note="提问 = 含问号，或以句首/句尾疑问词开头结尾（只数问号会漏掉大部分）；全群 %d 条提问"
            % sum(asked.values()),
            total=sum(asked.values()),
        )
    elif operation == "answerRate":
        asks, delays = sum(metric.question_count.values()), metric.answer_delays
        if not asks:
            return
        answered = len(delays)
        out.group("main", ".", v=round(answered / asks * 100, 1), n=asks)
        out.detail("main", "asks", v=asks, x={"label": "提问数"})
        out.detail("main", "answered", v=answered, x={"label": "随后有人开口"})
        if delays:
            out.detail(
                "main",
                "medianDelay",
                v=round(median(delays), 1),
                n=len(delays),
                x={"label": "首次回应中位"},
            )
        else:
            out.detail(
                "main", "medianDelay", n=0, state="not_applicable", x={"label": "首次回应中位"}
            )
        out.facts(
            "main",
            note="提问后 10 分钟内有其他人开口算有后续互动；不判断语义上是否回答。共 %d 个提问，%d 个有后续互动" % (asks, answered),
            delaysSeconds=list(delays),
        )
    elif operation == "proper":
        for word, n in metric.items():
            out.group("main", word, v=n)
        if metric:
            out.facts(
                "main",
                note="分词词典里没有的高频词：%d 个（人名 / 梗 / 黑话都在这一类）" % len(metric),
            )
    elif operation in ("cooccur", "cluster"):
        allowed, pairs, counts, total, personal = metric
        if operation == "cooccur":

            def own(pid):
                rows = personal.get(pid, {})
                if not rows:
                    return None
                (a, b), n = min(rows.items(), key=lambda row: (-row[1], row[0]))
                if n < ctx.param("threshold.topic.cooccur_person_min"):
                    return None
                return (
                    n,
                    "「%s + %s」同条 %d 次" % (a, b, n),
                    {"left": a, "right": b, "pairs": len(rows)},
                    n,
                )

            write_projection(ctx, out, own, unit="次")
            if len(allowed) < 10:
                return
            for (a, b), (n, pmi) in pairs.items():
                if n >= ctx.param("threshold.topic.cooccur_min"):
                    out.group(
                        "main",
                        a + "→" + b,
                        v=round(pmi, 2),
                        x={
                            "from": a,
                            "to": b,
                            "count": n,
                            "leftCount": counts[a],
                            "rightCount": counts[b],
                        },
                    )
            out.facts(
                "main",
                note="只看前 %d 个高频词，同一条消息里一起出现 ≥%d 次才算一对"
                % (
                    ctx.param("threshold.topic.cooccur_top"),
                    ctx.param("threshold.topic.cooccur_min"),
                ),
                populationWords=sorted(allowed),
                eligibleMessages=total,
            )
        else:
            strong = {pair: row[0] for pair, row in pairs.items() if row[0] >= 8}
            if len(allowed) < 20 or not strong:
                return
            for word, n in counts.items():
                out.group("main", word, v=n)
            for (a, b), n in strong.items():
                out.edge("main", a + "→" + b, a, b, v=n)
            out.facts(
                "main",
                note="前 %d 高频词里同条共现 ≥8 次的词对构成话题网络；保留全部参与词节点"
                % ctx.param("threshold.topic.cooccur_top"),
                populationWords=sorted(allowed),
                eligibleMessages=total,
                minimumCooccurrences=8,
            )
    elif operation == "migration":
        (months, transitions), personal = metric

        def own(pid):
            n, rows = personal.get(pid, (0, ()))
            if not n:
                return None
            if n < ctx.param("threshold.topic.migration_min_months"):
                return None, None, None, n
            if not rows:
                return None
            row = rows[-1]
            value = row["jaccard"]
            return (
                value,
                "%s → %s 留存 %.0f%%（%d 个词）"
                % (row["from"], row["to"], value * 100, row["shared"]),
                {
                    "months": n,
                    "shared": row["shared"],
                    "fresh": row["fresh"],
                    "removed": row["removed"],
                },
                n,
            )

        write_projection(
            ctx,
            out,
            own,
            fmt=lambda v: "留存 %.0f%%" % (v * 100),
            min_n=ctx.param("threshold.topic.migration_min_months"),
        )
        if transitions:
            latest = transitions[-1]
            out.group("main", "left", v=latest["shared"], x={"label": latest["from"]})
            out.group("main", "right", v=latest["fresh"], x={"label": latest["to"]})
            out.facts(
                "main",
                note="相邻有词月份的 top %d 词集合 Jaccard 相似度；展示最近一次，越高说明话题越稳定"
                % ctx.param("threshold.topic.migration_top"),
                transitions=thaw(transitions),
            )
    elif operation == "sentiment":
        group, personal = metric

        def own(pid):
            pos, neg = personal.get(pid, (0, 0))
            hits = pos + neg
            return (
                (
                    round(pos / hits, 4),
                    "%d 正 / %d 负" % (pos, neg),
                    {"positive": pos, "negative": neg},
                    hits,
                )
                if hits
                else None
            )

        write_projection(
            ctx,
            out,
            own,
            fmt=lambda v: "正词 %.0f%%" % (v * 100),
            min_n=ctx.param("threshold.topic.sentiment_min_hits"),
        )
        for month, (pos, neg) in group.items():
            out.group(
                "main",
                month,
                v=round(pos / (pos + neg) * 100, 2),
                n=pos + neg,
                x={"positive": pos, "negative": neg},
            )
        if group:
            out.facts("main", note="自建正负词表，按月算正面词占比；只统计命中词的消息")
    elif operation == "linkType":
        group, personal = metric

        def own(pid):
            counts = personal.get(pid, {})
            if not counts:
                return None
            label, n = best_of(counts)
            return (
                n,
                "%s %d 条（共 %d 条链接）" % (label, n, sum(counts.values())),
                {"type": label, "total": sum(counts.values()), "kinds": len(counts)},
                n,
            )

        write_projection(ctx, out, own, unit="条")
        for kind, n in group.items():
            out.group("main", kind, v=n)
        if group:
            out.facts("main", note="按域名归类链接内容：共 %d 条链接" % sum(group.values()))
