import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.declare.avatars import remote_avatar
from app.declare.analysis import validate_analysis
from app.view.addressing import addressed
from app.server import create_app
from tests._helpers import leaderboard_fixture, write_export, site_scripts, confirm_text_review


@pytest.mark.parametrize('source', ['api', 'auto'])
def test_remote_avatars_stay_remote_except_explicit_poster_assets(tmp_path, monkeypatch, source):
    monkeypatch.setattr('urllib.request.urlopen', lambda *a, **k: pytest.fail('Server must not download API avatars'))
    prepared = []
    def poster_avatar(url):
        prepared.append(url)
        return 'data:image/webp;base64,YXZhdGFy'
    monkeypatch.setattr('app.deliver.raster_avatars.fetch_avatar', poster_avatar)
    folder = tmp_path / 'source'
    folder.mkdir()
    raw = write_export(folder, leaderboard_fixture()).read_bytes()
    root = tmp_path / 'data'
    with TestClient(create_app(str(root))) as client:
        response = client.post('/api/analysis/sync', files={'file': ('qce.json', raw)}, data={'avatar_source': source})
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
        assert data['avatars'] == {row['pid']: row['avatarUrl'] for row in snapshot['roster']}
        assert 0 < len(data['media']['rasterAvatars']) <= len(snapshot['roster'])
        import zipfile
        with zipfile.ZipFile(result.json()['path']) as archive:
            # Theme illustrations may be bundled; remote user avatars never are.
            assert not any(name.endswith('.webp') for name in archive.namelist())
        shared = client.post(f'/api/analysis/{identity}/exports', json={'privacy': {'mode': 'share'}})
        assert shared.status_code == 200, shared.text
        shared_data = json.loads(re.search(r'window\.__REPORT_DATA__ = (.*?);\n', site_scripts(shared.json()['path'])).group(1))
        assert shared_data['avatars'] == data['avatars']
        assert shared_data['media']['rasterAvatars']
        requested = len(prepared)
        for privacy in [{'mode': 'share', 'hide': ['uin', 'avatar']}, {'mode': 'public'}]:
            hidden = client.post(f'/api/analysis/{identity}/exports', json={'privacy': privacy})
            assert hidden.status_code == 200, hidden.text
            delivered = json.loads(re.search(r'window\.__REPORT_DATA__ = (.*?);\n', site_scripts(hidden.json()['path'])).group(1))
            assert not delivered['avatars'] and all('avatarUrl' not in row for row in delivered['roster'])
            assert not delivered['media'].get('rasterAvatars')
            assert len(prepared) == requested
        # Both anonymous member views must strip URLs which disclose the account.
        for address in ['key', 'hmac']:
            anonymous = addressed(snapshot, address=address, hmac_key='local-secret')
            assert all('avatarUrl' not in row for row in anonymous['roster'])
            validate_analysis(anonymous)


def test_remote_addresses_are_constrained_and_not_capped_at_300():
    assert all(remote_avatar(str(10000000 + index)) for index in range(2000))
    for invalid in ['', 'alias', '123&extra=1', '12345/evil', 'https://example.com', '1234']:
        assert remote_avatar(invalid) == ''
    snapshot = json.loads(Path('templates/_toolkit/dataset/analysis.json').read_text(encoding='utf8'))
    snapshot['roster'][0]['avatarUrl'] = 'https://example.com/track'
    with pytest.raises(ValueError, match='remote avatar'):
        validate_analysis(snapshot)
