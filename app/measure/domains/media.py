# -*- coding: utf-8 -*-
"""E 媒体文件（9 项）。"""

from __future__ import annotations

import os
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..people import write_people, write_unavailable, write_projection

from ..context import InsightContext, date_label, domain_of, human_bytes, ratio, register_item
from ..projection import best_of, own_indices

#: 分享卡片里的 App 名字（§1.12 第 061 项实测哔哩哔哩最多）。
_CARD_APP_HINTS = (
    ("哔哩哔哩", ("bilibili", "b23.tv")),
    ("抖音", ("douyin", "iesdouyin")),
    ("网易云音乐", ("music.163", "163cn")),
    ("QQ音乐", ("y.qq.com", "qqmusic")),
    ("知乎", ("zhihu",)),
    ("微博", ("weibo",)),
    ("小红书", ("xiaohongshu", "xhslink")),
    ("GitHub", ("github",)),
    ("淘宝", ("taobao", "tmall")),
    ("微信", ("weixin", "mp.weixin")),
    ("YouTube", ("youtube", "youtu.be")),
)

#: 扩展名分组（§1.12 第 063 项）。
_EXT_GROUPS = (
    ("图片", ("jpg", "jpeg", "png", "webp", "gif", "bmp", "heic")),
    ("视频", ("mp4", "mov", "mkv", "avi", "webm")),
    ("音频", ("mp3", "amr", "m4a", "wav", "ogg", "silk")),
    ("文档", ("pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "md")),
    ("压缩包", ("zip", "rar", "7z", "tar", "gz")),
    ("代码", ("py", "js", "ts", "java", "c", "cpp", "go", "rs", "html", "css", "json")),
)


def _ext(filename: str) -> str:
    _base, suffix = os.path.splitext(filename or "")
    return suffix.lower().lstrip(".")


def _group_of(ext: str) -> str:
    for name, exts in _EXT_GROUPS:
        if ext in exts:
            return name
    return "其他" if ext else "无扩展名"


def _app_of(url: str) -> str:
    host = domain_of(url)
    if not host:
        return "其他"
    for name, hints in _CARD_APP_HINTS:
        for hint in hints:
            if hint in host:
                return name
    return host


def _iter_resources(ctx: InsightContext):
    """遍历「(消息序号, 资源)」。"""

    for index, msg in enumerate(ctx.messages):
        for resource in msg.resources:
            yield index, resource


def _image_total(ctx: InsightContext) -> int:
    return sum(1 for _index, resource in _iter_resources(ctx) if resource.kind == "image")


@register_item("media.hotImage", layer="stats", attach=True, native=True)
def _hot_image(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_hot_image(ctx, pid), unit="次")
    counts, senders = Counter(), defaultdict(Counter)
    for index, resource in _iter_resources(ctx):
        if resource.kind == "image" and resource.md5:
            counts[resource.md5] += 1
            if ctx.keys[index]:
                senders[resource.md5][ctx.keys[index]] += 1
    repeated = {md5: count for md5, count in counts.items() if count > 1}
    for md5, count in repeated.items():
        top = senders[md5].most_common(1)[0][0] if senders[md5] else ""
        out.group("main", md5, v=count, x={"label": "图 %s…" % md5[:8], "topSender": top})
    if repeated:
        out.facts("main", note="按 md5 去重：%d 张图里 %d 张被发过不止一次" % (len(counts), len(repeated)), total=len(repeated))


@register_item("media.space", layer="stats", attach=True, native=True)
def _space(ctx: InsightContext, out) -> None:
    """按人算存储占用。"""

    sizes: Counter = Counter()
    kinds: Counter = Counter()
    total = 0
    for index, resource in _iter_resources(ctx):
        if resource.size <= 0:
            continue
        key = ctx.keys[index]
        total += resource.size
        kinds[resource.kind] += resource.size
        if key:
            sizes[key] += resource.size
    if not total:
        write_unavailable(ctx, out)
        return
    write_people(ctx, out, sizes, unit="MB", fmt=human_bytes)
    positive_count = sum(1 for value in sizes.values() if value is not None and value > 0)
    if not positive_count:
        return None
    breakdown = "、".join("%s %s" % (kind, human_bytes(value)) for kind, value in kinds.most_common())
    note = "资源体积合计 %s（%s）" % (human_bytes(total), breakdown)
    out.facts("main", note=note, total=positive_count)


@register_item("media.cards", layer="stats", native=True)
def _cards(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_cards(ctx, pid), unit="条")
    counts = Counter(_app_of(message.card_url) for message in ctx.messages if message.card_title or message.card_url)
    for label, count in counts.items():
        out.group("main", label, v=count, x={"label": label})
    if counts:
        out.facts("main", note="按卡片链接的域名归类；解析不出域名的都算「其他」", total=sum(counts.values()))


@register_item("media.links", layer="stats", native=True)
def _links(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_links(ctx, pid), unit="条")
    counts = Counter()
    for message in ctx.messages:
        host = domain_of(message.card_url)
        if host:
            counts[host] += 1
    for _, resource in _iter_resources(ctx):
        host = domain_of(resource.url)
        if host:
            counts[host] += 1
    for host, count in counts.items():
        out.group("main", host, v=count, x={"label": host})
    if counts:
        out.facts("main", note="卡片链接与资源 URL 共 %d 个域名" % len(counts), total=sum(counts.values()))


@register_item("media.biggest", layer="stats", native=True)
def _biggest(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_biggest(ctx, pid), unit="B", fmt=human_bytes)
    best = None
    for index, resource in _iter_resources(ctx):
        if resource.kind == "image" and resource.size > (best[1].size if best else 0):
            best = index, resource
    if best:
        index, resource = best
        out.group("main", ".", v=resource.size, x={"pid": ctx.keys[index], "ts": ctx.messages[index].timestamp_ms, "filename": resource.filename})
        out.facts("main", note="全年单张图体积最大的一条；图片总数 %d 张" % _image_total(ctx))


@register_item("media.dedup", layer="stats", native=True)
def _dedup(ctx: InsightContext, out) -> None:
    total, distinct = 0, set()
    for _, resource in _iter_resources(ctx):
        if resource.kind == "image":
            total += 1
            if resource.md5:
                distinct.add(resource.md5)
    if not total:
        return
    duplicate, share = total-len(distinct), ratio(total-len(distinct), total)
    out.group("main", ".", v=duplicate, x={"ratio": share})
    out.facts("main", note="图片 %d 张、按 md5 去重后 %d 张" % (total, len(distinct)))
    for key, label, value in (("total", "图片总数", total), ("unique", "去重后", len(distinct)), ("ratio", "重复率", round(share, 4))):
        out.detail("main", key, v=value, x={"label": label})


@register_item("media.shareTitles", layer="stats", native=True)
def _share_titles(ctx: InsightContext, out) -> None:
    counts = Counter(message.card_title.strip() for message in ctx.messages if message.card_title.strip())
    for title, count in counts.items():
        out.group("main", title, v=count, x={"word": title, "label": title})
    if counts:
        out.facts("main", note="卡片标题去重 %d 个、共 %d 次分享" % (len(counts), sum(counts.values())))


@register_item("media.spaceTrend", layer="stats", native=True)
def _space_trend(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_space_trend(ctx, pid), unit="MB", fmt=lambda value: "%.2f MB" % value)
    by_month = Counter()
    for index, resource in _iter_resources(ctx):
        if resource.size > 0:
            by_month[date_label(ctx.days[index])[:7]] += resource.size
    for month, size in by_month.items():
        out.group("main", month, v=round(size/(1024*1024), 2), x={"bytes": size})
    if by_month:
        out.facts("main", note="按资源体积合计 %s" % human_bytes(sum(by_month.values())))


@register_item("media.fileTypes", layer="stats", native=True)
def _file_types(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_file_types(ctx, pid), unit="个")
    by_group, by_ext = Counter(), Counter()
    for _, resource in _iter_resources(ctx):
        ext = _ext(resource.filename)
        by_group[_group_of(ext)] += 1
        if ext:
            by_ext[ext] += 1
    for group, count in by_group.items():
        out.group("main", group, v=count, x={"label": group})
    if by_group:
        out.facts("main", extensions=[{"ext": ext, "count": count} for ext, count in sorted(by_ext.items())],
                  note="扩展名前六：%s" % "、".join("%s %d" % (ext, count) for ext, count in by_ext.most_common(6)))


@register_item("media.imageCount", layer="stats", attach=True, native=True)
def _image_count(ctx: InsightContext, out) -> None:
    """谁发的图最多。"""

    scored: Dict[str, Any] = {}
    for key, bucket in ctx.per.items():
        if bucket.images <= 0:
            continue
        scored[key] = float(bucket.images)
    write_people(ctx, out, scored, unit="张")
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    total = _image_total(ctx)
    out.facts("main", note="全群 %d 张图（按 md5 去重后 %d 张，见「同一张图被反复发」）" % (total, len({r.md5 for _i, r in _iter_resources(ctx) if r.kind == "image" and r.md5})), total=positive_count)


@register_item("media.fileSize", layer="stats", attach=True, native=True)
def _file_size(ctx: InsightContext, out) -> None:
    biggest, names = {}, {}
    for index, resource in _iter_resources(ctx):
        pid = ctx.keys[index]
        if pid and resource.kind == "file" and resource.size > biggest.get(pid, 0):
            biggest[pid] = resource.size
            names[pid] = resource.filename or "（无名文件）"
    if not biggest:
        write_unavailable(ctx, out)
        return
    write_people(ctx, out, biggest, unit="B", fmt=human_bytes, extra_of=lambda pid: {"filename": names[pid]} if pid in names else None)
    out.facts("main", note="每人取自己发过的最大一个文件（全群最大 %s）" % human_bytes(max(biggest.values())), total=len(biggest))


# ------------------------------------------------------------------ 个人投影（期 2）
#
# 群级项讲的是「全群那张最热/最大的」，个人版一律换成「他自己那一张」：
# 名次仍由值现算，所以 v 必须是可比的同一把尺子（次数、字节、条数）。


def _own_resources(ctx: InsightContext, key: str):
    """遍历「这个人自己发过的资源」。"""

    for index in own_indices(ctx, key):
        for resource in ctx.messages[index].resources:
            yield index, resource


def _own_hot_image(ctx: InsightContext, key: str):
    counts: Counter = Counter()
    for _index, resource in _own_resources(ctx, key):
        if resource.kind != "image" or not resource.md5:
            continue
        counts[resource.md5] += 1
    if not counts:
        return None
    md5, value = min(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    label = "图 %s… · %d 次" % (md5[:8], value)
    return (float(value), label, {"md5": md5[:8], "distinct": len(counts)}, value)


def _own_cards(ctx: InsightContext, key: str):
    counts: Counter = Counter()
    for index in own_indices(ctx, key):
        message = ctx.messages[index]
        if not message.card_title and not message.card_url:
            continue
        counts[_app_of(message.card_url)] += 1
    if not counts:
        return None
    app, value = best_of(counts)
    label = "%s %d 条卡片" % (app, value)
    return (float(value), label, {"app": app, "total": sum(counts.values())}, value)


def _own_links(ctx: InsightContext, key: str):
    counts: Counter = Counter()
    for index in own_indices(ctx, key):
        host = domain_of(ctx.messages[index].card_url)
        if host:
            counts[host] += 1
    for _index, resource in _own_resources(ctx, key):
        host = domain_of(resource.url)
        if host:
            counts[host] += 1
    if not counts:
        return None
    host, value = best_of(counts)
    label = "%s %d 条链接" % (host, value)
    return (float(value), label, {"domain": host, "hosts": len(counts), "total": sum(counts.values())}, value)


def _own_biggest(ctx: InsightContext, key: str):
    best_size = 0
    best_name = ""
    for _index, resource in _own_resources(ctx, key):
        if resource.kind != "image" or resource.size <= best_size:
            continue
        best_size = resource.size
        best_name = resource.filename
    if best_size <= 0:
        return None
    label = human_bytes(best_size)
    if best_name:
        label = "%s · %s" % (best_name, human_bytes(best_size))
    return (float(best_size), label, {"size": best_size}, 1)


def _own_space_trend(ctx: InsightContext, key: str):
    by_month: Counter = Counter()
    for index, resource in _own_resources(ctx, key):
        if resource.size <= 0:
            continue
        by_month[date_label(ctx.days[index])[:7]] += resource.size
    if not by_month:
        return None
    month, size = min(by_month.items(), key=lambda kv: (-kv[1], kv[0]))
    value = round(size / (1024.0 * 1024.0), 2)
    label = "%s · %s" % (month, human_bytes(size))
    return (value, label, {"month": month, "months": len(by_month)}, size)


def _own_file_types(ctx: InsightContext, key: str):
    by_group: Counter = Counter()
    by_ext: Counter = Counter()
    for _index, resource in _own_resources(ctx, key):
        ext = _ext(resource.filename)
        by_group[_group_of(ext)] += 1
        if ext:
            by_ext[ext] += 1
    if not by_group:
        return None
    group, value = best_of(by_group)
    label = "%s %d 个" % (group, value)
    return (float(value), label, {"group": group, "exts": len(by_ext), "total": sum(by_group.values())}, value)
