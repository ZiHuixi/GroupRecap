"""End-to-end observability and privacy redaction tests across failure paths."""
from __future__ import annotations

import json
import logging
from pathlib import Path
import sqlite3
import sys
import time
from types import SimpleNamespace

from fastapi.testclient import TestClient
import httpx
from openai import APITimeoutError
import pytest

from app import launcher
from app.corpus.store import Corpus, corpus_id, corpus_path
from app.deliver import ai_images
from app.infra import diagnostics as diag
from app.infra import jobs, log as log_module, update_install
from app.infra.desktop_update import DesktopUpdate
from app.infra.updates import UpdateCheckError, UpdateStatus
from app.measure.engine import Engine
from app.napcat.history import History
from app.server import create_app
from app.wechat import discovery, keys as wx_keys, native as wx_native
from tests.test_napcat import Fake, message as qq_message
from tests.test_wechat_native import END, GROUP, START, make_input


def _terminal(client, url, timeout=30):
    deadline = time.monotonic() + timeout
    status = {}
    while time.monotonic() < deadline:
        status = client.get(url).json()
        if status.get('done'):
            return status
        time.sleep(0.03)
    pytest.fail(f'Task did not finish: {status}')


def _setup_wechat_account(root: Path, wxid: str = 'wxid_secret_9999_abcd'):
    account = root / 'xwechat_files' / wxid
    storage = account / 'db_storage'
    for rel in discovery.REQUIRED_DATABASES:
        path = storage / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'0123456789abcdef' + b'\x00' * (4096 - 16))
    return account


def test_wechat_connect_missing_client_surfaces_not_ready_and_logs_summary(tmp_path, monkeypatch):
    account = _setup_wechat_account(tmp_path)
    monkeypatch.setattr(discovery, 'install_version', lambda: '4.2.0.53')
    monkeypatch.setattr(wx_keys, 'client_processes', lambda: [])
    log_dir = tmp_path / 'data' / 'logs'

    with TestClient(create_app(str(tmp_path / 'data'))) as client:
        # Ensure file handler captures our run if logging was already initialized.
        resp = client.post('/api/wechat/connect', json={'folder': str(account)})
        assert resp.status_code == 202
        state = _terminal(client, f'/api/wechat/connect-jobs/{resp.json()["jobId"]}')

    diagnostic = state['diagnostic']
    assert diagnostic['code'] == 'acquire.source.not_ready'
    assert diagnostic['providerId'] == 'wechat'
    assert diagnostic['stage'] == 'connect'
    assert diagnostic['evidence']['subReason'] == 'client_not_running'
    assert diagnostic['evidence']['failureStage'] == 'process_scan'
    assert diagnostic['evidence']['processCount'] == 0
    assert 'wxid_secret_9999' not in json.dumps(diagnostic)
    assert str(account) not in json.dumps(diagnostic)
    if (log_dir / 'groupreport.log').is_file():
        log_text = (log_dir / 'groupreport.log').read_text(encoding='utf-8')
        assert 'client_not_running' in log_text
        assert 'wxid_secret_9999' not in log_text


def test_wechat_key_recoverer_preserves_win32_open_and_privilege_errors(monkeypatch):
    monkeypatch.setattr(wx_keys.sys, 'platform', 'win32')
    monkeypatch.setattr(wx_keys, 'client_processes', lambda: [1001, 1002])

    class FakeKernel:
        def OpenProcess(self, *_args):
            wx_keys.ctypes.set_last_error(5)
            return 0

        def CloseHandle(self, *_args):
            return 1

    monkeypatch.setattr(wx_keys, '_kernel32', FakeKernel())
    monkeypatch.setattr(wx_keys, 'enable_debug_privilege_status', lambda: (False, 1300))

    recoverer = wx_keys.KeyRecoverer({'00' * 16: b'x' * 4096})
    with pytest.raises(wx_keys.KeyRecoveryError) as exc_info:
        recoverer.recover()

    err = exc_info.value
    assert err.reason == 'unavailable'
    assert err.evidence['subReason'] == 'process_open_failed'
    assert err.evidence['failureStage'] == 'process_open'
    assert err.evidence['osError'] == 5
    assert err.evidence['debugPrivilegeError'] == 1300
    assert err.evidence['elevationState'] == 'denied'
    assert err.evidence['processCount'] == 2
    assert err.evidence['openedCount'] == 0


