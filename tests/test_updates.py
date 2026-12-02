"""Application update checks and local template version metadata."""

import httpx
import pytest
from fastapi.testclient import TestClient

import json
from pathlib import Path
from threading import Event
from time import time

from app import __version__
from app.compose.manifest import LayoutError, normalize_manifest
from app.infra import updates
from app.server import create_app
from tools.release_index import write_release_index


def release(tag, *, prerelease=False, draft=False):
    return {"tag_name": tag, "prerelease": prerelease, "draft": draft}


def test_prerelease_check_compares_numeric_versions_across_pages():
    def respond(request):
        assert request.url.host == "api.github.com"
        assert request.url.path == "/repos/ZiHuixi/GroupRecap/releases"
        assert "Authorization" not in request.headers
        if request.url.params["page"] == "1":
            return httpx.Response(200, json=[
                release("v1.0.0-rc.2", prerelease=True),
                release("v1.0.0-beta.20", prerelease=True),
                release("v9.0.0", draft=True),
                release("bad/tag"),
            ], headers={"Link": '<https://example.invalid/page2>; rel="next"'})
        assert request.url.params["page"] == "2"
        return httpx.Response(200, json=[release("v1.0.0-rc.10", prerelease=True)])

    result = updates.check_for_update("1.0.0-rc.1", transport=httpx.MockTransport(respond))
    assert result == {"available": True, "latest": {
        "version": "1.0.0-rc.10",
        "url": "https://github.com/ZiHuixi/GroupRecap/releases/tag/v1.0.0-rc.10",
        "prerelease": True,
    }}


@pytest.mark.parametrize(("installed", "expected", "available"), [
    ("1.0.0-rc.1", "1.0.0", True),
    ("1.0.0", "1.0.0", False),
    ("1.1.0", "1.0.0", False),
])
def test_stable_release_supersedes_its_rc_and_stable_channel_skips_new_previews(installed, expected, available):
    preview = release("v1.0.0-rc.11", prerelease=True) if installed.endswith("rc.1") else release("v2.0.0-rc.1")
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json=[preview, release("v1.0.0")]))
    result = updates.check_for_update(installed, transport=transport)
    assert result["available"] == available
    assert result["latest"]["version"] == expected


def test_empty_releases_and_rate_limits_report_distinct_results():
    empty = httpx.MockTransport(lambda _: httpx.Response(200, json=[]))
    blocked = httpx.MockTransport(lambda _: httpx.Response(403, json={"message": "rate limit"}))
    assert updates.check_for_update(transport=empty) == {"available": False, "latest": None}
    with pytest.raises(updates.UpdateCheckError, match="GitHub"):
        updates.check_for_update(transport=blocked)


def test_version_settings_uses_local_manifests_and_only_checks_on_request(tmp_path, monkeypatch):
    calls = []

    def check(_current):
        calls.append(True)
        raise updates.UpdateCheckError("离线")

    monkeypatch.setattr(updates, "check_for_update", check)
    with TestClient(create_app(str(tmp_path / "data"))) as client:
        info = client.get("/api/settings/version").json()
        assert info["version"] == __version__
        assert info["releasesPage"] == updates.RELEASES_PAGE
        templates = Path(__file__).resolve().parents[1] / 'templates'
        expected = {name: json.loads((templates / name / 'manifest.json').read_text('utf-8'))['version']
                    for name in ('standard', 'emoji-pop')}
        assert {row['id']: row['version'] for row in info['templates']} == expected
        assert client.get('/api/templates/standard').json()['template']['version'] == expected['standard']
        assert client.post("/api/settings/check-update", headers={"Origin": "https://example.invalid"}).status_code == 403
        assert calls == []
        response = client.post("/api/settings/check-update")
        assert response.status_code == 502 and response.json()["detail"] == "离线"
        assert calls == [True]


def test_theme_version_is_required_and_must_be_valid():
    manifest = {"id": "old", "modules": {}}
    with pytest.raises(LayoutError, match="version"):
        normalize_manifest(manifest)
    assert normalize_manifest({**manifest, "version": "1.0.0-beta.1"})["version"] == "1.0.0-beta.1"
    with pytest.raises(LayoutError, match="version"):
        normalize_manifest({**manifest, "version": "1.0"})


