"""Saved v5 references drive preview/export without mutating facts or old files."""
from pathlib import Path

from fastapi.testclient import TestClient
from app.server import create_app
from tests._helpers import leaderboard_fixture, write_export


def test_saved_v5_plan_drives_scene_and_export_and_invalid_writes_are_atomic(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    root = tmp_path / "data"
    with TestClient(create_app(str(root))) as client:
        uploaded = client.post("/api/analysis/sync", files={"file": ("qce.json", raw)})
        assert uploaded.status_code == 200, uploaded.text
        snapshot = uploaded.json()
        analysis_id = snapshot["analysisId"]
        path = root / "plans" / (analysis_id+".json")
        assert client.get(f"/api/plans/{analysis_id}").json()["plan"] is None
        plan = {"version": 5, "template": "ring", "mode": "custom", "nodes": [
            {"id": "only-count", "module": "rank-plain", "source": {"itemId": "msg.count", "outputId": "main"},
             "ops": {"limit": 2}, "options": {"title": "我的标题"}}]}
        response = client.put(f"/api/plans/{analysis_id}", json={"plan": plan})
        assert response.status_code == 200, response.text
        saved = response.json()["plan"]
        assert saved["nodes"] == plan["nodes"]
        assert client.get(f"/api/plans/{analysis_id}").json()["plan"] == saved
        scene = client.get(f"/api/analysis/{analysis_id}/scene")
        assert scene.status_code == 200, scene.text
        assert len(scene.json()["scenes"]) == 1
        assert scene.json()["scenes"][0]["instances"][0]["source"] == plan["nodes"][0]["source"]
        assert len(scene.json()["scenes"][0]["instances"][0]["payload"]["rows"]) == 2
        reset = client.post(f"/api/analysis/{analysis_id}/scene", json={"plan": None})
        assert len(reset.json()["scenes"]) > 1
        before = path.read_bytes()
        legacy_clear = client.post(f"/api/plan/{analysis_id}", json={"plan": None})
        assert legacy_clear.status_code == 409
        legacy_overwrite = client.post(f"/api/plan/{analysis_id}", json={"plan": {"version": 4, "theme": "ring"}})
        assert legacy_overwrite.status_code == 409
        assert path.read_bytes() == before
        assert client.get(f"/api/plan/{analysis_id}").json()["plan"] == saved
        exported = client.post(f"/api/analysis/{analysis_id}/exports", json={})
        assert exported.status_code == 200, exported.text
        html = Path(exported.json()["path"]).read_text(encoding="utf-8")
        assert 'only-count' in html
        before = path.read_bytes()
        invalid = {**plan, "nodes": [{"module": "rank-plain", "source": {"itemId": "msg.count", "outputId": "missing"}}]}
        assert client.put(f"/api/plans/{analysis_id}", json={"plan": invalid}).status_code == 400
        assert path.read_bytes() == before
        assert client.get(f"/api/analysis/{analysis_id}").json() == snapshot
        path.write_text("{broken", encoding="utf-8")
        for route in (f"/api/plans/{analysis_id}", f"/api/analysis/{analysis_id}/scene", f"/api/analysis/{analysis_id}/html"):
            assert client.get(route).status_code == 409
        assert client.get(f"/api/plan/{analysis_id}").status_code == 409
        assert client.post(f"/api/plan/{analysis_id}", json={"plan": None}).status_code == 409
        assert path.read_text(encoding="utf-8") == "{broken"
        assert client.put(f"/api/plans/{analysis_id}", json={"plan": None}).status_code == 200
        assert not path.exists()


def test_editor_plan_input_is_normalized_to_v5_and_keeps_output_identity(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    with TestClient(create_app(str(tmp_path / "data"))) as client:
        uploaded = client.post("/api/analysis/sync", files={"file": ("qce.json", raw)})
        assert uploaded.status_code == 200, uploaded.text
        analysis_id = uploaded.json()["analysisId"]
        editor_plan = {"version": 4, "theme": "ring", "mode": "custom", "items": [
            {"id": "count", "tier": "full", "module": "rank-plain", "source": "msg.count::main",
             "data": {"limit": 1}}]}
        saved = client.put(f"/api/plans/{analysis_id}", json={"plan": editor_plan})
        assert saved.status_code == 200, saved.text
        node = saved.json()["plan"]["nodes"][0]
        assert node["source"] == {"itemId": "msg.count", "outputId": "main"}
        layout = client.post(f"/api/layout/{analysis_id}", json={"plan": editor_plan})
        assert layout.status_code == 200, layout.text
        instance = layout.json()["scenes"][0]["modules"][0]
        assert instance["source"] == "msg.count::main"
        assert instance["sourceRef"] == {"itemId": "msg.count", "outputId": "main"}
        assert instance["prim"] == "rank"
        assert len(instance["outline"]["rows"]) == 1
