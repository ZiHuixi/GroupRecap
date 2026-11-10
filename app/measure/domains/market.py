# -*- coding: utf-8 -*-
"""商城表情（3 项）：次数榜 / 最常用 / 出处分布。

数据源是 NormalizedMessage.market_faces（MarketFace 明细：名字 + emojiId +
package_id + url）。market_face_count 只是条数，名字与包号都要从明细读。

实测：tabName 在导出里全是空串，所以「出处」只能按 emojiPackageId 分组，
展示成「表情包 236627」这种包号（拿不到包名，不编造）。
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Dict

from ..people import write_people, write_projection

from ..context import (
    InsightContext,
    register_item,
)
from ..projection import best_of

#: 名字两边的 [] 剥掉，用于归一化（导出里也有少数不带括号的写法）。
_WRAP_RE = re.compile(r"^[\[\]/]+|[\[\]/]+$")


def _bare(name: str) -> str:
    """把 [聪明] 归一成 聪明。"""

    return _WRAP_RE.sub("", str(name or "")).strip()


def _counts(ctx: InsightContext) -> Counter:
    """全群每个商城表情的出现次数（归一化名字）。"""

    cached = ctx._cache.get("market.counts")
    if cached is not None:
        return cached
    counts: Counter = Counter()
    for msg in ctx.messages:
        for face in msg.market_faces:
            label = _bare(face.name)
            if label:
                counts[label] += 1
    ctx._cache["market.counts"] = counts
    return counts


def _people(ctx: InsightContext) -> Dict[str, int]:
    """每个商城表情有几个人用过。"""

    cached = ctx._cache.get("market.people")
    if cached is not None:
        return cached
    people: Dict[str, set] = {}
    for msg in ctx.messages:
        key = ctx.identity.key_of(msg.sender)
        if not key:
            continue
        for face in msg.market_faces:
            label = _bare(face.name)
            if label:
                people.setdefault(label, set()).add(key)
    result = {label: len(keys) for label, keys in people.items()}
    ctx._cache["market.people"] = result
    return result


def _packages(ctx: InsightContext) -> Dict[int, int]:
    """每个表情包（emojiPackageId）被用了多少次。"""

    cached = ctx._cache.get("market.packages")
    if cached is not None:
        return cached
    packages: Counter = Counter()
    for msg in ctx.messages:
        for face in msg.market_faces:
            if face.package_id:
                packages[int(face.package_id)] += 1
    result = dict(packages)
    ctx._cache["market.packages"] = result
    return result


def _by_key(ctx: InsightContext):
    """每个人的商城表情计数：``(名字计数, 包号计数)``。"""

    cached = ctx._cache.get("market.by_key")
    if cached is not None:
        return cached
    names: Dict[str, Counter] = {}
    packs: Dict[str, Counter] = {}
    for msg in ctx.messages:
        if not msg.market_faces:
            continue
        key = ctx.identity.key_of(msg.sender)
        if not key:
            continue
        for face in msg.market_faces:
            label = _bare(face.name)
            if label:
                names.setdefault(key, Counter())[label] += 1
            if face.package_id:
                packs.setdefault(key, Counter())[int(face.package_id)] += 1
    result = (names, packs)
    ctx._cache["market.by_key"] = result
    return result


def _own_top(ctx: InsightContext, key: str):
    """这个人最常用的那一个商城表情。"""

    names = _by_key(ctx)[0].get(key)
    if not names:
        return None
    label, count = best_of(names)
    return count, "[" + label + "]", {"label": label, "distinct": len(names)}


def _own_package(ctx: InsightContext, key: str):
    """这个人用得最多的那个表情包（拿不到包名，只能用包号）。"""

    packs = _by_key(ctx)[1].get(key)
    if not packs:
        return None
    package_id, count = best_of(packs)
    total = int(sum(packs.values()))
    text = "表情包 %d · %d 次" % (int(package_id), count)
    return count, text, {"package": int(package_id), "packages": len(packs), "total": total}


@register_item("market.count", layer="stats", attach=True, native=True)
def _count(ctx: InsightContext, out) -> None:
    """按商城表情次数：谁发的商城表情最多。"""

    scored: Dict[str, float] = {}
    for key, bucket in ctx.per.items():
        if bucket.market_faces > 0:
            scored[key] = float(bucket.market_faces)
    write_people(ctx, out, scored, unit="次")
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    total = int(sum(scored.values()))
    out.facts("main", note="全群 %d 次商城表情，%d 种、来自 %d 个表情包"
        % (total, len(_counts(ctx)), len(_packages(ctx))), total=positive_count)


@register_item("market.top", layer="stats", native=True)
def _top(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_top(ctx, pid), unit="次")
    counts, people = _counts(ctx), _people(ctx)
    for label, count in counts.items():
        out.group("main", label, v=count, x={"label": "[" + label + "]", "users": people.get(label, 0)})
    if counts:
        out.facts("main", note="共 %d 种商城表情、%d 次" % (len(counts), sum(counts.values())), total=len(counts))


@register_item("market.package", layer="stats", native=True)
def _package(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_package(ctx, pid), unit="次")
    packages = _packages(ctx)
    varieties = {}
    for message in ctx.messages:
        for face in message.market_faces:
            label = _bare(face.name)
            if face.package_id and label:
                varieties.setdefault(int(face.package_id), set()).add(label)
    for package, count in packages.items():
        out.group("main", str(package), v=count,
                  x={"x": "表情包 %d" % package, "package": package, "distinct": len(varieties.get(package, ()))})
    if packages:
        out.facts("main", note="共 %d 个表情包、%d 次" % (len(packages), sum(packages.values())))
