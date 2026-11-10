import base64
import gzip
import json
import zipfile

import pytest

from app.deliver.site import build_site, budget, site_archive
from tests._helpers import site_scripts


def test_site_preserves_scripts_and_deduplicates_binary_media(tmp_path):
    avatar = 'data:image/webp;base64,' + base64.b64encode(b'RIFFtest').decode()
    code = 'window.test=' + json.dumps({'text': '你好 </script> \u2028', 'a': avatar, 'b': avatar}).replace('</', '<\\/') + ';'
    html = '<html><head><style>body{color:red}</style></head><body class="report"><script>' + code + '</script></body></html>'
    archive, info = site_archive(html)
    path = tmp_path / 'site.zip'
    path.write_bytes(archive)
    with zipfile.ZipFile(path) as bundle:
        assets = [name for name in bundle.namelist() if name.startswith('assets/')]
        assert len(assets) == 1
        assert bundle.read(assets[0]) == b'RIFFtest'
        assert sum(row.file_size for row in bundle.infolist()) == info['deployedBytes']
        assert max(row.file_size for row in bundle.infolist()) == info['largestFileBytes']
        assert 'id="report-loading"' in bundle.read('index.html').decode()
        assert all(not name.startswith(('/', '..')) for name in bundle.namelist())
    decoded = site_scripts(path)
    assert avatar not in decoded
    assert decoded == code.replace(avatar, './' + assets[0])


def test_transport_chunks_round_trip_beyond_one_part(monkeypatch):
    import app.deliver.site as site
    monkeypatch.setattr(site, 'CHUNK_BYTES', 64)
    files, info = build_site('<body><script>window.x=' + json.dumps(list(range(500))) + ';</script></body>')
    parts = sorted(name for name in files if name.startswith('report-'))
    assert len(parts) > 1
    assert all(len(files[name]) < 110 for name in parts)
    packed = ''.join(json.loads(files[name].decode().split('=', 1)[1][:-1]) for name in parts)
    assert json.loads(gzip.decompress(base64.b64decode(packed)))[0].startswith('window.x=')


def test_budgets_apply_to_deployed_bytes_with_inclusive_limits():
    assert budget({'a': b'1234', 'b': b'56'}, file_limit=4, total_limit=6)['deployedBytes'] == 6
    with pytest.raises(ValueError, match='Drop'):
        budget({'a': b'12345'}, file_limit=4, total_limit=6)
    with pytest.raises(ValueError, match='Drop'):
        budget({'a': b'1234', 'b': b'567'}, file_limit=4, total_limit=6)