def test_wechat_key_recoverer_distinguishes_config_missing_and_key_not_verified(monkeypatch):
    monkeypatch.setattr(wx_keys.sys, 'platform', 'win32')
    monkeypatch.setattr(wx_keys, 'client_processes', lambda: [2001])

    class FakeKernel:
        def OpenProcess(self, *_args):
            return 42

        def CloseHandle(self, *_args):
            return 1

    monkeypatch.setattr(wx_keys, '_kernel32', FakeKernel())

    # Case 1: process opened, 0 needles found -> not_ready / config_not_found
    recoverer = wx_keys.KeyRecoverer({'00' * 16: b'x' * 4096})
    monkeypatch.setattr(recoverer, '_scan', lambda _handle: None)
    with pytest.raises(wx_keys.KeyRecoveryError) as exc_info:
        recoverer.recover()
    assert exc_info.value.reason == 'not_ready'
    assert exc_info.value.evidence['subReason'] == 'config_not_found'
    assert exc_info.value.evidence['openedCount'] == 1
    assert exc_info.value.evidence['needleCount'] == 0

    # Case 2: needles & candidates found, HMAC mismatch -> unavailable / key_not_verified
    recoverer2 = wx_keys.KeyRecoverer({'00' * 16: b'x' * 4096})

    def fake_scan(_handle):
        recoverer2.stats['needles'] = 2
        recoverer2.stats['blobs'] = 2
        recoverer2.stats['candidates'] = 4

    monkeypatch.setattr(recoverer2, '_scan', fake_scan)
    with pytest.raises(wx_keys.KeyRecoveryError) as exc_info2:
        recoverer2.recover()
    assert exc_info2.value.reason == 'unavailable'
    assert exc_info2.value.evidence['subReason'] == 'key_not_verified'
    assert exc_info2.value.evidence['needleCount'] == 2
    assert exc_info2.value.evidence['candidateCount'] == 4


def test_wechat_discovery_resolve_branches_produce_distinct_evidence_without_path_leaks(tmp_path):
    secret_dir = tmp_path / 'secret_user_wxid_999'
    secret_dir.mkdir()
    single_file = secret_dir / 'file.txt'
    single_file.write_text('x', encoding='utf-8')
    install_dir = secret_dir / 'install'
    install_dir.mkdir()
    (install_dir / 'Weixin.exe').write_bytes(b'')
    legacy_dir = secret_dir / 'legacy'
    (legacy_dir / 'Msg').mkdir(parents=True)
    empty_dir = secret_dir / 'empty'
    empty_dir.mkdir()
    missing_dir = secret_dir / 'missing_folder'

    cases = [
        ('relative/xwechat_files', 'unavailable', 'path_not_absolute'),
        (str(missing_dir), 'not_ready', 'path_not_found'),
        (str(single_file), 'unavailable', 'path_is_file'),
        (str(install_dir), 'unavailable', 'install_dir_selected'),
        (str(legacy_dir), 'unsupported', 'legacy_wechat_v3'),
        (str(empty_dir), 'unavailable', 'db_storage_missing'),
    ]
    for folder, expected_reason, expected_sub in cases:
        with pytest.raises(discovery.DiscoveryError) as exc_info:
            discovery.resolve(folder)
        err = exc_info.value
        assert err.reason == expected_reason
        assert err.evidence['subReason'] == expected_sub
        assert err.evidence['failureStage'] == 'resolve'
        if expected_sub == 'path_not_found':
            assert err.evidence['osError'] > 0
        assert 'secret_user_wxid_999' not in str(err)
        assert 'secret_user_wxid_999' not in json.dumps(err.evidence)

    # Also verify via HTTP endpoint
    with TestClient(create_app(str(tmp_path / 'data'))) as client:
        resp = client.post('/api/wechat/connect', json={'folder': str(legacy_dir)})
        assert resp.status_code == 202
        state = _terminal(client, f'/api/wechat/connect-jobs/{resp.json()["jobId"]}')
        assert state['diagnostic']['code'] == 'acquire.source.unsupported'
        assert state['diagnostic']['evidence']['subReason'] == 'legacy_wechat_v3'
        assert 'secret_user_wxid_999' not in json.dumps(state['diagnostic'])


