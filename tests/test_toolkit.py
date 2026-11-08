# -*- coding: utf-8 -*-
"""主题开发套件的两个命令行工具：校验器与工作台。

为什么要有这份测试：`tools/check_theme.py` 有 41 条规则、1700 多行，从写出来那天
起**全部靠人手跑** —— 结果 `check_top()` 少了个 `root` 参数，任何 `assets` 非空的
主题一跑就 `NameError`。`ring` 的 `assets` 是空数组，那层循环一次都没进过，这个洞
就这么藏了一个多月。同理 `theme.py` 的脚手架只要有一处让 A4（innerHTML）或 T3（id
形状）不满意，每个新主题都会一出生就 FAIL。

这里钉的是**行为**，不是实现：给一份最小主题，问工具「你觉得它合不合规」，然后
只断言结论（有几条 FAIL、是哪条规则码），不比对整段输出。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS))

import check_theme  # noqa: E402 - 要先把 tools/ 放进 sys.path


# --------------------------------------------------------------------------- 夹具


def _manifest(theme_id: str, **over) -> dict:
    base = {
        "formatVersion": 1,
        "id": theme_id,
        "name": "样张",
        "version": "0.0.1",
        "description": "测试用主题",
        "default": False,
        "theme": {
            "accent": "#2f6f6b",
            "accent2": "#b8543a",
            "paper": "#f6f3ec",
            "ink": "#1d1b17",
        },
        "entry": {
            "document": "index.html",
            "styles": ["style.css"],
            "scripts": ["renderers.js"],
        },
        "page": {"width": 390, "height": 844},
        "assets": [],
        "modules": {
            "cover": {
                "kind": "template",
                "tier": "full",
                "renderer": "cover",
                "inputs": {"profile": "group.profile"},
                "options": {"kicker": {"type": "text", "label": "眉标", "default": "年度报告"}},
            }
        },
        "slotModules": {},
        "groups": {
            "book": {
                "kind": "group",
                "motion": "rise",
                "items": [{"kind": "module", "id": "cover", "module": "cover"}],
            }
        },
        "defaultPlan": [{"kind": "group", "group": "book"}],
        "motions": {"rise": "fade-up", "cut": "none"},
        "defaultMotion": "cut",
    }
    base.update(over)
    return base


HTML = (
    "<!doctype html>\n<html><head><meta charset=\"utf-8\">"
    "<link rel=\"stylesheet\" href=\"./style.css\"></head><body>\n"
    "<div id=\"deck\"></div>\n"
    "<script src=\"../_shared/util.js\"></script>\n"
    "<script src=\"../_shared/primitives.js\"></script>\n"
    "<script src=\"../_shared/stage.js\"></script>\n"
    "<script src=\"./data.js\"></script>\n"
    "<script src=\"./layout.js\"></script>\n"
    "<script>window.__REPORT_BOOT_MANUAL__ = true;</script>\n"
    "<script src=\"./renderers.js\"></script>\n"
    "</body></html>\n"
)

JS = (
    "window.QQ_THEME = { render: function () {\n"
    "  var s = document.createElement('section');\n"
    "  s.setAttribute('data-scene', 'x');\n"
    "  var m = document.createElement('div');\n"
    "  m.setAttribute('data-mod', 'cover');\n"
    "  s.appendChild(m);\n"
    "  document.getElementById('deck').appendChild(s);\n"
    "} };\n"
)


def _make_theme(root: Path, name: str, manifest: dict, *, html: str = HTML, js: str = JS) -> Path:
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (folder / "index.html").write_text(html, encoding="utf-8")
    (folder / "style.css").write_text(":root { --accent: #2f6f6b; }\n", encoding="utf-8")
    (folder / "renderers.js").write_text(js, encoding="utf-8")
    return folder


def _check(folder: Path) -> tuple[int, int]:
    return check_theme.check_one(str(folder))


def _messages(capsys) -> str:
    return capsys.readouterr().out


# --------------------------------------------------------------------------- 基本行为


def test_a_clean_minimal_theme_passes(tmp_path, capsys):
    """最小合规模板必须 0 FAIL —— 否则脚手架一出生就红。"""

    folder = _make_theme(tmp_path, "ok-theme", _manifest("ok-theme"))
    fails, _warns = _check(folder)
    out = _messages(capsys)
    assert fails == 0, out
    assert "OK" in out


def test_missing_manifest_is_reported(tmp_path, capsys):
    folder = tmp_path / "no-manifest"
    folder.mkdir()
    fails, _warns = _check(folder)
    out = _messages(capsys)
    assert fails >= 1
    assert "T1" in out


def test_broken_json_is_reported(tmp_path, capsys):
    folder = tmp_path / "bad-json"
    folder.mkdir()
    (folder / "manifest.json").write_text("{ not json", encoding="utf-8")
    fails, _warns = _check(folder)
    out = _messages(capsys)
    assert fails >= 1
    assert "T2" in out


# --------------------------------------------------------------------------- 曾经漏掉的洞


def test_assets_do_not_crash_the_checker(tmp_path, capsys):
    """回归：`check_top()` 曾经没有 `root` 参数，assets 非空就 NameError。

    ring 的 `assets` 是空数组，那段循环一次都没进，所以这个洞一直没暴露。
    """

    folder = _make_theme(
        tmp_path,
        "with-assets",
        _manifest(
            "with-assets",
            assets=[{"id": "dot", "path": "assets/dot.png"}],
        ),
    )
    (folder / "assets").mkdir()
    (folder / "assets" / "dot.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 16)
    fails, _warns = _check(folder)
    out = _messages(capsys)
    assert "NameError" not in out
    assert fails == 0, out


def test_missing_asset_file_is_reported(tmp_path, capsys):
    folder = _make_theme(
        tmp_path,
        "ghost-asset",
        _manifest("ghost-asset", assets=[{"id": "ghost", "path": "assets/nope.png"}]),
    )
    fails, _warns = _check(folder)
    out = _messages(capsys)
    assert fails >= 1
    assert "assets.ghost" in out


# --------------------------------------------------------------------------- 单条规则的结论


@pytest.mark.parametrize(
    "over, rule, needle",
    [
        ({"id": "wrong-id"}, "T3", "不一致"),
        ({"formatVersion": "1"}, "T4", "formatVersion"),
        ({"page": {"width": 390}}, "T5", "height"),
        ({"page": {"width": 390, "height": 844, "unit": "px"}}, "T5", "unit"),
        ({"motions": ["fade-up"]}, "M1", "motions"),
        ({"motions": {"rise": "fade-up"}}, "M2", "none"),
        ({"defaultMotion": "nope"}, "M3", "defaultMotion"),
        ({"motion": {"driver": "smooth"}}, "M4", "driver"),
        ({"entry": {"document": "main.html", "styles": [], "scripts": ["renderers.js"]}}, "T1", "main.html"),
    ],
)
def test_single_violation_is_reported(tmp_path, capsys, over, rule, needle):
    folder = _make_theme(tmp_path, "probe", _manifest("probe", **over))
    fails, _warns = _check(folder)
    out = _messages(capsys)
    assert fails >= 1, out
    assert rule in out, out
    assert needle in out, out


def test_legacy_fields_are_rejected(tmp_path, capsys):
    """照旧契约写的清单必须被 X 组拦下来，而不是静默失效。"""

    folder = _make_theme(
        tmp_path,
        "legacy",
        _manifest("legacy", transitions={"rise": "fade-up"}),
    )
    fails, _warns = _check(folder)
    out = _messages(capsys)
    assert fails >= 1
    assert "X1" in out


def test_inner_html_is_rejected(tmp_path, capsys):
    """A4：模板体系里不许出现 innerHTML，拼字符串就是注入。"""

    folder = _make_theme(
        tmp_path,
        "unsafe",
        _manifest("unsafe"),
        js="window.QQ_THEME = { render: function () {\n"
        "  document.getElementById('deck').innerHTML = '<p>x</p>';\n"
        "} };\n",
    )
    fails, _warns = _check(folder)
    out = _messages(capsys)
    assert fails >= 1
    assert "A4" in out


def test_group_referencing_missing_motion_is_reported(tmp_path, capsys):
    manifest = _manifest("ghost-motion")
    manifest["groups"]["book"]["motion"] = "ghost"
    folder = _make_theme(tmp_path, "ghost-motion", manifest)
    fails, _warns = _check(folder)
    out = _messages(capsys)
    assert fails >= 1
    assert "G2" in out


# --------------------------------------------------------------------------- 工作台


def _theme_tool(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-X", "utf8", str(TOOLS / "theme.py"), *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def test_theme_tool_rejects_a_bad_id():
    """id 形状在入口就卡住 —— 不能让作者先建目录再吃 T3。"""

    result = _theme_tool("new", "Bad_ID")
    assert result.returncode != 0
    assert "不合法" in (result.stdout + result.stderr)


def test_scaffold_copies_identity_and_drops_default(tmp_path):
    """`--from` 抄一份时，身份必须换成自己的、`default` 必须落下。"""

    sys.path.insert(0, str(TOOLS))
    import theme  # noqa: E402 - 同目录工具，测试里现用现导

    source = _make_theme(tmp_path, "src", _manifest("src", default=True))
    manifest = theme.copied_manifest(source, "copy", "新名字")
    assert manifest["id"] == "copy"
    assert manifest["name"] == "新名字"
    assert manifest["default"] is False


def test_scaffold_manifest_is_self_consistent():
    """内置脚手架必须自己就能过校验器，否则每个新主题一出生就红。"""

    sys.path.insert(0, str(TOOLS))
    import theme  # noqa: E402

    manifest = theme.scaffold_manifest("scaffold", "脚手架")
    assert manifest["id"] == "scaffold"
    assert manifest["default"] is False
    assert manifest["motions"]
    assert manifest["defaultMotion"] in manifest["motions"]
    assert len(manifest["name"]) <= 12
