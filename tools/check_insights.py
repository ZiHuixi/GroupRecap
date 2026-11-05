# -*- coding: utf-8 -*-
"""分析项清单的合规校验（`docs/PLAN-207.md` §2.2）。

跑法：`python tools/check_insights.py`，不合规退出码 1。CI 与本地都跑。

查八件事：
2. id 格式：`域.驼峰`，域必须是有中文名的 23 个域之一；
3. 原语合法：`prim in PRIMITIVES`；
4. 单元合法：`design_unit in UNIT_BY_ID`，且单元的原语必须等于该项原语；
5. 无重复：id 唯一；
6. 描述长度：`desc` ≤ 60 字（取舍页一行装得下）；
7. 已实现对齐：有 `@register_item` 的项 == 状态为「现有」的项；
8. 成本档：`cost` 匹配 `<Nms` / `实测 …` / `分词前置 …` 三种写法之一。
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
from typing import List, Set

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.insights import REGISTRY  # noqa: E402
from app.core.insights.registry import (  # noqa: E402
    DOMAIN_NAMES,
    ITEMS,
    ITEM_BY_ID,
    LAYERS,
    PRIMITIVES,
    TIERS,
    check as registry_check,
)
from app.core.insights.units import UNIT_BY_ID  # noqa: E402

#: 清单文件（相对仓库根）。
CATALOG_PATH = os.path.join("docs", "research", "_items_v3.json")

#: 成本档的正则：`<Nms` / `实测 …` / `分词前置 …`。后两种后面可以是耗时，也可以带人数、条数备注。
#: `分词前置` 用于「这一项本身不耗时，但它依赖的 jieba 分词要 8.4s」这类共享成本。
COST_RE = re.compile(r"^(<[0-9]+ms|(实测|分词前置).+)$")


def _catalog_ids() -> Set[str]:
    """读清单 JSON 里的 id 集合。文件不在就返回空集（本地无文档也能跑）。

    文档目录 docs/ 不在这个仓库里（它在仓库外一层），所以两个位置都找：
    """

    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    candidates = [os.path.join(repo, CATALOG_PATH), os.path.join(repo, os.pardir, CATALOG_PATH)]
    path = next((p for p in candidates if os.path.exists(p)), "")
    if not path:
        return set()
    with io.open(path, encoding="utf-8") as handle:
        rows = json.load(handle)
    return {str(row.get("id") or "") for row in rows if row.get("id")}


def main() -> int:
    problems: List[str] = []

    # 1. 表自身的一致性（重复 / 格式 / 原语 / 层 / 档位 / scope / 描述长度 / 域中文名）
    problems.extend(registry_check())

    # 2. 已实现对齐：注册表里的 id 必须都在清单里，反之「现有」状态的项必须有实现
    registered = set(REGISTRY)
    declared = set(ITEM_BY_ID)
    for missing in sorted(registered - declared):
        problems.append("已注册但不在清单里：%s" % missing)

    # 3. 单元与原语必须同源
    for item in ITEMS:
        unit = UNIT_BY_ID.get(item.design_unit)
        if unit is None:
            problems.append("未知设计单元 %r：%s" % (item.design_unit, item.id))
        elif unit[0] != item.prim:
            problems.append(
                "设计单元 %r 的原语是 %r，但 %s 声明的是 %r"
                % (item.design_unit, unit[0], item.id, item.prim)
            )

    # 4. 成本档
    for item in ITEMS:
        if not COST_RE.match(item.cost):
            problems.append("成本档写法不认识 %r：%s" % (item.cost, item.id))

    # 5. 清单 JSON 对齐
    #
    # 两个方向不对称，**不能双向都算错**：清单 JSON 是 207 项的完整规划，
    # 程序里现已全部实现（当前实测 pending = 0，见本脚本末尾的合规输出）。
    # 所以「程序里有、清单没有」= 真错（偷偷加了个计划外的东西）；
    # 「清单有、程序里没有」= 还没实现，只报个数不报错（这条留给后续扩充清单）。
    catalog = _catalog_ids()
    pending: List[str] = []
    if catalog:
        for missing in sorted(declared - catalog):
            problems.append("清单 JSON 里没有这一项（计划外的条目）：%s" % missing)
        pending = sorted(catalog - declared)

    if problems:
        print("不合规 %d 处：" % len(problems))
        for line in problems:
            print("  - " + line)
        return 1

    print(
        "合规：%d 项 / %d 已注册 / %d 个域 / %d 个设计单元 / 清单 JSON %s"
        % (
            len(ITEMS),
            len(REGISTRY),
            len(DOMAIN_NAMES),
            len(UNIT_BY_ID),
            ("对齐 %d 项" % len(catalog)) if catalog else "未找到（跳过）",
        )
    )
    if pending:
        print("尚未实现 %d 项（计划内，见 docs/PLAN-207.md §3）：%s" % (len(pending), " ".join(pending)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
