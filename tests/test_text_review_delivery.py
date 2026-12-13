"""Publication requires explicit review of the current report's text candidates."""
import json
from pathlib import Path
from threading import Event
from time import monotonic, sleep

from fastapi.testclient import TestClient

from app.infra import analysis_store
from app.server import create_app
from tests._helpers import confirm_text_review, publish_review_fixture


def test_editor_and_exports_require_review_before_any_artifact_is_written(tmp_path, monkeypatch):
    app = create_app(str(tmp_path))
    snapshot = json.loads(Path("templates/_toolkit/dataset/analysis.json").read_text(encoding="utf8"))
    analysis_store.publish(app.state.paths.analyses, {**snapshot, "analysisId": "old-report"})
    publish_review_fixture(app.state.paths, snapshot)
    monkeypatch.setattr("app.api.analysis.render_analysis", lambda *a, **kw: "<html><body><script>window.report = true;</script></body></html>")
    monkeypatch.setattr("app.api.media.render_bundle", lambda *a, **kw: {})
    with TestClient(app) as client:
        base = "/api/analysis/" + snapshot["analysisId"]
        assert client.get("/api/analysis/old-report/text-review").status_code == 409
        assert client.get(base + "/editor").status_code == 409
        assert client.post(base + "/exports", json={}).status_code == 409
        assert client.post(base + "/exports/jobs", json={}).status_code == 409
        assert not list(app.state.paths.exports.glob("*"))
        assert client.get(base + "/exports").json()["exports"] == []
        confirm_text_review(client, snapshot["analysisId"])
        assert client.get(base + "/editor").status_code == 200
        assert client.post(base + "/exports", json={"format": "html"}).status_code == 400
        assert client.post(base + "/exports/jobs", json={"compressImages": "false"}).status_code == 400
        assert client.post(base + "/exports/png").status_code == 404
        assert client.get(base + "/html").status_code in (404, 405)
        members = client.get(base + "/members")
        assert members.status_code == 200 and isinstance(members.json().get("members"), list)
        assert client.post(base + "/members/lookup", json={"uin": "10001"}).status_code == 404
        assert client.get("/api/settings/member-addressing").status_code == 404
        settings_url = "/api/settings/export-limits"
        defaults = {"fileLimitMb": 200, "totalLimitMb": 500, "zipLimitMb": 200, "fileCountLimit": 2000}
        assert client.get(settings_url).json() == {"limits": defaults, "defaults": defaults}
        previous = {"fileLimitMb": 19, "totalLimitMb": 20, "zipLimitMb": 18}
        app.state.db.set_setting("export_limits", previous)
        assert client.get(settings_url).json()["limits"] == {**previous, "fileCountLimit": 2000}
        limits = {"fileLimitMb": 1, "totalLimitMb": 2, "zipLimitMb": 3, "fileCountLimit": 20}
        assert client.put(settings_url, json=limits).json() == {"limits": limits, "defaults": defaults}
        assert client.put(settings_url, json={**limits, "zipLimitMb": True}).status_code == 400
        for invalid_count in (1, 2.5, True):
            assert client.put(settings_url, json={**limits, "fileCountLimit": invalid_count}).status_code == 400
        assert client.get(settings_url).json()["limits"] == limits
        exported = client.post(base + "/exports", json={})
        assert exported.status_code == 200, exported.text
        assert Path(exported.json()["path"]).suffix == ".zip"
        site = exported.json()["site"]
        assert (site["fileLimit"], site["totalLimit"], site["zipLimit"]) == (1_048_576, 2_097_152, 3_145_728)
        assert site["fileCountLimit"] == 20
        assert client.put(settings_url, json={**limits, "fileCountLimit": site["fileCount"]}).status_code == 200
        count_rejected = client.post(base + "/exports", json={})
        assert count_rejected.status_code == 400
        assert f"文件总数必须小于 {site['fileCount']}" in count_rejected.json()["detail"]
        assert client.put(settings_url, json=limits).status_code == 200
        monkeypatch.setattr("app.api.analysis.render_analysis", lambda *a, **kw:
                            "<head><style>" + "a" * 1_048_576 + "</style></head>"
                            "<body><script>window.report = true;</script></body>")
        rejected = client.post(base + "/exports", json={})
        assert rejected.status_code == 400 and "单文件上限 1 MiB" in rejected.json()["detail"]
        assert len(client.get(base + "/exports").json()["exports"]) == 1
        assert len(list(app.state.paths.exports.iterdir())) == 1


