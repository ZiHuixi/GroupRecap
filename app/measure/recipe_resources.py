"""Named resource outputs projected from reusable aggregate metrics."""

from collections import Counter

from ..declare.analysis import fingerprint
from ..infra.formatting import human_bytes
from .context import median, ratio, sample_min
from .people import write_people, write_projection, write_unavailable
from .projection import best_of


def hours_text(hours):
    if hours < 1:
        return "%.0f 分钟" % (hours * 60)
    return "%.1f 小时" % hours if hours < 24 else "%.1f 天" % (hours / 24)


def _seconds_text(seconds):
    """Whole seconds as a reader-friendly length, never as a raw count."""
    seconds = int(seconds or 0)
    if seconds < 60:
        return "%d 秒" % seconds
    if seconds < 3600:
        return "%d 分 %d 秒" % (seconds // 60, seconds % 60)
    return "%d 小时 %d 分" % (seconds // 3600, seconds % 3600 // 60)


def sticker_recipe(operation, metric, ctx, out):
    inventory, people = metric.inventory, metric.people
    totals = {pid: sum(counts.values()) for pid, counts in people.items()}
    if operation == "top":
        for key, row in inventory.items():
            out.group(
                "main",
                key,
                v=row.count,
                x={
                    "label": key[:8],
                    "users": len(row.people),
                    "members": list(row.people),
                    "bytes": row.size,
                    "first_ts": row.first_ts,
                    "last_ts": metric.observed[key]["last_ts"],
                    "first_pid": metric.observed[key]["first_pid"],
                    "imageUrl": row.urls[0] if row.urls else "",
                },
            )
        for pid in sorted(out.roster):
            counts = people.get(pid)
            if not counts:
                out.person("personal", pid, v=0, n=0)
                continue
            md5, count = Counter(counts).most_common(1)[0]
            row = inventory[md5]
            out.person(
                "personal",
                pid,
                v=count,
                n=totals[pid],
                x={
                    "md5": md5,
                    "top": [dict(md5=key, count=value) for key, value in
                            sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))],
                    "distinct": len(counts),
                    "total": totals[pid],
                    "imageUrl": row.urls[0] if row.urls else "",
                },
            )
        out.facts(
            "main",
            note="点开图片查看使用记录；首次和末次仅指本次报告范围内观测，不能代表真实首发。",
            total=len(inventory),
        )
    elif operation == "count":
        write_people(ctx, out, totals, unit="次")
        if totals:
            out.facts(
                "main",
                note="全群 %d 次表情包，%d 张不同的图" % (sum(totals.values()), len(inventory)),
                total=len(totals),
            )
    elif operation == "inventory":
        if not inventory:
            return
        repeated = sum(row.count > 1 for row in inventory.values())
        out.group("main", ".", v=len(inventory))
        for key, label, value in (
            ("sent", "发送次数", sum(metric.sends.values())),
            ("distinct", "不同图片", len(inventory)),
            ("people", "用过的人", len(people)),
            ("repeated", "被发过两次以上", repeated),
        ):
            extra = {"label": label, "ok": True}
            if key == "repeated":
                extra["share"] = ratio(repeated, len(inventory))
            out.detail("main", key, v=value, x=extra)
        out.facts(
            "main",
            note="全群一共发过 %d 次、%d 人用过；去重按图片 md5"
            % (sum(metric.sends.values()), len(people)),
        )
    elif operation == "people":
        if not people:
            write_unavailable(ctx, out)
            return
        values = {pid: len(counts) for pid, counts in people.items()}
        write_people(ctx, out, values, unit="张")
        counts = list(values.values())
        out.facts(
            "main",
            note="%d 人用过表情包；最多 %d 张、中位 %.0f 张、%d 人只有 1 张"
            % (len(counts), max(counts), median(counts), counts.count(1)),
            total=len(counts),
        )
    elif operation == "solo":
        if not metric.solo:
            write_unavailable(ctx, out)
            return
        write_people(ctx, out, metric.solo, unit="张")
        total = sum(metric.solo.values())
        out.facts(
            "main",
            note="全群 %d 张里有 %d 张（%.1f%%）只有一个人用过"
            % (len(inventory), total, ratio(total, len(inventory)) * 100),
            total=len(metric.solo),
        )
    elif operation == "density":
        if not people:
            write_unavailable(ctx, out)
            return
        floor = sample_min(ctx)
        values = {
            pid: ratio(total, ctx.count_of(pid))
            for pid, total in totals.items()
            if ctx.count_of(pid) >= floor
        }
        write_people(ctx, out, values, min_n=floor, fmt=lambda value: "%.1f%%" % (value * 100))
        if values:
            out.facts(
                "main",
                note="分母是该人全部消息条数；%d 人发过表情包，中位 %.1f%%、最高 %.1f%%"
                % (len(values), median(list(values.values())) * 100, max(values.values()) * 100),
                total=len(values),
            )
    elif operation == "favorite":
        if not people:
            write_unavailable(ctx, out)
            return
        values, details = {}, {}
        minimum = ctx.param("threshold.pack.favorite_min")
        for pid, counts in people.items():
            md5, count = Counter(counts).most_common(1)[0]
            values[pid] = count
            resource = inventory[md5]
            details[pid] = {"md5": md5, "total": len(counts), "eligible": count >= minimum,
                            "imageUrl":resource.urls[0] if resource.urls else ""}
        write_people(ctx, out, values, unit="次", extra_of=details.get)
        out.facts("main", note="每人取自己发得最多的那一张；默认展示至少 %d 次的记录" % minimum)
    elif operation == "timeline":

        def own(pid):
            counts = metric.personal_months.get(pid, {})
            if not counts:
                return 0.0, "", None, 0
            # Stable tie: earliest natural month.
            month = min(counts, key=lambda value: (-counts[value], value))
            new = metric.personal_new.get(pid, {}).get(month, 0)
            total = sum(counts.values())
            return (
                float(counts[month]),
                "%s · %d 次（当月全群新增中用过 %d 张）" % (month, counts[month], new),
                {
                    "month": int(month.replace("-", "")),
                    "months": len(counts),
                    "total": total,
                    "groupNew": new,
                },
                total,
            )

        write_projection(ctx, out, own, unit="次")
        for month, count in metric.sends.items():
            out.group("main", month, v=count, x={"new": metric.new_images.get(month, 0)})
        if metric.sends:
            out.facts("main", note="按月统计发送次数与全群首次出现的表情包张数")
    elif operation == "space":
        sizes = metric.sizes
        if not sizes:
            return
        sent = metric.sent_bytes
        out.group("main", ".", v=sent)
        for key, label, value in (
            ("distinct", "去重张数", len(sizes)),
            ("sent", "发送总体积", sent),
            ("unique", "去重总体积", sum(sizes)),
            ("median", "中位一张", int(median(sizes))),
            ("max", "最大一张", max(sizes)),
            ("min", "最小一张", min(sizes)),
        ):
            out.detail("main", key, v=value, x={"label": label, "ok": True})
        out.facts(
            "main",
            note="发出去的表情包合计 %s（去重后 %s）；单张中位 %s、最小 %s"
            % (
                human_bytes(sent),
                human_bytes(sum(sizes)),
                human_bytes(median(sizes)),
                human_bytes(min(sizes)),
            ),
        )
    else:
        raise ValueError("Unknown sticker recipe")


