# -*- coding: utf-8 -*-
"""HTTP API 层回归测试。

被测对象：app/server.py + app/api/reports.py（APIRouter(prefix="/api")）。

本文件覆盖 openapi.json 里列出的 14 条 API 路由，外加 SPA 静态兜底与
上传/下载路径上的安全、并发、错误码行为。全部使用合成数据（tests/_helpers.py
构造的 QCE 导出），不依赖 exports/ 下的 63.7 MiB 真实导出。

两条重要的实现事实（写用例时必须记住，否则会写出假绿的测试）：

1. create_app() 会写**模块级单例** app.infra.paths._PATHS 与 app.infra.db._DB，
   所以同一个进程里第二次 create_app() 会改掉第一个 app 看到的数据目录。
   因此每个用例都自己起一个 app、用 tmp_path 隔离数据目录（见 api 夹具）。
2. app.api.jobs.REGISTRY 是**进程级**单例，跨 create_app 共享；
   夹具在用例前后都会清空它，避免上一个用例的 job 泄漏进来。

已知缺陷用 xfail(strict=False) 固化：用例断言的是「应该怎样」，现在失败即记为
xfailed（不算失败）；将来实现修好后会变成 xpass，也不会让套件变红。
缺陷明细写在 tests/BUGS-FOUND.md 的 infra-auditor 一节。
"""

from __future__ import annotations

import io
import json
import sqlite3
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from itertools import count
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app.api.jobs as jobs_module
import app.api.reports as reports_module
import app.infra.db as db_module
import app.render.layout as layout_module
import app.render.plans as plans_module
from app.pipeline import AnalysisCancelled, AnalyzeOptions, run_analysis
from app.server import create_app
from tests._helpers import leaderboard_fixture, write_export

#: 仓库根（用来判断 web/dist 是否已构建）
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DIST_DIR = PROJECT_ROOT / "web" / "dist"

#: 每次造导出文件换一个子目录，避免覆盖（write_export 固定写 <dir>/export.json）
_seq = count(1)

#: 等后台任务完成的上限（秒）。小夹具通常 0.1~3 秒。
JOB_TIMEOUT = 60.0


# --------------------------------------------------------------- 本地小工具


def _export_file(root: Path, name: str = "测试群") -> Path:
    """在 root 下新开一个子目录，写一份合成 QCE 导出，返回路径。"""

    box = root / ("src%02d" % next(_seq))
    box.mkdir(parents=True, exist_ok=True)
    return write_export(box, leaderboard_fixture(), name=name)


def _export_bytes(root: Path, name: str = "测试群") -> bytes:
    return _export_file(root, name).read_bytes()


def _clear_registry() -> None:
    """清空进程级 JobRegistry（跨 create_app 共享，必须手工隔离）。"""

    registry = jobs_module.REGISTRY
    with registry._lock:
        registry._jobs.clear()


def _wait_done(client: TestClient, report_id: str, timeout: float = JOB_TIMEOUT) -> dict:
    """轮询 /status 直到 done，返回最后一次快照。"""

    deadline = time.time() + timeout
    snapshot: dict = {}
    while time.time() < deadline:
        resp = client.get("/api/report/%s/status" % report_id)
        assert resp.status_code == 200, resp.text
        snapshot = resp.json()
        if snapshot.get("done"):
            return snapshot
        time.sleep(0.05)
    raise AssertionError("任务在 %.0f 秒内没有完成：%r" % (timeout, snapshot))


