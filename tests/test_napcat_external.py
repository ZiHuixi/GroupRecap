"""Tests for external NapCat bridge mode, media path mapping, and non-Windows compatibility."""
from __future__ import annotations

from hashlib import md5
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
import json
from pathlib import Path
import threading
from types import SimpleNamespace

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from app.napcat import bridge
from app.napcat.client import Client
from app.napcat.media import accept_image, fetch as fetch_media, local_path, prefetch_originals
from app.napcat.runtime import Runtime
from app.providers.napcat import NapCatMediaAdapter
from app.server import create_app


def _make_jpeg(size=(80, 60), color='red') -> bytes:
    buf = BytesIO()
    Image.new('RGB', size, color).save(buf, format='JPEG')
    return buf.getvalue()


class _BridgeServer:
    """Minimal HTTP server implementing the GroupRecap NapCat v1 bridge protocol."""

    def __init__(self, token: str, *, account=None, groups=None, image_path=''):
        self.token = token
        self.account = account if account is not None else {'uin': '12345', 'nick': 'DockerQQ', 'online': True}
        self.groups = groups if groups is not None else [{'groupCode': '456', 'groupName': '跨平台测试群', 'memberCount': 9}]
        self.image_path = image_path
        self.requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def _send(self, code, payload):
                raw = json.dumps(payload).encode('utf-8')
                self.send_response(code)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _check_auth(self):
                if self.headers.get('Authorization') != f'Bearer {outer.token}' or self.headers.get('Origin'):
                    self._send(403, {'error': 'unauthorized'})
                    return False
                return True

            def do_GET(self):
                if not self._check_auth():
                    return
                if self.path == '/status':
                    self._send(200, {
                        'service': 'groupreport-napcat',
                        'protocol': 1,
                        'account': outer.account,
                        'busy': False,
                        'capabilities': {'history': True, 'images': True},
                    })
                else:
                    self._send(404, {'error': 'not_found'})

            def do_POST(self):
                if not self._check_auth():
                    return
                length = int(self.headers.get('Content-Length') or 0)
                body = json.loads(self.rfile.read(length).decode('utf-8')) if length else {}
                outer.requests.append(body)
                if body.get('op') == 'groups':
                    self._send(200, {'result': outer.groups})
                elif body.get('op') == 'image':
                    self._send(200, {
                        'result': {
                            'url': '',
                            'path': outer.image_path,
                            'binding': {
                                'account': str(body['account']),
                                'group': str(body['group']),
                                'message': str(body['message']),
                                'element': '9001',
                                'md5': body['md5'],
                            },
                            'picture': {
                                'md5HexStr': body['md5'],
                                'picType': 1000,
                                'picWidth': 80,
                                'picHeight': 60,
                            },
                        }
                    })
                else:
                    self._send(502, {'error': 'unsupported_operation'})

        self.httpd = HTTPServer(('127.0.0.1', 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)


def test_host_port_token_and_mapping_validation(tmp_path):
    assert bridge.validate_host('127.0.0.1') == ('127.0.0.1', True)
    assert bridge.validate_host('localhost') == ('localhost', True)
    assert bridge.validate_host('[::1]') == ('::1', True)
    assert bridge.validate_host('192.168.1.20') == ('192.168.1.20', False)
    assert bridge.validate_host('host.docker.internal') == ('host.docker.internal', False)
    assert bridge.validate_host('napcat') == ('napcat', False)

    for bad_host in ('', '0.0.0.0', '8.8.8.8', 'example.com', 'http://127.0.0.1', '127.0.0.1/path', 'user@127.0.0.1'):
        with pytest.raises(ValueError):
            bridge.validate_host(bad_host)

    assert bridge.validate_listen_host('') == '0.0.0.0'
    assert bridge.validate_listen_host('127.0.0.1') == '127.0.0.1'
    with pytest.raises(ValueError):
        bridge.validate_listen_host('8.8.8.8')

    assert bridge.validate_port(18980) == 18980
    assert bridge.validate_port('18980') == 18980
    for bad_port in (0, 65536, -1, True, 'abc', ''):
        with pytest.raises(ValueError):
            bridge.validate_port(bad_port)

    valid_token = 'a' * 64
    assert bridge.validate_token(valid_token.upper()) == valid_token
    with pytest.raises(ValueError):
        bridge.validate_token('short')

    host_dir = tmp_path / 'qq-data'
    host_dir.mkdir()
    mappings = bridge.validate_media_mappings([
        {'container': '/app/.config/QQ/', 'host': str(host_dir)},
        {'container': '', 'host': ''},
    ])
    assert mappings == [{'container': '/app/.config/QQ', 'host': str(host_dir)}]

    for bad in (
        [{'container': '/', 'host': str(host_dir)}],
        [{'container': '/app/../etc', 'host': str(host_dir)}],
        [{'container': 'relative/path', 'host': str(host_dir)}],
        [{'container': '/app/.config/QQ', 'host': 'relative/host'}],
        [{'container': '/app/.config/QQ', 'host': ''}],
        [
            {'container': '/app/.config/QQ', 'host': str(host_dir)},
            {'container': '/app/.config/QQ/', 'host': str(host_dir)},
        ],
    ):
        with pytest.raises(ValueError):
            bridge.validate_media_mappings(bad)


def test_non_windows_defaults_to_external_and_blocks_managed_mode(tmp_path, monkeypatch):
    monkeypatch.setattr(bridge, 'managed_supported', lambda: False)
    root = tmp_path / 'napcat'
    assert bridge.managed_supported() is False
    assert bridge.default_mode() == 'external'
    cfg = bridge.load_config(root)
    assert cfg['mode'] == 'external'
    with pytest.raises(ValueError, match='仅支持 Windows'):
        bridge.save_config(root, {'mode': 'managed'})

    runtime = Runtime(SimpleNamespace(root=tmp_path))
    try:
        status = runtime.status()
        assert status['mode'] == 'external'
        assert status['managedSupported'] is False
        assert status['prepared'] is False
        assert status['connected'] is False
        with pytest.raises(ValueError, match='外部 NapCat'):
            runtime.start()
    finally:
        runtime.close()


def test_external_bridge_api_roundtrip_and_plugin_export(tmp_path):
    token = 'c' * 64
    qq_host = tmp_path / 'qq-mount'
    qq_host.mkdir()
    with _BridgeServer(token) as srv:
        app = create_app(data_dir=str(tmp_path / 'data'))
        with TestClient(app) as client:
            res = client.post('/api/napcat/bridge', json={
                'mode': 'external',
                'host': '127.0.0.1',
                'port': srv.port,
                'listenHost': '0.0.0.0',
                'token': token,
                'mediaMappings': [{'container': '/app/.config/QQ', 'host': str(qq_host)}],
            })
            assert res.status_code == 200, res.text
            body = res.json()
            assert body['mode'] == 'external'
            assert body['prepared'] is True
            assert body['connected'] is True
            assert body['account']['uin'] == '12345'
            assert body['external']['tokenConfigured'] is True
            assert token not in json.dumps(body['external'])
            assert body['external']['pluginExported'] is True

            # Exported plugin directory contains valid files and bridge.json
            plugin_dir = Path(body['external']['pluginDir'])
            assert (plugin_dir / 'package.json').is_file()
            assert (plugin_dir / 'index.mjs').is_file()
            exported_bridge = json.loads((plugin_dir / 'bridge.json').read_text(encoding='utf-8'))
            assert exported_bridge == {'token': token, 'host': '0.0.0.0', 'port': srv.port}

            # Status endpoint hides raw token; explicit setup endpoint provides compose snippet
            status_body = client.get('/api/napcat/status').json()
            assert status_body['connected'] is True
            assert token not in json.dumps(status_body)

            setup = client.get('/api/napcat/external/plugin').json()
            assert setup['bridgeJson']['token'] == token
            assert f'127.0.0.1:{srv.port}:{srv.port}' in setup['dockerComposeExample']
            assert f'{qq_host}:/app/.config/QQ\n' in setup['dockerComposeExample']
            assert ':ro' in setup['dockerComposeExample']

            # Groups query goes through external bridge
            groups = client.get('/api/napcat/groups').json()
            assert len(groups) == 1 and groups[0]['id'] == '456'

            # Managed start is rejected in external mode
            start_res = client.post('/api/napcat/start')
            assert start_res.status_code == 400

            # Media connection adapter reports ready for matching account
            fake_export = SimpleNamespace(meta=SimpleNamespace(raw={'account': '12345'}))
            conn = NapCatMediaAdapter().connection_state(app.state, fake_export)
            assert conn.state == 'ready' and '外部 NapCat' in conn.message


def test_media_path_mapping_and_security_boundaries(tmp_path):
    host_root = tmp_path / 'qq-host'
    ori_dir = host_root / 'nt_qq_abc' / 'nt_data' / 'Pic' / '2026-01' / 'Ori'
    ori_dir.mkdir(parents=True)
    data = _make_jpeg()
    digest = md5(data).hexdigest()
    image_file = ori_dir / f'{digest}.jpg'
    image_file.write_bytes(data)

    # Also create a sibling directory that shares string prefix to verify segment boundary
    sibling = tmp_path / 'qq-host2'
    sibling.mkdir()

    mappings = [{'container': '/app/.config/QQ', 'host': str(host_root)}]
    container_file = f'/app/.config/QQ/nt_qq_abc/nt_data/Pic/2026-01/Ori/{digest}.jpg'
    mapped = local_path(container_file, mappings=mappings)
    assert mapped == image_file.resolve()

    # Segment boundary: /app/.config/QQ2/... must NOT match /app/.config/QQ
    assert bridge.map_media_path('/app/.config/QQ2/a.jpg', mappings) is None

    # Path traversal is rejected
    with pytest.raises(ValueError, match='非法目录跳转'):
        bridge.map_media_path('/app/.config/QQ/../../etc/passwd', mappings)

    # Static re-encoded image check works with mapped container paths and still rejects thumbnails
    reencoded_key = 'e' * 32
    reencoded_file = ori_dir / f'{reencoded_key}.jpg'
    reencoded_file.write_bytes(data)
    container_ori = f'/app/.config/QQ/nt_qq_abc/nt_data/Pic/2026-01/Ori/{reencoded_key}.jpg'
    pic = {'picType': 1000, 'picWidth': 80, 'picHeight': 60, 'thumbPath': {'0': container_ori}}
    assert accept_image(data, reencoded_key, pic, source=container_ori, mappings=mappings) == 'reencoded'

    bad_pic = {'picType': 1000, 'picWidth': 80, 'picHeight': 60, 'thumbPath': {'1': container_ori}}
    with pytest.raises(ValueError, match='缩略图'):
        accept_image(data, reencoded_key, bad_pic, source=container_ori, mappings=mappings)


def test_prefetch_and_native_download_use_mapped_container_media_paths(tmp_path, monkeypatch):
    from app.napcat import media as napcat_media
    host_root = tmp_path / 'qq-host'
    ori_dir = host_root / 'nt_data' / 'Pic' / '2026-01' / 'Ori'
    ori_dir.mkdir(parents=True)

    # Image 1: already present in container's mounted directory (picked up by prefetch_originals)
    data1 = _make_jpeg(color='blue')
    key1 = md5(data1).hexdigest()
    (ori_dir / f'{key1}.jpg').write_bytes(data1)
    container1 = f'/app/.config/QQ/nt_data/Pic/2026-01/Ori/{key1}.jpg'

    # Image 2: returned by external NapCat's downloadMedia as a container path (picked up by fetch -> native)
    data2 = _make_jpeg(color='green')
    key2 = md5(data2).hexdigest()
    (ori_dir / f'{key2}.jpg').write_bytes(data2)
    container2 = f'/app/.config/QQ/nt_data/Pic/2026-01/Ori/{key2}.jpg'

    mappings = [{'container': '/app/.config/QQ', 'host': str(host_root)}]

    class OfflineCdn:
        def acquire(self, *args, **kwargs):
            raise ValueError('cdn unavailable')

        def original(self, *args, **kwargs):
            raise ValueError('cdn unavailable')

        def close(self):
            return None

    monkeypatch.setattr(napcat_media.cdn, 'Client', OfflineCdn)

    class FakeMessages:
        def media_candidates(self, limit, stopped):
            return [key1]

        def media(self, keys, limit=6):
            mapping = {
                key1: [('1001', {'sourcePath': container1, 'md5HexStr': key1, 'picType': 1000, 'picWidth': 80, 'picHeight': 60})],
                key2: [('1002', {'md5HexStr': key2, 'picType': 1000, 'picWidth': 80, 'picHeight': 60})],
            }
            return {k: mapping.get(k, []) for k in keys}

        def media_occurrences(self, key):
            return iter(())

    export = SimpleNamespace(
        meta=SimpleNamespace(raw={'account': '12345'}),
        chat_info=SimpleNamespace(group_id='456'),
        messages=FakeMessages(),
    )

    # 1. prefetch_originals maps container1 -> host_root and populates cache
    cache_dir = tmp_path / 'cache' / 'napcat-media'
    prefetched = prefetch_originals(export, cache_dir, threading.Event(), limit=10, seconds=5, mappings=mappings)
    assert prefetched['ready'] == 1
    assert (cache_dir / f'{key1}.bin').read_bytes() == data1

    # 2. media.fetch downloads key2 through external NapCat bridge and maps returned container path
    token = 'd' * 64
    with _BridgeServer(token, image_path=container2) as srv:
        data_root = tmp_path / 'data'
        paths = SimpleNamespace(
            root=data_root,
            cache=data_root / 'cache',
            assets=data_root / 'assets',
            media=data_root / 'media',
        )
        for folder in (paths.root, paths.cache, paths.assets, paths.media):
            folder.mkdir(parents=True, exist_ok=True)
        bridge.save_config(data_root / 'napcat', {
            'mode': 'external',
            'host': '127.0.0.1',
            'port': srv.port,
            'listenHost': '0.0.0.0',
            'token': token,
            'mediaMappings': mappings,
        })
        snapshot = {'analysisId': 'a' * 32, 'provenance': {'uploadId': 'u1'}}
        job = SimpleNamespace(
            analysis_id=snapshot['analysisId'],
            cancel_flag=threading.Event(),
            progress=0.0,
            message='',
            stage='running',
        )
        selected = {'selected': [key2], 'options': {'edge': 256}}
        result = fetch_media(paths, snapshot, selected, export, job)
        assert result['ready'] == 1
        assert (paths.cache / 'napcat-media' / f'{key2}.bin').read_bytes() == data2


def test_wechat_windows_only_helpers_degrade_safely_on_non_windows(monkeypatch):
    from app.wechat import discovery, keys, keystore

    monkeypatch.setattr(discovery, 'winreg', None)
    assert discovery._reg_value(r'Software\Tencent\Weixin', 'InstallPath') is None

    monkeypatch.setattr(keys, '_kernel32', None)
    monkeypatch.setattr(keys, '_advapi32', None)
    monkeypatch.setattr(keys.sys, 'platform', 'darwin')
    assert keys.enable_debug_privilege() is False
    assert keys.client_processes() == []
    with pytest.raises(keys.KeyRecoveryError, match='仅支持 Windows'):
        keys.KeyRecoverer({'salt': b'\x00' * 4096}).recover()

    monkeypatch.setattr(keystore, '_crypt32', None)
    with pytest.raises(keystore.KeystoreError, match='仅支持 Windows'):
        keystore.protect(b'secret')
    with pytest.raises(keystore.KeystoreError, match='仅支持 Windows'):
        keystore.unprotect(b'secret')
