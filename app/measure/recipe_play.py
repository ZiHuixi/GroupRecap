"""Playful metric readings projected into report facts."""

from typing import Dict
from .people import write_projection
from .projection import best_of


def _undercover(metric, ctx, out) -> None:
    """用词最独特的人。"""

    floor = ctx.param("threshold.play.undercover_min_messages")
    has_reference, readings = metric
    scored: Dict[str, float] = {}
    for key in sorted(out.roster):
        messages = ctx.count_of(key)
        score, total, distinct = readings.get(key, (None, 0, 0))
        evidence = {
            "messages": messages,
            "words": total,
            "distinct": distinct,
            "minimumMessages": floor,
            "minimumWords": 20,
        }
        if messages < floor:
            out.person(
                "main",
                key,
                n=messages,
                minN=floor,
                state="insufficient",
                reasonCode="message_samples",
                x=evidence,
            )
            continue
        if total < 20:
            out.person(
                "main",
                key,
                n=total,
                minN=20,
                state="insufficient",
                reasonCode="word_samples",
                x=evidence,
            )
            continue
        if not has_reference:
            out.person(
                "main",
                key,
                n=messages,
                state="not_applicable",
                reasonCode="empty_reference_vocabulary",
                x=evidence,
            )
            continue
        #: KL 散度（个人词分布 → 全群词分布），越大越独特。
        scored[key] = round(score, 4)
        out.person("main", key, v=scored[key], n=messages, minN=floor, x=evidence)
    out.facts(
        "main",
        note="用词分布与全群分布的 KL 散度；发言 ≥%d 条且内容词样本 ≥20 个" % floor,
        total=len(scored),
    )


def _sticker_cup(metric, ctx, out):
    counts, senders, personal = metric

    def own(pid):
        rows = personal.get(pid, {})
        if not rows:
            return 0.0, "", None, 0
        token, n = best_of(rows)
        return (
            float(n),
            "%s · %d 次" % (token[:12], n),
            {"token": token, "distinct": len(rows), "total": sum(rows.values())},
            n,
        )

    write_projection(ctx, out, own, unit="次")
    for token, n in counts.items():
        top = best_of(senders[token])[0] if senders.get(token) else ""
        out.group(
            "main",
            token,
            v=n,
            x={
                "label": token[:12],
                "topSender": top,
                "senders": [{"pid": pid, "count": n} for pid, n in sorted(senders[token].items())],
            },
        )
    if counts:
        out.facts(
            "main",
            note="与热门表情包共用资源标识：优先 MD5、其次完整 URL，不用文件名猜同图。%d 种表情包、共 %d 次"
            % (len(counts), sum(counts.values())),
            total=len(counts),
        )


def play_recipe(op, metric, ctx, out):
    {"undercover": _undercover, "stickerCup": _sticker_cup}[op](metric, ctx, out)
