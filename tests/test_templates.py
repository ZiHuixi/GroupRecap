# -*- coding: utf-8 -*-
"""模板：门面字段、素材库、单文件渲染。

templates.py 现在只做三件事：

1. 把主题目录变成一个能列出来的门面行（list_templates / template_detail）；
2. 说清一个主题有哪些模块、背景、模块组（catalog），供编辑器画「能拖什么」；
3. 把「报告 JSON + 已经解析好的版式树 + 主题四件套」拼成一份可离线打开的单文件 HTML。

版式本身由 app/render/layout.py 的 build() 解析，**本模块不解析** —— 所以这里的
版式夹具都是手工造的最小树，只为验证内联与锚点替换；真正的屏树规则在
tests/test_layout.py。这也是一条契约：谁的规则谁测，渲染层不该出现第二份解析器。

四件套是 index.html + style.css + renderers.js + manifest.json，外加可选的 _shared/。
单文件版的全部风险最后都落在「拼不完整 / 拼得不安全 / 拼得不对」这三件事上：

* **拼不完整**：六个锚点少一个、锚点出现两次、共享层文件缺失、内联之后仍残留
  script src / link href —— 在浏览器里只表现为某块没渲染或白屏，必须在后端报错；
* **拼得不安全**：报告数据里的 </script> 会截断整页，U+2028/U+2029 会让 JS 语法错；
* **拼得不对**：单文件里不该还留着会分叉的第二份版式副本，也不该有 /api/avatar。

仓库里唯一的主题是 templates/ring。它会被写作者持续调整，所以对它的用例只断言
「装着的主题能被读出来、能被渲染出来」，绝不断言屏数 / 模块数这些会变的具体数字。
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app.api.jobs as jobs_module
from app.render import layout as layout_module
from app.render import templates as templates_module
from app.render.templates import (
    TemplateError,
    default_template,
    list_templates,
    read_manifest,
    render,
    template_detail,
    template_dir,
    template_root,
)
from app.server import create_app
from tests._helpers import leaderboard_fixture, write_export as write_qce

#: 单文件里必须被换掉、换完之后一个都不许剩的六类锚点。
STYLE_ANCHOR = '<link rel="stylesheet" href="./style.css">'
DATA_ANCHOR = '<script src="./data.js"></script>'
LAYOUT_ANCHOR = '<script src="./layout.js"></script>'
APP_ANCHOR = '<script src="./renderers.js"></script>'
BOOT_MARK = "__REPORT_BOOT_MANUAL__"

#: 一个最小可用的主题页面：六个锚点各出现一次。
MINI_INDEX = '''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>小主题</title>
<link rel="stylesheet" href="./style.css">
</head>
<body>
<div id="deck"></div>
<script src="../_shared/mini_util.js"></script>
<script src="../_shared/mini_stage.js"></script>
<script src="./data.js"></script>
<script src="./layout.js"></script>
<script>
/* 启动块占位 */
window.__REPORT_BOOT_MANUAL__ = true;
</script>
<script src="./renderers.js"></script>
</body>
</html>'''


def _clear_registry() -> None:
    registry = jobs_module.REGISTRY
    with registry._lock:
        registry._jobs.clear()


def _manifest(**overrides):
    """一份最小主题清单：两屏（一个 full、一个 half 槽位页），一层子组。"""

    manifest = {
        "formatVersion": 1,
        "id": "mini",
        "name": "小主题",
        "tagline": "一句话说清这个主题",
        "version": "1.0.0",
        "motions": {"cut": "none", "fade": "fade-in"},
        "defaultMotion": "cut",
        "theme": {"accent": "#112233", "accent2": "#445566"},
        "slotModules": {
            "split": {
                "tier": "half",
                "label": "二分",
                "renderer": "split",
                "slots": ["top", "bottom"],
            }
        },
        "modules": {
            "cover": {"kind": "compatible", "tier": "full", "accepts": [], "label": "封面"},
            "rank_half": {
                "kind": "compatible",
                "tier": "half",
                "accepts": ["prim:rank"],
                "label": "排行",
            },
        },
        "groups": {
            "book": {
                "kind": "group",
                "motion": "fade",
                "items": [
                    {"kind": "module", "tier": "full", "module": "cover", "id": "cover"},
                    {
                        "kind": "slot-page",
                        "tier": "half",
                        "slotModule": "split",
                        "contents": {"top": {"module": "rank_half"}},
                        "id": "two",
                    },
                ],
            }
        },
        "defaultPlan": [{"kind": "group", "group": "book"}],
    }
    manifest.update(overrides)
    return manifest


def _write_theme(
    root: Path,
    template_id: str,
    *,
    manifest=None,
    index=None,
    style=".mini { color: #112233; }",
    app="var MINI_APP = 1;",
):
    """在 root 下摆一个主题四件套，返回它的目录。"""

    folder = root / template_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "index.html").write_text(
        MINI_INDEX if index is None else index, encoding="utf-8"
    )
    (folder / "style.css").write_text(style, encoding="utf-8")
    (folder / "renderers.js").write_text(app, encoding="utf-8")
    payload = _manifest() if manifest is None else manifest
    payload.setdefault("id", template_id)
    (folder / "manifest.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )
    return folder


@pytest.fixture()
def theme_root(tmp_path: Path) -> Path:
    """一个独立的主题根目录，带两个共享层文件。"""

    root = tmp_path / "templates"
    shared = root / "_shared"
    shared.mkdir(parents=True)
    (shared / "mini_util.js").write_text("var MINI_UTIL = 1;\n", encoding="utf-8")
    (shared / "mini_stage.js").write_text("var MINI_STAGE = 1;\n", encoding="utf-8")
    _write_theme(root, "mini")
    return root


@pytest.fixture()
def board():
    """一棵手工造的版式树。render 只把它原样内联，不重新解析。"""

    return {
        "theme": "mini",
        "mode": "default",
        "standard": 1,
        "motion": {"name": "cut", "sequence": [], "params": {}},
        "scenes": [
            {
                "id": "cover",
                "tier": "full",
                "background": None,
                "modules": [{"module": "cover", "tier": "full", "source": ""}],
                "motion": {"name": "fade", "css": "fade-in", "params": {}},
                "index": 0,
                "no": "01",
                "group": "book",
                "groupBoundary": "start",
            }
        ],
        "issues": [],
    }


def _embedded(html: str, name: str):
    """切出 window.<name> = ...; 那一段并解回 JSON。

    启动块里不止一条赋值（模板清单、资源表），所以不能简单找第一个 `;\\n</script>`。
    值本身是 json.dumps 出来的（内部换行都被转义），因此「行尾分号 + 下一行是
    另一条赋值或收尾」的那一处才是这个值的结尾。
    """

    mark = "window.%s = " % name
    start = html.find(mark)
    assert start >= 0, "单文件里没有 %s" % name
    start += len(mark)
    probe = start
    while True:
        at = html.find(";\n", probe)
        assert at > start, "%s 没有收尾" % name
        rest = html[at + 2:at + 2 + 8]
        if rest.startswith("window.") or rest.startswith("</script"):
            return json.loads(html[start:at])
        probe = at + 2


def _assert_self_contained(html: str) -> None:
    assert templates_module._EXTERNAL_REF.search(html) is None
    for anchor in (STYLE_ANCHOR, DATA_ANCHOR, LAYOUT_ANCHOR, APP_ANCHOR):
        assert anchor not in html, anchor


# --------------------------------------------------------------- 定位


def test_template_root_is_the_templates_dir() -> None:
    base = template_root()
    assert base.is_dir(), "仓库里必须有 templates/ 目录"
    assert base.name == "templates"


def test_template_dir_rejects_malformed_ids() -> None:
    for bad in ("../ring", "ring/../ring", "..", "", "Ring", "a" * 40, "a.b", "_x"):
        with pytest.raises(TemplateError):
            template_dir(bad)


def test_template_dir_rejects_missing_directory() -> None:
    with pytest.raises(TemplateError):
        template_dir("no_such_template_at_all")


def test_template_dir_only_requires_the_manifest(theme_root: Path) -> None:
    """定位阶段只认清单：入口 HTML 叫什么由清单的 entry.document 说了算。

    以前这里卡死 index.html，于是「把入口改名」在定位阶段就失败、entry.document
    永远轮不到被读。现在定位只看 manifest.json，入口对不对在 render 阶段由
    entry 校验。
    """

    folder = theme_root / "bare"
    folder.mkdir()
    (folder / "manifest.json").write_text("{}", encoding="utf-8")
    assert template_dir("bare", theme_root) == folder


def test_render_rejects_a_missing_entry_document(theme_root: Path, board) -> None:
    """声明了不存在的入口文件，必须报错并点名是哪个文件 —— 不该白屏。"""

    _write_theme(theme_root, "shifted", manifest={"id": "shifted", "entry": {"document": "main.html"}})
    (theme_root / "shifted" / "index.html").unlink()
    with pytest.raises(TemplateError):
        render("shifted", {"meta": {}}, board, root=theme_root)


def test_template_dir_returns_the_directory(theme_root: Path) -> None:
    assert template_dir("mini", theme_root) == theme_root / "mini"


def test_template_dir_rejects_a_root_escape(theme_root: Path) -> None:
    """哪怕 id 形状合法，解析出来也必须仍在主题根目录之内。"""

    outside = theme_root.parent / "outside"
    outside.mkdir()
    (outside / "index.html").write_text("<html></html>", encoding="utf-8")
    with pytest.raises(TemplateError):
        template_dir("outside", theme_root)


# --------------------------------------------------------------- 清单


def test_read_manifest_reads_the_object(theme_root: Path) -> None:
    manifest = read_manifest(theme_root / "mini")
    assert manifest["id"] == "mini"
    assert manifest["formatVersion"] == 1
    assert manifest["defaultPlan"] == [{"kind": "group", "group": "book"}]


def test_read_manifest_rejects_missing_file(theme_root: Path) -> None:
    folder = theme_root / "empty"
    folder.mkdir()
    with pytest.raises(TemplateError):
        read_manifest(folder)


def test_read_manifest_rejects_bad_json(theme_root: Path) -> None:
    folder = theme_root / "broken"
    folder.mkdir()
    (folder / "manifest.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(TemplateError):
        read_manifest(folder)


def test_read_manifest_rejects_non_object(theme_root: Path) -> None:
    folder = theme_root / "listlike"
    folder.mkdir()
    (folder / "manifest.json").write_text("[1,2]", encoding="utf-8")
    with pytest.raises(TemplateError):
        read_manifest(folder)


# --------------------------------------------------------------- 屏数


def test_count_scenes_counts_every_declared_screen() -> None:
    assert templates_module.count_scenes(_manifest()) == 2


def test_count_scenes_expands_nested_groups_in_place() -> None:
    """子组原地展开，自身不额外占一屏 —— 两屏的组嵌进组长里还是两屏。"""

    manifest = _manifest(
        groups={
            "book": {
                "items": [
                    {"kind": "module", "tier": "full", "module": "cover", "id": "a"},
                    {"kind": "group", "group": "part"},
                    {"kind": "module", "tier": "full", "module": "cover", "id": "z"},
                ]
            },
            "part": {
                "items": [
                    {"kind": "module", "tier": "full", "module": "cover", "id": "b"},
                    {"kind": "module", "tier": "full", "module": "cover", "id": "c"},
                ]
            },
        }
    )
    assert templates_module.count_scenes(manifest) == 4


def test_count_scenes_returns_zero_without_a_default_plan() -> None:
    assert templates_module.count_scenes({}) == 0
    assert templates_module.count_scenes(_manifest(defaultPlan=[])) == 0
    assert templates_module.count_scenes(_manifest(defaultPlan="nope")) == 0
    assert templates_module.count_scenes(_manifest(groups={})) == 0


def test_count_scenes_stops_on_a_cycle() -> None:
    """主题自己把组套成环时不能死循环，直接数成 0。"""

    manifest = _manifest(groups={"book": {"items": [{"kind": "group", "group": "book"}]}})
    assert templates_module.count_scenes(manifest) == 0


def test_count_scenes_ignores_non_object_entries() -> None:
    manifest = _manifest(groups={"book": {"items": ["junk", 7, None]}})
    assert templates_module.count_scenes(manifest) == 0


# --------------------------------------------------------------- 列表


FACADE_FIELDS = {
    "id",
    "name",
    "default",
    "tagline",
    "version",
    "standard",
    "scenes",
    "modules",
    "slotModules",
    "groups",
    "accent",
    "accent2",
}


def test_list_templates_gives_the_facade_fields(theme_root: Path) -> None:
    rows = list_templates(theme_root)
    assert [row["id"] for row in rows] == ["mini"]
    assert set(rows[0]) == FACADE_FIELDS


def test_list_templates_standard_is_a_string(theme_root: Path) -> None:
    """清单里写的是数字，门面统一给字符串 —— 前端只做展示，不解析。"""

    row = list_templates(theme_root)[0]
    assert row["standard"] == "1"


def test_list_templates_counts_the_catalogue(theme_root: Path) -> None:
    row = list_templates(theme_root)[0]
    assert row["scenes"] == 2
    assert row["modules"] == 2
    assert row["slotModules"] == 1
    assert row["groups"] == 1


def test_list_templates_carries_the_two_theme_colors(theme_root: Path) -> None:
    row = list_templates(theme_root)[0]
    assert row["accent"] == "#112233"
    assert row["accent2"] == "#445566"


def test_list_templates_standard_fields_fall_back_to_empty(theme_root: Path) -> None:
    _write_theme(theme_root, "spare", manifest={"formatVersion": 1})
    row = [r for r in list_templates(theme_root) if r["id"] == "spare"][0]
    assert row["name"] == "spare"
    assert row["tagline"] == ""
    assert row["version"] == ""
    assert row["accent"] == ""
    assert row["accent2"] == ""


def test_list_templates_sorts_by_directory_name(theme_root: Path) -> None:
    _write_theme(theme_root, "zeta")
    _write_theme(theme_root, "alpha", manifest=_manifest(name="甲"))
    assert [row["id"] for row in list_templates(theme_root)] == ["alpha", "mini", "zeta"]


def test_list_templates_skips_underscore_and_dot_dirs(theme_root: Path) -> None:
    _write_theme(theme_root, "_hidden")
    _write_theme(theme_root, ".cache")
    assert [row["id"] for row in list_templates(theme_root)] == ["mini"]


def test_list_templates_skips_malformed_ids(theme_root: Path) -> None:
    _write_theme(theme_root, "Bad")
    _write_theme(theme_root, "a.b")
    assert [row["id"] for row in list_templates(theme_root)] == ["mini"]


def test_list_templates_skips_dirs_without_an_entry_file(theme_root: Path) -> None:
    """清单在、入口文件不在 —— 列出来也是点进去白屏，直接跳过。"""

    folder = theme_root / "hollow"
    folder.mkdir()
    (folder / "manifest.json").write_text("{}", encoding="utf-8")
    assert [row["id"] for row in list_templates(theme_root)] == ["mini"]


def test_list_templates_skips_broken_manifests(theme_root: Path) -> None:
    """一个坏主题不该让整个下拉 500，也不该出现在下拉里让用户点进去看白屏。"""

    folder = theme_root / "broken"
    folder.mkdir()
    (folder / "index.html").write_text("<html></html>", encoding="utf-8")
    (folder / "manifest.json").write_text("{not json", encoding="utf-8")
    assert [row["id"] for row in list_templates(theme_root)] == ["mini"]


def test_list_templates_returns_empty_for_a_missing_root(tmp_path: Path) -> None:
    assert list_templates(tmp_path / "nowhere") == []


# --------------------------------------------------------------- 详情


def test_template_detail_is_the_facade_plus_a_catalog(theme_root: Path) -> None:
    row = template_detail("mini", theme_root)
    assert set(row) == FACADE_FIELDS | {"catalog"}


def test_template_detail_catalog_lists_modules(theme_root: Path) -> None:
    catalog = template_detail("mini", theme_root)["catalog"]
    rows = {row["id"]: row for row in catalog["modules"]}
    assert set(rows) == {"cover", "rank_half"}
    assert rows["rank_half"]["tier"] == "half"
    assert rows["rank_half"]["accepts"] == ["prim:rank"]
    assert rows["cover"]["label"] == "封面"


def test_template_detail_catalog_module_carries_options_and_data(theme_root: Path) -> None:
    manifest = _manifest()
    manifest["modules"]["rank_half"] = {
        "kind": "compatible",
        "tier": "half",
        "accepts": ["prim:rank"],
        "options": {"showRanks": {"type": "bool", "default": True, "label": "显示名次"}},
        "data": {"limit": 12},
    }
    _write_theme(theme_root, "opt", manifest=manifest)
    rows = {row["id"]: row for row in template_detail("opt", theme_root)["catalog"]["modules"]}
    assert rows["rank_half"]["options"]["showRanks"]["default"] is True
    assert rows["rank_half"]["data"] == {"limit": 12}


def test_template_detail_catalog_module_defaults_are_empty(theme_root: Path) -> None:
    rows = {row["id"]: row for row in template_detail("mini", theme_root)["catalog"]["modules"]}
    assert rows["cover"]["options"] == {}
    assert rows["cover"]["data"] == {}
    assert rows["cover"]["accepts"] == []
    assert rows["cover"]["inputs"] == {}


def test_template_detail_catalog_lists_slot_modules(theme_root: Path) -> None:
    catalog = template_detail("mini", theme_root)["catalog"]
    assert catalog["slotModules"] == [
        {
            "id": "split",
            "tier": "half",
            "label": "二分",
            "renderer": "split",
            "slots": ["top", "bottom"],
        }
    ]


def test_template_detail_catalog_lists_groups(theme_root: Path) -> None:
    catalog = template_detail("mini", theme_root)["catalog"]
    assert [row["id"] for row in catalog["groups"]] == ["book"]
    book = catalog["groups"][0]
    #: 组动效原样透传（字符串简写等价 {name}），条目清单也带上。
    assert book["motion"] == "fade"
    assert book["name"] == "book"
    assert [item["id"] for item in book["items"]] == ["cover", "two"]


def test_template_detail_catalog_lists_motions(theme_root: Path) -> None:
    catalog = template_detail("mini", theme_root)["catalog"]
    assert catalog["motions"] == ["cut", "fade"]
    assert catalog["defaultMotion"] == "cut"
    assert catalog["defaultPlan"] == [{"kind": "group", "group": "book"}]


def test_template_detail_catalog_does_not_resolve_the_layout(theme_root: Path) -> None:
    """素材库只说「有什么」，不说「第一屏画什么」—— 后者要靠数据才解得出。

    画进 catalog 会让「打开编辑器」变成必须先把报告跑完。
    """

    catalog = template_detail("mini", theme_root)["catalog"]
    assert set(catalog) == {
        "modules",
        "slotModules",
        "groups",
        "motions",
        "defaultMotion",
        "defaultPlan",
        "page",
    }


def test_template_detail_rejects_unknown_id(theme_root: Path) -> None:
    with pytest.raises(TemplateError):
        template_detail("nope", theme_root)


def test_template_detail_tolerates_missing_sections(theme_root: Path) -> None:
    _write_theme(theme_root, "thin", manifest={"formatVersion": 1})
    catalog = template_detail("thin", theme_root)["catalog"]
    assert catalog["modules"] == []
    assert catalog["slotModules"] == []
    assert catalog["groups"] == []
    assert catalog["motions"] == []
    assert catalog["defaultMotion"] == ""
    assert catalog["defaultPlan"] == []
    assert catalog["page"] == {}


# --------------------------------------------------------------- 默认主题


def test_default_template_is_the_first_row(theme_root: Path) -> None:
    assert default_template(theme_root) == list_templates(theme_root)[0]["id"]


def test_default_template_raises_when_nothing_is_installed(tmp_path: Path) -> None:
    empty = tmp_path / "templates"
    empty.mkdir()
    assert list_templates(empty) == []
    with pytest.raises(TemplateError):
        default_template(empty)


# --------------------------------------------------------------- 组装：六个锚点


def test_render_fills_all_six_anchors(theme_root: Path, board) -> None:
    html = render("mini", {"meta": {"group": "测试群"}}, board, root=theme_root)
    _assert_self_contained(html)
    assert "<style>" in html
    assert "window.__REPORT_DATA__ = " in html
    assert "window.__REPORT_LAYOUT__ = " in html
    assert "window.__REPORT_TEMPLATE__ = " in html


def test_render_inlines_the_stylesheet(theme_root: Path, board) -> None:
    html = render("mini", {"meta": {}}, board, root=theme_root)
    assert ".mini { color: #112233; }" in html


def test_render_inlines_the_theme_script(theme_root: Path, board) -> None:
    html = render("mini", {"meta": {}}, board, root=theme_root)
    assert "var MINI_APP = 1;" in html


def test_render_inlines_the_data(theme_root: Path, board) -> None:
    html = render("mini", {"meta": {"group": "测试群"}}, board, root=theme_root)
    assert _embedded(html, "__REPORT_DATA__") == {"meta": {"group": "测试群"}}


def test_render_inlines_the_layout(theme_root: Path, board) -> None:
    """版式由 layout.build 算好后传进来，渲染层只负责搬进去，不再算一遍。"""

    html = render("mini", {"meta": {}}, board, root=theme_root)
    payload = _embedded(html, "__REPORT_LAYOUT__")
    assert payload["scenes"][0]["id"] == "cover"
    assert payload["scenes"][0]["no"] == "01"
    assert payload["motion"]["name"] == "cut"
    assert payload["scenes"][0]["motion"]["name"] == "fade"


def test_render_keeps_the_layout_verbatim(theme_root: Path) -> None:
    """传什么就内联什么，渲染层不许顺手裁字段或补默认值。"""

    board = {"scenes": [], "issues": [{"where": "x", "code": "y", "message": "z"}]}
    html = render("mini", {"meta": {}}, board, root=theme_root)
    assert _embedded(html, "__REPORT_LAYOUT__") == board


def test_render_writes_the_boot_block(theme_root: Path, board) -> None:
    html = render("mini", {"meta": {}}, board, root=theme_root)
    assert "window.__REPORT_BOOT_MANUAL__ = true" in html
    assert _embedded(html, "__REPORT_TEMPLATE__")["id"] == "mini"


def test_render_writes_the_boot_block_exactly_once(theme_root: Path, board) -> None:
    """启动块重复 = 舞台 boot 两次 = 屏幕上是两份封面。"""

    html = render("mini", {"meta": {}}, board, root=theme_root)
    assert html.count(BOOT_MARK) == 1


def test_render_replaces_the_placeholder_script_wholesale(theme_root: Path, board) -> None:
    """按标记名定位整块 script：主题里那行占位注释不该残留在成品里。"""

    html = render("mini", {"meta": {}}, board, root=theme_root)
    assert "启动块占位" not in html


def test_render_keeps_the_manual_boot_flag_set(theme_root: Path, board) -> None:
    """必须保持手动启动，否则舞台自动 boot 与主题 renderers.js 会各渲染一遍。"""

    html = render("mini", {"meta": {}}, board, root=theme_root)
    assert html.find("__REPORT_BOOT_MANUAL__") < html.find("var MINI_APP = 1;")


def test_render_no_longer_embeds_a_plan_copy(theme_root: Path, board) -> None:
    """旧版单文件还内联一份「取舍方案」，与实际画面各说各话。

    新契约里版式只由 theme + layout.build 决定，页面里不该再有第二份副本。
    """

    html = render("mini", {"meta": {}}, board, root=theme_root)
    assert "__REPORT_PLAN__" not in html


# --------------------------------------------------------------- 组装：共享层


def test_render_inlines_shared_layers_in_source_order(theme_root: Path, board) -> None:
    """顺序即依赖：主题脚本必须在共享层之后才执行。"""

    html = render("mini", {"meta": {}}, board, root=theme_root)
    util = html.find("var MINI_UTIL = 1;")
    stage = html.find("var MINI_STAGE = 1;")
    app = html.find("var MINI_APP = 1;")
    assert 0 <= util < stage < app


def test_render_raises_for_a_missing_shared_file(theme_root: Path, board) -> None:
    index = MINI_INDEX.replace(
        '<script src="../_shared/mini_util.js"></script>',
        '<script src="../_shared/absent.js"></script>',
    )
    _write_theme(theme_root, "noshared", index=index)
    with pytest.raises(TemplateError) as err:
        render("noshared", {"meta": {}}, board, root=theme_root)
    assert "absent.js" in str(err.value)


def test_render_refuses_a_shared_file_referenced_twice(theme_root: Path, board) -> None:
    """同一份共享层被引两次：不替主题去重，也不猜哪一处该留 —— 直接报错。

    _inline_shared 的注释说「不去重、如实内联两次」，但实际走的是 _swap，
    而 _swap 要求锚点唯一，所以第一次替换就抛错。这里钉的是**实际行为**；
    文档与实现的这处不一致已登记在汇报里（app/render/templates.py:405-425）。
    """

    index = MINI_INDEX.replace(
        '<script src="../_shared/mini_stage.js"></script>',
        '<script src="../_shared/mini_util.js"></script>',
    )
    _write_theme(theme_root, "dup", index=index)
    with pytest.raises(TemplateError) as err:
        render("dup", {"meta": {}}, board, root=theme_root)
    assert "不唯一" in str(err.value)


# --------------------------------------------------------------- 组装：锚点错误


@pytest.mark.parametrize(
    "anchor",
    [STYLE_ANCHOR, DATA_ANCHOR, LAYOUT_ANCHOR, APP_ANCHOR],
)
def test_render_raises_when_an_anchor_is_missing(theme_root: Path, board, anchor: str) -> None:
    """安静地少内联一段，在浏览器里只表现为「某个块没渲染」，用户无从排查。"""

    _write_theme(theme_root, "gap", index=MINI_INDEX.replace(anchor, ""))
    with pytest.raises(TemplateError) as err:
        render("gap", {"meta": {}}, board, root=theme_root)
    assert "找不到锚点" in str(err.value)
    assert anchor in str(err.value)


def test_render_raises_when_an_anchor_appears_twice(theme_root: Path, board) -> None:
    index = MINI_INDEX.replace(DATA_ANCHOR, DATA_ANCHOR + DATA_ANCHOR)
    _write_theme(theme_root, "twice", index=index)
    with pytest.raises(TemplateError) as err:
        render("twice", {"meta": {}}, board, root=theme_root)
    assert "不唯一" in str(err.value)


def test_render_raises_when_the_boot_mark_is_missing(theme_root: Path, board) -> None:
    index = MINI_INDEX.replace(
        "<script>\n/* 启动块占位 */\nwindow.__REPORT_BOOT_MANUAL__ = true;\n</script>",
        "",
    )
    _write_theme(theme_root, "noboot", index=index)
    with pytest.raises(TemplateError) as err:
        render("noboot", {"meta": {}}, board, root=theme_root)
    assert BOOT_MARK in str(err.value)


def test_render_raises_when_the_theme_files_are_unreadable(theme_root: Path, board) -> None:
    folder = _write_theme(theme_root, "half")
    (folder / "style.css").unlink()
    with pytest.raises(TemplateError) as err:
        render("half", {"meta": {}}, board, root=theme_root)
    assert "读不出来" in str(err.value)


# --------------------------------------------------------------- 组装：外链兜底


def test_render_rejects_a_leftover_external_script(theme_root: Path, board) -> None:
    """拷到别处双击就散架 —— 宁可导出时报错，也不要交出一个半截页面。"""

    index = MINI_INDEX.replace(
        DATA_ANCHOR, '<script src="https://cdn.example/x.js"></script>' + DATA_ANCHOR
    )
    _write_theme(theme_root, "remote", index=index)
    with pytest.raises(TemplateError) as err:
        render("remote", {"meta": {}}, board, root=theme_root)
    assert "外部引用" in str(err.value)


def test_render_rejects_a_leftover_external_style(theme_root: Path, board) -> None:
    index = MINI_INDEX.replace(
        STYLE_ANCHOR, '<link rel="preconnect" href="https://cdn.example">' + STYLE_ANCHOR
    )
    _write_theme(theme_root, "remotecss", index=index)
    with pytest.raises(TemplateError) as err:
        render("remotecss", {"meta": {}}, board, root=theme_root)
    assert "外部引用" in str(err.value)


# --------------------------------------------------------------- 组装：内联安全


def test_render_escapes_a_closing_script_in_the_data(theme_root: Path, board) -> None:
    """群名 / 文件名里真的会出现 </script>，裸着内联会把整页截断。"""

    html = render(
        "mini", {"meta": {"group": "</script><b>x</b>"}}, board, root=theme_root
    )
    assert "</script><b>x</b>" not in html
    assert "<\\/script>" in html


def test_render_escapes_the_line_separators(theme_root: Path, board) -> None:
    """U+2028 / U+2029 在 JSON 里合法、在 JS 字符串字面量里是行终止符。"""

    html = render("mini", {"meta": {"group": "a\u2028b\u2029c"}}, board, root=theme_root)
    assert "\u2028" not in html
    assert "\u2029" not in html
    assert "\\u2028" in html
    assert "\\u2029" in html


def test_render_keeps_chinese_readable(theme_root: Path, board) -> None:
    """ensure_ascii=False：一份中文报告不该为了转义凭空胖三分之一。"""

    html = render("mini", {"meta": {"group": "青大骡德岛"}}, board, root=theme_root)
    assert "青大骡德岛" in html
    assert "\\u9752" not in html


def test_render_has_no_avatar_urls(theme_root: Path, board) -> None:
    """单文件版没有本机后端，/api/avatar 拷出去就是 404。"""

    data = {"meta": {}, "avatars": {"10001": "a0001.webp"}}
    html = render("mini", data, board, root=theme_root)
    assert "a0001.webp" in _embedded(html, "__REPORT_DATA__")["avatars"].values()
    assert "/api/avatar" not in html


# --------------------------------------------------------------- 装着的主题（冒烟）


def test_the_shipped_theme_is_listed() -> None:
    """仓库里装着的主题必须能被列出来 —— 只看结构，不断言具体数字。"""

    rows = list_templates()
    assert rows, "至少要装一个主题"
    for row in rows:
        assert set(row) == FACADE_FIELDS
        assert row["id"] and row["standard"] == "1"
        assert row["scenes"] > 0


def test_the_shipped_theme_has_a_catalog() -> None:
    row = template_detail(list_templates()[0]["id"])
    catalog = row["catalog"]
    assert catalog["modules"], "主题必须声明内容模块"
    assert catalog["groups"], "主题必须声明模块组"
    assert catalog["defaultPlan"], "主题必须声明默认版式"
    assert all(module["tier"] in ("full", "half", "third") for module in catalog["modules"])


def test_the_shipped_theme_renders() -> None:
    """真主题走一遍 render：四件套与共享层都能内联掉，成品里没有外链残留。"""

    template_id = list_templates()[0]["id"]
    board = {"theme": template_id, "mode": "default", "scenes": [], "issues": []}
    html = render(template_id, {"meta": {"group": "测试群"}}, board)
    _assert_self_contained(html)
    assert "window.__REPORT_DATA__ = " in html
    assert "window.__REPORT_LAYOUT__ = " in html


def test_the_shipped_theme_exposes_real_motions() -> None:
    catalog = template_detail(list_templates()[0]["id"])["catalog"]
    assert catalog["defaultMotion"] in catalog["motions"]
    #: 契约要求 motions 至少有一项映射到 "none" —— 那是「不打切口」的那一档。
    motions = read_manifest(template_dir(list_templates()[0]["id"]))["motions"]
    assert "none" in motions.values()


# --------------------------------------------------------------- 接口层


def _wait_done(client: TestClient, report_id: str) -> None:
    for _ in range(600):
        body = client.get("/api/report/%s/status" % report_id).json()
        if body.get("done"):
            return
        time.sleep(0.02)
    raise AssertionError("分析没有在预期时间内完成")


@pytest.fixture()
def api(tmp_path: Path):
    _clear_registry()
    data_root = tmp_path / "data"
    src = tmp_path / "src"
    src.mkdir(parents=True, exist_ok=True)
    application = create_app(data_dir=str(data_root))
    try:
        with TestClient(application, raise_server_exceptions=False) as client:
            yield SimpleNamespace(client=client, app=application, data_root=data_root, src=src)
    finally:
        _clear_registry()


@pytest.fixture()
def report(api):
    box = api.src / "tpl"
    box.mkdir(parents=True, exist_ok=True)
    raw = write_qce(box, leaderboard_fixture()).read_bytes()
    resp = api.client.post(
        "/api/report/sync", files={"file": ("tpl.json", raw, "application/json")}
    )
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    report_id = payload["report_id"]
    _wait_done(api.client, report_id)
    return report_id, payload


def test_templates_endpoint_lists_the_installed_themes(api) -> None:
    body = api.client.get("/api/templates").json()
    assert body["templates"], body
    assert set(body["templates"][0]) == FACADE_FIELDS
    assert body["default"] == body["templates"][0]["id"]


def test_templates_endpoint_returns_the_catalog_in_the_detail(api) -> None:
    template_id = api.client.get("/api/templates").json()["default"]
    body = api.client.get("/api/templates/%s" % template_id).json()
    assert set(body["template"]) == FACADE_FIELDS | {"catalog"}
    assert set(body["template"]["catalog"]) == {
        "modules",
        "slotModules",
        "groups",
        "motions",
        "defaultMotion",
        "defaultPlan",
        "page",
    }


def test_templates_endpoint_returns_404_for_an_unknown_theme(api) -> None:
    resp = api.client.get("/api/templates/nope")
    assert resp.status_code == 404
    assert resp.json()["ok"] is False


def test_preview_returns_the_html_itself(api, report) -> None:
    """预览的返回值就是 iframe 能直接吃的 HTML，不经过任何文件路径。"""

    report_id, _ = report
    resp = api.client.post("/api/preview/%s/html" % report_id, json={})
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("text/html")
    _assert_self_contained(resp.text)
    assert "window.__REPORT_DATA__ = " in resp.text


def test_preview_is_never_cached(api, report) -> None:
    report_id, _ = report
    resp = api.client.post("/api/preview/%s/html" % report_id, json={})
    assert "no-store" in resp.headers.get("cache-control", "")


def test_preview_resolves_the_layout_from_the_report(api, report) -> None:
    """报告里有 207 项，画出来的是主题声明的那些屏 —— 解出来的屏树随数据变。"""

    report_id, _ = report
    body = _embedded(
        api.client.post("/api/preview/%s/html" % report_id, json={}).text,
        "__REPORT_LAYOUT__",
    )
    assert body["mode"] == "default"
    assert body["scenes"], "主题至少要解出一屏"
    for scene in body["scenes"]:
        assert set(scene) >= {
            "id",
            "tier",
            "background",
            "modules",
            "motion",
            "groupBoundary",
            "no",
        }
        assert scene["tier"] in ("full", "half", "third")
        assert scene["groupBoundary"] in ("start", "inside", "end", "cut")


def test_preview_uses_the_plan_in_the_body(api, report) -> None:
    """用户在编辑器里改的东西还没保存，预览必须反映屏幕上那一份。

    读盘上的 plan 会让「改了没反应」，而那看起来和渲染坏了完全一样。
    """

    report_id, _ = report
    first = _embedded(
        api.client.post("/api/preview/%s/html" % report_id, json={}).text,
        "__REPORT_LAYOUT__",
    )["scenes"][0]

    api.client.post(
        "/api/plan/%s" % report_id,
        json={"mode": "default", "overrides": {first["id"]: {"data": {"note": "盘上的"}}}},
    )
    resp = api.client.post(
        "/api/preview/%s/html" % report_id,
        json={
            "plan": {
                "mode": "default",
                "overrides": {first["id"]: {"data": {"note": "屏幕上的"}}},
            }
        },
    )
    assert resp.status_code == 200, resp.text
    scene = _embedded(resp.text, "__REPORT_LAYOUT__")["scenes"][0]
    assert scene["modules"][0]["ops"]["note"] == "屏幕上的"


def test_preview_without_a_plan_key_falls_back_to_disk(api, report) -> None:
    """请求体里没有 plan 这个键 ≠ plan 是空。前者是「没话说」，后者是「不要改动」。"""

    report_id, _ = report
    first = _embedded(
        api.client.post("/api/preview/%s/html" % report_id, json={}).text,
        "__REPORT_LAYOUT__",
    )["scenes"][0]
    api.client.post(
        "/api/plan/%s" % report_id,
        json={"mode": "default", "overrides": {first["id"]: {"data": {"note": "盘上的"}}}},
    )

    resp = api.client.post("/api/preview/%s/html" % report_id, json={})
    assert resp.status_code == 200, resp.text
    scene = _embedded(resp.text, "__REPORT_LAYOUT__")["scenes"][0]
    assert scene["modules"][0]["ops"]["note"] == "盘上的"


def test_preview_plan_null_means_no_overrides(api, report) -> None:
    """显式传 null = 回到主题的默认版式，不是「读盘」。"""

    report_id, _ = report
    first = _embedded(
        api.client.post("/api/preview/%s/html" % report_id, json={}).text,
        "__REPORT_LAYOUT__",
    )["scenes"][0]
    api.client.post(
        "/api/plan/%s" % report_id,
        json={"mode": "default", "overrides": {first["id"]: {"data": {"note": "盘上的"}}}},
    )

    resp = api.client.post("/api/preview/%s/html" % report_id, json={"plan": None})
    assert resp.status_code == 200, resp.text
    scene = _embedded(resp.text, "__REPORT_LAYOUT__")["scenes"][0]
    assert "note" not in scene["modules"][0]["ops"]


def test_preview_reports_unmatched_overrides_as_issues(api, report) -> None:
    """合不上的 override 不静默丢：按 id 记一条，前端据此提示「这处改动没生效」。"""

    report_id, _ = report
    resp = api.client.post(
        "/api/preview/%s/html" % report_id,
        json={"plan": {"mode": "default", "overrides": {"ghost": {"data": {"note": "x"}}}}},
    )
    assert resp.status_code == 200, resp.text
    issues = _embedded(resp.text, "__REPORT_LAYOUT__")["issues"]
    ghost = [item for item in issues if item.get("code") == "override"]
    assert ghost and ghost[0]["where"] == "ghost"


def test_preview_does_not_write_anything(api, report) -> None:
    """预览与导出的分界线：看一眼不等于定稿。"""

    report_id, _ = report
    final = api.data_root / "reports" / (report_id + ".json")
    assert final.is_file(), "分析跑完就该有报告"
    before_bytes = final.read_bytes()
    exports = api.data_root / "exports"
    before = sorted(p.name for p in exports.iterdir()) if exports.exists() else []

    assert api.client.post("/api/preview/%s/html" % report_id, json={}).status_code == 200

    after = sorted(p.name for p in exports.iterdir()) if exports.exists() else []
    assert after == before, "预览不许往 exports/ 里写东西"
    assert final.read_bytes() == before_bytes, "预览不许改写最终报告"


def test_preview_rejects_an_unknown_theme(api, report) -> None:
    report_id, _ = report
    resp = api.client.post(
        "/api/preview/%s/html" % report_id, json={"template": "nope"}
    )
    assert resp.status_code == 503, resp.text
    assert "模板" in resp.json()["detail"]


def test_preview_rejects_a_malformed_report_id(api) -> None:
    assert api.client.post("/api/preview/%s/html" % ("x" * 80), json={}).status_code == 404


def test_preview_returns_404_for_an_unknown_report(api) -> None:
    assert api.client.post("/api/preview/20260101-nope/html", json={}).status_code == 404


def test_preview_rejects_a_non_object_body(api, report) -> None:
    report_id, _ = report
    resp = api.client.post(
        "/api/preview/%s/html" % report_id,
        content=b"[1,2,3]",
        headers={"Content-Type": "application/json"},
    )
    assert resp.status_code == 400


def test_export_html_writes_a_self_contained_file(api, report) -> None:
    report_id, _ = report
    resp = api.client.post("/api/export/%s/html" % report_id)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    saved = Path(body["htmlPath"])
    assert saved.is_file()
    assert saved.suffix == ".html"
    assert saved.name.startswith(report_id + "-")
    assert body["htmlBytes"] > 0

    text = saved.read_text(encoding="utf-8")
    _assert_self_contained(text)
    assert "window.__REPORT_DATA__ = " in text
    assert "window.__REPORT_LAYOUT__ = " in text


def test_export_html_summary_speaks_of_items(api, report) -> None:
    """摘要里那一栏是「报告里有多少个分析项」，键名与报告本身对齐。"""

    report_id, _ = report
    body = api.client.post("/api/export/%s/html" % report_id).json()
    assert body["ok"] is True
    assert body["report_id"] == report_id
    assert isinstance(body["items"], int) and body["items"] > 0
    assert body["topN"] == 200
    assert "boards" not in body


def test_export_html_accepts_an_explicit_theme_and_name(api, report) -> None:
    report_id, _ = report
    template_id = api.client.get("/api/templates").json()["default"]
    resp = api.client.post(
        "/api/export/%s/html?template=%s&name=%s" % (report_id, template_id, "群名")
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["template"] == template_id
    assert body["name"] == report_id + "-群名.html"
    assert Path(body["htmlPath"]).name == body["name"]


def test_export_html_rejects_an_unknown_theme(api, report) -> None:
    report_id, _ = report
    resp = api.client.post("/api/export/%s/html?template=nope" % report_id)
    assert resp.status_code == 503, resp.text
    assert "模板" in resp.json()["detail"]
    exports = api.data_root / "exports"
    assert not exports.exists() or list(exports.iterdir()) == []


def test_export_html_rejects_a_malformed_report_id(api) -> None:
    assert api.client.post("/api/export/%s/html" % ("x" * 80)).status_code == 404


def test_export_html_returns_404_for_an_unknown_report(api) -> None:
    assert api.client.post("/api/export/20260101-nope/html").status_code == 404


def test_export_html_also_settles_the_final_report(api, report) -> None:
    """导出了成品 = 这份报告的最终形态定了，reports/<rid>.json 必须跟着更新。"""

    report_id, _ = report
    assert api.client.post("/api/export/%s/html" % report_id).status_code == 200
    payload = json.loads(
        (api.data_root / "reports" / (report_id + ".json")).read_text(encoding="utf-8")
    )
    assert "candidate" not in payload["meta"]
    assert payload["meta"]["top_n"] == 200


def test_export_html_does_not_drop_any分析项(api, report) -> None:
    """导出只换 meta 口径、不动数据：报告里有什么分析项就是什么。"""

    report_id, _ = report
    before = api.client.get("/api/candidates/%s" % report_id).json()["blocks"]["items"]
    assert api.client.post("/api/export/%s/html" % report_id).status_code == 200
    after = json.loads(
        (api.data_root / "reports" / (report_id + ".json")).read_text(encoding="utf-8")
    )["blocks"]["items"]
    assert set(after) == set(before)


def test_export_html_layout_matches_the_preview(api, report) -> None:
    """同一份报告、同一份 plan，预览与导出解出来的屏树必须一致。"""

    report_id, _ = report
    preview = _embedded(
        api.client.post("/api/preview/%s/html" % report_id, json={}).text,
        "__REPORT_LAYOUT__",
    )
    saved = Path(api.client.post("/api/export/%s/html" % report_id).json()["htmlPath"])
    exported = _embedded(saved.read_text(encoding="utf-8"), "__REPORT_LAYOUT__")
    assert [scene["id"] for scene in exported["scenes"]] == [
        scene["id"] for scene in preview["scenes"]
    ]
