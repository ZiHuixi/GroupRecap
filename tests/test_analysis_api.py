"""End-to-end native snapshot and isolated reanalysis contract."""
from copy import deepcopy
import json
import hashlib
import re
import sqlite3
from contextlib import closing
import time
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import __version__
from app.infra import analysis_store
from app.server import create_app
from app.measure.analysis import AnalysisSession
from app.declare.registry import ITEMS_BY_ID
from tests.fixture_messages import analyze_fixture
from tests._helpers import site_scripts, leaderboard_fixture, write_export, confirm_text_review


def test_settings_reads_skip_measurements_and_local_evidence():
    from app.api.analysis import _operational_settings

    class Unreadable:
        def __deepcopy__(self, memo):
            raise AssertionError("Settings queries must not copy the report")

    snapshot = {
        "provenance": {"localEvidence": True, "inputSettings": {"filters": {}}},
        "params": {"time.night": {"night.start_hour": 0}},
        "measures": Unreadable(),
    }
    settings = _operational_settings(None, snapshot)
    assert set(settings) == {"provenance", "params"}
    settings["provenance"]["inputSettings"]["filters"]["drop_bots"] = True
    settings["params"]["time.night"]["night.start_hour"] = 1
    assert snapshot["provenance"]["inputSettings"]["filters"] == {}
    assert snapshot["params"]["time.night"]["night.start_hour"] == 0


