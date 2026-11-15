"""End-to-end native snapshot and isolated reanalysis contract."""
from copy import deepcopy
import json
import hashlib
import re
import time
import threading
import io
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.infra import analysis_store
from app.server import create_app
from app.measure.analysis import AnalysisSession
from app.declare.registry import ITEMS_BY_ID, PERSON_OUTPUTS
from tests._helpers import site_scripts, leaderboard_fixture, write_export, confirm_text_review


def test_upload_reanalysis_and_read_views(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    root = tmp_path / "data"
    with TestClient(create_app(str(root))) as client:
        response = client.post("/api/analysis/sync", files={"file": ("qce.json", raw, "application/json")})
        assert response.status_code == 200, response.text
        first = response.json()
        first_id = first["analysisId"]
        assert "version" not in first
        assert len(first["results"]) == len(ITEMS_BY_ID)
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
        person = client.get(f"/api/analysis/{first_id}/members/{pid}")
        assert person.status_code == 200
        person_view = person.json()
        assert "main" in person_view["cells"]["msg.count"]
        assert len(person_view["items"]) == len(PERSON_OUTPUTS)
        assert person_view["items"][0]["itemId"] == "time.rhythm"
        assert all({"itemId", "outputId", "domainName", "sort", "minN"} <= set(row)
                   for row in person_view["items"])
        assert len(person_view["shape"]["hour"]) == 24
        assert len(person_view["shape"]["week"]) == 7
        assert person_view["groupItems"]
        assert person_view["group"]["people"] == len(first["roster"])
        assert person_view["rankings"]["msg.count"]["main"]["rank"] >= 1
        roster = client.get(f"/api/analysis/{first_id}/roster").json()
        assert roster["addressing"] == first["addressing"]
        assert roster["group"]["analyzedMessages"] == first["group"]["analyzedMessages"]
        assert [row["pid"] for row in roster["roster"]] == [
            row["pid"] for row in sorted(first["roster"], key=lambda row: (-row["messages"], row["pid"]))]
        params = client.get(f"/api/analysis/{first_id}/params/time.night").json()
        assert params["itemId"] == "time.night"
        assert params["values"]["night.start_hour"] == 0
        scenes = client.get(f"/api/analysis/{first_id}/scene").json()
        assert scenes["scenes"] and "version" not in scenes
        assert all("modules" in scene and "sectionIndex" in scene for scene in scenes["scenes"])
        html = client.get(f"/api/analysis/{first_id}/html")
        assert html.status_code == 200
        assert "__REPORT_DATA__" in html.text and "__REPORT_LAYOUT__" in html.text
        preview = client.post(f"/api/analysis/{first_id}/html", json={
            "privacy": {"mode": "public"},
            "plan": {"theme": "standard", "mode": "custom", "items": [
                {"id": "count", "module": "msg-count", "source": "msg.count::main"}]}})
        assert preview.status_code == 200, preview.text
        embedded = json.loads(re.search(r"window\.__REPORT_DATA__ = (.*?);\n", preview.text).group(1))
        layout = json.loads(re.search(r"window\.__REPORT_LAYOUT__ = (.*?);\n", preview.text).group(1))
        assert embedded["privacy"]["mode"] == "public"
        assert all(row["name"].startswith("群友") for row in embedded["roster"])
        assert len(layout["scenes"]) == 1 and not layout["issues"]
        assert layout["scenes"][0]["modules"][0]["source"] == "msg.count::main"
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
        assert pid not in {member["pid"] for member in scoped["roster"]}
        assert client.get(f'/api/analysis/{scoped["analysisId"]}/members/{pid}').status_code == 404
        assert client.get(f"/api/analysis/{first_id}").json() == before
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


def test_upload_configuration_catalog_seeds_each_item_independently(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    with TestClient(create_app(str(tmp_path / "data"))) as client:
        configuration = client.get("/api/analysis/catalog").json()
        changes = {item["id"]: {key: configuration["params"][key]["default"] for key in item["keys"]}
                   for item in configuration["items"]}
        changes["time.night"]["night.start_hour"] = 1
        response = client.post("/api/analysis/sync", files={"file": ("qce.json", raw)}, data={
            "params": json.dumps(changes), "input_settings": json.dumps(configuration["inputSettings"])})
        assert response.status_code == 200, response.text
        snapshot = response.json()
        assert snapshot["params"]["time.night"]["night.start_hour"] == 1
        assert snapshot["params"]["person.twin"]["night.start_hour"] == 0
        assert all(not key.startswith("filters.") for values in snapshot["params"].values() for key in values)
        assert snapshot["provenance"]["inputSettings"] == configuration["inputSettings"]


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
            "privacy": json.dumps({"mode": mode, "hide": ["uin", "nickname"]}),
            "input_settings": json.dumps({"filters": {"exclude_uins": ["10003"]}})})
        assert first_response.status_code == 200, first_response.text
        first = first_response.json()
        first_id = first["analysisId"]
        assert first == analysis_store.read(root / "analyses", first_id)
        assert first["addressing"] == "alias"
        assert first["provenance"]["inputSettingsRedacted"]
        assert all(row["pid"].startswith("群友") for row in first["roster"])
        assert len(first["roster"]) == 6  # Seven original participants, one excluded.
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
        filtered_id = filtered.json()["analysisId"]
        again = client.post(f"/api/analysis/{filtered_id}/reanalyze", json={"changes": {}})
        assert again.status_code == 200, again.text
        assert again.json()["roster"] == filtered.json()["roster"]
        assert again.json()["group"] == filtered.json()["group"]
        assert client.get(f"/api/analysis/{first_id}").json() == first
        html = client.get(f"/api/analysis/{first_id}/html")
        assert html.status_code == 200
        assert '"key":"10003"' not in html.text
        # A copied shareable artifact cannot silently replace the omitted
        # private settings with defaults and pretend its facts are equivalent.
        app.state.db.delete_analysis_config(first_id)
        missing = client.post(f"/api/analysis/{first_id}/reanalyze", json={"changes": {}})
        assert missing.status_code == 424
        assert client.get(f"/api/analysis/{first_id}/blocks").status_code == 200


