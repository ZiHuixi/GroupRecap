"""商城表情（3 项）：次数榜 / 最常用 / 出处分布。

数据源是 NormalizedMessage.market_faces（MarketFace 明细：名字 + emojiId +
package_id + url）。market_face_count 只是条数，名字与包号都要从明细读。

实测：tabName 在导出里全是空串，所以「出处」只能按 emojiPackageId 分组，
展示成「表情包 236627」这种包号（拿不到包名，不编造）。
"""

from __future__ import annotations
from collections import Counter
from typing import Dict
from .people import write_people, write_projection
from .context import InsightContext
from .metric_emotes import Inventory
from .projection import best_of


def _counts(metric: Inventory) -> Counter:
    return metric.names["market"]


def _people(metric: Inventory) -> Dict[str, int]:
    return {label: len(users) for label, users in metric.users["market"].items()}


def _packages(metric: Inventory) -> Dict[int, int]:
    return metric.packages


def _by_key(metric: Inventory):
    return (metric.personal_names["market"], metric.personal_packages)


def _own_top(metric: Inventory, key: str):
    """这个人最常用的那一个商城表情。"""
    names = _by_key(metric)[0].get(key)
    if not names:
        return None
    label, count = best_of(names)
    return (count, "[" + label + "]", {"label": label, "distinct": len(names)})


def _own_package(metric: Inventory, key: str):
    """这个人用得最多的那个表情包（拿不到包名，只能用包号）。"""
    packs = _by_key(metric)[1].get(key)
    if not packs:
        return None
    package_id, count = best_of(packs)
    total = int(sum(packs.values()))
    text = "表情包 %d · %d 次" % (int(package_id), count)
    return (count, text, {"package": int(package_id), "packages": len(packs), "total": total})


def _count(metric, ctx: InsightContext, out) -> None:
    """按商城表情次数：谁发的商城表情最多。"""
    scored: Dict[str, float] = {}
    for key, counts in metric.personal_kinds.items():
        if counts["market"] > 0:
            scored[key] = float(counts["market"])
    write_people(ctx, out, scored, unit="次")
    positive_count = sum((1 for value in scored.values() if value is not None and value > 0))
    if not positive_count:
        return None
    total = int(sum(scored.values()))
    out.facts(
        "main",
        note="全群 %d 次商城表情，%d 种、来自 %d 个表情包"
        % (total, len(_counts(metric)), len(_packages(metric))),
        total=positive_count,
    )


def _top(metric, ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_top(metric, pid), unit="次")
    counts, people = (_counts(metric), _people(metric))
    for label, count in counts.items():
        out.group(
            "main", label, v=count, x={"label": "[" + label + "]", "users": people.get(label, 0)}
        )
    if counts:
        out.facts(
            "main",
            note="共 %d 种商城表情、%d 次" % (len(counts), sum(counts.values())),
            total=len(counts),
        )


def _package(metric, ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_package(metric, pid), unit="次")
    packages = _packages(metric)
    varieties = metric.varieties
    for package, count in packages.items():
        out.group(
            "main",
            str(package),
            v=count,
            x={
                "x": "表情包 %d" % package,
                "package": package,
                "distinct": len(varieties.get(package, ())),
            },
        )
    if packages:
        out.facts("main", note="共 %d 个表情包、%d 次" % (len(packages), sum(packages.values())))
