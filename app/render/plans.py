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

两种模式（PLAN-207 §5.2，用户 m37998 定案）
-------------------------------------------
取舍页的流程是「先选模板 → 再选模式」，所以 plan 多带两个顶层字段：

    {"version": 2, "template": "emoji", "mode": "standard", "blocks": [...]}

* ``standard`` 标准模式：项集合由模板的 ``standard_items`` 定，用户什么都不用动。
  这时 plan 里**不存 on** —— 存了就等于把模板的集合抄成快照，模板一改就过期。
* ``custom`` 自定义模式：项集合 = ``standard_items`` ∪ 勾选 ∪ 兜底 − ``unsupported``。
  这时 ``on`` 才有意义，缺省值由模板白名单算出来。

没有 ``mode``（老 plan / 从没进过取舍页）时走 v2 原本的规矩：逐项覆写，
没覆写的按规格默认值。这样「不打开取舍页直接导出」与 v2 行为完全一致。

模块化编辑器（PLAN-207 §5.3）
----------------------------
编辑器允许用户重排分屏，所以 plan 多一个 ``pages`` 段：

    {"version": 2, "template": "emoji", "mode": "standard",
     "blocks": [...],
     "pages": [{"id": "cover", "blocks": ["group.profile"], "columns": 1}, ...]}

``pages`` 只描述**排版**（哪几屏、每屏放哪些块、一屏几列、排序权重），
不描述内容 —— 内容永远来自候选包 + blocks 段。没有 ``pages`` = 照模板
manifest 的 layout 排（老行为，一个字节都不变）。
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence

from . import blocks as blocks_module
from . import templates as templates_module

#: plan 文件名后缀。plan 是「一个 report 一份」，所以是 <rid>.json 而不是目录。
PLAN_FILE_SUFFIX = ".json"

#: 结构版本。v1 是「boards + blocks」两级，v2 合成一级（只有 blocks）。
PLAN_VERSION = 2

#: 值级允许覆写的字段白名单。value 不在这里，永远不在。
#: 与 blocks_module.CELL_FIELDS 同源 —— 这里保留一个别名，免得老调用方 import 断掉。
CELL_FIELDS = blocks_module.CELL_FIELDS

#: 两种取舍模式（PLAN-207 §5.2）。闭集 —— 认不出来的值一律当成「没写」。
MODE_STANDARD = "standard"
MODE_CUSTOM = "custom"
PLAN_MODES: tuple = (MODE_STANDARD, MODE_CUSTOM)

#: 模块化编辑器的分屏上限。30 屏是模板的默认量，留一倍余量给用户加屏。
MAX_PAGES = 60

#: 一屏最多放几个块（与 manifest.js 的 columns 校验同源）。
MAX_PAGE_BLOCKS = 12

#: 一屏最多几列。
MAX_PAGE_COLUMNS = 4

#: 屏 id 的形状 —— 与 templates/_shared/manifest.js 的 SCENE_RE 同源。
PAGE_ID_RE = re.compile(r"^[a-z][a-z0-9-]{0,31}$")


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


def plan_mode(payload: Optional[Mapping[str, object]]) -> str:
    """plan 里的模式。没写 / 认不出来都返回空串（= 走逐项覆写的老规矩）。"""

    if not isinstance(payload, Mapping):
        return ""
    mode = str(payload.get("mode") or "").strip().lower()
    return mode if mode in PLAN_MODES else ""


def plan_template(payload: Optional[Mapping[str, object]]) -> str:
    """plan 里记着的模板 id。没写返回空串（导出时用默认模板）。"""

    if not isinstance(payload, Mapping):
        return ""
    return str(payload.get("template") or "").strip()


