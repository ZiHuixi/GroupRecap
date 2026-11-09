# -*- coding: utf-8 -*-
"""B 消息行为（10 项）。"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

from ..context import (
    InsightContext,
    cloud_payload,
    dist_payload,
    fmt_num,
    hour_text,
    median,
    pct,
    punct_count,
    rank_payload,
    rank_rows,
    ratio,
    record_payload,
    register_item,
    sample_min,
)

from ..projection import hand, own_indices

#: 「长文」的门槛（§1.12 msg.longPost）。
LONG_POST_CHARS = 200
#: 「极短」的门槛。
SHORT_MAX_CHARS = 2
#: 冷场判定窗口（秒）。
DEAD_AIR_SECONDS = 1800
#: 刷屏段：单人连续 ≥5 条且相邻 ≤30 秒。
FLOOD_MIN_RUN = 5
FLOOD_MAX_GAP_SECONDS = 30


@register_item("msg.latency", layer="stats", attach=True)
def _latency(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """个人回复时延：被回复消息到回复消息之间隔了多少秒（按被回复者聚合取中位）。"""

    samples: Dict[str, List[float]] = defaultdict(list)
    for index, msg in enumerate(ctx.messages):
        reply = msg.reply_to
        if reply is None:
            continue
        target_index = None
        if reply.message_id:
            target_index = ctx.msg_by_id.get(reply.message_id)
        if target_index is None or target_index >= index:
            continue
        gap = ctx.ts[index] - ctx.ts[target_index]
        if gap < 0 or gap > 24 * 3600 * 1000:
            continue
        key = ctx.keys[target_index]
        if key:
            samples[key].append(gap / 1000.0)
    floor = max(5, sample_min(ctx))
    ctx.declare_floor(floor)
    scored: Dict[str, Any] = {}
    counts: Dict[str, int] = {}
    for key, values in samples.items():
        if len(values) < floor:
            continue
        scored[key] = round(median(values), 1)
        counts[key] = len(values)
    #: 台账先交 —— 榜单可能一个人都没有（没人被回复过），个人页仍要写「数据不足」。
    ctx.offer(
        scored,
        unit="秒",
        fmt=lambda value: "%.0f 秒" % value,
        min_n=floor,
        n_of=lambda key: counts.get(key, 0),
    )
    if not scored:
        return None
    ordered = sorted(scored.items(), key=lambda kv: (kv[1], ctx.sort_key(kv[0])))
    rows = []
    for index, (key, value) in enumerate(ordered):
        rows.append(
            {
                "rank": index + 1,
                "key": key,
                "name": ctx.name_of(key),
                "uin": ctx.uin_of(key),
                "value": value,
                "display": "%.0f 秒" % value,
                "count": counts[key],
            }
        )
    fastest = rows[0]["display"] if rows else ""
    return rank_payload(
        rows,
        unit="秒",
        note="按被回复者的回复时延中位数排序（越快越靠前）；只算 24 小时以内的回复，样本至少 %d 次；最快 %s"
        % (floor, fastest),
        total=len(rows),
    )


@register_item("msg.deadAir", layer="stats", attach=True)
def _dead_air(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """冷场制造者：发言后 30 分钟内没人接话的比例。"""

    n = ctx.n
    if n < 2:
        return None
    cold: Counter = Counter()
    chances: Counter = Counter()
    #: 逐条往后找「下一个别人发的消息」。用 index 推进而不是二分：消息本来就是
    #: 时间序，一次前向扫描就够了；8 万条实测 <10ms。
    next_other: List[int] = [-1] * n
    #: 反向扫描 + 「最近两个不同的人」：要找的是「i 之后第一个别人」，维护
    #: 全局最小与次小 index 就够了（同一个人连发 24 条也只有 1 次查表）。
    #: 直接写内层 for 也行，但群聊里最长连发 24 条、平均 1 次就命中，差别在
    #: 毫秒级；这里选 O(n) 的写法是为了 2000 人群也不退化。
    best_index = -1
    best_key = ""
    second_index = -1
    second_key = ""
    for index in range(n - 1, -1, -1):
        key = ctx.keys[index]
        if best_index >= 0 and best_key != key:
            next_other[index] = best_index
        else:
            next_other[index] = second_index
        if best_index < 0:
            best_index, best_key = index, key
        elif key != best_key:
            second_index, second_key = best_index, best_key
            best_index, best_key = index, key
    for index in range(n - 1):
        key = ctx.keys[index]
        if not key:
            continue
        chances[key] += 1
        target = next_other[index]
        if target < 0:
            cold[key] += 1
            continue
        if ctx.ts[target] - ctx.ts[index] > ctx.param('threshold.msg.dead_air_seconds') * 1000:
            cold[key] += 1
    floor = sample_min(ctx)
    ctx.declare_floor(floor)
    scored: Dict[str, Any] = {}
    for key, total in chances.items():
        if ctx.count_of(key) < floor or total <= 0:
            continue
        scored[key] = ratio(cold.get(key, 0), total)
    rows = rank_rows(ctx, scored, unit="", fmt=pct, top=30, min_n=floor)
    if not rows:
        return None
    overall = ratio(sum(cold.values()), sum(chances.values()))
    return rank_payload(
        rows,
        unit="",
        note="发言后 %d 分钟内没有别人说话算一次冷场；全群 %.1f%%" % (ctx.param('threshold.msg.dead_air_seconds') // 60, overall * 100.0),
        total=len(rows),
    )


@register_item("msg.flood", layer="stats", attach=True)
def _flood(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """刷屏段：单人连续 ≥5 条且相邻 ≤30 秒。"""

    segments: Counter = Counter()
    longest: Counter = Counter()
    run_key = ""
    run_len = 0
    run_start = 0
    prev_ts = 0
    for index in range(ctx.n):
        key = ctx.keys[index]
        timestamp = ctx.ts[index]
        if key and key == run_key and timestamp - prev_ts <= ctx.param('threshold.msg.flood_max_gap_seconds') * 1000:
            run_len += 1
        else:
            if run_key and run_len >= ctx.param('threshold.msg.flood_min_run'):
                segments[run_key] += 1
                if run_len > longest[run_key]:
                    longest[run_key] = run_len
            run_key = key
            run_len = 1
            run_start = index
        prev_ts = timestamp
    if run_key and run_len >= ctx.param('threshold.msg.flood_min_run'):
        segments[run_key] += 1
        if run_len > longest[run_key]:
            longest[run_key] = run_len
    ctx.offer(
        segments,
        unit="段",
        extra_of=lambda key: {"longest": longest[key]},
    )
    if not segments:
        return None
    ordered = sorted(segments.items(), key=lambda kv: (-kv[1], -longest[kv[0]], ctx.sort_key(kv[0])))
    rows = []
    for index, (key, value) in enumerate(ordered):
        rows.append(
            {
                "rank": index + 1,
                "key": key,
                "name": ctx.name_of(key),
                "uin": ctx.uin_of(key),
                "value": value,
                "display": "%d 段 · 最长 %d 连" % (value, longest[key]),
                "segments": value,
                "longest": longest[key],
            }
        )
    return rank_payload(
        rows,
        unit="段",
        note="单人连续 ≥%d 条且相邻 ≤%d 秒算一段" % (ctx.param('threshold.msg.flood_min_run'), ctx.param('threshold.msg.flood_max_gap_seconds')),
        total=sum(segments.values()),
    )


@register_item("msg.longPost", layer="stats", attach=True)
def _long_post(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """长文轰炸：清洗后 ≥200 字的条数排行，附全群最长一条。"""

    counts: Counter = Counter()
    longest_index = -1
    for index, msg in enumerate(ctx.messages):
        char_count = ctx.chars[index]
        if char_count < ctx.param('threshold.msg.long_post_chars'):
            continue
        key = ctx.keys[index]
        if key:
            counts[key] += 1
        if longest_index < 0 or char_count > ctx.chars[longest_index]:
            longest_index = index
    if not counts:
        return None
    rows = rank_rows(ctx, dict(counts), unit="条", top=30)
    record = None
    if longest_index >= 0:
        record = {
            "who": ctx.name_of(ctx.keys[longest_index]),
            "chars": ctx.chars[longest_index],
            "time": hour_text(ctx.ts[longest_index]),
            "text": ctx.messages[longest_index].text[:160],
        }
    payload = rank_payload(
        rows,
        unit="条",
        note="清洗后 ≥%d 字的条数；全群共 %d 条，最长 %d 字"
        % (ctx.param('threshold.msg.long_post_chars'), sum(counts.values()), ctx.chars[longest_index] if longest_index >= 0 else 0),
        total=sum(counts.values()),
    )
    if record:
        payload["record"] = record
    return payload


@register_item("msg.short", layer="stats", attach=True)
def _short(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """极短回复率：长度 ≤2 字的条数 ÷ 个人总条数。"""

    floor = sample_min(ctx)
    ctx.declare_floor(floor)
    #: 上下文已按条存了字符数（ctx.chars），按人累计即可，不必再扫正文。
    counters: Counter = Counter()
    totals: Counter = Counter()
    for index, char_count in enumerate(ctx.chars):
        key = ctx.keys[index]
        if not key:
            continue
        totals[key] += 1
        if char_count <= ctx.param('threshold.msg.short_max_chars'):
            counters[key] += 1
    scored: Dict[str, Any] = {}
    for key, total in totals.items():
        if total < floor:
            continue
        scored[key] = ratio(counters.get(key, 0), total)
    rows = rank_rows(ctx, scored, unit="", fmt=pct, top=30, min_n=floor)
    if not rows:
        return None
    overall = ratio(sum(counters.values()), sum(totals.values()))
    return rank_payload(
        rows,
        unit="",
        note="长度 ≤%d 字的条数占比；全群 %.1f%%" % (ctx.param('threshold.msg.short_max_chars'), overall * 100.0),
        total=len(rows),
    )


@register_item("msg.punct", layer="stats", attach=True)
def _punct(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """标点密度：每千字用几个标点（！？… 三类合计）。"""

    chars: Counter = Counter()
    puncts: Counter = Counter()
    for index, text in enumerate(ctx.texts or ()):
        key = ctx.keys[index]
        if not key:
            continue
        chars[key] += len(text)
        puncts[key] += punct_count(text)
    scored: Dict[str, Any] = {}
    for key, total in chars.items():
        if total < 500:
            continue
        scored[key] = round(ratio(puncts.get(key, 0), total) * 1000.0, 1)
    rows = rank_rows(ctx, scored, unit="", fmt=lambda v: "%.1f‰" % v, top=30)
    if not rows:
        return None
    overall = ratio(sum(puncts.values()), sum(chars.values())) * 1000.0
    return rank_payload(
        rows,
        unit="‰",
        note="每千字标点数（，。！？… 等中文标点合计）；只算发言 ≥500 字的人；全群 %.1f‰" % overall,
        total=len(rows),
    )


@register_item("msg.typing", layer="stats", attach=True)
def _typing(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """打字节奏：同一个人相邻两条消息的间隔中位数（<1 小时才计入）。"""

    gaps: Dict[str, List[float]] = defaultdict(list)
    last_index: Dict[str, int] = {}
    for index in range(ctx.n):
        key = ctx.keys[index]
        if not key:
            continue
        previous = last_index.get(key)
        if previous is not None:
            gap = ctx.ts[index] - ctx.ts[previous]
            if 0 <= gap <= 3600 * 1000:
                gaps[key].append(gap / 1000.0)
        last_index[key] = index
    floor = max(5, sample_min(ctx))
    ctx.declare_floor(floor)
    scored: Dict[str, Any] = {}
    counts: Dict[str, int] = {}
    for key, values in gaps.items():
        if len(values) < floor:
            continue
        scored[key] = round(median(values), 1)
        counts[key] = len(values)
    #: n 是「相邻间隔样本数」，不是发言条数 —— 一句长语音连发的人间隔很少。
    ctx.offer(
        scored,
        unit="秒",
        fmt=lambda value: "%.0f 秒" % value,
        min_n=floor,
        n_of=lambda key: counts.get(key, 0),
    )
    if not scored:
        return None
    ordered = sorted(scored.items(), key=lambda kv: (kv[1], ctx.sort_key(kv[0])))
    rows = []
    for index, (key, value) in enumerate(ordered):
        rows.append(
            {
                "rank": index + 1,
                "key": key,
                "name": ctx.name_of(key),
                "uin": ctx.uin_of(key),
                "value": value,
                "display": "%.0f 秒" % value,
                "count": counts[key],
            }
        )
    return rank_payload(
        rows,
        unit="秒",
        note="相邻两条消息的间隔中位数（<1 小时才计入，至少 %d 个间隔）；越小说明越「秒回」" % floor,
        total=len(rows),
    )


@register_item("msg.particle", layer="stats")
def _particle(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """句尾语气词：每句最后一个字落在 12 个语气词里的次数。"""

    from ..context import _PARTICLES

    counts: Counter = Counter()
    for text in ctx.texts or ():
        body = text.strip()
        if not body:
            continue
        tail = body[-1]
        if tail in _PARTICLES:
            counts[tail] += 1
    if not counts:
        return None
    rows = []
    for index, (word, value) in enumerate(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))):
        rows.append(
            {
                "rank": index + 1,
                "key": word,
                "label": word,
                "value": value,
                "display": "%s 次" % fmt_num(value),
            }
        )
    return cloud_payload(rows, note="句尾落在「%s」这 12 个字里的次数" % "".join(_PARTICLES))


@register_item("msg.lengthDist", layer="stats", attach=True)
def _length_dist(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """长度分布：每人消息长度直方图（10 字一桶）与全群 CDF 的 KS 距离。"""

    bucket_count = 12
    group: List[int] = [0] * bucket_count
    per: Dict[str, List[int]] = {}
    for index, char_count in enumerate(ctx.chars):
        slot = min(bucket_count - 1, char_count // 10)
        group[slot] += 1
        key = ctx.keys[index]
        if not key:
            continue
        histogram = per.get(key)
        if histogram is None:
            histogram = per[key] = [0] * bucket_count
        histogram[slot] += 1
    total = sum(group)
    if total <= 0:
        return None
    group_cdf = _cdf(group)
    floor = sample_min(ctx)
    ctx.declare_floor(floor)
    scored: Dict[str, Any] = {}
    for key, histogram in per.items():
        if sum(histogram) < floor:
            continue
        cdf = _cdf(histogram)
        scored[key] = round(max(abs(a - b) for a, b in zip(cdf, group_cdf)), 4)
    rows = rank_rows(ctx, scored, unit="", fmt=lambda v: "KS %.3f" % v, top=30, min_n=floor)
    if not rows:
        return None
    bins = [
        {
            "label": "%d–%d 字" % (pos * 10, pos * 10 + 9) if pos < bucket_count - 1 else "110 字以上",
            "value": value,
            "display": fmt_num(value),
        }
        for pos, value in enumerate(group)
    ]
    payload = rank_payload(rows, unit="", note="KS 距离越大说明这个人的长度分布越不像全群", total=len(rows))
    payload["groupBins"] = bins
    return payload


def _cdf(histogram: List[int]) -> List[float]:
    total = sum(histogram) or 1
    acc = 0.0
    out: List[float] = []
    for value in histogram:
        acc += value / total
        out.append(acc)
    return out


@register_item("msg.lengthHour", layer="stats")
def _length_hour(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """长度×时段：把一天分成 6 段，看各段的字数中位数。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_length_hour(ctx, key), unit="字", fmt=lambda value: "%.1f 字" % value)

    edges = (0, 6, 10, 13, 18, 23)
    labels = ("0–5 点", "6–9 点", "10–12 点", "13–17 点", "18–22 点", "23 点")
    buckets: List[List[float]] = [[] for _ in edges]
    for index, char_count in enumerate(ctx.chars):
        hour = ctx.hours[index]
        slot = 0
        for pos in range(len(edges) - 1, -1, -1):
            if hour >= edges[pos]:
                slot = pos
                break
        buckets[slot].append(float(char_count))
    points = []
    for label, values in zip(labels, buckets):
        if not values:
            continue
        value = median(values)
        points.append({"x": label, "value": round(value, 1), "display": "%.1f 字" % value})
    if len(points) < 2:
        return None
    values = [point["value"] for point in points]
    spread = max(values) - min(values)
    return dist_payload(
        points,
        unit="字",
        note="各时段消息字数中位数（极差 %.1f 字；差异很小就说明「写多长」与几点写无关）" % spread,
    )


