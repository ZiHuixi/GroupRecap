# -*- coding: utf-8 -*-
"""A0 群级元信息（7 项）。

这一组回答的是「这份报告讲的是哪个群、数据本身可不可信」，所以全部是
``meta`` 原语 —— 它渲染成小字表格，不进用户主视觉，但取舍页要能勾。

与其它域的关键差别：**它们读的是「消息以外」的事实**（群名、群号、导出时间、
过滤统计、身份归并账本），所以一律走 ``ctx.export`` / ``ctx.filter_stats`` /
``ctx.identity``，不扫消息。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from ..checks import write_checks

from ..context import (
    InsightContext,
    date_label,
    fmt_num,
    human_bytes,
    pct,
    ratio,
    register_item,
)


def _check(label: str, value: Any, display: str, *, ok: bool = True, hint: str = "") -> Dict[str, Any]:
    row: Dict[str, Any] = {"label": label, "value": value, "display": display, "ok": ok}
    if hint:
        row["hint"] = hint
    return row


def _chat_info(ctx: InsightContext) -> Any:
    return getattr(ctx.export, "chat_info", None)


def _export_meta(ctx: InsightContext) -> Any:
    return getattr(ctx.export, "meta", None)


@register_item("group.profile", layer="l1", native=True)
def _profile(ctx: InsightContext, out) -> None:
    """群名 / 群号 / 导出工具 / 导出时间 / 成员总数。"""

    chat = _chat_info(ctx)
    if chat is None:
        return None
    meta = _export_meta(ctx)
    #: QCE 0.1.0 的 chatInfo 没有 groupId，群号落在 peerUid 上（见 ingest/qce.py 的注释）。
    raw = getattr(chat, "raw", None) or {}
    group_id = str(getattr(chat, "group_id", "") or raw.get("peerUid") or "")
    members = int(getattr(chat, "member_count", 0) or 0)
    senders = len(ctx.identity.senders) if ctx.identity is not None else 0
    checks = [
        _check("群名", getattr(chat, "name", "") or "-", getattr(chat, "name", "") or "-"),
        _check("群号", group_id or "-", group_id or "-"),
        _check("发言人数", senders, fmt_num(senders, " 人")),
    ]
    if members:
        checks.append(_check("成员总数", members, fmt_num(members, " 人")))
        checks.append(
            _check(
                "发言覆盖率",
                round(ratio(senders, members) * 100.0, 1),
                pct(ratio(senders, members)),
                ok=ratio(senders, members) >= 0.3,
                hint="发言人数 ÷ 成员总数。低于 30% 说明这是个潜水群",
            )
        )
    if meta is not None:
        if getattr(meta, "exporter", ""):
            checks.append(_check("导出工具", meta.exporter, meta.exporter))
        if getattr(meta, "qce_version", ""):
            checks.append(_check("导出器版本", meta.qce_version, meta.qce_version))
        if getattr(meta, "exported_at", ""):
            checks.append(_check("导出时间", meta.exported_at, str(meta.exported_at)))
    return write_checks(out, checks, note="这份报告讲的是哪个群、用什么导出的")


@register_item("group.span", layer="l1", native=True)
def _span(ctx: InsightContext, out) -> None:
    """第一条到最后一条隔了多少天，中间断了多少天。"""

    if not ctx.day_totals:
        return None
    days = sorted(ctx.day_totals)
    first = days[0]
    last = days[-1]
    span = last - first + 1
    active = len(days)
    quiet = span - active
    #: 最长连续沉默段：相邻两个活跃日之间最大的空档。
    longest = 0
    longest_at = 0
    for pos in range(1, len(days)):
        gap = days[pos] - days[pos - 1] - 1
        if gap > longest:
            longest = gap
            longest_at = days[pos - 1]
    checks = [
        _check("第一天", date_label(first), date_label(first)),
        _check("最后一天", date_label(last), date_label(last)),
        _check("跨度", span, fmt_num(span, " 天")),
        _check("活跃日", active, fmt_num(active, " 天")),
        _check(
            "沉默日",
            quiet,
            fmt_num(quiet, " 天"),
            ok=ratio(quiet, span) < 0.5,
            hint="跨度内一条消息都没有的日子。超过一半说明这个群是间歇性的",
        ),
    ]
    if longest:
        checks.append(
            _check(
                "最长沉默",
                longest,
                "%d 天（%s 之后）" % (longest, date_label(longest_at)),
                ok=False,
                hint="最长的一段连续无消息",
            )
        )
    return write_checks(out, 
        checks,
        note="%s 到 %s，共 %d 天里有 %d 天有人在说话" % (date_label(first), date_label(last), span, active),
    )


@register_item("group.volume", layer="l1", native=True)
def _volume(ctx: InsightContext, out) -> None:
    """总条数 / 总字数 / 参与人数 / 日均条数。"""

    total = ctx.total
    if not total:
        return None
    people = len(ctx.per)
    chars = sum(ctx.chars)
    days = max(len(ctx.day_totals), 1)
    per_day = ratio(total, days)
    per_person = ratio(total, people)
    per_msg = ratio(chars, total)
    return write_checks(out, 
        [
            _check("消息条数", total, fmt_num(total, " 条")),
            _check("文本字数", chars, fmt_num(chars, " 字")),
            _check("参与人数", people, fmt_num(people, " 人")),
            _check("日均条数", round(per_day, 1), "%.1f 条/天" % per_day),
            _check("人均条数", round(per_person, 1), "%.1f 条/人" % per_person),
            _check("平均每条", round(per_msg, 1), "%.1f 字/条" % per_msg),
        ],
        note="只统计通过过滤的消息；被剔除的系统消息、机器人、空消息不在内",
    )


@register_item("group.filter", layer="l1", native=True)
def _filter(ctx: InsightContext, out) -> None:
    """剔掉了多少条、为什么剔。"""

    stats = ctx.filter_stats
    if stats is None:
        return None
    raw = stats.as_dict() if hasattr(stats, "as_dict") else {}
    total_input = int(raw.get("totalInput", raw.get("total_input", 0)) or 0)
    kept = int(raw.get("kept", 0) or 0)
    dropped = raw.get("dropped") or {}
    drop_total = sum(int(v or 0) for v in dropped.values()) if isinstance(dropped, dict) else 0
    labels = {
        "system": "系统消息",
        "recalled": "撤回",
        "bot": "机器人",
        "card": "卡片",
        "forward": "合并转发",
        "sticker": "纯表情包",
        "excluded": "手动排除",
        "not_only": "不在白名单",
        "short": "过短",
        "empty": "空消息",
    }
    checks = [
        _check("原始条数", total_input, fmt_num(total_input, " 条")),
        _check("保留条数", kept, fmt_num(kept, " 条")),
        _check("剔除条数", drop_total, fmt_num(drop_total, " 条")),
        _check(
            "保留率",
            round(ratio(kept, total_input) * 100.0, 1),
            pct(ratio(kept, total_input)),
            ok=ratio(kept, total_input) >= 0.5,
            hint="低于 50% 说明过滤规则削掉了大半数据，报告口径要打个问号",
        ),
    ]
    for key, count in sorted((dropped or {}).items(), key=lambda kv: -int(kv[1] or 0)):
        if int(count or 0) <= 0:
            continue
        checks.append(_check(labels.get(key, key), int(count), fmt_num(int(count), " 条")))
    bots = raw.get("bots") or []
    note = "保留 %d 条 / 原始 %d 条" % (kept, total_input)
    if bots:
        note += "；判出 %d 个机器人" % len(bots)
    return write_checks(out, checks, note=note)


@register_item("group.identity", layer="l1", native=True)
def _identity(ctx: InsightContext, out) -> None:
    """同一个人换了号或改了名，合并成了几条。"""

    index = ctx.identity
    if index is None:
        return None
    senders = len(index.senders)
    multi_card = len(index.raw_multi_card_uins)
    merged = len(index.merged_keys)
    renamed = len(index.renamed_nicknames)
    null_uin = int(index.null_uin_messages or 0)
    backfilled = int(index.name_backfilled or 0)
    no_identity = int(index.no_identity_messages or 0)
    checks = [
        _check("归并人数", senders, fmt_num(senders, " 人")),
        _check(
            "多名片身份",
            multi_card,
            fmt_num(multi_card, " 个"),
            hint="同一个 uin 出现过多个群名片。这些人被合并成了同一个人",
        ),
        _check("合并身份数", merged, fmt_num(merged, " 个")),
        _check("改过昵称", renamed, fmt_num(renamed, " 个")),
        _check("靠名字回填", backfilled, fmt_num(backfilled, " 条"), hint="uin 缺失时用名字反查回真实身份的消息数"),
        _check(
            "uin 缺失",
            null_uin,
            fmt_num(null_uin, " 条"),
            ok=ratio(null_uin, ctx.n) < 0.05,
            hint="导出里 uin 退化成 0 的消息，通常来自匿名或老数据",
        ),
        _check(
            "完全无身份",
            no_identity,
            fmt_num(no_identity, " 条"),
            ok=no_identity == 0,
            hint="既没有 uin 也没有 uid，只能归到 unknown",
        ),
    ]
    return write_checks(out, checks, note="归并后 %d 人；%d 个身份曾被合并" % (senders, merged))


@register_item("group.resources", layer="l1", native=True)
def _resources(ctx: InsightContext, out) -> None:
    """图片 / 视频 / 文件 / 语音各占多少 MB。"""

    extras = ctx.extras
    stats = getattr(extras, "resource_stats", None) if extras is not None else None
    if not stats:
        return None
    total_mb = 0.0
    checks: List[Dict[str, Any]] = []
    for kind, row in stats.items():
        label = str(row.get("label") or kind)
        count = int(row.get("count") or 0)
        mb = float(row.get("mb") or 0.0)
        total_mb += mb
        checks.append(_check(label, count, "%.1f MB · %d 个" % (mb, count)))
    source_bytes = int(getattr(ctx.export, "source_bytes", 0) or 0)
    if source_bytes:
        checks.append(
            _check(
                "导出文件",
                source_bytes,
                human_bytes(float(source_bytes)),
                hint="原始导出 JSON 的体积（含所有消息文本）",
            )
        )
    return write_checks(out, checks, note="媒体资源合计 %.1f MB（不含文本）" % total_mb)


@register_item("group.notices", layer="l1", native=True)
def _notices(ctx: InsightContext, out) -> None:
    """数据本身有什么毛病：缺字段、解析失败、时长全 0。"""

    all_messages = ctx.all_messages
    total = len(all_messages)
    if not total:
        return None
    checks: List[Dict[str, Any]] = []
    #: 1) 序号缺失：seq 是导出原始字符串，非数字或空就是没写。
    no_seq = sum(1 for msg in all_messages if not (msg.seq and str(msg.seq).isdigit()))
    if no_seq:
        checks.append(
            _check(
                "序号缺失",
                no_seq,
                fmt_num(no_seq, " 条"),
                ok=False,
                hint="没有序号就无法判断导出有没有缺号，也无法定位消息",
            )
        )
    #: 2) 文本消息里正文为空（不是纯图，是「该有字却没有」）。
    empty_text = 0
    for msg in all_messages:
        if msg.is_system or msg.is_recalled:
            continue
        kind = msg.kind.value if hasattr(msg.kind, "value") else str(msg.kind)
        if kind == "text" and not (msg.text or "").strip():
            empty_text += 1
    if empty_text:
        checks.append(
            _check(
                "空文本消息",
                empty_text,
                fmt_num(empty_text, " 条"),
                ok=ratio(empty_text, total) < 0.01,
                hint="类型是文本但正文为空，通常是导出器解析失败",
            )
        )
    #: 3) 语音/视频时长：QCE 0.1.0 不写 duration，这类资源拿不到时长。
    zero_duration = 0
    duration_total = 0
    for msg in all_messages:
        for resource in msg.resources:
            if resource.kind not in ("audio", "video"):
                continue
            duration_total += 1
            if not getattr(resource, "duration", None):
                zero_duration += 1
    if duration_total:
        share = ratio(zero_duration, duration_total)
        checks.append(
            _check(
                "时长缺失",
                zero_duration,
                "%d / %d" % (zero_duration, duration_total),
                ok=share < 0.1,
                hint="语音与视频的时长字段。全为 0 说明导出器没写这个字段",
            )
        )
    if not checks:
        checks.append(_check("数据完整", total, fmt_num(total, " 条"), hint="没有发现已知的数据缺陷"))
    return write_checks(out, checks, note="只列已经实测到的缺陷类型，没列的说明这项检查没发现问题")
