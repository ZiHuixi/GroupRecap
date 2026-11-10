"""Saved output references drive preview/export without mutating facts or old files."""
from pathlib import Path

from fastapi.testclient import TestClient
from app.server import create_app
from tests._helpers import leaderboard_fixture, write_export


def test_saved_plan_drives_scene_and_export_and_invalid_writes_are_atomic(tmp_path):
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
        plan = {"theme": "standard", "mode": "custom", "items": [
            {"id": "only-count", "module": "msg-count", "source": "msg.count::main",
             "data": {"limit": 2}, "options": {"title": "我的标题"}}]}
        response = client.put(f"/api/plans/{analysis_id}", json={"plan": plan})
        assert response.status_code == 200, response.text
        saved = response.json()["plan"]
        assert saved["items"] == plan["items"]
        assert client.get(f"/api/plans/{analysis_id}").json()["plan"] == saved
        scene = client.get(f"/api/analysis/{analysis_id}/scene")
        assert scene.status_code == 200, scene.text
        assert len(scene.json()["scenes"]) == 1
        assert scene.json()["scenes"][0]["modules"][0]["source"] == plan["items"][0]["source"]
        assert len(scene.json()["scenes"][0]["modules"][0]["payload"]["rows"]) == 2
        reset = client.post(f"/api/analysis/{analysis_id}/scene", json={"plan": None})
        assert len(reset.json()["scenes"]) > 1
        before = path.read_bytes()
        assert client.post(f"/api/plan/{analysis_id}", json={"plan": None}).status_code == 404
        assert path.read_bytes() == before
        exported = client.post(f"/api/analysis/{analysis_id}/exports", json={})
        assert exported.status_code == 200, exported.text
        html = Path(exported.json()["path"]).read_text(encoding="utf-8")
        assert 'only-count' in html
        before = path.read_bytes()
        invalid = {**plan, "items": [{"module": "msg-count", "source": "msg.count::missing"}]}
        assert client.put(f"/api/plans/{analysis_id}", json={"plan": invalid}).status_code == 400
        assert path.read_bytes() == before
        assert client.get(f"/api/analysis/{analysis_id}").json() == snapshot
        path.write_text("{broken", encoding="utf-8")
        for route in (f"/api/plans/{analysis_id}", f"/api/analysis/{analysis_id}/scene", f"/api/analysis/{analysis_id}/html"):
            assert client.get(route).status_code == 409
        assert client.get(f"/api/plan/{analysis_id}").status_code == 404
        assert client.post(f"/api/plan/{analysis_id}", json={"plan": None}).status_code == 404
        assert path.read_text(encoding="utf-8") == "{broken"
        assert client.put(f"/api/plans/{analysis_id}", json={"plan": None}).status_code == 200
        assert not path.exists()


def test_editor_plan_input_is_normalized_to_and_keeps_output_identity(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    with TestClient(create_app(str(tmp_path / "data"))) as client:
        uploaded = client.post("/api/analysis/sync", files={"file": ("qce.json", raw)})
        assert uploaded.status_code == 200, uploaded.text
        analysis_id = uploaded.json()["analysisId"]
        editor_plan = {"theme": "standard", "mode": "custom", "items": [
            {"id": "count", "tier": "full", "module": "msg-count", "source": "msg.count::main",
             "data": {"limit": 1}}]}
        saved = client.put(f"/api/plans/{analysis_id}", json={"plan": editor_plan})
        assert saved.status_code == 200, saved.text
        node = saved.json()["plan"]["items"][0]
        assert node["source"] == "msg.count::main"
        layout = client.post(f"/api/analysis/{analysis_id}/scene", json={"plan": editor_plan})
        assert layout.status_code == 200, layout.text
        instance = layout.json()["scenes"][0]["modules"][0]
        assert instance["source"] == "msg.count::main"
        assert instance["prim"] == "rank"
        assert len(instance["outline"]["rows"]) == 1
