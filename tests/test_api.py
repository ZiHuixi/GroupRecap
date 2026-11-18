"""Local application endpoints and absence of retired resource routes."""
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from app.server import create_app
from app.infra import lifecycle
from app.declare.registry import ITEMS_BY_ID

@pytest.fixture
def api(tmp_path):
    src = tmp_path / "source"
    src.mkdir()
    with TestClient(create_app(str(tmp_path / "data"))) as client:
        yield SimpleNamespace(client=client, src=src)

def test_directory_and_settings_use_declared_catalog(api):
    catalog = api.client.get("/api/blocks").json()
    assert len(catalog["items"]) == len(ITEMS_BY_ID)
    assert all(row["outputs"] for row in catalog["items"])
    params = api.client.get("/api/params").json()
    assert params["groups"] and params["defaults"]
    assert "analyze.with_candidates" not in params["defaults"]
    assert "analyze.top_n" not in params["defaults"]
    assert "layers" not in params
    assert api.client.post("/api/params/defaults", json={"values":{"night.start_hour":1}}).status_code == 200
    assert api.client.get("/api/params").json()["values"]["night.start_hour"] == 1
    assert api.client.post("/api/params/defaults", json={"values":{"made.up":1}}).status_code == 400
    assert api.client.post("/api/params/defaults", json={"clear":True}).json()["values"] == {}

def test_old_routes_and_stores_are_absent(api):
    for path in ("/api/reports", "/api/report/one", "/api/candidates/one", "/api/plan/one"):
        assert api.client.get(path).status_code == 404
    assert api.client.post("/api/report").status_code == 404
    assert api.client.post("/api/reanalyze/one", json={}).status_code == 404
    paths = api.client.app.state.paths
    assert not (paths.root / "reports").exists()
    assert not (paths.root / "candidates").exists()

def test_local_shutdown_origin_and_heartbeat(api):
    assert api.client.get("/api/alive").json()["ok"]
    lifecycle.reset()
    assert api.client.post("/api/shutdown", headers={"Origin":"https://example.com"}).status_code == 403
    assert not lifecycle.shutdown_requested()
    assert api.client.get("/api/health").json()["analyses"] == 0

def test_reveal_rejects_paths_outside_export_directory(api):
    assert api.client.post("/api/export/reveal",json={"path":str(api.src)}).status_code == 403


def test_execution_settings_are_local_validated_and_separate_from_report_parameters(api):
    endpoint = '/api/settings/analysis-execution'
    before = api.client.get('/api/params').json()
    assert api.client.get(endpoint).json() == dict(maxWorkers=2,maxMemoryGiB=3,memoryLimitBytes=3*1024**3)
    assert api.client.put(endpoint,json={'maxWorkers':4}).json()['maxWorkers'] == 4
    assert api.client.get(endpoint).json()['maxWorkers'] == 4
    assert api.client.app.state.db.get_setting('analysis_execution') == {'maxWorkers':4,'maxMemoryGiB':3}
    assert api.client.put(endpoint,json={'maxWorkers':8}).json()['maxWorkers'] == 8
    for invalid in ({'maxWorkers':True},{'maxWorkers':3},{'maxWorkers':16},{'memoryLimitBytes':100}):
        assert api.client.put(endpoint,json=invalid).status_code == 400
    assert api.client.get(endpoint).json()['maxWorkers'] == 8
    assert api.client.put(endpoint,json={'maxWorkers':8,'maxMemoryGiB':4}).json() == dict(
        maxWorkers=8,maxMemoryGiB=4,memoryLimitBytes=4*1024**3)
    assert api.client.get(endpoint).json()['maxMemoryGiB'] == 4
    for invalid in ({'maxMemoryGiB':True},{'maxMemoryGiB':2},{'maxMemoryGiB':8}):
        assert api.client.put(endpoint,json=invalid).status_code == 400
    assert api.client.get(endpoint).json()['maxMemoryGiB'] == 4
    assert api.client.get('/api/params').json() == before
