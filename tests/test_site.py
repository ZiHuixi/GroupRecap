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
    progress = []
    archive, info = site_archive(html, progress=lambda done, total: progress.append((done, total)))
    assert progress[0] == (0, info["deployedBytes"])
    assert progress[-1] == (info["deployedBytes"], info["deployedBytes"])
    assert [done for done, _ in progress] == sorted(done for done, _ in progress)
    path = tmp_path / 'site.zip'
    path.write_bytes(archive)
    with zipfile.ZipFile(path) as bundle:
        assets = [name for name in bundle.namelist() if name.startswith('assets/')]
        assert len(assets) == 1
        assert bundle.read(assets[0]) == b'RIFFtest'
        assert sum(row.file_size for row in bundle.infolist()) == info['deployedBytes']
        assert len(bundle.infolist()) == info['fileCount']
        assert info['fileCountLimit'] == 2000
        assert '文件总数须小于 2,000' in bundle.read('上传说明.txt').decode()
        assert max(row.file_size for row in bundle.infolist()) == info['largestFileBytes']
        assert 'id="report-loading"' in bundle.read('index.html').decode()
        assert '单文件须小于 209,715,200 字节，全站须小于 524,288,000 字节' in bundle.read('上传说明.txt').decode()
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


def test_budgets_apply_to_deployed_bytes_with_strict_limits():
    assert budget({'a': b'1234', 'b': b'56'}, file_limit=5, total_limit=7)['deployedBytes'] == 6
    with pytest.raises(ValueError, match='导出大小限制'):
        budget({'a': b'1234'}, file_limit=4, total_limit=6)
    with pytest.raises(ValueError, match='导出大小限制'):
        budget({'a': b'1234', 'b': b'56'}, file_limit=5, total_limit=6)


def test_site_requires_fewer_than_2000_files_by_default():
    files = {f"assets/{index}.png": b"png" for index in range(1999)}
    assert budget(files)["fileCount"] == 1999
    files["index.html"] = b"index"
    with pytest.raises(ValueError, match="实际有 2000 个文件，文件总数必须小于 2000"):
        budget(files)
    assert budget(files, file_count_limit=2001)["fileCount"] == 2000


def test_share_head_escapes_titles_and_omits_hidden_group_avatar(monkeypatch):
    from app.deliver.html import _report_head
    from app.deliver import raster_avatars

    requests = []
    avatar = 'data:image/webp;base64,UklGRg=='
    fallback = 'data:image/png;base64,dHJvcGh5'
    notice = 'data:text/plain;base64,TUlU'
    monkeypatch.setattr(raster_avatars, 'group_avatar', lambda group_id: requests.append(group_id) or avatar)
    template = ('<head><!-- report-share-identity --><!-- report-license LICENSE.txt -->'
                '<title>表情现场 · 群聊回顾</title><meta property="og:title" content="表情现场 · 群聊回顾"></head>')
    group = {'id': '1234567', 'name': '朋友 <"&">'}
    assets = {'assets/emoji/trophy.png': fallback, 'LICENSE.txt': notice}
    public = _report_head(template, {'group': group}, assets, preview=False)
    assert public.count('朋友 &lt;&quot;&amp;&quot;&gt; · 群聊回顾') == 2
    assert avatar in public and requests == ['1234567']
    files, _ = build_site(public + '<body><script>window.test=true;</script></body>')
    assert any(path.endswith('.txt') and data == b'MIT' for path, data in files.items())
    for field in ('group_name', 'group_id', 'avatar'):
        hidden = _report_head(template, {'group': group, 'privacy': {'hide': [field]}}, assets, preview=False)
        assert fallback in hidden and avatar not in hidden
        if field == 'group_name':
            assert '朋友' not in hidden
    assert requests == ['1234567']
