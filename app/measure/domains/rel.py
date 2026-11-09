# -*- coding: utf-8 -*-
"""I 关系情感（11 项）。"""

from __future__ import annotations

import bisect
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

from ..context import (
    InsightContext,
    fmt_num,
    keyed_rows,
    pairs_payload,
    rank_payload,
    rank_rows,
    ratio,
    register_item,
    sample_min,
)

from ..projection import hand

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
    for msg in ctx.all_messages:
        item = msg.interact
        if item is None:
            continue
        source = uid_to_key.get(item.from_uid) or ""
        target = uid_to_key.get(item.to_uid) or ""
        if source and target and source != target:
            pairs[(source, target)] += 1
    return pairs


@register_item("rel.ignored", layer="stats", attach=True)
def _ignored(ctx: InsightContext) -> Optional[Dict[str, Any]]:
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
    if not scored:
        return None
    rows = rank_rows(
        ctx,
        scored,
        unit="%",
        fmt=lambda value: "%.1f%%" % (value * 100.0),
        top=20,
        min_n=floor,
        n_of=lambda key: received.get(key, 0),
    )
    overall = ratio(sum(ignored.values()), sum(received.values()))
    note = "被 @ 之后 %d 分钟内没说话，算被无视一次；全群平均 %.1f%%" % (
        ctx.param('threshold.rel.ignored_seconds') // 60,
        overall * 100.0,
    )
    return rank_payload(rows, unit="%", note=note, total=sum(received.values()))


@register_item("rel.chain", layer="stats", attach=True)
def _chain(ctx: InsightContext) -> Optional[Dict[str, Any]]:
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
        return None
    rows = rank_rows(ctx, dict(chains), unit="次", top=20)
    note = "同一个人连着回复同一个人的次数（中间没换目标才算）"
    return rank_payload(rows, unit="次", note=note, total=sum(chains.values()))


@register_item("rel.selfReply", layer="stats", attach=True)
def _self_reply(ctx: InsightContext) -> Optional[Dict[str, Any]]:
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
        return None
    rows = rank_rows(ctx, dict(counts), unit="次", top=20)
    note = "回复的对象是自己；共 %d 条" % sum(counts.values())
    return rank_payload(rows, unit="次", note=note, total=sum(counts.values()))


@register_item("rel.pet", layer="stats", attach=True)
def _pet(ctx: InsightContext) -> Optional[Dict[str, Any]]:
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
        return None
    rows = rank_rows(ctx, scored, unit="次/条", fmt=lambda value: "%.2f 次/条" % value, top=20, min_n=floor)
    lowest = sorted(scored.items(), key=lambda kv: (kv[1], ctx.sort_key(kv[0])))[:3]
    note = "被 @ 次数 + 被互动次数 ÷ 发言条数；最没人理的：%s" % "、".join(
        "%s %.2f" % (ctx.name_of(key), value) for key, value in lowest
    )
    return rank_payload(rows, unit="次/条", note=note, total=len(scored))


