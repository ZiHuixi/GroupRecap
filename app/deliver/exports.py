# -*- coding: utf-8 -*-
"""导出产物落盘：把「导出 HTML / 长图 PNG」从**浏览器下载**改成**服务端写盘**。

为什么要有这个模块
------------------
前端原来走的是 `<a download>` + blob URL —— 文件存到哪里由浏览器决定，程序
完全插不上手。这条路上出过一次真实故障：用户点「导出 HTML」，Chrome 弹
「没有权限在此位置保存文件」。原因是 Chrome 的默认下载目录是系统「下载」文件
夹，而它在这个进程上下文里写不进去（受限令牌、安全软件重定向、目录 ACL 都
可能造成），失败发生在浏览器内部，我们连日志都拿不到。

而**后端进程**本来就在写 data/ 下的所有目录：uploads / analyses / assets
全是它写的，从来没有权限问题。所以导出改成两步：

  1. 浏览器只负责**算出字节**（PNG 必须过 canvas，这一步绕不开浏览器）；
  2. 字节立刻 POST 给后端，后端落到 `data/exports/`，把**绝对路径**回给前端。

用户从此看到的是「已保存到 E:\\...\\data\\exports\\xxx.html」，而不是一个
可能悄悄失败的浏览器下载。

目录约定
--------
    data/exports/<report_id>-<安全名字>.html
    data/exports/<report_id>-<安全名字>.png

带 report_id 前缀是为了两件事：① 同名报告不会互相覆盖；② 文件名里的 report_id
已经过白名单正则，拼出来的路径天然不会穿越。
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Dict, List

#: 单个导出文件的大小上限。长图在 scale=2 下见过 20 MB 量级；给到 64 MiB 足够
#: 容纳超长报告，同时挡住「前端循环里把整个视频塞进来」这种误用。
MAX_EXPORT_BYTES = 64 * 1024 * 1024

#: Windows 文件名里非法的字符。冒号与斜杠尤其要挡：前者会被当成 NTFS 数据流，
#: 后者直接就是路径分隔符。
_ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

#: 名字截断长度。Windows 全路径上限 260，而 data 目录本身可能已经很深，
#: 60 个字符的中文名（180 字节 UTF-8）留够了余量。
MAX_NAME_CHARS = 60

#: 允许的导出类型：后缀 -> MIME。
EXPORT_SUFFIXES: Dict[str, str] = {
    ".html": "text/html; charset=utf-8",
    ".png": "image/png",
    ".zip": "application/zip",
}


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


def export_path(root: Path, report_id: str, name: str, suffix: str) -> Path:
    """<root>/<report_id>-<安全名字><后缀>，并确认它没有跑出 root 之外。

    名字已经被 safe_name 剥掉了所有路径分隔符，理论上不可能越界；这里再做一次
    resolve 包含性检查，是因为「理论上不可能」在这个仓库里已经被证伪过两次。
    """

    if suffix not in EXPORT_SUFFIXES:
        raise ValueError("不支持的导出类型: %s" % suffix)
    stem = safe_name(name, fallback="导出")
    target = Path(root) / ("%s-%s%s" % (report_id, stem, suffix))
    try:
        base = Path(root).resolve()
        resolved = target.resolve()
    except OSError:  # pragma: no cover - 极端文件系统错误
        return target
    if resolved != base and base not in resolved.parents:
        raise ValueError("导出路径越界: %s" % target)
    return target


def write_export(root: Path, report_id: str, name: str, suffix: str, data: bytes) -> Path:
    """把字节写成 data/exports 下的一个文件，返回它的绝对路径。

    先写 `.tmp` 再 `os.replace`：用户在长图生成到一半时关掉页面，半份 PNG
    比没有更糟 —— 它看起来是一张图，打开是破的。
    """

    if not data:
        raise ValueError("导出内容是空的")
    # Site budgets apply before archiving; allow room for ZIP container overhead.
    storage_limit = 128 * 1024 * 1024 if suffix == ".zip" else MAX_EXPORT_BYTES
    if len(data) > storage_limit:
        raise ValueError("导出内容超过 %d MiB" % (storage_limit // (1024 * 1024)))

    base = Path(root)
    base.mkdir(parents=True, exist_ok=True)
    target = export_path(base, report_id, name, suffix)
    temp = target.with_name(target.name + ".tmp")
    with temp.open("wb") as handle:
        handle.write(data)
    os.replace(temp, target)
    return target.resolve()


def list_exports(root: Path, report_id: str) -> List[Dict[str, Any]]:
    """列出某份报告已经导出过的文件（新的在前）。目录不存在时返回空列表。"""

    base = Path(root)
    if not base.is_dir():
        return []
    prefix = report_id + "-"
    rows: List[Dict[str, Any]] = []
    try:
        entries = list(base.iterdir())
    except OSError:
        return []
    for entry in entries:
        try:
            if not entry.is_file() or not entry.name.startswith(prefix):
                continue
            if entry.suffix.lower() not in EXPORT_SUFFIXES:
                continue
            stat = entry.stat()
        except OSError:  # pragma: no cover - 文件在列目录与 stat 之间消失
            continue
        rows.append(
            {
                "name": entry.name,
                "path": str(entry.resolve()),
                "suffix": entry.suffix.lower(),
                "bytes": stat.st_size,
                "modified": stat.st_mtime,
            }
        )
    rows.sort(key=lambda row: row["modified"], reverse=True)
    return rows


def reveal_in_explorer(path: Path) -> bool:
    """在系统文件管理器里选中这个文件（Windows 的 `explorer /select,`）。

    为什么需要它：导出成功后前端只拿得到一个路径，用户还得自己一层层点进去
    找。这一步把「文件在哪」变成「文件已经在眼前选中了」。

    非 Windows、explorer 起不来、或者文件不在了，一律返回 False —— 这只是个
    锦上添花的动作，失败绝不能变成一个红色错误（路径已经给用户了）。
    """

    import subprocess
    import sys

    target = Path(path)
    if not target.is_file():
        return False
    if sys.platform != "win32":
        return False
    try:
        #: explorer 的怪癖：/select, 与路径之间**不能有空格**，且它总以 1 退出码
        #: 返回（不是失败）。所以这里不看 returncode，只看有没有抛异常。
        subprocess.Popen(["explorer", "/select,%s" % str(target)], close_fds=True)
    except OSError:
        return False
    return True


def remove_exports(root: Path, report_id: str) -> int:
    """删掉某份报告的所有导出产物，返回删掉的个数。

    报告被删时一起清：那些文件里嵌着完整报告 JSON，留着等于把删掉的数据留了个
    副本。删不掉不算失败（可能正被看图软件打开），不抛。
    """

    removed = 0
    for row in list_exports(root, report_id):
        try:
            Path(row["path"]).unlink()
            removed += 1
        except OSError:
            continue
    return removed