def spread_recipe(metric, ctx, out):
    def own(pid):
        observations = metric.personal.get(pid, ())
        if not observations:
            return 0.0, "", None, 0
        delays = [hours for _, hours in observations]
        mid = median(delays)
        partner, count = best_of(Counter(pid for pid, _ in observations))
        return (
            float(len(delays)),
            "带动 %d 张被跟用 · 中位 %s" % (len(delays), hours_text(mid)),
            {
                "spread": len(delays),
                "median": round(mid, 2),
                "partner": partner,
                "partnerTimes": count,
            },
            len(delays),
        )

    write_projection(ctx, out, own, unit="张")
    for (first, second), observations in metric.pairs.items():
        hours = [delay for delay, _ in observations]
        out.group(
            "main",
            fingerprint([first, second]),
            v=len(hours),
            x={
                "a": first,
                "b": second,
                "hours": round(median(hours), 2),
                "samplesHours": list(hours),
                "stickerIds": [key for _, key in sorted(observations)[:3]],
            },
        )
    if metric.pairs:
        delays = [delay for observations in metric.pairs.values() for delay, _ in observations]
        out.facts(
            "main",
            note="口径：同一张表情包，报告内最早观测使用者之后 30 天内第二人使用（不证明传播）；%d 张出现先后使用，中位 %s"
            % (len(delays), hours_text(median(delays))),
        )


