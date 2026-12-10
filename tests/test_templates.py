# -*- coding: utf-8 -*-
"""模板：门面字段、素材库、单文件渲染。

templates.py 现在只做三件事：

1. 把主题目录变成一个能列出来的门面行（list_templates / template_detail）；
2. 说清一个主题有哪些模块、背景、模块组（catalog），供编辑器画「能拖什么」；
3. 把「报告 JSON + 已经解析好的版式树 + 主题四件套」拼成一份可离线打开的单文件 HTML。

版式本身由 app/compose/expand.py 的 build() 解析，**本模块不解析** —— 所以这里的
版式夹具都是手工造的最小树，只为验证内联与锚点替换；真正的屏树规则在
tests/test_layout.py。这也是一条契约：谁的规则谁测，渲染层不该出现第二份解析器。

四件套是 index.html + style.css + renderers.js + manifest.json，外加可选的 _shared/。
单文件版的全部风险最后都落在「拼不完整 / 拼得不安全 / 拼得不对」这三件事上：

* **拼不完整**：六个锚点少一个、锚点出现两次、共享层文件缺失、内联之后仍残留
  script src / link href —— 在浏览器里只表现为某块没渲染或白屏，必须在后端报错；
* **拼得不安全**：报告数据里的 </script> 会截断整页，U+2028/U+2029 会让 JS 语法错；
* **拼得不对**：单文件里不该还留着会分叉的第二份版式副本，也不该有 /api/avatar。

仓库里唯一的主题是 templates/standard。它会被写作者持续调整，所以对它的用例只断言
「装着的主题能被读出来、能被渲染出来」，绝不断言屏数 / 模块数这些会变的具体数字。
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.compose import expand as layout_module
from app.deliver import html as templates_module
from app.deliver.html import (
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




def _manifest(**overrides):
    """一份最小主题清单：两屏（一个 full、一个 half 槽位页），一层子组。"""

    manifest = {
        "id": "mini",
        "version": "1.0.0",
        "name": "小主题",
        "entry": {"document": "index.html", "styles": ["style.css"], "scripts": ["renderers.js"]},
        "tagline": "一句话说清这个主题",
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
            "cover": {"tier": "full", "accepts": [], "label": "封面"},
            "rank_half": {
                                "tier": "half",
                "accepts": ["prim:rank"],
                "label": "排行",
            },
        },
        "groups": {
            "book": {
                "motion": "fade",
                "items": [
                    {"tier": "full", "module": "cover", "id": "cover"},
                    {
                        "tier": "half",
                        "background": "split",
                        "modules": [{"module": "rank_half", "source": "msg.count::main"}],
                        "id": "two",
                    },
                ],
            }
        },
        "defaultPlan": [{"group": "book"}],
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
    payload = {"version": "1.0.0", **(_manifest() if manifest is None else manifest), "id": template_id}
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


def test_large_css_assets_share_the_public_resource_table(theme_root, tmp_path):
    """A bundled Chinese font must not be embedded once per CSS/JS reference."""
    import base64
    from app.deliver.site import site_archive
    from tests._helpers import site_scripts

    folder = theme_root / 'mini'
    font = b'font-test-' * 10_000
    (folder / 'type.woff2').write_bytes(font)
    manifest = _manifest(assets=[{'path': 'type.woff2'}])
    (folder / 'manifest.json').write_text(json.dumps(manifest), encoding='utf8')
    (folder / 'style.css').write_text(
        '@font-face{font-family:Test;src:url("./type.woff2")}\n'
        '.test{background:url("./type.woff2")}\n'
        '/* </script><script>window.injected=true</script> */', encoding='utf8')
    document = render('mini', {}, {'scenes': []}, root=theme_root)
    encoded = base64.b64encode(font).decode()
    assert document.count(encoded) == 1
    assert document.count('window.__REPORT_ASSETS__ = ') == 1
    assert document.count('window.__REPORT_ASSETS__["type.woff2"]') == 2
    assert '</script><script>window.injected' not in document
    archive, _ = site_archive(document)
    target = tmp_path / 'site.zip'
    target.write_bytes(archive)
    code = site_scripts(target)
    assert encoded not in code
    assert 'document.head.appendChild(style)' in code


def test_preview_asset_urls_share_prefix_without_embedding_binary(theme_root):
    folder = theme_root / 'mini'
    (folder / 'icon.png').write_bytes(b'not downloaded during preview')
    (folder / 'manifest.json').write_text(
        json.dumps(_manifest(assets=[{'path': 'icon.png'}])), encoding='utf8')
    document = render('mini', {}, {'scenes': []}, root=theme_root,
                      asset_url_prefix='/api/templates/mini/assets/')
    assert 'Object.fromEntries((window.__REPORT_TEMPLATE__.assets||[]).map' in document
    assert 'not downloaded during preview' not in document
    assert 'encodeURIComponent(path)' in document


def test_repeated_manifest_metadata_restores_exact_values_without_executing_text():
    import shutil
    import subprocess
    node = shutil.which('node')
    if not node:
        pytest.skip('Node is required to execute the offline metadata decoder')
    text = '中文 metadata </script> \\ \\0 " ${literal} \u2028 ' * 6
    manifest = {'modules': {str(i): {'description': text, 'options': [text, i]} for i in range(80)}}
    for literal in ['regular text', '~0']:
        manifest['literal'] = literal
        expression = templates_module._manifest_expression(manifest)
        assert len(expression) < len(templates_module._embed(manifest))
        assert '</script>' not in expression
        result = subprocess.run([node, '-e', 'process.stdout.write(JSON.stringify(' + expression + '))'],
                                check=True, capture_output=True, encoding='utf8')
        assert json.loads(result.stdout) == manifest
    manifest['secondLiteral'] = '\0this string is authored'
    assert templates_module._manifest_expression(manifest) == templates_module._embed(manifest)


@pytest.fixture()
def board():
    """一棵手工造的版式树。render 只把它原样内联，不重新解析。"""

    return {
        "theme": "mini",
        "mode": "default",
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
    for bad in ("../standard", "standard/../standard", "..", "", "Ring", "a" * 40, "a.b", "_x"):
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

    _write_theme(theme_root, "shifted", manifest=_manifest(id="shifted", entry={"document": "main.html", "styles": ["style.css"], "scripts": ["renderers.js"]}))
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
    assert "formatVersion" not in manifest
    assert manifest["defaultPlan"] == [{"group": "book"}]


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
                    {"tier": "full", "module": "cover", "id": "a"},
                    {"group": "part"},
                    {"tier": "full", "module": "cover", "id": "z"},
                ]
            },
            "part": {
                "items": [
                    {"tier": "full", "module": "cover", "id": "b"},
                    {"tier": "full", "module": "cover", "id": "c"},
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

    manifest = _manifest(groups={"book": {"items": [{"group": "book"}]}})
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
    "scenes",
    "modules",
    "slotModules",
    "groups",
    "accent",
    "accent2",
    "hasPreview", "version", "description", "personalScenes", "contentExamples", "posterScopes",
    "author", "updatedAt", "coverage",
}


def test_list_templates_gives_the_facade_fields(theme_root: Path) -> None:
    rows = list_templates(theme_root)
    assert [row["id"] for row in rows] == ["mini"]
    assert set(rows[0]) == FACADE_FIELDS
    assert rows[0]["hasPreview"] is False
    assert rows[0]["author"] == "GroupRecap"
    assert not rows[0]["updatedAt"]


def test_cached_catalogue_reflects_changes_to_the_template_package(theme_root: Path) -> None:
    folder = theme_root / "mini"
    assert list_templates(theme_root)[0]["hasPreview"] is False
    preview = folder / "preview.webp"
    preview.touch()
    assert list_templates(theme_root)[0]["hasPreview"] is True

    entry = folder / "index.html"
    document = entry.read_bytes()
    entry.unlink()
    assert list_templates(theme_root) == []
    entry.write_bytes(document)
    assert list_templates(theme_root)[0]["id"] == "mini"

    manifest_path = folder / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_path.write_text(json.dumps(manifest | {"name": "Updated name"}), encoding="utf-8")
    assert list_templates(theme_root)[0]["name"] == "Updated name"
    preview.unlink()
    assert list_templates(theme_root)[0]["hasPreview"] is False


def test_bundled_template_serves_static_preview(tmp_path: Path) -> None:
    with TestClient(create_app(str(tmp_path / 'data'))) as client:
        templates = client.get('/api/templates').json()['templates']
        standard = next(row for row in templates if row['id'] == 'standard')
        assert standard['hasPreview'] is True
        emoji = next(row for row in templates if row['id'] == 'emoji-pop')
        assert standard['name'] == '群聊纪事'
        for row in (standard, emoji):
            assert row['author'] == 'GroupRecap'
            assert row['authorUrl'] == 'https://github.com/ZiHuixi/GroupRecap'
        assert standard['contentExamples'][:2] == ['开场与表达', '名字与习惯']
        assert emoji['contentExamples'][:2] == ['消息概览', '发言排行']
        assert all(row['updatedAt'] for row in (standard, emoji))
        assert standard['coverage']['covered'] == standard['coverage']['total']
        assert standard['coverage']['extra'] > 0
        assert 0 < emoji['coverage']['covered'] < emoji['coverage']['total']
        assert 0 <= emoji['coverage']['extra'] <= emoji['coverage']['covered']
        assert all(row['description'] and row['personalScenes'] == 10
                   and row['posterScopes'] == ['group', 'person'] for row in (standard, emoji))
        response = client.get('/api/templates/standard/preview')
        assert response.status_code == 200
        assert response.headers['content-type'] == 'image/webp'
        assert response.content[:4] == b'RIFF' and response.content[8:12] == b'WEBP'
        assert client.get('/api/templates/missing/preview').status_code == 404




def test_template_gallery_uses_declared_author_and_update(theme_root: Path) -> None:
    folder = theme_root / "mini"
    manifest_path = folder / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest.update(author={"name": "Example author"}, updatedAt="2026-12-02", releaseNotes="Updates")
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    row = list_templates(theme_root)[0]
    assert (row["author"], row["updatedAt"]) == ("Example author", "2026-12-02")
    manifest["updatedAt"] = "2026-02-30"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    assert list_templates(theme_root) == []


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


@pytest.mark.parametrize("change", [
    {"id": "renamed-directory"},
    {"groups": []},
    {"assets": [{"path": "missing.webp"}]},
    {"entry": {"document": "missing.html", "styles": [], "scripts": []}},
])
def test_invalid_bundle_is_omitted_from_list_and_detail(theme_root, change):
    folder = _write_theme(theme_root, "broken")
    (folder / "manifest.json").write_text(json.dumps(_manifest(id="broken") | change), encoding="utf-8")
    assert [row["id"] for row in list_templates(theme_root)] == ["mini"]
    with pytest.raises(TemplateError):
        template_detail("broken", theme_root)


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
    assert catalog["defaultPlan"] == [{"group": "book"}]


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
        "personalPlan",
        "page",
    }


def test_template_detail_rejects_unknown_id(theme_root: Path) -> None:
    with pytest.raises(TemplateError):
        template_detail("nope", theme_root)


def test_template_detail_tolerates_missing_sections(theme_root: Path) -> None:
    _write_theme(theme_root, "thin", manifest={"modules": {}, "entry": _manifest()["entry"]})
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
    html = render("mini", {"group": {"name": "测试群"}}, board, root=theme_root)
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
    html = render("mini", {"group": {"name": "测试群"}}, board, root=theme_root)
    assert _embedded(html, "__REPORT_DATA__") == {"group": {"name": "测试群"}}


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
    文档与实现的这处不一致已登记在汇报里（app/deliver/html.py:405-425）。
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


@pytest.mark.parametrize("link", [
    '<link rel="preconnect" href="https://cdn.example">',
    '<LINK rel="ICON" HREF = "https://cdn.example/icon.webp">',
    '<link rel="icon" href="./missing.webp">',
])
def test_render_rejects_a_leftover_external_link(theme_root: Path, board, link) -> None:
    index = MINI_INDEX.replace(STYLE_ANCHOR, link + STYLE_ANCHOR)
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


def test_render_allows_markup_text_from_chat(theme_root: Path, board) -> None:
    """聊天原文里的 HTML 文本只是数据，不该被当成页面的外链。"""

    text = '<link rel="icon" href="%PUBLIC_URL%/favicon.ico" />'
    html = render("mini", {"meta": {"group": text}}, board, root=theme_root)
    assert _embedded(html, "__REPORT_DATA__")["meta"]["group"] == text


def test_render_escapes_the_line_separators(theme_root: Path, board) -> None:
    """U+2028 / U+2029 在 JSON 里合法、在 JS 字符串字面量里是行终止符。"""

    html = render("mini", {"meta": {"group": "a\u2028b\u2029c"}}, board, root=theme_root)
    assert "\u2028" not in html
    assert "\u2029" not in html
    assert "\\u2028" in html
    assert "\\u2029" in html


def test_render_keeps_chinese_readable(theme_root: Path, board) -> None:
    """ensure_ascii=False：一份中文报告不该为了转义凭空胖三分之一。"""

    html = render("mini", {"meta": {"group": "绛云鲸栖港"}}, board, root=theme_root)
    assert "绛云鲸栖港" in html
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
        assert set(row) - {"authorUrl"} == FACADE_FIELDS | {"version"}
        assert row["version"]
        assert row["id"] and "standard" not in row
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
    html = render(template_id, {"group": {"name": "测试群"}}, board)
    _assert_self_contained(html)
    assert "window.__REPORT_DATA__ = " in html
    assert "window.__REPORT_LAYOUT__ = " in html


def test_the_shipped_theme_exposes_real_motions() -> None:
    catalog = template_detail(list_templates()[0]["id"])["catalog"]
    assert catalog["defaultMotion"] in catalog["motions"]
    #: 契约要求 motions 至少有一项映射到 "none" —— 那是「不打切口」的那一档。
    motions = read_manifest(template_dir(list_templates()[0]["id"]))["motions"]
    assert "none" in motions.values()
