import base64
import io
import json
import re
import warnings
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.declare.avatars import remote_avatar
from app.declare.analysis import validate_analysis
from app.deliver.assets import _encode_image, image_color_mode
from app.server import create_app
from tests.fixture_messages import analyze_fixture
from tests._helpers import leaderboard_fixture, write_export, site_scripts, confirm_text_review


def test_palette_alpha_is_preserved_before_preparing_avatars():
    palette = Image.new('P', (16, 16), color=0)
    palette.putpalette([255, 0, 0, 0, 0, 255] + [0] * (256 * 3 - 6))
    palette.paste(1, (8, 0, 16, 16))
    source = io.BytesIO()
    palette.save(source, 'PNG', transparency=bytes([0, 255]))
    with warnings.catch_warnings():
        warnings.simplefilter('error', UserWarning)
        with Image.open(source) as original:
            converted = image_color_mode(original)
            assert converted.getpixel((0, 0))[3] == 0
            assert converted.getpixel((15, 0))[3] == 255
        encoded = _encode_image(source.getvalue())
        assert encoded is not None
    with Image.open(io.BytesIO(encoded[0])) as avatar:
        assert min(avatar.getpixel((0, 0))) >= 245


def test_report_and_poster_reuse_cached_avatars(tmp_path, monkeypatch):
    monkeypatch.setattr('urllib.request.urlopen', lambda *a, **k: pytest.fail('Server must not download API avatars'))
    monkeypatch.setattr('app.deliver.raster_avatars.group_avatar', lambda _: None)
    prepared = []
    image = io.BytesIO()
    Image.new('RGB', (256, 256), 'red').save(image, 'WEBP')
    uri = 'data:image/webp;base64,' + base64.b64encode(image.getvalue()).decode('ascii')
    def poster_avatar(url, http):
        prepared.append(url)
        return uri
    monkeypatch.setattr('app.deliver.raster_avatars.fetch_poster_avatar', poster_avatar)
    folder = tmp_path / 'source'
    folder.mkdir()
    raw = write_export(folder, leaderboard_fixture()).read_bytes()
    root = tmp_path / 'data'
    with TestClient(create_app(str(root))) as client:
        response = analyze_fixture(client, raw)
        assert response.status_code == 200, response.text
        snapshot = response.json()
        for row in snapshot['roster']:
            assert row['avatarUrl'] == remote_avatar(row['address'])
            assert 'avatarRef' not in row
        identity = snapshot['analysisId']
        assert not list((root / 'assets').rglob('*.webp'))
        child = client.post(f'/api/analysis/{identity}/reanalyze', json={'changes': {'time.night': {'night.start_hour': 1}}})
        assert child.status_code == 200, child.text
        assert [r['avatarUrl'] for r in child.json()['roster']] == [r['avatarUrl'] for r in snapshot['roster']]
        assert not prepared  # Analysis/reanalysis still only publish remote URLs.
        confirm_text_review(client, identity)
        result = client.post(f'/api/analysis/{identity}/exports', json={})
        assert result.status_code == 200, result.text
        code = site_scripts(result.json()['path'])
        data = json.loads(re.search(r'window\.__REPORT_DATA__ = (.*?);\n', code).group(1))
        assert data['avatars'] == {}
        assert set(data['media']['rasterAvatars']) == {row['pid'] for row in snapshot['roster']}
        assert 'q1.qlogo.cn' not in json.dumps(data)
        import zipfile
        with zipfile.ZipFile(result.json()['path']) as archive:
            # Both consumers share the thumbnails in the report payload.
            assert all(archive.read(name) != image.getvalue() for name in archive.namelist() if name.endswith('.webp'))
        requested = len(prepared)
        shared = client.post(f'/api/analysis/{identity}/exports', json={'privacy': {'mode': 'share'}})
        assert shared.status_code == 200, shared.text
        shared_data = json.loads(re.search(r'window\.__REPORT_DATA__ = (.*?);\n', site_scripts(shared.json()['path'])).group(1))
        assert shared_data['avatars'] == data['avatars']
        assert shared_data['media']['rasterAvatars']
        assert len(prepared) == requested
        for privacy in [{'mode': 'share', 'hide': ['uin', 'avatar']}, {'mode': 'public'}]:
            hidden = client.post(f'/api/analysis/{identity}/exports', json={'privacy': privacy})
            assert hidden.status_code == 200, hidden.text
            delivered = json.loads(re.search(r'window\.__REPORT_DATA__ = (.*?);\n', site_scripts(hidden.json()['path'])).group(1))
            assert not delivered['avatars'] and all('avatarUrl' not in row for row in delivered['roster'])
            assert not delivered['media'].get('rasterAvatars')
            assert len(prepared) == requested


def test_remote_addresses_are_constrained_and_not_capped_at_300():
    assert all(remote_avatar(str(10000000 + index)) for index in range(2000))
    for invalid in ['', 'alias', '123&extra=1', '12345/evil', 'https://example.com', '1234']:
        assert remote_avatar(invalid) == ''
    snapshot = json.loads(Path('templates/_toolkit/dataset/analysis.json').read_text(encoding='utf8'))
    snapshot['roster'][0]['avatarUrl'] = 'https://example.com/track'
    with pytest.raises(ValueError, match='remote avatar'):
        validate_analysis(snapshot)
