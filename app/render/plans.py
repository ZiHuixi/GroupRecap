"""取舍计划（plan）的读写与套用。

三段流水线的中间那一段：

    analyze  ->  data/candidates/<rid>/candidates.json + avatars/*.webp
    select   ->  data/plans/<rid>.json          # 用户每次勾选 / 改字就写一次
    render   ->  data/reports/<rid>.json        # 只有点「导出」才写

plan 只存**覆写字段**，不存快照：原始值永远在候选包里。删掉 plan 等于什么都没
选过（全量导出，也就是 v2 的行为）—— 所以 read_plan 读到坏 JSON 也返回 None，
而不是抛异常：一份读不出来的取舍偏好不该让整份报告打不开。

plan 的结构（version 2）：

    {
      "version": 2,
      "blocks": [
        {"key": "msg.count",          # 候选包里分析项的 id
         "on": true,                  # 项级：这一项要不要进报告
         "order": 1,                  # 项级：排第几（只有真的拖过才写）
         "title": "话痨榜",            # 项级：标题覆写
         "unit": "条",                # 项级：单位覆写
         "drop": ["10001"],           # 行级：删掉这些行主键
         "pin": ["10002"],            # 行级：把这几个提到最前
         "cells": {                   # 值级：直接改那一格显示什么
           "10001": {"name": "老王", "display": "4,363 条"}
         }}
      ]
    }

v2 与 v1 的差别：v1 有一层 ``boards``（24 个旧榜）与一层 ``blocks``（项级开关），
现在旧榜体系整体下架，两级合成一级 —— 榜级 / 行级 / 值级 / 项级开关全部落在
``blocks`` 条目里。这样「改一个榜的标题」与「这一项要不要」是同一件事的两面，
不会再出现「项开着但榜没了」这种自相矛盾的状态。

**这个模块只做读写与规范化，套用逻辑全部在 app/render/blocks.py。**
早先这里有一份 ``_apply_boards`` 的行级/值级实现，与 blocks.py 的
``_apply_rows`` 是同一套逻辑的两份拷贝 —— 两份镜像迟早会漂，所以删掉了。

值级只放行 name / label / display 三个字段 —— 数值（value）永远不许被 plan
碰到，否则「改个显示」就悄悄变成了「改数据」。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence

from . import blocks as blocks_module

#: plan 文件名后缀。plan 是「一个 report 一份」，所以是 <rid>.json 而不是目录。
PLAN_FILE_SUFFIX = ".json"

#: 结构版本。v1 是「boards + blocks」两级，v2 合成一级（只有 blocks）。
PLAN_VERSION = 2

#: 值级允许覆写的字段白名单。value 不在这里，永远不在。
#: 与 blocks_module.CELL_FIELDS 同源 —— 这里保留一个别名，免得老调用方 import 断掉。
CELL_FIELDS = blocks_module.CELL_FIELDS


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
    """从一份报告 / 候选包里取「可选条目」的 key 顺序。

    名字保留 ``board_keys_from`` 是为了不让调用方全改一遍；它现在直接委托
    给 blocks_module.block_keys_from（读 ``report["blocks"]["order"]``）。
    """
    return blocks_module.block_keys_from(report)


def block_keys_from(report: Mapping[str, object]) -> List[str]:
    """同 board_keys_from，用新名字。"""
    return blocks_module.block_keys_from(report)


def normalize_plan(
    payload: object,
    board_keys: Sequence[str] = (),
    block_keys: Sequence[str] = (),
) -> Dict[str, object]:
    """把前端送进来的任意形状裁成 v2 plan。

    做三件事：
    * 条目交给 blocks_module.normalize_blocks 裁形状（它认 key / on / order /
      title / unit / drop / pin / cells 八个字段，认不出来的 key 直接丢）
    * 候选包里没有的项丢掉（「记住上次选择」靠这条：上一轮有的项这一轮没了）
    * 没有任何覆写的空壳条目不存 —— plan 里只放用户真的表过态的东西

    空 plan 的规范形状是 ``{"version": 2}``（连 blocks 键都没有）——
    测试拿它做等值断言。
    """
    entries = blocks_module.normalize_blocks(payload)
    known = set(str(key) for key in block_keys)
    if not known:
        #: block_keys 为空（读不到候选包）时退化成只做形状裁剪。
        known = set(str(key) for key in board_keys)
    if known:
        entries = [entry for entry in entries if entry["key"] in known]

    #: 「什么都没覆写」的条目丢掉：on 等于默认值、且没有 order / title / unit /
    #: drop / pin / cells 的，存下来等于什么都没说。
    result: List[Dict[str, object]] = []
    for entry in entries:
        key = str(entry["key"])
        extras = [name for name in ("order", "title", "unit", "drop", "pin", "cells") if name in entry]
        if not extras and bool(entry.get("on")) == blocks_module.default_on(key):
            continue
        result.append(entry)

    plan: Dict[str, object] = {"version": PLAN_VERSION}
    if result:
        plan["blocks"] = result
    return plan


def apply_plan(
    report: Mapping[str, object],
    plan: Optional[Mapping[str, object]],
) -> Dict[str, object]:
    """把 plan 套到一份（已经渲染好的）报告上，返回新 dict。

    纯函数：不抛异常、不改入参。没有要改的东西就原样返回入参本身（同对象）——
    调用方与测试都靠 ``is`` 判断「这份 plan 有没有真的动过东西」。

    只动 ``report["blocks"]`` 的 items / order：不新增顶层键、不碰 meta。
    ``struct`` / ``cross`` / ``qa`` 三组「试验档」的默认值是关，默认值属于规格、
    不属于 plan（见 blocks.py），所以「没给 plan」不等于「189 项全上」——
    这里无条件走一遍 blocks_module.apply。
    """
    return blocks_module.apply(report, plan)
