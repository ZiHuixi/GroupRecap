"""Sticker originals for WeChat reports, fetched from the vendor's CDN.

WeChat keeps no local copy of a received sticker, so the only source is the
locator carried in the archived message. The locator never enters the analysis
model; it is read back from the archive only while a download is running.

A sticker states two addresses. The plain one is preferred; the encrypted one
is the fallback and is decrypted here. Either way the picture is accepted only
when its MD5 equals the digest WeChat recorded for it.

Requests stay serial and are never retried in parallel: the report asks for a
handful of pictures, and a burst is the one thing that would make this look
unlike a person opening a sticker.
"""
from __future__ import annotations

from hashlib import md5, sha256
from io import BytesIO
import json
import re
import time
from urllib.parse import urlparse

import httpx
import zstandard
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from PIL import Image

from ..corpus.store import Corpus
from ..infra import asset_store
from ..infra.log import get
from ..media.images import MAX_PIXELS, MAX_SOURCE_BYTES, needs_animation_refresh, prepare
from ..media.local import prune_cache, read_image
from ..media.progress import MediaProgress
from .projection import sticker_locators

LOG = get('media')

#: Only these hosts serve sticker originals, and only on this path shape.
HOSTS = {"vweixinf.tc.qq.com", "wxapp.tc.qq.com"}
PATH = re.compile(r'(?:/\d{1,8})+/stodownload')
#: One request at a time, with a pause between them.
REQUEST_PAUSE = 0.4
MAX_REDIRECTS = 3
#: Statuses that mean the vendor is refusing this client rather than failing a
#: single request. Continuing would only turn a refusal into a burst.
REFUSED_STATUS = {401, 403, 429}
#: A transient failure gets one more attempt after a pause, never more.
MAX_ATTEMPTS = 2
BACKOFF = 2.0


class Refused(Exception):
    """The vendor stopped serving this client. No further request is worth making."""


def decrypt(blob, aeskey):
    """Undo the vendor's sticker encryption.

    Verified against live data: AES-128-CBC over the whole body, with the key
    and the IV both taken from the stated `aeskey`, and PKCS#7 padding. The
    padding is checked strictly, so a wrong key fails here rather than
    producing a plausible-looking picture.
    """
    if not re.fullmatch(r'[0-9a-f]{32}', aeskey or ''):
        raise ValueError('表情包缺少可用的解密密钥')
    key = bytes.fromhex(aeskey)
    if not blob or len(blob) % 16:
        raise ValueError('加密表情包长度无效')
    decryptor = Cipher(algorithms.AES(key), modes.CBC(key)).decryptor()
    plain = decryptor.update(blob) + decryptor.finalize()
    pad = plain[-1]
    if not 1 <= pad <= 16 or plain[-pad:] != bytes([pad]) * pad:
        raise ValueError('加密表情包填充无效')
    return plain[:-pad]


def allowed(url):
    try:
        parsed = urlparse(url)
        return (parsed.scheme in ("http", "https") and parsed.hostname in HOSTS
                and parsed.port in (None, 80, 443) and not parsed.username
                and not parsed.password and not parsed.fragment
                and bool(PATH.fullmatch(parsed.path)))
    except (ValueError, TypeError):
        return False


def locators(path, dataset_id, keys, stopped=lambda: False):
    """Map each wanted sticker digest to one archived (address, aeskey) pair.

    An empty aeskey means the address serves the picture itself. When a record
    states both addresses the plain one wins, so the encrypted path is only
    used where nothing else is on offer.

    Only sticker rows are read, and the scan stops as soon as every wanted
    digest is accounted for, so a large report does not pay for rows it never
    uses.
    """
    wanted = {key for key in keys if re.fullmatch(r'[0-9a-f]{32}', key)}
    found = {}
    if not wanted:
        return found
    with Corpus(path, readonly=True) as store:
        row = store.db.execute('SELECT snapshot_id FROM datasets WHERE dataset_id=?',
                               (dataset_id,)).fetchone()
        if row is None:
            return found
        cursor = store.db.execute('''SELECT r.row_key,r.data FROM wechat_rows r
            JOIN messages m ON m.id=r.message_id
            JOIN message_versions v ON v.mid=m.mid AND v.valid_to IS NULL
            JOIN dataset_messages d ON d.mvid=v.mvid
            WHERE d.snapshot_id=? AND v.sticker_count>0''', (row[0],))
        for row_key, value in cursor:
            if stopped():
                raise InterruptedError()
            if len(found) >= len(wanted):
                break
            data = zstandard.ZstdDecompressor().decompress(value)
            if sha256(data).hexdigest() != row_key.hex():
                raise ValueError('微信归档记录校验失败')
            for digest, url, aeskey in sticker_locators(json.loads(data)):
                if digest not in wanted or not allowed(url):
                    continue
                current = found.get(digest)
                if current is None or (current[1] and not aeskey):
                    found[digest] = (url, aeskey)
    return found