def test_exports_are_tracked_and_privacy_is_part_of_their_identity(tmp_path):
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
        confirm_text_review(client, analysis_id)
        for privacy in ("private", "public", "public"):
            response = client.post(f"/api/analysis/{analysis_id}/exports", json={"privacy": {"mode": privacy}})
            assert response.status_code == 200, response.text
            record = response.json()
            data = Path(record["path"]).read_bytes()
            assert record["contentHash"] == "sha256:" + hashlib.sha256(data).hexdigest()
            assert len(data) == record["bytes"]
            if privacy == "public":
                assert "不要公开的群名" not in site_scripts(record["path"])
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


def test_editor_preview_finalize_and_exports_do_not_write_derived_facts(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    root = tmp_path / "data"
    with TestClient(create_app(str(root))) as client:
        snapshot = client.post("/api/analysis/sync", files={"file": ("qce.json", raw)}).json()
        analysis_id = snapshot["analysisId"]
        original = (root / "analyses" / (analysis_id + ".json")).read_bytes()
        plan = {"theme": "standard", "mode": "custom", "items": [
            {"id": "count", "module": "msg-count", "source": "msg.count::main",
             "data": {"limit": 1}}]}
        saved = client.put(f"/api/plans/{analysis_id}", json={"plan": plan})
        assert saved.status_code == 200, saved.text
        assert saved.json()["plan"]["items"][0]["source"] == plan["items"][0]["source"]
        layout = client.post(f"/api/analysis/{analysis_id}/scene", json={})
        assert layout.status_code == 200, layout.text
        instance = layout.json()["scenes"][0]["modules"][0]
        assert instance["prim"] == "rank"
        assert instance["outline"]["count"] == 1
        confirm_text_review(client, analysis_id)
        response = client.post(f"/api/analysis/{analysis_id}/exports", json={})
        assert response.status_code == 200, response.text
        html = client.get(f"/api/analysis/{analysis_id}/html")
        assert html.status_code == 200 and "__REPORT_LAYOUT__" in html.text
        embedded_layout = json.loads(re.search(r"window\.__REPORT_LAYOUT__ = (.*?);\n", html.text).group(1))
        assert len(embedded_layout["scenes"]) == 1
        assert len(embedded_layout["scenes"][0]["modules"][0]["payload"]["rows"]) == 1
        exports = client.get(f"/api/analysis/{analysis_id}/exports").json()["exports"]
        assert len(exports) == 1
        assert all(row["exists"] and row["format"] == "site" for row in exports)
        assert all(row["contentHash"] == "sha256:" + hashlib.sha256(Path(row["path"]).read_bytes()).hexdigest()
                   for row in exports)
        png = client.post(f"/api/analysis/{analysis_id}/exports/png", content=b"\x89PNG\r\n\x1a\nfixture",
                          headers={"Content-Type": "image/png"})
        assert png.status_code == 200, png.text
        assert png.json()["format"] == "png" and png.json()["origin"] == "client"
        assert len(client.get(f"/api/analysis/{analysis_id}/exports").json()["exports"]) == 2
        assert (root / "analyses" / (analysis_id + ".json")).read_bytes() == original
        assert not list((root / "reports").glob("*.json"))
        assert not list((root / "candidates").rglob("*.json"))
        assert not list((root / "persons").rglob("*.json"))


@pytest.mark.parametrize("mode", ["private", "share", "public"])
def test_avatar_resources_follow_privacy_reanalysis_export_and_retention(tmp_path, mode, monkeypatch):
    from PIL import Image
    monkeypatch.setattr("urllib.request.urlopen", lambda *args, **kwargs: pytest.fail("Analysis must never download remote avatars"))
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    image = io.BytesIO()
    Image.new("RGB", (32, 24), "red").save(image, format="PNG")
    archive = io.BytesIO()
    # A reference run supplies the real fixture identities without assuming their layout.
    root = tmp_path / "data"
    with TestClient(create_app(str(root))) as client:
        baseline = client.post("/api/analysis/sync", files={"file": ("qce.json", raw)}).json()
        with zipfile.ZipFile(archive, "w") as bundle:
            for row in baseline["roster"]:
                bundle.writestr("private_name_" + row["address"] + ".png", image.getvalue())
        response = client.post("/api/analysis/sync", files={"file": ("qce.json", raw), "avatars": ("avatars.zip", archive.getvalue())},
                               data={"avatar_source": "zip", "privacy": json.dumps({"mode": mode})})
        assert response.status_code == 200, response.text
        snapshot = response.json()
        analysis_id = snapshot["analysisId"]
        resources = {row.get("avatarRef") for row in snapshot["roster"]} - {None}
        html = client.get(f"/api/analysis/{analysis_id}/html")
        assert html.status_code == 200
        if mode == "public":
            assert not resources and "data:image/webp;base64," not in html.text
            assert not (root / "assets" / analysis_id).exists()
        else:
            assert len(resources) == 1  # identical image bytes deduplicate
            resource = next(iter(resources))
            asset = client.get(f"/api/analysis/{analysis_id}/assets/{resource}")
            assert asset.status_code == 200 and asset.content[:4] == b"RIFF"
            assert "data:image/webp;base64," in html.text
            assert client.get(f"/api/analysis/{analysis_id}/assets/{resource}").content == asset.content
        assert client.get(f"/api/avatar/{analysis_id}/123456789").status_code == 404
        child = client.post(f"/api/analysis/{analysis_id}/reanalyze", json={"changes": {"time.night": {"night.start_hour": 1}}})
        assert child.status_code == 200, child.text
        assert [row.get("avatarRef") for row in child.json()["roster"]] == [row.get("avatarRef") for row in snapshot["roster"]]
        child_id = child.json()["analysisId"]
        assert client.delete(f"/api/analysis/{analysis_id}").json()["inputRetained"]
        if resources:
            assert client.get(f"/api/analysis/{child_id}/assets/{next(iter(resources))}").status_code == 200
        confirm_text_review(client, child_id)
        exported = client.post(f"/api/analysis/{child_id}/exports", json={"privacy": {"mode": "public"}})
        assert exported.status_code == 200, exported.text
        assert "data:image/webp;base64," not in site_scripts(exported.json()["path"])
        assert client.delete(f"/api/analysis/{child_id}").json()["inputRetained"] is False
        assert not (root / "assets" / analysis_id).exists()
        assert not (root / "uploads" / (analysis_id + "-avatars.zip")).exists()


def _wait_job(client, analysis_id):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        response = client.get(f"/api/analysis/{analysis_id}/status")
        assert response.status_code == 200, response.text
        if response.json()["done"]:
            return response.json()
        time.sleep(.02)
    raise AssertionError("Analysis job did not finish")


def test_background_upload_progress_history_and_restart(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    root = tmp_path / "data"
    with TestClient(create_app(str(root))) as client:
        response = client.post("/api/analysis", files={"file": ("qce.json", raw)}, data={"privacy": '{"mode":"share"}'})
        assert response.status_code == 200, response.text
        analysis_id = response.json()["analysisId"]
        state = _wait_job(client, analysis_id)
        assert state["stage"] == "done" and state["progress"] == 1
        snapshot = client.get(f"/api/analysis/{analysis_id}").json()
        assert all(result["status"] == "ok" for result in snapshot["results"].values())
        assert list((root / "analyses").glob("*.json")) == [root / "analyses" / (analysis_id + ".json")]
        assert not list((root / "reports").glob("*.json"))
        assert not list((root / "candidates").rglob("*.json"))
        history = client.get("/api/analysis").json()["analyses"]
        assert len(history) == 1 and history[0]["analysisId"] == analysis_id and history[0]["exists"]
        stream = client.get(f"/api/analysis/{analysis_id}/events")
        assert stream.status_code == 200 and stream.text.count("event: done\n") == 1
        assert "event: progress" in stream.text and "traceback" not in stream.text
        assert client.post(f"/api/analysis/{analysis_id}/cancel").json()["done"]
        # Existing readers project the same facts in memory. No sidecars are
        assert client.get(f"/api/report/{analysis_id}").status_code == 404
        assert client.get(f"/api/candidates/{analysis_id}").status_code == 404
        assert not list((root / "reports").glob("*.json"))
        assert not list((root / "candidates").rglob("*.json"))
    with TestClient(create_app(str(root))) as restarted:
        assert restarted.get(f"/api/analysis/{analysis_id}/status").json()["done"]
        assert "event: done" in restarted.get(f"/api/analysis/{analysis_id}/events").text


def test_cancelling_job_publishes_no_partial_snapshot(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    entered, release = threading.Event(), threading.Event()
    original = AnalysisSession.run
    def held_run(self, *args, **kwargs):
        entered.set()
        assert release.wait(10)
        return original(self, *args, **kwargs)
    monkeypatch.setattr(AnalysisSession, "run", held_run)
    root = tmp_path / "data"
    with TestClient(create_app(str(root))) as client:
        response = client.post("/api/analysis", files={"file": ("qce.json", raw)})
        assert response.status_code == 200
        analysis_id = response.json()["analysisId"]
        try:
            assert entered.wait(5)
            assert client.post(f"/api/analysis/{analysis_id}/cancel").json()["cancelling"]
        finally:
            release.set()
        state = _wait_job(client, analysis_id)
        assert state["cancelled"] and state["stage"] == "cancelled"
        assert not list((root / "analyses").glob("*.json"))
        stream = client.get(f"/api/analysis/{analysis_id}/events")
        assert "event: cancelled" in stream.text and '"done": true' in stream.text


def test_background_parse_errors_expose_no_input_details(tmp_path):
    with TestClient(create_app(str(tmp_path / "data"))) as client:
        response = client.post("/api/analysis", files={"file": ("secret-name.json", b'raw-secret-input')})
        assert response.status_code == 200
        analysis_id = response.json()["analysisId"]
        state = _wait_job(client, analysis_id)
        assert state["stage"] == "error" and state["error"]
        stream = client.get(f"/api/analysis/{analysis_id}/events").text
        assert "raw-secret-input" not in stream and "secret-name" not in stream and "traceback" not in stream
        assert client.get(f"/api/analysis/{analysis_id}").status_code == 404


def test_deletion_preserves_shared_input_until_the_last_snapshot_is_removed(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    root = tmp_path / "data"
    app = create_app(str(root))
    with TestClient(app) as client:
        first = client.post("/api/analysis/sync", files={"file": ("qce.json", raw)}, data={
            "privacy": '{"mode":"share"}', "input_settings": '{"filters":{"exclude_uins":["10001"]}}'}).json()
        first_id = first["analysisId"]
        second = client.post(f"/api/analysis/{first_id}/reanalyze", json={"changes": {}}).json()
        second_id = second["analysisId"]
        confirm_text_review(client, first_id)
        exported = client.post(f"/api/analysis/{first_id}/exports", json={}).json()
        original_input = root / "uploads" / (first_id + ".json")
        assert app.state.db.analysis_input_references(first_id) == 2
        removed = client.delete(f"/api/analysis/{first_id}")
        assert removed.status_code == 200, removed.text
        assert removed.json()["inputRetained"] and original_input.is_file()
        assert not Path(exported["path"]).exists()
        assert app.state.db.get_analysis_config(first_id) is None
        assert not app.state.db.list_analysis_exports(first_id)
        third = client.post(f"/api/analysis/{second_id}/reanalyze", json={"changes": {}})
        assert third.status_code == 200, third.text
        third_id = third.json()["analysisId"]
        assert client.delete(f"/api/analysis/{second_id}").json()["inputRetained"]
        last = client.delete(f"/api/analysis/{third_id}")
        assert last.status_code == 200 and not last.json()["inputRetained"]
        assert not original_input.exists()
        assert client.get("/api/analysis").json()["analyses"] == []


def test_deleting_parent_during_reanalysis_keeps_the_input_lease(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    root = tmp_path / "data"
    with TestClient(create_app(str(root))) as client:
        first_id = client.post("/api/analysis/sync", files={"file": ("qce.json", raw)}).json()["analysisId"]
        entered, release = threading.Event(), threading.Event()
        original = AnalysisSession.run
        def held(self, *args, **kwargs):
            entered.set()
            assert release.wait(10)
            return original(self, *args, **kwargs)
        monkeypatch.setattr(AnalysisSession, "run", held)
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(client.post, f"/api/analysis/{first_id}/reanalyze", json={"changes": {}})
            try:
                assert entered.wait(5)
                deleted = client.delete(f"/api/analysis/{first_id}")
                assert deleted.status_code == 200 and deleted.json()["inputRetained"]
                assert (root / "uploads" / (first_id + ".json")).is_file()
            finally:
                release.set()
            second = future.result(timeout=10)
            assert second.status_code == 200, second.text
        assert client.delete(f'/api/analysis/{second.json()["analysisId"]}').json()["removed"]
        assert not list((root / "uploads").glob("*.json"))


def test_member_addressing_uses_one_personal_contract_and_local_dictionary_seeds_new_analysis(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    with TestClient(create_app(str(tmp_path / "data"))) as client:
        first = client.post("/api/analysis/sync", files={"file": ("qce.json", raw)}).json()
        analysis_id = first["analysisId"]
        member = first["roster"][0]
        for mode in ("uin", "key", "hmac"):
            assert client.post("/api/settings/member-addressing", json={"addressing": mode}).status_code == 200
            listing = client.get(f"/api/analysis/{analysis_id}/members").json()
            assert listing["addressing"] == mode
            assert len(listing["members"]) == len(first["roster"])
            target = next(row for row in listing["members"] if row["name"] == member["name"])
            card = client.get(f'/api/analysis/{analysis_id}/members/{target["address"]}')
            assert card.status_code == 200, card.text
            view = card.json()
            assert view["person"]["pid"] == target["pid"] and len(view["items"]) == len(PERSON_OUTPUTS)
            assert view["cells"]["msg.count"]["main"]["v"] == member["messages"]
            lookup = client.post(f"/api/analysis/{analysis_id}/members/lookup", json={"uin": member["address"]})
            assert lookup.status_code == (400 if mode == "key" else 200)
            if mode == "hmac":
                assert view["cells"]["person.avatar"]["main"]["state"] == "not_applicable"
                assert lookup.json()["person"]["pid"] == target["pid"]
        word = "测试词典专用短语"
        assert client.post(f"/api/analysis/{analysis_id}/words/merge", json={"word": word}).status_code == 200
        second = client.post("/api/analysis/sync", files={"file": ("qce.json", raw)}).json()
        assert word in second["params"]["word.cloud"]["analyze.extra_words"]
        assert client.get(f"/api/analysis/{analysis_id}").json() == first
        child = client.post(f"/api/analysis/{analysis_id}/reanalyze", json={"changes": {}}).json()
        assert child["params"]["word.cloud"] == first["params"]["word.cloud"]
