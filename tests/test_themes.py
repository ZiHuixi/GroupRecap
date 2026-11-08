# -*- coding: utf-8 -*-
"""内置主题包必须符合报告模板标准并可用于真实报告。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict

import pytest

from app.render import layout as layout_module
from app.render import templates as templates_module

ROOT = Path(__file__).resolve().parents[1]


def _report() -> Dict[str, object]:
    path = ROOT / "templates" / "_toolkit" / "dataset" / "report.json"
    if not path.is_file():
        pytest.skip("没有模板预览数据包")
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def test_ring_is_the_only_installed_theme() -> None:
    theme_dirs = sorted(
        path.name for path in (ROOT / "templates").iterdir()
        if path.is_dir() and not path.name.startswith(("_", "."))
    )
    assert theme_dirs == ["ring"]
    assert templates_module.default_template() == "ring"


def test_ring_manifest_uses_the_new_template_contract() -> None:
    manifest = templates_module.read_manifest(templates_module.template_dir("ring"))
    assert manifest["formatVersion"] == 1
    #: page 只声明真实消费的两个数：编辑器画布比例与输出比例都按它算。
    #: 曾经还要求 unit / mobileFirst / desktop，那三个字段没有任何代码分支，
    #: 已从契约里删掉（见 REPORT-TEMPLATE-EDITOR-STANDARD §6.2）。
    assert set(manifest["page"]) == {"width", "height"}
    assert "defaultPlan" in manifest
    assert "backgrounds" not in manifest
    assert all("uses" not in module for module in manifest["modules"].values())
    assert any(module.get("kind") == "template" for module in manifest["modules"].values())
    assert any(module.get("kind") == "compatible" for module in manifest["modules"].values())


def test_ring_default_plan_resolves_and_exports_self_contained_html() -> None:
    report = _report()
    blocks = report.get("blocks") or {}
    manifest = templates_module.read_manifest(templates_module.template_dir("ring"))
    resolved = layout_module.build(
        manifest, None, blocks.get("items") or {}, blocks.get("order") or []
    )
    assert len(resolved["scenes"]) > 0
    assert resolved["issues"] == []
    html = templates_module.render("ring", report, resolved)
    assert "__REPORT_DATA__" in html and "__REPORT_LAYOUT__" in html
    assert templates_module._EXTERNAL_REF.search(html) is None


def test_slot_pages_keep_every_named_row_even_when_empty() -> None:
    manifest = templates_module.read_manifest(templates_module.template_dir("ring"))
    resolved = layout_module.build(manifest, None, {}, [])
    for scene in resolved["scenes"]:
        if scene["tier"] == "half":
            assert len(scene["modules"]) == 2
        if scene["tier"] == "third":
            assert len(scene["modules"]) == 3
