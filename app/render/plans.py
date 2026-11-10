"""取舍方案（plan）的读写。

三段流水线的中间那一段：

    analyze  ->  data/candidates/<rid>/candidates.json + avatars/*.webp
    select   ->  data/plans/<rid>.json          # 用户每次改动就写一次
    render   ->  data/reports/<rid>.json        # 只有点「导出」才写

**这个模块只管落盘与读回，不解释 plan 的内容。** 结构定义、校验、解析、
合并默认版式全部在 app/render/layout.py —— plan 描述的是版式树（哪几屏、
每屏哪个模块、模块画哪一项、值级操作怎么改），不是数据筛选清单。

plan 的结构（version 3，见 docs/THEME-CONTRACT.md §5.2）：

    {
      "version": 3,
      "theme": "emoji",              # 这份版式属于哪个主题
      "mode": "default",             # default = 套主题默认版式，custom = 用户整棵树
      "overrides": {                 # default 模式：按实例 id 改默认版式
        "s3": {"data": {"limit": 1}, "options": {"headline": "改过了"}}
      },
      "items": [...]                 # custom 模式：用户存下来的整棵版式树
    }

一份读不出来的 plan 不该让整份报告打不开，所以 read_plan 遇到坏 JSON 返回
None（= 什么都没改过），而不是抛异常。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

#: plan 文件名后缀。plan 是「一个 report 一份」，所以是 <rid>.json 而不是目录。
PLAN_FILE_SUFFIX = ".json"

#: 结构版本。与 app/render/layout.py 的 LAYOUT_VERSION 必须一致 —— 直接引用它，
#: 而不是各写一个数字：两处靠注释「保持一致」的时代已经出过一次事故
#: （layout 升到 4，这里留在 3，`POST /api/plan` 传 null 时回的是一份 v3 空壳）。
from .layout import LAYOUT_VERSION as PLAN_VERSION


def plan_path(root: Path, report_id: str) -> Path:
    """<data>/plans/<report_id>.json。

    必须与 api.reports.delete_report 里的清理路径一致
    （_unlink_quietly(paths.plans / (report_id + ".json"))），否则删报告会留下
    孤儿 plan，下一个同 id 的分析会继承上一份的版式。
    """

    return Path(root) / (str(report_id) + PLAN_FILE_SUFFIX)


def empty_plan(theme_id: str = "") -> Dict[str, Any]:
    """一份空 plan 的规范形状。去掉 plan 时接口回给前端的就是它。"""

    return {"version": PLAN_VERSION, "theme": str(theme_id or "")}


def read_plan(root: Path, report_id: str) -> Optional[Dict[str, Any]]:
    """读回 plan。不存在、读不动、坏 JSON 一律返回 None。"""

    path = plan_path(root, report_id)
    try:
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    return payload


def write_plan(root: Path, report_id: str, payload: Mapping[str, Any]) -> Path:
    """把（已经规范化过的）plan 写盘，返回路径。

    先写 .tmp 再 os.replace：编辑器每改一次就写一次，被人中途关掉进程时不能
    留下半份 JSON —— 那份会被下一次 read_plan 当成坏文件丢掉，用户白改。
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


def plan_theme(payload: Optional[Mapping[str, Any]]) -> str:
    """plan 里记的主题 id；没写返回空串。

    只做一个字符串读取，不做校验：认不出来的主题在模板目录那一层就会被拒
    （templates_module.template_dir 抛 TemplateError），报错要报在还能改的地方。
    """

    if not isinstance(payload, Mapping):
        return ""
    raw = payload.get("template") if payload.get("version") == 5 else payload.get("theme")
    return str(raw).strip() if isinstance(raw, str) else ""
