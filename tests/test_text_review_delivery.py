"""Publication requires explicit review of the current report's text candidates."""
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.infra import analysis_store
from app.server import create_app
from tests._helpers import confirm_text_review


def test_editor_and_exports_require_review_before_any_artifact_is_written(tmp_path, monkeypatch):
    app = create_app(str(tmp_path))
    snapshot = json.loads(Path("templates/_toolkit/dataset/analysis.json").read_text(encoding="utf8"))
    analysis_store.publish(app.state.paths.analyses, snapshot)
    monkeypatch.setattr("app.api.analysis.render_analysis", lambda *a, **kw: "<html>reviewed report</html>")
    monkeypatch.setattr("app.api.media.render_bundle", lambda *a, **kw: {})
    with TestClient(app) as client:
        base = "/api/analysis/" + snapshot["analysisId"]
        png = b"\x89PNG\r\n\x1a\nfixture"
        assert client.get(base + "/editor").status_code == 409
        assert client.post(base + "/exports", json={"format": "html"}).status_code == 409
        assert client.post(base + "/exports/png", content=png, headers={"Content-Type": "image/png"}).status_code == 409
        assert not list(app.state.paths.exports.glob("*"))
        assert client.get(base + "/exports").json()["exports"] == []
        confirm_text_review(client, snapshot["analysisId"])
        assert client.get(base + "/editor").status_code == 200
        assert client.post(base + "/exports", json={"format": "html"}).status_code == 200
        assert client.post(base + "/exports/png", content=png, headers={"Content-Type": "image/png"}).status_code == 200
        assert len(client.get(base + "/exports").json()["exports"]) == 2
