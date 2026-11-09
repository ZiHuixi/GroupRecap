"""End-to-end native snapshot and isolated reanalysis contract."""
from copy import deepcopy
import json
import hashlib
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.infra import analysis_store
from app.server import create_app
from tests._helpers import leaderboard_fixture, write_export


def test_native_upload_reanalysis_and_read_views(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    root = tmp_path / "data"
    with TestClient(create_app(str(root))) as client:
        response = client.post("/api/analysis/sync", files={"file": ("qce.json", raw, "application/json")})
        assert response.status_code == 200, response.text
        first = response.json()
        first_id = first["analysisId"]
        assert first["version"] == 2
        assert len(first["results"]) == 207
        assert all(value["status"] == "ok" for value in first["results"].values())
        assert (root / "analyses" / (first_id + ".json")).exists()
        assert not list((root / "reports").glob("*.json"))
        assert not list((root / "candidates").rglob("*.json"))
        before = deepcopy(first)
        response = client.post(f"/api/analysis/{first_id}/reanalyze", json={"changes": {"time.night": {"night.start_hour": 1}}})
        assert response.status_code == 200, response.text
        second = response.json()
        assert second["analysisId"] != first_id
        assert second["params"]["time.night"]["night.start_hour"] == 1
        for key in first["measures"]:
            if key != "time.night":
                assert second["measures"][key] == first["measures"][key], key
                assert second["params"][key] == first["params"][key], key
        assert client.get(f"/api/analysis/{first_id}").json() == before
        view = client.get(f"/api/analysis/{first_id}/blocks", params={"items": "msg.count,meme.hot", "output": "*", "top": 200})
        assert view.status_code == 200
        assert "main" in view.json()["blocks"]["msg.count"]
        assert "personal" in view.json()["blocks"]["meme.hot"]
        pid = first["roster"][0]["pid"]
        person = client.get(f"/api/analysis/{first_id}/person/{pid}")
        assert person.status_code == 200
        assert "main" in person.json()["cells"]["msg.count"]
        params = client.get(f"/api/analysis/{first_id}/params/time.night").json()
        assert params["itemId"] == "time.night"
        assert params["values"]["night.start_hour"] == 0
        scenes = client.get(f"/api/analysis/{first_id}/scene").json()
        assert scenes["version"] == 5 and scenes["scenes"]
        assert all("instances" in scene and "sectionIndex" in scene for scene in scenes["scenes"])
        html = client.get(f"/api/analysis/{first_id}/html")
        assert html.status_code == 200
        assert "__REPORT_DATA__" in html.text and "__REPORT_LAYOUT__" in html.text
        preview = client.post(f"/api/analysis/{first_id}/html", json={
            "privacy": {"mode": "public"},
            "plan": {"version": 5, "template": "ring", "mode": "custom", "nodes": [
                {"id": "count", "module": "rank-plain", "source": {"itemId": "msg.count", "outputId": "main"}}]}})
        assert preview.status_code == 200, preview.text
        embedded = json.loads(re.search(r"window\.__REPORT_DATA__ = (.*?);\n", preview.text).group(1))
        layout = json.loads(re.search(r"window\.__REPORT_LAYOUT__ = (.*?);\n", preview.text).group(1))
        assert embedded["meta"]["privacy"]["mode"] == "public"
        assert all(row["name"].startswith("群友") for row in embedded["senders"])
        assert len(layout["scenes"]) == 1 and not layout["issues"]
        assert layout["scenes"][0]["modules"][0]["source"] == "msg.count"
        # Message selection belongs to the report; attempting it as an item
        # parameter must not silently create independent member universes.
        invalid = client.post(f"/api/analysis/{first_id}/reanalyze", json={
            "changes": {"time.night": {"analyze.exclude_uins": [pid]}}})
        assert invalid.status_code == 400
        selected = client.post(f"/api/analysis/{first_id}/reanalyze", json={
            "changes": {}, "inputSettings": {"filters": {"exclude_uins": [pid]}}})
        assert selected.status_code == 200, selected.text
        scoped = selected.json()
        assert scoped["group"]["analyzedMessages"] < first["group"]["analyzedMessages"]
        assert pid not in scoped["measures"]["msg.count"]["main"]["rows"]
        assert scoped["params"] == first["params"]


def test_invalid_parameter_change_does_not_publish_snapshot(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    root = tmp_path / "data"
    with TestClient(create_app(str(root))) as client:
        response = client.post("/api/analysis/sync", files={"file": ("qce.json", raw)},
                               data={"params": json.dumps({"time.night": {"top": 200}})})
        assert response.status_code == 400
        assert not list((root / "analyses").glob("*.json"))


def test_snapshot_store_refuses_overwrite_and_path_escape(tmp_path):
    snapshot = {"analysisId": "one", "version": 2}
    analysis_store.publish(tmp_path, snapshot)
    with pytest.raises(FileExistsError):
        analysis_store.publish(tmp_path, {**snapshot, "version": 99})
    assert analysis_store.read(tmp_path, "one") == snapshot
    with pytest.raises(ValueError):
        analysis_store.read(tmp_path, "../escape")
    assert len(list(tmp_path.glob("*"))) == 1


@pytest.mark.parametrize("mode", ["share", "public"])
def test_privacy_is_published_before_return_and_survives_reanalysis(tmp_path, mode):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    root = tmp_path / "data"
    app = create_app(str(root))
    with TestClient(app) as client:
        first_response = client.post("/api/analysis/sync", files={"file": ("qce.json", raw)}, data={
            "privacy": json.dumps({"mode": mode}),
            "input_settings": json.dumps({"filters": {"exclude_uins": ["10003"]}})})
        assert first_response.status_code == 200, first_response.text
        first = first_response.json()
        first_id = first["analysisId"]
        assert first == analysis_store.read(root / "analyses", first_id)
        assert first["addressing"] == "alias"
        assert first["provenance"]["inputSettingsRedacted"]
        assert all(row["pid"].startswith("群友") for row in first["roster"])
        response = client.post(f"/api/analysis/{first_id}/reanalyze", json={"changes": {"time.night": {"night.start_hour": 1}}})
        assert response.status_code == 200, response.text
        second = response.json()
        assert second["privacy"] == first["privacy"]
        assert second["group"]["analyzedMessages"] == first["group"]["analyzedMessages"]
        for item_id in first["measures"]:
            if item_id != "time.night":
                assert first["measures"][item_id] == second["measures"][item_id], item_id
        active = next(row for row in first["roster"] if row["messages"] > 0)
        filtered = client.post(f"/api/analysis/{first_id}/reanalyze", json={"changes": {},
            "inputSettings": {"filters": {"exclude_uins": [active["pid"]]}}})
        assert filtered.status_code == 200, filtered.text
        # Replaces the exclusion list: 10003 has two kept messages in this fixture.
        assert filtered.json()["group"]["analyzedMessages"] == first["group"]["analyzedMessages"] + 2 - active["messages"]
        html = client.get(f"/api/analysis/{first_id}/html")
        assert html.status_code == 200
        assert '"key":"10003"' not in html.text
        # A copied shareable artifact cannot silently replace the omitted
        # private settings with defaults and pretend its facts are equivalent.
        app.state.db.delete_analysis_config(first_id)
        missing = client.post(f"/api/analysis/{first_id}/reanalyze", json={"changes": {}})
        assert missing.status_code == 424
        assert client.get(f"/api/analysis/{first_id}/blocks").status_code == 200


def test_native_exports_are_tracked_and_privacy_is_part_of_their_identity(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture(), name="不要公开的群名").read_bytes()
    root = tmp_path / "data"
    with TestClient(create_app(str(root))) as client:
        response = client.post("/api/analysis/sync", files={"file": ("qce.json", raw)})
        assert response.status_code == 200, response.text
        snapshot = response.json()
        analysis_id = snapshot["analysisId"]
        exports = []
        for privacy in ("private", "public", "public"):
            response = client.post(f"/api/analysis/{analysis_id}/exports", json={"privacy": {"mode": privacy}})
            assert response.status_code == 200, response.text
            record = response.json()
            data = Path(record["path"]).read_bytes()
            assert record["contentHash"] == "sha256:" + hashlib.sha256(data).hexdigest()
            assert len(data) == record["bytes"]
            if privacy == "public":
                assert "不要公开的群名" not in data.decode("utf8")
                assert "uin" in record["privacy"]["hide"]
            exports.append(record)
        assert len({r["exportId"] for r in exports}) == len({r["path"] for r in exports}) == 3
        assert exports[0]["renderSignature"] != exports[1]["renderSignature"]
        assert exports[1]["renderSignature"] == exports[2]["renderSignature"]
        listed = client.get(f"/api/analysis/{analysis_id}/exports").json()["exports"]
        assert [r["exportId"] for r in listed] == [r["exportId"] for r in reversed(exports)]
        assert all(r["exists"] for r in listed)
        assert client.get(f"/api/analysis/{analysis_id}").json() == snapshot
        assert not list((root / "reports").glob("*.json"))
        assert not list((root / "candidates").rglob("*.json"))
