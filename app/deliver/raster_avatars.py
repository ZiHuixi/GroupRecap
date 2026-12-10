"""Thumbnail downloads, local cache and canvas-safe report delivery."""
from concurrent.futures import ThreadPoolExecutor
import base64
import io
import os
from collections import OrderedDict
from pathlib import Path
from threading import Lock
import time
import uuid

import httpx
from PIL import Image

from ..declare.avatars import REMOTE_AVATAR
from .assets import AVATAR_MAX_BYTES, AVATAR_SIZE, _encode_image

POSTER_AVATAR_SIZE = 256
POSTER_AVATAR_MAX_BYTES = 64 * 1024

_cache = OrderedDict()
_lock = Lock()


def fetch_avatar(url, client=None):
    """Read only the published QQ endpoint; redirects and oversized images are rejected."""
    if not REMOTE_AVATAR.fullmatch(url):
        return None
    return _fetch_thumbnail(url, client)


def fetch_poster_avatar(url, client=None):
    """Fetch a larger version of an approved avatar for the personal poster."""
    if not REMOTE_AVATAR.fullmatch(url):
        return None
    larger_url = url.removesuffix('140') + '640'
    return _fetch_thumbnail(larger_url, client, size=POSTER_AVATAR_SIZE, max_bytes=POSTER_AVATAR_MAX_BYTES)


def group_avatar(group_id):
    if not isinstance(group_id, str) or not group_id.isascii() or not group_id.isdecimal() or len(group_id) > 20:
        return None
    return _fetch_thumbnail(f'https://p.qlogo.cn/gh/{group_id}/{group_id}/100')


def _fetch_thumbnail(url, client=None, *, size=AVATAR_SIZE, max_bytes=AVATAR_MAX_BYTES):
    with _lock:
        if url in _cache:
            return _cache[url]
    try:
        stream = client.stream if client is not None else httpx.stream
        deadline = time.monotonic() + 8
        with stream('GET', url, timeout=4, follow_redirects=False) as response:
            if response.status_code != 200:
                return None
            raw = bytearray()
            for chunk in response.iter_bytes():
                raw.extend(chunk)
                if len(raw) > 1_000_000 or time.monotonic() > deadline:
                    return None
        with Image.open(io.BytesIO(raw)) as image:
            if image.width * image.height > 4_000_000:
                return None
            if size > AVATAR_SIZE:
                size = min(size, image.width, image.height)
        encoded = _encode_image(bytes(raw), size=size)
        if encoded and len(encoded[0]) <= max_bytes:
            result = 'data:image/webp;base64,' + base64.b64encode(encoded[0]).decode('ascii')
            with _lock:
                _cache[url] = result
                while len(_cache) > 1024:
                    _cache.popitem(last=False)
            return result
    except (httpx.HTTPError, OSError, ValueError, Image.DecompressionBombError):
        pass
    return None


class AvatarCache:
    """Cache capture thumbnails and higher resolution poster assets separately."""

    def __init__(self, data_root, *, offline=False):
        self.root = Path(data_root) / 'cache' / 'avatars'
        self.offline = offline

    def _path(self, url):
        if not REMOTE_AVATAR.fullmatch(url):
            raise ValueError('Invalid avatar URL')
        uin = url.split('nk=', 1)[1].split('&', 1)[0]
        return self.root / (uin + '.webp')

    def read(self, url):
        try:
            return self._read(self._path(url), AVATAR_MAX_BYTES)
        except ValueError:
            return None

    def revision(self, urls):
        stamps = []
        for url in sorted({url for url in urls if REMOTE_AVATAR.fullmatch(url)}):
            target = self._path(url)
            for path in (target, target.with_suffix(f'.{POSTER_AVATAR_SIZE}.webp')):
                try:
                    info = path.stat()
                except OSError:
                    continue
                stamps.append((path.name, info.st_mtime_ns, info.st_ctime_ns, info.st_size))
        return stamps

    def fetch_poster(self, url, client):
        target = self._path(url).with_suffix(f'.{POSTER_AVATAR_SIZE}.webp')
        image = self._read(target, POSTER_AVATAR_MAX_BYTES)
        if image is None and not self.offline:
            image = fetch_poster_avatar(url, client)
            if image:
                self._store(target, image)
        return image or self.fetch(url, client)

    @staticmethod
    def _read(target, max_bytes):
        try:
            with target.open('rb') as file:
                image = file.read(max_bytes + 1)
            if 12 < len(image) <= max_bytes and image[:4] == b'RIFF' and image[8:12] == b'WEBP':
                return 'data:image/webp;base64,' + base64.b64encode(image).decode('ascii')
        except (OSError, ValueError):
            pass
        return None

    def fetch(self, url, client):
        cached = self.read(url)
        return cached if cached or self.offline else self.download(url, client)

    def download(self, url, client):
        image = fetch_avatar(url, client)
        if not image:
            return None
        self._store(self._path(url), image)
        return image

    def _store(self, target, image):
        temp = target.with_suffix('.' + uuid.uuid4().hex + '.tmp')
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            temp.write_bytes(base64.b64decode(image.split(',', 1)[1]))
            os.replace(temp, target)
        except OSError:
            pass  # A cache failure does not prevent exporting the available image.
        finally:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass


