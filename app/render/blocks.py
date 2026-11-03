# -*- coding: utf-8 -*-
"""分析项的项级取舍（blocks）。

三层取舍里的最上一层：**一个分析项要不要出现在报告里**。

    analyze  ->  候选包（``blocks.items`` 里是全部 133 项，一项不少）
    select   ->  plan 的 ``blocks`` 段：只存 {key, on}
    render   ->  正式报告（``blocks.items`` 里只剩用户要的那些）

三条设计：

* **原始内容永远在候选包里**，plan 只存开关 —— 所以「取消勾选」不会丢数据，
  再勾回来还是那一份，不需要重新分析。
* **默认值属于规格，不属于 plan**：``defaultOn`` 写在 ``BLOCK_SPECS`` 里，
  没有 plan 记录时按它走。plan 里记下来的都是「用户明确表过态的那些」，
  所以将来改了默认值，用户表过态的选择不会被悄悄改掉。
* **本模块不改报告的任何别的位置**：不新增顶层键，不碰 leaderboards，
  不碰 meta。``apply()`` 没有要改的东西时返回入参本身（同对象）。
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Tuple

from ..core.insights import REGISTRY, spec_of
from ..core.insights.meta import DOMAIN_IDS
from ..core.insights.units import UNIT_BY_ID, UNIT_IDS, as_dicts as _unit_rows

#: 域 -> 中文名。取舍页按这个分组显示（顺序就是 DOMAIN_IDS 的顺序）。
DOMAIN_NAMES: Dict[str, str] = {
    "time": "时间作息",
    "msg": "消息行为",
    "social": "社交网络",
    "word": "语言文本",
    "media": "媒体文件",
    "topic": "话题语义",
    "life": "生命周期",
    "rel": "关系情感",
    "rec": "极端纪录",
    "cmp": "对比排名",
    "person": "行为画像",
    "play": "可玩性",
    "struct": "结构统计",
    "hist": "群史考古",
    "cross": "跨维度",
    "qa": "数据质量",
}

#: 默认不进报告的域（§1.12.6 的 K / P / Q 三组「试验档」）。
#:
#: * struct（结构统计 9 项）：基尼 / 帕累托 / 熵这类结构指标，看的人少，
#:   但取舍页要能看到并手动打开。
#: * cross（跨维度 11 项）：交叉分析，结论多但证据链长。
#: * qa（数据质量 6 项）：这些是给「这份导出有没有问题」用的检查项，
#:   不是群友想看的年报告内容。
DEFAULT_OFF_DOMAINS: Tuple[str, ...] = ("struct", "cross", "qa")

#: plan 里最多记多少条（133 项 × 余量）。防一份手改坏的 plan 撑爆内存。
MAX_BLOCKS = 400

#: 一项的 key 长度上限（与 plans.MAX_KEY_CHARS 同口径）。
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
                    #: 设计单元（原语 × 展示形态，18 个之一）。模板的 featured/accepts
                    #: 认的是它，不是原语 —— 同一个 rank 有 6 种形态，只认原语区分不出来。
                    "designUnit": spec.design_unit,
                    "defaultOn": domain not in DEFAULT_OFF_DOMAINS,
                }
            )
    return rows


#: 全部分析项的规格行（顺序 = 取舍页的推荐顺序）。
BLOCK_SPECS: List[Dict[str, Any]] = _spec_rows()

SPEC_BY_KEY: Dict[str, Dict[str, Any]] = {row["key"]: row for row in BLOCK_SPECS}

#: 清单顺序的 key 列表。plan 里没有 order 概念（排序归模板），所以只有顺序。
BLOCK_KEYS: Tuple[str, ...] = tuple(row["key"] for row in BLOCK_SPECS)


def block_keys() -> List[str]:
    """全部 key（清单顺序）。"""

    return list(BLOCK_KEYS)


def default_on(key: str) -> bool:
    """这一项的默认开关。认不出来的 key 默认开（宁可多给，不要静默丢）。"""

    spec = SPEC_BY_KEY.get(str(key))
    if spec is None:
        return True
    return bool(spec["defaultOn"])


def block_keys_from(report: Mapping[str, Any]) -> List[str]:
    """从一份报告 / 候选包里取 blocks 的 key 顺序。

    取的是报告自己记的 ``order``，不是 BLOCK_KEYS —— 报告里没有的项
    （比如这份群一条表情都没有时的表情项）不该被 plan 重新发明出来。
    """

    block = report.get("blocks")
    if not isinstance(block, dict):
        return []
    order = block.get("order")
    if not isinstance(order, list):
        items = block.get("items")
        return [str(key) for key in items.keys()] if isinstance(items, dict) else []
    return [str(key) for key in order]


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
                "defaultOn": domain not in DEFAULT_OFF_DOMAINS,
                "count": len(rows),
            }
        )
    return out


def describe() -> Dict[str, Any]:
    """``GET /api/blocks`` 的响应体：规格表 + 域分组。

    取舍页只靠这一份渲染，前端不硬编码任何分析项（加一项只改 Python 清单）。
    """

    return {
        "version": 1,
        "domains": domains(),
        #: 18 个设计单元的全集 —— 取舍页据此判断「当前模板吃不吃这一项」，
        #: 模板 manifest 的 featured / accepts 用的就是这里的 id。
        "units": [dict(row) for row in _unit_rows()],
        "items": [dict(row) for row in BLOCK_SPECS],
    }


def _clean_key(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    text = value.strip()
    if not text or len(text) > MAX_KEY_CHARS:
        return ""
    return text


def normalize_blocks(payload: Any) -> List[Dict[str, Any]]:
    """把前端送进来的任意形状裁成 plan 的 ``blocks`` 段。

    接受：``[{"key":..., "on":...}]`` / ``{"blocks":[...]}`` /
    ``{"time.rhythm": false, ...}`` 三种写法。只留 key 与 on 两个字段，
    认不出来的 key 直接丢（「记住上次选择」靠这条：上一轮有的项这一轮没了）。
    """

    raw: List[Any]
    if isinstance(payload, list):
        raw = list(payload)
    elif isinstance(payload, dict):
        block = payload.get("blocks")
        if isinstance(block, list):
            raw = list(block)
        elif isinstance(block, dict):
            raw = [dict(value, key=key) if isinstance(value, dict) else {"key": key, "on": value}
                   for key, value in block.items()]
        else:
            raw = [{"key": key, "on": value} for key, value in payload.items()]
    else:
        return []

    out: List[Dict[str, Any]] = []
    used: Dict[str, int] = {}
    for item in raw:
        if not isinstance(item, dict):
            continue
        key = _clean_key(item.get("key"))
        if not key or key not in SPEC_BY_KEY:
            continue
        on = item.get("on")
        enabled = default_on(key) if on is None else bool(on)
        entry = {"key": key, "on": enabled}
        if key in used:
            out[used[key]] = entry
        else:
            used[key] = len(out)
            out.append(entry)
        if len(out) >= MAX_BLOCKS:
            break
    return out


def _overrides(plan: Optional[Mapping[str, Any]]) -> Dict[str, bool]:
    """plan 里的项级开关。认不出来的 key 一律忽略。"""

    if not isinstance(plan, Mapping):
        return {}
    blocks_plan = plan.get("blocks")
    if not isinstance(blocks_plan, list):
        return {}
    out: Dict[str, bool] = {}
    for spec in blocks_plan:
        if not isinstance(spec, dict):
            continue
        key = _clean_key(spec.get("key"))
        if not key or key not in SPEC_BY_KEY:
            continue
        on = spec.get("on")
        out[key] = default_on(key) if on is None else bool(on)
    return out


def apply(
    report: Mapping[str, Any],
    plan: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """把项级开关套到一份（已经渲染好的）报告上，返回新 dict。

    纯函数：不抛异常、不改入参。没有要改的东西就原样返回入参本身（同对象）——
    与 ``plans.apply_plan`` 同一条约定，测试拿 ``is`` 断言这条。

    只动 ``report["blocks"]`` 的 ``items`` / ``order``：不新增顶层键、
    不碰 meta、不碰 leaderboards。
    """

    source = report.get("blocks")
    if not isinstance(source, Mapping):
        return report  # type: ignore[return-value]
    items = source.get("items")
    order = source.get("order")
    if not isinstance(items, Mapping) or not isinstance(order, (list, tuple)):
        return report  # type: ignore[return-value]

    overrides = _overrides(plan)
    drop = set()
    for key in items.keys():
        text = str(key)
        if not overrides.get(text, default_on(text)):
            drop.add(text)
    if not drop:
        return report  # type: ignore[return-value]

    block = dict(source)
    block["items"] = {key: value for key, value in items.items() if str(key) not in drop}
    block["order"] = [key for key in order if str(key) not in drop]
    result = dict(report)
    result["blocks"] = block
    return result


def counts(report: Mapping[str, Any]) -> Dict[str, int]:
    """读一份报告里 blocks 的条数（导出摘要与冒烟用）。"""

    block = report.get("blocks")
    if not isinstance(block, Mapping):
        return {"blocks": 0}
    items = block.get("items")
    return {"blocks": len(items) if isinstance(items, Mapping) else 0}
