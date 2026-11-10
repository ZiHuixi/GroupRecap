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
from typing import Any, Dict, List, Optional

from ..people import write_people

from ..context import (
    InsightContext,
    dist_payload,
    rank_payload,
    ratio,
    register_item,
)
from ..projection import best_of, hand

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


@register_item("market.top", layer="stats")
def _top(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """最常用商城表情：哪个商城表情用得最多。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_top(ctx, key), unit="次")
    counts = _counts(ctx)
    if not counts:
        return None
    people = _people(ctx)
    rows: List[Dict[str, Any]] = []
    top = counts.most_common()
    for index, (label, count) in enumerate(top):
        rows.append(
            {
                "rank": index + 1,
                "key": label,
                "label": "[" + label + "]",
                "value": count,
                "display": "%d 次 · %d 人用过" % (count, people.get(label, 0)),
            }
        )
    total = int(sum(counts.values()))
    covered = int(sum(count for _label, count in top))
    return rank_payload(
        rows,
        unit="次",
        note="共 %d 种商城表情、%d 次；前 %d 名占 %.1f%%"
        % (len(counts), total, len(rows), ratio(covered, total) * 100.0),
        total=len(rows),
    )


@register_item("market.package", layer="stats")
def _package(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """商城表情出处：这些商城表情都来自哪些表情包。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_package(ctx, key), unit="次")
    packages = _packages(ctx)
    if not packages:
        return None
    # 每个包用了几种表情（包内多样性），顺带展示
    variety: Counter = Counter()
    for msg in ctx.messages:
        for face in msg.market_faces:
            if face.package_id:
                label = _bare(face.name)
                if label:
                    variety[(int(face.package_id), label)] += 1
    per_package: Dict[int, set] = {}
    for package_id, label in variety:
        per_package.setdefault(package_id, set()).add(label)
    total = sum(packages.values())
    ordered = sorted(packages.items(), key=lambda item: -item[1])
    points = [
        {
            "x": "表情包 %d" % package_id,
            "value": count,
            "display": "%d 次 · %.1f%% · %d 种表情"
            % (count, ratio(count, total) * 100.0, len(per_package.get(package_id, ()))),
        }
        for package_id, count in ordered
    ]
    if len(points) < 2:
        return None
    top = points[0]
    return dist_payload(
        points,
        unit="次",
        note="共 %d 个表情包、%d 次；用得最多的是 %s（%s）" % (len(packages), total, top["x"], top["display"]),
    )
