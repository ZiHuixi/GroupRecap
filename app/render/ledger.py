# -*- coding: utf-8 -*-
"""分析台账的落盘：ledger.json。

为什么台账要单独一个文件
------------------------
台账是**分析期**的产物（app/core/insights/base.py 的 build_ledger），它回答的是
「每一项每个格子是多少」。报告（candidates.json）回答的是「这个群怎么样」，两者
的读者不同：报告给所有人看，台账只给个人页切片用。塞进报告会有两个后果 ——
报告体积翻倍（台账是 165 项 × 全员），以及「改个人页要重算报告」的错误耦合。

与 candidates.json 的关系
-------------------------
同一个目录（data/candidates/<report_id>/），同一个写盘纪律（先 .tmp 再 replace），
同一个生命周期（删报告整目录带走）。抽成独立模块是因为 persons.py 只该关心
「怎么把台账摊成列」，不该关心「台账存在哪、怎么原子写」—— 与 candidates.py
把报告落盘抽出来的理由一模一样。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

from . import candidates as candidates_module

#: 台账文件名（与候选包、个人切片同目录）。
LEDGER_FILE = "ledger.json"

#: 每人的 24 小时向量（个人页热力图）。为什么不塞进台账：台账的格子必须是
#: 「一项 × 一个人 = 一个可排序的标量」，而这是一个 24 维向量 —— 塞进去会让
#: 「键 ⊆ PERSON_IDS」这条不变量破掉，也会让 rank_cells 拿到一堆数组。
#: 它同样不进 candidates.json：那是给人看的报告，热力图只服务个人页。
SHAPE_FILE = "shape.json"


def ledger_path(root: Path, report_id: str) -> Path:
    """<candidates>/<report_id>/ledger.json。"""

    return candidates_module.candidate_dir(root, report_id) / LEDGER_FILE


def shape_path(root: Path, report_id: str) -> Path:
    """<candidates>/<report_id>/shape.json。"""

    return candidates_module.candidate_dir(root, report_id) / SHAPE_FILE


def write_ledger(root: Path, report_id: str, ledger: Mapping[str, Any]) -> Path:
    """原子写台账。先写 .tmp 再 replace —— 半份台账会让个人页读出「少了几项」，
    那比读不出来更难查。

    台账是 165 项 × 全员的大字典，用紧凑分隔符（不带空格）落盘：实测 222 人
    约 1.2 MB，gzip 后 ~120 KB。缩进省不下体积，只会让 diff 更难读。
    """

    path = ledger_path(root, report_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(ledger, ensure_ascii=False, separators=(",", ":"))
    temp = path.with_name(LEDGER_FILE + ".tmp")
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, path)
    return path


def read_ledger(root: Path, report_id: str) -> Optional[Dict[str, Any]]:
    """读回台账。没有 / 读不动 / 形状不对 —— 一律 None。

    返回 None 与返回 {} 的语义不同：None = 这条报告根本没算出台账（老报告），
    API 层据此回 424「重跑一次分析」；{} = 算了但一项都没有（群里没有消息）。
    """

    path = ledger_path(root, report_id)
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def write_shape(root: Path, report_id: str, shape: Mapping[str, Any]) -> Path:
    """原子写每人的 24 小时向量。与台账同一个写盘纪律。"""

    path = shape_path(root, report_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(shape, ensure_ascii=False, separators=(",", ":"))
    temp = path.with_name(SHAPE_FILE + ".tmp")
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, path)
    return path


def read_shape(root: Path, report_id: str) -> Optional[Dict[str, Any]]:
    """读回每人的 24 小时向量。没有 / 读不动 / 形状不对 —— 一律 None。

    None 与 {} 的语义同 read_ledger：None = 这份报告没有向量（热力图整块不显示），
    {} = 有这一份但没有一个人有向量（那就是没人发过消息，也整块不显示）。
    """

    path = shape_path(root, report_id)
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def remove_shape(root: Path, report_id: str) -> bool:
    """删掉向量文件。"""

    path = shape_path(root, report_id)
    try:
        path.unlink()
        return True
    except OSError:
        return False


def remove_ledger(root: Path, report_id: str) -> bool:
    """删掉台账文件。"""

    path = ledger_path(root, report_id)
    try:
        path.unlink()
        return True
    except OSError:
        return False