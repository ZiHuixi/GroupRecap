# -*- coding: utf-8 -*-
"""验证默认控制台、显式无窗口构建与发行包内容。"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import build  # noqa: E402 - 需要先把 tools/ 放进 sys.path


def _flags(*, windowed: bool) -> list[str]:
    return build.pyinstaller_args(windowed=windowed)


def test_default_build_has_a_console():
    """默认（windowed=False）必须是 --console，且绝不能同时带 --windowed。"""

    args = _flags(windowed=False)
    assert "--console" in args
    assert "--windowed" not in args


def test_build_embeds_grouprecap_icon():
    args = _flags(windowed=False)
    icon_index = args.index("--icon")
    assert Path(args[icon_index + 1]).name == "grouprecap.ico"
    assert Path(args[icon_index + 1]).is_file()


def test_windowed_build_is_opt_in():
    """--windowed 只在显式要求时出现。"""

    args = _flags(windowed=True)
    assert "--windowed" in args
    assert "--console" not in args


def test_build_cli_defaults_to_console(tmp_path, monkeypatch):
    """命令行默认不传 --windowed；只有显式传了才走无控制台。"""

    seen: list[bool] = []

    def _fake_args(*, windowed: bool):
        seen.append(windowed)
        return ["--console"]

    monkeypatch.setattr(build, "pyinstaller_args", _fake_args)
    monkeypatch.setattr(build, "run_pyinstaller", lambda _args: 0)
    monkeypatch.setattr(build, "copy_web_dist", lambda: None)
    monkeypatch.setattr(build, "copy_templates", lambda: None)
    monkeypatch.setattr(build, "dir_size", lambda _p: (0, 0))
    monkeypatch.setattr(build, "make_zip", lambda _v: Path("fake.zip"))
    monkeypatch.setattr(build, "version", lambda: "0.0.0")
    # This checks CLI flags without relying on a generated frontend bundle.
    frontend = tmp_path / "web" / "dist"
    frontend.mkdir(parents=True)
    (frontend / "index.html").touch()
    (tmp_path / "LICENSE").touch()
    docs = tmp_path / "docs"
    docs.mkdir()
    for name in ("NAPCAT_USAGE.md", "CORPUS-OPERATIONS.md"):
        (docs / name).touch()
    dist = tmp_path / "dist"
    binary = dist / "GroupRecap" / "GroupRecap.exe"
    binary.parent.mkdir(parents=True)
    binary.touch()
    monkeypatch.setattr(build, "ROOT", tmp_path)
    monkeypatch.setattr(build, "DIST", dist)
    monkeypatch.setattr(build, "BUILD", tmp_path / "build")

    with pytest.raises(SystemExit, match=build.WEB_LICENSES):
        build.main(["--no-zip", "--keep"])
    (frontend / build.WEB_LICENSES).write_text('# Licenses', encoding='utf-8')

    build.main(["--no-zip", "--keep"])
    assert seen == [False]
    build.main(["--no-zip", "--keep", "--windowed"])
    assert seen == [False, True]


def test_zip_excludes_used_deployment_data(tmp_path, monkeypatch):
    import zipfile
    monkeypatch.setattr(build, 'DIST', tmp_path)
    root = tmp_path / build.NAME
    (root / 'data' / 'napcat').mkdir(parents=True)
    (root / 'data' / 'napcat' / 'connection.json').write_text('synthetic secret')
    (root / 'data' / 'history.json').write_text('synthetic private messages')
    (root / 'GroupRecap.exe').write_bytes(b'synthetic executable')
    (root / 'napcat-runtime').mkdir()
    (root / 'napcat-runtime' / 'distribution.json').write_text('{}')
    with zipfile.ZipFile(build.make_zip('test')) as archive:
        names = archive.namelist()
        assert names == ['GroupRecap/GroupRecap.exe', 'GroupRecap/napcat-runtime/distribution.json']
