# -*- coding: utf-8 -*-
"""分析项的取舍（blocks）—— 项级 / 行级 / 值级三层都在这里。

三层取舍的物理落点：

    analyze  ->  候选包（``blocks.items`` 里是全部分析项，一项不少）
    select   ->  plan 的 ``blocks`` 段：``{key, on, order, title, unit, drop, pin, cells}``
    render   ->  正式报告（``blocks.items`` 里只剩用户要的那些，且已按覆写改过）

四条设计：

* **原始内容永远在候选包里**，plan 只存覆写 —— 所以「取消勾选」不会丢数据，
  再勾回来还是那一份，不需要重新分析。
* **默认值属于规格，不属于 plan**：``defaultOn`` 写在 ``BLOCK_SPECS`` 里，
  没有 plan 记录时按它走。plan 里记下来的都是「用户明确表过态的那些」，
  所以将来改了默认值，用户表过态的选择不会被悄悄改掉。
* **值级只放行 name 与 display**：数值（value）永远不许被 plan 碰到，否则
  「改个显示」就悄悄变成了「改数据」。这条与 ``plans.CELL_FIELDS`` 同源。
* **本模块不改报告的任何别的位置**：不新增顶层键，不碰 meta。
  ``apply()`` 没有要改的东西时返回入参本身（同对象）。

行级与值级按**行主键**寻址。人物的取法与 ``plans._row_key`` 同一条退化链
（``sender_key → uin → name``），因为隐私档 share/public 下 uin 会被抹空、
sender_key 也一并清空（tests/test_privacy.py 钉住了这条），那时行上唯一还
稳定的是假名。非人物行（分布桶 / 序列点 / 日历格 / 词云词）没有这三个字段，
所以退化链在后面多接了三档 ``key → label → word → x``，按它们各自的稳定字段
寻址。``cells`` 只放行 ``name`` / ``label`` / ``display``，``value`` 永远不许被
plan 碰到 —— 否则「改个显示」就悄悄变成了「改数据」。
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from ..core.insights import REGISTRY, spec_of
from ..core.insights.registry import DEFAULT_OFF_DOMAINS, DOMAIN_IDS, DOMAIN_NAMES, ITEM_BY_ID
from ..core.insights.units import UNIT_BY_ID, UNIT_IDS, as_dicts as _unit_rows

#: plan 里最多记多少条（分析项数 × 余量）。防一份手改坏的 plan 撑爆内存。
MAX_BLOCKS = 400

#: 一项的 key 长度上限（与 plans.MAX_KEY_CHARS 同口径）。
MAX_KEY_CHARS = 64

#: 值级允许覆写的字段白名单。``value`` 不在这里，永远不在。
#: ``label`` 是词云 / 分布桶 / 键值榜的显示名（它们没有 name 字段）。
CELL_FIELDS = ("name", "label", "display")

#: 标题 / 单位 / 单元格文本的长度上限（用户手打进来的东西）。
MAX_TITLE_CHARS = 60
MAX_CELL_CHARS = 120
MAX_ROWS = 20000

#: 各原语里「承载行」的键。项级取舍要知道改哪一段，行级取舍才知道找哪一行。
#: 不在这里的原语（stat / record / compare / meta / pairs）没有可寻址的单行，
#: 只支持榜级（标题 / 单位）与项级开关 —— 配对榜的一行是两个人，用单个 key
#: 寻址会有歧义，宁可不支持也不做半个。
ROW_SLOTS: Dict[str, Tuple[str, ...]] = {
    "rank": ("rows",),
    "person": ("rows",),
    "dist": ("bins",),
    "series": ("points",),
    "calendar": ("cells",),
    "cloud": ("words",),
    "graph": ("nodes",),
}

#: 一行的「plan 地址」字段，按优先级从高到低。前三档与 plans._row_key 逐字一致，
#: 后三档是给非人物行（分布桶 / 词云 / 日历）用的。
ROW_KEY_FIELDS = ("key", "sender_key", "uin", "name", "label", "word", "x")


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


def _clean_text(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    text = value.strip()
    if not text:
        return ""
    return text[:limit]


def _string_list(value: Any, limit: int = MAX_ROWS) -> List[str]:
    """一串行主键（drop / pin）。去重、截长、上限。"""
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return []
    out: List[str] = []
    seen = set()
    for item in value:
        text = _clean_text(item, MAX_KEY_CHARS)
        if not text or text in seen:
            continue
        seen.add(text)
        out.append(text)
        if len(out) >= limit:
            break
    return out


def _cells(value: Any) -> Dict[str, Dict[str, str]]:
    """值级覆写：``{行主键: {name?, label?, display?}}``。

    只认 ``CELL_FIELDS`` 三个字段 —— ``value`` 不在里面，永远不在。
    """
    if not isinstance(value, dict):
        return {}
    out: Dict[str, Dict[str, str]] = {}
    for raw_key, raw_cell in value.items():
        row_key = _clean_text(raw_key, MAX_KEY_CHARS)
        if not row_key or not isinstance(raw_cell, dict):
            continue
        cell: Dict[str, str] = {}
        for field in CELL_FIELDS:
            text = _clean_text(raw_cell.get(field), MAX_CELL_CHARS)
            if text:
                cell[field] = text
        if cell:
            out[row_key] = cell
        if len(out) >= MAX_ROWS:
            break
    return out


def _normalize_one(item: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """把一条 plan 里的 blocks 条目裁成规范形状。

    ``on`` 总是写（它有默认值，不写等于没说）；其余覆写字段（order / title /
    unit / drop / pin / cells）**只有用户真的给了才写** —— 与
    ``plans._normalize_board`` 同一条规矩：不给就不写，免得「只改了个标题」
    把顺序也一起固定下来。
    """
    key = _clean_key(item.get("key"))
    if not key or key not in SPEC_BY_KEY:
        return None

    on = item.get("on")
    entry: Dict[str, Any] = {"key": key, "on": default_on(key) if on is None else bool(on)}

    order = item.get("order")
    if isinstance(order, (int, float)) and not isinstance(order, bool):
        entry["order"] = int(order)

    title = _clean_text(item.get("title"), MAX_TITLE_CHARS)
    if title:
        entry["title"] = title

    unit = _clean_text(item.get("unit"), MAX_TITLE_CHARS)
    if unit:
        entry["unit"] = unit

    for field in ("drop", "pin"):
        values = _string_list(item.get(field))
        if values:
            entry[field] = values

    cells = _cells(item.get("cells"))
    if cells:
        entry["cells"] = cells

    return entry


def normalize_blocks(payload: Any) -> List[Dict[str, Any]]:
    """把前端送进来的任意形状裁成 plan 的 ``blocks`` 段。

    接受：``[{"key":..., "on":...}]`` / ``{"blocks":[...]}`` /
    ``{"time.rhythm": false, ...}`` 三种写法。``on`` 总会写，其余覆写字段
    （order / title / unit / drop / pin / cells）只在给了才写。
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
        elif payload and all(isinstance(value, dict) for value in payload.values()):
            #: 裸的 key -> 覆写 字典（前端「只记住改过的那几项」时就是这个形状）。
            #: 不能当成 key -> on 处理：那会把 {"title": ...} 整个当成 True。
            raw = [dict(value, key=key) for key, value in payload.items()]
        else:
            raw = [{"key": key, "on": value} for key, value in payload.items()]
    else:
        return []

    out: List[Dict[str, Any]] = []
    used: Dict[str, int] = {}
    for item in raw:
        if not isinstance(item, dict):
            continue
        entry = _normalize_one(item)
        if entry is None:
            continue
        key = entry["key"]
        if key in used:
            out[used[key]] = entry
        else:
            used[key] = len(out)
            out.append(entry)
        if len(out) >= MAX_BLOCKS:
            break
    return out


