"""Application update checks and local template version metadata."""

import httpx
import pytest
from fastapi.testclient import TestClient

import json
from pathlib import Path

from app import __version__
from app.compose.manifest import LayoutError, normalize_manifest
from app.infra import updates
from app.server import create_app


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

    def check():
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
