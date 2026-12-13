import base64
import gzip
import json
import zipfile

import pytest

from app.deliver.site import archive_preview, build_site, budget, site_archive
from tests._helpers import site_scripts


def test_site_stores_woff2_without_recompressing_report_fonts(tmp_path):
    font = b'wOF2' + bytes(range(256))
    uri = 'data:font/woff2;base64,' + base64.b64encode(font).decode()
    archive, info = site_archive(f'<body><script>window.font="{uri}"</script></body>')
    path = tmp_path / 'fonts.zip'
    path.write_bytes(archive)
    with zipfile.ZipFile(path) as bundle:
        entry, = [row for row in bundle.infolist() if row.filename.endswith('.woff2')]
        assert entry.compress_type == zipfile.ZIP_STORED
        assert bundle.read(entry) == font
        assert bundle.getinfo('report-001.js').compress_type == zipfile.ZIP_DEFLATED
        assert info['zipBytes'] == len(archive)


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


def test_archive_preview_inlines_styles_scripts_and_combined_media():
    font = 'data:font/woff2;base64,d09GMg=='
    pictures = ['data:image/png;base64,' + base64.b64encode(bytes([i])).decode() for i in range(10)]
    html = f'<head><style>body{{src:url({font})}}</style></head><body><script>window.images={json.dumps(pictures)}</script></body>'
    for limit in (9, 2000):
        data, _ = site_archive(html, file_count_limit=limit)
        preview = archive_preview(data)
        assert font in preview and '<script src=' not in preview and 'href="./report.css"' not in preview
        assert preview.count('window.__REPORT_ADD_MEDIA__("./assets/') == len(pictures)
        assert preview.index('__REPORT_CHUNKS__[0]') < preview.index('var chunks=')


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


def _media_uri(mime, data):
    return f'data:{mime};base64,' + base64.b64encode(data).decode('ascii')


def test_site_actively_folds_resources_to_fit_default_count(tmp_path):
    import re
    from io import BytesIO

    images = [f'image-{i}'.encode() for i in range(2010)]
    direct = _media_uri('image/png', images[0])
    sources = [_media_uri('image/png', image) for image in images]
    document = ('<html><head><link rel="icon" href="' + direct + '"></head><body><script>window.images='
                + json.dumps(sources) + ';</script></body></html>')
    data, info = site_archive(document)
    assert (data, info) == site_archive(document)
    assert info['fileCount'] == 1999
    assert info['optimization']['before']['fileCount'] == 2014
    assert info['optimization']['mergedAssets'] == 16
    assert info['optimization']['compressedImages'] == 0
    assert info['zipBytes'] == len(data)
    with zipfile.ZipFile(BytesIO(data)) as bundle:
        names = bundle.namelist()
        assert len(names) == 1999
        remaining = {bundle.read(name) for name in names if name.startswith('assets/')}
        packed = b''.join(bundle.read(name) for name in names if name.startswith('media-'))
        merged = {base64.b64decode(encoded) for encoded in re.findall(rb',"([a-zA-Z0-9+/=]+)"\);', packed)}
        assert images[0] in remaining and images[0] not in merged
        assert set(images) == remaining | merged
        assert not remaining & merged
        assert sum(row.file_size for row in bundle.infolist()) == info['deployedBytes']
    target = tmp_path / 'report.zip'
    target.write_bytes(data)
    assert site_scripts(target).count('./assets/') == len(images)


def test_bundles_respect_single_file_threshold_and_optimization_can_be_cancelled():
    from io import BytesIO
    from app.deliver.export_jobs import ExportCancelled

    sources = [_media_uri('image/png', bytes([i]) * 1200) for i in range(15)]
    document = '<body><script>window.images=' + json.dumps(sources) + ';</script></body>'
    archive, info = site_archive(document, file_limit=5100, file_count_limit=12)
    with zipfile.ZipFile(BytesIO(archive)) as bundle:
        packs = [row for row in bundle.infolist() if row.filename.startswith('media-')]
        assert len(packs) > 1 and all(row.file_size < 5100 for row in packs)
        assert info['fileCount'] < 12

    def cancel(stage, progress):
        if stage == 'optimize':
            raise ExportCancelled

    with pytest.raises(ExportCancelled):
        site_archive(document, file_count_limit=12, update=cancel)


@pytest.mark.parametrize(('cap', 'metric'), [('file_limit', 'largestFileBytes'),
                                             ('total_limit', 'deployedBytes'), ('zip_limit', 'zipBytes')])
def test_site_compresses_images_only_when_needed_to_pass_measured_budgets(cap, metric):
    from io import BytesIO
    from random import Random
    from PIL import Image
    from app.deliver.site import SiteBudgetError

    size = (192, 128)
    image = Image.frombytes('RGBA', size, Random(87).randbytes(size[0] * size[1] * 4))
    original = BytesIO()
    image.save(original, format='PNG')
    document = '<body><script>window.image="' + _media_uri('image/png', original.getvalue()) + '";</script></body>'
    _, baseline = site_archive(document)
    assert 'optimization' not in baseline
    limit = baseline[metric] - (128 if cap == "total_limit" else 0)
    with pytest.raises(SiteBudgetError) as rejected:
        site_archive(document, compress_images=False, **{cap: limit})
    assert rejected.value.info[metric] >= limit
    data, info = site_archive(document, **{cap: limit})
    assert info[metric] < limit
    assert info['optimization']['compressedImages'] == 1
    with zipfile.ZipFile(BytesIO(data)) as bundle:
        assets = [name for name in bundle.namelist() if name.startswith('assets/')]
        assert len(assets) == 1 and assets[0].endswith('.webp')
        with Image.open(BytesIO(bundle.read(assets[0]))) as deployed:
            assert deployed.size == image.size
            assert deployed.getchannel('A').tobytes() == image.getchannel('A').tobytes()


def test_site_compresses_animated_images_without_dropping_frames():
    from io import BytesIO
    from random import Random
    from PIL import Image, ImageSequence

    size = (192, 128)
    rng = Random(248)
    frames = [Image.frombytes('RGB', size, rng.randbytes(size[0] * size[1] * 3)) for _ in range(3)]
    original = BytesIO()
    durations = [70, 120, 190]
    frames[0].save(original, format='GIF', save_all=True, append_images=frames[1:], duration=durations, loop=0)
    document = '<body><script>window.image="' + _media_uri('image/gif', original.getvalue()) + '";</script></body>'
    data, info = site_archive(document, file_limit=len(original.getvalue()))
    assert info['optimization']['compressedImages'] == 1
    with zipfile.ZipFile(BytesIO(data)) as bundle:
        name = next(name for name in bundle.namelist() if name.startswith('assets/'))
        with Image.open(BytesIO(bundle.read(name))) as deployed:
            assert deployed.n_frames == 3 and deployed.info['loop'] == 0
            actual = []
            for frame in ImageSequence.Iterator(deployed):
                frame.load()
                actual.append(frame.info['duration'])
            assert actual == durations
