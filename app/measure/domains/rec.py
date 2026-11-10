# -*- coding: utf-8 -*-
"""J 极端纪录（10 项）。"""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

from app.measure.toolkit.emoji import clusters
from ..people import write_people, write_unavailable

from ..context import (
    InsightContext,
    fmt_num,
    hour_text,
    keyed_rows,
    rank_payload,
    rank_rows,
    ratio,
    record_payload,
    register_item,
    sample_min,
)

from ..projection import best_of, hand, own_indices

#: 复制粘贴：正文至少这么长才参与去重（短句撞车是正常现象）。
COPY_MIN_CHARS = 40

#: 复制粘贴：同一段正文至少出现这么多次才算一组。
COPY_MIN_HITS = 2

#: 刷屏：单人连续这么多条算一段（不限间隔，与 msg.flood 不同）。
FLOOD_KING_MIN_RUN = 3

#: 图片连发：这么短时间内连续发这么多张图算一次。
BURST_WINDOW_SECONDS = 60
BURST_MIN_IMAGES = 5


def _digest(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()


@register_item("rec.longest", layer="stats", attach=True)
def _longest(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """全年最长的一条消息。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_longest(ctx, key), unit="字", fmt=lambda value: "%d 字" % value)

    best_chars = 0
    best_index = -1
    for index, msg in enumerate(ctx.messages):
        chars = msg.char_count
        if chars > best_chars:
            best_chars = chars
            best_index = index
    if best_index < 0 or not best_chars:
        return None
    msg = ctx.messages[best_index]
    key = ctx.keys[best_index]
    preview = msg.text.strip().replace("\n", " ")[:160]
    note = "全群一共 %d 条消息，最长这条 %d 字" % (ctx.n, best_chars)
    return record_payload(
        best_chars,
        "%d 字" % best_chars,
        who=ctx.name_of(key),
        ts=msg.timestamp_ms,
        text=preview,
        unit="字",
        note=note,
    )


@register_item("rec.busiestMinute", layer="stats")
def _busiest_minute(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """最热闹的一分钟。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_busiest_minute(ctx, key), unit="条")

    if not ctx.minute_counts:
        return None
    minute, value = max(ctx.minute_counts.items(), key=lambda kv: (kv[1], -kv[0]))
    timestamp = minute * 60_000
    people = ctx.second_people
    distinct = len({key for (second, keys) in people.items() if second // 60 == minute for key in keys if key})
    note = "这一分钟里有 %d 个人同时说话" % distinct
    return record_payload(
        value,
        "%d 条" % value,
        who="%d 人" % distinct,
        ts=timestamp,
        text=hour_text(timestamp),
        unit="条",
        note=note,
    )


@register_item("rec.sameSecond", layer="stats")
def _same_second(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """同一秒里有几个人同时说话。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_same_second(ctx, key), unit="人")

    if not ctx.second_people:
        return None
    best_second = 0
    best_people: List[str] = []
    for second, keys in ctx.second_people.items():
        #: 必须按 sort_key 排。second_people 的值是 set，字符串集合的迭代顺序随
        #: PYTHONHASHSEED 变化 —— 同一份数据跑两遍，「同秒多人」的名单顺序会不一样，
        #: 报告就不是字节可复现的了。排序也给用户一个稳定的读法（群主在前）。
        real = sorted((key for key in keys if key), key=ctx.sort_key)
        if len(real) > len(best_people):
            best_people = real
            best_second = second
    if len(best_people) < 2:
        return None
    names = [ctx.name_of(key) for key in best_people][:6]
    note = "同一秒里不同发送者的最大人数；共 %d 秒出现过多人同秒" % sum(
        1 for keys in ctx.second_people.values() if len([key for key in keys if key]) >= 2
    )
    return record_payload(
        len(best_people),
        "%d 人" % len(best_people),
        who="、".join(names),
        ts=best_second * 1000,
        text=hour_text(best_second * 1000),
        unit="人",
        note=note,
    )


@register_item("rec.copyPaste", layer="stats", attach=True, native=True)
def _copy_paste(ctx: InsightContext, out) -> None:
    """把同一段话反复发的人。"""

    groups: Dict[str, List[int]] = defaultdict(list)
    for index, msg in enumerate(ctx.messages):
        text = msg.text.strip()
        if len(text) < ctx.param('threshold.rec.copy_min_chars'):
            continue
        groups[_digest(text)].append(index)
    repeats = {digest: indexes for digest, indexes in groups.items() if len(indexes) >= ctx.param('threshold.rec.copy_min_hits')}
    if not repeats:
        write_unavailable(ctx, out)
        return
    per_sender: Counter = Counter()
    for digest, indexes in repeats.items():
        for index in indexes:
            key = ctx.keys[index]
            if key:
                per_sender[key] += 1
    if not per_sender:
        write_unavailable(ctx, out)
        return
    write_people(ctx, out, dict(per_sender), unit="条")
    biggest = max(repeats.items(), key=lambda kv: (len(kv[1]), kv[0]))
    note = "正文 ≥%d 字且被发过 ≥%d 次的段子：%d 组；最大一组 %d 条「%s」" % (
        ctx.param('threshold.rec.copy_min_chars'),
        ctx.param('threshold.rec.copy_min_hits'),
        len(repeats),
        len(biggest[1]),
        ctx.messages[biggest[1][0]].text.strip()[:40],
    )
    out.facts("main", note=note, total=len(repeats))


@register_item("rec.repetitive", layer="stats", attach=True, native=True)
def _repetitive(ctx: InsightContext, out) -> None:
    """重复内容占比最高的人。"""

    unique: Dict[str, set] = defaultdict(set)
    for index, msg in enumerate(ctx.messages):
        key = ctx.keys[index]
        if not key:
            continue
        unique[key].add(_digest(msg.text.strip()))
    floor = max(5, sample_min(ctx))
    ctx.declare_floor(floor)
    scored: Dict[str, float] = {}
    for key, bucket in ctx.per.items():
        if bucket.count < floor:
            continue
        distinct = len(unique.get(key) or ())
        scored[key] = 1.0 - ratio(distinct, bucket.count)
    if not scored:
        write_unavailable(ctx, out)
        return
    write_people(ctx, out, scored, unit="%", fmt=lambda value: "%.1f%%" % (value * 100.0), min_n=floor)
    note = "重复率 = 1 − 不同正文条数 ÷ 总条数；只算发言 ≥%d 条的人" % floor
    out.facts("main", note=note, total=len(scored))


@register_item("rec.topText", layer="stats")
def _top_text(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """被发过最多遍的同一段文字。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_top_text(ctx, key), unit="次")

    counts: Counter = Counter()
    for msg in ctx.messages:
        text = msg.text.strip()
        if text:
            counts[text] += 1
    repeated = {text: value for text, value in counts.items() if value > 1}
    if not repeated:
        return None
    rows = keyed_rows(ctx, repeated, unit="次", top=30, label_of=lambda text: text[:40])
    note = "完全相同（去掉首尾空白）的正文：%d 种被发过不止一次" % len(repeated)
    return rank_payload(rows, unit="次", note=note, total=len(repeated))


@register_item("rec.emojiBomb", layer="stats", attach=True)
def _emoji_bomb(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """一条消息里塞了多少表情。"""

    #: 这一项是**榜单**：一个人一条消息里最多塞过多少表情，按人取他自己的最高纪录。
    #: 全群最猛的那一条挂在 payload["best"] 上，卡片想单独高亮它可以直接取。
    best_by_key: Dict[str, int] = {}
    best = 0
    best_index = -1
    for index, msg in enumerate(ctx.messages):
        text = msg.text
        if not text:
            continue
        count = len(clusters(text))
        if count <= 0:
            continue
        key = ctx.keys[index]
        if key and count > best_by_key.get(key, 0):
            best_by_key[key] = count
        if count > best:
            best = count
            best_index = index
    if best_index < 0 or best < 2 or not best_by_key:
        return None
    rows = rank_rows(ctx, best_by_key, unit="个", top=20)
    note = "一个人一条消息里最多塞过多少表情；只算 Unicode 表情字符，不含贴纸与 QQ 表情"
    payload = rank_payload(rows, unit="个", note=note, total=len(best_by_key))
    msg = ctx.messages[best_index]
    key = ctx.keys[best_index]
    payload["best"] = {
        "who": ctx.name_of(key) if key else "",
        "count": best,
        "text": msg.text.strip()[:60],
        "ts": msg.timestamp_ms,
    }
    return payload


@register_item("rec.imageBurst", layer="stats", attach=True, native=True)
def _image_burst(ctx: InsightContext, out) -> None:
    """连续发图最多的人。"""

    bursts: Counter = Counter()
    best_run = 0
    best_key = ""
    for index, msg in enumerate(ctx.messages):
        key = ctx.keys[index]
        if not key or msg.image_count <= 0:
            continue
        #: 以当前这条图为起点，往后 %d 秒内同一个人发的图累计。
        total = 0
        cursor = index
        #: ctx.ts 是**毫秒**，窗口常量是秒 —— 这里不乘 1000 就只回看 60 毫秒，
        #: 永远凑不满 5 张（实测真实数据里这一项长期是空的）。
        limit = ctx.ts[index] + ctx.param('threshold.rec.burst_window_seconds') * 1000
        while cursor < ctx.n and ctx.ts[cursor] <= limit:
            if ctx.keys[cursor] == key:
                total += ctx.messages[cursor].image_count
            cursor += 1
        if total >= ctx.param('threshold.rec.burst_min_images'):
            bursts[key] += 1
            if total > best_run:
                best_run = total
                best_key = key
    if not bursts:
        write_unavailable(ctx, out)
        return
    write_people(ctx, out, dict(bursts), unit="次")
    note = "%d 秒内连发 ≥%d 张图算一次；最猛的一次 %d 张（%s）" % (
        ctx.param('threshold.rec.burst_window_seconds'),
        ctx.param('threshold.rec.burst_min_images'),
        best_run,
        ctx.name_of(best_key),
    )
    out.facts("main", note=note, total=sum(bursts.values()))


@register_item("rec.floodKing", layer="stats", attach=True, native=True)
def _flood_king(ctx: InsightContext, out) -> None:
    """一口气连发最多条的人。"""

    best_run = 0
    best_key = ""
    runs: Counter = Counter()
    current_key = ""
    current_run = 0
    for index in range(ctx.n):
        key = ctx.keys[index]
        if key and key == current_key:
            current_run += 1
        else:
            if current_run >= ctx.param('threshold.rec.flood_king_min_run'):
                runs[current_key] += 1
            current_key = key
            current_run = 1 if key else 0
        if current_run > best_run:
            best_run = current_run
            best_key = current_key
    if current_run >= ctx.param('threshold.rec.flood_king_min_run') and current_key:
        runs[current_key] += 1
    if not runs:
        write_unavailable(ctx, out)
        return
    write_people(ctx, out, dict(runs), unit="段")
    note = "单人连续发言 ≥%d 条算一段（不限间隔）；最长一段 %d 连（%s）" % (
        ctx.param('threshold.rec.flood_king_min_run'),
        best_run,
        ctx.name_of(best_key),
    )
    out.facts("main", note=note, total=sum(runs.values()))


@register_item("rec.sameMillisecond", layer="stats", native=True)
def _same_millisecond(ctx: InsightContext, out) -> None:
    """相邻两条时间戳一模一样。"""

    counts: Counter = Counter()
    total = 0
    for index in range(1, ctx.n):
        if ctx.ts[index] == ctx.ts[index - 1]:
            total += 1
            key = ctx.keys[index]
            if key:
                counts[key] += 1
    if not total:
        write_unavailable(ctx, out)
        return
    write_people(ctx, out, dict(counts), unit="次")
    note = "相邻两条消息时间戳完全相同：共 %d 次（导出精度可能影响这个数）" % total
    out.facts("main", note=note, total=total)


# ---------------------------------------------------------------- 个人投影
# 这一域四项都是「全群纪录」。个人版不是「有没有创纪录」，
# 而是「他自己那一份纪录长什么样」—— 人人都有，不用抢第一。


def _own_longest(ctx: InsightContext, key: str):
    """他自己最长的一条消息。"""

    best = 0
    best_at = 0
    for index in own_indices(ctx, key):
        chars = ctx.chars[index]
        if chars > best:
            best = chars
            best_at = ctx.ts[index]
    if not best:
        return 0.0, "", None, 0
    label = "%d 字 · %s" % (best, hour_text(best_at))
    return float(best), label, {"chars": best, "ts": best_at}, best


def _own_busiest_minute(ctx: InsightContext, key: str):
    """他自己最吵的那一分钟：一分钟里他连发了几条。"""

    counts = ctx.minute_counts_of(key)
    if not counts:
        return 0.0, "", None, 0
    minute, value = max(counts.items(), key=lambda item: (item[1], -item[0]))
    label = "%s · %d 条" % (hour_text(minute * 60_000), value)
    return float(value), label, {"minute": minute, "total": int(sum(counts.values()))}, value


def _own_same_second(ctx: InsightContext, key: str):
    """他自己说话的那一秒里，最多有几个人同时在说。"""

    best = 0
    best_second = 0
    for index in own_indices(ctx, key):
        second = ctx.ts[index] // 1000
        people = ctx.second_people.get(second) or ()
        count = len([item for item in people if item])
        if count > best:
            best = count
            best_second = second
    if best < 2:
        return 0.0, "", None, 0
    label = "%s · %d 人同秒" % (hour_text(best_second * 1000), best)
    return float(best), label, {"second": best_second, "people": best}, best


def _own_top_text(ctx: InsightContext, key: str):
    """他自己重复发得最多的那一句（只在全群重复过的文本里挑）。"""

    counts: Counter = Counter()
    for index, message in enumerate(ctx.messages):
        text = message.text.strip()
        if text:
            counts[text] += 1
    candidates = [text for text, value in counts.items() if value > 1]
    if not candidates:
        return 0.0, "", None, 0
    mine: Counter = Counter()
    for index in own_indices(ctx, key):
        text = ctx.messages[index].text.strip()
        if text in candidates:
            mine[text] += 1
    if not mine:
        return 0.0, "", None, 0
    text, value = best_of(mine)
    label = "%s · %d 次" % (text[:20], value)
    return float(value), label, {"text": text[:40], "matching": len(mine), "group": len(candidates)}, value
