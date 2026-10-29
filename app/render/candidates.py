"""候选包落盘。

一次分析产出两份东西：

* reports/<report_id>.json —— 用户最终要的那份（top_n=10、头像内联成 data URI）
* candidates/<report_id>/candidates.json + avatars/*.webp —— 取舍界面的素材
  （榜单 200 行、热词 freq>=5 全量、接龙与复读不截断、头像外置成文件）

为什么头像要外置：一份 8 万条的导出，report.json 里 84% 的字节是头像的 base64
（875 KB 里的 736 KB）。取舍界面一次只画十几个头像，把 700 多 KB 塞进 JSON 让
浏览器解析一遍纯属浪费；而 <img src="/api/avatar/<rid>/a0001.webp"> 由浏览器
自己按需拿、自己缓存。导出时再读回文件内联 —— 单文件 HTML 依然是一个文件。

目录约定（paths.py 的 candidates / plans）：

    data/candidates/<report_id>/
        candidates.json
        avatars/a0001.webp
    data/plans/<report_id>.json      # 取舍界面每次改动写一次，不在本模块

本模块只做「把已经算好的 dict 写成文件」，不碰任何业务逻辑 —— 候选包里放什么
由 pipeline.run_analysis 决定。
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Dict, Mapping, Optional

#: 候选包的文件名。目录里只放这两个东西，plan 在旁边另一个目录。
CANDIDATES_FILE = "candidates.json"
AVATAR_DIR = "avatars"


def candidate_dir(root: Path, report_id: str) -> Path:
    """<data>/candidates/<report_id>。"""
    return Path(root) / report_id


def write_candidates(
    root: Path,
    report_id: str,
    payload: Mapping[str, object],
    avatars: Optional[Mapping[str, bytes]] = None,
) -> Path:
    """把候选包写成 <root>/<report_id>/candidates.json + avatars/*.webp。

    先写临时文件再 os.replace：分析线程可能被取消，半份 JSON 比没有更糟 ——
    前端会读到一份缺字段的包，然后崩在渲染里。

    返回 candidates.json 的路径。
    """
    target_dir = candidate_dir(root, report_id)
    avatar_dir = target_dir / AVATAR_DIR
    target_dir.mkdir(parents=True, exist_ok=True)

    #: 先清头像目录：同一个 report_id 改参数重跑时，上一轮的头像数量可能比这一轮
    #: 多，留着会变成永远不会被引用的垃圾文件。
    if avatar_dir.exists():
        shutil.rmtree(avatar_dir, ignore_errors=True)
    if avatars:
        avatar_dir.mkdir(parents=True, exist_ok=True)
        for name, data in avatars.items():
            #: 文件名由 pipeline 生成（a0001.webp），但仍然过一遍白名单：
            #: 万一哪天有人从 uin 拼名字，别让它带出路径分隔符。
            safe = _safe_avatar_name(name)
            if not safe:
                continue
            (avatar_dir / safe).write_bytes(data)

    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    path = target_dir / CANDIDATES_FILE
    temp = path.with_name(CANDIDATES_FILE + ".tmp")
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, path)
    return path


PARAMS_FILE = "params.json"


def write_params(root: Path, report_id: str, values: Mapping[str, object]) -> Path:
    """把这份报告实际用的参数快照写到候选包旁边。

    为什么跟候选包放一起而不是放 reports/：reports/ 目录会被 list_reports 用
    glob("*.json") 数一遍，多出来的 .params.json 会被当成一份报告；而
    candidates/<rid>/ 会被删除报告时整目录带走，不需要另写清理。

    快照是「这次分析真的用了什么」的唯一记录 —— 参数注册表只知道默认值，
    而重新分析必须从「上次那一组」出发，否则用户改一个参数会把其余十几个
    悄悄复位成默认。
    """
    target_dir = candidate_dir(root, report_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    text = json.dumps(values, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    path = target_dir / PARAMS_FILE
    temp = path.with_name(PARAMS_FILE + ".tmp")
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, path)
    return path


def read_params(root: Path, report_id: str) -> Optional[Dict[str, object]]:
    """读回参数快照。没有、读不动、不是对象 —— 一律当「没存过」，返回 None。

    刻意不抛异常：这份文件只用来还原界面上的滑块位置，丢了就当全默认，
    不值得让整个参数接口 500（那是「一份读不出来的偏好」而不是「报告坏了」）。
    """
    path = candidate_dir(root, report_id) / PARAMS_FILE
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None

def read_candidate(root: Path, report_id: str) -> Dict[str, object]:
    """读回候选包。找不到就抛 FileNotFoundError，由 API 层翻成 404。"""
    path = candidate_dir(root, report_id) / CANDIDATES_FILE
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def avatar_path(root: Path, report_id: str, name: str) -> Optional[Path]:
    """<root>/<report_id>/avatars/<name>；名字不合法返回 None。

    只放行 a0001.webp 这一种形状：候选包的头像名是程序生成的，任何别的字符都
    意味着调用方在拼路径 —— 直接拒掉，别指望调用方记得转义。
    """
    safe = _safe_avatar_name(name)
    if not safe:
        return None
    return candidate_dir(root, report_id) / AVATAR_DIR / safe


def remove_candidates(root: Path, report_id: str) -> bool:
    """删掉整个候选包目录（含头像）。删不掉返回 False，不抛。"""
    path = candidate_dir(root, report_id)
    if not path.exists():
        return False
    try:
        shutil.rmtree(path)
    except OSError:
        return False
    return True


def _safe_avatar_name(name: str) -> str:
    """头像文件名白名单：a + 数字 + .webp。"""
    text = str(name or "").strip()
    if not text or len(text) > 32 or not text.startswith("a"):
        return ""
    stem, dot, suffix = text.rpartition(".")
    if dot != "." or suffix.lower() != "webp":
        return ""
    if not stem[1:].isdigit():
        return ""
    return text
