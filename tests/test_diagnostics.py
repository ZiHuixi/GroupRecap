"""Synthetic failures through the same local endpoints used by the workbench."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import os
import time
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from app import providers
from app.api.analysis import _corpus_session
from app.corpus import Corpus
from app.corpus.store import corpus_id, corpus_path
from app.infra import diagnostics as diag
from app.infra.desktop_diagnostics import save_failure
from app.napcat.history import History
from app.server import create_app
from app.wechat import archive
from app.wechat.source import load
from tests.test_napcat import Fake, message
from tests.test_wechat_native import END, GROUP, START, make_input


def terminal(client, url, timeout=90):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status = client.get(url).json()
        if status.get('done'):
            return status
        time.sleep(.05)
    pytest.fail(f'Task stayed active: {status.get("stage")}')


def test_diagnostic_validation_preview_and_download_share_allowlisted_record(tmp_path):
    app = create_app(str(tmp_path))
    with TestClient(app) as client:
        secret = 'synthetic chat wxid_foo s3cr3t C:/Private/a https://private.test/path'
        response = client.post('/api/wechat/preview', json=[secret])
        assert response.status_code == 422
        diagnostic = response.json()['diagnostic']
        assert diagnostic['code'] == 'request.invalid'
        assert diagnostic['providerId'] == 'wechat'
        url = '/api/diagnostics/' + diagnostic['id']
        disk = tmp_path / 'diagnostics' / (diagnostic['id'] + '.json')
        assert secret not in response.text and secret not in disk.read_text(encoding='utf-8')
        modified = dict(diagnostic, request=secret, message=secret, nextAction=secret,
                        evidence=dict(diagnostic['evidence'], raw=secret, field=secret, pageSize=2**64))
        disk.write_text(json.dumps(modified), encoding='utf-8')
        assert client.get(url).json() == diagnostic
        downloaded = client.get(url + '/download')
        assert downloaded.json() == diagnostic
        assert 'attachment;' in downloaded.headers['content-disposition']
        assert client.get(url, headers={'Origin': 'https://synthetic.invalid'}).status_code == 403
        assert diagnostic in client.get('/api/diagnostics').json()['diagnostics']
        expired = time.time() - diag.RETENTION_SECONDS - 1
        os.utime(disk, (expired, expired))
        assert client.get(url).status_code == 404
        assert diagnostic not in client.get('/api/diagnostics').json()['diagnostics']
        assert not disk.exists()


def test_client_runtime_diagnostic_persists_only_safe_evidence(tmp_path):
    secret = 'private message wxid_person C:/Users/person/private.vue:9'
    app = create_app(str(tmp_path))
    payload = {
        'evidence': {
            'exceptionType': 'TypeError', 'errorKind': 'cannot_read_property',
            'vueInfo': 'render', 'componentName': 'WorkspaceView',
            'sourceFile': 'WorkspaceView.vue', 'sourceLine': 42,
            'message': secret, 'stack': secret, 'path': secret,
        },
    }
    with TestClient(app) as client:
        response = client.post('/api/diagnostics/client-runtime', json=payload)
        assert response.status_code == 200
        diagnostic = response.json()['diagnostic']
        assert diagnostic['code'] == 'client.runtime'
        assert diagnostic['component'] == 'client'
        assert diagnostic['evidence'] == {
            'exceptionType': 'TypeError', 'errorKind': 'cannot_read_property',
            'vueInfo': 'render', 'componentName': 'WorkspaceView',
            'sourceFile': 'WorkspaceView.vue', 'sourceLine': 42,
        }
        assert secret not in response.text
        assert client.get('/api/diagnostics/' + diagnostic['id']).json() == diagnostic
        assert client.get('/api/diagnostics/' + diagnostic['id'] + '/download').json() == diagnostic


def test_acquire_page_diagnostic_evidence_allowlist_and_sanitization(tmp_path):
    secret = 'private_group_987654321 msgId_1234567890123456789 secret_text'
    record = diag.record(
        tmp_path, 'acquire.page.time_out_of_range', 'acquire', 'page',
        recovery='checkpoint_preserved', provider='napcat',
        evidence={
            'pageSize': 1000, 'entryIndex': 1, 'field': 'msgTime', 'valueType': 'str',
            'valueShape': 'zero', 'direction': 'after', 'queryMode': 'after_boundary',
            'timeDeltaSeconds': 120, 'timeDigits': 13, 'invalidCount': 3, 'validCount': 997,
            'msgType': 5, 'subMsgType': 12, 'sendStatus': 3, 'chatType': 1,
            'raw': secret, 'peerUid': secret, 'timeDeltaSeconds_bad': 999999999999,
        },
    )
    assert record['evidence'] == {
        'pageSize': 1000, 'entryIndex': 1, 'field': 'msgTime', 'valueType': 'str',
        'valueShape': 'zero', 'direction': 'after', 'queryMode': 'after_boundary',
        'timeDeltaSeconds': 120, 'timeDigits': 13, 'invalidCount': 3, 'validCount': 997,
        'msgType': 5, 'subMsgType': 12, 'sendStatus': 3, 'chatType': 1,
    }
    assert secret not in json.dumps(record)


def test_client_runtime_diagnostic_enforces_actual_body_size(tmp_path):
    with TestClient(create_app(str(tmp_path))) as client:
        response = client.post('/api/diagnostics/client-runtime', content=b'{"evidence":"' + b'a' * 4100 + b'"}',
                               headers={'Content-Type': 'application/json'})
        assert response.status_code == 413


def test_store_bounds_concurrent_writes_and_keeps_in_band_record(tmp_path, monkeypatch):
    monkeypatch.setattr(diag, 'MAX_BYTES', 4000)
    with ThreadPoolExecutor(max_workers=6) as pool:
        values = list(pool.map(lambda _: diag.record(tmp_path, 'operation.failed', 'storage', 'write'), range(24)))
    files = list((tmp_path / 'diagnostics').glob('*.json'))
    assert 1 < len(files) < len(values)
    assert sum(file.stat().st_size for file in files) <= diag.MAX_BYTES
    assert {row['id'] for row in diag.Store(tmp_path / 'diagnostics').recent()} == {file.stem for file in files}
    assert len({value['id'] for value in values}) == len(values)
    invalid_root = tmp_path / 'regular-file'
    invalid_root.write_text('not a directory')
    diagnostic = diag.record(invalid_root, 'operation.failed', 'storage', 'write')
    assert diagnostic['id'] and diagnostic['nextAction']
    monkeypatch.setattr('app.infra.desktop_diagnostics.tempfile.gettempdir', lambda: str(tmp_path / 'temp'))
    value, path = save_failure(invalid_root, 'desktop.start.failed', 'desktop', 'prepare')
    assert path and json.loads(path.read_text(encoding='utf-8')) == value


@pytest.mark.parametrize(('method', 'url', 'body', 'patch', 'component', 'stage', 'rejected'), [
    ('GET', '/api/analysis/missing/review', None, 'app.api.analysis._load', 'review', 'read', 404),
    ('GET', '/api/plans/missing', None, 'app.api.plans._load', 'editor', 'open', 404),
    ('GET', '/api/templates/missing', None, 'app.api.system.templates_module.template_detail', 'template', 'read', 404),
    ('GET', '/api/analysis/missing/media/connection', None, 'app.api.media._load', 'media', 'fetch', 404),
    ('GET', '/api/settings/storage', None, 'app.api.system.data_storage', 'storage', 'read', None),
    ('POST', '/api/ai/models', {}, 'app.deliver.ai.list_model_ids', 'ai', 'fetch', 400),
])
def test_operation_boundaries_classify_failures(tmp_path, monkeypatch, method, url, body,
                                               patch, component, stage, rejected):
    def fail(*_args, **_kwargs):
        raise OSError(13, 'synthetic secret', 'C:/PRIVATE/fixture')

    with TestClient(create_app(str(tmp_path)), raise_server_exceptions=False) as client:
        if rejected:
            response = client.request(method, url, json=body)
            assert response.status_code == rejected
            value = response.json()['diagnostic']
            assert (value['component'], value['stage'], value['code']) == (component, stage, 'request.rejected')
        monkeypatch.setattr(patch, fail)
        response = client.request(method, url, json=body, headers={'X-API-Key': 'synthetic key'})
        assert response.status_code == 500
        value = response.json()['diagnostic']
        assert (value['component'], value['stage'], value['code']) == (component, stage, 'operation.failed')
        assert value['evidence']['osError'] == 13
        assert 'synthetic secret' not in response.text
        assert client.get('/api/diagnostics/' + value['id']).json() == value


def test_wechat_cleanup_reports_locked_file_and_shares_diagnostic(tmp_path, monkeypatch):
    app = create_app(str(tmp_path))
    with TestClient(app) as client:
        live = app.state.paths.provider_dir('wechat') / 'live'
        live.mkdir(parents=True)
        sentinel = live / 'private-fixture'
        sentinel.touch()
        with monkeypatch.context() as patch:
            def locked(*_args, **_kwargs):
                raise PermissionError(13, 'private path', str(sentinel))
            patch.setattr('app.api.wechat.shutil.rmtree', locked)
            response = client.post('/api/wechat/plaintext/clear')
            assert response.status_code == 500
            diagnostic = response.json()['diagnostic']
            assert diagnostic['code'] == 'archive.cleanup.failed'
            assert diagnostic['recoveryState'] == 'cleanup_pending'
            assert diagnostic['evidence']['osError'] == 13
            assert sentinel.exists()
            assert 'private-fixture' not in response.text
        assert client.post('/api/wechat/plaintext/clear').json() == {'cleared': True}
        assert not live.exists()
        assert client.post('/api/wechat/plaintext/clear').json() == {'cleared': False}


def test_archive_tasks_share_analysis_endpoint_across_qq_and_wechat(tmp_path):
    app = create_app(str(tmp_path / 'data'))
    root = app.state.paths.corpora_root
    ident = History.create(root, '123', '456', 'Synthetic QQ', '2026-01-01', '2026-01-01')
    capture = History(root, ident, Fake([message(i) for i in range(1, 21)]), wait=lambda _: None)
    try:
        qq = capture.run()['dataset']
    finally:
        capture.close()
    snapshot = load(make_input(tmp_path / 'source'))
    group = snapshot.group(GROUP)
    wx = archive.acquire(root, snapshot, group, START, END, archive.preview(snapshot, group, START, END))['dataset']

    with TestClient(app) as client:
        archives = client.get('/api/archives').json()
        assert not archives['diagnostics']
        assert {(row['provider'], row['dataset']['datasetId']) for row in archives['archives']} == {
            ('napcat', qq['datasetId']), ('wechat', wx['datasetId']),
        }
        for provider, dataset in [('napcat', qq), ('wechat', wx)]:
            response = client.post(f'/api/archives/{dataset["corpusId"]}/{dataset["datasetId"]}/analyze', json={})
            assert response.status_code == 202, response.text
            workflow = '/api/analysis/' + response.json()['analysisId']
            state = terminal(client, workflow + '/status')
            assert state['stage'] == 'done', state
            report = client.get(workflow).json()
            assert report['provenance']['provider'] == provider


def test_third_provider_archive_is_usable_when_another_provider_fails(tmp_path, monkeypatch):
    app = create_app(str(tmp_path))
    root = app.state.paths.corpora_root
    provider = 'test_import'
    path = corpus_path(root, corpus_id('123', '456'))
    spec = replace(providers.NAPCAT_PROVIDER, id=provider, display_name='合成导入源',
        list_archives=lambda _: [dict(provider=provider, dataset=reference, archived=1)])

    def failed(_request):
        raise OSError('synthetic private local folder')

    providers.register(spec)
    providers.register(replace(providers.WECHAT_PROVIDER, list_archives=failed))
    submitted = []
    monkeypatch.setattr(app.state.analysis_supervisor, 'submit', submitted.append)
    try:
        with Corpus(path, account='123', group='456', provider=provider) as corpus:
            corpus.ingest([message(1)])
            corpus.project()
            reference = corpus.freeze(START * 1000, END * 1000 + 999).as_dict()
        with TestClient(app) as client:
            value = client.get('/api/archives').json()
            assert [row['provider'] for row in value['archives']] == [provider]
            assert value['diagnostics'][0]['providerId'] == 'wechat'
            assert 'synthetic private local folder' not in json.dumps(value)
            url = f'/api/archives/{reference["corpusId"]}/{reference["datasetId"]}/analyze'
            assert client.post(url, json={}).status_code == 202
            assert submitted[0]['providerId'] == provider
            session = _corpus_session(root, reference, submitted[0]['settings'])
            session.run('synthetic-provider', item_ids=['msg.count'])
            assert session.preprocessing.provider.id == provider
            assert not session.engine.errors
    finally:
        providers.unregister(provider)
        providers.register(providers.WECHAT_PROVIDER)


def test_analysis_memory_evidence_allowlist_and_serial_fallback_action(tmp_path):
    secret = 'C:/Users/private/analysis.db secret_text'
    value = diag.record(tmp_path, 'analysis.worker.memory_allocation', 'analysis', 'measure',
        recovery='archive_available', evidence={
            'maxWorkers': 1, 'maxMemoryGiB': 3, 'initialMaxWorkers': 4, 'fallbackAttempted': 'serial',
            'memoryLimitHit': 'job', 'peakProcessCommitBytes': 2 * 1024**3, 'totalProcesses': 3,
            'peakJobCommitBytes': 3 * 1024**3, 'jobMemoryLimitBytes': 3 * 1024**3,
            'path': secret, 'peak': secret, 'memoryLimitHit_extra': secret})
    assert value['evidence'] == {
        'maxWorkers': 1, 'maxMemoryGiB': 3, 'initialMaxWorkers': 4, 'fallbackAttempted': 'serial',
        'memoryLimitHit': 'job', 'peakProcessCommitBytes': 2 * 1024**3, 'totalProcesses': 3,
        'peakJobCommitBytes': 3 * 1024**3, 'jobMemoryLimitBytes': 3 * 1024**3}
    assert '已自动降为单进程重试' in value['nextAction'] and secret not in json.dumps(value)
    invalid = diag.sanitize(dict(value, evidence=dict(value['evidence'], memoryLimitHit='other', fallbackAttempted='parallel')))
    assert 'memoryLimitHit' not in invalid['evidence'] and 'fallbackAttempted' not in invalid['evidence']