def media_recipe(operation, metric, ctx, out):
    if operation in ("cards", "links", "fileTypes", "spaceTrend", "hotImage"):

        def own(pid):
            if operation == "hotImage":
                counts = metric.person_images.get(pid, {})
                if counts:
                    md5, value = min(counts.items(), key=lambda pair: (-pair[1], pair[0]))
                    return (
                        float(value),
                        "图 %s… · %d 次" % (md5[:8], value),
                        {"md5": md5[:8], "distinct": len(counts)},
                        value,
                    )
            elif operation == "spaceTrend":
                months = metric.person_months.get(pid, {})
                if months:
                    month, size = min(months.items(), key=lambda pair: (-pair[1], pair[0]))
                    return (
                        round(size / 1048576, 2),
                        "%s · %s" % (month, human_bytes(size)),
                        {"month": month, "months": len(months)},
                        size,
                    )
            else:
                counts = {
                    "cards": metric.person_apps,
                    "links": metric.person_hosts,
                    "fileTypes": metric.person_groups,
                }[operation].get(pid, {})
                if counts:
                    label, value = best_of(counts)
                    extra = {"total": sum(counts.values())}
                    if operation == "cards":
                        text = "%s %d 条卡片" % (label, value)
                        extra["app"] = label
                    elif operation == "links":
                        text = "%s %d 条链接" % (label, value)
                        extra.update(domain=label, hosts=len(counts))
                    else:
                        text = "%s %d 个" % (label, value)
                        extra.update(group=label, exts=len(metric.person_extensions.get(pid, {})))
                    return float(value), text, extra, value
            return None

        write_projection(
            ctx,
            out,
            own,
            unit={
                "cards": "条",
                "links": "条",
                "fileTypes": "个",
                "spaceTrend": "MB",
                "hotImage": "次",
            }[operation],
            fmt=(lambda value: "%.2f MB" % value)
            if operation == "spaceTrend"
            else None,
        )
    if operation == "hotImage":
        repeated = {key: count for key, count in metric.image_counts.items() if count > 1}
        for md5, count in repeated.items():
            senders = metric.image_people.get(md5, {})
            top = Counter(senders).most_common(1)[0][0] if senders else ""
            out.group("main", md5, v=count, x={"label": "图 %s…" % md5[:8], "topSender": top,
                      "imageUrl":metric.image_urls.get(md5,"")})
        if repeated:
            out.facts(
                "main",
                note="按 md5 去重：%d 张图里 %d 张被发过不止一次"
                % (len(metric.image_counts), len(repeated)),
                total=len(repeated),
            )
    elif operation == "space":
        total = sum(metric.kind_bytes.values())
        if not total:
            write_unavailable(ctx, out)
            return
        write_people(ctx, out, metric.person_bytes, fmt=human_bytes)
        positive = sum(value > 0 for value in metric.person_bytes.values())
        if positive:
            breakdown = "、".join(
                "%s %s" % (kind, human_bytes(value))
                for kind, value in Counter(metric.kind_bytes).most_common()
            )
            out.facts(
                "main",
                note="资源体积合计 %s（%s）" % (human_bytes(total), breakdown),
                total=positive,
            )
    elif operation in ("cards", "links", "fileTypes"):
        counts = {
            "cards": metric.apps,
            "links": metric.hosts,
            "fileTypes": metric.groups,
        }[operation]
        for label, count in counts.items():
            extra = {"label": label}
            out.group("main", label, v=count, x=extra)
        if counts:
            if operation == "cards":
                out.facts(
                    "main",
                    note="按卡片链接的域名归类；解析不出域名的都算「其他」",
                    total=sum(counts.values()),
                )
            elif operation == "links":
                out.facts(
                    "main",
                    note="卡片链接与资源 URL 共 %d 个域名" % len(counts),
                    total=sum(counts.values()),
                )
            else:
                out.facts(
                    "main",
                    extensions=[
                        {"ext": ext, "count": count}
                        for ext, count in sorted(metric.extensions.items())
                    ],
                    note="扩展名前六：%s"
                    % "、".join(
                        "%s %d" % (ext, count)
                        for ext, count in Counter(metric.extensions).most_common(6)
                    ),
                )
    elif operation == "dedup":
        total, distinct = metric.image_total, len(metric.image_counts)
        if not total:
            return
        share = ratio(total - distinct, total)
        out.group("main", ".", v=total - distinct, x={"ratio": share})
        out.facts("main", note="图片 %d 张、按 md5 去重后 %d 张" % (total, distinct))
        for key, label, value in (
            ("total", "图片总数", total),
            ("unique", "去重后", distinct),
            ("ratio", "重复率", round(share, 4)),
        ):
            out.detail("main", key, v=value, x={"label": label})
    elif operation == "spaceTrend":
        for month, size in metric.months.items():
            out.group("main", month, v=round(size / 1048576, 2), x={"bytes": size})
        if metric.months:
            out.facts("main", note="按资源体积合计 %s" % human_bytes(sum(metric.months.values())))
    elif operation == "imageCount":
        values = {
            pid: value for pid, value in ctx.resource_facts.person_images.items() if value > 0
        }
        write_people(ctx, out, values, unit="张")
        if values:
            out.facts(
                "main",
                note="全群 %d 张图（按 md5 去重后 %d 张，见「同一张图被反复发」）"
                % (metric.image_total, len(metric.image_counts)),
                total=len(values),
            )
    elif operation == "fileSize":
        if not metric.files:
            write_unavailable(ctx, out)
            return
        write_people(
            ctx,
            out,
            {pid: row[0] for pid, row in metric.files.items()},
            unit="B",
            fmt=human_bytes,
            extra_of=lambda pid: (
                {"filename": metric.files[pid][1]} if pid in metric.files else None
            ),
        )
        out.facts(
            "main",
            note="每人取自己发过的最大一个文件（全群最大 %s）"
            % human_bytes(max(row[0] for row in metric.files.values())),
            total=len(metric.files),
        )
    elif operation == "voice":
        counts = metric.person_voice_count
        if not counts:
            write_unavailable(ctx, out)
            return

        def own(pid):
            count = counts.get(pid, 0)
            seconds = metric.person_voice_seconds.get(pid, 0)
            return (
                float(count),
                "%d 条 · 共 %s" % (count, _seconds_text(seconds)),
                {"seconds": seconds, "average": round(seconds / count, 1) if count else 0},
                count,
            )

        write_projection(ctx, out, own, unit="条")
        out.facts(
            "main",
            note="全群 %d 条语音，共 %s；时长取自消息自带字段，缺失的按 0 秒计"
            % (metric.voice_total, _seconds_text(metric.voice_seconds)),
            total=len(counts),
        )
    elif operation == "voiceLength":
        seconds = metric.person_voice_seconds
        if not seconds:
            write_unavailable(ctx, out)
            return

        def own(pid):
            value = seconds.get(pid, 0)
            count = metric.person_voice_count.get(pid, 0)
            return (
                float(value),
                "%s · %d 条" % (_seconds_text(value), count),
                {"count": count, "average": round(value / count, 1) if count else 0},
                count,
            )

        write_projection(ctx, out, own, unit="秒", fmt=_seconds_text)
        longest, who, _ts = metric.voice_longest
        out.facts(
            "main",
            note="全群语音共 %s；最长一条 %s"
            % (_seconds_text(metric.voice_seconds), _seconds_text(longest)),
            total=len(seconds),
            longest=longest,
            longestPid=who,
        )
    else:
        raise ValueError("Unknown media recipe")
