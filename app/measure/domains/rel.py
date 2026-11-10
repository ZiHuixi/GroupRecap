# -*- coding: utf-8 -*-
"""I 关系情感（11 项）。"""

from __future__ import annotations

import bisect
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

from ..people import write_people, write_unavailable, write_projection

from ..context import (
    InsightContext,
    ratio,
    register_item,
    sample_min,
)

from app.declare.analysis import fingerprint

#: 被 @ 之后这么多秒没说话，算「被无视」一次（§1.12 第 089 项：30 分钟）。
IGNORED_SECONDS = 1800

#: 「回复倾向」「冷落者」这类比例榜的样本下限。
TENDENCY_MIN_MESSAGES = 100

#: 单箭头：A→B 至少这么多次、且至少是反向的这么多倍。
ONE_ARROW_MIN = 10
ONE_ARROW_FACTOR = 3.0

#: 两个人交替发言间隔不超过这么多秒，算一次「亲密配对」。
INTIMATE_SECONDS = 30

#: 同好配对：只比出边够多的人，且出边少于这个数不参与。
HOBBY_TOP = 80
HOBBY_MIN_EDGES = 5


def _positions(ctx: InsightContext) -> Dict[str, List[int]]:
    """每个人出现在哪些消息序号（有序，供 bisect）。"""

    positions: Dict[str, List[int]] = defaultdict(list)
    for index, key in enumerate(ctx.keys):
        if key:
            positions[key].append(index)
    return positions


def _reply_target(ctx: InsightContext, index: int) -> str:
    """第 index 条消息回复的是谁。"""

    msg = ctx.messages[index]
    reply = msg.reply_to
    if reply is None:
        return ""
    target = ""
    if reply.sender_uin:
        target = ctx.identity.key_of_uin(reply.sender_uin) or ""
    if not target and reply.message_id:
        ref = ctx.msg_by_id.get(reply.message_id)
        if ref is not None:
            target = ctx.keys[ref]
    return target


def _interact_pairs(ctx: InsightContext) -> Counter:
    """互动动作（戳一戳/拍一拍…）的「发起者 → 受者」计数。"""

    pairs: Counter = Counter()
    uid_to_key = ctx.identity.uid_to_key
    for msg in ctx.events:
        item = msg.interact
        if item is None:
            continue
        source = uid_to_key.get(item.from_uid) or ""
        target = uid_to_key.get(item.to_uid) or ""
        if source and target and source != target:
            pairs[(source, target)] += 1
    return pairs


@register_item("rel.ignored", layer="stats", attach=True, native=True)
def _ignored(ctx: InsightContext, out) -> None:
    """被 @ 了却半天不接话的人。"""

    positions = _positions(ctx)
    ignored: Counter = Counter()
    received: Counter = Counter()
    for index, msg in enumerate(ctx.messages):
        timestamp = msg.timestamp_ms
        for mention in msg.mentions:
            if mention.at_type == 1:
                continue
            target = ctx.identity.key_of_mention(mention) or ""
            if not target:
                continue
            received[target] += 1
            later = positions.get(target)
            if not later:
                ignored[target] += 1
                continue
            at = bisect.bisect_right(later, index)
            if at >= len(later):
                ignored[target] += 1
            elif ctx.ts[later[at]] - timestamp > ctx.param('threshold.rel.ignored_seconds') * 1000:
                ignored[target] += 1
    floor = max(5, sample_min(ctx))
    ctx.declare_floor(floor)
    scored = {
        key: ratio(ignored.get(key, 0), value)
        for key, value in received.items()
        if value >= floor
    }
    write_people(ctx, out, scored, unit="%", fmt=lambda value: "%.1f%%" % (value*100),
                 min_n=floor, n_of=lambda pid: received.get(pid, 0))
    if not scored:
        return
    overall = ratio(sum(ignored.values()), sum(received.values()))
    note = "被 @ 之后 %d 分钟内没说话，算被无视一次；全群平均 %.1f%%" % (
        ctx.param('threshold.rel.ignored_seconds') // 60,
        overall * 100.0,
    )
    out.facts("main", note=note, total=sum(received.values()))


@register_item("rel.chain", layer="stats", attach=True, native=True)
def _chain(ctx: InsightContext, out) -> None:
    """逮住一个人连着回。"""

    chains: Counter = Counter()
    last: Optional[Tuple[str, str]] = None
    for index, msg in enumerate(ctx.messages):
        source = ctx.keys[index]
        target = _reply_target(ctx, index)
        if not source or not target:
            continue
        if last is not None and last == (source, target):
            chains[source] += 1
        last = (source, target)
    if not chains:
        write_unavailable(ctx, out)
        return
    write_people(ctx, out, dict(chains), unit="次")
    note = "同一个人连着回复同一个人的次数（中间没换目标才算）"
    out.facts("main", note=note, total=sum(chains.values()))


