# -*- coding: utf-8 -*-
"""导出产物落盘（app/render/exports.py）与三个导出接口。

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

import app.api.jobs as jobs_module
from app.render.exports import (
    MAX_EXPORT_BYTES,
    export_path,
    list_exports,
    remove_exports,
    safe_name,
    write_export,
)
from app.server import create_app
from tests._helpers import leaderboard_fixture, write_export as write_qce


def _clear_registry() -> None:
    """清空进程级 JobRegistry（跨 create_app 共享，必须手工隔离）。"""

    registry = jobs_module.REGISTRY
    with registry._lock:
        registry._jobs.clear()


@pytest.fixture()
def api(tmp_path: Path):
    """起一个数据目录隔离的全新 app（与 test_api.py 的同名夹具同构）。

    每个测试文件自己留一份：conftest.py 里只有纯数据夹具，起 app 的夹具
    目前写在 test_api.py 内部，跨文件 import 会把那份文件的模块级状态
    （_seq 计数器、DIST_DIR）一起拖进来。
    """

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
    """一份已经生成的报告：(report_id, 响应体)。"""

    box = api.src / "export"
    box.mkdir(parents=True, exist_ok=True)
    raw = write_qce(box, leaderboard_fixture()).read_bytes()
    resp = api.client.post(
        "/api/report/sync", files={"file": ("export.json", raw, "application/json")}
    )
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    return payload["report_id"], payload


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


def test_导出接口收_JSON_的_dataUrl(api) -> None:
    report_id = "20261029-120000-aaaaaa"
    data_url = "data:image/png;base64," + base64.b64encode(_png_bytes()).decode("ascii")
    resp = api.client.post(
        "/api/report/%s/export" % report_id,
        json={"name": "测试群", "dataUrl": data_url},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    assert body["suffix"] == ".png"
    assert body["bytes"] == len(_png_bytes())
    saved = Path(body["path"])
    assert saved.is_absolute()
    assert saved.read_bytes() == _png_bytes()
    assert saved.name == report_id + "-测试群.png"


def test_导出接口收裸字节(tmp_path: Path) -> None:
    _clear_registry()
    application = create_app(data_dir=str(tmp_path / "data"))
    with TestClient(application, raise_server_exceptions=False) as client:
        report_id = "20261029-120000-bbbbbb"
        resp = client.post(
            "/api/report/%s/export?name=%s" % (report_id, "裸字节"),
            content=b"<html></html>",
            headers={"content-type": "text/html"},
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["suffix"] == ".html"
    assert Path(body["path"]).read_bytes() == b"<html></html>"


def test_导出接口拒绝非法_dataUrl(api) -> None:
    report_id = "20261029-120000-cccccc"
    for bad in (
        {"dataUrl": "data:image/png,notbase64"},
        {"dataUrl": "data:application/pdf;base64,AAAA"},
        {"name": "x"},
    ):
        resp = api.client.post("/api/report/%s/export" % report_id, json=bad)
        assert resp.status_code == 400, bad


def test_导出接口拒绝不像_id_的报告号(api) -> None:
    """白名单正则挡住的不只是「格式不对」，它是路径穿越的第一道闸门。

    注意 "../etc" 这种字面量到不了这里 —— Starlette 的路由会在匹配前就把
    路径规范化掉（/api/report/../etc/export 变成 /api/etc/export，405）。
    真正需要钉住的是**编码过的穿越**：反斜杠、%2F、超长 id、空格。
    """

    for bad in ("..%2Fetc", "a%5Cb", "x" * 65, "20261029%20120000"):
        resp = api.client.post(
            "/api/report/%s/export" % bad,
            json={"dataUrl": "data:image/png;base64,AAAA"},
        )
        assert resp.status_code in (404, 405), bad
    #: 越界请求不能顺手写出文件
    assert list((api.data_root / "exports").iterdir()) == []


def test_列导出口径(api) -> None:
    report_id = "20261029-120000-dddddd"
    data_url = "data:image/png;base64," + base64.b64encode(_png_bytes()).decode("ascii")
    api.client.post("/api/report/%s/export" % report_id, json={"name": "群", "dataUrl": data_url})
    body = api.client.get("/api/report/%s/exports" % report_id).json()
    assert len(body["exports"]) == 1
    assert body["exports"][0]["suffix"] == ".png"
    assert Path(body["dir"]).name == "exports"


def test_定位导出只认_exports_目录里的文件(api) -> None:
    """这个接口会拿前端给的字符串去起 explorer，越界必须 403。"""

    resp = api.client.post("/api/export/reveal", json={"path": "C:\\Windows\\notepad.exe"})
    assert resp.status_code == 403
    resp = api.client.post("/api/export/reveal", json={})
    assert resp.status_code == 400


def test_删除报告会连导出产物一起清(api, report) -> None:
    report_id, _ = report
    data_url = "data:image/png;base64," + base64.b64encode(_png_bytes()).decode("ascii")
    resp = api.client.post(
        "/api/report/%s/export" % report_id, json={"name": "群", "dataUrl": data_url}
    )
    assert resp.status_code == 200, resp.text
    saved = Path(resp.json()["path"])
    assert saved.is_file()

    assert api.client.delete("/api/reports/%s" % report_id).status_code == 200
    assert not saved.exists()


def test_启动时就把导出目录建好(api) -> None:
    """exports/ 由 paths.ensure() 在启动时建，不是第一次导出时才建。

    这个差别在真机上很重要：目录建不出来（权限、只读盘）应该在**启动日志**里
    暴露，而不是等用户点了导出才弹一个错。
    """

    assert (api.data_root / "exports").is_dir()
    assert (api.data_root / "candidates").is_dir()
    assert (api.data_root / "plans").is_dir()


def test_导出_HTML_由服务端直接写盘(api, report, monkeypatch) -> None:
    """HTML 是后端自己拼的，不该先 fetch 下来再上传回去。

    这条钉住「服务端出文件」这件事本身：不经过浏览器，所以受限环境里也不会
    弹「没有权限在此位置保存文件」。
    """

    report_id, _ = report
    from app.api import reports as reports_module

    monkeypatch.setattr(
        reports_module, "_standalone_shell", lambda: '<html><script>window.__GROUPREPORT_DATA__="__GROUPREPORT_DATA__"</script></html>'
    )
    resp = api.client.post("/api/report/%s/export/html?name=%s" % (report_id, "群名"))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["suffix"] == ".html"
    assert body["bytes"] > 0
    saved = Path(body["path"])
    assert saved.is_file()
    assert saved.name == report_id + "-群名.html"
    text = saved.read_text(encoding="utf-8")
    #: 报告 JSON 必须真的嵌进去了，而不是把模板原样存一份
    assert '"__GROUPREPORT_DATA__"' not in text


def test_导出_HTML_缺模板时说清楚而不是写个空文件(api, report, monkeypatch) -> None:
    report_id, _ = report
    from app.api import reports as reports_module

    monkeypatch.setattr(reports_module, "_standalone_shell", lambda: None)
    resp = api.client.post("/api/report/%s/export/html" % report_id)
    assert resp.status_code == 503
    assert "standalone" in resp.json()["detail"]
    assert list((api.data_root / "exports").iterdir()) == []


def test_导出_HTML_也走_id_白名单(api) -> None:
    resp = api.client.post("/api/report/%s/export/html" % ("x" * 65))
    assert resp.status_code in (404, 405)
    assert list((api.data_root / "exports").iterdir()) == []
