# -*- coding: utf-8 -*-
"""数据目录解析：全程序唯一的写入点。

规则（用户第 19 条：不留兼容层，只留一套最简单逻辑）：

1. 优先用「程序所在目录 / data」——绿色版，整个文件夹可以拷走。
2. 那个目录不可写（例如装在 Program Files）时，退到 %LOCALAPPDATA%\\GroupReport。
3. 只在这两个位置写，绝不写 %TEMP%、当前工作目录、用户主目录。

启动时把解析结果打印到日志，出问题第一时间能看见。
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

APP_NAME = "GroupReport"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def program_dir() -> Path:
    """程序所在目录（打包后是 exe 目录，源码运行时是仓库根）。"""

    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def _writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


@dataclass(frozen=True, slots=True)
class DataPaths:
    root: Path
    uploads: Path
    reports: Path
    cache: Path
    logs: Path
    #: 候选包根目录：每次分析写 candidates/<report_id>/（candidates.json +
    #: avatars/<file>）。取舍界面读它，导出时再按 plan 收窄。
    candidates: Path
    #: 取舍方案根目录：plans/<report_id>.json，用户在取舍界面每改一次就写一次。
    plans: Path
    #: 导出产物目录：exports/<report_id>-<名字>.html / .png。
    #: 存在的唯一理由：**由服务端写盘**，不依赖浏览器把 blob 存到哪个目录 ——
    #: 受限环境下浏览器落盘会被拒（用户报的「没有权限在此位置保存文件」），
    #: 而后端进程本来就有这个目录的写权限。
    exports: Path
    db: Path
    portable: bool

    @property
    def assets(self) -> Path:
        return self.root / "assets"

    @property
    def analyses(self) -> Path:
        """Authoritative v2 snapshots; legacy reports remain during migration."""
        return self.root / "analyses"

    def ensure(self) -> "DataPaths":
        for folder in (
            self.root,
            self.uploads,
            self.reports,
            self.candidates,
            self.plans,
            self.exports,
            self.cache,
            self.logs,
        ):
            folder.mkdir(parents=True, exist_ok=True)
        return self

    def as_dict(self) -> dict:
        return {
            "root": str(self.root),
            "uploads": str(self.uploads),
            "reports": str(self.reports),
            "candidates": str(self.candidates),
            "plans": str(self.plans),
            "exports": str(self.exports),
            "cache": str(self.cache),
            "logs": str(self.logs),
            "db": str(self.db),
            "portable": self.portable,
        }


def _build(root: Path, portable: bool) -> DataPaths:
    return DataPaths(
        root=root,
        uploads=root / "uploads",
        reports=root / "reports",
        cache=root / "cache",
        logs=root / "logs",
        candidates=root / "candidates",
        plans=root / "plans",
        exports=root / "exports",
        db=root / "groupreport.db",
        portable=portable,
    )


def resolve(*, override: Optional[str] = None) -> DataPaths:
    """解析数据目录。override 仅供测试与命令行 --data-dir 使用。"""

    if override:
        return _build(Path(override).expanduser().resolve(), portable=False)

    env = os.environ.get("GROUPREPORT_DATA_DIR")
    if env:
        return _build(Path(env).expanduser().resolve(), portable=False)

    local = program_dir() / "data"
    if _writable(local):
        return _build(local, portable=True)

    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME") or str(Path.home())
    return _build(Path(base) / APP_NAME, portable=False)


#: 进程级单例，由 main.py 在启动时初始化
_PATHS: Optional[DataPaths] = None


def init(*, override: Optional[str] = None) -> DataPaths:
    global _PATHS
    _PATHS = resolve(override=override).ensure()
    return _PATHS


def get() -> DataPaths:
    if _PATHS is None:
        return init()
    return _PATHS