def prepare(analysis, layout, manifest, avatars, *, cache=None):
    """Select already-published ranked identities; privacy is checked before any request."""
    hide = set(analysis.get('privacy', {}).get('hide', []))
    if 'avatar' in hide:
        return {}
    roster = {r['pid']: r for r in analysis.get('roster', [])}
    selected = {}
    poster_urls = set()

    def select(pid, *, poster=False):
        if pid not in roster:
            return
        existing = avatars.get(pid, '')
        if existing.startswith('data:image/'):
            selected[pid] = existing
        elif 'uin' not in hide and analysis.get('addressing') == 'uin':
            url = roster[pid].get('avatarUrl', '')
            if isinstance(url, str) and REMOTE_AVATAR.fullmatch(url):
                selected[pid] = url
                if poster:
                    poster_urls.add(url)

    for request in manifest.get('rasterAvatars', []):
        if request.get('scope') == 'person':
            if 'personal_entry' not in analysis.get('privacy', {}).get('hide', []) and (
                manifest.get('personalPlan') or layout.get('scope') == 'person'
            ):
                for pid in roster:
                    select(pid, poster=True)
            continue
        source = request['source']
        payload = None
        for scene in layout.get('scenes', []):
            for module in scene.get('modules', []):
                if module.get('source') == source:
                    payload = module.get('payload')
                refs = manifest.get('modules', {}).get(module.get('module'), {}).get('inputs', {})
                for alias, ref in refs.items():
                    if ref == source and alias in module.get('inputs', {}):
                        payload = module['inputs'][alias]
                if payload is not None:
                    break
            if payload is not None:
                break
        rows = [r for r in (payload or {}).get('rows', []) if not r.get('state') or r['state'] == 'ok']
        for row in rows[:request['limit']]:
            select(row.get('key'))
    remote = [(pid, url) for pid, url in selected.items() if url.startswith('https:')]
    if remote:
        with httpx.Client() as client, ThreadPoolExecutor(max_workers=min(8, len(remote))) as pool:
            def download(url):
                if url in poster_urls:
                    if cache is not None:
                        return cache.fetch_poster(url, client)
                    return fetch_poster_avatar(url, client) or fetch_avatar(url, client)
                return cache.fetch(url, client) if cache is not None else fetch_avatar(url, client)

            for (pid, _), value in zip(remote, pool.map(download, [url for _, url in remote])):
                if value:
                    selected[pid] = value
                else:
                    selected.pop(pid, None)
    # Keep these few images as encoded bytes so static-site transport does not
    # turn them into file:// images, which would taint canvas in local browsers.
    result = {}
    for pid, uri in selected.items():
        if ';base64,' in uri:
            mime, encoded = uri.split(';base64,', 1)
            if mime in ('data:image/webp', 'data:image/png', 'data:image/jpeg', 'data:image/gif'):
                result[pid] = {'mime': mime[5:], 'base64': encoded}
    return result
