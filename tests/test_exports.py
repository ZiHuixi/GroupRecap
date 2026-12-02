"""Filename handling and atomic local site ZIP writes."""

from pathlib import Path

import pytest

from app.deliver.exports import (
    export_path,
    safe_name,
    write_export,
)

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
    path = export_path(tmp_path, "20261029-120000-abcdef", "测试群")
    assert path.name == "20261029-120000-abcdef-测试群.zip"
    assert path.parent == tmp_path


def test_导出路径不会越界(tmp_path: Path) -> None:
    """名字里的 .. 与分隔符已经被 safe_name 剥掉，拼出来必须仍在 root 里。"""

    path = export_path(tmp_path, "rid", "../../逃逸")
    assert path.resolve().parent == tmp_path.resolve()


# --------------------------------------------------------------- 写盘


def test_写导出返回绝对路径且内容一致(tmp_path: Path) -> None:
    data = b"sample ZIP bytes"
    path = write_export(tmp_path, "rid", "群名", data)
    assert path.is_absolute()
    assert path.read_bytes() == data
    #: 临时文件必须已经被 os.replace 掉，不能留在目录里
    assert not list(tmp_path.glob("*.tmp"))


def test_写导出拒绝空内容(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        write_export(tmp_path, "rid", "群名", b"")
    assert list(tmp_path.iterdir()) == []


def test_写导出拒绝超限内容(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        write_export(tmp_path, "rid", "群名", b"1234", max_bytes=3)
    assert list(tmp_path.iterdir()) == []


def test_同名导出覆盖而不是堆积(tmp_path: Path) -> None:
    write_export(tmp_path, "rid", "群名", b"first")
    path = write_export(tmp_path, "rid", "群名", b"second")
    assert path.read_bytes() == b"second"
    assert len(list(tmp_path.iterdir())) == 1


# --------------------------------------------------------------- 列目录与清理