def test_wechat_inspect_and_preview_preserve_evidence_without_leaking_paths(tmp_path):
    snapshot_path = make_input(tmp_path / 'secret_snap_wxid_42')
    with TestClient(create_app(str(tmp_path / 'data'))) as client:
        bad_manifest = tmp_path / 'secret_snap_wxid_42' / 'missing.json'
        resp = client.post('/api/wechat/inspect', json={'path': str(bad_manifest)})
        assert resp.status_code == 400
        d1 = resp.json()['diagnostic']
        assert d1['evidence']['subReason'] == 'snapshot_manifest_io_failed'
        assert d1['evidence']['osError'] > 0
        assert 'secret_snap_wxid_42' not in resp.text

        ok = client.post('/api/wechat/inspect', json={'path': str(snapshot_path)})
        assert ok.status_code == 200
        token = ok.json()['sourceToken']

        # Corrupt a shard so preview triggers sqliteCode or snapshot_changed
        shard = snapshot_path.parent / 'first.db'
        shard.write_bytes(b'not-sqlite')
        prev = client.post('/api/wechat/preview', json={
            'sourceToken': token, 'group': GROUP, 'start': '2026-01-01', 'end': '2026-01-02',
        })
        assert prev.status_code == 400
        d2 = prev.json()['diagnostic']
        assert d2['code'] == 'acquire.snapshot.changed'
        assert d2['evidence']['subReason'] == 'snapshot_changed'
        assert 'secret_snap_wxid_42' not in prev.text


def test_error_evidence_walks_cause_chain_and_extracts_safe_origin():
    def inner():
        err = sqlite3.OperationalError('corrupt db at C:/private/wxid_123/db.sqlite')
        err.sqlite_errorcode = 11
        raise err

    def outer():
        try:
            inner()
        except sqlite3.Error as err:
            raise ValueError('wrapped failure') from err

    try:
        outer()
    except ValueError as top:
        ev = diag.error_evidence(top)

    assert ev['sqliteCode'] == 11
    assert ev['exceptionType'] == 'ValueError'


def test_jobs_start_task_logs_sanitized_diagnostic_for_diagnostic_and_task_failures(tmp_path):
    registry = jobs.JobRegistry()
    records = []

    class Capture(logging.Handler):
        def emit(self, record):
            records.append(self.format(record))

    handler = Capture()
    logger = logging.getLogger('groupreport.tasks')
    logger.addHandler(handler)

    def diag_work(_job):
        raise diag.DiagnosticError(
            'acquire.source.unavailable', 'acquire', 'connect', provider='wechat',
            evidence={'subReason': 'process_open_failed', 'osError': 5, 'rawPath': 'C:/secret/wxid_abc'},
        )

    def task_fail_work(_job):
        raise jobs.TaskFailure('可控失败提示')

    try:
        job1 = jobs.start_task(registry, '1' * 32, diag_work, label='连接微信',
                               root=tmp_path, component='acquire', stage='connect', provider='wechat')
        job2 = jobs.start_task(registry, '2' * 32, task_fail_work, label='连接微信',
                               root=tmp_path, component='acquire', stage='connect', provider='wechat')
        deadline = time.monotonic() + 5
        while not (job1.done and job2.done) and time.monotonic() < deadline:
            time.sleep(0.02)
    finally:
        logger.removeHandler(handler)

    assert job1.done and job2.done
    text = '\n'.join(records)
    assert 'process_open_failed' in text
    assert 'osError=5' in text
    assert job2.diagnostic['id'] in text
    assert 'wxid_abc' not in text
    assert 'C:/secret' not in text