def _overrides(plan: Optional[Mapping[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """plan 里的项级覆写，按 key 索引。认不出来的 key 一律忽略。"""

    if not isinstance(plan, Mapping):
        return {}
    blocks_plan = plan.get("blocks")
    if not isinstance(blocks_plan, list):
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    for spec in blocks_plan:
        if not isinstance(spec, dict):
            continue
        entry = _normalize_one(spec)
        if entry is None:
            continue
        out[entry["key"]] = entry
    return out


def _order_keys(keys: Sequence[str], overrides: Mapping[str, Mapping[str, Any]]) -> List[str]:
    """按 plan 的**显式** order 重排；没写 order 的项保持报告里的原顺序。

    只有带数值 order 的条目才参与重排。没写 order 的（比如只改了标题、只删了
    一行）一律留在原位 —— 早先的实现在这种情况下会给它补一个序号塞进 head，
    于是「改个标题」就把这一项拽到报告第一位（用户真的踩到过）。
    """
    order: Dict[str, float] = {}
    for key, spec in overrides.items():
        raw = spec.get("order")
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            continue
        order[key] = float(raw)
    if not order:
        return list(keys)
    tail = [key for key in keys if key not in order]
    head = sorted([key for key in keys if key in order], key=lambda key: (order[key], key))
    return head + tail


def _row_key(row: Mapping[str, Any]) -> str:
    """一行的「plan 地址」。

    前三档（sender_key / uin / name）与 ``plans._row_key`` 逐字一致 —— 人物行
    在私密档用 uin、在匿名档用假名，两处必须同一套，否则取舍页点的那一行在
    导出时找不到。后几档（label / word / x）是给非人物行用的：分布桶与日历格
    用 ``x``、词云用 ``word``。
    """

    for field in ROW_KEY_FIELDS:
        value = row.get(field)
        if isinstance(value, str) and value:
            return value
    return ""


def _apply_rows(
    payload: Dict[str, Any],
    prim: str,
    spec: Mapping[str, Any],
) -> bool:
    """行级 + 值级：删行 / 置顶 / 改格。返回是否真的改过。"""
    drop_keys = spec.get("drop") or ()
    pin_keys = spec.get("pin") or ()
    cells = spec.get("cells") or {}
    if not drop_keys and not pin_keys and not cells:
        return False

    slot = None
    for name in ROW_SLOTS.get(prim, ()):
        value = payload.get(name)
        if isinstance(value, list):
            slot = name
            break
    if slot is None:
        return False
    rows = payload[slot]

    drop_set = set(drop_keys)
    pin_list = list(pin_keys)

    kept: List[Any] = []
    pinned: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            kept.append(row)
            continue
        row_key = _row_key(row)
        if row_key and row_key in drop_set:
            continue
        cell = cells.get(row_key) if row_key else None
        if cell:
            merged = dict(row)
            merged.update(cell)
            row = merged
        if row_key and row_key in pin_list:
            pinned[row_key] = row
            continue
        kept.append(row)

    #: 置顶按 plan 里给的先后排（不是按原来的名次），否则「拖到前面」等于没拖。
    head = [pinned[key] for key in pin_list if key in pinned]
    new_rows = head + kept
    if len(new_rows) == len(rows) and all(
        new_rows[index] == rows[index] for index in range(len(rows))
    ):
        return False

    #: 重排名次：删行会让后面的人往前挪，名次是派生值不是原始值。
    #:
    #: 这里必须逐行复制 —— new_rows 里的 dict 就是入参那一份的行对象（浅拷贝
    #: 只复制了列表，没复制元素），原地写 rank 会把调用方报告里的名次一起改掉。
    #: apply() 是纯函数，入参一个字节都不许动。
    ranked: List[Any] = []
    for index, row in enumerate(new_rows):
        if isinstance(row, dict):
            row = dict(row)
            if "rank" in row:
                row["rank"] = index + 1
        ranked.append(row)
    payload[slot] = ranked
    return True


def _apply_block(
    entry: Mapping[str, Any],
    spec: Mapping[str, Any],
) -> Tuple[Dict[str, Any], bool]:
    """单条分析项套用：标题 / 单位 / 删行 / 置顶 / 改格。

    返回 ``(新条目, 是否改过)``。标题与单位落在**条目**上（不是 payload 上）：
    条目是「这一项在报告里长什么样」的唯一载体，payload 是原始数据。
    """
    out = dict(entry)
    changed = False

    title = spec.get("title")
    if title:
        out["title"] = title
        changed = True
    unit = spec.get("unit")
    if unit:
        out["unit"] = unit
        changed = True

    payload = out.get("payload")
    if isinstance(payload, dict):
        prim = str(payload.get("prim") or out.get("prim") or "")
        fresh = dict(payload)
        if _apply_rows(fresh, prim, spec):
            out["payload"] = fresh
            changed = True

    return out, changed


def apply(
    report: Mapping[str, Any],
    plan: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """把项级 / 行级 / 值级覆写套到一份（已经渲染好的）报告上，返回新 dict。

    纯函数：不抛异常、不改入参。没有要改的东西就原样返回入参本身（同对象）——
    与 ``plans.apply_plan`` 同一条约定，测试拿 ``is`` 断言这条。

    只动 ``report["blocks"]`` 的 ``items`` / ``order``：不新增顶层键、不碰 meta。
    """

    source = report.get("blocks")
    if not isinstance(source, Mapping):
        return report  # type: ignore[return-value]
    items = source.get("items")
    order = source.get("order")
    if not isinstance(items, Mapping) or not isinstance(order, (list, tuple)):
        return report  # type: ignore[return-value]

    overrides = _overrides(plan)

    kept: Dict[str, Any] = {}
    changed = False
    for key, entry in items.items():
        text = str(key)
        spec = overrides.get(text)
        enabled = spec["on"] if spec else default_on(text)
        if not enabled:
            changed = True
            continue
        if not spec or not isinstance(entry, Mapping):
            kept[key] = entry
            continue
        fresh, touched = _apply_block(entry, spec)
        kept[key] = fresh
        if touched:
            changed = True

    kept_order = [str(key) for key in order if str(key) in kept]
    #: 重排：显式 order 的项排前（按 plan 给的先后），其余保持报告原顺序。
    #: 过滤与重排一起做 —— 被关掉的项不能留在 order 里，否则前端按 order
    #: 遍历时会取到不存在的 item。
    new_order = _order_keys(kept_order, overrides)
    if new_order != [str(key) for key in order]:
        #: 只排了个序（没删项、没改字）也算改过 —— 否则 apply 会原样返回入参，
        #: 用户的拖动就白做了。
        changed = True

    if not changed:
        return report  # type: ignore[return-value]

    block = dict(source)
    block["items"] = kept
    block["order"] = new_order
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
