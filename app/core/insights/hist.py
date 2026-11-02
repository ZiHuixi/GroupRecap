# -*- coding: utf-8 -*-
"""N 群史考古（3 项）。"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

from .base import (
    InsightContext,
    _month_of_day,
    date_label,
    dist_payload,
    fmt_num,
    hour_text,
    iso,
    keyed_rows,
    record_payload,
    register_item,
    series_payload,
)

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


@register_item("hist.necro", layer="stats")
def _necro(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """隔了很久才被回复的老消息。"""

    best_gap = 0.0
    best_index = -1
    best_ref = -1
    gaps: List[float] = []
    for index, msg in enumerate(ctx.messages):
        reply = msg.reply_to
        if reply is None or not reply.message_id:
            continue
        ref = ctx.msg_by_id.get(reply.message_id)
        if ref is None or ref >= index:
            continue
        gap = (ctx.ts[index] - ctx.ts[ref]) / 86_400_000.0
        if gap <= 0:
            continue
        gaps.append(gap)
        if gap > best_gap:
            best_gap = gap
            best_index = index
            best_ref = ref
    if best_index < 0:
        return None
    source = ctx.name_of(ctx.keys[best_ref])
    target = ctx.name_of(ctx.keys[best_index])
    text = (ctx.messages[best_ref].text or "").strip()[:80]
    note = "被回复的消息距自己发出多久；共 %d 次有效回溯" % len(gaps)
    return record_payload(
        round(best_gap, 2),
        "%.1f 天" % best_gap,
        who=source,
        ts=ctx.ts[best_ref],
        text="%s 隔了 %.1f 天才回复「%s」" % (target, best_gap, text),
        unit="天",
        note=note,
    )


@register_item("hist.types", layer="stats")
def _types(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """文字/图片/表情/卡片的比例怎么变的。"""

    by_month: Dict[int, Counter] = defaultdict(Counter)
    for index, day in enumerate(ctx.days):
        kind = ctx.messages[index].kind
        name = kind.value if hasattr(kind, "value") else str(kind)
        by_month[_month_of_day(day)][name] += 1
    if not by_month:
        return None
    points: List[Dict[str, Any]] = []
    for month, counts in sorted(by_month.items()):
        total = sum(counts.values()) or 1
        point: Dict[str, Any] = {"x": "%02d 月" % (month + 1), "y": total}
        for key, label in KIND_LABELS:
            point[key] = round(counts.get(key, 0) / total * 100.0, 1)
        points.append(point)
    top = sorted(
        ((key, label) for key, label in KIND_LABELS),
        key=lambda item: -sum(point.get(item[0], 0) for point in points),
    )[:4]
    note = "每条是当月各类型占比（%%）；占比最高的四类：%s" % "、".join(
        "%s %.1f%%" % (label, sum(point.get(key, 0) for point in points) / len(points))
        for key, label in top
    )
    return series_payload(points, unit="%", note=note, axis="x")


@register_item("hist.system", layer="stats")
def _system(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """撤回/戳一戳/加群这些系统事件的历史。"""

    counts: Counter = Counter()
    total = 0
    for msg in ctx.all_messages:
        if not msg.is_system:
            continue
        total += 1
        subtype = msg.system_subtype
        label = SYSTEM_SUBTYPES.get(subtype, "其他") if isinstance(subtype, int) else "其他"
        counts[label] += 1
    if not counts:
        return None
    bins = [
        {
            "label": label,
            "value": value,
            "display": "%d 次 · %.1f%%" % (value, value / total * 100.0),
        }
        for label, value in counts.most_common()
    ]
    note = "全量 %d 条消息里系统事件 %d 条，占 %.1f%%" % (
        len(ctx.all_messages),
        total,
        total / max(len(ctx.all_messages), 1) * 100.0,
    )
    return dist_payload(bins, unit="次", note=note)
