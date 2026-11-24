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
        exported = client.post(base + "/exports", json={})
        assert exported.status_code == 200, exported.text
        assert Path(exported.json()["path"]).suffix == ".zip"
        assert len(client.get(base + "/exports").json()["exports"]) == 1
