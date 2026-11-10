# -*- coding: utf-8 -*-
"""表情包（11 项）：库存 / 复用 / 独占 / 传播 / 密度 / 最爱 / 趋势 / 体积。

数据源是 NormalizedMessage.resources 里 kind=image 且 subtype=sticker 的那些
（Resource.md5 是这张表情包的身份）。实测真实导出：7,989 次、按 md5 去重
2,742 张、总体积 4,382 MB。

这一域 11 项全部读同一份原料，所以先把「每次发送」抽成一张表放进 ctx._cache，
后面各项都从这张表派生 —— 否则 11 项各自扫 7 万条消息，光这一域就要好几秒。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from ..people import write_people, write_unavailable

from ..context import (
    InsightContext,
    dist_payload,
    human_bytes,
    median,
    pairs_payload,
    person_payload,
    rank_payload,
    ratio,
    register_item,
    sample_min,
    series_payload,
    stat_payload,
)

from ..projection import best_of, hand

#: 传播链只统计「第二个人在多久之内跟用」，超过这个小时数就算没传播。
SPREAD_MAX_HOURS = 24 * 30
#: 传播链最多列几对。
SPREAD_TOP = 20
#: 最爱一张至少用过几次才上榜。
FAVORITE_MIN = 3


def _events(ctx: InsightContext) -> List[Tuple[str, str, int, int]]:
    """抽出全部表情包发送：``(md5, 发送人 key, 时间戳, 体积)``。

    同一张图在一次消息里出现多次时按出现次数逐条记（导出里极少见，但
    计数口径要与 sticker_count 一致）。
    """

    cached = ctx._cache.get("pack.events")
    if cached is not None:
        return cached
    events: List[Tuple[str, str, int, int]] = []
    for msg in ctx.messages:
        if not msg.sticker_count:
            continue
        key = ctx.identity.key_of(msg.sender)
        for resource in msg.resources:
            if resource.kind != "image" or resource.subtype != "sticker":
                continue
            md5 = str(resource.md5 or "")
            if not md5:
                continue
            events.append((md5, key, int(msg.timestamp_ms), int(resource.size or 0)))
    ctx._cache["pack.events"] = events
    return events


def _per_md5(ctx: InsightContext) -> Dict[str, Dict[str, Any]]:
    """按 md5 聚合：次数 / 用过的人 / 首次时间 / 体积。"""

    cached = ctx._cache.get("pack.per_md5")
    if cached is not None:
        return cached
    per: Dict[str, Dict[str, Any]] = {}
    for md5, key, ts, size in _events(ctx):
        item = per.get(md5)
        if item is None:
            item = per[md5] = {"count": 0, "keys": set(), "first": ts, "size": size}
        item["count"] += 1
        if key:
            item["keys"].add(key)
        if ts < item["first"]:
            item["first"] = ts
        if size > item["size"]:
            item["size"] = size
    ctx._cache["pack.per_md5"] = per
    return per


def _per_key(ctx: InsightContext) -> Dict[str, Dict[str, Any]]:
    """按人聚合：发送次数 / 库存张数 / 最爱一张。"""

    cached = ctx._cache.get("pack.per_key")
    if cached is not None:
        return cached
    per: Dict[str, Dict[str, Any]] = {}
    for md5, key, _ts, _size in _events(ctx):
        if not key:
            continue
        item = per.get(key)
        if item is None:
            item = per[key] = {"count": 0, "md5": Counter()}
        item["count"] += 1
        item["md5"][md5] += 1
    ctx._cache["pack.per_key"] = per
    return per


@register_item("pack.count", layer="stats", attach=True, native=True)
def _count(ctx: InsightContext, out) -> None:
    """按表情包发送次数：谁发的表情包最多。"""

    per_key = _per_key(ctx)
    scored = {key: float(item["count"]) for key, item in per_key.items()}
    write_people(ctx, out, scored, unit="次")
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    total = int(sum(scored.values()))
    out.facts("main", note="全群 %d 次表情包，%d 张不同的图" % (total, len(_per_md5(ctx))), total=positive_count)


@register_item("pack.inventory", layer="stats")
def _inventory(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """全群表情包库存：一共用过多少张、去重后多少张。"""

    per_md5 = _per_md5(ctx)
    if not per_md5:
        return None
    events = _events(ctx)
    total = len(events)
    distinct = len(per_md5)
    people = len(_per_key(ctx))
    repeated = sum(1 for item in per_md5.values() if item["count"] > 1)
    checks: List[Dict[str, Any]] = [
        {"label": "发送次数", "value": total, "display": "%d 次" % total, "ok": True},
        {"label": "不同图片", "value": distinct, "display": "%d 张" % distinct, "ok": True},
        {"label": "用过的人", "value": people, "display": "%d 人" % people, "ok": True},
        {
            "label": "被发过两次以上",
            "value": repeated,
            "display": "%d 张 · %.1f%%" % (repeated, ratio(repeated, distinct) * 100.0),
            "ok": True,
        },
    ]
    return stat_payload(
        distinct,
        "%d 张表情包" % distinct,
        unit="张",
        note="全群一共发过 %d 次、%d 人用过；去重按图片 md5" % (total, people),
        detail=checks,
    )


@register_item("pack.people", layer="stats", native=True)
def _people(ctx: InsightContext, out) -> None:
    """每人库存：谁手里的表情包最多。"""

    per_key = _per_key(ctx)
    if not per_key:
        write_unavailable(ctx, out)
        return
    scored = {key: float(len(item["md5"])) for key, item in per_key.items()}
    write_people(ctx, out, scored, unit="张")
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    counts = sorted((len(item["md5"]) for item in per_key.values()), reverse=True)
    mid = median([float(value) for value in counts])
    single = sum(1 for value in counts if value == 1)
    out.facts("main", note="%d 人用过表情包；最多 %d 张、中位 %.0f 张、%d 人只有 1 张"
        % (len(counts), counts[0], mid, single), total=positive_count)


@register_item("pack.top", layer="stats")
def _top(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """最热表情包：单张被发最多的是哪张。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_top(ctx, key), unit="次")

    per_md5 = _per_md5(ctx)
    if not per_md5:
        return None
    ordered = sorted(per_md5.items(), key=lambda item: -item[1]["count"])
    rows: List[Dict[str, Any]] = []
    for index, (md5, item) in enumerate(ordered):
        rows.append(
            {
                "rank": index + 1,
                "key": md5,
                "label": md5[:8],
                "value": int(item["count"]),
                "display": "%d 次 · %d 人用过 · %s"
                % (item["count"], len(item["keys"]), human_bytes(float(item["size"]))),
            }
        )
    if not rows:
        return None
    return rank_payload(
        rows,
        unit="次",
        note="按图片 md5 去重后计数；label 是 md5 前 8 位（导出里没有表情包文件名）",
        total=len(rows),
    )


