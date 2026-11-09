# -*- coding: utf-8 -*-
"""Q 数据质量（6 项，只给开发者视图，不进用户报告）。"""

from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List, Optional

from ..checks import write_checks

from ..context import (
    InsightContext,
    fmt_num,
    ratio,
    register_item,
)


def _check(label: str, value: Any, display: str, *, ok: bool, hint: str = "") -> Dict[str, Any]:
    row: Dict[str, Any] = {"label": label, "value": value, "display": display, "ok": ok}
    if hint:
        row["hint"] = hint
    return row


@register_item("qa.seqGap", layer="l1", native=True)
def _seq_gap(ctx: InsightContext, out) -> None:
    """导出数据里序号跳过了多少条。"""

    #: `NormalizedMessage.seq` 是导出里的原始字符串（可能是空串或非数字），
    #: 这里只收能转成整数的那些。
    seqs = [int(msg.seq) for msg in ctx.all_messages if msg.seq and msg.seq.isdigit()]
    if len(seqs) < 2:
        return None
    low = min(seqs)
    high = max(seqs)
    expected = high - low + 1
    missing = expected - len(set(seqs))
    share = ratio(missing, expected)
    note = "序号区间 %d–%d，应有 %d 条，实际 %d 条" % (low, high, expected, len(set(seqs)))
    return write_checks(out, 
        [
            _check("缺号条数", missing, fmt_num(missing, " 条"), ok=share < 0.05, hint="缺号通常是导出时被过滤掉的系统消息"),
            _check("缺口占比", round(share * 100.0, 1), "%.1f%%" % (share * 100.0), ok=share < 0.05),
            _check("序号区间", "%d–%d" % (low, high), "%d–%d" % (low, high), ok=True),
        ],
        note=note,
    )


@register_item("qa.emptyRef", layer="l1", native=True)
def _empty_ref(ctx: InsightContext, out) -> None:
    """回复目标找不到对应消息的有多少条。"""

    replies = 0
    dangling = 0
    for msg in ctx.all_messages:
        reply = msg.reply_to
        if reply is None:
            continue
        replies += 1
        if not reply.message_id:
            dangling += 1
            continue
        if reply.message_id not in ctx.msg_by_id:
            dangling += 1
    if not replies:
        return None
    share = ratio(dangling, replies)
    note = "共 %d 条回复消息，其中 %d 条找不到被回复的那条" % (replies, dangling)
    return write_checks(out, 
        [
            _check("回复消息", replies, fmt_num(replies, " 条"), ok=True),
            _check("空引用", dangling, fmt_num(dangling, " 条"), ok=share < 0.05),
            _check("解析率", round((1.0 - share) * 100.0, 1), "%.1f%%" % ((1.0 - share) * 100.0), ok=share < 0.05),
        ],
        note=note,
    )


@register_item("qa.cardParse", layer="l1", native=True)
def _card_parse(ctx: InsightContext, out) -> None:
    """卡片消息里解析不出字段的比例。"""

    cards = 0
    parsed = 0
    for msg in ctx.all_messages:
        kind = msg.kind.value if hasattr(msg.kind, "value") else str(msg.kind)
        if kind != "card":
            continue
        cards += 1
        if msg.card_title or msg.card_url:
            parsed += 1
    if not cards:
        return None
    share = ratio(parsed, cards)
    note = "卡片消息 %d 条，能取到标题或链接的 %d 条" % (cards, parsed)
    return write_checks(out, 
        [
            _check("卡片消息", cards, fmt_num(cards, " 条"), ok=True),
            _check("取到标题或链接", parsed, fmt_num(parsed, " 条"), ok=share >= 0.5),
            _check("解析率", round(share * 100.0, 1), "%.1f%%" % (share * 100.0), ok=share >= 0.5),
        ],
        note=note,
    )


@register_item("qa.missingField", layer="l1", native=True)
def _missing_field(ctx: InsightContext, out) -> None:
    """哪些字段整列为空。"""

    total = len(ctx.all_messages)
    if not total:
        return None
    counters: Dict[str, int] = {
        "无 QQ 号": 0,
        "无群名片": 0,
        "无昵称": 0,
        "无消息 ID": 0,
        "无文本": 0,
    }
    for msg in ctx.all_messages:
        sender = msg.sender
        if not sender.uin:
            counters["无 QQ 号"] += 1
        if not sender.group_card:
            counters["无群名片"] += 1
        if not sender.nickname:
            counters["无昵称"] += 1
        if not msg.message_id:
            counters["无消息 ID"] += 1
        if not msg.text:
            counters["无文本"] += 1
    checks = [
        _check(label, value, "%s · %.1f%%" % (fmt_num(value, " 条"), ratio(value, total) * 100.0), ok=True)
        for label, value in counters.items()
    ]
    note = "全量 %d 条消息的字段填充情况；「无文本」是正常的（图片/系统消息本来就没有正文）" % total
    return write_checks(out, checks, note=note)


@register_item("qa.videoDuration", layer="l1", native=True)
def _video_duration(ctx: InsightContext, out) -> None:
    """视频消息的时长字段全为 0。"""

    videos = 0
    zero = 0
    for msg in ctx.all_messages:
        for resource in msg.resources:
            if resource.kind != "video":
                continue
            videos += 1
            if not resource.subtype:
                zero += 1
    if not videos:
        return None
    share = ratio(zero, videos)
    note = "视频消息 %d 条；时长字段不可用（导出没有带时长）" % videos
    return write_checks(out, 
        [
            _check("视频消息", videos, fmt_num(videos, " 条"), ok=True),
            _check("时长为空", zero, fmt_num(zero, " 条"), ok=False, hint="导出格式里没有时长，任何按视频长度的分析都做不了"),
            _check("占比", round(share * 100.0, 1), "%.1f%%" % (share * 100.0), ok=False),
        ],
        note=note,
    )


@register_item("qa.systemShare", layer="l1", native=True)
def _system_share(ctx: InsightContext, out) -> None:
    """系统消息占全部消息的比例。"""

    total = len(ctx.all_messages)
    if not total:
        return None
    systems = sum(1 for msg in ctx.all_messages if msg.is_system)
    share = ratio(systems, total)
    note = "全量 %d 条里系统消息 %d 条" % (total, systems)
    return write_checks(out, 
        [
            _check("全量消息", total, fmt_num(total, " 条"), ok=True),
            _check("系统消息", systems, fmt_num(systems, " 条"), ok=True),
            _check("占比", round(share * 100.0, 1), "%.1f%%" % (share * 100.0), ok=share < 0.2),
        ],
        note=note,
    )
