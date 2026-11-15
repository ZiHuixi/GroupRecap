"""Explicit template requests for a few canvas-safe avatars, never general avatar mirroring."""
from concurrent.futures import ThreadPoolExecutor
import base64
import io
from collections import OrderedDict
from threading import Lock

import httpx
from PIL import Image

from ..declare.avatars import REMOTE_AVATAR
from .assets import _encode_image

_cache = OrderedDict()
_lock = Lock()


def fetch_avatar(url):
    """Read only the published QQ endpoint; redirects and oversized images are rejected."""
    if not REMOTE_AVATAR.fullmatch(url):
        return None
    with _lock:
        if url in _cache:
            return _cache[url]
    try:
        with httpx.stream('GET', url, timeout=4, follow_redirects=False) as response:
            if response.status_code != 200:
                return None
            raw = bytearray()
            for chunk in response.iter_bytes():
                raw.extend(chunk)
                if len(raw) > 1_000_000:
                    return None
        with Image.open(io.BytesIO(raw)) as image:
            if image.width * image.height > 4_000_000:
                return None
        encoded = _encode_image(bytes(raw))
        if encoded and len(encoded[0]) <= 16_384:
            result = 'data:image/webp;base64,' + base64.b64encode(encoded[0]).decode('ascii')
            with _lock:
                _cache[url] = result
                while len(_cache) > 1024:
                    _cache.popitem(last=False)
            return result
    except (httpx.HTTPError, OSError, ValueError, Image.DecompressionBombError):
        pass
    return None


def prepare(analysis, layout, manifest, avatars):
    """Select already-published ranked identities; privacy is checked before any request."""
    if {'avatar', 'uin'}.intersection(analysis.get('privacy', {}).get('hide', [])):
        return {}
    roster = {r['pid']: r for r in analysis.get('roster', [])}
    selected = {}
    def select(pid):
        if pid not in roster:
            return
        existing = avatars.get(pid, '')
        if existing.startswith('data:image/'):
            selected[pid] = existing
        elif analysis.get('addressing') == 'uin':
            url = roster[pid].get('avatarUrl', '')
            if isinstance(url, str) and REMOTE_AVATAR.fullmatch(url):
                selected[pid] = url
    for request in manifest.get('rasterAvatars', []):
        if request.get('scope') == 'person':
            if manifest.get('personalPlan') or layout.get('scope') == 'person':
                for pid in roster:
                    select(pid)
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
        with ThreadPoolExecutor(max_workers=min(12, len(remote))) as pool:
            for (pid, _), value in zip(remote, pool.map(fetch_avatar, [url for _, url in remote])):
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