@register_item("rel.replyTendency", layer="stats", attach=True)
def _reply_tendency(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """说话的人里，谁最爱用「回复」。"""

    ctx.declare_floor(ctx.param('threshold.rel.tendency_min_messages'))
    scored: Dict[str, float] = {}
    for key, bucket in ctx.per.items():
        if bucket.count < ctx.param('threshold.rel.tendency_min_messages'):
            continue
        scored[key] = ratio(bucket.replies_sent, bucket.count)
    if not scored:
        return None
    rows = rank_rows(
        ctx,
        scored,
        unit="%",
        fmt=lambda value: "%.1f%%" % (value * 100.0),
        top=20,
        min_n=ctx.param('threshold.rel.tendency_min_messages'),
    )
    note = "发出的消息里有多少条是「回复」；只算发言 ≥%d 条的人" % ctx.param('threshold.rel.tendency_min_messages')
    return rank_payload(rows, unit="%", note=note, total=len(scored))


@register_item("rel.closest", layer="stats")
def _closest(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """互相回复最多的一对。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_closest(ctx, key), unit="次")


    rows = ctx.pair_rows(ctx.pair_edges, top=20, unit="次")
    if not rows:
        return None
    note = "@ 与回复合并计权；双向合计后按次数排"
    return pairs_payload(rows, unit="次", note=note)


@register_item("rel.oneArrow", layer="stats")
def _one_arrow(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """我总找你、你从不理我。"""

    rows: List[Dict[str, Any]] = []
    for (source, target), value in ctx.pair_edges.items():
        if source == target or value < ctx.param('threshold.rel.one_arrow_min'):
            continue
        back = ctx.pair_edges.get((target, source), 0)
        if back and value < ctx.param('threshold.rel.one_arrow_factor') * back:
            continue
        rows.append(
            {
                "from": source,
                "fromName": ctx.name_of(source),
                "to": target,
                "toName": ctx.name_of(target),
                "value": value,
                "display": "%d 次（对方回 %d 次）" % (value, back),
                "back": back,
            }
        )
    #: 台账是「人 -> 他最强的那一条单向边」：配对的另一半进 x。
    best: Dict[str, float] = {}
    best_to: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        key = row["from"]
        if key not in best or row["value"] > best[key]:
            best[key] = float(row["value"])
            best_to[key] = {"to": row["to"], "toName": row["toName"], "back": row["back"]}
    ctx.offer(best, unit="次", extra_of=lambda key: best_to.get(key))
    if not rows:
        return None
    rows.sort(key=lambda row: (-row["value"], ctx.sort_key(row["from"])))
    rows = rows
    for index, row in enumerate(rows):
        row["rank"] = index + 1
    note = "单向 ≥%d 次，且至少是对方向的 %.0f 倍" % (ctx.param('threshold.rel.one_arrow_min'), ctx.param('threshold.rel.one_arrow_factor'))
    return pairs_payload(rows, unit="次", note=note)


@register_item("rel.intimate", layer="stats")
def _intimate(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """两个人抢着说话、间隔极短。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_intimate(ctx, key), unit="次")


    counts: Counter = Counter()
    for index in range(1, ctx.n):
        left = ctx.keys[index - 1]
        right = ctx.keys[index]
        if not left or not right or left == right:
            continue
        if ctx.ts[index] - ctx.ts[index - 1] > ctx.param('threshold.rel.intimate_seconds') * 1000:
            continue
        counts[(left, right) if left < right else (right, left)] += 1
    rows = ctx.pair_rows(counts, top=20, unit="次")
    if not rows:
        return None
    note = "两个人交替发言、相邻两条间隔 ≤%d 秒的次数" % ctx.param('threshold.rel.intimate_seconds')
    return pairs_payload(rows, unit="次", note=note)


@register_item("rel.interact", layer="stats")
def _interact(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """戳来戳去最多的一对。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_interact(ctx, key), unit="次")


    rows = ctx.pair_rows(_interact_pairs(ctx), top=20, unit="次")
    if not rows:
        return None
    note = "互动动作（戳一戳、拍一拍…）的发起与受者合并计权"
    return pairs_payload(rows, unit="次", note=note)


@register_item("rel.hobby", layer="stats")
def _hobby(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """两个人的 @ 对象重叠得最多。"""

    out: Dict[str, set] = defaultdict(set)
    for (source, target), value in ctx.pair_edges.items():
        if source != target and value >= 2:
            out[source].add(target)
    active = sorted(ctx.per, key=lambda key: (-ctx.per[key].count, ctx.sort_key(key)))[:ctx.param('threshold.rel.hobby_top')]
    candidates = [key for key in active if len(out.get(key, ())) >= ctx.param('threshold.rel.hobby_min_edges')]
    if len(candidates) < 2:
        return None
    rows: List[Dict[str, Any]] = []
    for left_index in range(len(candidates)):
        left = candidates[left_index]
        left_set = out[left]
        for right_index in range(left_index + 1, len(candidates)):
            right = candidates[right_index]
            right_set = out[right]
            shared = left_set & right_set
            if not shared:
                continue
            union = len(left_set | right_set)
            score = ratio(len(shared), union)
            rows.append(
                {
                    "from": left,
                    "fromName": ctx.name_of(left),
                    "to": right,
                    "toName": ctx.name_of(right),
                    "value": score,
                    "display": "%.2f（%d 个共同对象）" % (score, len(shared)),
                    "shared": sorted(ctx.name_of(key) for key in shared)[:5],
                }
            )
    #: 台账是「人 -> 和他最像的那一个」，配对另一半进 x。
    best_hobby: Dict[str, float] = {}
    best_pair: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        for me, other in ((row["from"], row["to"]), (row["to"], row["from"])):
            if me not in best_hobby or row["value"] > best_hobby[me]:
                best_hobby[me] = row["value"]
                best_pair[me] = {"with": other, "withName": ctx.name_of(other)}
    ctx.offer(best_hobby, unit="", extra_of=lambda key: best_pair.get(key))
    if not rows:
        return None
    rows.sort(key=lambda row: (-row["value"], ctx.sort_key(row["from"])))
    rows = rows
    for index, row in enumerate(rows):
        row["rank"] = index + 1
    note = "只比发言最多的 %d 人，且 @ 对象 ≥%d 个才参与；相似度 = 共同对象 ÷ 并集" % (
        ctx.param('threshold.rel.hobby_top'),
        ctx.param('threshold.rel.hobby_min_edges'),
    )
    return pairs_payload(rows, unit="", note=note)


@register_item("rel.cold", layer="stats", attach=True)
def _cold(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """话很多但没人接的人。"""

    ctx.declare_floor(ctx.param('threshold.rel.tendency_min_messages'))
    interactions = _interact_pairs(ctx)
    received: Counter = Counter()
    for (_source, target), value in interactions.items():
        received[target] += value
    cold: List[str] = []
    for key, bucket in ctx.per.items():
        if bucket.count < ctx.param('threshold.rel.tendency_min_messages'):
            continue
        if bucket.replied or bucket.at_received or received.get(key, 0):
            continue
        cold.append(key)
    #: 台账口径：「是不是冷落者」是布尔事实，值给 1/0，条数进 x；
    #: 门槛（发言 ≥%d 条）走 min_n，样本不够的人写「数据不足」而不是「不冷」。
    cold_flags: Dict[str, float] = {}
    cold_detail: Dict[str, Dict[str, Any]] = {}
    cold_set = set(cold)
    for key in ctx.per:
        cold_flags[key] = 1.0 if key in cold_set else 0.0
        if key in cold_set:
            cold_detail[key] = {"count": ctx.count_of(key)}
    ctx.offer(
        cold_flags,
        unit="",
        min_n=ctx.param('threshold.rel.tendency_min_messages'),
        fmt=lambda value: "是" if value else "否",
        extra_of=lambda key: cold_detail.get(key),
    )
    if not cold:
        return None
    cold.sort(key=lambda key: (-ctx.count_of(key), ctx.sort_key(key)))
    rows = [
        {
            "rank": index + 1,
            "key": key,
            "name": ctx.name_of(key),
            "uin": ctx.uin_of(key),
            "value": ctx.count_of(key),
            "display": fmt_num(ctx.count_of(key), " 条"),
        }
        for index, key in enumerate(cold)
    ]
    note = "发言 ≥%d 条，但被回复、被 @、被互动都是 0；共 %d 人" % (ctx.param('threshold.rel.tendency_min_messages'), len(cold))
    return rank_payload(rows, unit="条", note=note, total=len(cold))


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
    label = "和 %s 共 %d 次" % (ctx.name_of(partner), value)
    extra = {"partner": partner, "partnerName": ctx.name_of(partner), "total": value}
    return (value, label, extra, value)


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
    label = "和 %s 交替 %d 次" % (ctx.name_of(partner), value)
    extra = {"partner": partner, "partnerName": ctx.name_of(partner), "total": value}
    return (value, label, extra, value)


def _own_interact(ctx: InsightContext, key: str) -> Optional[Tuple[Any, Optional[str], Optional[Dict[str, Any]], Optional[int]]]:
    """个人版：他和谁互相戳得最多（发起与受者合并计权）。"""

    value, partner = _partner_best(ctx, key, _interact_pairs(ctx))
    if not partner:
        return (0, "", None, 0)
    label = "和 %s 互动 %d 次" % (ctx.name_of(partner), value)
    extra = {"partner": partner, "partnerName": ctx.name_of(partner), "total": value}
    return (value, label, extra, value)
