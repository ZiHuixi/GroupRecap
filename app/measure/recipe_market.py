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


def _counts(metric: Inventory) -> Counter:
    return metric.names["market"]


def _packages(metric: Inventory) -> Dict[int, int]:
    return metric.packages
