# -*- coding: utf-8 -*-
"""主题：4 套内置 + 用户放进 data/themes/ 的自定义主题。

主题就是一组 CSS 变量，没有别的。这样：
* 前端不需要认识主题，只要把变量写到 :root 上；
* 用户做新主题只需要写一个 JSON（不用改代码、不用重新打包）；
* 在线更新主题 = 下载一个 JSON 丢进目录（Phase C 的后续工作）。

变量清单必须与 web/src/themes/*.css 完全一致，否则会出现「某个颜色没被覆盖
导致文字看不清」。这份清单是判据，不是建议。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

#: 前端主题 CSS 里用的变量名（顺序即文档里的展示顺序）
THEME_VARS = (
    "--bg",
    "--bg-soft",
    "--panel",
    "--panel-2",
    "--fg",
    "--muted",
    "--accent",
    "--accent-2",
    "--border",
    "--radius",
    "--font",
)

#: 4 套内置主题的**服务端副本**。
#:
#: 权威源在前端 `web/src/store.ts` 的 BUILTIN_THEMES：用户看到的 name/description 与
#: 真正生效的 CSS 变量都由它决定（`loadThemes` 遇到同 id 会直接用前端那份）。
#: 这里保留一份是为了「只有后端、没有前端产物」的场合（比如 GET /api/themes 被
#: 别的客户端消费）仍有完整数据，数值允许与前端不同步 —— 改了这里不会改变界面。
BUILTIN: List[Dict[str, Any]] = [
    {
        "id": "classic",
        "name": "深色金",
        "description": "默认主题。深底金字，像一张烫金的奖状。",
        "builtin": True,
        "vars": {
            "--bg": "#0d1017",
            "--bg-soft": "#141922",
            "--panel": "#171d27",
            "--panel-2": "#1f2733",
            "--fg": "#e8eaef",
            "--muted": "#8a93a5",
            "--accent": "#e8b44a",
            "--accent-2": "#f2d08a",
            "--border": "#2a3242",
            "--radius": "14px",
            "--font": '"Noto Sans SC", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif',
        },
    },
    {
        "id": "cyber",
        "name": "霓虹紫青",
        "description": "赛博配色，紫青撞色，适合在群里发截图。",
        "builtin": True,
        "vars": {
            "--bg": "#0a0616",
            "--bg-soft": "#120b26",
            "--panel": "#170f2e",
            "--panel-2": "#211540",
            "--fg": "#eae4ff",
            "--muted": "#9a8bc4",
            "--accent": "#b06bff",
            "--accent-2": "#4ee2ff",
            "--border": "#2f2058",
            "--radius": "12px",
            "--font": '"Noto Sans SC", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif',
        },
    },
    {
        "id": "paper",
        "name": "米白纸",
        "description": "浅色主题。打印友好，截图给不熬夜的人看。",
        "builtin": True,
        "vars": {
            "--bg": "#f4f1ea",
            "--bg-soft": "#ebe6db",
            "--panel": "#fffdf8",
            "--panel-2": "#f7f3ea",
            "--fg": "#2b2620",
            "--muted": "#7d7466",
            "--accent": "#b0722c",
            "--accent-2": "#d99a4e",
            "--border": "#ddd4c4",
            "--radius": "8px",
            "--font": '"Noto Serif SC", "Songti SC", Georgia, serif',
        },
    },
    {
        "id": "vivid",
        "name": "高饱和",
        "description": "红黄蓝撞色，远看也清楚，适合手机上看的长图。",
        "builtin": True,
        "vars": {
            "--bg": "#11131a",
            "--bg-soft": "#191c26",
            "--panel": "#1f2430",
            "--panel-2": "#2a3040",
            "--fg": "#f4f6fa",
            "--muted": "#9aa3b8",
            "--accent": "#ff5c5c",
            "--accent-2": "#3fb8ff",
            "--border": "#333c50",
            "--radius": "18px",
            "--font": '"Noto Sans SC", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif',
        },
    },
]


def builtin_themes() -> List[Dict[str, Any]]:
    """内置主题的副本（防止调用方改到模块级数据）。"""

    #: 深拷贝 vars：只复制外层 dict 的话，调用方改副本的变量会污染模块级 BUILTIN
    return [dict(theme, vars=dict(theme["vars"])) for theme in BUILTIN]


def _normalize(raw: Any, *, source: str) -> Dict[str, Any]:
    """校验并补齐一个用户主题。缺变量就整份拒绝——半个主题比没有还糟。"""

    if not isinstance(raw, dict):
        raise ValueError("%s: 顶层必须是对象，实际是 %s" % (source, type(raw).__name__))
    theme_id = str(raw.get("id") or "").strip()
    if not theme_id:
        raise ValueError("%s: 缺少 id" % source)
    variables = raw.get("vars")
    if not isinstance(variables, dict):
        variables = {}
    #: 值不能是 None：str(None) 会写成字符串 "None"，前端写进 :root 后该变量失效
    missing = [name for name in THEME_VARS if variables.get(name) is None]
    if missing:
        raise ValueError("%s: 缺少主题变量 %s" % (source, ", ".join(missing)))
    return {
        "id": theme_id,
        "name": str(raw.get("name") or theme_id),
        "description": str(raw.get("description") or ""),
        "builtin": False,
        "vars": {name: str(variables[name]) for name in THEME_VARS},
    }


def user_themes(folder: Path) -> List[Dict[str, Any]]:
    """读 data/themes/*.json。坏文件跳过并继续，不让一个手滑的主题毁掉整页。"""

    if not folder.is_dir():
        return []
    out: List[Dict[str, Any]] = []
    for path in sorted(folder.glob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            out.append(_normalize(raw, source=path.name))
        except (OSError, ValueError, TypeError, AttributeError, json.JSONDecodeError):
            continue
    return out
