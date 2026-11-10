"""Historical plan envelopes; all disk operations delegate to infra.plan_store."""

from __future__ import annotations

from pathlib import Path
from ..infra import plan_store
from ..infra.analysis_store import analysis_path
from typing import Any, Dict, Mapping, Optional

#: plan 文件名后缀。plan 是「一个 report 一份」，所以是 <rid>.json 而不是目录。
PLAN_FILE_SUFFIX = ".json"

#: 结构版本。与 app/render/layout.py 的 LAYOUT_VERSION 必须一致 —— 直接引用它，
#: 而不是各写一个数字：两处靠注释「保持一致」的时代已经出过一次事故
#: （layout 升到 4，这里留在 3，`POST /api/plan` 传 null 时回的是一份 v3 空壳）。
from .layout import LAYOUT_VERSION as PLAN_VERSION


def plan_path(root: Path, report_id: str) -> Path:
    return analysis_path(root, report_id)


def empty_plan(theme_id: str = "") -> Dict[str, Any]:
    """一份空 plan 的规范形状。去掉 plan 时接口回给前端的就是它。"""

    return {"version": PLAN_VERSION, "theme": str(theme_id or "")}


def read_plan(root: Path, report_id: str) -> Optional[Dict[str, Any]]:
    """Historical read policy; native callers report damaged files explicitly."""
    try:
        return plan_store.read(root, report_id)
    except (OSError, ValueError):
        return None


def write_plan(root: Path, report_id: str, payload: Mapping[str, Any]) -> Path:
    return plan_store.write(root, report_id, payload)


def remove_plan(root: Path, report_id: str) -> bool:
    try:
        return plan_store.remove(root, report_id)
    except (OSError, ValueError):
        return False


def plan_theme(payload: Optional[Mapping[str, Any]]) -> str:
    """plan 里记的主题 id；没写返回空串。

    只做一个字符串读取，不做校验：认不出来的主题在模板目录那一层就会被拒
    （templates_module.template_dir 抛 TemplateError），报错要报在还能改的地方。
    """

    if not isinstance(payload, Mapping):
        return ""
    raw = payload.get("template") if payload.get("version") == 5 else payload.get("theme")
    return str(raw).strip() if isinstance(raw, str) else ""
