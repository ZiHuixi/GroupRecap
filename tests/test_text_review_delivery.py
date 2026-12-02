"""Publication requires explicit review of the current report's text candidates."""
import json
from pathlib import Path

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
        assert not list(app.state.paths.exports.glob("*"))
        assert client.get(base + "/exports").json()["exports"] == []
        confirm_text_review(client, snapshot["analysisId"])
        assert client.get(base + "/editor").status_code == 200
        assert client.post(base + "/exports", json={"format": "html"}).status_code == 400
        assert client.post(base + "/exports/png").status_code == 404
        assert client.get(base + "/html").status_code in (404, 405)
        assert client.get(base + "/members").status_code == 404
        assert client.post(base + "/members/lookup", json={"uin": "10001"}).status_code == 404
        assert client.get("/api/settings/member-addressing").status_code == 404
        settings_url = "/api/settings/export-limits"
        defaults = {"fileLimitMb": 200, "totalLimitMb": 500, "zipLimitMb": 500}
        assert client.get(settings_url).json() == {"limits": defaults, "defaults": defaults}
        limits = {"fileLimitMb": 1, "totalLimitMb": 2, "zipLimitMb": 3}
        assert client.put(settings_url, json=limits).json() == {"limits": limits, "defaults": defaults}
        assert client.put(settings_url, json={**limits, "zipLimitMb": True}).status_code == 400
        assert client.get(settings_url).json()["limits"] == limits
        exported = client.post(base + "/exports", json={})
        assert exported.status_code == 200, exported.text
        assert Path(exported.json()["path"]).suffix == ".zip"
        site = exported.json()["site"]
        assert (site["fileLimit"], site["totalLimit"], site["zipLimit"]) == (1_000_000, 2_000_000, 3_000_000)
        monkeypatch.setattr("app.api.analysis.render_analysis", lambda *a, **kw:
                            "<head><style>" + "a" * 1_000_001 + "</style></head>"
                            "<body><script>window.report = true;</script></body>")
        rejected = client.post(base + "/exports", json={})
        assert rejected.status_code == 400 and "单文件上限 1 MB" in rejected.json()["detail"]
        assert len(client.get(base + "/exports").json()["exports"]) == 1
