"""Save report site archives atomically and reveal them in the file manager."""

from __future__ import annotations

import os
import re
from pathlib import Path

from .export_limits import DEFAULT_LIMITS, MIB

MAX_EXPORT_BYTES = DEFAULT_LIMITS["zipLimitMb"] * MIB

#: Windows 文件名里非法的字符。冒号与斜杠尤其要挡：前者会被当成 NTFS 数据流，
#: 后者直接就是路径分隔符。
_ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

#: 名字截断长度。Windows 全路径上限 260，而 data 目录本身可能已经很深，
#: 60 个字符的中文名（180 字节 UTF-8）留够了余量。
MAX_NAME_CHARS = 60


def safe_name(text: object, fallback: str = "导出") -> str:
    """把用户/群名压成一个能安全拼进路径的文件名主干（不含后缀）。

    规则：砍掉非法字符与换行、把连续空白压成一个空格、去掉首尾空格与**末尾的
    点**（Windows 不允许文件名以点结尾，`报告..` 这种会被系统悄悄改名）、
    最后按字数截断。全被砍光时用 fallback。
    """

    raw = str(text or "")
    cleaned = _ILLEGAL.sub("", raw)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = cleaned.rstrip(". ")
    if len(cleaned) > MAX_NAME_CHARS:
        cleaned = cleaned[:MAX_NAME_CHARS].rstrip(". ")
    return cleaned or fallback


def export_path(root: Path, report_id: str, name: str) -> Path:
    """<root>/<report_id>-<安全名字><后缀>，并确认它没有跑出 root 之外。

    名字已经被 safe_name 剥掉了所有路径分隔符，理论上不可能越界；这里再做一次
    resolve 包含性检查，是因为「理论上不可能」在这个仓库里已经被证伪过两次。
    """

    stem = safe_name(name, fallback="导出")
    target = Path(root) / (f"{report_id}-{stem}.zip")
    try:
        base = Path(root).resolve()
        resolved = target.resolve()
    except OSError:  # pragma: no cover - 极端文件系统错误
        return target
    if resolved != base and base not in resolved.parents:
        raise ValueError("导出路径越界: %s" % target)
    return target


def write_export(root: Path, report_id: str, name: str, data: bytes, *, max_bytes=MAX_EXPORT_BYTES) -> Path:
    """Write the site archive before exposing its final filename."""
    if not data:
        raise ValueError("导出内容是空的")
    if len(data) >= max_bytes:
        raise ValueError(f"站点 ZIP 大小为 {len(data) / MIB:.2f} MiB，达到或超过 {max_bytes / MIB:g} MiB 上限。"
                         "可在设置中调整导出大小限制。")
    root.mkdir(parents=True, exist_ok=True)
    target = export_path(root, report_id, name)
    temp = target.with_name(target.name + ".tmp")
    try:
        with temp.open("wb") as handle:
            handle.write(data)
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)
    return target.resolve()


def reveal_in_explorer(path: Path) -> bool:
    """在系统文件管理器里选中这个文件（Windows `explorer /select,` / macOS `open -R` / Linux `xdg-open`）。

    为什么需要它：导出成功后前端只拿得到一个路径，用户还得自己一层层点进去
    找。这一步把「文件在哪」变成「文件已经在眼前选中了」。

    文件管理器起不来、或者文件不在了，一律返回 False —— 这只是个
    锦上添花的动作，失败绝不能变成一个红色错误（路径已经给用户了）。
    """

    import subprocess
    import sys

    target = Path(path)
    if not target.is_file():
        return False
    try:
        if sys.platform == "win32":
            #: explorer 的怪癖：/select, 与路径之间**不能有空格**，且它总以 1 退出码
            #: 返回（不是失败）。所以这里不看 returncode，只看有没有抛异常。
            subprocess.Popen(["explorer", "/select,%s" % str(target)], close_fds=True)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(target)], close_fds=True)
        else:
            subprocess.Popen(["xdg-open", str(target.parent)], close_fds=True)
    except OSError:
        return False
    return True


def open_in_file_manager(path: Path) -> bool:
    """在系统文件管理器里打开目录。"""

    import os
    import subprocess
    import sys

    target = Path(path)
    if not target.is_dir():
        return False
    try:
        if sys.platform == "win32":
            os.startfile(target)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(target)], close_fds=True)
        else:
            subprocess.Popen(["xdg-open", str(target)], close_fds=True)
    except (AttributeError, OSError):
        return False
    return True
