"""Local application endpoints and absence of retired resource routes."""
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from app.server import create_app
from app.infra import lifecycle
from app.napcat.locking import Lease
from app.napcat.runtime import AUTO_PREPARE_SETTING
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

def test_local_shutdown_origin(api):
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


def test_storage_inventory_pages_and_deletes_only_the_selected_export(api):
    client = api.client
    state = client.app.state
    endpoint = '/api/settings/storage'
    first = state.paths.exports / 'a.zip'
    second = state.paths.exports / 'b.zip'
    first.write_bytes(b'export')
    second.write_bytes(b'orphan')
    outside = state.paths.root / 'keep.zip'
    outside.write_bytes(b'keep')
    state.db.save_analysis_export(dict(exportId='export', analysisId='report', path=str(first)))
    rows = client.get(endpoint).json()['rows']
    assert next(row for row in rows if row['key'] == 'exports')['impact']
    query = {'category': 'exports', 'limit': 1}
    page = client.get(endpoint + '/files', params=query).json()
    assert page == {'files': [{'path': 'exports/a.zip', 'bytes': 6}], 'next': 'exports/a.zip'}
    assert client.get(endpoint + '/files', params={**query, 'after': page['next']}).json() == {
        'files': [{'path': 'exports/b.zip', 'bytes': 6}], 'next': None}
    url = endpoint + '/delete-export'
    assert client.post(url, json={'path': 'exports/a.zip'}).status_code == 400
    for path in ('exports/../keep.zip', 'exports/sub\\a.zip', 'exports/a.zip:stream'):
        assert client.post(url, json={'path': path, 'confirmed': True}).status_code == 400
    payload = {'path': 'exports/a.zip', 'confirmed': True}
    assert client.post(url, json=payload, headers={'Origin': 'https://example.com'}).status_code == 403
    assert client.post(url, json=payload).json() == {'reclaimedBytes': 6}
    assert not first.exists()
    assert state.db.list_analysis_exports() == []
    assert client.post(url, json=payload).json() == {'reclaimedBytes': 0}
    assert second.is_file() and outside.is_file()


def test_storage_database_cleanup_can_reclaim_pages_and_preserve_settings(api):
    client = api.client
    db = client.app.state.db
    endpoint = '/api/settings/storage/database'
    db.set_setting('fixture', 'preserved')
    db.save_ai_image('one', {'payload': 'a' * 32768})
    db.save_ai_request({'id': 'request', 'analysisId': 'report'})
    assert client.get(endpoint).json()['records'] == {'aiImageCache': 1, 'aiUsage': 1}
    assert client.post(endpoint, json={'action': 'aiImageCache'}).status_code == 400
    cleared = client.post(endpoint, json={'action': 'aiImageCache', 'confirmed': True}).json()
    assert cleared['removedRecords'] == 1 and cleared['freeBytes'] > 0
    assert cleared['records'] == {'aiImageCache': 0, 'aiUsage': 1}
    compacted = client.post(endpoint, json={'action': 'compact', 'confirmed': True}).json()
    assert compacted['freeBytes'] == 0
    assert compacted['records'] == cleared['records']
    assert db.get_setting('fixture') == 'preserved'


def test_storage_napcat_removal_preserves_chat_archives(api):
    client = api.client
    state = client.app.state
    home = state.napcat.home
    home.mkdir(parents=True)
    (home / 'fixture.bin').write_bytes(b'runtime')
    connection = home.parent / 'connection.json'
    connection.write_text('{}', encoding='utf-8')
    archive = home.parent / 'corpora'
    archive.mkdir()
    (archive / 'fixture.bin').write_bytes(b'messages')
    endpoint = '/api/settings/storage/remove-napcat'
    assert client.post(endpoint, json={}).status_code == 400
    assert state.napcat.lease.acquire()
    try:
        assert client.post(endpoint, json={'confirmed': True}).status_code == 409
        assert home.is_dir()
    finally:
        state.napcat.lease.release()
    assert client.post(endpoint, json={'confirmed': True}).json() == {'ok': True}
    assert not home.exists() and not connection.exists()
    assert (archive / 'fixture.bin').read_bytes() == b'messages'
    assert state.db.get_setting(AUTO_PREPARE_SETTING) is False


