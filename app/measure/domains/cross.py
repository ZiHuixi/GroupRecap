# -*- coding: utf-8 -*-
"""P 跨维度（11 项）。"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

from ..context import (
    InsightContext,
    compare_payload,
    dist_payload,
    fmt_num,
    graph_payload,
    keyed_rows,
    median,
    pairs_payload,
    ratio,
    register_item,
    repeat_events,
    sample_min,
)
from ..projection import hand, own_indices, own_messages

#: 「活跃」的门槛：人均条数 × 这个比例（与 base.sample_min 同一口径）。
ACTIVE_FACTOR = 0.10

#: 冷场：发言后这么多秒内没人说话（与 msg.deadAir 同口径）。
DEAD_AIR_SECONDS = 1800

#: 时段分桶（cross.*Hour 系列共用）。
HOUR_BUCKETS = (
    ("凌晨 0–5", 0, 6),
    ("早上 6–8", 6, 9),
    ("上午 9–11", 9, 12),
    ("午间 12–13", 12, 14),
    ("下午 14–17", 14, 18),
    ("傍晚 18–22", 18, 23),
    ("深夜 23", 23, 24),
)


def _hour_bucket(hour: int) -> str:
    for label, left, right in HOUR_BUCKETS:
        if left <= hour < right:
            return label
    return HOUR_BUCKETS[-1][0]


def _active_keys(ctx: InsightContext) -> List[str]:
    #: 这是跨项共用的辅助函数，不在这里声明门槛 —— 声明必须写在项函数自己身上，
    #: 否则门槛会被记到「恰好调用它的那一项」而不是真正定义它的项。
    floor = max(5, sample_min(ctx))
    return [key for key, bucket in ctx.per.items() if bucket.count >= floor]


def _group_compare(ctx: InsightContext, title_left: str, title_right: str, splitter, note: str) -> Optional[Dict[str, Any]]:
    """把活跃的人按 splitter(key) 分成两组，比条数/人数/人均字数。"""

    left_keys: List[str] = []
    right_keys: List[str] = []
    for key in _active_keys(ctx):
        (left_keys if splitter(key) else right_keys).append(key)
    if not left_keys or not right_keys:
        return None

    def _side(keys: List[str], label: str) -> Dict[str, Any]:
        total = sum(ctx.count_of(key) for key in keys)
        chars = sum(ctx.per[key].chars for key in keys)
        people = len(keys)
        return {
            "label": label,
            "value": total,
            "display": "%d 人 / %d 条 / 人均 %.0f 条" % (people, total, ratio(total, people)),
            "people": people,
            "average": round(ratio(total, people), 1),
            "charsPerMessage": round(ratio(chars, total), 1),
        }

    left = _side(left_keys, title_left)
    right = _side(right_keys, title_right)
    delta = "人均 %.0f → %.0f 条" % (left["average"], right["average"])
    return compare_payload(left, right, unit="条", note=note, delta=delta)


@register_item("cross.cardCrowd", layer="stats")
def _card_crowd(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """爱发卡片的是哪类人。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_card_crowd(ctx, key), unit="条")

    cards: Counter = Counter()
    for index, msg in enumerate(ctx.messages):
        key = ctx.keys[index]
        if key and (msg.card_title or msg.card_url):
            cards[key] += 1
    if not cards:
        return None
    rows: List[Dict[str, Any]] = []
    for key, value in sorted(cards.items(), key=lambda kv: (-kv[1], ctx.sort_key(kv[0]))):
        bucket = ctx.per.get(key)
        if bucket is None:
            continue
        rows.append(
            {
                "from": key,
                "fromName": ctx.name_of(key),
                "to": "%d 条" % value,
                "toName": "%d 条" % value,
                "value": value,
                "display": "%d 条卡片（占他发言 %.1f%%）" % (value, ratio(value, bucket.count) * 100.0),
                "share": round(ratio(value, bucket.count) * 100.0, 1),
            }
        )
    if not rows:
        return None
    for index, row in enumerate(rows):
        row["rank"] = index + 1
    note = "卡片消息最多的人；share 是他自己发言里卡片占的比例"
    return pairs_payload(rows, unit="条", note=note)


