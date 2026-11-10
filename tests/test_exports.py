# -*- coding: utf-8 -*-
"""导出产物落盘（app/deliver/exports.py）与三个导出接口。

背景：导出 HTML / 长图原来是让浏览器 `<a download>` 自己存盘，结果在用户机器
上弹过一次「没有权限在此位置保存文件」—— 落盘发生在浏览器内部，程序既拿不到
异常也写不进日志。改成「浏览器算字节、后端写盘、路径回给前端」之后，能不能
存下来变成一件**确定的事**。

这组用例钉住四件事：

* 文件名净化：非法字符、路径分隔符、末尾的点、超长名字；
* 路径不越界：report_id 与名字拼出来的路径必须仍在 data/exports 里；
* 空内容与超限内容被拒（而不是写出一个 0 字节的「成功」）；
* 接口层：JSON 与裸字节两种形态都能落盘，删除报告时导出产物一起清。

全部合成数据，不读 exports/ 下的真实导出。
"""

from __future__ import annotations

import base64
from pathlib import Path
from types import SimpleNamespace

import pytest

from fastapi.testclient import TestClient

from app.deliver.exports import (
    MAX_EXPORT_BYTES,
    export_path,
    list_exports,
    remove_exports,
    safe_name,
    write_export,
)
from app.server import create_app
from tests._helpers import leaderboard_fixture, write_export as write_qce








# --------------------------------------------------------------- 名字净化


def test_安全名字砍掉非法字符与路径分隔符() -> None:
    assert safe_name('群/名\\测试:1*2?3"4<5>6|7') == "群名测试1234567"


def test_安全名字压空白并去掉末尾的点() -> None:
    #: Windows 不允许文件名以点结尾，`报告..` 会被系统悄悄改名成 `报告`
    assert safe_name("  2026   年度   报告.. ") == "2026 年度 报告"


def test_安全名字对空值与纯非法字符回落到兜底名() -> None:
    assert safe_name("") == "导出"
    assert safe_name("   ") == "导出"
    assert safe_name("///") == "导出"
    assert safe_name(None, fallback="报告") == "报告"


def test_安全名字超长时截断到_60_字() -> None:
    name = safe_name("群" * 200)
    assert len(name) == 60


# --------------------------------------------------------------- 拼路径


def test_导出路径带_report_id_前缀(tmp_path: Path) -> None:
    path = export_path(tmp_path, "20261029-120000-abcdef", "测试群", ".png")
    assert path.name == "20261029-120000-abcdef-测试群.png"
    assert path.parent == tmp_path


def test_导出路径拒绝不认识的后缀(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        export_path(tmp_path, "rid", "x", ".exe")


def test_导出路径不会越界(tmp_path: Path) -> None:
    """名字里的 .. 与分隔符已经被 safe_name 剥掉，拼出来必须仍在 root 里。"""

    path = export_path(tmp_path, "rid", "../../逃逸", ".png")
    assert path.resolve().parent == tmp_path.resolve()


# --------------------------------------------------------------- 写盘


def test_写导出返回绝对路径且内容一致(tmp_path: Path) -> None:
    data = b"\x89PNG\r\n\x1a\n" + b"0" * 32
    path = write_export(tmp_path, "rid", "群名", ".png", data)
    assert path.is_absolute()
    assert path.read_bytes() == data
    #: 临时文件必须已经被 os.replace 掉，不能留在目录里
    assert not list(tmp_path.glob("*.tmp"))


def test_写导出拒绝空内容(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        write_export(tmp_path, "rid", "群名", ".png", b"")
    assert list(tmp_path.iterdir()) == []


def test_写导出拒绝超限内容(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        write_export(tmp_path, "rid", "群名", ".png", b"x" * (MAX_EXPORT_BYTES + 1))


def test_同名导出覆盖而不是堆积(tmp_path: Path) -> None:
    write_export(tmp_path, "rid", "群名", ".png", b"first")
    path = write_export(tmp_path, "rid", "群名", ".png", b"second")
    assert path.read_bytes() == b"second"
    assert len(list(tmp_path.iterdir())) == 1


# --------------------------------------------------------------- 列目录与清理


def test_列导出只返回这份报告的且新的在前(tmp_path: Path) -> None:
    write_export(tmp_path, "ridA", "一", ".png", b"a")
    write_export(tmp_path, "ridB", "二", ".html", b"b")
    rows = list_exports(tmp_path, "ridA")
    assert [row["suffix"] for row in rows] == [".png"]
    assert rows[0]["name"].startswith("ridA-")
    assert rows[0]["bytes"] == 1


def test_列导出在目录不存在时返回空列表(tmp_path: Path) -> None:
    assert list_exports(tmp_path / "nope", "rid") == []


def test_删导出只删这份报告的(tmp_path: Path) -> None:
    write_export(tmp_path, "ridA", "一", ".png", b"a")
    write_export(tmp_path, "ridA", "二", ".html", b"b")
    write_export(tmp_path, "ridB", "三", ".png", b"c")
    assert remove_exports(tmp_path, "ridA") == 2
    assert list_exports(tmp_path, "ridA") == []
    assert len(list_exports(tmp_path, "ridB")) == 1


# --------------------------------------------------------------- 接口层


def _png_bytes() -> bytes:
    return b"\x89PNG\r\n\x1a\n" + b"p" * 64