def test_report_api_requires_a_local_origin(tmp_path):
    with TestClient(create_app(str(tmp_path))) as client:
        assert client.get('/api/health', headers={'Origin':'https://example.invalid'}).status_code == 403
        assert client.get('/api/health', headers={'Host':'example.invalid'}).status_code == 403
        assert client.get('/api/health').status_code == 200


def test_release_index_is_loaded_only_from_the_selected_release(tmp_path):
    tag = "v2.0.0"
    templates = Path(__file__).resolve().parents[1] / "templates"
    index = write_release_index(templates, tmp_path, "2.0.0")
    expected = {name: json.loads((templates / name / "manifest.json").read_text("utf-8"))["version"]
                for name in ("standard", "emoji-pop")}
    assert json.loads(index.read_bytes()) == {"schema": 1, "appVersion": "2.0.0", "templates": expected}
    calls = []

    def respond(request):
        calls.append(request.url.path)
        if request.url.host == "api.github.com":
            return httpx.Response(200, json=[
                release(tag) | {"assets": [{"name": index.name, "browser_download_url": "https://example.invalid"}]},
                release("v1.1.0") | {"assets": [{"name": index.name}]},
            ])
        assert request.url.host == "github.com"
        return httpx.Response(200, content=index.read_bytes())

    result = updates.check_for_update("1.0.0", transport=httpx.MockTransport(respond))
    assert result["templateVersions"] == expected
    assert result["available"] is True
    assert calls == ["/repos/ZiHuixi/GroupRecap/releases", f"/ZiHuixi/GroupRecap/releases/download/{tag}/{index.name}"]


@pytest.mark.parametrize("index", [
    {"schema": 2, "appVersion": "2.0.0", "templates": {}},
    {"schema": 1, "appVersion": "3.0.0", "templates": {}},
    {"schema": 1, "appVersion": "2.0.0", "templates": {"../standard": "1.0.1"}},
    {"schema": 1, "appVersion": "2.0.0", "templates": {"standard": "2026"}},
])
def test_invalid_release_index_is_rejected(index):
    row = release("v2.0.0") | {"assets": [{"name": updates.RELEASE_INDEX_NAME}]}
    transport = httpx.MockTransport(lambda request: httpx.Response(
        200, json=[row] if request.url.host == "api.github.com" else index))
    with pytest.raises(updates.UpdateCheckError, match="版本清单"):
        updates.check_for_update("1.0.0", transport=transport)


def test_update_status_is_shared_across_restarts_and_offline_checks(tmp_path, monkeypatch):
    events = []
    started = Event()
    finish = Event()
    current_tag = "v" + __version__
    latest = {"version": __version__, "url": f"{updates.RELEASES_PAGE}/tag/{current_tag}", "prerelease": True}

    def check(_current):
        events.append("check")
        started.set()
        assert finish.wait(3)
        return {"available": False, "latest": latest,
                "templateVersions": {"standard": "2.0.0", "emoji-pop": "1.0.0", "other": "2.0.0"}}

    monkeypatch.setattr(updates, "check_for_update", check)
    app = create_app(str(tmp_path), auto_check_updates=True)
    status = app.state.update_status
    monkeypatch.setattr(status, "schedule", lambda schedule=status.schedule: schedule(delay=0))
    with TestClient(app) as client:
        assert started.wait(3)
        try:
            assert client.get("/api/settings/update-status").json()["checking"] is True
            assert client.get("/api/templates").is_success
            assert events == ["check"]
        finally:
            finish.set()
        status._timer.join(3)
        found = client.get("/api/settings/update-status").json()
        assert found["available"] is False
        assert found["templates"] == {"standard": {"version": "2.0.0", "url": latest["url"]}}
        assert found["checkedAt"] > time() - 30

    restarted = create_app(str(tmp_path), auto_check_updates=True)
    with TestClient(restarted) as client:
        assert client.get("/api/settings/update-status").json() == found
        assert restarted.state.update_status._timer is None
        assert events == ["check"]

        def offline(_current):
            events.append("offline")
            raise updates.UpdateCheckError("离线")

        monkeypatch.setattr(updates, "check_for_update", offline)
        response = client.post("/api/settings/check-update")
        assert response.status_code == 502
        cached = client.get("/api/settings/update-status").json()
        assert cached["templates"] == found["templates"]
        assert cached["checkedAt"] == found["checkedAt"]
        assert cached["attemptedAt"] >= found["attemptedAt"]
        assert cached["error"] == "离线"
        assert events == ["check", "offline"]