def mode_defaults(
    mode: str,
    template: str,
    known: Sequence[str],
    *,
    root: Optional[Path] = None,
) -> Dict[str, bool]:
    """按模板白名单算出「这一模式下每一项的缺省开关」。

    两种模式的集合定义（PLAN-207 §5.2）：

    * **标准模式** = 模板 ``standard_items`` 定义的集合。模板没点名的项不进报告 ——
      这正是「用户什么都不用动」的含义：装什么由模板决定。
    * **自定义模式** = ``standard_items`` ∪ 勾选 ∪ 兜底 − ``unsupported``。
      「兜底」就是 §5.1 的白名单语义：三张表都没点名的项走 fallback，所以也算进来。

    两种模式里 ``unsupported`` 一律 False（那是模板明确拒绝的项，勾了也不该出）。
    模板读不出来（没装 / 坏了）时返回空 dict —— 取舍页此时该报错，而不是让 plan
    静默退化成「全部关掉」。
    """

    if mode not in PLAN_MODES:
        return {}
    wanted = str(template or "").strip()
    if not wanted:
        try:
            wanted = templates_module.default_template(root)
        except templates_module.TemplateError:
            return {}
    try:
        row = templates_module.template_detail(wanted, root)
    except templates_module.TemplateError:
        return {}

    supported = [str(key) for key in known]
    banned = set(str(key) for key in (row.get("unsupported") or ()))
    chosen = set(str(key) for key in (row.get("standard_items") or ()))
    has_fallback = bool(row.get("fallback"))

    out: Dict[str, bool] = {}
    for key in supported:
        if key in banned:
            out[key] = False
        elif key in chosen:
            out[key] = True
        elif mode == MODE_CUSTOM and has_fallback:
            #: 兜底项：模板声明了 fallback 才把它们算进自定义模式。
            #: 模板没写 fallback 时「白名单外」等于「没设计」，不进报告。
            out[key] = True
        else:
            out[key] = False
    return out

def expand_plan(
    plan: Mapping[str, object],
    known: Sequence[str],
    *,
    root: Optional[Path] = None,
) -> Dict[str, object]:
    """把模式展开成显式的逐项 on（标准 / 自定义两种模式都展开）。

    规则：plan 里**显式写过**的 on 永远优先（用户手动改过的不能被模板覆盖），
    没写过的才填模式缺省值。展开结果仍然写成 blocks 条目，下游 blocks.apply
    只认 ``on``，不需要知道「模式」这件事。

    「没有 mode」原样返回 —— 那是 v2 的逐项覆写规矩，不该被这里改写。
    """

    mode = plan_mode(plan)
    if not mode:
        return dict(plan)
    defaults = mode_defaults(mode, plan_template(plan), known, root=root)
    if not defaults:
        return dict(plan)

    entries = blocks_module.normalize_blocks(plan)
    explicit = {str(entry["key"]) for entry in entries}
    merged: List[Dict[str, object]] = list(entries)
    for key, enabled in defaults.items():
        if key in explicit:
            continue
        merged.append({"key": key, "on": bool(enabled)})
    out = dict(plan)
    out["blocks"] = merged
    return out

def _page_spans(
    raw: object,
    blocks: Sequence[str],
    columns: int,
) -> Dict[str, int]:
    """把一屏的 ``spans`` 裁成 {块 id: 跨几列}。

    三条规矩（与 web/src/lib/plan.ts 的裁形逐条对齐，改一边必须改另一边）：

    * 只认 Mapping —— 数组 / 字符串 / None 一律当没写；
    * key 必须真的在这一屏的 blocks 里 —— 不在的丢掉（块被删了，占比自然失效）；
    * 值必须是 int（**bool 不算**：Python 里 True 就是 1）且落在 1..columns。

    裁完什么都不剩就返回空 dict，调用方据此**不写**这个键 ——
    老 plan（没有 spans）的输出必须逐字节不变。
    """

    if not isinstance(raw, Mapping):
        return {}
    allowed = set(blocks)
    limit = columns if isinstance(columns, int) and not isinstance(columns, bool) else 1
    out: Dict[str, int] = {}
    for key, value in raw.items():
        block_id = str(key or "").strip()
        if not block_id or block_id not in allowed:
            continue
        if not isinstance(value, int) or isinstance(value, bool):
            continue
        if value < 1 or value > limit:
            continue
        out[block_id] = value
    return out


