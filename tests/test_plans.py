"""Saved output references drive preview/export without mutating facts or old files."""
from fastapi.testclient import TestClient
from app.server import create_app
from tests.fixture_messages import analyze_fixture
from tests._helpers import site_scripts, leaderboard_fixture, write_export, confirm_text_review


def test_saved_plan_drives_scene_and_export_and_invalid_writes_are_atomic(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    root = tmp_path / "data"
    with TestClient(create_app(str(root))) as client:
        uploaded = analyze_fixture(client, raw)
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
        confirm_text_review(client, analysis_id)
        exported = client.post(f"/api/analysis/{analysis_id}/exports", json={})
        assert exported.status_code == 200, exported.text
        html = site_scripts(exported.json()["path"])
        assert 'only-count' in html
        before = path.read_bytes()
        invalid = {**plan, "items": [{"module": "msg-count", "source": "msg.count::missing"}]}
        assert client.put(f"/api/plans/{analysis_id}", json={"plan": invalid}).status_code == 400
        duplicate = {**plan, "items": plan["items"] * 2}
        for invalid in (duplicate, {**plan, "personal": duplicate}):
            response = client.put(f"/api/plans/{analysis_id}", json={"plan": invalid})
            assert response.status_code == 400 and "only-count" in response.text
        assert path.read_bytes() == before
        assert client.get(f"/api/analysis/{analysis_id}").json() == snapshot
        path.write_text("{broken", encoding="utf-8")
        for route in (f"/api/plans/{analysis_id}", f"/api/analysis/{analysis_id}/scene"):
            assert client.get(route).status_code == 409
        assert client.post(f"/api/analysis/{analysis_id}/html", json={}).status_code == 409
        assert client.get(f"/api/plan/{analysis_id}").status_code == 404
        assert client.post(f"/api/plan/{analysis_id}", json={"plan": None}).status_code == 404
        assert path.read_text(encoding="utf-8") == "{broken"
        client.app.state.db.save_plan_versions(analysis_id, {"format": 2})
        assert client.put(f"/api/plans/{analysis_id}", json={"plan": None}).status_code == 409
        assert path.read_text(encoding="utf-8") == "{broken"
        client.app.state.db.save_plan_versions(analysis_id, None)
        assert client.put(f"/api/plans/{analysis_id}", json={"plan": None}).status_code == 200
        assert not path.exists()


def test_editor_plan_input_is_normalized_to_and_keeps_output_identity(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    with TestClient(create_app(str(tmp_path / "data"))) as client:
        uploaded = analyze_fixture(client, raw)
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


def test_personal_plan_round_trips_preview_context_and_export(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    with TestClient(create_app(str(tmp_path / 'data'))) as client:
        snapshot = analyze_fixture(client, raw).json()
        identity = snapshot['analysisId']
        plan = {'theme': 'standard', 'mode': 'custom', 'items': [{'id': 'group', 'module': 'cover'}],
                'personal': {'theme': 'standard', 'mode': 'custom', 'items': [
                    {'id': 'my-clock', 'module': 'personal-recap.rhythm', 'options': {'title': 'Edited personal clock', 'showRanks': False}},
                    {'id': 'my-cover', 'module': 'personal-recap.identity'}]}}
        saved = client.put(f'/api/plans/{identity}', json={'plan': plan})
        assert saved.status_code == 200, saved.text
        stored = saved.json()['plan']
        for who in snapshot['roster'][:2]:
            context = {'scope': 'person', 'member': who['pid']}
            layout = client.post(f'/api/analysis/{identity}/scene', json=context)
            assert layout.status_code == 200, layout.text
            assert [scene['id'] for scene in layout.json()['scenes']] == ['my-clock', 'my-cover']
            assert layout.json()['member'] == who['pid']
            html = client.post(f'/api/analysis/{identity}/html', json=context)
            assert html.status_code == 200 and 'Edited personal clock' in html.text
        assert client.get(f'/api/plans/{identity}').json()['plan'] == stored
        assert len(client.get(f'/api/analysis/{identity}/scene').json()['scenes']) == 1
        assert client.post(f'/api/analysis/{identity}/scene', json={'scope': 'person', 'member': 'missing'}).status_code == 400
        confirm_text_review(client, identity)
        exported = client.post(f'/api/analysis/{identity}/exports', json={}).json()
        assert exported['format'] == 'site' and exported['site']['deployedBytes'] < 100_000_000
        code = site_scripts(exported['path'])
        assert 'Edited personal clock' in code and 'my-clock' in code
        assert 'window.__REPORT_DATA__' in code
        # The full canonical analysis remains available through the API, not duplicated in the reader.
        import re, json
        delivered = json.loads(re.search(r'window\.__REPORT_DATA__ = (.*?);\n', code).group(1))
        assert 'measures' not in delivered and 'params' not in delivered and 'results' not in delivered
        assert len(delivered['personalLayout']['scenes']) == 2
        single = client.post(f'/api/analysis/{identity}/exports', json={'format': 'html'})
        assert single.status_code == 400, single.text
