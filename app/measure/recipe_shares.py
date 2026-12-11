"""Recipe projections for structured share and activity items."""
from __future__ import annotations

from .people import write_projection, write_unavailable
from .projection import best_of


def _ranked_share(
    counts,
    people_counts,
    personal_counts,
    ctx,
    out,
    *,
    noun,
    samples=None,
    live_by_author=None,
    live_counts=None,
    live_total=0,
):
    if not counts:
        write_unavailable(ctx, out)
        return

    def own(pid):
        rows = personal_counts.get(pid, {})
        if not rows:
            return 0.0, "", None, 0
        total = sum(rows.values())
        top_name, top_count = best_of(rows)
        extra = {"top": top_name, "topCount": top_count, "distinct": len(rows)}
        if live_counts is not None:
            extra["live"] = live_counts.get(pid, 0)
        return float(total), "%d 次 · 常发「%s」" % (total, top_name), extra, total

    write_projection(ctx, out, own, unit="次")
    total_shares = sum(counts.values())
    for label, count in counts.items():
        extra = {"label": label, "people": people_counts.get(label, 0)}
        if samples and samples.get(label):
            extra["samples"] = list(samples[label])
        if live_by_author and live_by_author.get(label):
            extra["live"] = live_by_author[label]
        out.group("main", label, v=count, x=extra)
    note = "全群共分享 %d 次%s，涉及 %d 个来源" % (total_shares, noun, len(counts))
    facts = {"note": note, "total": len(counts), "shares": total_shares}
    if live_counts is not None and live_total:
        facts["note"] = note + "（含 %d 次直播）" % live_total
        facts["live"] = live_total
    out.facts("main", **facts)


def share_recipe(operation, dataset, ctx, out):
    if operation == "miniApp":
        _ranked_share(
            dataset.mini_apps,
            dataset.mini_app_people,
            dataset.person_mini_apps,
            ctx,
            out,
            noun="小程序",
            samples=dataset.mini_app_samples,
        )
    elif operation == "videoFeed":
        _ranked_share(
            dataset.video_feeds,
            dataset.video_feed_people,
            dataset.person_video_feeds,
            ctx,
            out,
            noun="视频动态",
            samples=dataset.video_feed_samples,
            live_by_author=dataset.video_feed_live,
            live_counts=dataset.person_video_live,
            live_total=dataset.video_live_total,
        )
    elif operation == "article":
        _ranked_share(
            dataset.articles,
            dataset.article_people,
            dataset.person_articles,
            ctx,
            out,
            noun="文章卡片",
            samples=dataset.article_samples,
        )
    elif operation == "solitaire":
        counts = dataset.person_solitaires
        if not counts:
            write_unavailable(ctx, out)
            return

        def own(pid):
            count = counts.get(pid, 0)
            return float(count), "%d 次接龙" % count, {"count": count}, count

        write_projection(ctx, out, own, unit="次")
        facts = {
            "note": "全群共观测到 %d 条接龙消息，%d 人参与" % (dataset.solitaire_total, len(counts)),
            "total": len(counts),
            "solitaireTotal": dataset.solitaire_total,
        }
        if dataset.solitaire_titles:
            facts["samples"] = list(dataset.solitaire_titles)
        out.facts("main", **facts)
    elif operation == "wallet":
        people = set(dataset.person_wallet_red_packets) | set(dataset.person_wallet_transfers)
        if not people:
            write_unavailable(ctx, out)
            return

        def own(pid):
            rp = dataset.person_wallet_red_packets.get(pid, 0)
            tf = dataset.person_wallet_transfers.get(pid, 0)
            total = rp + tf
            if not total:
                return 0.0, "", None, 0
            parts = []
            if rp:
                parts.append("红包 %d" % rp)
            if tf:
                parts.append("转账 %d" % tf)
            return (
                float(total),
                "%d 次（%s）" % (total, " · ".join(parts)),
                {"redPackets": rp, "transfers": tf},
                total,
            )

        write_projection(ctx, out, own, unit="次")
        out.facts(
            "main",
            note="全群共 %d 次红包、%d 次转账（仅计条数，不采集金额）"
            % (dataset.wallet_red_packets, dataset.wallet_transfers),
            total=len(people),
            redPackets=dataset.wallet_red_packets,
            transfers=dataset.wallet_transfers,
        )
    elif operation == "call":
        people = set(dataset.person_call_voice) | set(dataset.person_call_video)
        if not people:
            write_unavailable(ctx, out)
            return

        def own(pid):
            voice = dataset.person_call_voice.get(pid, 0)
            video = dataset.person_call_video.get(pid, 0)
            total = voice + video
            if not total:
                return 0.0, "", None, 0
            return (
                float(total),
                "%d 次（语音 %d · 视频 %d）" % (total, voice, video),
                {"voice": voice, "video": video},
                total,
            )

        write_projection(ctx, out, own, unit="次")
        out.facts(
            "main",
            note="全群共 %d 次语音通话、%d 次视频通话" % (dataset.call_voice, dataset.call_video),
            total=len(people),
            voice=dataset.call_voice,
            video=dataset.call_video,
        )
    else:
        raise ValueError("Unknown share recipe: " + operation)
