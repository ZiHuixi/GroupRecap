# -*- coding: utf-8 -*-
"""分析项目录（blocks）—— 只回答「有哪些分析项、它们长什么样」。

这个模块**不碰版式、不碰数据**：

* 哪一项进报告、画成什么样，全部由主题的 ``accepts`` / ``inputs`` 决定
  （见 docs/REPORT-TEMPLATE-EDITOR-STANDARD.md §3.2）；
* 一项的数据怎么裁，全部由 ``app/render/values.py`` 的值级操作决定；
* 版式怎么排，全部由 ``app/render/layout.py`` 解析。

所以这里只剩一份**目录**：``GET /api/blocks`` 的响应体，编辑器左栏的「分析项库」
靠它渲染。加一项只改 ``app/core/insights/registry.py``，接口与前端自动跟上。
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Tuple

from ..core.insights import REGISTRY, spec_of
from ..core.insights.registry import DEFAULT_OFF_DOMAINS, DOMAIN_IDS, DOMAIN_NAMES
from ..core.insights.units import as_dicts as _unit_rows

#: 一项的 key 长度上限。
MAX_KEY_CHARS = 64


def _spec_rows() -> List[Dict[str, Any]]:
    """按清单顺序（域内 order）摊平成一行一项。"""

    rows: List[Dict[str, Any]] = []
    seen = set()
    for domain, ids in DOMAIN_IDS.items():
        for insight_id in ids:
            if insight_id in seen or insight_id not in REGISTRY:
                continue
            seen.add(insight_id)
            spec = spec_of(insight_id)
            rows.append(
                {
                    "key": insight_id,
                    "domain": domain,
                    "domainName": DOMAIN_NAMES.get(domain, domain),
                    "name": spec.name,
                    "prim": spec.prim,
                    "desc": spec.desc,
                    "tier": spec.tier,
                    "order": spec.order,
                    "scope": spec.scope,
                    "attach": bool(spec.attach),
                    "layer": spec.layer,
                    "cost": spec.cost,
                    #: 设计单元（原语 × 展示形态，18 个之一）。同一个 rank 有 6 种形态
                    #: （人物榜 / 占比榜 / 文本榜 / 负向榜 / 事件榜 / 群榜），只认原语
                    #: 区分不出来，模块要在两种形态之间表达差别时靠它。
                    "designUnit": spec.design_unit,
                    #: 试验档（struct / cross / qa 三组）：数据量小、结论不稳，主题
                    #: 的默认版式一般不收它们，编辑器里给这个标记让人知道为什么。
                    "trial": domain in DEFAULT_OFF_DOMAINS,
                }
            )
    return rows


#: 全部分析项的规格行（顺序 = 编辑器的推荐顺序）。
BLOCK_SPECS: List[Dict[str, Any]] = _spec_rows()

SPEC_BY_KEY: Dict[str, Dict[str, Any]] = {row["key"]: row for row in BLOCK_SPECS}

#: 清单顺序的 key 列表。
BLOCK_KEYS: Tuple[str, ...] = tuple(row["key"] for row in BLOCK_SPECS)


def block_keys() -> List[str]:
    """全部 key（清单顺序）。"""

    return list(BLOCK_KEYS)


def domains() -> List[Dict[str, Any]]:
    """域分组（只含真在清单里的域，顺序 = DOMAIN_IDS 顺序）。"""

    out: List[Dict[str, Any]] = []
    for domain, ids in DOMAIN_IDS.items():
        rows = [row for row in BLOCK_SPECS if row["domain"] == domain]
        if not rows:
            continue
        out.append(
            {
                "key": domain,
                "name": DOMAIN_NAMES.get(domain, domain),
                "count": len(rows),
                "trial": domain in DEFAULT_OFF_DOMAINS,
            }
        )
    return out


def describe() -> Dict[str, Any]:
    """``GET /api/blocks`` 的响应体：分析项目录 + 域分组 + 设计单元表。"""

    return {
        "version": 2,
        "domains": domains(),
        #: 18 个设计单元的全集 —— 编辑器把 designUnit 翻成人话（"人物榜"）用。
        "units": [dict(row) for row in _unit_rows()],
        "items": [dict(row) for row in BLOCK_SPECS],
    }


def items_and_order(report: Mapping[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """从一份报告 / 候选包里取分析项（id -> 块）与推荐顺序。

    取的是报告自己记的 ``order``，不是清单顺序 —— 报告里没有的项（比如这份群
    一条表情都没有时的表情项）不该被版式重新发明出来。
    """

    block = report.get("blocks") if isinstance(report, Mapping) else None
    if not isinstance(block, Mapping):
        return {}, []
    items = block.get("items")
    order = block.get("order")
    rows = dict(items) if isinstance(items, Mapping) else {}
    if isinstance(order, (list, tuple)):
        keys = [str(key) for key in order if str(key) in rows]
    else:
        keys = list(rows.keys())
    return rows, keys