@register_item("cross.replyBond", layer="stats")
def _reply_bond(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """关系越近回复越快吗。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_reply_bond(ctx, key), unit="次")

    latencies: Dict[Tuple[str, str], List[float]] = defaultdict(list)
    for index, msg in enumerate(ctx.messages):
        source = ctx.keys[index]
        reply = msg.reply_to
        if not source or reply is None or not reply.message_id:
            continue
        ref = ctx.msg_by_id.get(reply.message_id)
        if ref is None or ref >= index:
            continue
        gap = (ctx.ts[index] - ctx.ts[ref]) / 1000.0
        if gap <= 0 or gap > 86_400:
            continue
        target = ctx.keys[ref]
        if not target or target == source:
            continue
        latencies[(source, target)].append(gap)
    if not latencies:
        return None
    rows: List[Dict[str, Any]] = []
    for (source, target), values in latencies.items():
        if len(values) < 3:
            continue
        strength = ctx.pair_edges.get((source, target), 0) + ctx.pair_edges.get((target, source), 0)
        rows.append(
            {
                "from": source,
                "fromName": ctx.name_of(source),
                "to": target,
                "toName": ctx.name_of(target),
                "value": round(median(values), 1),
                "display": "中位 %.0f 秒 · 互动 %d 次" % (median(values), strength),
                "strength": strength,
                "count": len(values),
            }
        )
    if len(rows) < 4:
        return None
    rows.sort(key=lambda row: (row["value"], ctx.sort_key(row["from"])))
    rows = rows[:20]
    for index, row in enumerate(rows):
        row["rank"] = index + 1
    #: 这一项问的是「关系越近回复越快吗」，所以出**对比**：强关系 vs 弱关系。
    #: 每对的明细挂在两侧的 ``rows`` 上，模板要画关系卡时仍能取到。
    strong = [row for row in rows if row["strength"] >= 20]
    weak = [row for row in rows if row["strength"] < 20]
    strong_median = median([row["value"] for row in strong]) if strong else 0.0
    weak_median = median([row["value"] for row in weak]) if weak else 0.0
    left = {
        "label": "互动 ≥20 次",
        "value": round(strong_median, 1),
        "display": "中位 %.0f 秒 · %d 对" % (strong_median, len(strong)),
        "people": len(strong),
        "rows": strong[:10],
    }
    right = {
        "label": "互动 <20 次",
        "value": round(weak_median, 1),
        "display": "中位 %.0f 秒 · %d 对" % (weak_median, len(weak)),
        "people": len(weak),
        "rows": weak[:10],
    }
    #: 时延差距不足 5% 时，两类关系统一说明为接近。
    if not strong or not weak:
        delta = "只有一类关系样本，没法比：强关系 %d 对 / 弱关系 %d 对" % (len(strong), len(weak))
    elif abs(strong_median - weak_median) < max(1.0, weak_median * 0.05):
        delta = "两类关系回复速度差不多：%.0f 秒 vs %.0f 秒" % (strong_median, weak_median)
    else:
        delta = "熟人回得%s：%.0f 秒 vs %.0f 秒" % (
            "快" if strong_median < weak_median else "慢",
            strong_median,
            weak_median,
        )
    note = "每对的回复时延中位数（秒）；互动 ≥20 次算强关系，其余算弱关系"
    return compare_payload(left, right, unit="秒", note=note, delta=delta)


@register_item("cross.lengthCrowd", layer="stats")
def _length_crowd(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """活跃的人说话更长还是更短。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    floor = max(5, sample_min(ctx))
    ctx.declare_floor(floor)
    hand(ctx, lambda key: _own_length_crowd(ctx, key), unit="字", fmt=lambda v: "%.1f 字" % v, min_n=floor)

    #: 必须按**活跃者内部**的中位切，不能用全群中位：全群中位被大量个位数发言的人拉低，
    #: 而 `_group_compare` 只比活跃者，结果是一侧 103 人、另一侧 0 人 → 这一项永远不出。
    active = _active_keys(ctx)
    if len(active) < 4:
        return None
    counts = sorted((ctx.per[key].count for key in active), reverse=True)
    middle = counts[len(counts) // 2]
    return _group_compare(
        ctx,
        "发言多的那半",
        "发言少的那半",
        lambda key: ctx.per[key].count >= middle,
        "按活跃者发言条数的中位数（%d 条）把人分两半，比人均字数" % middle,
    )


@register_item("cross.titleBehavior", layer="stats")
def _title_behavior(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """有头衔的人行为有没有不同。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    floor = max(5, sample_min(ctx))
    ctx.declare_floor(floor)
    hand(ctx, lambda key: _own_title_behavior(ctx, key), unit="", fmt=lambda v: "%+.1f%%" % (v * 100.0), min_n=floor)

    def _has_title(key: str) -> bool:
        sender = ctx.identity.get(key)
        return bool(sender and (sender.title or "").strip())

    return _group_compare(
        ctx,
        "有头衔",
        "没头衔",
        _has_title,
        "头衔来自消息里的 title 字段；只比发言够多的人",
    )


@register_item("cross.botHuman", layer="stats")
def _bot_human(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """机器人和人各占多少条。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    floor = max(5, sample_min(ctx))
    ctx.declare_floor(floor)
    hand(ctx, lambda key: _own_bot_human(ctx, key), unit="%", fmt=lambda v: "%.2f%%" % v, min_n=floor)

    #: 机器人已经被过滤出 kept，所以 `identity.senders[*].is_bot` 恒为 False；
    #: 真正的名单在 `FilterStats.bots` 里，由 `build_insights(bot_keys=...)` 带进来。
    bots: List[str] = [key for key in ctx.bot_keys if key]
    if not bots:
        return None
    #: 机器人的条数不在 `ctx.per` 里（它们没进 kept），要从 `FilterStats.bots` 的
    #: `message_count` 读；`ctx.total` 是 kept 的条数，所以人类 = 全部 - 机器人。
    bot_total = sum(int(getattr(item, "message_count", 0)) for item in ctx.bot_senders)
    human_total = ctx.total
    #: 分母必须是「机器人 + 人类」的全量。拿 `ctx.total` 当分母会算出
    #: 「机器人 3.9% / 人类 100.0%」这种两项加起来超过 100% 的读数。
    grand_total = bot_total + human_total
    left = {
        "label": "机器人",
        "value": bot_total,
        "display": "%d 条 · %.1f%%" % (bot_total, ratio(bot_total, grand_total) * 100.0),
        "people": len(bots),
    }
    right = {
        "label": "人类",
        "value": human_total,
        "display": "%d 条 · %.1f%%" % (human_total, ratio(human_total, grand_total) * 100.0),
        "people": len(ctx.per),
    }
    delta = "%d 个机器人发了 %.1f%% 的消息" % (len(bots), ratio(bot_total, grand_total) * 100.0)
    note = "机器人的判定见 meta.filter；这里按是否被标为机器人分两组"
    return compare_payload(left, right, unit="条", note=note, delta=delta)


@register_item("cross.deadAirBond", layer="stats")
def _dead_air_bond(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """熟人之间更不容易冷场吗。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    floor = max(5, sample_min(ctx))
    ctx.declare_floor(floor)
    hand(ctx, lambda key: _own_dead_air_bond(ctx, key), unit="%", fmt=lambda v: "%.1f%%" % (v * 100.0), min_n=floor)

    if ctx.n < 3:
        return None
    dead: Counter = Counter()
    chance: Counter = Counter()
    for index in range(ctx.n - 1):
        key = ctx.keys[index]
        if not key:
            continue
        chance[key] += 1
        following = ctx.ts[index + 1] - ctx.ts[index]
        if following > ctx.param('threshold.cross.dead_air_seconds') * 1000:
            dead[key] += 1
    floor = max(5, sample_min(ctx))
    ctx.declare_floor(floor)
    scored = {
        key: ratio(dead.get(key, 0), value)
        for key, value in chance.items()
        if value >= floor
    }
    if len(scored) < 4:
        return None
    ranked = sorted(scored.items(), key=lambda kv: (-kv[1], ctx.sort_key(kv[0])))
    size = max(1, len(ranked) // 4)
    left_keys = [key for key, _value in ranked[:size]]
    right_keys = [key for key, _value in ranked[-size:]]

    def _side(keys: List[str], label: str) -> Dict[str, Any]:
        total = sum(chance[key] for key in keys)
        hits = sum(dead.get(key, 0) for key in keys)
        return {
            "label": label,
            "value": round(ratio(hits, total) * 100.0, 1),
            "display": "冷场率 %.1f%%（%d 次机会）" % (ratio(hits, total) * 100.0, total),
            "people": len(keys),
        }

    left = _side(left_keys, "最容易冷场的四分之一")
    right = _side(right_keys, "最不容易冷场的四分之一")
    delta = "%.1f%% vs %.1f%%" % (left["value"], right["value"])
    note = "冷场 = 发言后 %d 分钟内没有别人接话；按个人冷场率取首尾各四分之一" % (ctx.param('threshold.cross.dead_air_seconds') // 60)
    return compare_payload(left, right, unit="%", note=note, delta=delta)


@register_item("cross.timeCrowd", layer="stats")
def _time_crowd(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """哪类人集中在哪个时段说话。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_time_crowd(ctx, key), unit="条")

    buckets: Counter = Counter()
    people: Dict[str, set] = defaultdict(set)
    for index, hour in enumerate(ctx.hours):
        label = _hour_bucket(hour)
        buckets[label] += 1
        key = ctx.keys[index]
        if key:
            people[label].add(key)
    if not buckets:
        return None
    total = sum(buckets.values())
    bins = [
        {
            "label": label,
            "value": value,
            "display": "%d 条 · %d 人 · %.1f%%" % (value, len(people.get(label) or ()), ratio(value, total) * 100.0),
        }
        for label, value in ((label, buckets.get(label, 0)) for label, _left, _right in HOUR_BUCKETS)
    ]
    note = "按七个时段分桶，看条数与人数的分布"
    return dist_payload(bins, unit="条", note=note)


def _hour_metric(ctx: InsightContext, metric) -> Optional[Dict[str, Any]]:
    """按小时算某种「每条消息里的量」，做成分布。"""

    totals: Counter = Counter()
    counts: Counter = Counter()
    for index, hour in enumerate(ctx.hours):
        label = _hour_bucket(hour)
        totals[label] += metric(index)
        counts[label] += 1
    if not counts:
        return None
    bins = [
        {
            "label": label,
            "value": round(ratio(totals.get(label, 0), counts.get(label, 0)), 3),
            "display": "%.2f / 条（%d 条）" % (ratio(totals.get(label, 0), counts.get(label, 0)), counts.get(label, 0)),
        }
        for label, _left, _right in HOUR_BUCKETS
    ]
    return bins


@register_item("cross.emojiHour", layer="stats")
def _emoji_hour(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """表情用量和时段的关系。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    floor = max(5, sample_min(ctx))
    ctx.declare_floor(floor)
    hand(ctx, lambda key: _own_emoji_hour(ctx, key), unit="个/条", fmt=lambda v: "%.2f 个/条" % v, min_n=floor)

    bins = _hour_metric(
        ctx,
        lambda index: ctx.messages[index].face_count
        + ctx.messages[index].market_face_count
        + ctx.messages[index].sticker_count,
    )
    if not bins:
        return None
    note = "每条消息里平均带几个表情（QQ 表情 + 商城表情 + 贴纸）"
    return dist_payload(bins, unit="个/条", note=note)


@register_item("cross.imageHour", layer="stats")
def _image_hour(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """发图和时段的关系。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    floor = max(5, sample_min(ctx))
    ctx.declare_floor(floor)
    hand(ctx, lambda key: _own_image_hour(ctx, key), unit="张/条", fmt=lambda v: "%.2f 张/条" % v, min_n=floor)

    bins = _hour_metric(ctx, lambda index: ctx.messages[index].image_count)
    if not bins:
        return None
    note = "每条消息里平均带几张图"
    return dist_payload(bins, unit="张/条", note=note)


@register_item("cross.repeatNet", layer="stats")
def _repeat_net(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """复读网络里的圈子。"""

    events = repeat_events(ctx)
    if not events:
        return None
    edges: Counter = Counter()
    node_counts: Counter = Counter()
    for event in events:
        # Display names are not graph identities: two participants may share a
        # nickname, and privacy needs an unambiguous stable reference.
        participants = getattr(event, "participant_keys", ())
        keys: List[str] = []
        for item in participants:
            key = item if isinstance(item, str) else getattr(item, "key", "")
            if key and key not in keys:
                keys.append(key)
        if len(keys) < 2:
            continue
        for key in keys:
            node_counts[key] += 1
        for left_index in range(len(keys)):
            for right_index in range(left_index + 1, len(keys)):
                left = keys[left_index]
                right = keys[right_index]
                edges[(left, right) if left < right else (right, left)] += 1
    if not edges:
        return None
    nodes = [
        {"id": key, "label": ctx.name_of(key), "value": value}
        for key, value in sorted(node_counts.items(), key=lambda kv: (-kv[1], ctx.sort_key(kv[0])))
    ]
    keep = {node["id"] for node in nodes}
    edge_rows = [
        {"source": left, "target": right, "value": value}
        for (left, right), value in sorted(edges.items(), key=lambda kv: -kv[1])
        if left in keep and right in keep
    ]
    note = "同一次复读里出现过的人两两计一条边；节点取参与次数最多的 20 人"
    return graph_payload(nodes, edge_rows, note=note)


@register_item("cross.typeHour", layer="stats")
def _type_hour(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """各时段偏爱哪种消息类型。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    floor = max(5, sample_min(ctx))
    ctx.declare_floor(floor)
    hand(ctx, lambda key: _own_type_hour(ctx, key), unit="%", fmt=lambda v: "%.1f%%" % v, min_n=floor)

    table: Dict[str, Counter] = defaultdict(Counter)
    for index, hour in enumerate(ctx.hours):
        kind = ctx.messages[index].kind
        name = kind.value if hasattr(kind, "value") else str(kind)
        table[_hour_bucket(hour)][name] += 1
    if not table:
        return None
    bins: List[Dict[str, Any]] = []
    for label, _left, _right in HOUR_BUCKETS:
        counts = table.get(label) or Counter()
        total = sum(counts.values()) or 1
        top_name, top_value = counts.most_common(1)[0] if counts else ("", 0)
        bins.append(
            {
                "label": label,
                "value": round(top_value / total * 100.0, 1),
                "display": "%s 占 %.1f%%（%d 条）" % (top_name, top_value / total * 100.0, total),
                "top": top_name,
                "share": round(top_value / total * 100.0, 1),
            }
        )
    note = "每个时段里占比最高的消息类型（value 是它的占比）"
    return dist_payload(bins, unit="%", note=note)


# ------------------------------------------------------------------ 个人台账
#: 以下 ``_own_*`` 都是「把这一个项换成他自己」的投影，返回 ``(值, 标签, 附加)``。
#: 口径见 spec §4.4：compare 类项的个人版 = 「他自己的那个量」，全群基线留在
#: 群级 payload 里，不进每人格（2000 份重复字符串会把切片吹爆）。


def _own_card_crowd(ctx: InsightContext, key: str) -> Optional[Tuple[int, str, Dict[str, Any]]]:
    """个人版 卡片×人群：他自己发过多少条卡片。"""

    value = 0
    for msg in own_messages(ctx, key):
        if msg.card_title or msg.card_url:
            value += 1
    if not value:
        return None
    return value, "发过 %d 条卡片" % value, {"total": ctx.count_of(key)}


def _own_reply_bond(ctx: InsightContext, key: str) -> Optional[Tuple[int, str, Dict[str, Any]]]:
    """个人版 回复×关系强度：他自己回复别人的次数。"""

    value = 0
    for msg in own_messages(ctx, key):
        if msg.reply_to is not None and msg.reply_to.message_id:
            value += 1
    if not value:
        return None
    return value, "回别人 %d 次" % value, {"total": ctx.count_of(key)}


def _average_chars(ctx: InsightContext, key: str) -> float:
    """这个人平均每条说多少字。"""

    count = ctx.count_of(key)
    if not count:
        return 0.0
    return ratio(ctx.per[key].chars, count)


def _own_length_crowd(ctx: InsightContext, key: str) -> Optional[Tuple[float, str, Dict[str, Any]]]:
    """个人版 长度×人群：他平均每条多少字。"""

    count = ctx.count_of(key)
    if not count:
        return None
    value = _average_chars(ctx, key)
    return round(value, 3), "平均 %.1f 字/条" % value, {"messages": count}


def _own_title_behavior(ctx: InsightContext, key: str) -> Optional[Tuple[float, str, Dict[str, Any]]]:
    """个人版 头衔×行为：他的平均字数比全群平均高/低多少。

    这一项问的是「头衔会不会改行为」，个人格给的是**他自己相对全群的位置**：
    有头衔的人偏向正、没头衔的人偏向零，读起来和群级结论同向。
    """

    count = ctx.count_of(key)
    if not count:
        return None
    baseline = ctx._cache.get("cross.titleBehavior.baseline")
    if baseline is None:
        baseline = 0.0
        for other in ctx.per:
            other_count = ctx.count_of(other)
            if other_count:
                baseline += _average_chars(ctx, other)
        baseline = ratio(baseline, len(ctx.per))
        ctx._cache["cross.titleBehavior.baseline"] = baseline
    value = ratio(_average_chars(ctx, key) - baseline, baseline) if baseline else 0.0
    return (
        round(value, 4),
        "平均 %.1f 字（全群 %.1f）" % (_average_chars(ctx, key), baseline),
        {"messages": count},
    )


def _own_bot_human(ctx: InsightContext, key: str) -> Optional[Tuple[float, str, Dict[str, Any]]]:
    """个人版 机器人×人类：他一个人占了人类发言的百分之几。"""

    count = ctx.count_of(key)
    if not count:
        return None
    value = ratio(count, ctx.total) * 100.0
    return round(value, 3), "占人类发言 %.2f%%" % value, {"messages": count}


def _own_dead_air_bond(ctx: InsightContext, key: str) -> Optional[Tuple[float, str, Dict[str, Any]]]:
    """个人版 冷场×关系：他自己发言后冷场的比例。"""

    chance = 0
    dead = 0
    for index in own_indices(ctx, key):
        if index + 1 >= ctx.n:
            continue
        chance += 1
        if ctx.ts[index + 1] - ctx.ts[index] > ctx.param('threshold.cross.dead_air_seconds') * 1000:
            dead += 1
    if not chance:
        return None
    value = ratio(dead, chance) * 100.0
    return round(value, 3), "冷场 %d/%d 次" % (dead, chance), {"chance": chance}


def _top_bucket(sums: Dict[str, float], counts: Dict[str, int]) -> Tuple[str, float, int]:
    """七个时段里取「比值最大」的那一段（并列按 HOUR_BUCKETS 顺序取靠前的）。"""

    best_label = ""
    best_value = -1.0
    best_count = 0
    for label, _left, _right in HOUR_BUCKETS:
        total = counts.get(label, 0)
        if not total:
            continue
        value = sums.get(label, 0.0) / total
        if value > best_value:
            best_label, best_value, best_count = label, value, total
    return best_label, max(best_value, 0.0), best_count


def _own_time_crowd(ctx: InsightContext, key: str) -> Optional[Tuple[int, str, Dict[str, Any]]]:
    """个人版 时段×人群：他自己最常出没的那个时段。"""

    buckets: Counter = Counter(_hour_bucket(ctx.hours[index]) for index in own_indices(ctx, key))
    if not buckets:
        return None
    label = ""
    value = 0
    for name, _left, _right in HOUR_BUCKETS:
        if buckets.get(name, 0) > value:
            label, value = name, buckets[name]
    return int(value), label, {"bucket": label, "total": sum(buckets.values())}


def _own_emoji_hour(ctx: InsightContext, key: str) -> Optional[Tuple[float, str, Dict[str, Any]]]:
    """个人版 表情×时段：他自己哪个时段每条消息带的表情最多。"""

    sums: Dict[str, float] = defaultdict(float)
    counts: Dict[str, int] = defaultdict(int)
    for index in own_indices(ctx, key):
        msg = ctx.messages[index]
        amount = msg.face_count + msg.market_face_count + msg.sticker_count
        label = _hour_bucket(ctx.hours[index])
        sums[label] += amount
        counts[label] += 1
    if not counts:
        return None
    label, value, total = _top_bucket(sums, counts)
    return round(value, 3), "%s · %.2f 个/条" % (label, value), {"bucket": label, "messages": total}


def _own_image_hour(ctx: InsightContext, key: str) -> Optional[Tuple[float, str, Dict[str, Any]]]:
    """个人版 图片×时段：他自己哪个时段每条消息带的图最多。"""

    sums: Dict[str, float] = defaultdict(float)
    counts: Dict[str, int] = defaultdict(int)
    for index in own_indices(ctx, key):
        msg = ctx.messages[index]
        label = _hour_bucket(ctx.hours[index])
        sums[label] += msg.image_count
        counts[label] += 1
    if not counts:
        return None
    label, value, total = _top_bucket(sums, counts)
    return round(value, 3), "%s · %.2f 张/条" % (label, value), {"bucket": label, "messages": total}


def _own_type_hour(ctx: InsightContext, key: str) -> Optional[Tuple[float, str, Dict[str, Any]]]:
    """个人版 类型×时段：他自己最偏科的那个时段里，主类型占多少。"""

    table: Dict[str, Counter] = defaultdict(Counter)
    for index in own_indices(ctx, key):
        kind = ctx.messages[index].kind
        name = kind.value if hasattr(kind, "value") else str(kind)
        table[_hour_bucket(ctx.hours[index])][name] += 1
    if not table:
        return None
    label = ""
    share = -1.0
    top = ""
    total = 0
    for name, _left, _right in HOUR_BUCKETS:
        counts = table.get(name)
        if not counts:
            continue
        current_total = sum(counts.values())
        current_top, current_value = counts.most_common(1)[0]
        current_share = current_value / current_total * 100.0
        if current_share > share:
            label, share, top, total = name, current_share, current_top, current_total
    if share < 0:
        return None
    return (
        round(share, 3),
        "%s · %s 占 %.1f%%" % (label, top, share),
        {"bucket": label, "top": top, "messages": total},
    )