def test_ai_images_and_system_ai_provider_failure_preserve_status_and_subreason(tmp_path, monkeypatch):
    # Regression test: ai_images.describe must retain GenerationError.provider_status and evidence.
    class FakeStatusError(Exception):
        def __init__(self):
            super().__init__('upstream 503')
            self.status_code = 503
            self.body = {'error': {'message': 'unavailable', 'code': 'svc_down'}}
            self.request_id = 'req-img-503'

    class FakeClient:
        def __init__(self, **_kwargs):
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=lambda **_kw: (_ for _ in ()).throw(FakeStatusError())))

    monkeypatch.setattr('openai.OpenAI', FakeClient)
    monkeypatch.setattr(ai_images, 'thumbnail', lambda *_a: b'RIFF\x00\x00\x00\x00WEBP')
    fake_db = SimpleNamespace(
        get_ai_image=lambda _cid: None,
        get_setting=lambda *_a: None,
        save_ai_request=lambda _row: None,
        save_ai_image=lambda _cid, _val: None,
    )
    resource = {'cacheId': 'c' * 32, 'resourceId': 'r' * 32, 'mime': 'image/png'}
    with pytest.raises(ValueError) as exc_info:
        ai_images.describe(
            SimpleNamespace(assets=tmp_path), fake_db, resource,
            {'report_id': 'a' * 32, 'model': 'gpt-4o'}, 'sk-secret-key-xyz', [],
        )
    err = exc_info.value
    assert getattr(err, 'provider_status', None) == 503
    assert err.evidence['subReason'] == 'ai_http_error'
    assert err.evidence['providerHttpStatus'] == 503
    assert 'sk-secret-key-xyz' not in str(err)

    # Also verify /api/ai/models timeout preserves subReason='ai_timeout'
    with TestClient(create_app(str(tmp_path / 'data'))) as client:
        def timeout_models(*_a, **_kw):
            from app.deliver.ai_errors import provider_error
            err = APITimeoutError(request=httpx.Request('GET', 'https://provider.test/v1/models'))
            raise provider_error(err, api_key='sk-secret', timeout=10, operation='model_list')

        monkeypatch.setattr('app.deliver.ai.list_model_ids', timeout_models)
        resp = client.post(
            '/api/ai/models',
            json={'base_url': 'https://provider.test/v1'},
            headers={'X-API-Key': 'sk-secret'},
        )
        assert resp.status_code == 502
        d = resp.json()['diagnostic']
        assert d['code'] == 'ai.request.failed'
        assert d['evidence']['subReason'] == 'ai_timeout'
        assert d['evidence']['requestKind'] == 'models'
        assert 'sk-secret' not in resp.text


def test_napcat_analysis_media_system_endpoints_preserve_os_error_and_subreason(tmp_path, monkeypatch):
    with TestClient(create_app(str(tmp_path / 'data'))) as client:
        # 1. check-update network failure -> 502 with subReason='update_network_error'
        def fail_refresh():
            raise UpdateCheckError('无法连接 GitHub，请检查网络后重试',
                                   evidence={'subReason': 'update_network_error', 'failureStage': 'update_check'})
        monkeypatch.setattr(client.app.state.update_status, 'refresh', fail_refresh)
        upd = client.post('/api/settings/check-update')
        assert upd.status_code == 502
        assert upd.json()['diagnostic']['evidence']['subReason'] == 'update_network_error'

        # 2. napcat task_storage OSError -> 500 with osError and subReason='storage_inspect_failed'
        ident = History.create(client.app.state.napcat.root, '123', '456', 'QQ', '2026-01-01', '2026-01-01')
        monkeypatch.setattr('app.api.napcat.corpus_storage',
                            lambda *_a: (_ for _ in ()).throw(PermissionError(13, 'C:/secret/path')))
        ns = client.get(f'/api/napcat/tasks/{ident}/storage')
        assert ns.status_code == 500
        assert ns.json()['diagnostic']['evidence']['osError'] == 13
        assert ns.json()['diagnostic']['evidence']['subReason'] == 'storage_inspect_failed'
        assert 'C:/secret/path' not in ns.text

        # 3. napcat delete_unreferenced_corpus OSError -> 500 with osError and archive_delete_failed
        cid = corpus_id('123', '456')
        monkeypatch.setattr('app.api.napcat.delete_unreferenced',
                            lambda *_a, **_kw: (_ for _ in ()).throw(PermissionError(13, 'C:/secret/lock')))
        nd = client.delete(f'/api/napcat/corpora/{cid}')
        assert nd.status_code == 500
        assert nd.json()['diagnostic']['evidence']['osError'] == 13
        assert nd.json()['diagnostic']['evidence']['subReason'] == 'archive_delete_failed'
        assert 'C:/secret/lock' not in nd.text

        # 4. analysis_storage OSError -> 500 with osError and storage_inspect_failed
        monkeypatch.setattr('app.api.analysis._analysis_storage_sources',
                            lambda *_a: (_ for _ in ()).throw(PermissionError(13, 'C:/secret/analysis')))
        an = client.get('/api/analysis/' + 'a' * 32 + '/storage')
        assert an.status_code == 500
        assert an.json()['diagnostic']['evidence']['osError'] == 13
        assert an.json()['diagnostic']['evidence']['subReason'] == 'storage_inspect_failed'
        assert 'C:/secret/analysis' not in an.text


