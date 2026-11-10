# -*- coding: utf-8 -*-
"""社交网络的 21 个直接事实计算器。"""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

from ..people import write_people, write_projection, write_unavailable

from ..context import (
    InsightContext,
    fmt_num,
    pct,
    ratio,
    register_item,
    repeat_events,
    sample_min,
)

from ..projection import best_of

#: PageRank 参数（§1.12 第 022 项：30 轮、阻尼 0.85）。
PAGERANK_DAMPING = 0.85
PAGERANK_ROUNDS = 30


def _graph(ctx: InsightContext, edges: Counter) -> Tuple[List[str], Dict[Tuple[str, str], int]]:
    nodes: List[str] = []
    seen: Dict[str, None] = {}
    merged: Counter = Counter()
    for (source, target), value in edges.items():
        if source == target:
            continue
        if source not in seen:
            seen[source] = None
            nodes.append(source)
        if target not in seen:
            seen[target] = None
            nodes.append(target)
        merged[(source, target)] = value
    return nodes, merged


def _pagerank(nodes: List[str], edges: Dict[Tuple[str, str], int], *, damping=PAGERANK_DAMPING, rounds=PAGERANK_ROUNDS) -> Dict[str, float]:
    if not nodes:
        return {}
    out_weight: Dict[str, float] = defaultdict(float)
    for (source, target), value in edges.items():
        out_weight[source] += value
    scores = {node: 1.0 / len(nodes) for node in nodes}
    for _round in range(rounds):
        nxt = {node: (1.0 - damping) / len(nodes) for node in nodes}
        for (source, target), value in edges.items():
            weight = out_weight[source]
            if weight <= 0:
                continue
            nxt[target] += damping * value / weight * scores[source]
        scores = nxt
    return scores


@register_item("social.pagerank", layer="stats", native=True)
def _pagerank_item(ctx: InsightContext, out) -> None:
    """影响力 PageRank：在 @ 有向图上跑 30 轮。"""

    nodes, edges = _graph(ctx, ctx.at_edges)
    if not edges:
        write_unavailable(ctx, out)
        return
    scores = _pagerank(nodes, edges, damping=ctx.param("threshold.social.pagerank_damping"), rounds=ctx.param("threshold.social.pagerank_rounds"))
    write_people(ctx, out, scores, unit="", fmt=lambda v: "%.4f" % v)
    positive_count = sum(1 for value in scores.values() if value is not None and value > 0)
    if not positive_count:
        return None
    out.facts("main", note="@ 有向图（%d 人 / %d 条边）上的 PageRank，阻尼 %.2f、%d 轮；分高说明「被重要的人 @」"
        % (len(nodes), len(edges), ctx.param('threshold.social.pagerank_damping'), ctx.param('threshold.social.pagerank_rounds')), total=len(nodes))


@register_item("social.focus", layer="stats", attach=True, native=True)
def _focus(ctx: InsightContext, out) -> None:
    """专注度：最大出边占全部互动的比例。"""

    out_total: Counter = Counter()
    out_max: Counter = Counter()
    out_top: Dict[str, str] = {}
    for (source, target), value in ctx.pair_edges.items():
        if source == target:
            continue
        out_total[source] += value
        if value > out_max[source]:
            out_max[source] = value
            out_top[source] = target
    floor = sample_min(ctx)
    ctx.declare_floor(floor)
    scored: Dict[str, Any] = {}
    for key, total in out_total.items():
        if ctx.count_of(key) < floor or total <= 0:
            continue
        scored[key] = ratio(out_max.get(key, 0), total)
    # 全员保留样本状态；目标用稳定引用保存，名称由视图解析。
    write_people(ctx, out,
        {key: round(value, 3) for key, value in scored.items()},
        unit="",
        min_n=floor,
        fmt=pct,
        extra_of=lambda key: {"target": out_top[key]} if out_top.get(key) else None,
    )
    if not scored:
        return
    focused = sum(1 for value in scored.values() if value >= 0.5)
    out.facts("main",
        note="最大出边占全部互动的比例；≥50%% 的「专一型」有 %d 人" % focused,
        total=len(scored),
    )