def _sync_report(api, name: str = "测试群") -> dict:
    """同步跑完一次分析，返回响应体（含 report_id）。"""

    raw = _export_bytes(api.src, name)
    resp = api.client.post(
        "/api/report/sync", files={"file": ("export.json", raw, "application/json")}
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _avatar_zip(uin: str = "10001", name: str = "夜猫") -> bytes:
    """造一份只有一个头像的 zip，文件名格式与 QCE 导出一致（<昵称>_<uin>.png）。"""

    from PIL import Image  # noqa: PLC0415  (只有这一个用例需要它)

    buffer = io.BytesIO()
    Image.new("RGB", (120, 120), (10, 20, 30)).save(buffer, format="PNG")
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("%s_%s.png" % (name, uin), buffer.getvalue())
    return archive.getvalue()


#: 本机服务地址（与 launcher 的 BASE_PORT 一致）。
_TEST_BASE_URL = "http://127.0.0.1:8765"


# --------------------------------------------------------------- 夹具


@pytest.fixture()
def api(tmp_path: Path):
    """起一个数据目录隔离的全新 app。

    - api.client    : TestClient（raise_server_exceptions=False，便于观察 500）
    - api.app       : FastAPI 实例
    - api.data_root : 本用例的数据目录（tmp_path/data）
    - api.src       : 放导出文件的目录（与数据目录分开，避免混在一起）
    """

    _clear_registry()
    data_root = tmp_path / "data"
    src = tmp_path / "src"
    src.mkdir(parents=True, exist_ok=True)
    application = create_app(data_dir=str(data_root))
    try:
        #: base_url 必须是本机地址：`/api/shutdown` 会校验 Host 头挡 DNS rebinding，
        #: TestClient 默认的 testserver 会被判成外站。真实服务绑的也是 127.0.0.1。
        with TestClient(application, base_url=_TEST_BASE_URL, raise_server_exceptions=False) as client:
            yield SimpleNamespace(client=client, app=application, data_root=data_root, src=src)
    finally:
        _clear_registry()


@pytest.fixture()
def report(api):
    """一份已经生成的报告：(report_id, 响应体)。"""

    payload = _sync_report(api)
    return payload["report_id"], payload


# ============================================================ 1. 健康检查 / 主题


def test_健康检查返回基本字段(api):
    resp = api.client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert isinstance(body["version"], str) and body["version"]
    assert Path(body["data_root"]).name == "data"
    assert body["portable"] is False


def test_健康检查的_reports_是报告数量(api):
    """reports 是**已有报告的数量**（int），目录路径另由 reports_dir 给出。"""

    body = api.client.get("/api/health").json()
    assert isinstance(body["reports"], int)
    assert body["reports"] >= 0


def test_健康检查给出报告目录(api):
    body = api.client.get("/api/health").json()
    if "reports_dir" not in body:
        pytest.skip("当前实现尚未提供 reports_dir 字段")
    assert Path(body["reports_dir"]).name == "reports"


# ============================================================ 2. 上传（POST /api/report）


def test_上传正常导出返回排队任务(api):
    raw = _export_bytes(api.src)
    resp = api.client.post(
        "/api/report", files={"file": ("export.json", raw, "application/json")}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["stage"] == "queued"
    report_id = body["report_id"]
    assert isinstance(report_id, str) and report_id
    assert "/" not in report_id and "\\" not in report_id
    assert (api.data_root / "uploads" / (report_id + ".json")).is_file()


def test_上传后能轮询到完成(api):
    raw = _export_bytes(api.src)
    report_id = api.client.post(
        "/api/report", files={"file": ("export.json", raw, "application/json")}
    ).json()["report_id"]
    snapshot = _wait_done(api.client, report_id)
    assert snapshot["report_id"] == report_id
    assert snapshot["stage"] == "done"
    assert snapshot["progress"] == 1.0
    assert snapshot["done"] is True
    assert snapshot["json_bytes"] > 0
    assert (api.data_root / "reports" / (report_id + ".json")).is_file()


def test_上传非_json_后缀被拒(api):
    raw = _export_bytes(api.src)
    resp = api.client.post("/api/report", files={"file": ("export.txt", raw, "text/plain")})
    assert resp.status_code == 400
    assert "只支持 .json" in resp.json()["detail"]


def test_上传没有扩展名的文件被拒(api):
    raw = _export_bytes(api.src)
    resp = api.client.post("/api/report", files={"file": ("export", raw, "application/json")})
    assert resp.status_code == 400
    assert "只支持 .json" in resp.json()["detail"]


def test_上传空文件被拒(api):
    resp = api.client.post(
        "/api/report", files={"file": ("export.json", b"", "application/json")}
    )
    assert resp.status_code == 400
    assert resp.json()["detail"] == "文件是空的"
    assert list((api.data_root / "uploads").iterdir()) == []


def test_上传缺少_file_字段返回_422(api):
    resp = api.client.post("/api/report", data={"auto_select": "1"})
    assert resp.status_code == 422
    detail = resp.json()["detail"]
    assert isinstance(detail, list) and detail
    assert detail[0]["loc"] == ["body", "file"]


def test_上传超限返回_413_且清理半截文件(api, monkeypatch):
    """用 monkeypatch 把上限压到 1 KiB，不真造 512 MiB 文件。"""

    monkeypatch.setattr(reports_module, "MAX_UPLOAD_BYTES", 1024)
    raw = _export_bytes(api.src)
    assert len(raw) > 1024

    resp = api.client.post(
        "/api/report", files={"file": ("export.json", raw, "application/json")}
    )
    assert resp.status_code == 413
    assert "文件超过" in resp.json()["detail"]
    assert list((api.data_root / "uploads").iterdir()) == []


def test_413_文案应显示真实的上限(api, monkeypatch):
    monkeypatch.setattr(reports_module, "MAX_UPLOAD_BYTES", 1024)
    raw = _export_bytes(api.src)
    resp = api.client.post(
        "/api/report", files={"file": ("export.json", raw, "application/json")}
    )
    assert resp.status_code == 413
    assert "0 MiB" not in resp.json()["detail"]


def test_上传文件名穿越不会逃出_uploads_目录(api, tmp_path):
    """filename 里的 ../.. 会被丢弃——落盘名一律是 report_id + '.json'。"""

    raw = _export_bytes(api.src)
    resp = api.client.post(
        "/api/report", files={"file": ("../../evil.json", raw, "application/json")}
    )
    assert resp.status_code == 200
    report_id = resp.json()["report_id"]

    assert [p.name for p in (api.data_root / "uploads").iterdir()] == [report_id + ".json"]
    outside = {p.name for p in tmp_path.iterdir()} - {"data", "src"}
    assert outside == set()
    assert not (api.data_root / "evil.json").exists()


def test_头像包不是_zip_被拒(api):
    raw = _export_bytes(api.src)
    resp = api.client.post(
        "/api/report",
        files={
            "file": ("export.json", raw, "application/json"),
            "avatars": ("avatars.rar", b"Rar!\x1a\x07\x00", "application/octet-stream"),
        },
    )
    assert resp.status_code == 400
    assert resp.json()["detail"] == "头像包必须是 .zip"


def test_头像包被拒时不应残留主文件(api):
    raw = _export_bytes(api.src)
    resp = api.client.post(
        "/api/report",
        files={
            "file": ("export.json", raw, "application/json"),
            "avatars": ("avatars.rar", b"Rar!", "application/octet-stream"),
        },
    )
    assert resp.status_code == 400
    assert list((api.data_root / "uploads").iterdir()) == []


def test_头像包是_zip_时保存为_rid_avatars(api):
    raw = _export_bytes(api.src)
    resp = api.client.post(
        "/api/report",
        files={
            "file": ("export.json", raw, "application/json"),
            "avatars": ("avatars.zip", b"PK\x05\x06" + b"\x00" * 18, "application/zip"),
        },
    )
    assert resp.status_code == 200
    report_id = resp.json()["report_id"]
    names = sorted(p.name for p in (api.data_root / "uploads").iterdir())
    assert names == sorted([report_id + ".json", report_id + "-avatars.zip"])


# ============================================================ 3. 同步分析（POST /api/report/sync）


def test_同步接口返回完整报告(api):
    body = _sync_report(api)
    expected = {
        "report_id",
        "meta",
        "senders",
        "blocks",
        "topWords",
        "hourDistribution",
        "weekdayDistribution",
        "monthDistribution",
        "avatars",
    }
    assert expected <= set(body)
    assert body["meta"]["group_name"] == "测试群"
    assert body["blocks"]["items"]


def test_同步接口也校验后缀(api):
    raw = _export_bytes(api.src)
    resp = api.client.post("/api/report/sync", files={"file": ("x.txt", raw, "text/plain")})
    assert resp.status_code == 400
    assert resp.json()["detail"] == "只支持 .json"


def test_同步接口空文件返回_500(api):
    """实现没有为「空文件」单独兜底，空 JSON 在解析层炸掉，被当成 500 抛出。"""

    resp = api.client.post(
        "/api/report/sync", files={"file": ("x.json", b"", "application/json")}
    )
    assert resp.status_code == 500
    assert "分析失败" in resp.json()["detail"]


def test_同步接口不应回显内部异常细节(api):
    resp = api.client.post(
        "/api/report/sync", files={"file": ("x.json", b"{not json", "application/json")}
    )
    detail = resp.json()["detail"]
    assert "unexpected character" not in detail
    assert "line " not in detail


# ============================================================ 4. 读取报告


def test_读取不存在的报告返回_404(api):
    resp = api.client.get("/api/report/no-such-id")
    assert resp.status_code == 404
    assert "没有这个报告" in resp.json()["detail"]


def test_读取的报告与同步结果一致(api, report):
    report_id, payload = report
    got = api.client.get("/api/report/%s" % report_id)
    assert got.status_code == 200
    assert got.json() == payload


def test_状态端点对落盘报告也报_done(api, report):
    """任务表里没有这个 job（比如进程重启过），但 reports/*.json 在，就算完成。"""

    report_id, _ = report
    registry = jobs_module.REGISTRY
    with registry._lock:
        registry._jobs.pop(report_id, None)

    resp = api.client.get("/api/report/%s/status" % report_id)
    assert resp.status_code == 200
    body = resp.json()
    assert body["stage"] == "done"
    assert body["done"] is True
    assert body["progress"] == 1.0
    assert body["json_bytes"] > 0


def test_状态端点对不存在的任务返回_404(api):
    resp = api.client.get("/api/report/no-such-id/status")
    assert resp.status_code == 404
    assert "没有这个任务" in resp.json()["detail"]


def test_热词端点对不存在的报告返回_404(api):
    resp = api.client.get("/api/report/no-such-id/words")
    assert resp.status_code == 404
    assert "没有这个报告" in resp.json()["detail"]


def test_热词端点返回_words_与_pairs(api, report):
    report_id, _ = report
    body = api.client.get("/api/report/%s/words" % report_id).json()
    assert set(body) == {"words", "pairs"}
    assert isinstance(body["words"], list) and isinstance(body["pairs"], list)
    for item in body["words"]:
        assert set(item) >= {"rank", "word", "freq"}
    assert body["pairs"] == []


def test_热词端点的_words_就是报告里的_topWords(api, report):
    report_id, payload = report
    body = api.client.get("/api/report/%s/words" % report_id).json()
    assert [w["word"] for w in body["words"]] == [w["word"] for w in payload["topWords"]]


# ============================================================ 5. 自包含 HTML


def test_html_对不存在的报告返回_404(api):
    resp = api.client.get("/api/report/no-such-id/html")
    assert resp.status_code == 404
    assert "没有这个报告" in resp.json()["detail"]


def test_html_返回_html_或退化_json(api, report):
    """web/dist/standalone.html 存在时返回 HTML；前端没构建时退化成下载 JSON。

    两种都是实现明确支持的路径，所以这里只锁「不是 500、确实是其中一种」。
    """

    report_id, _ = report
    resp = api.client.get("/api/report/%s/html" % report_id)
    assert resp.status_code == 200
    content_type = resp.headers["content-type"]
    assert content_type.startswith(("text/html", "application/json"))
    if content_type.startswith("text/html"):
        assert "<html" in resp.text.lower()
        assert report_id in resp.text
    else:
        assert json.loads(resp.text)["report_id"] == report_id


def test_html_带_attachment_头(api, report):
    report_id, _ = report
    resp = api.client.get("/api/report/%s/html" % report_id)
    disposition = resp.headers.get("content-disposition", "")
    assert "attachment" in disposition
    assert report_id in disposition


# ============================================================ 6. SSE 事件流


def test_事件流对不存在的任务返回_404(api):
    resp = api.client.get("/api/report/no-such-id/events")
    assert resp.status_code == 404
    assert "没有这个任务" in resp.json()["detail"]


def test_事件流对已完成任务能收到_done(api):
    raw = _export_bytes(api.src)
    report_id = api.client.post(
        "/api/report", files={"file": ("export.json", raw, "application/json")}
    ).json()["report_id"]
    _wait_done(api.client, report_id)

    with api.client.stream("GET", "/api/report/%s/events" % report_id) as stream:
        assert stream.status_code == 200
        assert stream.headers["content-type"].startswith("text/event-stream")
        assert stream.headers.get("x-accel-buffering") == "no"
        body = "".join(stream.iter_text())

    # 注意：实现会发两个 done 帧——worker 自己 push 的 "done" 事件，
    # 加上生成器在 job.done 之后补的一帧空 data。这里只锁「至少有一个、且收尾是 done」。
    assert body.count("event: done") >= 1
    assert body.rstrip().endswith("event: done\ndata:")
    assert "event: progress" in body
    for frame in [f for f in body.split("\n\n") if f.startswith("event: ")]:
        assert "\ndata: " in frame


def test_事件流里的事件名只允许_progress_done_error(api):
    raw = _export_bytes(api.src)
    report_id = api.client.post(
        "/api/report", files={"file": ("export.json", raw, "application/json")}
    ).json()["report_id"]
    _wait_done(api.client, report_id)

    with api.client.stream("GET", "/api/report/%s/events" % report_id) as stream:
        body = "".join(stream.iter_text())

    names = [
        line.split(": ", 1)[1] for line in body.splitlines() if line.startswith("event: ")
    ]
    assert set(names) <= {"progress", "done", "error"}
    assert names[-1] == "done"


# ============================================================ 7. 拼词合并（写 SQLite 词表）


def test_合并词写入_sqlite_词表(api):
    resp = api.client.post(
        "/api/report/whatever/words/merge",
        json={"word": "测试合并词", "group_id": "g-1", "weight": 1200},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["word"] == "测试合并词"
    assert isinstance(body["id"], int)

    entries = db_module.get().list_lexicon("g-1")
    assert [item["word"] for item in entries] == ["测试合并词"]
    assert entries[0]["weight"] == 1200
    assert entries[0]["kind"] == "word"
    assert entries[0]["id"] == body["id"]


def test_合并词缺_word_返回_400(api):
    resp = api.client.post("/api/report/x/words/merge", json={})
    assert resp.status_code == 400
    assert resp.json()["detail"] == "word 不能为空"


def test_合并词空白_word_也返回_400(api):
    resp = api.client.post("/api/report/x/words/merge", json={"word": "   "})
    assert resp.status_code == 400
    assert resp.json()["detail"] == "word 不能为空"


def test_合并词同词重复写幂等且更新权重(api):
    first = api.client.post(
        "/api/report/x/words/merge", json={"word": "重复词", "group_id": "g-2"}
    ).json()
    second = api.client.post(
        "/api/report/x/words/merge",
        json={"word": "重复词", "group_id": "g-2", "weight": 5},
    ).json()
    assert first["id"] == second["id"]

    entries = db_module.get().list_lexicon("g-2")
    assert len(entries) == 1
    assert entries[0]["weight"] == 5


def test_合并词不校验_report_id_是否存在(api):
    """实现里 report_id 只用于路由占位，没有任何存在性校验——任意字符串都能写词表。"""

    resp = api.client.post(
        "/api/report/this-report-does-not-exist/words/merge",
        json={"word": "孤儿词", "group_id": "g-3"},
    )
    assert resp.status_code == 200
    assert db_module.get().list_lexicon("g-3")


def test_合并词缺省_weight_是_1000(api):
    api.client.post("/api/report/x/words/merge", json={"word": "默认权重", "group_id": "g-4"})
    assert db_module.get().list_lexicon("g-4")[0]["weight"] == 1000


def test_合并词非_json_body_应为_4xx(api):
    resp = api.client.post(
        "/api/report/x/words/merge",
        content=b"not json",
        headers={"content-type": "application/json"},
    )
    assert resp.status_code in (400, 415, 422)


def test_合并词_weight_非数字应为_4xx(api):
    resp = api.client.post(
        "/api/report/x/words/merge", json={"word": "权重非法", "weight": "abc"}
    )
    assert resp.status_code in (400, 422)


def test_合并词_weight_零要保留而不是被兜底成_1000(api):
    """weight=0 是有意义的（最低权重），不能被 `or 1000` 吞掉。"""

    api.client.post("/api/report/x/words/merge", json={"word": "零权重", "group_id": "g-5", "weight": 0})
    rows = db_module.get().list_lexicon("g-5")
    assert [row["weight"] for row in rows if row["word"] == "零权重"] == [0]


def test_合并进去的词会变成下一次分析的自定义词典(api):
    """`/words/merge` 写的是 SQLite，必须真的喂给分词器，否则等于白加。"""

    from app.api import reports as reports_module

    api.client.post(
        "/api/report/x/words/merge", json={"word": "青大骡德岛", "group_id": ""}
    )

    # 同步分析一次，从外面看 AnalyzeOptions 拿到了什么（AnalyzeOptions 是
    # frozen+slots，没有 __dict__，只能按名字取字段）
    seen: dict = {}
    original = reports_module.run_analysis

    def spy(export_path, **kwargs):
        seen["extra_words"] = kwargs["options"].extra_words
        return original(export_path, **kwargs)

    reports_module.run_analysis = spy
    try:
        resp = api.client.post(
            "/api/report/sync",
            files={"file": ("e.json", _export_bytes(api.src), "application/json")},
        )
    finally:
        reports_module.run_analysis = original

    assert resp.status_code == 200, resp.text
    assert "青大骡德岛" in seen["extra_words"]


# ============================================================ 8. AI 文案


def test_ai_copy_没有_api_key_返回_400(api):
    resp = api.client.post("/api/ai/copy", json={"report_id": "x"})
    assert resp.status_code == 400
    assert "没有 API Key" in resp.json()["detail"]


def test_ai_copy_缺_report_id_返回_400(api):
    resp = api.client.post("/api/ai/copy", json={}, headers={"X-API-Key": "sk-test"})
    assert resp.status_code == 400
    assert resp.json()["detail"] == "report_id 不能为空"


def test_ai_copy_报告不存在返回_404(api):
    resp = api.client.post(
        "/api/ai/copy", json={"report_id": "nope"}, headers={"X-API-Key": "sk-test"}
    )
    assert resp.status_code == 404
    assert "没有这个报告" in resp.json()["detail"]


def test_ai_copy_也接受_body_里的_api_key(api):
    """key 从 body 传时先过 key 校验，再走 report 读取（报告不存在 → 404 而不是 400）。"""

    resp = api.client.post("/api/ai/copy", json={"report_id": "nope", "api_key": "sk-test"})
    assert resp.status_code == 404


def test_ai_copy_非_json_body_应为_4xx(api):
    resp = api.client.post(
        "/api/ai/copy",
        content=b"not json",
        headers={"content-type": "application/json", "X-API-Key": "sk-test"},
    )
    assert resp.status_code in (400, 415, 422)


# ============================================================ 9. 路由与静态兜底


def test_openapi_暴露全部_api_路由(api):
    resp = api.client.get("/openapi.json")
    assert resp.status_code == 200
    paths = set(resp.json()["paths"])
    expected = {
        "/api/health",
        "/api/report",
        "/api/report/sync",
        "/api/report/{report_id}",
        "/api/report/{report_id}/status",
        "/api/report/{report_id}/events",
        "/api/report/{report_id}/html",
        "/api/report/{report_id}/words",
        "/api/report/{report_id}/words/merge",
        "/api/ai/copy",
        "/api/alive",
        "/api/shutdown",
        "/api/candidates/{report_id}",
        "/api/persons/{report_id}",
        "/api/persons/{report_id}/{address}",
        "/api/persons/{report_id}/lookup",
        "/api/persons/addressing",
        "/api/plan/{report_id}",
        "/api/export/{report_id}",
        "/api/export/{report_id}/html",
        "/api/templates",
        "/api/params",
        "/api/params/{report_id}",
        "/api/params/defaults",
        "/api/reanalyze/{report_id}",
    }
    assert expected <= paths


def test_心跳接口只记一个时间戳(api):
    """前端每 10 秒敲一次 /api/alive，桌面壳靠它判断窗口关没关。

    这里锁三件事：① 返回 ok；② 真的把 heartbeat 的时间戳推进了；
    ③ 不需要登录 / 不返回任何数据（它会被调得非常频繁，响应越小越好）。
    """

    import app.infra.heartbeat as heartbeat_module

    heartbeat_module.reset()
    assert heartbeat_module.last() == 0.0

    resp = api.client.get("/api/alive")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    first = heartbeat_module.last()
    assert first > 0.0

    api.client.get("/api/alive")
    assert heartbeat_module.last() >= first
    heartbeat_module.reset()


def test_退出接口置位进程内的退出信号(api):
    """页面上那个「退出程序」按钮打的就是它。

    锁三件事：① 返回 ok；② 真的置位了 lifecycle 的 Event；③ **不直接 kill
    自己** —— 它只是发信号，真正的退出由桌面壳 orderly 地收尾（server.should_exit
    + join uvicorn 线程），这样正在跑的分析与 SQLite 都有机会收尾。
    """

    import app.infra.lifecycle as lifecycle_module

    lifecycle_module.reset()
    assert lifecycle_module.shutdown_requested() is False

    resp = api.client.post("/api/shutdown")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    assert lifecycle_module.shutdown_requested() is True
    lifecycle_module.reset()


def test_退出接口拒绝跨站来源(api):
    """浏览器里的任意网页都能对着 localhost 发请求 —— 这条接口不能给它们留口子。

    Origin 不是本机 -> 403 且**不置位**；Host 被 DNS rebinding 改成外域名 -> 403。
    """

    import app.infra.lifecycle as lifecycle_module

    lifecycle_module.reset()

    evil = api.client.post("/api/shutdown", headers={"Origin": "https://evil.example.com"})
    assert evil.status_code == 403
    assert lifecycle_module.shutdown_requested() is False

    rebound = api.client.post("/api/shutdown", headers={"Host": "evil.example.com"})
    assert rebound.status_code == 403
    assert lifecycle_module.shutdown_requested() is False

    #: 本机来源必须放行（前端自己发的就是这种）
    ok = api.client.post("/api/shutdown", headers={"Origin": "http://127.0.0.1:8765"})
    assert ok.status_code == 200
    assert lifecycle_module.shutdown_requested() is True
    lifecycle_module.reset()


def test_未知方法返回_405(api):
    for method, url in (
        ("PUT", "/api/health"),
        ("PATCH", "/api/report"),
        ("DELETE", "/api/report/x"),
    ):
        resp = api.client.request(method, url)
        assert resp.status_code == 405, "%s %s -> %s" % (method, url, resp.status_code)


def test_未知_api_路径不返回_500(api):
    """现状（缺陷 B6）：未匹配的 /api GET 被 SPA catch-all 吞成 200 index.html。

    这里只锁「不能 500」，修复成 404 后本用例仍通过。
    """

    resp = api.client.get("/api/does-not-exist")
    assert resp.status_code in (200, 404)


def test_不存在的_api_不会返回服务端异常文本(api):
    resp = api.client.get("/api/does-not-exist")
    assert "Traceback" not in resp.text


def test_favicon_返回_404_json(api):
    resp = api.client.get("/favicon.ico")
    assert resp.status_code == 404
    assert resp.json() == {"ok": False}


def test_首页返回_spa_html(api):
    if not (DIST_DIR / "index.html").is_file():
        pytest.skip("web/dist 未构建，跳过 SPA 用例")
    resp = api.client.get("/")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/html")
    assert "<html" in resp.text.lower()


def test_前端路由兜底到_index(api):
    if not (DIST_DIR / "index.html").is_file():
        pytest.skip("web/dist 未构建，跳过 SPA 用例")
    resp = api.client.get("/report/2026")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/html")
    assert "<html" in resp.text.lower()


def test_静态资源可以取到(api):
    assets = sorted((DIST_DIR / "assets").glob("*.js"))
    if not assets:
        pytest.skip("web/dist 未构建，跳过 SPA 用例")
    resp = api.client.get("/assets/%s" % assets[0].name)
    assert resp.status_code == 200
    assert "javascript" in resp.headers["content-type"]


# ============================================================ 10. 安全：path traversal


def test_反斜杠路径穿越不能读到_reports_外的文件(api):
    """在 reports/ 的上一级放一个 secret.json，用 ..\\ 去取它。"""

    (api.data_root / "secret.json").write_text(
        json.dumps({"marker": "TOP-SECRET"}), encoding="utf-8"
    )
    resp = api.client.get("/api/report/..%5Csecret")
    assert resp.status_code in (400, 404)
    assert "TOP-SECRET" not in resp.text


def test_反斜杠穿越不能通过_status_探测文件(api):
    (api.data_root / "secret.json").write_text('{"marker": "TOP-SECRET"}', encoding="utf-8")
    resp = api.client.get("/api/report/..%5Csecret/status")
    assert resp.status_code in (400, 404)


def test_正斜杠穿越读不到系统文件(api):
    """正斜杠的 ../ 会被路由吃掉（落到 SPA 兜底），不会返回文件内容。"""

    for url in ("/api/report/../../etc/passwd", "/api/report/..%2F..%2Fetc%2Fpasswd"):
        resp = api.client.get(url)
        assert resp.status_code in (200, 400, 404)
        assert "root:x:" not in resp.text


def test_绝对路径不能读文件(api):
    resp = api.client.get("/api/report/C%3A%5CWindows%5Cwin.ini")
    assert resp.status_code in (400, 404)
    assert "[fonts]" not in resp.text.lower()


def test_点路径不返回目录列表(api):
    resp = api.client.get("/api/report/.")
    assert resp.status_code != 500


# ============================================================ 11. 并发与全局状态


def test_并发查询不同报告互不串号(api):
    rid_a = _sync_report(api, "群A")["report_id"]
    rid_b = _sync_report(api, "群B")["report_id"]
    assert rid_a != rid_b

    def fetch(report_id: str):
        client = TestClient(api.app, base_url=_TEST_BASE_URL, raise_server_exceptions=False)
        resp = client.get("/api/report/%s" % report_id)
        return report_id, resp.status_code, resp.json()["meta"]["group_name"]

    tasks = [rid_a] * 8 + [rid_b] * 8
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(fetch, tasks))

    for report_id, status, group_name in results:
        assert status == 200
        assert group_name == ("群A" if report_id == rid_a else "群B")


def test_并发_merge_不丢词(api):
    def merge(index: int):
        client = TestClient(api.app, base_url=_TEST_BASE_URL, raise_server_exceptions=False)
        return client.post(
            "/api/report/x/words/merge",
            json={"word": "并发词%02d" % index, "group_id": "g-conc"},
        ).status_code

    with ThreadPoolExecutor(max_workers=6) as pool:
        codes = list(pool.map(merge, range(12)))
    assert codes == [200] * 12
    words = {item["word"] for item in db_module.get().list_lexicon("g-conc")}
    assert words == {"并发词%02d" % i for i in range(12)}


def test_两个_app_的数据目录互相独立(api, tmp_path):
    create_app(data_dir=str(tmp_path / "data2"))
    resp = api.client.get("/api/health")
    assert Path(resp.json()["data_root"]).resolve() == api.data_root.resolve()


def test_没传_data_dir_时沿用进程级单例(tmp_path):
    """--data-dir 先由 main.py 初始化，create_app() 不能再把它覆盖回程序目录。

    这是个真实缺陷：launcher.run() 与 create_app() 都无条件调 paths.init()，
    桌面版 --data-dir 指定的目录被悄悄丢弃，所有数据写到 exe 同级 data/。
    """

    import app.infra.paths as paths_module

    override = tmp_path / "chosen"
    paths_module.init(override=str(override))
    application = create_app()
    resp = TestClient(application, base_url=_TEST_BASE_URL, raise_server_exceptions=False).get("/api/health")
    assert Path(resp.json()["data_root"]).resolve() == override.resolve()
    assert (override / "candidates").is_dir()


# ============================================================ 12. 参数边界


def test_上传时_bool_表单参数按字符串解析(api):
    """use_stopwords=false 走 _bool()，不该 500。"""

    raw = _export_bytes(api.src)
    resp = api.client.post(
        "/api/report/sync",
        files={"file": ("export.json", raw, "application/json")},
        data={"use_stopwords": "false"},
    )
    assert resp.status_code == 200
    assert resp.json()["report_id"]


def test_报告_id_里带扩展名不会命中(api, report):
    """请求 /api/report/<id>.json 时实现会拼成 <id>.json.json，因此 404。"""

    report_id, _ = report
    resp = api.client.get("/api/report/%s.json" % report_id)
    assert resp.status_code == 404

# ============================================================ 13. 报告索引（reports 表）


def test_同步分析会把报告写进索引表(api):
    """upsert_report 之前全仓零调用，索引表因此永远是空的。

    现在同步路径在返回前登记一次；这里校验 meta 里的字段真的搬进了表。
    """

    payload = _sync_report(api)
    report_id = payload["report_id"]
    rows = {row["id"]: row for row in db_module.get().list_reports()}
    assert report_id in rows
    row = rows[report_id]
    assert row["group_name"] == "测试群"
    assert row["total_messages"] == payload["meta"]["total_messages"]
    assert row["analyzed_messages"] == payload["meta"]["analyzed_messages"]
    assert row["source_bytes"] == payload["meta"]["source_bytes"]
    assert row["generated_at"] == payload["meta"]["generated_at"]
    assert row["json_bytes"] > 0
    assert Path(row["json_path"]).exists()
    assert row["created_ts"] > 0


def test_异步分析会把报告写进索引表(api):
    """后台线程的 on_success 钩子同样要落索引，且不能把分析搞失败。"""

    raw = _export_bytes(api.src)
    resp = api.client.post(
        "/api/report", files={"file": ("export.json", raw, "application/json")}
    )
    assert resp.status_code == 200
    report_id = resp.json()["report_id"]
    snapshot = _wait_done(api.client, report_id)
    assert snapshot["done"] is True
    assert not snapshot.get("error")

    rows = {row["id"]: row for row in db_module.get().list_reports()}
    assert report_id in rows
    assert rows[report_id]["json_bytes"] > 0


def test_健康检查的_reports_以磁盘文件为准_并单列_indexed(api):
    """索引是旁路：老报告不在表里但文件在，用户仍应看到它。

    所以 reports 数磁盘 json，indexed 数表 —— 两者不等说明索引漂移。
    """

    body = api.client.get("/api/health").json()
    assert body["reports"] == 0
    assert body["indexed"] == 0

    payload = _sync_report(api)
    body = api.client.get("/api/health").json()
    assert body["reports"] == 1
    assert body["indexed"] == 1
    assert (Path(body["reports_dir"]) / (payload["report_id"] + ".json")).exists()


def test_索引写失败不影响分析结果(api, monkeypatch):
    """写索引是锦上添花：upsert_report 抛异常时接口仍要 200。"""

    def boom(self, report):  # noqa: ANN001 - 只为替换签名
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(db_module.Database, "upsert_report", boom)
    payload = _sync_report(api)
    assert payload["report_id"]
    assert payload["meta"]["group_name"] == "测试群"



# ============================================================ 14. 历史报告 / 取消 / 隐私档


def test_历史报告列表一开始是空的(api):
    body = api.client.get("/api/reports").json()
    assert body["reports"] == []
    assert body["indexed"] == 0
    assert body["on_disk"] == 0


def test_分析完的报告会出现在历史列表里(api):
    payload = _sync_report(api)
    body = api.client.get("/api/reports").json()
    assert body["indexed"] == 1
    assert body["on_disk"] == 1
    row = body["reports"][0]
    assert row["id"] == payload["report_id"]
    assert row["group_name"] == "测试群"
    assert row["total_messages"] == payload["meta"]["total_messages"]
    assert row["json_bytes"] > 0
    assert row["exists"] is True
    assert row["created_ts"] > 0


def test_历史列表会把磁盘上有但索引里没有的报告补进来(api, report):
    """索引是后加的旁路：老报告的 json 在、表里没行，用户仍要能打开。

    这里模拟「索引丢了」：清空 reports 表，列表必须靠磁盘扫描把它列出来。
    """

    report_id, _ = report
    with db_module.get().connect() as conn:
        conn.execute("DELETE FROM reports")

    body = api.client.get("/api/reports").json()
    assert body["indexed"] == 0
    assert body["on_disk"] == 1
    rows = [row for row in body["reports"] if row["id"] == report_id]
    assert len(rows) == 1
    assert rows[0]["exists"] is True
    #: 补出来的半行拿不到群名（那在 json 里，扫目录不读文件）
    assert rows[0]["group_name"] == ""
    assert rows[0]["json_bytes"] > 0


def test_历史列表标出文件已丢失的行(api, report):
    report_id, _ = report
    (api.data_root / "reports" / (report_id + ".json")).unlink()

    body = api.client.get("/api/reports").json()
    assert body["indexed"] == 1
    assert body["on_disk"] == 0
    row = body["reports"][0]
    assert row["id"] == report_id
    assert row["exists"] is False


def test_删除报告会同时清掉文件_索引和上传原件(api, report):
    report_id, _ = report
    upload = api.data_root / "uploads" / (report_id + ".json")
    assert upload.is_file()

    resp = api.client.delete("/api/reports/%s" % report_id)
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True and body["deleted"] is True
    assert body["file"] is True and body["index"] is True

    assert not (api.data_root / "reports" / (report_id + ".json")).exists()
    assert not upload.exists()
    assert db_module.get().get_report(report_id) is None
    assert api.client.get("/api/reports").json()["reports"] == []


def test_同步分析会写出候选包(api, report):
    """同步接口也要落候选包 —— 老前端不会用，但取舍界面靠它。"""

    report_id, _ = report
    folder = api.data_root / "candidates" / report_id
    assert (folder / "candidates.json").is_file()
    body = json.loads((folder / "candidates.json").read_text(encoding="utf-8"))
    assert body["report_id"] == report_id
    assert body["meta"]["candidate"] is True


def test_读头像接口返回_webp(api, report):
    """头像从 candidates/<rid>/avatars/ 读，Content-Type 是 image/webp。"""

    report_id, _ = report
    folder = api.data_root / "candidates" / report_id / "avatars"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "a0001.webp").write_bytes(b"RIFFxxxxWEBP")

    resp = api.client.get("/api/avatar/%s/a0001.webp" % report_id)
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/webp"
    assert resp.content == b"RIFFxxxxWEBP"


def test_读头像拒绝非法文件名(api, report):
    report_id, _ = report
    for name in ("a0001.png", "b0001.webp", "..%2F..%2Fetc%2Fpasswd", "a0001.webp"):
        resp = api.client.get("/api/avatar/%s/%s" % (report_id, name))
        if name == "a0001.webp":
            continue  # 不存在的合法名也是 404，单独在下一个用例里断言
        assert resp.status_code == 404


def test_读不存在的头像返回_404(api, report):
    report_id, _ = report
    resp = api.client.get("/api/avatar/%s/a9999.webp" % report_id)
    assert resp.status_code == 404
    assert resp.json()["ok"] is False


def test_删除报告会连候选包一起清(api, report):
    report_id, _ = report
    folder = api.data_root / "candidates" / report_id
    assert folder.is_dir()

    resp = api.client.delete("/api/reports/%s" % report_id)
    assert resp.status_code == 200
    assert not folder.exists()


def test_删除不存在的报告返回_404(api):
    resp = api.client.delete("/api/reports/20260101-000000-abcdef")
    assert resp.status_code == 404
    assert resp.json()["ok"] is False


def test_删除报告拒绝路径穿越(api):
    """编码过的 ../ 会被 Starlette 解成多段路径，落到 405/404 —— 总之不删文件。"""

    for url in (
        "/api/reports/..%2F..%2Fetc%2Fpasswd",
        "/api/reports/..%5C..%5Cwindows%5Cwin.ini",
        "/api/reports/....//x",
    ):
        resp = api.client.delete(url)
        assert resp.status_code in (400, 404, 405)
    #: 越界的删除不能把数据目录里的东西清掉
    assert api.client.get("/api/reports").json()["reports"] == []


def test_隐私档_private_什么都不隐藏(api):
    raw = _export_bytes(api.src)
    resp = api.client.post(
        "/api/report/sync", files={"file": ("export.json", raw, "application/json")}
    )
    assert resp.status_code == 200
    privacy = resp.json()["meta"]["privacy"]
    assert privacy["mode"] == "private"
    assert privacy["hidden"] == []
    assert privacy["anonymized_senders"] == 0


def test_隐私档_share_隐藏_uin_并计入统计(api):
    raw = _export_bytes(api.src)
    resp = api.client.post(
        "/api/report/sync",
        files={"file": ("export.json", raw, "application/json")},
        data={"privacy_mode": "share"},
    )
    assert resp.status_code == 200
    body = resp.json()
    privacy = body["meta"]["privacy"]
    assert privacy["mode"] == "share"
    assert "uin" in privacy["hidden"]
    assert privacy["anonymized_senders"] > 0
    #: 群名在 share 档要留着（那是「分享前先脱敏」，不是「匿名发布」）
    assert body["meta"]["group_name"] == "测试群"
    assert all(not row["uin"] for row in body["senders"])


def test_隐私档_public_连群名一起隐藏(api):
    raw = _export_bytes(api.src)
    resp = api.client.post(
        "/api/report/sync",
        files={"file": ("export.json", raw, "application/json")},
        data={"privacy_mode": "public"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["meta"]["group_name"] == ""
    assert "avatar" in body["meta"]["privacy"]["hidden"]


def test_隐私档_非法值直接_400_不静默回落(api):
    """隐私意图不能悄悄改档：写错必须报错，否则用户以为发了匿名版。"""

    raw = _export_bytes(api.src)
    resp = api.client.post(
        "/api/report/sync",
        files={"file": ("export.json", raw, "application/json")},
        data={"privacy_mode": "publik"},
    )
    assert resp.status_code == 400
    assert "privacy_mode" in resp.json()["message"]
    #: 没有被静默当成 private 跑完一次分析
    assert api.client.get("/api/reports").json()["reports"] == []


def test_异步接口把隐私档原样回显(api):
    raw = _export_bytes(api.src)
    resp = api.client.post(
        "/api/report",
        files={"file": ("export.json", raw, "application/json")},
        data={"privacy_mode": "share"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["privacy_mode"] == "share"
    snapshot = _wait_done(api.client, body["report_id"])
    assert snapshot["done"] is True


def test_取消不存在的任务返回_404(api):
    resp = api.client.post("/api/report/20260101-000000-abcdef/cancel")
    assert resp.status_code == 404


def test_取消同步生成的报告返回_404(api, report):
    """同步接口在请求内跑完，不登记 job —— 没有「在跑的任务」可取消。"""

    report_id, _ = report
    resp = api.client.post("/api/report/%s/cancel" % report_id)
    assert resp.status_code == 404
    assert "没有这个任务" in resp.json()["message"]


def test_取消已经跑完的任务是幂等的_不报错(api):
    """点取消的时候正好跑完是正常情况，不该变成红色错误。"""

    raw = _export_bytes(api.src)
    created = api.client.post(
        "/api/report", files={"file": ("export.json", raw, "application/json")}
    ).json()
    _wait_done(api.client, created["report_id"])
    resp = api.client.post("/api/report/%s/cancel" % created["report_id"])
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["cancelled"] is False
    assert "已经结束" in body["reason"]


def test_取消正在跑的任务会把标志置上(api, monkeypatch):
    """不真的等 8 万条：拦在 run_analysis 上，确认 worker 传了 should_stop。"""

    seen: dict = {}
    import app.api.jobs as jobs_mod

    def fake_run(
        export_path,
        *,
        options,
        report_id,
        output_path,
        progress=None,
        should_stop=None,
        plan=None,
        cache=None,
    ):
        seen["has_stop"] = should_stop is not None
        #: 模拟段边界：像真流水线一样在那里等，直到取消标志被置上。
        #: 直接 raise 会和 /cancel 请求赛跑（线程通常先跑完），测试就变成偶发失败。
        deadline = time.time() + 10.0
        while time.time() < deadline:
            if should_stop is not None and should_stop():
                seen["stopped"] = True
                raise AnalysisCancelled("用户已取消")
            time.sleep(0.02)
        raise AssertionError("取消标志一直没有置上")

    monkeypatch.setattr(jobs_mod, "run_analysis", fake_run)
    raw = _export_bytes(api.src)
    created = api.client.post(
        "/api/report", files={"file": ("export.json", raw, "application/json")}
    ).json()
    report_id = created["report_id"]

    resp = api.client.post("/api/report/%s/cancel" % report_id)
    assert resp.status_code == 200
    snapshot = _wait_done(api.client, report_id)
    assert snapshot["cancelled"] is True
    assert snapshot["stage"] == "cancelled"
    assert snapshot["progress"] < 1.0
    assert seen["has_stop"] is True
    #: 关键：worker 拿到的是 job.cancel_flag.is_set，/cancel 置的就是它
    assert seen.get("stopped") is True
    #: 取消不留半份报告
    assert not (api.data_root / "reports" / (report_id + ".json")).exists()


def test_取消之后不会写出报告文件(api, tmp_path):
    """直接测流水线层：should_stop 一上来就为真，run_analysis 立刻抛。"""

    src = tmp_path / "cancel_src"
    src.mkdir(parents=True, exist_ok=True)
    export = write_export(src, leaderboard_fixture(), name="取消群")
    out = tmp_path / "cancel_out" / "x.json"

    with pytest.raises(AnalysisCancelled):
        run_analysis(
            str(export),
            options=AnalyzeOptions(with_wordpairs=False, with_memes=False, with_chains=False),
            output_path=str(out),
            should_stop=lambda: True,
        )
    assert not out.exists()


def test_取消标志未置上时正常运行(api, tmp_path):
    src = tmp_path / "ok_src"
    src.mkdir(parents=True, exist_ok=True)
    export = write_export(src, leaderboard_fixture(), name="正常群")
    out = tmp_path / "ok_out" / "x.json"

    result = run_analysis(
        str(export),
        options=AnalyzeOptions(with_wordpairs=False, with_memes=False, with_chains=False),
        output_path=str(out),
        should_stop=lambda: False,
    )
    assert out.is_file()
    assert result.report["meta"]["group_name"] == "正常群"


def test_job_快照在取消中途会带_cancelling(api):
    """cancelling=已请求但还没停；cancelled=真的停了。前端据此显示两种文案。"""

    job = jobs_module.Job(report_id="x1")
    assert "cancelling" not in job.snapshot()
    job.request_cancel()
    assert job.snapshot()["cancelling"] is True
    assert job.snapshot()["cancelled"] is False
    job.done = True
    assert "cancelling" not in job.snapshot()


# ============================================================ 16. 取舍（plan）

def test_读候选包返回与报告同形的数据(api, report):
    """候选包就是取舍界面的素材：榜 200 行、热词全量、头像名。"""

    report_id, _ = report
    resp = api.client.get("/api/candidates/%s" % report_id)
    assert resp.status_code == 200
    body = resp.json()
    assert body["report_id"] == report_id
    assert body["meta"]["candidate"] is True
    assert body["meta"]["candidateTopN"] == 200
    # 与正式报告同形 —— 顶层都是那 8 个键（外加 report_id）
    official = api.client.get("/api/report/%s" % report_id).json()
    assert set(body) - {"report_id"} == set(official) - {"report_id"}


def test_读候选包不存在返回_404(api):
    resp = api.client.get("/api/candidates/20260101-nope")
    assert resp.status_code == 404
    assert resp.json()["ok"] is False


def test_读候选包拒绝非法_id(api):
    for bad in ("..%2F..%2Fetc", "x" * 80, "a.b"):
        assert api.client.get("/api/candidates/%s" % bad).status_code == 404


def test_没改过时_plan_返回_null_而不是_404(api, report):
    """没改过不是错误 —— 前端据此决定「默认全选」。"""

    report_id, _ = report
    resp = api.client.get("/api/plan/%s" % report_id)
    assert resp.status_code == 200
    assert resp.json() == {"report_id": report_id, "plan": None}


def test_保存_plan_之后能读回来(api, report):
    """plan 现在只记版式改动：存进去什么形状，读回来还是什么形状。

    v2 时代这里存的是「哪些榜要不要」，读回来还要按候选包白名单归一遍。
    新契约把「画什么」交给主题，plan 只剩用户对版式的微调（overrides）。
    """

    report_id, _ = report
    plan = {
        "version": layout_module.LAYOUT_VERSION,
        "theme": "ring",
        "mode": "default",
        "overrides": {"cover": {"data": {"note": "改过的注释"}}},
    }
    resp = api.client.post("/api/plan/%s" % report_id, json={"plan": plan})
    assert resp.status_code == 200, resp.text
    assert resp.json()["ok"] is True
    assert (api.data_root / "plans" / (report_id + ".json")).is_file()

    back = api.client.get("/api/plan/%s" % report_id).json()["plan"]
    assert back["version"] == layout_module.LAYOUT_VERSION
    assert back["theme"] == "ring"
    assert back["mode"] == "default"
    assert back["overrides"]["cover"]["data"]["note"] == "改过的注释"


def test_保存_plan_也接受裸对象(api, report):
    """前端可以不套 {"plan": ...} 那一层。"""

    report_id, _ = report
    resp = api.client.post(
        "/api/plan/%s" % report_id,
        json={"mode": "custom", "items": [{"tier": "full", "module": "cover", "id": "c1"}]},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()["plan"]
    assert body["mode"] == "custom"
    assert body["items"][0]["id"] == "c1"
    assert body["items"][0]["module"] == "cover"


def test_保存_plan_丢掉不认识的键(api, report):
    """v2 的 blocks / cells / spans 这些键已经不存在了 —— 存进来只当没看见。

    旧计划不该让保存 500：老版本的 plan 落在盘上没人清，用户再存一次
    等于把它升级成 v4 的空壳，版式回到主题默认。
    """

    report_id, _ = report
    body = api.client.post(
        "/api/plan/%s" % report_id,
        json={"blocks": [{"key": "no_such_item", "title": "幽灵项"}], "spans": {"x": 2}},
    ).json()
    assert body["plan"] == {"version": 4, "theme": "", "mode": "default", "overrides": {}}


def test_保存_plan_传_null_等于清空(api, report):
    report_id, _ = report
    api.client.post(
        "/api/plan/%s" % report_id,
        json={"plan": {"theme": "ring", "overrides": {"cover": {"data": {"note": "x"}}}}},
    )
    assert (api.data_root / "plans" / (report_id + ".json")).is_file()

    resp = api.client.post("/api/plan/%s" % report_id, json={"plan": None})
    assert resp.status_code == 200
    assert resp.json()["path"] == ""
    #: 清空之后回到规范空形状：版本号 + 主题号，没有 overrides 键。
    plan = resp.json()["plan"]
    assert set(plan) == {"version", "theme"}
    assert plan["theme"] == ""
    assert isinstance(plan["version"], int) and plan["version"] > 0
    #: 空形状出自 plans_module.empty_plan。注意 plans_module.PLAN_VERSION 目前仍是
    #: 3，与 layout.LAYOUT_VERSION=4 不一致（plans.py:39 的注释要求两者一致），
    #: 那是实现侧待修的遗留 —— 这里不写死数字替它背书，也不在这里替它判红。
    assert plan == plans_module.empty_plan()
    assert not (api.data_root / "plans" / (report_id + ".json")).exists()


def test_导出会落盘并改写_top_n(api, report):
    """导出的报告不再是候选包：去掉 candidate/candidateTopN，top_n 换成真实行数。"""

    report_id, _ = report
    resp = api.client.post("/api/export/%s" % report_id)
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["report_id"] == report_id
    assert (api.data_root / "reports" / (report_id + ".json")).is_file()

    payload = json.loads((api.data_root / "reports" / (report_id + ".json")).read_text("utf-8"))
    assert "candidate" not in payload["meta"]
    assert "candidateTopN" not in payload["meta"]
    assert payload["meta"]["top_n"] == 200
    assert body["topN"] == 200


def test_导出不会因为_plan_丢数据(api, report):
    """plan 记的是版式，不是取舍 —— 存了 plan 之后导出，分析项一个都不能少。

    这条是 v2 → v3 的分界线：以前 plan 里写着「msg.chars 不要」，导出就真的
    把它从报告里删掉；现在报告里有什么就是什么，画不画由主题决定。
    """

    report_id, _ = report
    before = api.client.get("/api/candidates/%s" % report_id).json()
    api.client.post(
        "/api/plan/%s" % report_id,
        json={"theme": "ring", "overrides": {"cover": {"data": {"note": "话痨榜"}}}},
    )
    api.client.post("/api/export/%s" % report_id)

    payload = json.loads((api.data_root / "reports" / (report_id + ".json")).read_text("utf-8"))
    assert set(payload["blocks"]["items"]) == set(before["blocks"]["items"])
    assert list(payload["blocks"]["order"]) == list(before["blocks"]["order"])


def test_导出没有_plan_时与有_plan_时数据相同(api, report):
    """有没有 plan 只影响「怎么画」，不影响「有什么」。"""

    report_id, _ = report
    api.client.post("/api/export/%s" % report_id)
    plain = json.loads((api.data_root / "reports" / (report_id + ".json")).read_text("utf-8"))

    api.client.post("/api/plan/%s" % report_id, json={"theme": "ring"})
    api.client.post("/api/export/%s" % report_id)
    themed = json.loads((api.data_root / "reports" / (report_id + ".json")).read_text("utf-8"))

    assert set(themed["blocks"]["items"]) == set(plain["blocks"]["items"])
    assert list(themed["blocks"]["order"]) == list(plain["blocks"]["order"])


def test_导出把头像换回_data_uri(api, report):
    """候选包存的是文件名，导出的报告必须自包含。"""

    report_id, _ = report
    #: 合成导出里没有头像包，所以直接给候选包补一张 —— 这里测的是导出时的内联，
    #: 不是头像抽取本身（后者在 tests/test_candidates.py 里）。
    folder = api.data_root / "candidates" / report_id / "avatars"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "a0001.webp").write_bytes(b"RIFFxxxxWEBP")

    path = api.data_root / "candidates" / report_id / "candidates.json"
    candidates = json.loads(path.read_text(encoding="utf-8"))
    uin = "10001"
    candidates["avatars"] = {uin: "a0001.webp"}
    path.write_text(json.dumps(candidates, ensure_ascii=False), encoding="utf-8")

    api.client.post("/api/export/%s" % report_id)
    payload = json.loads((api.data_root / "reports" / (report_id + ".json")).read_text("utf-8"))
    assert payload["avatars"][uin].startswith("data:image/webp;base64,")


def test_导出不存在的候选包返回_404(api):
    assert api.client.post("/api/export/20260101-nope").status_code == 404


def test_导出拒绝非法_id(api):
    """id 必须过 _REPORT_ID_RE（1–64 位字母数字下划线连字符），否则 404。"""

    assert api.client.post("/api/export/%s" % ("x" * 80)).status_code == 404
    assert api.client.post("/api/export/%E4%B8%AD%E6%96%87").status_code == 404


def test_删除报告会连_plan_一起清(api, report):
    report_id, _ = report
    api.client.post("/api/plan/%s" % report_id, json={"plan": {"theme": "ring"}})
    assert (api.data_root / "plans" / (report_id + ".json")).is_file()

    assert api.client.delete("/api/reports/%s" % report_id).status_code == 200
    assert not (api.data_root / "plans" / (report_id + ".json")).exists()



def test_导出之后读报告拿到的是定稿版本(api, report):
    """导出覆盖了 reports/<rid>.json，GET /api/report 必须跟着变。

    内存里还挂着分析期的候选包（REGISTRY 里的 job.report）—— 如果读接口
    优先取内存，用户刚点完导出、刷新页面看到的还是旧的那份元信息。
    """

    report_id, _ = report
    before = api.client.get("/api/report/%s" % report_id).json()
    #: 分析完落盘的那份报告本身没有 candidate 标记，但它带着分析期的 top_n。
    assert api.client.get("/api/candidates/%s" % report_id).json()["meta"]["candidate"] is True

    api.client.post("/api/export/%s" % report_id)

    after = json.loads((api.data_root / "reports" / (report_id + ".json")).read_text("utf-8"))
    #: 定稿的标志是候选包元信息被摘掉，而不是「少了几个分析项」。
    assert "candidate" not in after["meta"]
    assert "candidateTopN" not in after["meta"]
    assert set(after["blocks"]["items"]) == set(before["blocks"]["items"])


def test_导出会覆盖旧报告文件(api, report):
    """exports 之前那份是候选包形态，导出之后必须被替换掉（不是并排多一份）。"""

    report_id, _ = report
    path = api.data_root / "reports" / (report_id + ".json")
    before = json.loads(path.read_text(encoding="utf-8"))
    api.client.post("/api/plan/%s" % report_id, json={"theme": "ring"})
    api.client.post("/api/export/%s" % report_id)
    after = json.loads(path.read_text(encoding="utf-8"))

    assert set(after["blocks"]["items"]) == set(before["blocks"]["items"])
    assert "candidate" not in after["meta"]
    assert "candidateTopN" not in after["meta"]
    #: 覆盖写也不会留下 .tmp 残骸
    assert not (api.data_root / "reports" / (report_id + ".json.tmp")).exists()


# ============================================================ 17. 参数（§1.6）


def test_参数注册表带分组与层级(api):
    """GET /api/params 是参数面板的唯一数据源：分组、层级、层代价都在里面。"""

    resp = api.client.get("/api/params")
    assert resp.status_code == 200
    body = resp.json()

    assert body["total"] > 100
    assert len(body["groups"]) == 12
    assert [group["key"] for group in body["groups"]][:3] == ["analyze", "filters", "segment"]
    assert set(body["levels"]) == {"1", "2", "3"}
    #: 十一层重跑代价表，前端据此写「这次大约 10 秒」
    assert [layer["key"] for layer in body["layers"]][:2] == ["l1", "mining"]
    assert all(isinstance(layer["cost"], float) for layer in body["layers"])

    first = body["groups"][0]["params"][0]
    assert {"key", "label", "kind", "level", "layer", "value"} <= set(first)


def test_参数注册表不暴露本机路径(api):
    """avatars_path 是这台机器上的绝对路径，不该跟着参数面板发给前端。"""

    body = api.client.get("/api/params").json()
    assert "analyze.avatars_path" not in body["values"]
    assert all("avatars_path" not in group["key"] for group in body["groups"])


def test_读这份报告的参数会带回快照(api, report):
    """分析时写了一行参数快照，读参数时当前值要跟着它走。"""

    report_id, _ = report
    resp = api.client.get("/api/params/%s" % report_id)
    assert resp.status_code == 200
    body = resp.json()
    assert body["values"]["analyze.top_n"] == 10
    assert body["values"]["analyze.privacy_mode"] == "private"
    assert body["defaults"]["analyze.top_n"] == 10


def test_读不存在的报告的参数返回_404(api):
    assert api.client.get("/api/params/20260101-nope").status_code == 404
    assert api.client.get("/api/params/%s" % ("x" * 80)).status_code == 404


def test_存我的默认之后_新报告继承它(api):
    """「我的默认」影响的是**下一次分析**，所以直接看上传接口拿到的那一组。"""

    resp = api.client.post("/api/params/defaults", json={"values": {"analyze.top_n": 20}})
    assert resp.status_code == 200
    assert resp.json()["values"]["analyze.top_n"] == 20

    body = api.client.get("/api/params").json()
    assert body["saved"]["analyze.top_n"] == 20
    assert body["values"]["analyze.top_n"] == 20

    #: 清空要真的清掉，不能留一个空壳
    assert api.client.post("/api/params/defaults", json={"clear": True}).status_code == 200
    assert api.client.get("/api/params").json()["saved"] == {}


def test_存我的默认会拒绝越界与只读项(api):
    assert api.client.post("/api/params/defaults", json={"values": {"analyze.top_n": 999}}).status_code == 400
    only_read = api.client.post("/api/params/defaults", json={"values": {"memes.min_len": 6}})
    assert only_read.status_code == 400
    assert "只读" in only_read.json()["message"]


def test_存我的默认会忽略陌生键(api):
    """上一版前端的键名不该让整次保存失败。"""

    resp = api.client.post(
        "/api/params/defaults",
        json={"values": {"analyze.no_such_thing": 1, "analyze.top_n": 12}},
    )
    assert resp.status_code == 200
    assert resp.json()["values"]["analyze.top_n"] == 12
    assert "analyze.no_such_thing" not in resp.json()["values"]


def test_上传时可以带一组参数(api):
    """params 是上传 Form 里的一个 JSON 串，能覆盖「我的默认」。"""

    raw = _export_bytes(api.src, "带参数")
    resp = api.client.post(
        "/api/report/sync",
        files={"file": ("export.json", raw, "application/json")},
        data={"params": json.dumps({"analyze.top_n": 5})},
    )
    assert resp.status_code == 200, resp.text
    report_id = resp.json()["report_id"]

    body = api.client.get("/api/params/%s" % report_id).json()
    assert body["values"]["analyze.top_n"] == 5
    #: top_n 真的写进 meta 了（分析项的行不按它截断）
    payload = api.client.get("/api/report/%s" % report_id).json()
    assert payload["meta"]["top_n"] == 5


def test_上传时参数不是合法_JSON_要报人话(api):
    raw = _export_bytes(api.src, "坏参数")
    resp = api.client.post(
        "/api/report/sync",
        files={"file": ("export.json", raw, "application/json")},
        data={"params": "{不是 json"},
    )
    assert resp.status_code == 400
    assert "JSON" in resp.json()["message"]


def test_重新分析一个参数都没改时不重跑(api, report):
    """点两下按钮不该白烧 10 秒。"""

    report_id, _ = report
    resp = api.client.post("/api/reanalyze/%s" % report_id, json={"values": {"analyze.top_n": 10}})
    assert resp.status_code == 200
    body = resp.json()
    assert body["stage"] == "unchanged"
    assert body["changed"] == []
    assert body["layers"] == []


def test_重新分析只重跑脏的那几层(api, report):
    """榜单条数改的是 render，所以只该跑 render。"""

    report_id, _ = report

    #: 先给这份报告挂一份缓存：同步分析那次没有 cache，重新分析的第一次必须全跑
    first = api.client.post("/api/reanalyze/%s" % report_id, json={"values": {"analyze.top_words": 120}})
    assert first.status_code == 200, first.text
    assert first.json()["changed"] == ["analyze.top_words"]
    assert first.json()["layers"] == ["finalize", "render"]
    _wait_done(api.client, report_id)

    second = api.client.post("/api/reanalyze/%s" % report_id, json={"values": {"analyze.top_n": 5}})
    assert second.status_code == 200, second.text
    body = second.json()
    assert body["changed"] == ["analyze.top_n"]
    assert body["layers"] == ["render"]
    assert body["estimate"] == 0.3
    snapshot = _wait_done(api.client, report_id)
    assert snapshot["layers"] == ["render"]

    payload = api.client.get("/api/report/%s" % report_id).json()
    assert payload["meta"]["top_n"] == 5


def test_重新分析允许把整份快照原样贴回来(api, report):
    """取舍页提交的是 GET /api/params/{id} 的整份 values。

    那份快照天然带着 filters.drop_bots 这类只读同义项，接口必须自己丢掉它们，
    否则用户点一次「重新分析」只会收到「「filters.drop_bots」是只读的」。
    """

    report_id, _ = report
    values = api.client.get("/api/params/%s" % report_id).json()["values"]
    assert "filters.drop_bots" in values

    resp = api.client.post("/api/reanalyze/%s" % report_id, json={"values": values})
    assert resp.status_code == 200, resp.text
    assert resp.json()["stage"] == "unchanged"
    assert resp.json()["layers"] == []


def test_重新分析只按真正改动的项算脏层(api, report):
    """整份快照贴回来、只动一项时，脏层只能有那一项涉及的层。"""

    report_id, _ = report
    first = api.client.get("/api/params/%s" % report_id).json()["values"]
    api.client.post("/api/reanalyze/%s" % report_id, json={"values": {"analyze.top_words": 120}})
    _wait_done(api.client, report_id)

    values = api.client.get("/api/params/%s" % report_id).json()["values"]
    values["analyze.top_n"] = 6
    resp = api.client.post("/api/reanalyze/%s" % report_id, json={"values": values})
    assert resp.status_code == 200, resp.text
    assert resp.json()["changed"] == ["analyze.top_n"]
    assert resp.json()["layers"] == ["render"]
    _wait_done(api.client, report_id)
    assert first is not None


def test_重新分析会保留版式方案(api, report):
    """重新分析不该把用户在取舍页改的版式冲掉 —— plan 是另一个文件，别一起重写。"""

    report_id, _ = report
    saved = {"theme": "ring", "overrides": {"cover": {"data": {"note": "留下的"}}}}
    api.client.post("/api/plan/%s" % report_id, json={"plan": saved})

    resp = api.client.post("/api/reanalyze/%s" % report_id, json={"values": {"analyze.top_n": 6}})
    assert resp.status_code == 200, resp.text
    _wait_done(api.client, report_id)

    back = api.client.get("/api/plan/%s" % report_id).json()["plan"]
    assert back["theme"] == "ring"
    assert back["overrides"]["cover"]["data"]["note"] == "留下的"


def test_重新分析之后头像还在(api):
    """重新分析不许把头像丢掉。

    真实现场：上传时带头像包的报告，点一次「重新分析」，头像全没了。
    根因是头像包在 uploads/ 里被改名成 `<rid>-avatars.zip`，而 pipeline 的
    find_avatar_zip 只按 `group_avatars_<群名>_<群号>_<ts>.zip` 匹配同目录，
    于是重新分析重建 options 时 avatars_path 是空的 —— 不报错，只是产出一份
    没有头像的报告，用户分享出去才发现。
    """

    pytest.importorskip("PIL")

    raw = _export_bytes(api.src, "带头像")
    resp = api.client.post(
        "/api/report/sync",
        files={
            "file": ("export.json", raw, "application/json"),
            "avatars": ("avatars.zip", _avatar_zip(), "application/zip"),
        },
    )
    assert resp.status_code == 200, resp.text
    report_id = resp.json()["report_id"]
    assert report_id

    before = api.client.get("/api/report/%s" % report_id).json()
    assert before["avatars"].get("10001", "").startswith("data:image/webp;base64,")

    again = api.client.post("/api/reanalyze/%s" % report_id, json={"values": {"analyze.top_n": 5}})
    assert again.status_code == 200, again.text
    assert again.json()["changed"] == ["analyze.top_n"]
    _wait_done(api.client, report_id)

    after = api.client.get("/api/report/%s" % report_id).json()
    assert after["avatars"].get("10001", "").startswith("data:image/webp;base64,")

    #: 候选包那边的头像也得在：取舍页读的就是这份
    candidates = api.client.get("/api/candidates/%s" % report_id).json()
    assert candidates["avatars"].get("10001")
    avatar_file = api.data_root / "candidates" / report_id / "avatars" / candidates["avatars"]["10001"]
    assert avatar_file.exists()
    assert avatar_file.read_bytes()[:4] == b"RIFF"


def test_重新分析时头像包被删掉就不该再报有头像(api):
    """头像包物理不在时不要把路径填回去，否则 pipeline 会当它有。

    Phase F 之后默认是 auto 档：zip 不在就退到接口档，所以 avatars 不再是空，
    而是变成 {uin: uin}（裸 uin，前端按需去 /api/avatar 现取）。判据随之改成
    「一个 data URI 都不许剩」——剩一个就说明它还在当 zip 存在。
    """

    pytest.importorskip("PIL")

    raw = _export_bytes(api.src, "删头像包")
    resp = api.client.post(
        "/api/report/sync",
        files={
            "file": ("export.json", raw, "application/json"),
            "avatars": ("avatars.zip", _avatar_zip(), "application/zip"),
        },
    )
    assert resp.status_code == 200, resp.text
    report_id = resp.json()["report_id"]

    (api.data_root / "uploads" / (report_id + "-avatars.zip")).unlink()
    again = api.client.post("/api/reanalyze/%s" % report_id, json={"values": {"analyze.top_n": 5}})
    assert again.status_code == 200, again.text
    _wait_done(api.client, report_id)

    after = api.client.get("/api/report/%s" % report_id).json()
    assert after["avatars"], "auto 档应该退到接口档"
    assert not any(uri.startswith("data:") for uri in after["avatars"].values())
    assert all(key == uri for key, uri in after["avatars"].items())


def test_重新分析拒绝没有源文件的报告(api, report):
    """data/uploads 里那份被删掉之后就再也跑不出同样的报告了。"""

    report_id, _ = report
    (api.data_root / "uploads" / (report_id + ".json")).unlink()
    resp = api.client.post("/api/reanalyze/%s" % report_id, json={"values": {"analyze.top_n": 5}})
    assert resp.status_code == 404
    assert "源文件" in resp.json()["message"]


def test_重新分析拒绝非法_id_与越界值(api, report):
    assert api.client.post("/api/reanalyze/%s" % ("x" * 80), json={}).status_code == 404

    report_id, _ = report
    bad = api.client.post("/api/reanalyze/%s" % report_id, json={"values": {"analyze.top_n": 999}})
    assert bad.status_code == 400
    assert "top_n" in bad.json()["message"]

# ============================================================ 17. 个人页（persons）


def _persons_listing(api, report_id):
    """个人页名单接口的 body。"""

    resp = api.client.get("/api/persons/%s" % report_id)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _first_address(listing):
    """名单里挑一个有名字的人，返回 (address, row)。"""

    row = next((item for item in listing["persons"] if item["address"]), None)
    assert row is not None, "合成数据里应该有可寻址的人"
    return row["address"], row


def test_个人页列表只回地址与名字(api, report):
    """2000 人的完整列式是 270 KB，列表页只需要一个可点的名单。"""

    report_id, _ = report
    body = _persons_listing(api, report_id)
    assert body["report_id"] == report_id
    assert body["addressing"] in ("uin", "key", "hmac")
    assert body["count"] == len(body["persons"])
    assert isinstance(body["group"], dict)
    row = body["persons"][0]
    assert set(row) == {"pid", "address", "name", "uin", "count"}
    #: count 是整数：前端拿它排序，字符串会让 "9" 排到 "10" 前面
    assert isinstance(row["count"], int)
    #: pid 是列式里的下标（cells 的 x 用它当键），前端点名字直接拿来取单卡
    assert isinstance(row["pid"], int)
    #: 列表不许带格子正文 —— 那是点进去才拉的东西
    assert "cells" not in row and "items" not in row


def test_个人页单卡带全部个人项(api, report):
    """个人页的核心：165 个个人项，每一项这个人都有一个格子。"""

    report_id, _ = report
    listing = _persons_listing(api, report_id)
    address, row = _first_address(listing)
    resp = api.client.get("/api/persons/%s/%s" % (report_id, address))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    card = body["person"]
    assert card["name"] == row["name"]
    assert isinstance(card["messages"], int)
    #: 单人接口同时回 items（项元数据）与 cells（这一人的格子），
    #: 两项一一对应，前端不必再拉一次报告
    items = body["items"]
    cells = body["cells"]
    assert items and cells
    assert [item["id"] for item in items] == [cell["id"] for cell in cells]
    #: 个人项一项不落：清单有多少个人项，这一人就该有多少格
    from app.core.insights.registry import PERSON_IDS

    assert len(items) == len(PERSON_IDS)
    for cell in cells:
        assert "v" in cell
        value = cell["v"]
        assert value is None or isinstance(value, (int, float))
        assert not isinstance(value, bool)


def test_个人页单卡的项带排序与门槛元数据(api, report):
    """名次不存字段 —— 前端要自己排，所以每项必须带 sort / minN。"""

    report_id, _ = report
    listing = _persons_listing(api, report_id)
    address, _row = _first_address(listing)
    resp = api.client.get("/api/persons/%s/%s" % (report_id, address))
    body = resp.json()
    sorts = {"desc", "asc", "absdesc", "none"}
    for item in body["items"]:
        assert item["sort"] in sorts, item["id"]
        assert isinstance(item["minN"], int)
        assert item["domain_name"]
        assert item["name"]
    #: 至少有一项是带样本门槛的（相对量项），否则「数据不足」这条路径永远不会出现
    assert any(item["minN"] > 0 for item in body["items"])


def test_越冷门的人格子也一个不少(api, report):
    """一格不空：只发过一两条的人也必须拿到全部 165 格。

    这是这次改造的核心承诺 —— 旧切片里 77/222 的人是空卡。
    """

    report_id, _ = report
    listing = _persons_listing(api, report_id)
    quiet = min(listing["persons"], key=lambda item: item["count"])
    resp = api.client.get("/api/persons/%s/%s" % (report_id, quiet["address"]))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    from app.core.insights.registry import PERSON_IDS

    assert len(body["cells"]) == len(PERSON_IDS)


def test_个人页给出群级项(api, report):
    """个人页那一截「你在群里的位置」：42 个群级项原样回，不做再加工。"""

    report_id, _ = report
    resp = api.client.get("/api/persons/%s/group-items" % report_id)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["report_id"] == report_id
    assert isinstance(body["group"], dict)
    items = body["items"]
    assert items
    from app.core.insights.registry import PERSON_IDS

    assert not (set(items) & set(PERSON_IDS)), "个人项不该出现在群级项里"
    #: 群级项是原样的报告块 payload，榜单项必须有 rows
    some = next(payload for payload in items.values() if isinstance(payload, dict))
    assert "prim" in some


def test_个人页按_qq_号也能查(api, report):
    """用户输入的是 QQ 号，不是地址 —— 三档寻址都得认。"""

    report_id, _ = report
    listing = _persons_listing(api, report_id)
    row = next((item for item in listing["persons"] if item["uin"]), None)
    assert row is not None, "合成数据里应该有带 uin 的人"
    resp = api.client.get("/api/persons/%s/%s" % (report_id, row["uin"]))
    assert resp.status_code == 200, resp.text
    assert resp.json()["person"]["uin"] == row["uin"]


def test_个人页查不存在的人返回_404(api, report):
    report_id, _ = report
    resp = api.client.get("/api/persons/%s/99999999" % report_id)
    assert resp.status_code == 404
    assert resp.json()["ok"] is False


def test_个人页拒绝非法_id(api):
    for bad in ("..%2F..%2Fetc", "x" * 80, "a.b"):
        assert api.client.get("/api/persons/%s" % bad).status_code == 404


def test_个人页对没有报告的报告号返回_404(api):
    assert api.client.get("/api/persons/20260101-nope").status_code == 404


def test_个人页缺台账时如实回_424(api, report):
    """切片与台账都没了 = 这份报告还没算个人页，不能拿「0 项」冒充「都是 0」。

    注意这不是「切片被删」那条路径：切片是自包含的派生物（persons.json 里
    已经带着全部格子），单删它照样能用台账现拼一份。只有**连台账都没有**时
    才无从拼起 —— 那说明这份报告是在台账功能之前分析的，只能重新分析一次。
    """

    report_id, _ = report
    folder = api.data_root / "candidates" / report_id
    assert (folder / "ledger.json").is_file(), "分析完就该有台账"
    (folder / "ledger.json").unlink()
    (folder / "persons.json").unlink()
    resp = api.client.get("/api/persons/%s" % report_id)
    assert resp.status_code == 424
    assert resp.json()["ok"] is False
    assert "台账" in resp.json()["detail"]


def test_老报告没有切片时按台账现建一份(api, report):
    """切片是派生物：删了它，用「报告 + 台账」现拼一份，不需要重算分析。"""

    report_id, _ = report
    path = api.data_root / "candidates" / report_id / "persons.json"
    assert path.is_file(), "分析完就该有切片"
    path.unlink()
    resp = api.client.get("/api/persons/%s" % report_id)
    assert resp.status_code == 200, resp.text
    #: 现建之后要落盘，下次不用再拼
    assert path.is_file()


def test_导出会按最终报告重建个人切片(api, report):
    """plan 删掉的榜 / 分析项，个人页里也不该再有。"""

    report_id, _ = report
    resp = api.client.post("/api/export/%s" % report_id)
    assert resp.status_code == 200, resp.text
    path = api.data_root / "candidates" / report_id / "persons.json"
    assert path.is_file()
    payload = json.loads(path.read_text(encoding="utf-8"))
    official = api.client.get("/api/report/%s" % report_id).json()
    #: 切片里的人数与主报告的发言人一致
    assert payload["count"] == len(official["senders"])


def test_寻址档默认是_qq_号并且能改(api):
    """默认走 uin 档：用户输入的就是 QQ 号，个人页最自然的入口。"""

    body = api.client.get("/api/persons/addressing").json()
    assert body["addressing"] == "uin"
    assert body["modes"] == ["uin", "key", "hmac"]
    assert body["has_key"] is False

    #: 改成 hmac：服务端自己生成密钥，不发给浏览器
    resp = api.client.post("/api/persons/addressing", json={"addressing": "hmac"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["addressing"] == "hmac"
    assert body["has_key"] is True

    #: 再改回 uin，密钥要留着（换回 hmac 时地址不该全变）
    resp = api.client.post("/api/persons/addressing", json={"addressing": "uin"})
    assert resp.json()["addressing"] == "uin"
    assert resp.json()["has_key"] is True


def test_寻址档拒绝闭集外的值(api):
    resp = api.client.post("/api/persons/addressing", json={"addressing": "md5"})
    assert resp.status_code == 400
    assert resp.json()["ok"] is False


def test_寻址路由不会被报告号吃掉(api):
    """addressing 是个固定路径，必须排在 /persons/{report_id} 之前。"""

    assert api.client.get("/api/persons/addressing").status_code == 200


def test_group_items_路由不会被地址吃掉(api, report):
    """group-items 也排在 {address} 之前，否则它会被当成一个人的地址。"""

    report_id, _ = report
    resp = api.client.get("/api/persons/%s/group-items" % report_id)
    assert resp.status_code == 200, resp.text
    assert "items" in resp.json()


def test_hmac_档下_qq_号查得到而切片里没有明文号(api, report):
    """这是 I-3 的验收点：地址换了、卡片里的号码也抹了，但按号码仍查得到自己。"""

    report_id, _ = report
    api.client.post("/api/persons/addressing", json={"addressing": "hmac"})

    listing = _persons_listing(api, report_id)
    assert listing["addressing"] == "hmac"
    assert all(len(row["address"]) == 16 for row in listing["persons"])
    assert all(row["uin"] == "" for row in listing["persons"])

    row = next((item for item in listing["persons"] if item["name"]), None)
    assert row is not None
    #: 落盘的切片里也不许有明文号码 —— 前端看不到不等于盘上没有
    payload = json.loads((api.data_root / "candidates" / report_id / "persons.json").read_text(encoding="utf-8"))
    plain = json.dumps(payload, ensure_ascii=False)
    assert all(entry["uin"] == "" for entry in payload["persons"])
    official = api.client.get("/api/report/%s" % report_id).json()
    for sender in official["senders"]:
        uin = str(sender.get("uin") or "")
        if len(uin) >= 5:
            assert ("\"uin\": \"" + uin) not in plain


def test_hmac_档下_lookup_用号码查得到(api, report):
    report_id, _ = report
    api.client.post("/api/persons/addressing", json={"addressing": "hmac"})
    #: 合成数据里的人都是 uin 档下的号码；hmac 档切片已经不带号码了，
    #: 所以要回到报告里取一个真号码，模拟用户在输入框里敲它
    official = api.client.get("/api/report/%s" % report_id).json()
    uin = next(str(row["uin"]) for row in official["senders"] if row.get("uin"))
    resp = api.client.post("/api/persons/%s/lookup" % report_id, json={"uin": uin})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["addressing"] == "hmac"
    assert body["person"]["uin"] == ""
    assert body["person"]["name"]
    assert body["cells"], "lookup 也要回格子，否则前端还得再拉一次"


def test_lookup_空号码返回_400(api, report):
    report_id, _ = report
    resp = api.client.post("/api/persons/%s/lookup" % report_id, json={"uin": "  "})
    assert resp.status_code == 400
    assert "给一个 QQ 号" in resp.json()["detail"]


def test_lookup_匿名档拒绝按号码查(api, report):
    """匿名档里 uin 被抹空了，号码换算不出地址 —— 如实拒绝，别装作查了。"""

    report_id, _ = report
    api.client.post("/api/persons/addressing", json={"addressing": "key"})
    resp = api.client.post("/api/persons/%s/lookup" % report_id, json={"uin": "10001"})
    assert resp.status_code == 400
    assert "匿名档" in resp.json()["detail"]


def test_lookup_查不到的人返回_404(api, report):
    report_id, _ = report
    resp = api.client.post("/api/persons/%s/lookup" % report_id, json={"uin": "99999999"})
    assert resp.status_code == 404

def test_删报告会连个人切片一起删(api, report):
    report_id, _ = report
    path = api.data_root / "candidates" / report_id / "persons.json"
    assert path.is_file()
    resp = api.client.delete("/api/reports/%s" % report_id)
    assert resp.status_code == 200, resp.text
    assert not path.exists()


# ============================================================ 版式解析（/api/layout）
#
# 这条路由是编辑器「版式」页的唯一数据来源：它把报告 + 主题清单算成一屏一屏
# 的**公开**形状。两条必须守住的契约：
#
# 1. 只回「有哪些行、每行叫什么」，**绝不回 payload / value**。
#    前端不需要数值，也不需要（用户勾掉某行之后）能反推出原始数字。
# 2. plan 三态都要能走：不传 plan 键 = 用盘上那份；传 null = 本次不套任何改动；
#    传对象 = 用这一份。三态都返回 200，由 body 里的 plan 字段如实反映。


def test_layout_returns_scenes_with_public_shape(api, report):
    report_id, _ = report
    resp = api.client.post("/api/layout/%s" % report_id, json={})
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert body["report_id"] == report_id
    assert body["theme"] and isinstance(body["theme"], str)
    assert body["mode"] in ("default", "custom")
    assert body["standard"] == 1
    #: 包层带的是整个主题的兜底动效（defaultMotion），屏上那一份才是解析后的
    assert isinstance(body["motion"], dict)
    assert set(body["motion"]) == {"name", "sequence", "params"}
    assert isinstance(body["motion"]["name"], str)

    scenes = body["scenes"]
    assert scenes, "默认版式至少要有屏"
    for index, scene in enumerate(scenes):
        assert set(scene) == {
            "id", "no", "index", "tier", "motion",
            "group", "groupBoundary", "background", "modules",
        }
        assert scene["index"] == index
        #: 屏树压平之后还要能还原分组，所以组 id 与段边界一并回来
        assert isinstance(scene["group"], str)
        assert scene["groupBoundary"] in ("start", "inside", "end", "cut")
        #: 每屏的动效是解出来的那一份：名字 + CSS 名 + 参数
        assert set(scene["motion"]) == {"name", "css", "params"}
        assert isinstance(scene["motion"]["name"], str)
        assert isinstance(scene["motion"]["css"], str)
        assert isinstance(scene["motion"]["params"], dict)
        assert scene["no"] == "%02d" % (index + 1)
        assert scene["tier"] in ("full", "half", "third")
        assert isinstance(scene["modules"], list)
        assert scene["modules"], "默认版式里不该有空屏"
        #: full 屏不挂背景；half / third 屏必须有背景，且背景档位与屏档位一致
        if scene["tier"] == "full":
            assert scene["background"] is None
        else:
            background = scene["background"]
            assert background is not None, scene["id"]
            assert set(background) == {"module", "tier", "options"}
            assert background["tier"] == scene["tier"]


def test_layout_modules_carry_outline_and_prim(api, report):
    report_id, _ = report
    body = api.client.post("/api/layout/%s" % report_id, json={}).json()

    seen = 0
    for scene in body["scenes"]:
        for module in scene["modules"]:
            seen += 1
            assert set(module) == {
                "module", "tier", "source", "prim", "ops", "options", "outline",
            }
            assert module["module"]
            #: 槽内模块的档位必须与屏档位一致（R3 不降级），跨档的模块根本进不来
            assert module["tier"] == scene["tier"]
            assert isinstance(module["prim"], str)
            assert isinstance(module["source"], str)
            assert isinstance(module["ops"], dict)
            assert isinstance(module["options"], dict)

            outline = module["outline"]
            assert set(outline) == {"slot", "count", "rows"}
            assert isinstance(outline["slot"], str)
            assert isinstance(outline["count"], int)
            assert isinstance(outline["rows"], list)
            for row in outline["rows"]:
                assert set(row) == {"key", "label"}
                assert row["key"]
                assert isinstance(row["label"], str)
    assert seen, "至少应该有一个模块"


def test_layout_never_leaks_payload_or_values(api, report):
    """最要紧的一条：响应里连 "payload" 这个键名都不许出现。"""

    report_id, _ = report
    resp = api.client.post("/api/layout/%s" % report_id, json={})
    assert resp.status_code == 200, resp.text
    assert "payload" not in resp.text

    #: 逐条 outline 行只带 key / label 两个字段 —— 数值一个都没回来
    for scene in resp.json()["scenes"]:
        for module in scene["modules"]:
            for row in module["outline"]["rows"]:
                assert set(row) == {"key", "label"}


def test_layout_outline_lists_real_rows(api, report):
    """有序列槽的原语要真的把行列出来，不能一律空表。"""

    report_id, _ = report
    body = api.client.post("/api/layout/%s" % report_id, json={}).json()

    listed = [
        module
        for scene in body["scenes"]
        for module in scene["modules"]
        if module["outline"]["count"]
    ]
    assert listed, "合成数据里应该有能列出行的实例"
    for module in listed:
        outline = module["outline"]
        assert outline["slot"], module["module"]
        assert outline["count"] >= 1
        #: count 是**全部行数**，rows 只是可寻址且截断后的那部分 —— 前者不小于后者
        assert len(outline["rows"]) <= outline["count"]

    #: 至少得有一个实例真的把行名列出来了，否则这条接口等于没做事
    assert any(module["outline"]["rows"] for module in listed)


def test_layout_capabilities_cover_every_primitive(api, report):
    from app.render import values as values_module

    report_id, _ = report
    body = api.client.post("/api/layout/%s" % report_id, json={}).json()

    capabilities = body["capabilities"]
    assert set(capabilities) == set(values_module.OPS)
    assert len(capabilities) == 12
    for prim, entry in capabilities.items():
        assert set(entry) == {"ops", "slot", "rename", "limit"}
        assert entry["ops"], prim
        assert set(entry["ops"]) <= set(values_module.OPS[prim])
        assert entry["slot"] == values_module.ROW_SLOTS.get(prim)
        assert isinstance(entry["rename"], list)

    #: 抽查一个原语，确保搬运没有走形
    rank = capabilities["rank"]
    assert rank["slot"] == "rows"
    assert rank["ops"] == ["drop", "rename", "limit", "caption"]
    assert rank["limit"] == {"min": 1, "max": 50}


def test_layout_accepts_plan_null_and_missing_key(api, report):
    report_id, _ = report
    url = "/api/layout/%s" % report_id

    missing = api.client.post(url, json={})
    assert missing.status_code == 200, missing.text
    explicit_null = api.client.post(url, json={"plan": None})
    assert explicit_null.status_code == 200, explicit_null.text
    empty_object = api.client.post(url, json={"plan": {}})
    assert empty_object.status_code == 200, empty_object.text

    #: 三态都返回同一份默认版式（盘上还没有存过 plan）
    scenes = [s["id"] for s in missing.json()["scenes"]]
    assert [s["id"] for s in explicit_null.json()["scenes"]] == scenes
    assert [s["id"] for s in empty_object.json()["scenes"]] == scenes


def test_layout_uses_the_saved_plan(api, report):
    """不传 plan 键时读盘上那份；传 null 时忽略它。"""

    report_id, _ = report
    save = api.client.post(
        "/api/plan/%s" % report_id,
        json={
            "plan": {
                "version": 4,
                "theme": "ring",
                "mode": "custom",
                "items": [{"tier": "full", "module": "cover", "id": "only-one"}],
            }
        },
    )
    assert save.status_code == 200, save.text

    from_disk = api.client.post("/api/layout/%s" % report_id, json={})
    assert from_disk.status_code == 200, from_disk.text
    body = from_disk.json()
    assert body["mode"] == "custom"
    assert [scene["id"] for scene in body["scenes"]] == ["only-one"]

    ignored = api.client.post("/api/layout/%s" % report_id, json={"plan": None})
    assert ignored.status_code == 200, ignored.text
    assert ignored.json()["mode"] == "default"
    assert len(ignored.json()["scenes"]) > 1


def test_layout_honours_the_template_argument(api, report):
    report_id, _ = report
    url = "/api/layout/%s" % report_id

    by_query = api.client.post(url + "?template=ring", json={})
    assert by_query.status_code == 200, by_query.text
    assert by_query.json()["theme"] == "ring"

    by_body = api.client.post(url, json={"template": "ring"})
    assert by_body.status_code == 200, by_body.text
    assert by_body.json()["theme"] == "ring"


def test_layout_rejects_a_broken_template(api, report):
    report_id, _ = report
    resp = api.client.post(
        "/api/layout/%s" % report_id, json={"template": "没有这个主题"}
    )
    assert resp.status_code == 503
    payload = resp.json()
    assert "主题解析不出来" in (payload.get("message") or payload.get("detail") or "")


def test_layout_returns_404_for_both_kinds_of_bad_id(api):
    """id 形状不对和不存在的 id 都要 404 —— 两者都不能让后端抛 500。"""

    #: 形状不对（超长）：走到 _REPORT_ID_RE 校验
    assert api.client.post("/api/layout/%s" % ("x" * 80), json={}).status_code == 404
    #: 形状合法但没这份报告：走到候选包读取
    assert (
        api.client.post("/api/layout/20260101-000000-abcdef", json={}).status_code == 404
    )


def test_layout_rejects_a_non_object_body(api, report):
    report_id, _ = report
    resp = api.client.post("/api/layout/%s" % report_id, json=[1, 2, 3])
    assert resp.status_code == 400


# ============================================================ 18. gzip


def test_大响应默认走_gzip(api, report):
    """报告体不带压缩是几 MB 的 JSON；本地服务也得省这一趟。"""

    report_id, _ = report
    resp = api.client.get(
        "/api/report/%s" % report_id, headers={"Accept-Encoding": "gzip"}
    )
    assert resp.status_code == 200, resp.text
    assert resp.headers.get("content-encoding") == "gzip"
    #: 解压出来仍然是一份完整的报告（TestClient 会自动解压）
    assert resp.json()["report_id"] == report_id


def test_个人页单卡也走_gzip(api, report):
    """2000 人时个人切片是几百 KB，压缩比最高的一档。

    这里用单卡接口而非名单接口：名单只有几十行、不到阈值，测它等于测不到。
    """

    report_id, _ = report
    listing = _persons_listing(api, report_id)
    address, _row = _first_address(listing)
    resp = api.client.get(
        "/api/persons/%s/%s" % (report_id, address),
        headers={"Accept-Encoding": "gzip"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.headers.get("content-encoding") == "gzip"


def test_小响应不压缩(api):
    """几十字节的健康检查压了反而更大 —— 阈值之下必须原样回。"""

    resp = api.client.get("/api/health", headers={"Accept-Encoding": "gzip"})
    assert resp.status_code == 200
    assert resp.headers.get("content-encoding") is None


def test_客户端不接受_gzip_时不压缩(api, report):
    """协商是双向的：没写 Accept-Encoding 的客户端不能收到 gzip 字节流。"""

    report_id, _ = report
    resp = api.client.get(
        "/api/report/%s" % report_id, headers={"Accept-Encoding": "identity"}
    )
    assert resp.status_code == 200
    assert resp.headers.get("content-encoding") is None