@register_item("msg.count", layer="stats", attach=True)
def _count(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """谁发得最多。"""

    scored = {key: float(bucket.count) for key, bucket in ctx.per.items()}
    rows = rank_rows(ctx, scored, unit="条", top=30)
    if not rows:
        return None
    return rank_payload(
        rows,
        unit="条",
        note="全群 %d 条；人均 %.1f 条" % (ctx.total, ratio(ctx.total, max(len(ctx.per), 1))),
        total=len(rows),
    )


@register_item("msg.chars", layer="stats", attach=True)
def _chars(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """谁打的总字数最多。"""

    scored = {key: float(bucket.chars) for key, bucket in ctx.per.items()}
    rows = rank_rows(ctx, scored, unit="字", top=30)
    if not rows:
        return None
    return rank_payload(
        rows,
        unit="字",
        note="全群 %d 字" % sum(ctx.chars),
        total=len(rows),
    )


@register_item("msg.avgChars", layer="stats", attach=True)
def _avg_chars(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """谁一条平均最长。"""

    floor = sample_min(ctx)
    ctx.declare_floor(floor)
    scored: Dict[str, Any] = {}
    for key, bucket in ctx.per.items():
        if bucket.count < floor:
            continue
        scored[key] = ratio(bucket.chars, bucket.count)
    rows = rank_rows(ctx, scored, unit="字/条", fmt=lambda v: "%.1f 字/条" % v, top=30, min_n=floor)
    if not rows:
        return None
    return rank_payload(
        rows,
        unit="字/条",
        note="发言少于 %d 条的人不判定（否则 1 条 200 字会霸榜）" % floor,
        total=len(rows),
    )


@register_item("msg.recall", layer="stats", attach=True)
def _recall(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """谁最爱撤回。

    口径：撤回提示是 system 消息，kept 里一条都没有（默认过滤规则会丢掉全部
    system），所以这里扫 ctx.scoped（时间窗内、尚未按规则裁剪的全量）并读
    system_subtype == 1。

    为什么不是 ctx.all_messages：那个是整份导出的全量，既不受 start_ms /
    end_ms 约束、也不知道 exclude_uins 剔了谁 —— 用它会得到「窗口外的人照样
    上榜、被剔除的人也照样出现」。旧的手滑榜为这个 bug 修过一次
    （tests/test_pipeline.py 的 test_recall_board_respects_time_window_and_excludes）。
    """
    counts: Dict[str, int] = {}
    for msg in ctx.scoped:
        #: 撤回提示有两种形态：system 消息（system_subtype == 1），或原消息上
        #: 直接挂 recalled=True（合成导出 / 部分版本就是这么标的）。两者都算。
        is_recall = (
            msg.is_system and int(getattr(msg, "system_subtype", 0) or 0) == 1
        ) or bool(getattr(msg, "is_recalled", False))
        if not is_recall:
            continue
        if ctx.start_ms and msg.timestamp_ms < ctx.start_ms:
            continue
        if ctx.end_ms and msg.timestamp_ms > ctx.end_ms:
            continue
        key = ctx.identity.key_of(msg.sender)
        if not key or key in ctx.hidden_keys:
            continue
        counts[key] = counts.get(key, 0) + 1
    if not counts:
        return None
    scored = {key: float(value) for key, value in counts.items()}
    rows = rank_rows(ctx, scored, unit="次", top=30)
    if not rows:
        return None
    total = sum(counts.values())
    return rank_payload(
        rows,
        unit="次",
        note="全群撤回 %d 次（撤回提示是系统消息，不进正文统计）" % total,
        total=len(rows),
    )


#: 长度×时段的六个时段（群级与个人版共用，免得两处口径漂移）。
LENGTH_HOUR_EDGES = (0, 6, 10, 13, 18, 23)
LENGTH_HOUR_LABELS = ("0–5 点", "6–9 点", "10–12 点", "13–17 点", "18–22 点", "23 点")


def _length_slot(hour: int) -> int:
    """落在第几段（从后往前找首个 ``hour >= edge``）。"""

    slot = 0
    for pos in range(len(LENGTH_HOUR_EDGES) - 1, -1, -1):
        if hour >= LENGTH_HOUR_EDGES[pos]:
            slot = pos
            break
    return slot


def _own_length_hour(ctx: InsightContext, key: str) -> Optional[Tuple[Any, str, Dict[str, Any], int]]:
    """个人版：他自己各时段的消息字数中位数里，最高的那一段。"""

    buckets: List[List[float]] = [[] for _ in LENGTH_HOUR_EDGES]
    for index in own_indices(ctx, key):
        buckets[_length_slot(ctx.hours[index])].append(float(ctx.chars[index]))
    best_label = ""
    best_value = 0.0
    for label, values in zip(LENGTH_HOUR_LABELS, buckets):
        if not values:
            continue
        value = round(median(values), 1)
        #: 冷门时段可能全是 0 字（纯图片/贴纸消息），首个有样本的段也要占住，
        #: 否则整项在最安静的那个人身上既没值也没标签。
        if not best_label or value > best_value:
            best_value = value
            best_label = label
    if not best_label:
        return (0.0, "", None, 0)
    total = sum(len(values) for values in buckets)
    return (
        best_value,
        "%s · %.1f 字" % (best_label, best_value),
        {"bucket": best_label, "total": total},
        total,
    )