class Client:
    def __init__(self, *, transport=None):
        self.client = httpx.Client(
            timeout=8,
            trust_env=False,
            transport=transport,
            follow_redirects=False,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                "Accept": "image/*,*/*;q=0.8",
            },
        )

    def close(self):
        self.client.close()

    def _read(self, url, deadline, cancel):
        def check():
            if cancel is not None and cancel.is_set():
                raise InterruptedError()
            if time.monotonic() >= deadline:
                raise ValueError('表情包下载超时')

        for _ in range(MAX_REDIRECTS):
            check()
            if not allowed(url):
                raise ValueError('不支持的表情包下载地址')
            with self.client.stream("GET", url, timeout=min(8, max(.1, deadline - time.monotonic()))) as response:
                if response.is_redirect:
                    url = str(response.url.join(response.headers.get("location", "")))
                    continue
                response.raise_for_status()
                size = response.headers.get("content-length", "")
                if size.isdigit() and int(size) > MAX_SOURCE_BYTES:
                    raise ValueError('表情包超过 25 MB 上限')
                data = bytearray()
                for chunk in response.iter_bytes(chunk_size=65536):
                    check()
                    if len(data) + len(chunk) > MAX_SOURCE_BYTES:
                        raise ValueError('表情包超过 25 MB 上限')
                    data.extend(chunk)
                return bytes(data)
        raise ValueError('表情包地址重定向次数过多')

    def acquire(self, key, url, cancel=None, *, deadline=None, aeskey=''):
        """Return the exact bytes, or raise. The digest is the only acceptance."""
        deadline = min(time.monotonic() + 20, deadline) if deadline is not None else time.monotonic() + 20
        data = self._read(url, deadline, cancel)
        if aeskey:
            data = decrypt(data, aeskey)
        if md5(data).hexdigest() != key:
            raise ValueError('表情包内容校验未通过')
        with Image.open(BytesIO(data)) as image:
            if (image.format not in {"PNG", "JPEG", "GIF", "WEBP"}
                    or image.width * image.height > MAX_PIXELS):
                raise ValueError('表情包格式或尺寸不受支持')
            image.verify()
        return data


def _cached(folder, key):
    """A previously downloaded original, accepted only on an exact digest."""
    try:
        data = read_image(folder / (key + '.bin'))
    except (OSError, ValueError):
        return None
    return data if md5(data).hexdigest() == key else None


def _save_cache(folder, key, data):
    try:
        folder.mkdir(parents=True, exist_ok=True)
        temp = folder / (key + '.tmp')
        temp.write_bytes(data)
        temp.replace(folder / (key + '.bin'))
    except OSError:
        pass  # The download still counts; only the retry shortcut is lost.