@register_item("rel.selfReply", layer="stats", attach=True, native=True)
def _self_reply(ctx: InsightContext, out) -> None:
    """自己回复自己。"""

    counts: Counter = Counter()
    for index, msg in enumerate(ctx.messages):
        source = ctx.keys[index]
        reply = msg.reply_to
        if not source or reply is None or not reply.sender_uin:
            continue
        target = ctx.identity.key_of_uin(reply.sender_uin) or ""
        if target and target == source:
            counts[source] += 1
    if not counts:
        write_unavailable(ctx, out)
        return
    write_people(ctx, out, dict(counts), unit="次")
    note = "回复的对象是自己；共 %d 条" % sum(counts.values())
    out.facts("main", note=note, total=sum(counts.values()))


@register_item("rel.pet", layer="stats", attach=True, native=True)
def _pet(ctx: InsightContext, out) -> None:
    """被 @ 和被互动最多的人（群宠）。"""

    interactions = _interact_pairs(ctx)
    received: Counter = Counter()
    for (_source, target), value in interactions.items():
        received[target] += value
    floor = max(5, sample_min(ctx))
    ctx.declare_floor(floor)
    scored: Dict[str, float] = {}
    for key, bucket in ctx.per.items():
        if bucket.count < floor:
            continue
        hit = bucket.at_received + received.get(key, 0)
        scored[key] = ratio(hit, bucket.count)
    if not scored:
        write_unavailable(ctx, out)
        return
    write_people(ctx, out, scored, unit="次/条", fmt=lambda value: "%.2f 次/条" % value, min_n=floor)
    lowest = sorted(scored.items(), key=lambda kv: (kv[1], ctx.sort_key(kv[0])))[:3]
    note = "被 @ 次数 + 被互动次数 ÷ 发言条数；最没人理的：%s" % "、".join(
        "%s %.2f" % (ctx.name_of(key), value) for key, value in lowest
    )
    out.facts("main", note=note, total=len(scored))


@register_item("rel.replyTendency", layer="stats", attach=True, native=True)
def _reply_tendency(ctx: InsightContext, out) -> None:
    """说话的人里，谁最爱用「回复」。"""

    ctx.declare_floor(ctx.param('threshold.rel.tendency_min_messages'))
    scored: Dict[str, float] = {}
    for key, bucket in ctx.per.items():
        if bucket.count < ctx.param('threshold.rel.tendency_min_messages'):
            continue
        scored[key] = ratio(bucket.replies_sent, bucket.count)
    if not scored:
        write_unavailable(ctx, out)
        return
    write_people(ctx, out, scored, unit="%", fmt=lambda value: "%.1f%%" % (value * 100.0), min_n=ctx.param('threshold.rel.tendency_min_messages'))
    note = "发出的消息里有多少条是「回复」；只算发言 ≥%d 条的人" % ctx.param('threshold.rel.tendency_min_messages')
    out.facts("main", note=note, total=len(scored))


def _pairs(out, edges):
    merged = Counter()
    for (left, right), value in edges.items():
        if left != right:
            merged[tuple(sorted((left, right)))] += value
    for (left, right), value in merged.items():
        out.group("main", fingerprint([left, right]), v=value, x={"a": left, "b": right})
    return merged


@register_item("rel.closest", layer="stats", native=True)
def _closest(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_closest(ctx, pid), unit="次")
    if _pairs(out, ctx.pair_edges):
        out.facts("main", note="@ 与回复合并计权；双向合计后按次数排")


@register_item("rel.oneArrow", layer="stats", native=True)
def _one_arrow(ctx: InsightContext, out) -> None:
    best, targets = {}, {}
    for (source, target), value in ctx.pair_edges.items():
        if source == target or value < ctx.param("threshold.rel.one_arrow_min"):
            continue
        back = ctx.pair_edges.get((target, source), 0)
        if back and value < ctx.param("threshold.rel.one_arrow_factor")*back:
            continue
        out.group("main", fingerprint([source, target]), v=value, x={"from": source, "to": target, "back": back})
        if source not in best or value > best[source]:
            best[source], targets[source] = value, {"to": target, "back": back}
    write_people(ctx, out, best, unit="次", extra_of=targets.get)
    if best:
        out.facts("main", note="单向 ≥%d 次，且至少是对方向的 %.0f 倍"
                  % (ctx.param("threshold.rel.one_arrow_min"), ctx.param("threshold.rel.one_arrow_factor")))


@register_item("rel.intimate", layer="stats", native=True)
def _intimate(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_intimate(ctx, pid), unit="次")
    counts = Counter()
    for index in range(1, ctx.n):
        left, right = ctx.keys[index-1], ctx.keys[index]
        if left and right and left != right and ctx.ts[index]-ctx.ts[index-1] <= ctx.param("threshold.rel.intimate_seconds")*1000:
            counts[tuple(sorted((left, right)))] += 1
    if _pairs(out, counts):
        out.facts("main", note="两个人交替发言、相邻两条间隔 ≤%d 秒的次数" % ctx.param("threshold.rel.intimate_seconds"))


@register_item("rel.interact", layer="stats", native=True)
def _interact(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_interact(ctx, pid), unit="次")
    if _pairs(out, _interact_pairs(ctx)):
        out.facts("main", note="互动动作（戳一戳、拍一拍…）的发起与受者合并计权")


