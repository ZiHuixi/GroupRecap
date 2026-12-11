import base64
from collections import OrderedDict
import io
from contextlib import nullcontext

import pytest
from PIL import Image
import httpx

from app.compose.manifest import normalize_manifest, LayoutError
from app.deliver import raster_avatars
from app.deliver.raster_avatars import AvatarCache, prepare, fetch_avatar


@pytest.fixture(autouse=True)
def isolated_avatar_cache(monkeypatch):
    monkeypatch.setattr(raster_avatars, '_cache', OrderedDict())


def fixture():
    people = [{'pid': str(i), 'avatarUrl': f'https://q1.qlogo.cn/g?b=qq&nk={10000+i}&s=140'} for i in range(5)]
    analysis = {'roster': people, 'addressing': 'uin', 'privacy': {'hide': []}}
    rows = [{'key': r['pid'], 'rank': i+1} for i, r in enumerate(people)]
    layout = {'scenes': [{'modules': [{'source': 'msg.count::main', 'payload': {'rows': rows}}]}]}
    manifest = {'rasterAvatars': [{'source': 'msg.count::main', 'limit': 3}]}
    return analysis, layout, manifest


def test_only_explicit_published_top_members_are_prepared(monkeypatch):
    a, l, m = fixture(); called = []
    def download(url, client):
        called.append(url)
        return 'data:image/webp;base64,YXZhdGFy'
    monkeypatch.setattr('app.deliver.raster_avatars.fetch_avatar', download)
    result = prepare(a, l, m, {})
    assert set(result) == {'0', '1', '2'}
    assert set(called) == {p['avatarUrl'] for p in a['roster'][:3]}
    assert result['0'] == {'mime': 'image/webp', 'base64': 'YXZhdGFy'}
    assert prepare(a, l, {}, {}) == {}
    called.clear()
    assert prepare(a, {'scenes': []}, m, {}) == {}
    assert not called


@pytest.mark.parametrize('hidden,address', [(['avatar'], 'uin'), (['uin'], 'uin'), ([], 'key'), ([], 'hmac')])
def test_hidden_or_anonymous_identity_never_downloads(monkeypatch, hidden, address):
    a, l, m = fixture(); a['privacy']['hide'] = hidden; a['addressing'] = address
    monkeypatch.setattr('app.deliver.raster_avatars.fetch_avatar', lambda u: pytest.fail('No network allowed'))
    assert prepare(a, l, m, {}) == {}


def test_existing_inline_images_and_failed_downloads(monkeypatch):
    a, l, m = fixture(); calls = []
    def fail(url, client): calls.append(url); return None
    monkeypatch.setattr('app.deliver.raster_avatars.fetch_avatar', fail)
    result = prepare(a, l, m, {'0': 'data:image/png;base64,YXZhdGFy'})
    assert result == {'0': {'mime': 'image/png', 'base64': 'YXZhdGFy'}}
    assert len(calls) == 2


def test_personal_poster_prepares_published_roster_and_deduplicates(monkeypatch):
    a, l, m = fixture(); m['rasterAvatars'].append({'scope': 'person'}); m['personalPlan'] = [{}]
    calls = []
    def download(url, client): calls.append(url); return 'data:image/webp;base64,YXZhdGFy'
    monkeypatch.setattr('app.deliver.raster_avatars.fetch_poster_avatar', download)
    assert set(prepare(a, l, m, {})) == {r['pid'] for r in a['roster']}
    assert len(calls) == len(a['roster'])


def test_fetch_rejects_untrusted_urls_redirects_and_corrupt_bytes(monkeypatch):
    def response(method, url, **kwargs):
        assert kwargs['follow_redirects'] is False
        return nullcontext(httpx.Response(302, headers={'location': 'http://127.0.0.1/private'}))
    monkeypatch.setattr(httpx, 'stream', response)
    assert fetch_avatar('http://127.0.0.1/a') is None
    assert fetch_avatar('https://q1.qlogo.cn/g?b=qq&nk=10001&s=140') is None
    monkeypatch.setattr(httpx, 'stream', lambda *a, **k: nullcontext(httpx.Response(200, content=b'not an image')))
    assert fetch_avatar('https://q1.qlogo.cn/g?b=qq&nk=10001&s=140') is None


def test_fetch_converts_image_to_small_webp(monkeypatch):
    raw = io.BytesIO(); Image.new('RGB', (140, 140), 'red').save(raw, 'PNG')
    monkeypatch.setattr(httpx, 'stream', lambda *a, **k: nullcontext(httpx.Response(200, content=raw.getvalue())))
    uri = fetch_avatar('https://q1.qlogo.cn/g?b=qq&nk=10001&s=140')
    assert uri.startswith('data:image/webp;base64,')
    image = Image.open(io.BytesIO(base64.b64decode(uri.split(',', 1)[1])))
    assert image.size == (96, 96)


def test_personal_poster_cache_keeps_larger_image_and_falls_back(tmp_path):
    url = 'https://q1.qlogo.cn/g?b=qq&nk=54321&s=140'
    second_url = 'https://q1.qlogo.cn/g?b=qq&nk=54322&s=140'
    requests = []

    def download(request):
        size = int(request.url.params['s'])
        requests.append(size)
        raw = io.BytesIO()
        Image.new('RGB', (size, size), 'red').save(raw, 'PNG')
        return httpx.Response(200, content=raw.getvalue())

    def dimensions(uri):
        with Image.open(io.BytesIO(base64.b64decode(uri.split(',', 1)[1]))) as image:
            return image.size

    cache = AvatarCache(tmp_path)
    with httpx.Client(transport=httpx.MockTransport(download)) as client:
        assert dimensions(cache.fetch(url, client)) == (96, 96)
        assert dimensions(cache.fetch_poster(url, client)) == (256, 256)
        assert dimensions(cache.fetch(second_url, client)) == (96, 96)
    assert requests == [140, 640, 140]
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(503))) as client:
        assert dimensions(AvatarCache(tmp_path).fetch_poster(url, client)) == (256, 256)
        assert dimensions(cache.fetch_poster(second_url, client)) == (96, 96)


def test_manifest_restricts_raster_avatar_requests():
    for request in [[{'source': 'msg.count::main', 'limit': 0}], [{'source': 'msg.count::main', 'limit': 13}], [{'source': 'group.volume::main', 'limit': 3}], [{'source': 'msg.count::main', 'limit': True}], 'all']:
        with pytest.raises(LayoutError):
            normalize_manifest({'id': 'x', 'modules': {}, 'rasterAvatars': request})