def fetch(paths, snapshot, selected, export, job):
    from ..media import store
    from ..media.plan import settings

    wanted = selected['selected']
    cancel = job.cancel_flag
    if cancel.is_set():
        raise InterruptedError()
    progress = MediaProgress(job, len(wanted))
    options = settings(selected['options'])
    with store.LOCK:
        saved = store.state(paths, snapshot['analysisId'])
    cache = paths.cache / 'wechat-media'
    dataset = export.meta.raw['dataset']

    def persist(key, asset):
        with store.LOCK:
            current = store.state(paths, snapshot['analysisId'])
            current['assets'][key] = asset
            store.save(paths, snapshot['analysisId'], current)
        progress.settle(asset['status'])

    def save_image(key, source):
        try:
            payload, info = prepare(source, options['edge'])
        except (ValueError, OSError):
            persist(key, dict(status='missing', reason='表情包已下载，但无法按报告规格处理'))
            return
        try:
            rid = asset_store.publish(paths.assets, snapshot['provenance'].get('uploadId', snapshot['analysisId']),
                                      payload)
        except (OSError, ValueError):
            persist(key, dict(status='missing', reason='无法写入报告素材，请检查数据目录是否可写'))
            return
        persist(key, dict(status='ready', resourceId=rid, bytes=len(payload), sourceBytes=len(source),
                          evidence='wechat-cdn-md5', edge=options['edge'], **info))

    pending = []
    for key in wanted:
        asset = saved['assets'].get(key, {})
        if store.usable(paths, snapshot, asset, options) and not needs_animation_refresh(asset):
            progress.settle('ready')
        elif not re.fullmatch(r'[0-9a-f]{32}', key):
            persist(key, dict(status='missing', reason='表情包缺少可校验的 MD5，无法可靠核对'))
        else:
            pending.append(key)

    def acquire(key, url, aeskey, cancel):
        """Fetch one sticker, retrying a transient failure exactly once."""
        failure = None
        for attempt in range(MAX_ATTEMPTS):
            try:
                return client.acquire(key, url, cancel, deadline=time.monotonic() + 15, aeskey=aeskey)
            except httpx.HTTPStatusError as error:
                status = error.response.status_code
                if status in REFUSED_STATUS:
                    LOG.warning('微信表情包下载被拒绝 · httpStatus=%s', status)
                    raise Refused(f'腾讯服务器拒绝继续提供图片（HTTP {status}），已停止本次下载') from None
                if status < 500:
                    LOG.warning('微信表情包下载失败 · httpStatus=%s', status)
                    raise ValueError(f'腾讯服务器返回 HTTP {status}') from None
                failure = f'腾讯服务器返回 HTTP {status}'
            except httpx.TimeoutException:
                failure = '这张表情包下载超时'
            except httpx.HTTPError:
                failure = '网络连接失败'
            if attempt + 1 < MAX_ATTEMPTS and cancel.wait(BACKOFF):
                raise InterruptedError()
        LOG.warning('微信表情包下载重试后仍失败 · reason=%s', failure)
        raise ValueError(failure + '，可重试')

    progress.start('正在查找表情包下载地址')
    addresses = locators(export.messages.path, dataset['datasetId'], pending, cancel.is_set) if pending else {}

    client = Client()
    halted = None
    try:
        progress.start('正在下载表情包', len(pending))
        for position, key in enumerate(pending):
            if cancel.is_set():
                raise InterruptedError()
            progress.advance()
            if (data := _cached(cache, key)) is not None:
                save_image(key, data)
                continue
            address = addresses.get(key)
            if not address:
                persist(key, dict(status='missing', reason='归档记录里没有这张表情包的下载地址'))
                continue
            try:
                data = acquire(key, address[0], address[1], cancel)
            except InterruptedError:
                raise
            except Refused as error:
                halted = (position, str(error))
                persist(key, dict(status='missing', reason=str(error)))
                break
            except (ValueError, OSError) as error:
                if isinstance(error, OSError):
                    LOG.warning('微信表情包处理或写入异常 · type=%s errno=%s',
                                type(error).__name__, getattr(error, 'errno', None))
                persist(key, dict(status='missing', reason=str(error) if isinstance(error, ValueError)
                                  else '表情包读取失败，可重试'))
            else:
                _save_cache(cache, key, data)
                save_image(key, data)
            # Serial by design: a pause keeps this a page view, not a batch.
            if cancel.wait(REQUEST_PAUSE):
                raise InterruptedError()
        if halted:
            # A refusal is a statement about this client, not about one picture.
            # Asking again for the rest would only make the pattern worse.
            position, reason = halted
            for key in pending[position + 1:]:
                persist(key, dict(status='missing', reason=reason + '，其余图片未再请求'))
    finally:
        client.close()
        prune_cache(cache)
    return dict(ready=progress.ready, total=len(wanted), onlineSkipped=0, refused=bool(halted))
