# -*- coding: utf-8 -*-
"""表情包（11 项）：库存 / 复用 / 独占 / 传播 / 密度 / 最爱 / 趋势 / 体积。

数据源是 NormalizedMessage.resources 里 kind=image 且 subtype=sticker 的那些
（Resource.md5 是这张表情包的身份）。实测真实导出：7,989 次、按 md5 去重
2,742 张、总体积 4,382 MB。

各项使用同一消息口径；项内把「每次发送」缓存到 ctx._cache，
避免计算全群结果和逐人投影时重复扫描。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional, Tuple

from ..people import write_people, write_unavailable, write_projection

from ..context import (
    InsightContext,
    human_bytes,
    median,
    ratio,
    register_item,
    sample_min,
)

from ..projection import best_of

#: 传播链只统计「第二个人在多久之内跟用」，超过这个小时数就算没传播。
SPREAD_MAX_HOURS = 24 * 30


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


@register_item("pack.inventory", layer="stats", native=True)
def _inventory(ctx: InsightContext, out) -> None:
    inventory = _per_md5(ctx)
    if not inventory:
        return
    total, distinct, people = len(_events(ctx)), len(inventory), len(_per_key(ctx))
    repeated = sum(item["count"] > 1 for item in inventory.values())
    out.group("main", ".", v=distinct)
    for key, label, value in (("sent", "发送次数", total), ("distinct", "不同图片", distinct),
                              ("people", "用过的人", people), ("repeated", "被发过两次以上", repeated)):
        extra = {"label": label, "ok": True}
        if key == "repeated":
            extra["share"] = ratio(repeated, distinct)
        out.detail("main", key, v=value, x=extra)
    out.facts("main", note="全群一共发过 %d 次、%d 人用过；去重按图片 md5" % (total, people))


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


@register_item("pack.top", layer="stats", native=True)
def _top(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_top(ctx, pid), unit="次")
    inventory = _per_md5(ctx)
    for md5, item in inventory.items():
        out.group("main", md5, v=item["count"], x={"label": md5[:8], "users": len(item["keys"]),
                  "members": sorted(item["keys"]), "bytes": item["size"], "first_ts": item["first"]})
    if inventory:
        out.facts("main", note="按图片 md5 去重后计数；label 是 md5 前 8 位（导出里没有表情包文件名）", total=len(inventory))


@register_item("pack.reuse", layer="stats", native=True)
def _reuse(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_reuse(ctx, pid), unit="张")
    inventory = _per_md5(ctx)
    if not inventory:
        return
    distinct, total = len(inventory), sum(item["count"] for item in inventory.values())
    for key, label, lower, upper in (("once", "只发过 1 次", 1, 1), ("few", "2–5 次", 2, 5),
                                    ("many", "6–20 次", 6, 20), ("over20", "21 次以上", 21, None)):
        count = sum(lower <= item["count"] and (upper is None or item["count"] <= upper) for item in inventory.values())
        out.group("main", key, v=count, x={"label": label})
    once = sum(item["count"] == 1 for item in inventory.values())
    out.facts("main", note="%d 张不同的表情包被发了 %d 次，平均每张 %.2f 次；只发过一次的占 %.1f%%"
              % (distinct, total, total/distinct, ratio(once, distinct)*100))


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


@register_item("pack.spread", layer="stats", native=True)
def _spread(ctx: InsightContext, out) -> None:
    from app.declare.analysis import fingerprint
    write_projection(ctx, out, lambda pid: _own_spread(ctx, pid), unit="张")
    by_image, pairs = defaultdict(list), defaultdict(list)
    for md5, pid, ts, _ in _events(ctx):
        if pid:
            by_image[md5].append((ts, pid))
    for uses in by_image.values():
        uses.sort()
        first_ts, first_pid = uses[0]
        for ts, pid in uses[1:]:
            if pid == first_pid:
                continue
            hours = (ts-first_ts)/3600000
            if hours <= SPREAD_MAX_HOURS:
                pairs[first_pid, pid].append(hours)
            break
    for (first, second), hours in pairs.items():
        out.group("main", fingerprint([first, second]), v=len(hours),
                  x={"a": first, "b": second, "hours": round(median(hours), 2), "samplesHours": hours})
    if pairs:
        delays = [hours for observations in pairs.values() for hours in observations]
        out.facts("main", note="口径：同一张表情包，第一个人用过之后 %d 天内第二个人跟用；%d 张有传播，中位 %s"
                  % (SPREAD_MAX_HOURS//24, len(delays), _hours_text(median(delays))))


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


@register_item("pack.favorite", layer="stats", native=True)
def _favorite(ctx: InsightContext, out) -> None:
    people = _per_key(ctx)
    if not people:
        write_unavailable(ctx, out)
        return
    values, details = {}, {}
    minimum = ctx.param("threshold.pack.favorite_min")
    for pid, item in people.items():
        md5, count = item["md5"].most_common(1)[0]
        values[pid] = count
        details[pid] = {"md5": md5, "total": len(item["md5"]), "eligible": count >= minimum}
    write_people(ctx, out, values, unit="次", extra_of=details.get)
    out.facts("main", note="每人取自己发得最多的那一张；默认展示至少 %d 次的记录" % minimum)


@register_item("pack.timeline", layer="stats", native=True)
def _timeline(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_timeline(ctx, pid), unit="次")
    sends, new_images = Counter(), Counter()
    for _, _, ts, _ in _events(ctx):
        sends[_month_key(ts)] += 1
    for item in _per_md5(ctx).values():
        new_images[_month_key(item["first"])] += 1
    for month, count in sends.items():
        out.group("main", "%04d-%02d" % (month//100, month%100), v=count, x={"new": new_images[month]})
    if sends:
        out.facts("main", note="按月统计发送次数与全群首次出现的表情包张数")


def _hours_text(hours: float) -> str:
    """把小时数说成人话：不到 1 小时说分钟，超过 1 天说天。"""

    if hours < 1.0:
        return "%.0f 分钟" % (hours * 60.0)
    if hours < 24.0:
        return "%.1f 小时" % hours
    return "%.1f 天" % (hours / 24.0)


def _month_key(ts: int) -> int:
    """毫秒时间戳 → ``YYYYMM`` 整数（用本地时区）。"""

    moment = datetime.fromtimestamp(int(ts) / 1000.0, timezone(timedelta(hours=8)))
    return moment.year * 100 + moment.month


@register_item("pack.space", layer="stats", native=True)
def _space(ctx: InsightContext, out) -> None:
    sizes = [item["size"] for item in _per_md5(ctx).values() if item["size"]]
    if not sizes:
        return
    sent = sum(size for _, _, _, size in _events(ctx) if size)
    out.group("main", ".", v=sent)
    for key, label, value in (("distinct", "去重张数", len(sizes)), ("sent", "发送总体积", sent),
                              ("unique", "去重总体积", sum(sizes)), ("median", "中位一张", int(median(sizes))),
                              ("max", "最大一张", max(sizes)), ("min", "最小一张", min(sizes))):
        out.detail("main", key, v=value, x={"label": label, "ok": True})
    out.facts("main", note="发出去的表情包合计 %s（去重后 %s）；单张中位 %s、最小 %s"
              % (human_bytes(sent), human_bytes(sum(sizes)), human_bytes(median(sizes)), human_bytes(min(sizes))))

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
        "%04d-%02d · %d 次（当月全群新增中用过 %d 张）"
        % (month // 100, month % 100, months[month], new_count.get(month, 0)),
        {"month": month, "months": len(months), "total": total, "groupNew": new_count.get(month, 0)},
        total,
    )