def test_export_queue_progress_cancellation_and_persistent_history(tmp_path, monkeypatch):
    app = create_app(str(tmp_path))
    snapshot = json.loads(Path("templates/_toolkit/dataset/analysis.json").read_text(encoding="utf8"))
    snapshot["privacy"] = {"mode": "share", "hide": ["excerpts"]}
    publish_review_fixture(app.state.paths, snapshot)
    analysis_id = snapshot["analysisId"]
    base = f"/api/analysis/{analysis_id}"
    settings_url = "/api/settings/export-limits"
    jobs_url = "/api/export/jobs"
    asset_entered, render_entered, continue_assets, continue_render = (Event() for _ in range(4))
    clock = [1.0]
    document = "<head><style>" + "a" * 1_048_576 + "</style></head><body><script>window.report = true;</script></body>"

    def assets(*args, **kwargs):
        asset_entered.set()
        assert continue_assets.wait(10)
        return {}

    def render(*args, **kwargs):
        render_entered.set()
        assert continue_render.wait(10)
        return document

    def jobs(client):
        return {row["id"]: row for row in client.get(jobs_url).json()["jobs"]}

    def wait_job(client, job_id, status):
        deadline = monotonic() + 10
        while monotonic() < deadline:
            job = jobs(client)[job_id]
            if job["status"] == status:
                return job
            sleep(0.025)
        raise AssertionError(job)

    monkeypatch.setattr("app.deliver.export_jobs.monotonic", lambda: clock[0])
    monkeypatch.setattr("app.api.media.render_bundle", assets)
    monkeypatch.setattr("app.api.analysis.render_analysis", render)
    with TestClient(app) as client:
        confirm_text_review(client, analysis_id)
        try:
            first = client.post(base + "/exports/jobs", json={"privacy": {"mode": "public", "hide": ["uin"]}})
            assert first.status_code == 202, first.text
            first_id = first.json()["id"]
            assert asset_entered.wait(5)
            assert jobs(client)[first_id]["stage"] == "assets"
            second = client.post(base + "/exports/jobs", json={})
            second_id = second.json()["id"]
            assert jobs(client)[second_id]["queuePosition"] == 1
            assert client.delete(base).status_code == 409
            assert client.post(f"{jobs_url}/{second_id}/cancel").json()["status"] == "cancelled"

            assert client.put(settings_url, json={"fileLimitMb": 1, "totalLimitMb": 2, "zipLimitMb": 3, "fileCountLimit": 20}).status_code == 200
            third = client.post(base + "/exports/jobs", json={})
            assert third.status_code == 202
            third_id = third.json()["id"]
            clock[0] = 6.0
            continue_assets.set()
            assert render_entered.wait(5)
            active = jobs(client)[first_id]
            assert (active["stage"], active["progress"], active["etaSeconds"]) == ("render", 35, 10)
            assert client.get(jobs_url, params={"analysisId": "missing"}).json()["jobs"] == []
        finally:
            continue_assets.set()
            continue_render.set()
        completed = wait_job(client, first_id, "done")
        assert completed["progress"] == 100 and completed["budget"]["zipBytes"] > 0
        failed = wait_job(client, third_id, "failed")
        assert "单文件上限 1 MiB" in failed["error"]
        assert failed["budget"]["largestFileBytes"] == failed["budget"]["fileLimit"] == 1_048_576
        assert failed["result"] is None
        render_entered.clear()
        continue_render.clear()
        try:
            fourth_id = client.post(base + "/exports/jobs", json={}).json()["id"]
            assert render_entered.wait(5)
            cancelled = client.post(f"{jobs_url}/{fourth_id}/cancel").json()
            assert cancelled["cancelRequested"] and not cancelled["canCancel"]
        finally:
            continue_render.set()
        wait_job(client, fourth_id, "cancelled")
        records = client.get("/api/export/history").json()["exports"]
        assert [(row["exportId"], row["analysisId"], row["exists"]) for row in records] == [(first_id, analysis_id, True)]
        assert completed["result"] == {key: records[0][key] for key in ("name", "path", "bytes", "privacy")}
        assert records[0]["privacy"]["hide"] == ["excerpts", "uin"]
        assert "自定义范围" in records[0]["name"]
        assert records[0]["site"]["fileLimit"] == 209_715_200
        assert list(app.state.paths.exports.iterdir()) == [Path(records[0]["path"])]

    with TestClient(create_app(str(tmp_path))) as client:
        assert client.get("/api/export/history").json()["exports"] == records
        assert client.get(settings_url).json()["limits"]["fileLimitMb"] == 1
        preview_url = f"/api/export/{first_id}/preview"
        preview = client.post(preview_url)
        assert preview.status_code == 200 and preview.headers["cache-control"] == "no-store"
        assert preview.headers["content-type"].startswith("text/plain")
        assert "__REPORT_CHUNKS__" in preview.text and '<script src="./' not in preview.text
        assert client.post("/api/export/missing/preview").status_code == 404
        saved = Path(records[0]["path"])
        saved.write_bytes(b"modified")
        assert client.post(preview_url).status_code == 409
        saved.unlink()
        assert client.post(preview_url).status_code == 404
