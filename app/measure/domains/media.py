# -*- coding: utf-8 -*-
"""E 媒体文件（9 项）。"""

from __future__ import annotations

import os
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..people import write_people, write_unavailable

from ..context import (
    InsightContext,
    _month_of_day,
    cloud_payload,
    dist_payload,
    domain_of,
    fmt_num,
    human_bytes,
    keyed_rows,
    rank_payload,
    rank_rows,
    ratio,
    record_payload,
    register_item,
    series_payload,
    stat_payload,
)

from ..projection import best_of, hand, own_indices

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


@register_item("media.hotImage", layer="stats", attach=True)
def _hot_image(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """同一张图被反复发了多少次。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_hot_image(ctx, key), unit="次")
    counts: Counter = Counter()
    senders: Dict[str, Counter] = defaultdict(Counter)
    for index, resource in _iter_resources(ctx):
        if resource.kind != "image" or not resource.md5:
            continue
        counts[resource.md5] += 1
        key = ctx.keys[index]
        if key:
            senders[resource.md5][key] += 1
    repeated = {md5: value for md5, value in counts.items() if value > 1}
    if not repeated:
        return None
    rows: List[Dict[str, Any]] = []
    ordered = sorted(repeated.items(), key=lambda kv: (-kv[1], kv[0]))
    for index, (md5, value) in enumerate(ordered):
        top_key = senders[md5].most_common(1)[0][0] if senders.get(md5) else ""
        rows.append(
            {
                "rank": index + 1,
                "key": md5,
                "label": "图 %s…" % md5[:8],
                "value": value,
                "display": "%d 次 · 发最多的是 %s" % (value, ctx.name_of(top_key)),
                "topSender": top_key,
                "topSenderName": ctx.name_of(top_key),
            }
        )
    note = "按 md5 去重：%d 张图里 %d 张被发过不止一次" % (len(counts), len(repeated))
    return rank_payload(rows, unit="次", note=note, total=len(repeated))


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


@register_item("media.cards", layer="stats")
def _cards(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """分享卡片来自哪个 App。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_cards(ctx, key), unit="条")
    counts: Counter = Counter()
    for msg in ctx.messages:
        if not msg.card_title and not msg.card_url:
            continue
        counts[_app_of(msg.card_url)] += 1
    if not counts:
        return None
    rows = keyed_rows(ctx, counts, unit="条", top=30)
    note = "按卡片链接的域名归类；解析不出域名的都算「其他」"
    return rank_payload(rows, unit="条", note=note, total=sum(counts.values()))


@register_item("media.links", layer="stats")
def _links(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """链接都指向哪些域名。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_links(ctx, key), unit="条")
    counts: Counter = Counter()
    for msg in ctx.messages:
        host = domain_of(msg.card_url)
        if host:
            counts[host] += 1
    for _index, resource in _iter_resources(ctx):
        host = domain_of(resource.url)
        if host:
            counts[host] += 1
    if not counts:
        return None
    rows = keyed_rows(ctx, counts, unit="条", top=30)
    note = "卡片链接与资源 URL 的域名去重：%d 个域名" % len(counts)
    return rank_payload(rows, unit="条", note=note, total=sum(counts.values()))


@register_item("media.biggest", layer="stats")
def _biggest(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """单张图体积最大的是哪张、谁发的。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_biggest(ctx, key), unit="B", fmt=human_bytes)
    best_size = 0
    best_index = -1
    best_name = ""
    for index, resource in _iter_resources(ctx):
        if resource.kind != "image":
            continue
        if resource.size > best_size:
            best_size = resource.size
            best_index = index
            best_name = resource.filename
    if best_index < 0:
        return None
    key = ctx.keys[best_index]
    msg = ctx.messages[best_index]
    note = "全年单张图体积最大的一条；图片总数 %d 张" % _image_total(ctx)
    return record_payload(
        best_size,
        human_bytes(best_size),
        who=ctx.name_of(key),
        ts=msg.timestamp_ms,
        filename=best_name,
        unit="MB",
        note=note,
    )