@register_item("social.cited", layer="stats", attach=True, native=True)
def _cited(ctx: InsightContext, out) -> None:
    """被引用率：被回复数 ÷ 发言数。"""

    floor = sample_min(ctx)
    ctx.declare_floor(floor)
    scored: Dict[str, Any] = {}
    for key, bucket in ctx.per.items():
        if bucket.count < floor:
            continue
        scored[key] = ratio(bucket.replied, bucket.count)
    write_people(ctx, out, scored, unit="", fmt=pct, min_n=floor)
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    overall = ratio(sum(b.replied for b in ctx.per.values()), ctx.total)
    out.facts("main", note="被回复次数 ÷ 发言条数；全群平均 %.1f%%（每条消息有这么大比例被人回复）" % (overall * 100.0), total=positive_count)


@register_item("social.triad", layer="stats", native=True)
def _triad(ctx: InsightContext, out) -> None:
    """三元环：无向图里三点闭环的个数。"""

    adjacency: Dict[str, set] = defaultdict(set)
    for (source, target) in ctx.pair_edges:
        if source == target:
            continue
        adjacency[source].add(target)
        adjacency[target].add(source)
    if not adjacency:
        return None
    triad = 0
    for node, neighbours in adjacency.items():
        ordered = sorted(neighbours)
        for pos, left in enumerate(ordered):
            left_set = adjacency[left]
            for right in ordered[pos + 1:]:
                if right in left_set:
                    triad += 1
    edges = sum(len(value) for value in adjacency.values()) // 2
    nodes = len(adjacency)
    possible = nodes * (nodes - 1) * (nodes - 2) / 6.0
    out.group("main", ".", v=triad, d=fmt_num(triad, " 个"))
    out.facts("main",
        note="把 @ 与回复合并成无向图：%d 人 / %d 条边 / %d 个三点闭环（理论上限 %.0f）" % (nodes, edges, triad, possible),
    )


@register_item("social.balance", layer="stats", native=True)
def _balance(ctx: InsightContext, out) -> None:
    """双向对等度及每个人最对等的关系。"""
    write_projection(ctx, out, lambda key: _own_balance(ctx, key), unit="%", fmt=lambda value: "对等 %.0f%%" % (value * 100.0))
    directed = _directed_edges(ctx)
    seen = set()
    matched = 0
    for (source, target), value in directed.items():
        pair = tuple(sorted((source, target)))
        if pair in seen:
            continue
        seen.add(pair)
        back = directed.get((target, source), 0)
        if back <= 0:
            continue
        score = ratio(min(value, back), max(value, back))
        if score < .8:
            continue
        matched += 1
        out.group("main", _relation_key(*pair), v=value + back,
                  d="对等 %.0f%%（%d ↔ %d）" % (score * 100.0, value, back),
                  x={"a": source, "b": target, "balance": round(score, 3), "forward": value, "backward": back})
    if matched:
        out.facts("main", note="双向互动量之比 ≥80%% 算对等关系；共 %d 对" % matched)


@register_item("social.arrow", layer="stats", native=True)
def _arrow(ctx: InsightContext, out) -> None:
    """单向关系及每个人最重的一次单向联系。"""
    write_projection(ctx, out, lambda key: _own_arrow(ctx, key), unit="次")
    directed = _directed_edges(ctx)
    matched = 0
    for (source, target), value in directed.items():
        if value < 10 or directed.get((target, source), 0) > 0:
            continue
        matched += 1
        out.group("main", _relation_key(source, target), v=value,
                  d="%d 次 · 对方一次没回" % value, x={"a": source, "b": target})
    if matched:
        out.facts("main", note="单向 ≥10 次、反向 0 次；共 %d 对" % matched)


@register_item("social.repeatFaction", layer="stats", native=True)
def _repeat_faction(ctx: InsightContext, out) -> None:
    """按稳定成员标识计算复读共同参与关系。"""
    write_projection(ctx, out, lambda key: _own_repeat_faction(ctx, key), unit="段")
    pairs: Counter = Counter()
    members = set()
    for event in repeat_events(ctx):
        keys = sorted(set(event.participant_keys))
        members.update(keys)
        for position, left in enumerate(keys):
            for right in keys[position + 1:]:
                pairs[(left, right)] += 1
    for (left, right), value in pairs.items():
        out.group("main", _relation_key(left, right), v=value, x={"a": left, "b": right})
    if pairs:
        out.facts("main", note="同一段复读里出现过的两个人计一次；共 %d 组、%d 人参与" % (len(pairs), len(members)))


