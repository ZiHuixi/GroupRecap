# -*- coding: utf-8 -*-
"""J 极端纪录（10 项）。"""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

from app.measure.toolkit.emoji import clusters
from ..people import write_people, write_unavailable, write_projection

from ..context import (
    InsightContext,
    fmt_num,
    hour_text,
    ratio,
    register_item,
    sample_min,
)

from ..projection import best_of, own_indices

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


@register_item("rec.longest", layer="stats", attach=True, native=True)
def _longest(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_longest(ctx, pid), unit="字", fmt=lambda value: "%d 字" % value)
    if not ctx.messages:
        return
    index = max(range(ctx.n), key=lambda index: ctx.messages[index].char_count)
    message = ctx.messages[index]
    if message.char_count:
        out.group("main", ".", v=message.char_count, x={"pid": ctx.keys[index], "ts": message.timestamp_ms,
                  "text": message.text.strip().replace("\n", " ")[:160]})
        out.facts("main", note="全群一共 %d 条消息，最长这条 %d 字" % (ctx.n, message.char_count))


@register_item("rec.busiestMinute", layer="stats", native=True)
def _busiest_minute(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_busiest_minute(ctx, pid), unit="条")
    if not ctx.minute_counts:
        return
    minute, count = max(ctx.minute_counts.items(), key=lambda pair: (pair[1], -pair[0]))
    people = len({pid for second, keys in ctx.second_people.items() if second//60 == minute for pid in keys if pid})
    out.group("main", ".", v=count, x={"people": people, "ts": minute*60000, "text": hour_text(minute*60000)})
    out.facts("main", note="这一分钟里有 %d 个人同时说话" % people)


@register_item("rec.sameSecond", layer="stats", native=True)
def _same_second(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_same_second(ctx, pid), unit="人")
    best_second, best_people = 0, []
    for second, keys in ctx.second_people.items():
        people = sorted((pid for pid in keys if pid), key=ctx.sort_key)
        if len(people) > len(best_people):
            best_second, best_people = second, people
    if len(best_people) < 2:
        return
    out.group("main", ".", v=len(best_people), x={"members": best_people, "ts": best_second*1000, "text": hour_text(best_second*1000)})
    out.facts("main", note="同一秒里不同发送者的最大人数；共 %d 秒出现过多人同秒"
              % sum(sum(bool(pid) for pid in keys) >= 2 for keys in ctx.second_people.values()))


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


@register_item("rec.topText", layer="stats", native=True)
def _top_text(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_top_text(ctx, pid), unit="次")
    counts = Counter(message.text.strip() for message in ctx.messages if message.text.strip())
    repeated = {text: count for text, count in counts.items() if count > 1}
    for text, count in repeated.items():
        out.group("main", text, v=count, x={"label": text[:40]})
    if repeated:
        out.facts("main", note="完全相同（去掉首尾空白）的正文：%d 种被发过不止一次" % len(repeated), total=len(repeated))


@register_item("rec.emojiBomb", layer="stats", attach=True, native=True)
def _emoji_bomb(ctx: InsightContext, out) -> None:
    maxima, best, best_index = {}, 0, -1
    for index, message in enumerate(ctx.messages):
        count = len(clusters(message.text)) if message.text else 0
        pid = ctx.keys[index]
        if pid and count > maxima.get(pid, 0):
            maxima[pid] = count
        if count > best:
            best, best_index = count, index
    if best < 2 or not maxima:
        write_unavailable(ctx, out)
        return
    write_people(ctx, out, maxima, unit="个")
    message = ctx.messages[best_index]
    out.facts("main", note="一个人一条消息里最多塞过多少表情；只算 Unicode 表情字符，不含贴纸与 QQ 表情",
              total=len(maxima), best={"pid": ctx.keys[best_index], "count": best,
              "text": message.text.strip()[:60], "ts": message.timestamp_ms})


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
