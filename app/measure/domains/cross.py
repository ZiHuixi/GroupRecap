# -*- coding: utf-8 -*-
"""P 跨维度（11 项）。"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

from ..context import (
    InsightContext,
    median,
    ratio,
    register_item,
    repeat_events,
    sample_min,
)
from ..projection import own_indices, own_messages
from ..people import write_projection
from ...declare.analysis import fingerprint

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


def _group_compare(ctx, out, title_left, title_right, splitter, note, *, chars_primary=False):
    groups = ([key for key in _active_keys(ctx) if splitter(key)], [key for key in _active_keys(ctx) if not splitter(key)])
    if not all(groups):
        return
    for side, keys, label in zip(("left", "right"), groups, (title_left, title_right)):
        total = sum(ctx.count_of(key) for key in keys)
        chars = sum(ctx.per[key].chars for key in keys)
        people = len(keys)
        average_chars = round(chars/total, 1) if total else 0
        out.group("main", side, v=average_chars if chars_primary else total,
                  x={"label": label, "people": people, "messages": total, "average": round(total/people, 1),
                     "charsPerMessage": average_chars, "members": sorted(keys)})
    out.facts("main", note=note, sampleFloor=max(5, sample_min(ctx)))


@register_item('cross.cardCrowd')
def _card_crowd(ctx, out):
    write_projection(ctx, out, lambda key: _own_card_crowd(ctx, key), unit="条")
    counts = Counter(ctx.keys[index] for index, message in enumerate(ctx.messages) if ctx.keys[index] and (message.card_title or message.card_url))
    for pid, count in counts.items():
        out.group("main", fingerprint([pid]), v=count, x={"from": pid, "share": round(count/ctx.count_of(pid)*100, 1)})
    if counts:
        out.facts("main", note="卡片消息最多的人；share 是他自己发言里卡片占的比例")


@register_item('cross.replyBond')
def _reply_bond(ctx, out):
    write_projection(ctx, out, lambda key: _own_reply_bond(ctx, key), unit="次")
    latencies = defaultdict(list)
    for index, message in enumerate(ctx.messages):
        reply = message.reply_to
        ref = ctx.msg_by_id.get(reply.message_id) if reply and reply.message_id else None
        if ref is None or ref >= index or not ctx.keys[index] or not ctx.keys[ref] or ctx.keys[index] == ctx.keys[ref]:
            continue
        gap = (ctx.ts[index]-ctx.ts[ref])/1000
        if 0 < gap <= 86_400:
            latencies[ctx.keys[index], ctx.keys[ref]].append(gap)
    pairs = []
    for (source, target), samples in latencies.items():
        strength = ctx.pair_edges.get((source, target), 0)+ctx.pair_edges.get((target, source), 0)
        pairs.append({"from": source, "to": target, "medianSeconds": round(median(samples), 1),
                      "strength": strength, "count": len(samples), "samplesSeconds": samples, "eligible": len(samples) >= 3})
    qualified = [pair for pair in pairs if pair["eligible"]]
    if len(qualified) >= 4:
        for side, strong, label in (("left", True, "互动 ≥20 次"), ("right", False, "互动 <20 次")):
            selected = [pair for pair in qualified if (pair["strength"] >= 20) == strong]
            extra = {"label": label, "people": len(selected)}
            if selected:
                out.group("main", side, v=round(median([pair["medianSeconds"] for pair in selected]), 1), n=len(selected), x=extra)
            else:
                out.group("main", side, n=0, state="not_applicable", reasonCode="empty_relation_group", x=extra)
    out.facts("main", note="每对至少 3 个回复样本；互动 ≥20 次算强关系；分组中位数使用全部合格关系，展示条数不改变统计。至少 4 对关系才展示对比。", pairs=pairs)


@register_item('cross.lengthCrowd')
def _length_crowd(ctx, out):
    floor = max(5, sample_min(ctx))
    write_projection(ctx, out, lambda key: _own_length_crowd(ctx, key), unit="字", min_n=floor)
    active = _active_keys(ctx)
    if len(active) < 4:
        return
    counts = sorted((ctx.per[key].count for key in active), reverse=True)
    middle = counts[len(counts)//2]
    _group_compare(ctx, out, "发言多的那半", "发言少的那半", lambda key: ctx.per[key].count >= middle,
                   "按活跃者发言条数中位数（%d 条）分组，比较各组平均每条字数；同条数的人留在同组" % middle, chars_primary=True)


@register_item('cross.titleBehavior')
def _title_behavior(ctx, out):
    floor = max(5, sample_min(ctx))
    write_projection(ctx, out, lambda key: _own_title_behavior(ctx, key), min_n=floor)
    _group_compare(ctx, out, "有头衔", "没头衔", lambda key: bool(ctx.identity.get(key) and (ctx.identity.get(key).title or "").strip()),
                   "头衔来自消息里的 title 字段；只比发言够多的人")


@register_item('cross.botHuman')
def _bot_human(ctx, out):
    population = ctx.bot_population or {"counts": {}, "botKeys": []}
    bots, counts = set(population["botKeys"]), population["counts"]
    bot_count = sum(count for key, count in counts.items() if key in bots)
    human_count = sum(count for key, count in counts.items() if key not in bots)
    floor = max(5, sample_min(ctx))
    for pid in sorted(out.roster):
        count = ctx.count_of(pid)
        if pid in bots:
            out.person("personal", pid, n=count, state="not_applicable", reasonCode="bot_account")
        elif count < floor:
            out.person("personal", pid, n=count, minN=floor, state="insufficient")
        elif human_count:
            out.person("personal", pid, v=round(count/human_count*100, 3), n=count, minN=floor,
                       x={"messages": count, "humanMessages": human_count})
        else:
            out.person("personal", pid, n=count, state="not_applicable", reasonCode="empty_human_population")
    total = bot_count+human_count
    if not total:
        return
    for side, value, label, people in (("left", bot_count, "机器人", len(bots)),
                                       ("right", human_count, "人类", sum(key not in bots for key in counts))):
        out.group("main", side, v=value, x={"label": label, "people": people, "share": value/total})
    out.facts("main", note="按同一时间、成员和消息类型筛选统计；此诊断对比暂保留被识别的机器人，两个群体互不重叠。", totalMessages=total)


@register_item('cross.deadAirBond')
def _dead_air_bond(ctx, out):
    floor = max(5, sample_min(ctx))
    write_projection(ctx, out, lambda key: _own_dead_air_bond(ctx, key), unit="%", min_n=floor)
    dead, chance = Counter(), Counter()
    for index in range(ctx.n-1):
        key = ctx.keys[index]
        if key:
            chance[key] += 1
            if ctx.ts[index+1]-ctx.ts[index] > ctx.param("threshold.cross.dead_air_seconds")*1000:
                dead[key] += 1
    scored = {key: dead[key]/count for key, count in chance.items() if count >= floor}
    if len(scored) < 4:
        return
    ranked = sorted(scored, key=lambda key: (-scored[key], ctx.sort_key(key)))
    size = max(1, len(ranked)//4)
    for side, keys, label in (("left", ranked[:size], "最容易冷场的四分之一"), ("right", ranked[-size:], "最不容易冷场的四分之一")):
        total = sum(chance[key] for key in keys)
        hits = sum(dead[key] for key in keys)
        out.group("main", side, v=round(hits/total*100, 1), n=total,
                  x={"label": label, "people": len(keys), "chances": total, "cold": hits, "members": sorted(keys)})
    out.facts("main", note="实验项：相邻两条消息间隔超过 %d 分钟算冷场；按个人比例取首尾各四分之一，不推断关系强弱。" % (ctx.param("threshold.cross.dead_air_seconds")//60),
              observations=[{"pid": key, "chances": chance[key], "cold": dead[key]} for key in sorted(scored)])


@register_item('cross.timeCrowd')
def _time_crowd(ctx, out):
    write_projection(ctx, out, lambda key: _own_time_crowd(ctx, key), unit="条")
    buckets, people = Counter(), defaultdict(set)
    for index, hour in enumerate(ctx.hours):
        label = _hour_bucket(hour)
        buckets[label] += 1
        if ctx.keys[index]:
            people[label].add(ctx.keys[index])
    if not buckets:
        return
    for label, _left, _right in HOUR_BUCKETS:
        out.group("main", label, v=buckets[label], x={"people": len(people[label]), "members": sorted(people[label])})
    out.facts("main", note="按七个时段分桶，看条数与人数的分布")


def _hour_metric(ctx, out, metric):
    totals, counts = Counter(), Counter()
    for index, hour in enumerate(ctx.hours):
        label = _hour_bucket(hour)
        totals[label] += metric(index)
        counts[label] += 1
    if not counts:
        return
    for label, _left, _right in HOUR_BUCKETS:
        extra = {"messages": counts[label], "amount": totals[label]}
        if counts[label]:
            out.group("main", label, v=round(totals[label]/counts[label], 3), n=counts[label], x=extra)
        else:
            out.group("main", label, n=0, state="not_applicable", x=extra)


@register_item('cross.emojiHour')
def _emoji_hour(ctx, out):
    floor = max(5, sample_min(ctx))
    write_projection(ctx, out, lambda key: _own_emoji_hour(ctx, key), unit="个/条", min_n=floor)
    _hour_metric(ctx, out, lambda index: ctx.messages[index].face_count+ctx.messages[index].market_face_count+ctx.messages[index].sticker_count)
    out.facts("main", note="每条消息里平均带几个 QQ 表情、商城表情和贴纸；本实验项不含 Unicode 表情")


@register_item('cross.imageHour')
def _image_hour(ctx, out):
    floor = max(5, sample_min(ctx))
    write_projection(ctx, out, lambda key: _own_image_hour(ctx, key), unit="张/条", min_n=floor)
    _hour_metric(ctx, out, lambda index: ctx.messages[index].image_count)
    out.facts("main", note="每条消息里平均带几张图")


@register_item('cross.repeatNet')
def _repeat_net(ctx, out):
    edges, counts = Counter(), Counter()
    for event in repeat_events(ctx):
        participants = sorted({key for key in getattr(event, "participant_keys", ()) if key in out.roster})
        if len(participants) < 2:
            continue
        counts.update(participants)
        for left in range(len(participants)):
            for right in range(left+1, len(participants)):
                edges[participants[left], participants[right]] += 1
    if not edges:
        return
    for key, count in counts.items():
        out.group("main", key, v=count)
    for (left, right), count in edges.items():
        out.edge("main", fingerprint([left, right]), left, right, v=count)
    out.facts("main", note="同一次复读里出现过的人两两计一条边；保留全部参与者")


@register_item('cross.typeHour')
def _type_hour(ctx, out):
    floor = max(5, sample_min(ctx))
    write_projection(ctx, out, lambda key: _own_type_hour(ctx, key), unit="%", min_n=floor)
    table = defaultdict(Counter)
    for index, hour in enumerate(ctx.hours):
        kind = ctx.messages[index].kind
        table[_hour_bucket(hour)][kind.value if hasattr(kind, "value") else str(kind)] += 1
    if not table:
        return
    for label, _left, _right in HOUR_BUCKETS:
        counts = table[label]
        total = sum(counts.values())
        top, value = counts.most_common(1)[0] if counts else ("", 0)
        extra = {"top": top, "messages": total, "counts": [{"kind": kind, "count": count} for kind, count in sorted(counts.items())]}
        if total:
            out.group("main", label, v=round(value/total*100, 1), n=total, x=extra)
        else:
            out.group("main", label, n=0, state="not_applicable", x=extra)
    out.facts("main", note="每个时段里占比最高的消息类型；保留所有类型的完整计数")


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
