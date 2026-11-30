"""Local application endpoints and absence of retired resource routes."""
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from app.server import create_app
from app.infra import lifecycle
from app.napcat.locking import Lease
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


def test_storage_size_updates_for_nested_data_files(api):
    endpoint = '/api/settings/storage'
    assert api.client.get(endpoint, headers={'Origin': 'https://example.com'}).status_code == 403
    paths = api.client.app.state.paths
    before = api.client.get(endpoint).json()
    assert before['root'] == str(paths.root)
    nested = paths.cache / 'nested'
    nested.mkdir()
    (nested / 'local.bin').write_bytes(b'x' * 4096)
    (api.src / 'outside.bin').write_bytes(b'x' * 8192)
    after = api.client.get(endpoint).json()
    assert after['bytes'] == before['bytes'] + 4096
    assert sum(row['bytes'] for row in after['rows']) == after['bytes']
    assert next(row for row in after['rows'] if row['key'] == 'cacheOther')['bytes'] == 4096
    (nested / 'local.bin').unlink()
    assert api.client.get(endpoint).json() == before


def test_storage_cleanup_accounts_for_selected_files_and_preserves_saved_data(api):
    root = api.client.app.state.paths.root
    corpus = 'napcat/corpora/' + 'a' * 32
    chat = 'cache/napcat-media/' + 'b' * 32
    disposable = {
        'cache/avatars/123.webp': 10, 'cache/jieba/jieba.cache': 20,
        'cache/worker-temp/stale/spill': 30, corpus + '/derived/units.sqlite3': 40,
        chat + '.bin': 50, chat + '.json': 60, 'logs/groupreport.log.1': 70,
    }
    protected = [
        corpus + '/corpus.sqlite3', corpus + '/evidence.sqlite3', corpus + '/identity/rows.sqlite3',
        'cache/server-temp/working.tmp', 'cache/avatars/unknown.txt', 'cache/napcat-media/unknown.bin',
        'logs/groupreport.log', 'assets/one.webp', 'exports/report.html', 'analyses/one.json',
    ]
    for name, size in {**disposable, **dict.fromkeys(protected, 5)}.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'x' * size)
    endpoint = '/api/settings/storage'
    usage = api.client.get(endpoint).json()
    assert {item['key']: item['bytes'] for item in usage['cleanup']} == dict(
        avatars=10, jieba=20, workerTemp=30, derived=40, chatMedia=110, rotatedLogs=70)
    recommended = [item['key'] for item in usage['cleanup'] if item['recommended']]
    assert recommended == ['avatars', 'jieba', 'workerTemp']
    payload = {'keys': recommended, 'confirmed': True}
    assert api.client.post(endpoint + '/cleanup', json=payload, headers={'Origin': 'https://example.com'}).status_code == 403
    assert api.client.post(endpoint + '/cleanup', json={'keys': recommended}).status_code == 400
    assert api.client.post(endpoint + '/cleanup', json={**payload, 'keys': ['avatars', '../exports']}).status_code == 400
    assert all((root / name).exists() for name in disposable)
    result = api.client.post(endpoint + '/cleanup', json=payload).json()
    assert (result['reclaimedBytes'], result['removedFiles']) == (60, 3)
    assert all((root / name).exists() for name in list(disposable)[3:])
    result = api.client.post(endpoint + '/cleanup', json={**payload, 'keys': ['derived', 'chatMedia', 'rotatedLogs']}).json()
    assert (result['reclaimedBytes'], result['removedFiles']) == (220, 4)
    assert all((root / name).exists() for name in protected)
    assert all(not (root / name).exists() for name in disposable)
    assert not any(item['files'] for item in api.client.get(endpoint).json()['cleanup'])
    assert api.client.post(endpoint + '/cleanup', json=payload).json()['removedFiles'] == 0


def test_storage_cleanup_skips_occupied_scopes(api):
    state = api.client.app.state
    root = state.paths.root
    worker_temp = root / 'cache/worker-temp/spill'
    worker_temp.parent.mkdir()
    worker_temp.write_bytes(b'x')
    worker_lease = Lease(root / 'jobs/worker.lock')
    assert worker_lease.acquire()
    media_job = state.media_jobs.create('running-media')
    try:
        result = api.client.post('/api/settings/storage/cleanup', json={
            'keys': ['workerTemp', 'chatMedia'], 'confirmed': True,
        }).json()
        assert all(row['busy'] for row in result['rows'])
        assert result['removedFiles'] == 0
        assert worker_temp.exists()
    finally:
        worker_lease.release()
        media_job.done = True

    with state.review_artifacts_lock:
        result = api.client.post('/api/settings/storage/cleanup', json={
            'keys': ['derived', 'workerTemp'], 'confirmed': True,
        }).json()
        assert result['rows'][0]['busy']
        assert result['rows'][1]['removedFiles'] == 1


def test_storage_cleanup_does_not_follow_directory_links(api):
    root = api.client.app.state.paths.root
    outside = api.src / '123.webp'
    outside.write_bytes(b'keep')
    try:
        (root / 'cache/avatars').symlink_to(api.src, target_is_directory=True)
    except OSError as error:
        pytest.skip(f'Symlinks unavailable: {error}')
    usage = api.client.get('/api/settings/storage').json()
    assert next(item for item in usage['cleanup'] if item['key'] == 'avatars')['files'] == 0
    result = api.client.post('/api/settings/storage/cleanup', json={
        'keys': ['avatars'], 'confirmed': True,
    }).json()
    assert result['removedFiles'] == 0
    assert outside.read_bytes() == b'keep'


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