def test_launcher_free_port_runtime_error_and_engine_source_origin(tmp_path, monkeypatch):
    # launcher._free_port RuntimeError -> startup_failed('prepare', ..., subReason='port_exhausted')
    recorded = []
    monkeypatch.setattr(launcher, '_free_port', lambda: (_ for _ in ()).throw(RuntimeError('ports busy')))
    monkeypatch.setattr('app.infra.desktop_diagnostics.startup_failed',
                        lambda root, stage, *, error=None, dialog=False, evidence=None: (
                            recorded.append((stage, error, evidence)) or 1
                        ))
    from app.infra import paths as paths_module
    paths_module.init(override=str(tmp_path / 'data'))
    assert launcher.run(open_browser=False) == 1
    assert recorded[0][0] == 'prepare'
    assert recorded[0][2]['subReason'] == 'port_exhausted'

    # Engine preserves sourceFile/sourceLine even after with_traceback(None)
    def broken_item(*_a):
        raise ValueError('calc failure')

    item = SimpleNamespace(sources=(), outputs={}, computeRevision=1, requires=())
    monkeypatch.setattr('app.measure.engine.effective_keys', lambda _item: ())
    engine = Engine(
        catalog={'msg.count': item},
        computations={'msg.count': broken_item},
        graph=SimpleNamespace(artifacts=None, prebuild=None, should_stop=None,
                              signatures=lambda *_a: {}, materialize=lambda *_a: {}),
    )
    engine.run(input_fingerprint='fp', roster=[], item_ids=['msg.count'])
    err = engine.errors['msg.count']
    ev = diag.error_evidence(err)
    assert ev['sourceFile'] == 'engine.py'
    assert ev['sourceLine'] >= 1
    assert ev['exceptionType'] == 'ValueError'


def test_desktop_update_http_error_and_trial_exit_code(tmp_path, monkeypatch):
    home = tmp_path / 'install'
    home.mkdir()
    data = tmp_path / 'data'
    data.mkdir()
    updater = DesktopUpdate(home, SimpleNamespace(root=data), SimpleNamespace())

    def fail_fetch(*_a, **kwargs):
        if kwargs.get('phase'):
            kwargs['phase']('fetch', 'update_download')
        req = httpx.Request('GET', 'https://updates.test/pkg.zip')
        raise httpx.HTTPStatusError('bad gateway', request=req, response=httpx.Response(502, request=req))

    monkeypatch.setattr('app.infra.desktop_update.fetch_package', fail_fetch)
    folder = home / '_state' / 'versions' / ('a' * 32)
    updater._prepare('9.9.9', {'bytes': 1024, 'sha256': '0' * 64, 'url': 'https://updates.test/pkg.zip'}, folder)
    assert updater.result['phase'] == 'error'
    d = updater.result['diagnostic']
    assert d['code'] == 'update.install.failed'
    assert d['evidence']['providerHttpStatus'] == 502
    assert d['evidence']['subReason'] == 'update_http_error'
    assert d['evidence']['failureStage'] == 'update_download'