@register_item("rel.hobby", layer="stats", native=True)
def _hobby(ctx: InsightContext, out) -> None:
    targets = defaultdict(set)
    for (source, target), value in ctx.pair_edges.items():
        if source != target and value >= 2:
            targets[source].add(target)
    active = sorted(ctx.per, key=lambda pid: (-ctx.per[pid].count, ctx.sort_key(pid)))[:ctx.param("threshold.rel.hobby_top")]
    candidates = [pid for pid in active if len(targets.get(pid, ())) >= ctx.param("threshold.rel.hobby_min_edges")]
    if len(candidates) < 2:
        write_unavailable(ctx, out)
        return
    best, partners = {}, {}
    for index, left in enumerate(candidates):
        for right in candidates[index+1:]:
            shared = targets[left] & targets[right]
            if not shared:
                continue
            score = ratio(len(shared), len(targets[left] | targets[right]))
            out.group("main", fingerprint([left, right]), v=score,
                      x={"from": left, "to": right, "sharedPids": sorted(shared), "sharedCount": len(shared)})
            for me, other in ((left, right), (right, left)):
                if me not in best or score > best[me]:
                    best[me], partners[me] = score, {"with": other}
    write_people(ctx, out, best, extra_of=partners.get)
    if best:
        out.facts("main", referencePeople=candidates,
                  note="只比发言最多的 %d 人，且 @ 对象 ≥%d 个才参与；相似度 = 共同对象 ÷ 并集"
                  % (ctx.param("threshold.rel.hobby_top"), ctx.param("threshold.rel.hobby_min_edges")))


@register_item("rel.cold", layer="stats", attach=True, native=True)
def _cold(ctx: InsightContext, out) -> None:
    minimum = ctx.param("threshold.rel.tendency_min_messages")
    received = Counter()
    for (_, target), value in _interact_pairs(ctx).items():
        received[target] += value
    flags, details = {}, {}
    for pid, bucket in ctx.per.items():
        cold = bucket.count >= minimum and not bucket.replied and not bucket.at_received and not received.get(pid, 0)
        flags[pid] = 1.0 if cold else 0.0
        if cold:
            details[pid] = {"count": bucket.count}
    write_people(ctx, out, flags, min_n=minimum, fmt=lambda value: "是" if value else "否", extra_of=details.get)
    if details:
        out.facts("main", note="发言 ≥%d 条，但被回复、被 @、被互动都是 0；共 %d 人" % (minimum, len(details)), total=len(details))


def _partner_best(
    ctx: InsightContext,
    key: str,
    edges: Dict[Tuple[str, str], int],
) -> Tuple[int, str]:
    """把有向边按「对手」合并（双向合计），返回他最强的那一段。"""

    merged: Dict[str, int] = {}
    for (source, target), value in edges.items():
        if source == key and target != key:
            merged[target] = merged.get(target, 0) + int(value)
        elif target == key and source != key:
            merged[source] = merged.get(source, 0) + int(value)
    if not merged:
        return (0, "")
    partner = min(merged.items(), key=lambda kv: (-kv[1], ctx.sort_key(kv[0])))[0]
    return (merged[partner], partner)


def _own_closest(ctx: InsightContext, key: str) -> Optional[Tuple[Any, Optional[str], Optional[Dict[str, Any]], Optional[int]]]:
    """个人版：他自己最黏的那一段关系（@ 与回复合并、双向合计）。"""

    value, partner = _partner_best(ctx, key, ctx.pair_edges)
    if not partner:
        return (0, "", None, 0)
    extra = {"partner": partner, "total": value}
    return (value, None, extra, value)


def _own_intimate(ctx: InsightContext, key: str) -> Optional[Tuple[Any, Optional[str], Optional[Dict[str, Any]], Optional[int]]]:
    """个人版：他和谁最常「抢着说话」（相邻两条间隔 ≤30 秒）。"""

    counts: Counter = Counter()
    for index in range(1, ctx.n):
        left = ctx.keys[index - 1]
        right = ctx.keys[index]
        if not left or not right or left == right:
            continue
        if left != key and right != key:
            continue
        if ctx.ts[index] - ctx.ts[index - 1] > ctx.param('threshold.rel.intimate_seconds') * 1000:
            continue
        pair = (left, right) if left < right else (right, left)
        counts[pair] += 1
    if not counts:
        return (0, "", None, 0)
    pair, value = min(counts.items(), key=lambda kv: (-kv[1], kv[0][0], kv[0][1]))
    partner = pair[1] if pair[0] == key else pair[0]
    extra = {"partner": partner, "total": value}
    return (value, None, extra, value)


def _own_interact(ctx: InsightContext, key: str) -> Optional[Tuple[Any, Optional[str], Optional[Dict[str, Any]], Optional[int]]]:
    """个人版：他和谁互相戳得最多（发起与受者合并计权）。"""

    value, partner = _partner_best(ctx, key, _interact_pairs(ctx))
    if not partner:
        return (0, "", None, 0)
    extra = {"partner": partner, "total": value}
    return (value, None, extra, value)
