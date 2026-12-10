"""Exercise trust, archive staging and the reversible activation transaction."""

import json
from pathlib import Path
import zipfile
from threading import Event

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from app.infra import desktop_update, update_install
from app.infra.db import Database
from app.infra.diagnostics import Store
from app.infra.update_package import UPDATE_KEY_NAME, verify_package
from app.server import create_app
from tools.release_index import public_key_text, write_release_index

VERSION = '2.0.0'
TOKEN = 'a' * 32
TEMPLATES = Path(__file__).resolve().parents[1] / 'templates'


def release(tmp_path, *, bad_path=None):
    key = Ed25519PrivateKey.generate()
    key_path = tmp_path / UPDATE_KEY_NAME
    key_path.write_bytes(public_key_text(key))
    archive = tmp_path / f'GroupRecap-v{VERSION}-win64.zip'
    with zipfile.ZipFile(archive, 'w') as bundle:
        for path in ('GroupRecap.exe', '_internal/runtime', 'templates/test/manifest.json', 'web/dist/index.html'):
            bundle.writestr('GroupRecap/' + path, 'mock')
        if bad_path:
            bundle.writestr(bad_path, 'invalid')
    index = write_release_index(TEMPLATES, tmp_path, VERSION, archive=archive, signing_key=key)
    return key_path, archive, json.loads(index.read_bytes())['windows']


def test_signed_archive_download_and_staging(tmp_path):
    key, archive, package = release(tmp_path)
    verify_package(VERSION, package, key)
    with pytest.raises(ValueError, match='签名'):
        verify_package(VERSION, {**package, 'sha256': 'f' * 64}, key)
    with pytest.raises(ValueError, match='签名'):
        verify_package(VERSION, {**package, 'databaseFormat': 42}, key)
    folder = tmp_path / 'download'
    folder.mkdir()

    def download(request):
        assert request.url.host == 'github.com'
        assert request.url.path.endswith('/v2.0.0/' + archive.name)
        return httpx.Response(200, content=archive.read_bytes())

    staged = []
    desktop_update.fetch_package(VERSION, package, folder, staged.append, transport=httpx.MockTransport(download))
    assert staged[-1] == package['bytes']
    assert (folder / 'app' / desktop_update.EXE).read_text() == 'mock'
    assert not (folder / 'package.zip').exists()

    corrupt = tmp_path / 'corrupt'
    corrupt.mkdir()
    data = b'-' * archive.stat().st_size
    with pytest.raises(ValueError, match='校验失败'):
        desktop_update.fetch_package(VERSION, package, corrupt, lambda _: None,
                                     transport=httpx.MockTransport(lambda _: httpx.Response(200, content=data)))
    assert not (corrupt / 'app').exists()


@pytest.mark.parametrize('invalid', ['GroupRecap/../data/db', 'GroupRecap/DATA/db',
                                     'GroupRecap/con.txt', 'GroupRecap/web/dist/index.html:extra'])
def test_archive_does_not_unpack_unowned_paths(tmp_path, invalid):
    _key, archive, _package = release(tmp_path, bad_path=invalid)
    with pytest.raises(ValueError, match='路径'):
        desktop_update.unpack(archive, tmp_path / 'stage')


@pytest.mark.parametrize('healthy', [True, False])
def test_install_preserves_the_data_directory_and_rolls_back_database(tmp_path, monkeypatch, healthy):
    home = tmp_path / 'install'
    home.mkdir()
    data = home / 'data'
    database = Database(data / 'groupreport.db')
    database.initialize()
    database.set_setting('marker', 'original')
    (data / 'report.json').write_text('persist', encoding='utf-8')
    (home / desktop_update.EXE).touch()
    _key, archive, package = release(home)
    folder = desktop_update.work_folder(home, TOKEN)
    folder.mkdir(parents=True)
    desktop_update.unpack(archive, folder / 'app')
    update_install.atomic_json(folder / 'request.json', dict(version=VERSION, package=package,
        original='1.0.0', program=str(home), data=str(data), args=['--no-browser']))
    calls = []

    class Trial:
        pid = 1234

        def poll(self):
            return None if healthy else 1

    def spawn(exe, args, **_):
        calls.append((exe, args))
        if '--desktop-update-trial' in args:
            database.set_setting('marker', 'migrated')
            if healthy:
                update_install.atomic_json(folder / 'ready.json', {'version': VERSION, 'pid': Trial.pid})
            return Trial()
        return None

    monkeypatch.setattr(update_install, 'spawn', spawn)
    assert update_install.apply_update(home, TOKEN) == (0 if healthy else 1)
    active, state = update_install.active_installation(home)
    assert not (home / desktop_update.STATE_DIR / 'pending.json').exists()
    assert (data / 'report.json').read_text() == 'persist'
    assert '--data-dir' in calls[0][1] and str(data) in calls[0][1]
    if healthy:
        assert active == folder / 'app' and state['data'] == str(data)
        assert database.get_setting('marker') == 'migrated'
        assert not update_install.backup_path(home, data, TOKEN).exists()
    else:
        assert active == home and state is None
        assert database.get_setting('marker') == 'original'
        assert calls[-1][0] == home / desktop_update.EXE
        outcome = json.loads((home / desktop_update.STATE_DIR / 'outcome.json').read_text(encoding='utf-8'))
        diagnostic = outcome['diagnostic']
        assert diagnostic['code'] == 'update.install.failed'
        assert diagnostic['recoveryState'] == 'rolled_back'
        assert diagnostic['operationId'] == TOKEN
        assert Store(data / 'diagnostics').get(diagnostic['id']) == diagnostic


def test_install_endpoint_keeps_running_jobs(tmp_path, monkeypatch):
    home = tmp_path / 'install'
    home.mkdir()
    _key, _archive, package = release(home)
    app = create_app(str(tmp_path / 'data'), update_home=home)
    pending = app.state.desktop_update
    monkeypatch.setattr(app.state.update_status, 'available_package', lambda: ({'version': VERSION}, package))
    pending.result = {'phase': 'ready', 'version': VERSION}
    pending.package = (VERSION, package)
    pending.token = TOKEN
    with TestClient(app) as client:
        app.state.media_jobs.create('active-job')
        response = client.post('/api/settings/desktop-update/install')
        assert response.status_code == 409 and '任务' in response.json()['message']
        assert client.get('/api/settings/desktop-update').json()['phase'] == 'ready'
        assert client.post('/api/settings/desktop-update/install', headers={'Origin': 'https://example.invalid'}).status_code == 403


def test_unconfirmed_version_only_answers_health_checks(tmp_path, monkeypatch):
    trial = Event()
    app = create_app(str(tmp_path), trial_event=trial)
    recovered = Event()
    monkeypatch.setattr(app.state.analysis_supervisor, 'recover', recovered.set)
    with TestClient(app) as client:
        assert client.get('/api/health').status_code == 200
        assert client.get('/api/analysis').status_code == 503
        assert client.post('/api/settings/check-update').status_code == 503
        assert not recovered.is_set()
        trial.set()
        assert recovered.wait(3)
        assert client.get('/api/analysis').status_code == 200
