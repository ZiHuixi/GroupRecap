# -*- coding: utf-8 -*-
"""打包脚本的行为约束：默认构建必须带控制台窗口。

2026-11-05 用户实测「双击 exe 没反应」的根因就是 --windowed：没有窗口可关，
退出只能靠页面心跳，而真实机器上页面一个心跳都没发，180 秒后进程悄悄自杀。
所以这里钉死两条：

1. 默认构建 = --console（双击会出黑窗，窗口里打印地址，关窗口即退出）；
2. --windowed 只能显式要求（它是特殊场合的退路，不是默认）。
"""

from __future__ import annotations

import sys
from pathlib import Path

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