@register_item("pack.reuse", layer="stats")
def _reuse(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """表情包复用率：一张表情平均被发几次、多少张只发过一次。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_reuse(ctx, key), unit="张")

    per_md5 = _per_md5(ctx)
    if not per_md5:
        return None
    distinct = len(per_md5)
    total = sum(item["count"] for item in per_md5.values())
    once = sum(1 for item in per_md5.values() if item["count"] == 1)
    #: 分档用显式谓词，不要用「上一个上界」递推 —— 递推会把第 2 档也算成
    #: 「只发过 1 次」（实测前两档同为 1,606 张，是真 bug）。
    buckets = (
        ("只发过 1 次", lambda count: count == 1),
        ("2–5 次", lambda count: 2 <= count <= 5),
        ("6–20 次", lambda count: 6 <= count <= 20),
        ("21 次以上", lambda count: count > 20),
    )
    points: List[Dict[str, Any]] = []
    for label, hit in buckets:
        value = sum(1 for item in per_md5.values() if hit(int(item["count"])))
        points.append(
            {
                "x": label,
                "value": value,
                "display": "%d 张 · %.1f%%" % (value, ratio(value, distinct) * 100.0),
            }
        )
    if sum(point["value"] for point in points) == 0:
        return None
    return dist_payload(
        points,
        unit="张",
        note="%d 张不同的表情包被发了 %d 次，平均每张 %.2f 次；只发过一次的占 %.1f%%"
        % (distinct, total, total / float(distinct), ratio(once, distinct) * 100.0),
    )


@register_item("pack.solo", layer="stats", native=True)
def _solo(ctx: InsightContext, out) -> None:
    """独占表情包：谁手里那些只有自己在用的表情包最多。"""

    per_md5 = _per_md5(ctx)
    if not per_md5:
        write_unavailable(ctx, out)
        return
    solo_count: Counter = Counter()
    for _md5, item in per_md5.items():
        if len(item["keys"]) == 1:
            key = next(iter(item["keys"]))
            solo_count[key] += 1
    if not solo_count:
        write_unavailable(ctx, out)
        return
    scored = {key: float(value) for key, value in solo_count.items()}
    write_people(ctx, out, scored, unit="张")
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    solo_total = sum(solo_count.values())
    distinct = len(per_md5)
    out.facts("main", note="全群 %d 张里有 %d 张（%.1f%%）只有一个人用过"
        % (distinct, solo_total, ratio(solo_total, distinct) * 100.0), total=positive_count)


@register_item("pack.spread", layer="stats")
def _spread(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """表情包传播链：第一个人用过之后，隔多久第二个人才跟用。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_spread(ctx, key), unit="张")

    per_md5 = _per_md5(ctx)
    if not per_md5:
        return None
    by_md5: Dict[str, List[Tuple[int, str]]] = defaultdict(list)
    for md5, key, ts, _size in _events(ctx):
        if key:
            by_md5[md5].append((ts, key))
    delays: List[float] = []
    pair_stats: Dict[Tuple[str, str], List[float]] = defaultdict(list)
    for _md5, rows in by_md5.items():
        if len({key for _ts, key in rows}) < 2:
            continue
        rows.sort()
        first_ts, first_key = rows[0]
        for ts, key in rows[1:]:
            if key == first_key:
                continue
            hours = (ts - first_ts) / 3600000.0
            if hours > SPREAD_MAX_HOURS:
                break
            delays.append(hours)
            pair_stats[(first_key, key)].append(hours)
            break
    if not delays:
        return None
    pairs: List[Dict[str, Any]] = []
    for (left, right), values in sorted(pair_stats.items(), key=lambda item: -len(item[1]))[:ctx.param('threshold.pack.spread_top')]:
        mid = median(values)
        pairs.append(
            {
                "a": ctx.name_of(left),
                "b": ctx.name_of(right),
                "value": len(values),
                "display": "%d 张 · 中位 %s 后跟用" % (len(values), _hours_text(mid)),
                "hours": round(mid, 2),
            }
        )
    if not pairs:
        return None
    return pairs_payload(
        pairs,
        unit="张",
        note="口径：同一张表情包，第一个人用过之后 %d 天内第二个人跟用；%d 张有传播，中位 %s"
        % (SPREAD_MAX_HOURS // 24, len(delays), _hours_text(median(delays))),
    )


@register_item("pack.density", layer="stats", native=True)
def _density(ctx: InsightContext, out) -> None:
    """表情包密度：他发的消息里含表情包的占几成。"""

    per_key = _per_key(ctx)
    if not per_key:
        write_unavailable(ctx, out)
        return
    scored: Dict[str, float] = {}
    # 门槛必须按「发言条数」筛人，不能塞进 rank_rows 的 min_value ——
    # 密度是 0~1 的小数，拿 34 去筛会把所有人都筛掉（实测整项空产出）。
    floor = sample_min(ctx)
    ctx.declare_floor(floor)
    for key, item in per_key.items():
        bucket = ctx.per.get(key)
        if bucket is None or bucket.count < floor:
            continue
        scored[key] = ratio(float(item["count"]), float(bucket.count))
    write_people(ctx, out, scored, unit="", min_n=floor, fmt=lambda value: "%.1f%%" % (value * 100.0))
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    values = sorted(scored.values())
    out.facts("main", note="分母是该人全部消息条数；%d 人发过表情包，中位 %.1f%%、最高 %.1f%%"
        % (len(values), median(values) * 100.0, values[-1] * 100.0), total=positive_count)


@register_item("pack.favorite", layer="stats")
def _favorite(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """个人最爱一张：每个人自己反复用的那一张。"""

    per_key = _per_key(ctx)
    if not per_key:
        return None
    per_md5 = _per_md5(ctx)
    favorite: Dict[str, float] = {}
    detail: Dict[str, Dict[str, Any]] = {}
    for key, item in per_key.items():
        md5, count = item["md5"].most_common(1)[0]
        favorite[key] = float(count)
        detail[key] = {"md5": md5[:8], "total": len(item["md5"])}
    ctx.offer(
        favorite,
        unit="次",
        extra_of=lambda key: detail.get(key),
    )
    rows: List[Dict[str, Any]] = []
    for key, item in sorted(per_key.items(), key=lambda pair: -pair[1]["count"]):
        md5, count = item["md5"].most_common(1)[0]
        if count < ctx.param('threshold.pack.favorite_min'):
            continue
        total_own = len(item["md5"])
        rows.append(
            {
                "key": key,
                "name": ctx.name_of(key),
                "uin": ctx.uin_of(key),
                "value": count,
                "display": "%s · 发了 %d 次 · 他总共 %d 张"
                % (md5[:8], count, total_own),
            }
        )
    if not rows:
        return None
    top = rows[0]
    return person_payload(
        rows,
        note="每人取自己发得最多的那一张（至少 %d 次）；榜首是 %s 的 %s"
        % (ctx.param('threshold.pack.favorite_min'), top["name"], top["display"].split(" ")[0]),
    )


@register_item("pack.timeline", layer="stats")
def _timeline(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """表情包月趋势：每月发了多少张、新收了几张。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_timeline(ctx, key), unit="次")

    events = _events(ctx)
    if not events:
        return None
    per_md5 = _per_md5(ctx)
    month_sends: Counter = Counter()
    month_new: Counter = Counter()
    for _md5, _key, ts, _size in events:
        month = _month_key(ts)
        month_sends[month] += 1
    for md5, item in per_md5.items():
        month_new[_month_key(item["first"])] += 1
    months = sorted(month_sends)
    if len(months) < 2:
        return None
    points = [
        {
            "x": "%04d-%02d" % (month // 100, month % 100),
            "value": month_sends[month],
            "display": "%d 次 · 新增 %d 张" % (month_sends[month], month_new.get(month, 0)),
        }
        for month in months
    ]
    peak = max(points, key=lambda point: point["value"])
    return series_payload(
        points,
        unit="次",
        note="按月统计发送次数与首次出现的张数；最高是 %s（%s）" % (peak["x"], peak["display"]),
        axis="月",
    )


def _hours_text(hours: float) -> str:
    """把小时数说成人话：不到 1 小时说分钟，超过 1 天说天。"""

    if hours < 1.0:
        return "%.0f 分钟" % (hours * 60.0)
    if hours < 24.0:
        return "%.1f 小时" % hours
    return "%.1f 天" % (hours / 24.0)


def _month_key(ts: int) -> int:
    """毫秒时间戳 → ``YYYYMM`` 整数（用本地时区）。"""

    moment = datetime.fromtimestamp(int(ts) / 1000.0)
    return moment.year * 100 + moment.month


@register_item("pack.space", layer="stats")
def _space(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """表情包体积：这些表情包总共多大。"""

    per_md5 = _per_md5(ctx)
    if not per_md5:
        return None
    sizes = [float(item["size"]) for item in per_md5.values() if item["size"]]
    if not sizes:
        return None
    # 合计要算「全部发送体积」（同一张发 10 次就是 10 份），去重体积是另一个口径。
    # 目录里的 4.6 GB 就是这个口径；按 md5 去重只有 1.4 GB。
    total_sent = float(sum(size for _md5, _key, _ts, size in _events(ctx) if size))
    total_distinct = sum(sizes)
    mid = median(sizes)
    biggest = max(sizes)
    smallest = min(sizes)
    checks: List[Dict[str, Any]] = [
        {"label": "去重张数", "value": len(sizes), "display": "%d 张" % len(sizes), "ok": True},
        {"label": "发送总体积", "value": int(total_sent), "display": human_bytes(total_sent), "ok": True},
        {"label": "去重总体积", "value": int(total_distinct), "display": human_bytes(total_distinct), "ok": True},
        {"label": "中位一张", "value": int(mid), "display": human_bytes(mid), "ok": True},
        {"label": "最大一张", "value": int(biggest), "display": human_bytes(biggest), "ok": True},
    ]
    return stat_payload(
        int(total_sent),
        human_bytes(total_sent),
        unit="",
        note="发出去的表情包合计 %s（去重后 %s）；单张中位 %s、最小 %s"
        % (human_bytes(total_sent), human_bytes(total_distinct), human_bytes(mid), human_bytes(smallest)),
        detail=checks,
    )

# ---------------------------------------------------------------- 个人投影
# 期 2（Task 11）：这四项是「群形状」项，个人版一律取「他自己那一份」的
# 一个可排序标量进 v、一句短文案进 d、少量标识符进 x —— 向量本身绝不进 x，
# 否则 2000 人的切片会被撑爆（spec §6.1 实测：一格只能摊到 0.84 B）。


def _own_top(ctx: InsightContext, key: str) -> Optional[Tuple[float, str, Dict[str, Any], int]]:
    """他自己最常用的那张表情包：v=这张的次数，d=md5 前 8 位。"""

    item = _per_key(ctx).get(key)
    if item is None or not item["md5"]:
        return 0.0, "", None, 0
    md5, count = item["md5"].most_common(1)[0]
    total = int(item["count"])
    return (
        float(count),
        "%s · %d 次" % (md5[:8], count),
        {"md5": md5[:8], "distinct": len(item["md5"]), "total": total},
        total,
    )


def _own_reuse(
    ctx: InsightContext, key: str
) -> Optional[Tuple[float, str, Dict[str, Any], int]]:
    """他自己的复用率：发过的次数里有多少落在「不止一次」的那几张上。"""

    item = _per_key(ctx).get(key)
    if item is None or not item["md5"]:
        return 0.0, "", None, 0
    total = int(item["count"])
    distinct = len(item["md5"])
    repeated = sum(1 for count in item["md5"].values() if count >= 2)
    value = ratio(float(total - distinct), float(total)) if total else 0.0
    return (
        round(value, 4),
        "%d 张里 %d 张复用（%.0f%%）" % (distinct, repeated, value * 100.0),
        {"distinct": distinct, "repeated": repeated, "total": total},
        total,
    )


def _own_spread(
    ctx: InsightContext, key: str
) -> Optional[Tuple[float, str, Dict[str, Any], int]]:
    """他自己带起来的传播：他先用、之后有人在 30 天内跟用的张数。"""

    by_md5: Dict[str, List[Tuple[int, str]]] = defaultdict(list)
    for md5, sender, ts, _size in _events(ctx):
        if sender:
            by_md5[md5].append((ts, sender))
    delays: List[float] = []
    partners: Counter = Counter()
    for _md5, rows in by_md5.items():
        if len({sender for _ts, sender in rows}) < 2:
            continue
        rows.sort()
        first_ts, first_key = rows[0]
        if first_key != key:
            continue
        for ts, sender in rows[1:]:
            if sender == key:
                continue
            hours = (ts - first_ts) / 3600000.0
            if hours > SPREAD_MAX_HOURS:
                break
            delays.append(hours)
            partners[sender] += 1
            break
    if not delays:
        return 0.0, "", None, 0
    mid = median(delays)
    partner, count = best_of(partners)
    return (
        float(len(delays)),
        "带动 %d 张被跟用 · 中位 %s" % (len(delays), _hours_text(mid)),
        {"spread": len(delays), "median": round(mid, 2), "partner": partner, "partnerTimes": count},
        len(delays),
    )


def _own_timeline(
    ctx: InsightContext, key: str
) -> Optional[Tuple[float, str, Dict[str, Any], int]]:
    """他自己的月趋势：发得最多的那个月，以及那个月新收了几张。"""

    months: Counter = Counter()
    for _md5, sender, ts, _size in _events(ctx):
        if sender == key:
            months[_month_key(ts)] += 1
    if not months:
        return 0.0, "", None, 0
    per_md5 = _per_md5(ctx)
    new_count: Counter = Counter()
    for item in per_md5.values():
        if key in item["keys"]:
            new_count[_month_key(int(item["first"]))] += 1
    month = max(months, key=lambda value: (months[value], -value))
    total = int(sum(months.values()))
    return (
        float(months[month]),
        "%04d-%02d · %d 次（新增 %d 张）"
        % (month // 100, month % 100, months[month], new_count.get(month, 0)),
        {"month": month, "months": len(months), "total": total},
        total,
    )
