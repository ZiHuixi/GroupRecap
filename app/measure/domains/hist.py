# -*- coding: utf-8 -*-
"""N 群史考古（3 项）。"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

from ..context import InsightContext, date_label, register_item

from ..projection import best_of, own_indices
from ..people import write_projection

#: 系统消息 subType 的中文说法（§1.12 第 145 项实测 17/1/4/12 最多）。
SYSTEM_SUBTYPES = {
    1: "撤回",
    2: "踢出群",
    3: "退群",
    4: "加群",
    5: "设置管理员",
    6: "取消管理员",
    7: "禁言",
    8: "解除禁言",
    9: "改群名",
    10: "改群头像",
    11: "精华消息",
    12: "拍一拍",
    13: "群文件",
    14: "红包",
    15: "直播",
    16: "群待办",
    17: "戳一戳",
}

#: 消息类型的中文说法（hist.types 用）。
KIND_LABELS = (
    ("text", "文字"),
    ("image", "图片"),
    ("sticker", "贴纸"),
    ("face", "表情"),
    ("card", "卡片"),
    ("forward", "转发"),
    ("video", "视频"),
    ("audio", "语音"),
    ("file", "文件"),
    ("system", "系统"),
    ("wallet", "红包"),
    ("empty", "空消息"),
)


@register_item("hist.necro", layer="stats", native=True)
def _necro(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_necro(ctx, pid), unit="天", fmt=lambda value: "%.2f 天" % value)
    best, at, reference, count = 0, -1, -1, 0
    for index, message in enumerate(ctx.messages):
        reply = message.reply_to
        ref = ctx.msg_by_id.get(reply.message_id) if reply and reply.message_id else None
        if ref is None or ref >= index:
            continue
        days = (ctx.ts[index]-ctx.ts[ref])/86400000
        if days <= 0:
            continue
        count += 1
        if days > best:
            best, at, reference = days, index, ref
    if reference >= 0:
        out.group("main", ".", v=round(best, 2), x={"pid": ctx.keys[reference], "replyPid": ctx.keys[at],
                  "ts": ctx.ts[reference], "sample": ctx.messages[reference].text.strip()[:80], "days": best})
        out.facts("main", note="被回复的消息距自己发出多久；共 %d 次有效回溯" % count)


@register_item("hist.types", layer="stats", native=True)
def _types(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_types(ctx, pid), unit="条")
    by_month = defaultdict(Counter)
    for index, day in enumerate(ctx.days):
        kind = ctx.messages[index].kind
        by_month[date_label(day)[:7]][kind.value if hasattr(kind, "value") else str(kind)] += 1
    points = []
    for month, counts in by_month.items():
        total = sum(counts.values())
        shares = {key: round(counts.get(key, 0)/total*100, 1) for key, label in KIND_LABELS}
        out.group("main", month, v=total, x={**shares, "counts": dict(counts)})
        points.append(shares)
    if points:
        top = sorted(KIND_LABELS, key=lambda pair: -sum(point[pair[0]] for point in points))[:4]
        out.facts("main", note="每条是当月各类型占比（%）；占比最高的四类：" + "、".join(
                  "%s %.1f%%" % (label, sum(point[key] for point in points)/len(points)) for key, label in top))


@register_item("hist.system", layer="stats", native=True)
def _system(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_system(ctx, pid), unit="次")
    counts = Counter()
    for message in ctx.events:
        if message.is_system:
            subtype = message.system_subtype
            counts[SYSTEM_SUBTYPES.get(subtype, "其他") if isinstance(subtype, int) else "其他"] += 1
    for label, count in counts.items():
        out.group("main", label, v=count, x={"label": label})
    if counts:
        total = sum(counts.values())
        out.facts("main", note="报告范围内 %d 条消息里系统事件 %d 条，占 %.1f%%" % (len(ctx.events), total, total/max(len(ctx.events), 1)*100))


# ---------------------------------------------------------------- 个人投影
# 这一域三项都长在「群的历史」上。个人版换三个问法：谁被挖坟挖得最久、
# 谁的消息类型最偏、他自己触发过哪些系统事件（系统消息本来就没有发送人，
# 所以第三项按「他这条消息自己是不是系统事件」来数）。


def _own_necro(ctx: InsightContext, key: str):
    """他自己被挖得最久的那一次（别人隔了多少天才回他的老消息）。"""

    best = 0.0
    best_ref = -1
    best_at = -1
    total = 0
    for index, message in enumerate(ctx.messages):
        reply = message.reply_to
        if reply is None or not reply.message_id:
            continue
        ref = ctx.msg_by_id.get(reply.message_id)
        if ref is None or ref >= index:
            continue
        if ctx.keys[ref] != key:
            continue
        gap = (ctx.ts[index] - ctx.ts[ref]) / 86_400_000.0
        if gap <= 0:
            continue
        total += 1
        if gap > best:
            best = gap
            best_ref = ref
            best_at = index
    if best_ref < 0:
        return 0.0, "", None, 0
    label = "%s 隔了 %.1f 天才回他" % (ctx.name_of(ctx.keys[best_at]), best)
    return round(best, 2), label, {"ref": best_ref, "times": total, "replyPid": ctx.keys[best_at]}, total


def _own_types(ctx: InsightContext, key: str):
    """他自己最常发的消息类型（群级看的是类型结构怎么变）。"""

    counts: Counter = Counter()
    for index in own_indices(ctx, key):
        kind = ctx.messages[index].kind
        counts[kind.value if hasattr(kind, "value") else str(kind)] += 1
    if not counts:
        return 0.0, "", None, 0
    name, value = best_of(counts)
    labels = dict(KIND_LABELS)
    label = "%s · %d 条" % (labels.get(name, name), value)
    return float(value), label, {"kind": name, "kinds": len(counts), "total": int(sum(counts.values()))}, value


def _own_system(ctx: InsightContext, key: str):
    """他自己这条消息里的系统事件（撤回、戳一戳…）最多的是哪一类。"""

    counts: Counter = Counter()
    for index, message in enumerate(ctx.events):
        if not message.is_system:
            continue
        if ctx.identity.key_of(message.sender) != key:
            continue
        subtype = message.system_subtype
        counts[SYSTEM_SUBTYPES.get(subtype, "其他") if isinstance(subtype, int) else "其他"] += 1
    if not counts:
        return 0.0, "", None, 0
    name, value = best_of(counts)
    label = "「%s」%d 次" % (name, value)
    return float(value), label, {"event": name, "total": int(sum(counts.values()))}, value
