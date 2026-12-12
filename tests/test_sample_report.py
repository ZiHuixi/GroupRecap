"""The shipped example must work offline, without creating a user's report."""
import io
import json
from zipfile import ZipFile

from fastapi.testclient import TestClient

from app.declare.registry import ITEMS_BY_ID
from app.deliver import html, raster_avatars
from app.deliver.sample import sample_media
from app.server import create_app
from app.view.availability import has_payload
from app.view.blocks import blocks
from app.view.personal import personal
from tools import build


def test_sample_has_visible_outputs_and_preserves_silent_member():
    folder = html.template_root() / "_toolkit/dataset"
    snapshot = json.loads((folder / "analysis.json").read_text(encoding="utf-8"))
    result = blocks(snapshot, output="*")
    for name, state in snapshot["results"].items():
        if state["status"] == "skipped":
            assert state["reasonCode"] == "unsupported_capability"
            continue
        for output, decl in ITEMS_BY_ID[name].outputs.items():
            if decl.enabledWhen and not snapshot["params"][name][decl.enabledWhen]:
                assert state["outputStates"][output]["reasonCode"] == "disabled_by_parameter"
                assert output not in result["blocks"][name]
                continue
            assert has_payload(result["blocks"][name][output], decl.prim), (name, output)
    silent = next(row for row in snapshot["roster"] if not row["messages"])
    assert personal(snapshot, silent["pid"])["shape"] == {}
    media = sample_media(html.template_root(), snapshot)
    assert media["images"] and media["personal"]
    assert set(snapshot["measures"]["pack.top"]["main"]["rows"]) <= media["images"].keys()


def test_packaged_sample_is_self_contained_and_does_not_create_reports(tmp_path, monkeypatch):
    monkeypatch.setattr(build, "DIST", tmp_path / "dist")
    build.copy_templates()
    root = build.DIST / build.NAME / "templates"
    assert not (root / "_toolkit").exists()
    assert {p.name for p in (root / "_sample").iterdir()} == {"analysis.json", "avatars.zip"}
    from app.infra import paths
    monkeypatch.setattr(paths, "program_dir", lambda: root.parent)

    def no_remote(*args, **kwargs):
        raise AssertionError("The sample must not download avatars")

    monkeypatch.setattr(raster_avatars, "_fetch_thumbnail", no_remote)
    data = tmp_path / "empty"
    with TestClient(create_app(str(data))) as client:
        page = client.get("/api/sample/report")
        assert page.status_code == 200 and "今晚谁带球" in page.text
        assert "示例群" in page.text and "window.__REPORT_DATA__" in page.text
        response = client.get("/api/sample/report?download=true")
        assert response.status_code == 200 and "attachment" in response.headers["content-disposition"]
        with ZipFile(io.BytesIO(response.content)) as archive:
            assert {"index.html", "report-001.js"} <= set(archive.namelist())
            assert all(not name.endswith((".json", ".sqlite3")) for name in archive.namelist())
            assert any(b"Microsoft Corporation" in archive.read(name)
                       for name in archive.namelist() if name.endswith(".txt"))
        assert client.get("/api/analysis").json()["analyses"] == []
    assert not list((data / "analyses").glob("*.json"))
    assert not list((data / "exports").glob("*.zip"))