@register_item("media.dedup", layer="stats")
def _dedup(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """发了多少张图、去重后多少张、重复率。"""

    total = 0
    distinct: set = set()
    for _index, resource in _iter_resources(ctx):
        if resource.kind != "image":
            continue
        total += 1
        if resource.md5:
            distinct.add(resource.md5)
    if not total:
        return None
    dup = total - len(distinct)
    share = ratio(dup, total)
    note = "图片 %d 张、按 md5 去重后 %d 张" % (total, len(distinct))
    return stat_payload(
        dup,
        "%d 张重复（%.1f%%）" % (dup, share * 100.0),
        unit="张",
        note=note,
        detail=[
            {"label": "图片总数", "value": total, "display": fmt_num(total, " 张")},
            {"label": "去重后", "value": len(distinct), "display": fmt_num(len(distinct), " 张")},
            {"label": "重复率", "value": round(share, 4), "display": "%.1f%%" % (share * 100.0)},
        ],
    )


@register_item("media.shareTitles", layer="stats")
def _share_titles(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """被分享最多的标题是什么。"""

    counts: Counter = Counter()
    for msg in ctx.messages:
        title = (msg.card_title or "").strip()
        if title:
            counts[title] += 1
    if not counts:
        return None
    items = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    rows = [
        {
            "rank": index + 1,
            "word": title,
            "label": title,
            "value": value,
            "display": fmt_num(value, " 次"),
        }
        for index, (title, value) in enumerate(items)
    ]
    note = "卡片标题去重 %d 个、共 %d 次分享" % (len(counts), sum(counts.values()))
    return cloud_payload(rows, note=note)


@register_item("media.spaceTrend", layer="stats")
def _space_trend(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """按月看上传了多少 MB。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_space_trend(ctx, key), unit="MB", fmt=lambda value: "%.2f MB" % value)
    by_month: Counter = Counter()
    for index, resource in _iter_resources(ctx):
        if resource.size <= 0:
            continue
        by_month[_month_of_day(ctx.days[index])] += resource.size
    if not by_month:
        return None
    points = [
        {
            "x": "%02d 月" % month,
            "y": round(value / (1024.0 * 1024.0), 2),
            "label": human_bytes(value),
        }
        for month, value in sorted(by_month.items())
    ]
    note = "按资源体积合计 %s" % human_bytes(sum(by_month.values()))
    return series_payload(points, unit="MB", note=note, axis="x")


@register_item("media.fileTypes", layer="stats")
def _file_types(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """图片/视频/文件的扩展名分布。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_file_types(ctx, key), unit="个")
    by_group: Counter = Counter()
    by_ext: Counter = Counter()
    for _index, resource in _iter_resources(ctx):
        ext = _ext(resource.filename)
        by_group[_group_of(ext)] += 1
        if ext:
            by_ext[ext] += 1
    if not by_group:
        return None
    total = sum(by_group.values())
    bins = [
        {
            "label": name,
            "value": value,
            "display": "%s 个 · %.1f%%" % (fmt_num(value), ratio(value, total) * 100.0),
        }
        for name, value in by_group.most_common()
    ]
    top_ext = "、".join("%s %d" % (ext, value) for ext, value in by_ext.most_common(6))
    note = "扩展名前六：%s" % top_ext
    return dist_payload(bins, unit="个", note=note)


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


@register_item("media.fileSize", layer="stats", attach=True)
def _file_size(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """谁发的单个文件最大（只算「文件」类，不算图片/视频/语音）。"""

    biggest: Dict[str, int] = {}
    names: Dict[str, str] = {}
    for index, resource in _iter_resources(ctx):
        if resource.kind != "file" or resource.size <= 0:
            continue
        key = ctx.keys[index]
        if not key:
            continue
        if resource.size > biggest.get(key, 0):
            biggest[key] = resource.size
            names[key] = resource.filename or "（无名文件）"
    if not biggest:
        return None
    scored = {key: float(value) for key, value in biggest.items()}
    rows: List[Dict[str, Any]] = []
    for row in rank_rows(ctx, scored, unit="B", fmt=human_bytes, top=30):
        #: 文件名单独放一个键，不拼进 display：display 是给所有榜共用的展示串，
        #: 隐私裁剪没法在里面找到并替换文件名。前端读 filename 时自己拼。
        row["filename"] = names.get(row["key"], "")
        rows.append(row)
    if not rows:
        return None
    return rank_payload(
        rows,
        unit="B",
        note="每人取自己发过的最大一个文件（全群最大 %s）" % human_bytes(max(biggest.values())),
        total=len(rows),
    )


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
        by_month[_month_of_day(ctx.days[index])] += resource.size
    if not by_month:
        return None
    month, size = min(by_month.items(), key=lambda kv: (-kv[1], kv[0]))
    value = round(size / (1024.0 * 1024.0), 2)
    label = "%02d 月 · %s" % (month, human_bytes(size))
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
