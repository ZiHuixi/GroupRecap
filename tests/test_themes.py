# -*- coding: utf-8 -*-
"""内置主题包必须符合报告模板标准并可用于真实报告。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict

import pytest

from app.compose import expand as layout_module
from app.deliver import html as templates_module
from app.deliver import raster_avatars

ROOT = Path(__file__).resolve().parents[1]


def _report() -> Dict[str, object]:
    path = ROOT / "templates" / "_toolkit" / "dataset" / "analysis.json"
    if not path.is_file():
        pytest.skip("没有模板预览数据包")
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def test_standard_is_the_default_installed_theme() -> None:
    assert [row["id"] for row in templates_module.list_templates() if row["default"]] == ["standard"]
    assert templates_module.default_template() == "standard"


def test_standard_manifest_uses_the_new_template_contract() -> None:
    manifest = templates_module.read_manifest(templates_module.template_dir("standard"))
    assert "formatVersion" not in manifest
    assert manifest["version"]
    #: page 只声明真实消费的两个数：编辑器画布比例与输出比例都按它算。
    #: 曾经还要求 unit / mobileFirst / desktop，那三个字段没有任何代码分支，
    #: 已从契约里删掉。当前约束见 templates/_toolkit/CONTRACT.md。
    assert set(manifest["page"]) == {"width", "height"}
    assert "defaultPlan" in manifest
    assert "backgrounds" not in manifest
    assert all("uses" not in module for module in manifest["modules"].values())
    assert any(module.get("inputs") for module in manifest["modules"].values())
    assert any(module.get("accepts") for module in manifest["modules"].values())


@pytest.mark.parametrize("with_avatar", [True, False])
def test_standard_default_plan_resolves_and_exports_self_contained_html(monkeypatch, with_avatar) -> None:
    avatar = ("data:image/webp;base64,"
              "UklGRjwAAABXRUJQVlA4IDAAAADQAQCdASoBAAEAAUAmJaACdLoB+AADsAD+8ut//NgVzXPv9//S4P0uD9Lg/9KQAAA=")
    monkeypatch.setattr(raster_avatars, "group_avatar", lambda group_id: avatar if with_avatar else None)
    report = _report()
    manifest = templates_module.read_manifest(templates_module.template_dir("standard"))
    resolved = layout_module.expand(manifest, report)
    assert len(resolved["scenes"]) == 30
    # Review diagnostics stay available as modules, outside the default story.
    assert not any(m.get('source','').split('::')[0] in {'group.filter','topic.cooccur','qa.seqGap'}
                   for scene in resolved['scenes'] for m in scene['modules'])
    assert all(issue["code"] == "no_display_data" for issue in resolved["issues"])
    html = templates_module.render("standard", report, resolved)
    assert "__REPORT_DATA__" in html and "__REPORT_LAYOUT__" in html
    assert (f'href="{avatar}"' in html) == with_avatar
    assert templates_module._EXTERNAL_REF.search(html) is None


def test_slot_pages_keep_every_named_row_even_when_empty() -> None:
    manifest = templates_module.read_manifest(templates_module.template_dir("standard"))
    resolved = layout_module.expand(manifest, {"roster": [], "results": {}, "measures": {}})
    for scene in resolved["scenes"]:
        if scene["tier"] == "half":
            assert len(scene["modules"]) == 2
        if scene["tier"] == "third":
            assert len(scene["modules"]) == 3