def test_capture_reanalysis_and_read_views(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    root = tmp_path / "data"
    with TestClient(create_app(str(root))) as client:
        response = analyze_fixture(client, raw)
        assert response.status_code == 200, response.text
        first = response.json()
        first_id = first["analysisId"]
        assert "version" not in first
        assert len(first["results"]) == len(ITEMS_BY_ID)
        assert all(
            value["status"] == "ok" or (value["status"] == "skipped" and value.get("reasonCode") == "unsupported_capability")
            for value in first["results"].values()
        )
        report_file = root / "analyses" / (first_id + ".json")
        storage_url = f"/api/analysis/{first_id}/storage"
        storage = {row['key']: row for row in client.get(storage_url).json()['rows']}
        assert storage['result']['bytes'] == report_file.stat().st_size
        assert not storage['result']['shared']
        assert storage['messages']['bytes'] > 0 and storage['messages']['shared']
        assert storage['derived']['bytes'] > 0 and storage['derived']['shared']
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
        indexed = client.get("/api/analysis?limit=1").json()["analyses"]
        assert [row["analysisId"] for row in indexed] == [second["analysisId"]]
        view = client.get(f"/api/analysis/{first_id}/blocks", params={"items": "msg.count,meme.hot", "output": "*", "top": 200})
        assert view.status_code == 200
        assert "main" in view.json()["blocks"]["msg.count"]
        assert "personal" in view.json()["blocks"]["meme.hot"]
        pid = first["roster"][0]["pid"]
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
        html = client.post(f"/api/analysis/{first_id}/html", json={})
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
        assert client.get(f'/api/analysis/{scoped["analysisId"]}/preview-reader/{pid}').status_code == 404
        assert client.get(f"/api/analysis/{first_id}").json() == before
        assert pid not in scoped["measures"]["msg.count"]["main"]["rows"]
        assert scoped["params"] == first["params"]


def test_invalid_parameter_change_does_not_publish_snapshot(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    root = tmp_path / "data"
    with TestClient(create_app(str(root))) as client:
        response = analyze_fixture(client, raw,
                               data={"params": json.dumps({"time.night": {"top": 200}})})
        assert response.status_code == 400
        assert not list((root / "analyses").glob("*.json"))


def test_analysis_configuration_catalog_seeds_each_item_independently(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    with TestClient(create_app(str(tmp_path / "data"))) as client:
        configuration = client.get("/api/analysis/catalog").json()
        changes = {item["id"]: {key: configuration["params"][key]["default"] for key in item["keys"]}
                   for item in configuration["items"]}
        changes["time.night"]["night.start_hour"] = 1
        response = analyze_fixture(client, raw, data={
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
        first_response = analyze_fixture(client, raw, data={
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
        comparison = client.get(f"/api/analysis/{filtered_id}/text-review/word-changes")
        assert comparison.status_code == 200, comparison.text
        assert '成员范围' in comparison.json()['scope']
        assert 'exclude_uins' not in comparison.text
        again = client.post(f"/api/analysis/{filtered_id}/reanalyze", json={"changes": {}})
        assert again.status_code == 200, again.text
        assert again.json()["roster"] == filtered.json()["roster"]
        assert again.json()["group"] == filtered.json()["group"]
        assert client.get(f"/api/analysis/{first_id}").json() == first
        html = client.post(f"/api/analysis/{first_id}/html", json={})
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
        response = analyze_fixture(client, raw)
        assert response.status_code == 200, response.text
        snapshot = response.json()
        analysis_id = snapshot["analysisId"]
        exports = []
        confirm_text_review(client, analysis_id)
        assert client.get(f"/api/analysis/{analysis_id}/editor").json()["privacy"]["hide"] == []
        for privacy in ("private", "public", "public"):
            response = client.post(f"/api/analysis/{analysis_id}/exports", json={"privacy": {"mode": privacy}})
            assert response.status_code == 200, response.text
            record = response.json()
            data = Path(record["path"]).read_bytes()
            assert record["contentHash"] == "sha256:" + hashlib.sha256(data).hexdigest()
            assert len(data) == record["bytes"]
            assert ("公开传播" if privacy == "public" else "群内分享") in record["name"]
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
        snapshot = analyze_fixture(client, raw).json()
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
        html = client.post(f"/api/analysis/{analysis_id}/html", json={})
        assert html.status_code == 200 and "__REPORT_LAYOUT__" in html.text
        embedded_layout = json.loads(re.search(r"window\.__REPORT_LAYOUT__ = (.*?);\n", html.text).group(1))
        assert len(embedded_layout["scenes"]) == 1
        assert len(embedded_layout["scenes"][0]["modules"][0]["payload"]["rows"]) == 1
        exports = client.get(f"/api/analysis/{analysis_id}/exports").json()["exports"]
        assert len(exports) == 1
        assert all(row["exists"] and row["format"] == "site" for row in exports)
        assert all(row["contentHash"] == "sha256:" + hashlib.sha256(Path(row["path"]).read_bytes()).hexdigest()
                   for row in exports)
        assert (root / "analyses" / (analysis_id + ".json")).read_bytes() == original
        assert not list((root / "reports").glob("*.json"))
        assert not list((root / "candidates").rglob("*.json"))
        assert not list((root / "persons").rglob("*.json"))


@pytest.mark.parametrize("mode", ["private", "share", "public"])
def test_api_avatars_follow_privacy_reanalysis_and_export(tmp_path, mode, monkeypatch):
    monkeypatch.setattr("urllib.request.urlopen", lambda *args, **kwargs: pytest.fail("Analysis must never download remote avatars"))
    monkeypatch.setattr("app.deliver.raster_avatars._fetch_thumbnail", lambda *args, **kwargs: None)
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    root = tmp_path / "data"
    with TestClient(create_app(str(root))) as client:
        response = analyze_fixture(client, raw,
                               data={"privacy": json.dumps({"mode": mode})})
        assert response.status_code == 200, response.text
        snapshot = response.json()
        analysis_id = snapshot["analysisId"]
        urls = {row.get("avatarUrl") for row in snapshot["roster"]} - {None}
        assert not any("avatarRef" in row for row in snapshot["roster"])
        html = client.post(f"/api/analysis/{analysis_id}/html", json={})
        assert html.status_code == 200
        if mode == "public":
            assert not urls and "q1.qlogo.cn" not in html.text
        else:
            assert urls and all(url.startswith("https://q1.qlogo.cn/") for url in urls)
            assert "q1.qlogo.cn" in html.text
        assert not (root / "assets" / analysis_id).exists()
        child = client.post(f"/api/analysis/{analysis_id}/reanalyze", json={"changes": {"time.night": {"night.start_hour": 1}}})
        assert child.status_code == 200, child.text
        assert {row.get("avatarUrl") for row in child.json()["roster"]} - {None} == urls
        child_id = child.json()["analysisId"]
        db = client.app.state.db
        package = dict(id='delete-fixture', report_id=analysis_id, template='standard')
        db.save_ai_manual(package)
        db.create_ai_job({**package, 'status': 'paused'}, [dict(id=1, status='queued', kind='copy')])
        db.save_review_header(analysis_id, [1], {'fixture': True})
        assert client.delete(f"/api/analysis/{analysis_id}").json()["inputRetained"]
        assert db.get_ai_manual(package['id']) is None
        assert db.get_ai_job(package['id']) is None and not db.ai_units(package['id'])
        assert db.get_review_header(analysis_id, [1]) is None
        evidence, = (root / 'napcat' / 'corpora').glob('*/evidence.sqlite3')
        with closing(sqlite3.connect(evidence)) as conn:
            assert conn.execute('SELECT 1 FROM review_meta WHERE analysis_id=?', (analysis_id,)).fetchone() is None
            assert conn.execute('SELECT 1 FROM review_meta WHERE analysis_id=?', (child_id,)).fetchone()
        review_url = f"/api/analysis/{child_id}/text-review/status"
        assert client.get(review_url).json()["confirmed"] is False
        confirm_text_review(client, child_id)
        assert client.get(review_url).json()["confirmed"] is True
        exported = client.post(f"/api/analysis/{child_id}/exports", json={"privacy": {"mode": "public"}})
        assert exported.status_code == 200, exported.text
        assert "q1.qlogo.cn" not in site_scripts(exported.json()["path"])
        assert client.delete(f"/api/analysis/{child_id}").json()["inputRetained"] is False


def _wait_job(client, analysis_id):
    # This exercises a real analysis worker, not a 15-second performance SLA.
    deadline = time.monotonic() + 60
    state = {}
    while time.monotonic() < deadline:
        response = client.get(f"/api/analysis/{analysis_id}/status")
        assert response.status_code == 200, response.text
        state = response.json()
        if state["done"]:
            return state
        time.sleep(.05)
    raise AssertionError(
        f"Analysis job did not finish in 60 seconds: stage={state.get('stage')}, "
        f"progress={state.get('progress')}"
    )


def test_report_list_only_reads_the_index_and_skips_unpublished_or_unindexed_files(tmp_path, monkeypatch):
    root = tmp_path / "data"
    app = create_app(str(root))
    paths = app.state.paths
    db = app.state.db
    with TestClient(app) as client:
        for day, ident in enumerate(("older", "newer", "pending", "stale", "old-data"), 1):
            if ident != "old-data":
                db.save_analysis_summary({
                    "analysisId": ident, "createdAt": f"2026-11-{day:02d}T00:00:00+08:00",
                    "group": {"name": "合成群", "analyzedMessages": 12},
                    "privacy": {"mode": "private"}, "addressing": "uin",
                    "measures": {"secret-facts": {}},
                })
            if ident not in ("pending", "stale"):
                with (paths.analyses / f"{ident}.json").open("wb") as snapshot:
                    snapshot.truncate(44_000_000)
        (paths.analyses / "stale.json").mkdir()  # not a published file

        open_path = Path.open

        def reject_snapshot_open(path, *args, **kwargs):
            assert path.parent != paths.analyses, f"Opened analysis snapshot from the report list: {path}"
            return open_path(path, *args, **kwargs)

        monkeypatch.setattr(Path, "open", reject_snapshot_open)
        assert client.get("/api/analysis?limit=1").json() == {"analyses": [{
            "analysisId": "newer", "createdAt": "2026-11-02T00:00:00+08:00",
            "group": {"name": "合成群", "analyzedMessages": 12},
            "privacy": {"mode": "private"}, "addressing": "uin",
            "bytes": 44_000_000, "exists": True,
            "provider": "napcat", "providerName": "QQ",
            "compatibility": "compatible",
            "versions": {"appVersion": __version__, "analysisFormat": 1},
        }]}
        assert [row["analysisId"] for row in client.get("/api/analysis").json()["analyses"]] == ["newer", "older"]
        (paths.analyses / "newer.json").unlink()
        assert [row["analysisId"] for row in client.get("/api/analysis?limit=1").json()["analyses"]] == ["older"]
        assert (paths.analyses / "old-data.json").stat().st_size == 44_000_000


def test_background_capture_analysis_progress_history_and_restart(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    root = tmp_path / "data"
    with TestClient(create_app(str(root))) as client:
        response = analyze_fixture(client, raw, wait=False, data={"privacy": '{"mode":"share"}'})
        assert response.status_code == 200, response.text
        analysis_id = response.json()["analysisId"]
        state = _wait_job(client, analysis_id)
        assert state["stage"] == "done" and state["progress"] == 1
        snapshot = client.get(f"/api/analysis/{analysis_id}").json()
        assert all(
            result["status"] == "ok" or (result["status"] == "skipped" and result.get("reasonCode") == "unsupported_capability")
            for result in snapshot["results"].values()
        )
        assert list((root / "analyses").glob("*.json")) == [root / "analyses" / (analysis_id + ".json")]
        assert not list((root / "reports").glob("*.json"))
        assert not list((root / "candidates").rglob("*.json"))
        history = client.get("/api/analysis").json()["analyses"]
        assert len(history) == 1 and history[0]["analysisId"] == analysis_id and history[0]["exists"]
        stream = client.get(f"/api/analysis/{analysis_id}/events")
        assert stream.status_code == 200 and stream.text.count("event: done\n") == 1
        assert "event: progress" in stream.text and "traceback" not in stream.text
        assert "正在准备文字审核材料" in stream.text and "正在保存报告" in stream.text
        events = [json.loads(data) for data in re.findall(r"event: progress\ndata: (.+)", stream.text)]
        positions = [event['progress'] for event in events]
        assert positions == sorted(positions) and positions[-1] < 1
        assert any(event['stage'] == 'measure' and 'remainingRange' in event for event in events)
        for event in (row for row in events if row['stage'] == 'publish'):
            interval = event['remainingRange']
            assert 0 < interval['minSeconds'] <= event['remainingSeconds'] <= interval['maxSeconds']
        assert client.get('/api/analysis/jobs').json() == {'jobs': []}
        assert client.post(f"/api/analysis/{analysis_id}/cancel").json()["done"]
        # Existing readers project the same facts in memory. No sidecars are
        assert client.get(f"/api/report/{analysis_id}").status_code == 404
        assert client.get(f"/api/candidates/{analysis_id}").status_code == 404
        assert not list((root / "reports").glob("*.json"))
        assert not list((root / "candidates").rglob("*.json"))
    with TestClient(create_app(str(root))) as restarted:
        assert restarted.get(f"/api/analysis/{analysis_id}/status").json()["done"]
        assert "event: done" in restarted.get(f"/api/analysis/{analysis_id}/events").text
        assert [row["analysisId"] for row in restarted.get("/api/analysis").json()["analyses"]] == [analysis_id]


def test_cancelling_job_publishes_no_partial_snapshot(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    root = tmp_path / "data"
    app = create_app(str(root))
    with TestClient(app) as client:
        app.state.analysis_supervisor.semaphore.acquire()
        response = analyze_fixture(client, raw, wait=False)
        assert response.status_code == 200
        analysis_id = response.json()["analysisId"]
        try:
            [queued] = client.get('/api/analysis/jobs').json()['jobs']
            assert queued['analysisId'] == analysis_id and queued['source'] == 'archive'
            assert queued['providerId'] == 'napcat'
            assert queued['stage'] == 'queued' and queued['elapsedSeconds'] == 0
            assert client.post(f"/api/analysis/{analysis_id}/cancel").json()["cancelling"]
        finally:
            app.state.analysis_supervisor.semaphore.release()
        state = _wait_job(client, analysis_id)
        assert state["cancelled"] and state["stage"] == "cancelled" and 'diagnostic' not in state
        assert not list((root / "analyses").glob("*.json"))
        stream = client.get(f"/api/analysis/{analysis_id}/events")
        assert "event: cancelled" in stream.text and '"done": true' in stream.text


def test_chat_file_upload_is_unavailable(tmp_path):
    with TestClient(create_app(str(tmp_path / 'data'))) as client:
        for path in ('/api/analysis', '/api/analysis/sync'):
            response = client.post(path, files={'file': ('chat.json', b'{}')})
            assert response.status_code in (404, 405)
        assert client.get('/api/settings/qce').status_code == 404
        assert not client.get('/api/analysis').json()['analyses']


def test_deletion_preserves_shared_input_until_the_last_snapshot_is_removed(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    root = tmp_path / "data"
    app = create_app(str(root))
    with TestClient(app) as client:
        first = analyze_fixture(client, raw, data={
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
        assert removed.json()["inputRetained"] and not original_input.exists()  # Corpus replaced the staging upload.
        assert not Path(exported["path"]).exists()
        assert app.state.db.get_analysis_config(first_id) is None
        assert not app.state.db.list_analysis_exports(first_id)
        assert [row["analysisId"] for row in client.get("/api/analysis").json()["analyses"]] == [second_id]
        third = client.post(f"/api/analysis/{second_id}/reanalyze", json={"changes": {}})
        assert third.status_code == 200, third.text
        third_id = third.json()["analysisId"]
        assert client.delete(f"/api/analysis/{second_id}").json()["inputRetained"]
        last = client.delete(f"/api/analysis/{third_id}")
        assert last.status_code == 200 and not last.json()["inputRetained"]
        assert not original_input.exists()
        assert client.get("/api/analysis").json()["analyses"] == []


def test_deleting_parent_during_reanalysis_is_blocked_until_worker_finishes(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    raw = write_export(source,leaderboard_fixture()).read_bytes()
    app = create_app(str(tmp_path/'data'))
    with TestClient(app) as client:
        parent = analyze_fixture(client, raw).json()['analysisId']
        app.state.analysis_supervisor.semaphore.acquire()
        try:
            response = client.post(f'/api/analysis/{parent}/reanalyze?wait=false',json={'changes':{}})
            assert response.status_code == 200,response.text
            child = response.json()['analysisId']
            assert app.state.db.analysis_input_references(parent) == 2
            assert client.delete(f'/api/analysis/{parent}').status_code == 409
        finally:
            app.state.analysis_supervisor.semaphore.release()
        assert _wait_job(client,child)['stage'] == 'done'
        assert client.delete(f'/api/analysis/{parent}').json()['removed']
        assert client.delete(f'/api/analysis/{child}').json()['removed']


def test_local_dictionary_seeds_new_analysis(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, leaderboard_fixture()).read_bytes()
    with TestClient(create_app(str(tmp_path / "data"))) as client:
        first = analyze_fixture(client, raw).json()
        analysis_id = first["analysisId"]
        word = "测试词典专用短语"
        assert client.post(f"/api/analysis/{analysis_id}/text-review/remember-word", json={"word": word}).status_code == 200
        second = analyze_fixture(client, raw).json()
        assert word in second["params"]["word.cloud"]["analyze.extra_words"]
        assert client.get(f"/api/analysis/{analysis_id}").json() == first
        child = client.post(f"/api/analysis/{analysis_id}/reanalyze", json={"changes": {}}).json()
        assert child["params"]["word.cloud"] == first["params"]["word.cloud"]


def test_incompatible_report_can_recover_without_overwriting_original(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    root = tmp_path / 'data'
    app = create_app(str(root))
    with TestClient(app) as client:
        report = analyze_fixture(client, write_export(source, leaderboard_fixture()).read_bytes()).json()
        ident = report['analysisId']
        plan = {'theme': 'standard', 'mode': 'default'}
        assert client.put(f'/api/plans/{ident}', json={'plan': plan}).status_code == 200
        row = client.get('/api/analysis').json()['analyses'][0]
        assert row['versions']['appVersion'] == __version__
        assert row['versions']['plan']['templateId'] == 'standard'
        assert client.get(f'/api/analysis/{ident}/compatibility').json()['status'] == 'compatible'

        with app.state.db.connect() as conn:
            conn.execute("UPDATE analysis_summaries SET value=json_set(value,'$.versions.analysisFormat',2)")
        assert client.get(f'/api/analysis/{ident}/compatibility').json()['status'] == 'newer'
        assert client.put(f'/api/plans/{ident}', json={'plan': None}).status_code == 409
        with app.state.db.connect() as conn:
            conn.execute("UPDATE analysis_summaries SET value=json_remove(value,'$.versions')")
        report['version'] = 'legacy'
        original = json.dumps(report, ensure_ascii=False)
        path = root / 'analyses' / f'{ident}.json'
        path.write_text(original, encoding='utf-8')
        assert client.get('/api/analysis').json()['analyses'][0]['compatibility'] == 'unchecked'
        assert client.get(f'/api/analysis/{ident}/compatibility').json()['canRecover']
        response = client.post(f'/api/analysis/{ident}/recover')
        assert response.status_code == 200, response.text
        recovered = response.json()['analysisId']
        assert recovered != ident
        assert _wait_job(client, recovered)['stage'] == 'done'
        assert client.get(f'/api/plans/{recovered}').json()['plan']['theme'] == 'standard'
        assert path.read_text(encoding='utf-8') == original
