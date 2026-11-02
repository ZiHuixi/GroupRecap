"""取舍计划（plan）的读写与套用。

三段流水线的中间那一段：

    analyze  ->  data/candidates/<rid>/candidates.json + avatars/*.webp
    select   ->  data/plans/<rid>.json          # 用户每次勾选 / 改字就写一次
    render   ->  data/reports/<rid>.json        # 只有点「导出」才写

plan 只存**覆写字段**，不存快照：原始值永远在候选包里。删掉 plan 等于什么都没
选过（全量导出，也就是 v2 的行为）—— 所以 read_plan 读到坏 JSON 也返回 None，
而不是抛异常：一份读不出来的取舍偏好不该让整份报告打不开。

plan 的结构（version 1）：

    {
      "version": 1,
      "boards": [
        {"key": "talkative",          # 候选包里的榜 key
         "on": true,                  # 榜级：这个榜要不要
         "order": 1,                  # 榜级：排第几
         "title": "",                 # 榜级：标题覆写（空串 = 用默认标题）
         "unit": "",                  # 榜级：单位覆写（空串 = 用默认单位）
         "drop": ["10001"],           # 行级：删掉这些 sender_key
         "pin": ["10002"],            # 行级：把这几个提到最前
         "cells": {                   # 值级：直接改那一格显示什么
           "10001": {"name": "老王", "display": "4,363 条"}
         }}
      ],
      "blocks": [                   # 项级：这一项分析项要不要（v1 只有开与关）
        {"key": "time.rhythm", "on": false}
      ]
    }

值级只放行 name 与 display 两个字段 —— 数值（value）永远不许被 plan 碰到，
否则「改个显示」就悄悄变成了「改数据」。

行级与值级只作用于**带 sender_key 的行**（entries 型榜：话痨、夜猫子……）。
items 型四个榜（接龙 / 复读 / 梗 / 单文件最大）的行没有 sender_key，v1 只支持
榜级（on / order / title / unit）。文档里写清楚了，别指望这里偷偷支持。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence

from . import blocks as blocks_module

#: plan 文件名后缀。plan 是「一个 report 一份」，所以是 <rid>.json 而不是目录。
PLAN_FILE_SUFFIX = ".json"

#: 结构版本。将来加减字段时用它判断要不要迁移。
PLAN_VERSION = 1

#: 值级允许覆写的字段白名单。value 不在这里，永远不在。
CELL_FIELDS = ("name", "display")

#: 各类文本的长度上限。plan 是用户手打进来的东西，不设上限等于把 UI 的
#: textarea 直接接到渲染层。
MAX_TITLE_CHARS = 60
MAX_CELL_CHARS = 120
MAX_KEY_CHARS = 64
MAX_ROWS = 20000
MAX_CELL_ROWS = 20000


def plan_path(root: Path, report_id: str) -> Path:
    """<data>/plans/<report_id>.json。

    必须与 api.reports.delete_report 里的清理路径一致
    （_unlink_quietly(paths.plans / (report_id + ".json"))），否则删报告会留下
    孤儿 plan，下一个同 id 的分析会继承上一份的取舍。
    """
    return Path(root) / (str(report_id) + PLAN_FILE_SUFFIX)


def read_plan(root: Path, report_id: str) -> Optional[Dict[str, object]]:
    """读回 plan。不存在、读不动、坏 JSON 一律返回 None。

    与 read_candidate 的语义刻意不同：候选包丢了是 404（没东西可选），
    plan 丢了只是「没改过」，照常按全量导出。
    """
    path = plan_path(root, report_id)
    try:
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    return payload


def write_plan(root: Path, report_id: str, payload: Mapping[str, object]) -> Path:
    """把（已经 normalize 过的）plan 写盘，返回路径。

    先写 .tmp 再 os.replace：取舍界面每改一次字就写一次，被人中途关掉进程时
    不能留下半份 JSON —— 那份会被下一次 read_plan 当成坏文件丢掉，用户白改。
    """
    target = plan_path(root, report_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    temp = target.with_name(target.name + ".tmp")
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, target)
    return target


def remove_plan(root: Path, report_id: str) -> bool:
    """删掉 plan。删不掉返回 False，不抛。"""
    path = plan_path(root, report_id)
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    except OSError:
        return False
    return True


def board_keys_from(report: Mapping[str, object]) -> List[str]:
    """从一份报告 / 候选包里取榜的 key 顺序。

    这就是「推荐顺序」：候选包里的顺序与正式报告完全一致（同一套 build_report），
    所以第一次进取舍界面时 plan 全空、顺序与现在一样。
    """
    boards = report.get("leaderboards")
    if not isinstance(boards, dict):
        return []
    return [str(key) for key in boards.keys()]


def normalize_plan(
    payload: object,
    board_keys: Sequence[str] = (),
    block_keys: Sequence[str] = (),
) -> Dict[str, object]:
    """把前端送进来的任意形状裁成 v1 plan。

    做四件事：
    * 认不出来的榜 key 直接丢（「记住上次选择」靠这条：上一轮的榜这一轮没了）
    * order 缺失就按候选包顺序补，保证顺序永远是确定的
    * drop / pin / cells 只留字符串与白名单字段，值截断
    * 全空的榜条目丢掉 —— 别在 plan 里存一堆没有任何覆写的空壳
    """
    specs = _board_specs(payload)
    known = [str(key) for key in board_keys]
    seen: Dict[str, float] = {key: index for index, key in enumerate(known)}
    result: List[Dict[str, object]] = []
    used: Dict[str, int] = {}

    for position, raw in enumerate(specs):
        if not isinstance(raw, dict):
            continue
        key = _clean_text(raw.get("key"), MAX_KEY_CHARS)
        if not key or len(key) > MAX_KEY_CHARS:
            continue
        if known and key not in seen:
            continue
        entry = _normalize_board(key, raw, position, seen)
        if entry is None:
            continue
        if key in used:
            #: 同一个 key 出现两次：后者覆盖前者，但保留第一次的位置。
            result[used[key]] = entry
        else:
            used[key] = len(result)
            result.append(entry)

    #: 显式给过 order 的按它排在最前，没给过的按候选包顺序跟在后面 —— 这样
    #: 「拖动一个榜到第一位」不会把所有没拖过的榜挤成随机顺序。
    #:
    #: 关键：**只有显式 order 才写进 plan**。曾经这里给没排序的榜也补一个
    #: 序号并统一重编号成 1..n，结果是「只改了一个榜的标题」也会带着 order=1
    #: 落盘，导出时 apply_plan 把它当成「用户要它排第一」拽到榜单一最前面
    #: （24 个榜里改了第 4 个，导出后它跑到第 1 位）。没排序就是没排序，
    #: 不替用户发明顺序。
    base_index = {key: index for index, key in enumerate(known)}
    explicit: List[Dict[str, object]] = []
    implicit: List[Dict[str, object]] = []
    for item in result:
        if item.pop("_explicit", False):
            explicit.append(item)
        else:
            implicit.append(item)
    explicit.sort(key=lambda item: (int(item["order"]), base_index.get(str(item["key"]), 0)))
    implicit.sort(key=lambda item: base_index.get(str(item["key"]), len(base_index)))
    ordered = explicit + implicit

    result_plan: Dict[str, object] = {"version": PLAN_VERSION, "boards": ordered}
    #: 与榜同一套「认不出来的就丢」：候选包里没有的项（这一轮没算出来）不该被
    #: plan 重新发明出来。block_keys 为空（读不到候选包）时退化成只做形状裁剪。
    known_blocks = set(str(key) for key in block_keys)
    blocks_plan = [
        entry
        for entry in blocks_module.normalize_blocks(payload)
        if not known_blocks or entry["key"] in known_blocks
    ]
    if blocks_plan:
        #: 没有项级取舍就不写这个键 —— 空 plan 的规范形状是 {"version","boards"}，
        #: 测试拿它做等值断言（tests/test_plans.py）。
        result_plan["blocks"] = blocks_plan
    return result_plan


def apply_plan(
    report: Mapping[str, object],
    plan: Optional[Mapping[str, object]],
) -> Dict[str, object]:
    """把 plan 套到一份（已经渲染好的）报告上，返回新 dict。

    纯函数：不抛异常、不改入参。plan 为空就原样返回入参本身（等价 v2 全量）。
    不新增顶层键、不动 meta.top_n —— 顶层 8 键是钉死在测试里的契约。

    两段各自可缺省：只给 ``boards``（榜级取舍）、只给 ``blocks``（项级取舍）、
    两段都给、都不给。**哪一段都没改动就返回入参本身（同对象）** —— 调用方与
    测试都靠 ``is`` 判断「这份 plan 有没有真的动过东西」。

    项级那一层即使 plan 为空也要走一遍：``struct`` / ``cross`` / ``qa`` 三组
    「试验档」的默认值是关，默认值属于规格、不属于 plan（见 app/render/blocks.py）。
    所以「没给 plan」不等于「133 项全上」。
    """

    result: Mapping[str, object] = report
    boards_plan = plan.get("boards") if isinstance(plan, Mapping) else None
    if isinstance(boards_plan, list) and boards_plan:
        result = _apply_boards(result, boards_plan)
    result = blocks_module.apply(result, plan)
    return result  # type: ignore[return-value]


def _apply_boards(
    report: Mapping[str, object],
    boards_plan: Sequence[object],
) -> Mapping[str, object]:
    """榜级 / 行级 / 值级取舍。没有可套的东西就返回入参本身。"""
    source = report.get("leaderboards")
    if not isinstance(source, dict):
        return report

    spec_by_key: Dict[str, Mapping[str, object]] = {}
    for spec in boards_plan:
        if isinstance(spec, dict):
            key = _clean_text(spec.get("key"), MAX_KEY_CHARS)
            if key:
                spec_by_key[key] = spec
    if not spec_by_key:
        return report

    out: Dict[str, object] = {}
    for key, board in source.items():
        spec = spec_by_key.get(str(key))
        if spec is None:
            out[str(key)] = board
            continue
        if spec.get("on") is False:
            continue
        out[str(key)] = _apply_board(str(key), board, spec)

    ordered = _order_keys(list(out.keys()), boards_plan)
    result = dict(report)
    result["leaderboards"] = {key: out[key] for key in ordered if key in out}
    return result


def _row_key(row: Mapping[str, object]) -> str:
    """一行的「plan 地址」：优先 sender_key，退化到 uin，最后退化到 name。

    为什么不只用 sender_key：隐私档 share/public 下 apply_privacy 会把 uin 抹成
    空、sender_key 也一并清空（tests/test_privacy.py:133 钉住了这条）。这时行上
    唯一还稳定的是假名（群友 01…），plan 只能按它寻址。候选包在分析时一次性写
    死、导出时只读同一份，所以这个假名在整个取舍周期内不会变。

    私密档（默认）下 sender_key 就是 uin，永远命中第一档，行为与只用 sender_key
    完全一致。
    """

    for field in ('sender_key', 'uin', 'name'):
        value = row.get(field)
        if isinstance(value, str) and value:
            return value
    return ""


def _apply_board(
    key: str,
    board: object,
    spec: Mapping[str, object],
) -> object:
    """单榜套用：标题 / 单位 / 删行 / 置顶 / 改格。"""
    if not isinstance(board, dict):
        return board
    out = dict(board)

    title = _clean_text(spec.get("title"), MAX_TITLE_CHARS)
    if title:
        out["title"] = title
        #: 只有「用户真的改过标题」才打这个标记：前端据此决定显示 plan 里的标题，
        #: 还是回退到自己的趣味名（话痨榜 / 长文王）。后端出的 title 现在是中性
        #: label（「按消息条数」），拿去当展示名太素了。
        out["customTitle"] = True
    unit = _clean_text(spec.get("unit"), MAX_TITLE_CHARS)
    if unit:
        out["unit"] = unit

    entries = out.get("entries")
    if not isinstance(entries, list) or not entries:
        #: items 型（接龙 / 复读 / 梗 / 单文件最大）只到榜级为止。
        return out

    drop = set(_string_list(spec.get("drop")))
    pin = _string_list(spec.get("pin"))
    cells = _cells(spec.get("cells"))

    rows: List[object] = []
    for row in entries:
        if not isinstance(row, dict):
            rows.append(row)
            continue
        row_key = _row_key(row)
        if row_key and row_key in drop:
            continue
        #: 复制一份：下面要改 rank，不能改到候选包的行对象上 —— apply_plan 是
        #: 纯函数，同一次请求里可能拿同一份候选包导出两次。
        rows.append(dict(row))

    if pin:
        weight: Dict[str, int] = {}
        for index, row_key in enumerate(pin):
            weight.setdefault(row_key, index)
        head = []
        tail = []
        for row in rows:
            if isinstance(row, dict) and _row_key(row) in weight:
                head.append(row)
            else:
                tail.append(row)
        head.sort(key=lambda row: weight.get(_row_key(row), 0))
        rows = head + tail

    if cells:
        patched: List[object] = []
        for row in rows:
            if not isinstance(row, dict):
                patched.append(row)
                continue
            cell = cells.get(_row_key(row))
            if not cell:
                patched.append(row)
                continue
            merged = dict(row)
            merged.update(cell)
            patched.append(merged)
        rows = patched

    for index, row in enumerate(rows):
        if isinstance(row, dict):
            row["rank"] = index + 1

    out["entries"] = rows
    return out


def _order_keys(keys: Sequence[str], boards_plan: Sequence[object]) -> List[str]:
    """按 plan 的**显式** order 重排榜；其余榜保持它们在报告里的原顺序。

    只有带数值 order 的 spec 才参与重排。没写 order 的 spec（比如只改了标题、
    只删了一行）一律留在原位 —— 旧实现会给它补一个 len(order)+1 塞进 head，
    于是「改个标题」会把这个榜拽到第一位。
    """
    order: Dict[str, float] = {}
    for spec in boards_plan:
        if not isinstance(spec, dict):
            continue
        key = _clean_text(spec.get("key"), MAX_KEY_CHARS)
        if not key:
            continue
        raw = spec.get("order")
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            continue
        order.setdefault(key, float(raw))
    if not order:
        #: 一条显式 order 都没有：原顺序就是最终顺序。
        return list(keys)
    tail = [key for key in keys if key not in order]
    head = sorted([key for key in keys if key in order], key=lambda key: (order[key], key))
    return head + tail


def _board_specs(payload: object) -> List[object]:
    """把几种可接受的写法摊平成「榜条目列表」。

    接受：{"version":1,"boards":[...]}、{"boards":[{...}]}、直接给列表、
    以及 {"talkative": {...}} 这种按 key 索引的字典。
    """
    if isinstance(payload, list):
        return list(payload)
    if not isinstance(payload, dict):
        return []
    boards = payload.get("boards")
    if isinstance(boards, list):
        return list(boards)
    if isinstance(boards, dict):
        return [dict(value, key=key) if isinstance(value, dict) else value for key, value in boards.items()]
    #: 裸的 key -> 覆写 字典
    if payload and all(isinstance(value, dict) for value in payload.values()):
        return [dict(value, key=key) for key, value in payload.items()]
    return []


def _normalize_board(
    key: str,
    raw: Mapping[str, object],
    position: int,
    known: Mapping[str, float],
) -> Optional[Dict[str, object]]:
    on = raw.get("on")
    enabled = True if on is None else bool(on)
    raw_order = raw.get("order")
    explicit = isinstance(raw_order, (int, float)) and not isinstance(raw_order, bool)
    order = float(raw_order) if explicit else float(known.get(key, position))

    title = _clean_text(raw.get("title"), MAX_TITLE_CHARS)
    unit = _clean_text(raw.get("unit"), MAX_TITLE_CHARS)
    drop = _string_list(raw.get("drop"))
    pin = _string_list(raw.get("pin"), limit=MAX_ROWS)
    cells = _cells(raw.get("cells"))

    if enabled and not explicit and not title and not unit and not drop and not pin and not cells:
        #: 什么都没覆写：不必存（显式 order 本身也算一条覆写）。
        return None
    entry: Dict[str, object] = {
        "key": key,
        "on": enabled,
        "title": title,
        "unit": unit,
        "drop": drop,
        "pin": pin,
        "cells": cells,
        "_explicit": explicit,
    }
    if explicit:
        #: 没排过序的榜**不写** order（见 normalize_plan 的说明）。
        entry["order"] = int(order)
    return entry


def _clean_text(value: object, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    text = value.strip()
    if not text:
        return ""
    return text[:limit]


def _string_list(value: object, limit: int = MAX_ROWS) -> List[str]:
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


def _cells(value: object) -> Dict[str, Dict[str, str]]:
    if not isinstance(value, dict):
        return {}
    out: Dict[str, Dict[str, str]] = {}
    for raw_key, raw_cell in value.items():
        sender_key = _clean_text(raw_key, MAX_KEY_CHARS)
        if not sender_key or not isinstance(raw_cell, dict):
            continue
        cell: Dict[str, str] = {}
        for field in CELL_FIELDS:
            text = _clean_text(raw_cell.get(field), MAX_CELL_CHARS)
            if text:
                cell[field] = text
        if cell:
            out[sender_key] = cell
        if len(out) >= MAX_CELL_ROWS:
            break
    return out