def test_storage_can_remove_a_damaged_report_and_its_index(api):
    client = api.client
    state = client.app.state
    exists = state.paths.analyses / 'damaged.json'
    exists.write_bytes(b'not valid JSON')
    plan = state.paths.plans / exists.name
    plan.write_bytes(b'plan')
    assert {row['key'] for row in client.get('/api/analysis/damaged/storage').json()['rows']} == {'result', 'plan'}
    result = client.delete('/api/analysis/damaged').json()
    assert result['removed'] and result['referencesUnknown']
    assert not exists.exists() and not plan.exists()
    assert client.delete('/api/analysis/damaged').status_code == 404


def test_storage_can_remove_an_unreadable_plan_without_deleting_the_report(api):
    client = api.client
    state = client.app.state
    report = state.paths.analyses / 'existing.json'
    plan = state.paths.plans / report.name
    report.write_bytes(b'report fixture')
    plan.write_bytes(b'invalid plan')
    assert client.delete('/api/plans/existing').json() == {'removed': True}
    assert not plan.exists()
    assert report.read_bytes() == b'report fixture'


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


def test_web_static_assets_use_explicit_mime_and_bypass_stale_cache(tmp_path, monkeypatch):
    import mimetypes
    from pathlib import Path
    import app
    from app import server as server_module
    from app.deliver.html import asset_media_type

    dist = tmp_path / 'web' / 'dist'
    assets = dist / 'assets'
    assets.mkdir(parents=True)
    (dist / 'index.html').write_text('<!doctype html><script type="module" src="./assets/index-abc.js"></script>', encoding='utf-8')
    (assets / 'index-abc.js').write_text('console.log("ok");', encoding='utf-8')
    (assets / 'style-abc.css').write_text('body { color: #000; }', encoding='utf-8')
    (assets / 'icon-abc.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg"></svg>', encoding='utf-8')

    monkeypatch.setattr(mimetypes, 'guess_type', lambda *_args, **_kwargs: ('text/plain', None))
    monkeypatch.setattr(server_module, '_web_dist', lambda: dist)

    assert asset_media_type(Path('foo.js')) == 'text/javascript'
    assert asset_media_type(Path('bar.svg')) == 'image/svg+xml'

    with TestClient(create_app(str(tmp_path / 'data'))) as client:
        index_res = client.get('/')
        assert index_res.status_code == 200
        assert index_res.headers['content-type'].startswith('text/html')
        assert 'no-store' in index_res.headers['cache-control']

        js_res = client.get('/assets/index-abc.js')
        assert js_res.status_code == 200
        assert js_res.headers['content-type'].startswith('text/javascript')
        assert js_res.headers['cache-control'] == 'no-cache'
        etag = js_res.headers['etag']
        assert app.__version__ in etag

        assert client.get('/assets/style-abc.css').headers['content-type'].startswith('text/css')
        assert client.get('/assets/icon-abc.svg').headers['content-type'].startswith('image/svg+xml')

        # Old pre-fix ETag or bare If-Modified-Since must NOT return 304 and keep poisoned text/plain cache.
        raw_etag = etag.strip('"').split('-', 1)[1]
        stale_etag_res = client.get('/assets/index-abc.js', headers={'If-None-Match': f'"{raw_etag}"'})
        assert stale_etag_res.status_code == 200
        assert stale_etag_res.headers['content-type'].startswith('text/javascript')

        ims_res = client.get('/assets/index-abc.js', headers={'If-Modified-Since': js_res.headers['last-modified']})
        assert ims_res.status_code == 200
        assert ims_res.headers['content-type'].startswith('text/javascript')

        # Current version-scoped ETag returns 304 with no-cache.
        fresh_res = client.get('/assets/index-abc.js', headers={'If-None-Match': etag})
        assert fresh_res.status_code == 304
        assert fresh_res.headers['cache-control'] == 'no-cache'