def _relation_key(source, target):
    value = json.dumps([source, target], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(value.encode("utf8")).hexdigest()[:24]


def _write_network(ctx, out, counts, description):
    nodes, edges = _graph(ctx, counts)
    if not edges:
        return
    for pid in nodes:
        out.group("main", pid, v=ctx.count_of(pid))
    for (source, target), value in edges.items():
        out.edge("main", _relation_key(source, target), source, target, v=value)
    out.facts("main", note="%s：%d 人 / %d 条边 / %d 次互动" % (description, len(nodes), len(edges), sum(edges.values())))


@register_item("social.at", layer="stats", native=True)
def _at_graph(ctx: InsightContext, out) -> None:
    """@ 有向图。"""
    _write_network(ctx, out, ctx.at_edges, "@ 元素建的有向边")


@register_item("social.reply", layer="stats", native=True)
def _reply_graph(ctx: InsightContext, out) -> None:
    """回复网络。"""
    _write_network(ctx, out, ctx.reply_edges, "回复元素反查原消息建的边")


@register_item("social.isolated", layer="stats", native=True)
def _isolated(ctx: InsightContext, out) -> None:
    """完整保存互动度数；低分位的选择交给视图规则。"""
    from ..context import quantile
    degree: Counter = Counter()
    for source, target in ctx.pair_edges:
        if source != target:
            degree[source] += 1
            degree[target] += 1
    values = [degree.get(key, 0) for key in ctx.per]
    if not values:
        return
    threshold = quantile(values, .10)
    picked = sum(1 for value in values if value <= threshold)
    write_people(ctx, out, {key: float(degree.get(key, 0)) for key in ctx.per},
                 unit="个", extra_of=lambda key: {"messages": ctx.count_of(key)})
    out.facts("main", note="互动度数（@ + 回复的对手数）≤ 全群 10%% 分位（%.0f）的人，共 %d 人；按度数升序" % (threshold, picked), total=picked)


@register_item("social.bridge", layer="stats", native=True)
def _bridge(ctx: InsightContext, out) -> None:
    """桥接者：用「度数 × 邻居数」近似（真正的介数中心性在 200 人规模上不划算）。"""

    adjacency: Dict[str, set] = defaultdict(set)
    for (source, target) in ctx.pair_edges:
        if source == target:
            continue
        adjacency[source].add(target)
        adjacency[target].add(source)
    if not adjacency:
        write_unavailable(ctx, out)
        return
    scored: Dict[str, Any] = {}
    for key, neighbours in adjacency.items():
        reach = set()
        for neighbour in neighbours:
            reach |= adjacency[neighbour]
        reach.discard(key)
        scored[key] = len(neighbours) * len(reach - neighbours)
    write_people(ctx, out, scored, unit="")
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    out.facts("main", note="近似介数：互动对手数 × 二跳能碰到的新面孔数（真介数中心性在 200 人规模上不划算）", total=positive_count)


@register_item("social.community", layer="stats", native=True)
def _community(ctx: InsightContext, out) -> None:
    """小团体：标签传播（权重 = @ + 回复，10 轮）。"""

    adjacency: Dict[str, Counter] = defaultdict(Counter)
    for (source, target), value in ctx.pair_edges.items():
        if source == target:
            continue
        adjacency[source][target] += value
        adjacency[target][source] += value
    if not adjacency:
        return None
    labels: Dict[str, str] = {key: key for key in adjacency}
    for _round in range(10):
        changed = False
        for key in adjacency:
            weights: Counter = Counter()
            for neighbour, value in adjacency[key].items():
                weights[labels[neighbour]] += value
            if not weights:
                continue
            best = max(weights.items(), key=lambda kv: (kv[1], kv[0]))[0]
            if best != labels[key]:
                labels[key] = best
                changed = True
        if not changed:
            break
    groups: Dict[str, List[str]] = defaultdict(list)
    for key, label in labels.items():
        groups[label].append(key)
    sizes = sorted((len(value) for value in groups.values()), reverse=True)
    for label, members in groups.items():
        out.group("main", label, v=len(members), d="%d 人" % len(members), x={"members": sorted(members)})
    out.facts("main",
        note="标签传播 10 轮：%d 个社区，最大 %d 人、次大 %d 人"
        % (len(groups), sizes[0] if sizes else 0, sizes[1] if len(sizes) > 1 else 0),
    )


@register_item("social.forward", layer="stats", attach=True, native=True)
def _forward(ctx: InsightContext, out) -> None:
    """谁合并转发得最多。"""

    scored = {key: float(bucket.forwards) for key, bucket in ctx.per.items() if bucket.forwards > 0}
    write_people(ctx, out, scored, unit="条")
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    total = sum(bucket.forwards for bucket in ctx.per.values())
    out.facts("main", note="全群合并转发 %d 条" % total, total=positive_count)


@register_item("social.replySent", layer="stats", attach=True, native=True)
def _reply_sent(ctx: InsightContext, out) -> None:
    """谁最爱回复别人。"""

    scored = {key: float(bucket.replies_sent) for key, bucket in ctx.per.items() if bucket.replies_sent > 0}
    write_people(ctx, out, scored, unit="条")
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    total = sum(bucket.replies_sent for bucket in ctx.per.values())
    out.facts("main", note="全群回复 %d 条" % total, total=positive_count)


@register_item("social.replyRecv", layer="stats", attach=True, native=True)
def _reply_recv(ctx: InsightContext, out) -> None:
    """谁最常被回复。"""

    scored = {key: float(bucket.replied) for key, bucket in ctx.per.items() if bucket.replied > 0}
    write_people(ctx, out, scored, unit="次")
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    total = sum(bucket.replied for bucket in ctx.per.values())
    out.facts("main", note="全群被回复 %d 次" % total, total=positive_count)


@register_item("social.atSent", layer="stats", attach=True, native=True)
def _at_sent(ctx: InsightContext, out) -> None:
    """谁最爱 @ 人。"""

    scored = {key: float(bucket.at_sent) for key, bucket in ctx.per.items() if bucket.at_sent > 0}
    write_people(ctx, out, scored, unit="次")
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    total = sum(bucket.at_sent for bucket in ctx.per.values())
    out.facts("main", note="全群 @ 了 %d 次" % total, total=positive_count)


@register_item("social.atRecv", layer="stats", attach=True, native=True)
def _at_recv(ctx: InsightContext, out) -> None:
    """谁最常被 @。"""

    scored = {key: float(bucket.at_received) for key, bucket in ctx.per.items() if bucket.at_received > 0}
    write_people(ctx, out, scored, unit="次")
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    total = sum(bucket.at_received for bucket in ctx.per.values())
    out.facts("main", note="全群被 @ 了 %d 次" % total, total=positive_count)


@register_item("social.linkCount", layer="stats", attach=True, native=True)
def _link_count(ctx: InsightContext, out) -> None:
    """谁最爱发链接。"""

    scored = {key: float(bucket.links) for key, bucket in ctx.per.items() if bucket.links > 0}
    write_people(ctx, out, scored, unit="条")
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    total = sum(bucket.links for bucket in ctx.per.values())
    out.facts("main", note="全群带链接的消息 %d 条" % total, total=positive_count)


def _interact_counts(ctx: InsightContext, field: str) -> Dict[str, int]:
    """数互动动作：``field`` 取 ``sent`` / ``recv``。

    互动动作是 subType=17 的 system 消息，kept 里一条都没有，所以扫
    ``ctx.events`` 并读 ``msg.interact``；身份走 ``uid_to_key``。
    """

    counts: Dict[str, int] = {}
    for msg in ctx.events:
        act = getattr(msg, "interact", None)
        if act is None:
            continue
        uid = act.from_uid if field == "sent" else act.to_uid
        if not uid:
            continue
        key = ctx.identity.uid_to_key.get(uid)
        if not key:
            continue
        counts[key] = counts.get(key, 0) + 1
    return counts


@register_item("social.interactSent", layer="stats", attach=True, native=True)
def _interact_sent(ctx: InsightContext, out) -> None:
    """谁最爱戳别人。"""

    counts = _interact_counts(ctx, "sent")
    if not counts:
        write_unavailable(ctx, out)
        return
    scored = {key: float(value) for key, value in counts.items()}
    write_people(ctx, out, scored, unit="次")
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    out.facts("main", note="全群发出互动 %d 次" % sum(counts.values()), total=positive_count)


@register_item("social.interactRecv", layer="stats", attach=True, native=True)
def _interact_recv(ctx: InsightContext, out) -> None:
    """谁最常被戳。"""

    counts = _interact_counts(ctx, "recv")
    if not counts:
        write_unavailable(ctx, out)
        return
    scored = {key: float(value) for key, value in counts.items()}
    write_people(ctx, out, scored, unit="次")
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    out.facts("main", note="全群被互动 %d 次" % sum(counts.values()), total=positive_count)


@register_item("social.interactVerbs", layer="stats", native=True)
def _interact_verbs(ctx: InsightContext, out) -> None:
    """互动动词的群级分布和个人最常用动词。"""
    write_projection(ctx, out, lambda key: _own_interact_verbs(ctx, key), unit="次")
    verbs = Counter(message.interact.verb for message in ctx.events if message.interact is not None and message.interact.verb)
    total = sum(verbs.values())
    for verb, value in verbs.items():
        out.group("main", verb, v=value, d="%d 次 · %.1f%%" % (value, ratio(value, total) * 100.0), x={"x": verb})
    if total:
        out.facts("main", note="共 %d 次互动，%d 种动词（动词由 QQ 随机分配，名字取最多那个）" % (total, len(verbs)))


def _directed_edges(ctx: InsightContext) -> Dict[Tuple[str, str], int]:
    """双向边摊成有向：``pair_edges`` 已经把回复与 @ 合并过，这里只拆方向。"""

    directed: Dict[Tuple[str, str], int] = {}
    for (source, target), value in ctx.pair_edges.items():
        if source == target:
            continue
        directed[(source, target)] = directed.get((source, target), 0) + int(value)
    return directed


def _own_balance(ctx: InsightContext, key: str) -> Optional[Tuple[Any, Optional[str], Optional[Dict[str, Any]], Optional[int]]]:
    """个人版：他最好的一段「有来有回」关系有多对等（双向都有量才算）。"""

    directed = _directed_edges(ctx)
    best_score = 0.0
    best_total = 0
    best_partner = ""
    best_pair = (0, 0)
    for (source, target), value in directed.items():
        if source != key:
            continue
        back = directed.get((target, source), 0)
        if back <= 0:
            continue
        low, high = (value, back) if value < back else (back, value)
        score = ratio(low, high)
        total = value + back
        if score > best_score or (score == best_score and total > best_total):
            best_score = score
            best_total = total
            best_partner = target
            best_pair = (value, back)
    if not best_partner:
        return (0.0, "", None, 0)
    label = "和 %s 对等 %.0f%%（%d ↔ %d）" % (
        ctx.name_of(best_partner),
        best_score * 100.0,
        best_pair[0],
        best_pair[1],
    )
    extra = {
        "partner": best_partner,
        "partnerName": ctx.name_of(best_partner),
        "total": best_total,
    }
    return (round(best_score, 4), label, extra, best_total)


def _own_arrow(ctx: InsightContext, key: str) -> Optional[Tuple[Any, Optional[str], Optional[Dict[str, Any]], Optional[int]]]:
    """个人版：他发出过最重的一条「对方一次没回」的单箭头。"""

    directed = _directed_edges(ctx)
    best_value = 0
    best_target = ""
    for (source, target), value in directed.items():
        if source != key or value < 1:
            continue
        if directed.get((target, source), 0) > 0:
            continue
        if value > best_value:
            best_value = value
            best_target = target
    if not best_target:
        return (0, "", None, 0)
    label = "对 %s 单向 %d 次" % (ctx.name_of(best_target), best_value)
    extra = {"target": best_target, "targetName": ctx.name_of(best_target)}
    return (best_value, label, extra, best_value)


def _own_repeat_faction(ctx: InsightContext, key: str) -> Optional[Tuple[Any, Optional[str], Optional[Dict[str, Any]], Optional[int]]]:
    """个人版：他自己参与过多少段复读（同一段只计一次）。"""

    events = repeat_events(ctx)
    if not events:
        return (0, "", None, 0)
    joined = 0
    partners: Counter = Counter()
    for event in events:
        people = list(event.participant_keys)
        if key not in people:
            #: 起头的人不在 participants 里也算参与 —— 他确实是这一段的一员。
            if getattr(event, "initiator_key", "") != key:
                continue
        joined += 1
        for other in people:
            if other != key:
                partners[other] += 1
    if not joined:
        return (0, "", None, 0)
    label = "参与复读 %d 段" % joined
    if partners:
        label += "，最常和 %s" % ctx.name_of(partners.most_common(1)[0][0])
    return (joined, label, {"events": joined}, joined)


def _own_interact_verbs(ctx: InsightContext, key: str) -> Optional[Tuple[Any, Optional[str], Optional[Dict[str, Any]], Optional[int]]]:
    """个人版：他自己发出互动时，最常用的那个动词与次数。"""

    verbs: Counter = Counter()
    for msg in ctx.events:
        act = getattr(msg, "interact", None)
        if act is None or not act.verb:
            continue
        if ctx.identity.uid_to_key.get(act.from_uid) != key:
            continue
        verbs[act.verb] += 1
    if not verbs:
        return (0, "", None, 0)
    verb, value = best_of(verbs)
    label = "%s %d 次" % (verb, value)
    return (value, label, {"verb": verb, "verbs": len(verbs), "total": sum(verbs.values())}, sum(verbs.values()))