def plan_pages(payload: Optional[Mapping[str, object]]) -> List[Dict[str, object]]:
    """把 plan 里的 ``pages`` 段裁成规范形状。

    只认五个字段：屏 id / 块清单 / 列数 / 权重 / 占比。块清单里认不出来的块**保留原文**
    （这里是纯排版，编辑器在改屏、候选包可能还没读到；真正的「这块有没有数据」
    由渲染端按 blockAvailable 判）。但 id 必须合形状 —— 它会被拼进 DOM id。

    ``spans`` 是 PLAN-SELECT §2.2 的占比契约（屏内每块跨几列），**可选**：
    缺省时与加这条契约之前逐字节一致。

    空数组是合法结果（= 用户把所有屏都删了），与「没写 pages」不是一回事：
    前者要盖掉模板 layout，后者照模板排。
    """

    raw = payload.get("pages") if isinstance(payload, Mapping) else None
    if not isinstance(raw, (list, tuple)):
        return []
    out: List[Dict[str, object]] = []
    seen = set()
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        scene_id = str(item.get("id") or "").strip()
        if not PAGE_ID_RE.match(scene_id) or scene_id in seen:
            continue
        blocks: List[str] = []
        for value in item.get("blocks") or []:
            text = str(value or "").strip()
            if not text or text in blocks:
                continue
            blocks.append(text)
            if len(blocks) >= MAX_PAGE_BLOCKS:
                break
        columns = item.get("columns")
        weight = item.get("weight")
        legal_columns = (
            columns
            if isinstance(columns, int)
            and not isinstance(columns, bool)
            and 1 <= columns <= MAX_PAGE_COLUMNS
            else None
        )
        row: Dict[str, object] = {"id": scene_id, "blocks": blocks}
        if legal_columns is not None:
            row["columns"] = legal_columns
        if isinstance(weight, (int, float)) and not isinstance(weight, bool):
            row["weight"] = int(weight)
        for field in ("label", "title", "lede", "glyph", "accent"):
            text = str(item.get(field) or "").strip()
            if text:
                row[field] = text[:80]
        #: 占比：列数没写 / 不合法时按 1 列算（那时 span 只能是 1，等于没写）。
        #: 裁完为空就不落这个键 —— 没有 spans 的老 plan 输出必须逐字节不变。
        spans = _page_spans(item.get("spans"), blocks, legal_columns or 1)
        if spans:
            row["spans"] = spans
        out.append(row)
        seen.add(scene_id)
        if len(out) >= MAX_PAGES:
            break
    return out


def normalize_plan(
    payload: object,
    board_keys: Sequence[str] = (),
    block_keys: Sequence[str] = (),
) -> Dict[str, object]:
    """把前端送进来的任意形状裁成 v2 plan。

    做四件事：

    * 条目交给 blocks_module.normalize_blocks 裁形状（它认 key / on / order /
      title / unit / drop / pin / cells 八个字段，认不出来的 key 直接丢）
    * 候选包里没有的项丢掉（「记住上次选择」靠这条：上一轮有的项这一轮没了）
    * 没有任何覆写的空壳条目不存 —— plan 里只放用户真的表过态的东西
    * ``template`` / ``mode`` 两个顶层字段保留下来（它们是模式展开的输入，
      丢了就等于用户每次打开取舍页都要重选一遍模板）

    空 plan 的规范形状是 ``{"version": 2}``（连 blocks 键都没有）——
    测试拿它做等值断言。

    有 ``mode`` 时**不做空壳过滤**：自定义模式下「on 等于规格默认值」也可能
    是用户相对模板基线的显式选择，按规格默认值判空会把它误删。
    """

    entries = blocks_module.normalize_blocks(payload)
    known = set(str(key) for key in block_keys)
    if not known:
        #: block_keys 为空（读不到候选包）时退化成只做形状裁剪。
        known = set(str(key) for key in board_keys)
    if known:
        entries = [entry for entry in entries if entry["key"] in known]

    raw = payload if isinstance(payload, Mapping) else {}
    mode = plan_mode(raw)
    template = plan_template(raw)

    result: List[Dict[str, object]] = []
    for entry in entries:
        key = str(entry["key"])
        extras = [name for name in ("order", "title", "unit", "drop", "pin", "cells") if name in entry]
        if not extras and not mode and bool(entry.get("on")) == blocks_module.default_on(key):
            #: 「什么都没覆写」的条目丢掉：on 等于规格默认值、且没有任何其它字段的，
            #: 存下来等于什么都没说。
            continue
        result.append(entry)

    plan: Dict[str, object] = {"version": PLAN_VERSION}
    if template and templates_module.TEMPLATE_ID_RE.match(template):
        plan["template"] = template
    if mode:
        plan["mode"] = mode
    if result:
        plan["blocks"] = result
    #: 分屏只在用户真的动过排版时才写。空数组 = 用户把屏全删了，是**显式**状态，
    #: 与「没写」不同 —— 所以这里按「有没有给这个键」判，不按长度判。
    if isinstance(raw, Mapping) and "pages" in raw:
        plan["pages"] = plan_pages(raw)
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
    不属于 plan（见 blocks.py），所以「没给 plan」不等于「207 项全上」——
    这里无条件走一遍 blocks_module.apply。

    有 ``mode`` 的 plan 先展开成显式 on（``expand_plan``）：标准模式按模板的
    ``standard_items`` 定集合，自定义模式再加兜底项。展开只补**没写过**的项，
    用户手动勾过的永远优先。
    """

    if not isinstance(plan, Mapping):
        return blocks_module.apply(report, None)
    known = blocks_module.block_keys_from(report)
    expanded = expand_plan(plan, known)
    return blocks_module.apply(report, expanded)
