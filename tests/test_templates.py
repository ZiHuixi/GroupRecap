# -*- coding: utf-8 -*-
"""模板渲染（app/render/templates.py）与两条导出接口。

模板是纯静态文件（index.html + style.css + app.js + manifest.json + 共享层
六个 js）。导出时要拼成**一份**自包含 HTML：拷到任何地方双击就能看，不需要
后端、不需要同目录的脚本。这组用例钉住的就是「拼得完整、拼得安全、拼得对」。

三类风险各自对应一组用例：

* **拼不完整**：锚点对不上（模板被改过）、共享层少一个文件、内联之后仍残留
  script src / link href —— 这几种失败在浏览器里只表现为「某块没渲染」或
  「页面白屏」，用户根本不知道断在哪，所以必须在后端就报错；
* **拼得不安全**：报告数据里有 </script>（群名、文件名真的可能带斜杠）会被
  HTML 解析器当成脚本结束，整页截断；U+2028/U+2029 裸在 JS 字符串字面量里
  会让整段脚本语法错误；
* **拼得不对**：导出 HTML 里还留着 /api/avatar 链接（单文件版没有后端，
  每张头像都会 404）、模板 id 拼进文件路径时越界。

全部合成数据；模板目录读的是仓库里真实的 templates/emoji（渲染是纯字符串
操作，不依赖网络与浏览器）。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app.api.jobs as jobs_module
from app.render import templates as templates_module
from app.render.templates import (
    MAX_COLUMNS,
    TemplateError,
    default_template,
    list_templates,
    read_manifest,
    render,
    template_detail,
    template_dir,
    template_pages,
    template_root,
)
from app.server import create_app
from tests._helpers import leaderboard_fixture, write_export as write_qce


def _clear_registry() -> None:
    registry = jobs_module.REGISTRY
    with registry._lock:
        registry._jobs.clear()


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
    return payload["report_id"], payload


# --------------------------------------------------------------- 定位与清单


def test_模板目录读得到真实的_emoji_模板() -> None:
    base = template_root()
    assert base.is_dir(), "仓库里必须有 templates/ 目录"
    assert (base / "emoji" / "index.html").is_file()
    assert (base / "_shared" / "engine.js").is_file()


def test_列出模板给出前端画下拉要的字段() -> None:
    rows = list_templates()
    assert rows, "至少要有一个模板"
    row = rows[0]
    assert row["id"] == "emoji"
    for field in ("name", "tagline", "version", "standard", "accent", "accent2"):
        assert isinstance(row[field], str) and row[field], field
    #: 这两个是数字，前端用来显示「30 屏 · 支持 56 块」
    assert row["scenes"] == 30
    assert row["supports"] == 56


def test_默认模板是列表第一个() -> None:
    assert default_template() == list_templates()[0]["id"]


def test_没有模板时报错而不是返回空字符串(tmp_path: Path) -> None:
    empty = tmp_path / "templates"
    empty.mkdir()
    assert list_templates(empty) == []
    with pytest.raises(TemplateError):
        default_template(empty)


def test_跳过下划线开头与读不出清单的目录(tmp_path: Path) -> None:
    base = tmp_path / "templates"
    base.mkdir()
    (base / "_shared").mkdir()          #: 共享层不是模板
    broken = base / "broken"
    broken.mkdir()
    (broken / "index.html").write_text("<html></html>", encoding="utf-8")
    (broken / "manifest.json").write_text("{not json", encoding="utf-8")
    ok = base / "ok"
    ok.mkdir()
    (ok / "index.html").write_text("<html></html>", encoding="utf-8")
    (ok / "manifest.json").write_text(json.dumps({"name": "好模板"}), encoding="utf-8")

    rows = list_templates(base)
    assert [r["id"] for r in rows] == ["ok"]


# --------------------------------------------------------------- 分屏（§5.3）


def test_模板分屏按清单原序返回全部屏() -> None:
    """模板分屏就是 manifest.layout 的逐屏投影，顺序与屏数都要对得上。"""

    manifest = read_manifest(template_dir("emoji"))
    pages = template_pages("emoji")
    assert len(pages) == len(manifest["layout"])
    assert [page["id"] for page in pages] == [scene["id"] for scene in manifest["layout"]]


def test_模板分屏每行给出编辑器要的字段() -> None:
    """十个字段齐备；weight 缺省 50、columns 落在 1–MAX_COLUMNS。"""

    page = template_pages("emoji")[0]
    for field in ("id", "label", "title", "lede", "glyph", "accent", "weight", "columns", "blocks", "limits"):
        assert field in page, field
    assert page["id"] == "cover"
    assert isinstance(page["weight"], int)
    assert 1 <= page["columns"] <= MAX_COLUMNS
    assert isinstance(page["blocks"], list)


def test_模板分屏把越界的列数收成_1(tmp_path: Path) -> None:
    """清单里写 columns=7 也不能原样透出去 —— 渲染端只认 1–4。"""

    base = tmp_path / "templates"
    base.mkdir()
    ok = base / "ok"
    ok.mkdir()
    (ok / "index.html").write_text("<html></html>", encoding="utf-8")
    layout = [
        {"id": "cover", "blocks": [], "columns": 7},
        {"id": "end", "blocks": [], "columns": "3"},
    ]
    (ok / "manifest.json").write_text(
        json.dumps({"name": "好模板", "layout": layout}), encoding="utf-8"
    )
    pages = template_pages("ok", base)
    assert [page["columns"] for page in pages] == [1, 1]


def test_模板详情带出分屏而列表不带() -> None:
    """列表是给下拉框用的轻量行，分屏只在详情里 —— 否则每打开一次下拉就要搬 30 屏。"""

    assert "pages" not in list_templates()[0]
    detail = template_detail("emoji")
    assert isinstance(detail["pages"], list) and detail["pages"]


def test_模板分屏透传占比并丢掉越界值(tmp_path: Path) -> None:
    """manifest 里声明的 spans 要能到编辑器；越界 / 指不到块 / 非整数一律裁掉。

    这条盯的是「模板写了跨列、打开编辑器却是单列」那类静默丢字段 —— 占比是
    §2.2 的可选键，丢了不报错，只是用户看到的排版和模板作者写的不一样。
    """

    base = tmp_path / "templates"
    base.mkdir()
    ok = base / "ok"
    ok.mkdir()
    (ok / "index.html").write_text("<html></html>", encoding="utf-8")
    layout = [
        {
            "id": "cover",
            "blocks": ["a.one", "b.two", "c.three"],
            "columns": 3,
            #: a.one 合法；b.two 越界（4 > 3）；c.three 不是整数；zzz 指不到块。
            "spans": {"a.one": 3, "b.two": 4, "c.three": "2", "zzz": 2},
        },
        #: 没写 columns 的屏按 1 列算 —— 那时 span 只能是 1，整键不落。
        {"id": "flat", "blocks": ["a.one"], "spans": {"a.one": 2}},
    ]
    (ok / "manifest.json").write_text(
        json.dumps({"name": "好模板", "layout": layout}), encoding="utf-8"
    )
    pages = template_pages("ok", base)
    assert pages[0]["spans"] == {"a.one": 3}
    assert "spans" not in pages[1]


def test_模板分屏没写占比时一个字节都不多() -> None:
    """仓库里的 emoji 模板没有声明 spans / specs —— 这两个键就不该出现。

    老模板的输出必须逐字节不变：条件式落键（裁空不落）就是为了这个。
    """

    for page in template_pages("emoji"):
        assert "spans" not in page
        assert "specs" not in page


def test_模板分屏与_plan_裁占比用同一份口径() -> None:
    """_scene_row 与 plan_pages 都调 templates.clip_spans —— 同一份输入同一个输出。

    两份各自裁形时最容易出的事故是「模板能存、用户存不了」（或反过来），而两边
    都不报错。这里直接钉住「同一份函数」这个事实。
    """

    raw = {"a": 2, "b": 9, "c": True, "d": 1}
    blocks = ["a", "b", "c", "d"]
    assert templates_module.clip_spans(raw, blocks, 3) == {"a": 2, "d": 1}
    assert templates_module.clip_spans(raw, blocks, 3) == templates_module.clip_spans(
        raw, blocks, 3
    )
def test_模板分屏读不到清单时抛_TemplateError() -> None:
    """模板目录不在 / 清单坏了 → 报错，不返回空列表（空列表会被当成「这个模板没分屏」）。"""

    with pytest.raises(TemplateError):
        template_pages("不存在的模板")


# --------------------------------------------------------------- 路径安全


def test_模板_id_不许带路径分隔符() -> None:
    for bad in ("../emoji", "emoji/../emoji", "..", "", "a" * 40, "Emoji"):
        with pytest.raises(TemplateError):
            template_dir(bad)


def test_模板_id_合法但目录不存在时报错(tmp_path: Path) -> None:
    with pytest.raises(TemplateError):
        template_dir("no_such_template")


def test_目录里没有_index_html_就算不可用(tmp_path: Path) -> None:
    base = tmp_path / "templates"
    (base / "half").mkdir(parents=True)
    (base / "half" / "manifest.json").write_text("{}", encoding="utf-8")
    with pytest.raises(TemplateError):
        template_dir("half", base)


def test_清单不是_JSON_对象时报错(tmp_path: Path) -> None:
    base = tmp_path / "templates" / "x"
    base.mkdir(parents=True)
    (base / "manifest.json").write_text("[1,2]", encoding="utf-8")
    with pytest.raises(TemplateError):
        read_manifest(base)


def test_清单缺文件时报错(tmp_path: Path) -> None:
    base = tmp_path / "templates" / "x"
    base.mkdir(parents=True)
    with pytest.raises(TemplateError):
        read_manifest(base)


# --------------------------------------------------------------- 内联安全


def test_数据里的_script_闭合标签被转义() -> None:
    """群名/文件名里真的会出现 </script>，裸着内联会把页面当场截断。"""

    html = render("emoji", {"meta": {"group": "</script><b>x</b>"}})
    assert "</script><b>x</b>" not in html
    assert "<\\/script>" in html


def test_行分隔符被转义成_u2028() -> None:
    """U+2028 在 JS 里是换行符，裸在字符串字面量里会让整段脚本语法错误。"""

    html = render("emoji", {"meta": {"group": "a\u2028b\u2029c"}})
    assert "\u2028" not in html
    assert "\u2029" not in html
    assert "\\u2028" in html and "\\u2029" in html


def test_中文不被转成_unicode_转义() -> None:
    """ensure_ascii=False：一份中文报告不该为了转义凭空胖三分之一。"""

    html = render("emoji", {"meta": {"group": "青大骡德岛"}})
    assert "青大骡德岛" in html
    assert "\\u975e" not in html


# --------------------------------------------------------------- 组装完整性


def test_单文件里没有任何外部引用() -> None:
    """拷到别处双击就能开：不许留 <script src> / <link href>。"""

    html = render("emoji", {"meta": {"report_id": "r1"}})
    assert templates_module._EXTERNAL_REF.search(html) is None
    for leftover in ("data.js", "plan.js", "app.js", "style.css", "../_shared"):
        assert 'src="./%s"' % leftover not in html
        assert 'href="./%s"' % leftover not in html


def test_单文件里注入了数据_清单_头像标记() -> None:
    html = render("emoji", {"meta": {"report_id": "r1"}, "leaderboards": {}})
    assert "window.__REPORT_DATA__ = " in html
    assert "window.__REPORT_TEMPLATE__ = " in html
    assert "window.__REPORT_STANDALONE__ = true" in html
    #: 必须保持手动启动，否则 engine 自动 boot 与 app.js 会渲染两遍
    assert "window.__REPORT_BOOT_MANUAL__ = true" in html


def test_单文件里没有_plan_时注入_null() -> None:
    html = render("emoji", {"meta": {}})
    assert "window.__REPORT_PLAN__ = null" in html


def test_单文件里带_plan_时注入_plan() -> None:
    plan = {"version": 2, "blocks": [{"key": "msg.count", "title": "自定义"}]}
    html = render("emoji", {"meta": {}}, plan=plan)
    assert "window.__REPORT_PLAN__ = " in html
    assert "自定义" in html
    assert "window.__REPORT_PLAN__ = null" not in html


def test_共享层按出现顺序内联() -> None:
    """顺序即依赖（util → manifest → primitives → engine），不能重排。"""

    html = render("emoji", {"meta": {}})
    marks = ["QQ_UTIL", "QQ_MANIFEST", "QQ_BLOCKS_PRIM", "QQ_ENGINE"]
    positions = [html.find(m) for m in marks]
    assert all(p >= 0 for p in positions), positions
    assert positions == sorted(positions), positions


def test_样式表被内联进_style_标签() -> None:
    html = render("emoji", {"meta": {}})
    assert "<style>" in html
    assert "--acc" in html or "scroll-snap" in html


def test_单文件里打开单文件开关() -> None:
    """单文件版没有本机后端：avatarUrl 不能再拼 /api/avatar（会 404）。

    注意这里断言的是**开关**，不是「文本里没有 /api/avatar 这几个字」——
    engine.js 里那段回退分支本来就要拼这个前缀（网页版走它），源码在单文件里
    当然还在；真正要保证的是运行期走不到它。所以另一半判据放在
    test_单文件的数据段里没有头像链接 里。
    """

    html = render("emoji", {"meta": {"report_id": "r1"}})
    assert "window.__REPORT_STANDALONE__ = true" in html
    #: 开关在 engine.js 之前落盘（engine 在 boot 时才读它）
    assert html.find("__REPORT_STANDALONE__") < html.find("QQ_ENGINE =")


def _data_payload(html: str) -> str:
    """把单文件里 __REPORT_DATA__ 那一行之后、下一个分号之前的内容切出来。"""

    start = html.find("window.__REPORT_DATA__ = ")
    assert start >= 0
    start += len("window.__REPORT_DATA__ = ")
    end = html.find(";\n", start)
    assert end > start
    return html[start:end]


def test_单文件的数据段里没有头像链接() -> None:
    """头像在数据里原样存着（a0001.webp 或裸 uin），不该被后端拼成 /api/avatar 链接。"""

    data = {"meta": {"report_id": "r1"}, "avatars": {"10001": "a0001.webp"}}
    html = render("emoji", data)
    payload = _data_payload(html)
    assert "a0001.webp" in payload
    assert "/api/avatar" not in payload


def test_锚点缺失时报错而不是安静地少内联一段(tmp_path: Path) -> None:
    base = tmp_path / "templates"
    tpl = base / "half"
    tpl.mkdir(parents=True)
    (base / "_shared").mkdir()
    (tpl / "manifest.json").write_text("{}", encoding="utf-8")
    #: 少 <script src="./plan.js"> 这一行
    (tpl / "index.html").write_text(
        '<html><head><link rel="stylesheet" href="./style.css"></head><body>'
        '<script src="./data.js"></script>'
        "<script>window.__REPORT_BOOT_MANUAL__ = true;</script>"
        '<script src="./app.js"></script></body></html>',
        encoding="utf-8",
    )
    (tpl / "style.css").write_text("a{}", encoding="utf-8")
    (tpl / "app.js").write_text("// app", encoding="utf-8")
    with pytest.raises(TemplateError) as err:
        render("half", {"meta": {}}, root=base)
    assert "plan.js" in str(err.value)


def test_锚点出现两次时也报错(tmp_path: Path) -> None:
    base = tmp_path / "templates"
    tpl = base / "twice"
    tpl.mkdir(parents=True)
    (base / "_shared").mkdir()
    (tpl / "manifest.json").write_text("{}", encoding="utf-8")
    (tpl / "index.html").write_text(
        '<html><head><link rel="stylesheet" href="./style.css"></head><body>'
        '<script src="./data.js"></script><script src="./data.js"></script>'
        "<script>window.__REPORT_BOOT_MANUAL__ = true;</script>"
        '<script src="./plan.js"></script><script src="./app.js"></script></body></html>',
        encoding="utf-8",
    )
    (tpl / "style.css").write_text("a{}", encoding="utf-8")
    (tpl / "app.js").write_text("// app", encoding="utf-8")
    with pytest.raises(TemplateError) as err:
        render("twice", {"meta": {}}, root=base)
    assert "不唯一" in str(err.value)


# --------------------------------------------------------------- 接口层


def test_模板列表接口(api) -> None:
    body = api.client.get("/api/templates").json()
    assert body["templates"], body
    assert body["default"] == "emoji"
    row = body["templates"][0]
    assert row["id"] == "emoji" and row["scenes"] == 30


def test_导出单文件_HTML_落盘且自包含(api, report) -> None:
    report_id, _ = report
    resp = api.client.post("/api/export/%s/html" % report_id)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    assert body["template"] == "emoji"
    assert body["htmlBytes"] > 0
    saved = Path(body["htmlPath"])
    assert saved.is_file()
    assert saved.name.startswith(report_id + "-")
    assert saved.suffix == ".html"

    text = saved.read_text(encoding="utf-8")
    #: 三样东西必须真的内联进去了，而不是把模板原样存一份
    assert "window.__REPORT_DATA__ = " in text
    assert "window.__REPORT_TEMPLATE__ = " in text
    assert 'src="./app.js"' not in text


def test_导出单文件_HTML_同时写最终报告(api, report) -> None:
    """导出了成品 = 这份报告的最终形态定了：reports/<rid>.json 必须一起更新。"""

    report_id, _ = report
    api.client.post("/api/export/%s/html" % report_id)
    payload = json.loads(
        (api.data_root / "reports" / (report_id + ".json")).read_text(encoding="utf-8")
    )
    assert "candidate" not in payload["meta"]
    assert payload["meta"]["top_n"] == 200


def test_导出单文件_HTML_套用_plan(api, report) -> None:
    """HTML 里的榜序/标题必须与导出的 JSON 逐格一致 —— 两份 plan 不能不同步。"""

    report_id, _ = report
    api.client.post(
        "/api/plan/%s" % report_id,
        json={"blocks": [{"key": "msg.chars", "on": False}, {"key": "msg.count", "title": "话痨榜"}]},
    )
    resp = api.client.post("/api/export/%s/html" % report_id)
    assert resp.status_code == 200, resp.text
    text = Path(resp.json()["htmlPath"]).read_text(encoding="utf-8")
    payload = json.loads(
        (api.data_root / "reports" / (report_id + ".json")).read_text(encoding="utf-8")
    )
    assert "msg.chars" not in payload["blocks"]["items"]
    assert payload["blocks"]["items"]["msg.count"]["title"] == "话痨榜"
    #: 数据里已经删掉的项，模板不该还画得出来
    assert "msg.chars" not in text.split("window.__REPORT_DATA__ = ", 1)[1].split(";", 1)[0]


def test_导出单文件_HTML_头像内联成_data_URI(api, report) -> None:
    report_id, _ = report
    folder = api.data_root / "candidates" / report_id / "avatars"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "a0001.webp").write_bytes(b"RIFFxxxxWEBP")
    path = api.data_root / "candidates" / report_id / "candidates.json"
    candidates = json.loads(path.read_text(encoding="utf-8"))
    candidates["avatars"] = {"10001": "a0001.webp"}
    path.write_text(json.dumps(candidates, ensure_ascii=False), encoding="utf-8")

    resp = api.client.post("/api/export/%s/html" % report_id)
    assert resp.status_code == 200, resp.text
    text = Path(resp.json()["htmlPath"]).read_text(encoding="utf-8")
    assert "data:image/webp;base64," in text
    #: 数据段里不许再出现 /api/avatar 的拼法（拷出去会 404）
    assert "/api/avatar" not in _data_payload(text)


def test_导出单文件_HTML_可以自己指定模板(api, report) -> None:
    report_id, _ = report
    resp = api.client.post("/api/export/%s/html?template=emoji" % report_id)
    assert resp.status_code == 200, resp.text
    assert resp.json()["template"] == "emoji"


def test_导出单文件_HTML_不认识模板时_503(api, report) -> None:
    report_id, _ = report
    resp = api.client.post("/api/export/%s/html?template=nope" % report_id)
    assert resp.status_code == 503, resp.text
    assert "模板" in resp.json()["detail"]
    assert list((api.data_root / "exports").iterdir()) == []


def test_导出单文件_HTML_拒绝非法_id(api) -> None:
    resp = api.client.post("/api/export/%s/html" % ("x" * 80))
    assert resp.status_code == 404
    assert list((api.data_root / "exports").iterdir()) == []


def test_导出单文件_HTML_候选包不存在时_404(api) -> None:
    assert api.client.post("/api/export/20260101-nope/html").status_code == 404


def test_导出单文件_HTML_名字可自定义(api, report) -> None:
    report_id, _ = report
    resp = api.client.post("/api/export/%s/html?name=%s" % (report_id, "群名"))
    assert resp.status_code == 200, resp.text
    saved = Path(resp.json()["htmlPath"])
    assert saved.name == report_id + "-群名.html"

# --------------------------------------------------------------- 预览（不落盘）


def test_预览返回_HTML_本体而不是_JSON(api, report) -> None:
    """预览的返回值就是能让 iframe 直接吃的 HTML，不经过任何文件路径。"""

    report_id, _ = report
    resp = api.client.post("/api/preview/%s/html" % report_id, json={})
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("text/html")
    text = resp.text
    assert "window.__REPORT_DATA__ = " in text
    assert "window.__REPORT_TEMPLATE__ = " in text
    #: 预览随时在变，缓存一层就会看到上一版
    assert "no-store" in resp.headers.get("cache-control", "")


def test_预览不写导出目录也不写最终报告(api, report) -> None:
    """这是预览与导出的分界线：看一眼不等于定稿。

    注意 `reports/<rid>.json` 在分析跑完时就已经存在了（pipeline 写完才返回），
    所以这里比的是**预览前后有没有被改写**，不是「有没有这个文件」。
    """

    report_id, _ = report
    exports = api.data_root / "exports"
    final = api.data_root / "reports" / (report_id + ".json")
    assert final.is_file(), "分析跑完就该有最终报告（pipeline 写的）"
    before_bytes = final.read_bytes()
    before_exports = sorted(p.name for p in exports.iterdir()) if exports.exists() else []

    resp = api.client.post("/api/preview/%s/html" % report_id, json={})
    assert resp.status_code == 200, resp.text

    after_exports = sorted(p.name for p in exports.iterdir()) if exports.exists() else []
    assert after_exports == before_exports, "预览不许往 data/exports/ 里写东西"
    assert final.read_bytes() == before_bytes, "预览不许改写 reports/<rid>.json"


def test_预览用请求里带的_plan_而不是盘上那份(api, report) -> None:
    """用户改完还没保存时，预览必须反映屏幕上那一份。

    这条是预览存在的理由：读盘上的 plan 会让「改了没反应」，而那看起来
    和渲染坏了完全一样。
    """

    report_id, _ = report
    #: 盘上存一份「改过标题」的 plan
    api.client.post(
        "/api/plan/%s" % report_id,
        json={"blocks": [{"key": "msg.count", "title": "盘上的标题"}]},
    )
    #: 请求体里给一份**不同**的 plan
    resp = api.client.post(
        "/api/preview/%s/html" % report_id,
        json={"plan": {"version": 2, "blocks": [{"key": "msg.count", "title": "屏幕上的标题"}]}},
    )
    assert resp.status_code == 200, resp.text
    payload = _data_payload(resp.text)
    assert "屏幕上的标题" in payload
    assert "盘上的标题" not in payload


def test_预览没带_plan_时退回盘上那份(api, report) -> None:
    """请求体里没有 plan 这个键 ≠ plan 是空。前者是「没话说」，后者是「不要取舍」。"""

    report_id, _ = report
    api.client.post(
        "/api/plan/%s" % report_id,
        json={"blocks": [{"key": "msg.count", "title": "盘上的标题"}]},
    )
    resp = api.client.post("/api/preview/%s/html" % report_id, json={})
    assert resp.status_code == 200, resp.text
    assert "盘上的标题" in _data_payload(resp.text)


def test_预览_plan_为_null_时不做任何取舍(api, report) -> None:
    """显式传 null = 回到规格默认值，不是「读盘」。

    两者在盘上有 plan 时结果完全不同，所以值得单独钉一条。
    """

    report_id, _ = report
    api.client.post(
        "/api/plan/%s" % report_id,
        json={"blocks": [{"key": "msg.chars", "on": False}]},
    )
    resp = api.client.post("/api/preview/%s/html" % report_id, json={"plan": None})
    assert resp.status_code == 200, resp.text
    #: 没做取舍 → 那条「关掉 msg.chars」的指令不该生效
    assert "msg.chars" in _data_payload(resp.text)


def test_预览可以自己指定模板(api, report) -> None:
    report_id, _ = report
    resp = api.client.post(
        "/api/preview/%s/html" % report_id, json={"template": "emoji"}
    )
    assert resp.status_code == 200, resp.text
    assert "window.__REPORT_TEMPLATE__ = " in resp.text


def test_预览不认识模板时_503(api, report) -> None:
    report_id, _ = report
    resp = api.client.post(
        "/api/preview/%s/html" % report_id, json={"template": "nope"}
    )
    assert resp.status_code == 503, resp.text
    assert "模板" in resp.json()["detail"]


def test_预览拒绝非法_id(api) -> None:
    resp = api.client.post("/api/preview/%s/html" % ("x" * 80), json={})
    assert resp.status_code == 404


def test_预览候选包不存在时_404(api) -> None:
    resp = api.client.post("/api/preview/20260101-nope/html", json={})
    assert resp.status_code == 404


def test_预览请求体不是对象时报_400(api, report) -> None:
    """_json_body 的老规矩：解析失败/不是对象一律 400，别冒成 500。"""

    report_id, _ = report
    resp = api.client.post(
        "/api/preview/%s/html" % report_id,
        content=b"[1,2,3]",
        headers={"Content-Type": "application/json"},
    )
    assert resp.status_code == 400

# --------------------------------------------------------------- 出图（imagePlan）


def test_模板列表带出图摘要(api) -> None:
    """前端靠这一行决定「导出图片」按钮能不能点。"""

    body = api.client.get("/api/templates").json()
    row = body["templates"][0]
    images = row["images"]
    assert images is not None
    assert images["count"] == 12
    assert images["ratio"] == "3:4"
    assert images["width"] == 1080 and images["height"] == 1440
    #: 只暴露画下拉要的字段，整份 manifest 不进接口
    assert set(images["cards"][0]) == {"id", "kind", "title"}


def test_导出图片出一批_PNG(api, report) -> None:
    """图片由模板定义版面，不是截图 —— 这条路上完全不启浏览器。"""

    pytest.importorskip("PIL")
    report_id, _ = report
    resp = api.client.post("/api/export/%s/images" % report_id)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    assert body["template"] == "emoji"
    assert body["ratio"] == "3:4"
    assert body["count"] == len(body["images"]) == 12
    for row in body["images"]:
        saved = Path(row["path"])
        assert saved.is_file(), row
        assert saved.suffix == ".png"
        assert saved.name.startswith(report_id + "-emoji-")
        assert saved.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
        assert row["bytes"] > 1000


def test_导出图片跟着_plan_走(api, report) -> None:
    """取舍页关掉的榜，图片里也不该出现 —— 与 HTML 用同一份最终报告。"""

    pytest.importorskip("PIL")
    report_id, _ = report
    api.client.post(
        "/api/plan/%s" % report_id,
        json={"blocks": [{"key": "msg.chars", "on": False}]},
    )
    resp = api.client.post("/api/export/%s/images" % report_id)
    assert resp.status_code == 200, resp.text
    payload = json.loads(
        (api.data_root / "reports" / (report_id + ".json")).read_text(encoding="utf-8")
    )
    assert "msg.chars" not in payload["blocks"]["items"]


def test_导出图片_拒绝非法_id(api) -> None:
    resp = api.client.post("/api/export/%s/images" % ("x" * 80))
    assert resp.status_code == 404
    assert list((api.data_root / "exports").iterdir()) == []


def test_导出图片_候选包不存在时_404(api) -> None:
    assert api.client.post("/api/export/20260101-nope/images").status_code == 404


def test_模板没声明_imagePlan_时_503(api, report, tmp_path, monkeypatch) -> None:
    """「这个模板不出图」是模板的性质，不是用户请求错，所以是 503 不是 400。"""

    box = tmp_path / "plain"
    box.mkdir(parents=True)
    (box / "manifest.json").write_text(
        json.dumps({"id": "plain", "name": "素模板", "supports": ["group.profile"]}),
        encoding="utf-8",
    )
    (box / "index.html").write_text("<html></html>", encoding="utf-8")

    real_dir = templates_module.template_dir

    def fake_dir(template_id, root=None):
        if template_id == "plain":
            return box
        return real_dir(template_id, root)

    monkeypatch.setattr(templates_module, "template_dir", fake_dir)
    report_id, _ = report
    resp = api.client.post("/api/export/%s/images?template=plain" % report_id)
    assert resp.status_code == 503, resp.text
    assert "imagePlan" in resp.json()["detail"]
    assert list((api.data_root / "exports").iterdir()) == []
