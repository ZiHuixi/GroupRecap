"""Selected report pictures using local native records and bundled NapCat only."""
from __future__ import annotations

from hashlib import md5, sha256
from io import BytesIO
import json
from pathlib import Path
import re
import time
import uuid

from PIL import Image

from .client import Client, AccountChanged, ConnectionError
from .runtime import atomic_json
from ..ingest.qce import iter_raw_messages, _read_header
from ..media import cdn
from ..media.local import read_image, occurrence_indices
from ..media.images import prepare
from ..infra import asset_store


def local_path(value):
    # Native QQ caches are local. Never follow a supplied network share.
    if not isinstance(value, str) or not value or value.startswith(('\\\\', '//')):
        raise ValueError('缺少本机图片源文件')
    path = Path(value)
    if not path.is_absolute():
        raise ValueError('图片源文件必须是本机绝对路径')
    return path


def accept_image(data, key, pic, *, source=None, bound=False):
    """Exact bytes first; tightly linked full-size static QQ transcodes second.

    picType=2000 is GIF in QQ's native enum. Never replace its animation with
    a JPEG preview. Unknown types also require an exact digest.
    """
    if md5(data).hexdigest() == key:
        return 'md5'
    # Pinned QQ enum: JPEG=1000, PNG=1001, progressive JPEG=1003;
    # GIF=2000/APNG=2001 and potentially animated WebP=1002 stay exact-only.
    if str(pic.get('picType')) not in {'1000', '1001', '1003'}:
        raise ValueError('图片内容校验未通过；动图或未知类型须取得原文件')
    with Image.open(BytesIO(data)) as image:
        if (image.size != (int(pic.get('picWidth') or 0), int(pic.get('picHeight') or 0))
                or getattr(image, 'n_frames', 1) != 1):
            raise ValueError('图片尺寸或类型与原消息不符')
    if source is not None:
        path = local_path(source)
        thumbs = pic.get('thumbPath') or {}
        # QQ's size 0 entry is the original, even though the map is named
        # thumbPath; nonzero sizes are previews.
        thumbs = [v for k, v in thumbs.items() if str(k) != '0'] if isinstance(thumbs, dict) else [thumbs]
        if (any(str(path).casefold() == str(x).casefold() for x in thumbs)
                or any('thumb' in part.casefold() for part in path.parts)):
            raise ValueError('不能用缩略图代替原图')
        # QQ keeps re-encoded originals in Ori under the message's digest name.
        if (not re.match(re.escape(key) + r'(?:[_.-]|$)', path.name.lower())
                or not any(x.lower() in {'ori', 'original'} for x in path.parts)):
            raise ValueError('转码图片缺少唯一源文件关联')
    elif not bound:
        raise ValueError('转码图片缺少原生消息关联')
    return 'reencoded'


def read_cache(cached, key, account, refs):
    data = read_image(cached)
    if md5(data).hexdigest() == key:
        return data, 'napcat-md5-cache'
    meta = json.loads(cached.with_suffix('.json').read_text(encoding='utf-8'))
    if (not isinstance(meta, dict) or meta.get('version') != 1 or meta.get('account') != account
            or meta.get('sha256') != sha256(data).hexdigest()
            or meta.get('evidence') not in {'napcat-message-source-reencoded', 'napcat-download-reencoded'}):
        raise ValueError('转码缓存关联失效')
    for _, pic in refs:
        try:
            accept_image(data, key, pic, bound=True)
            return data, meta['evidence']
        except ValueError:
            pass
    raise ValueError('缓存与消息图片不符')


def save_cache(cached, data, account, evidence):
    cached.parent.mkdir(parents=True, exist_ok=True)
    temp = cached.with_suffix('.' + uuid.uuid4().hex + '.tmp')
    try:
        temp.write_bytes(data)
        temp.replace(cached)
        atomic_json(cached.with_suffix('.json'), dict(version=1, account=account,
                    sha256=sha256(data).hexdigest(), evidence=evidence))
        prune_cache(cached.parent)
    finally:
        temp.unlink(missing_ok=True)


def prune_cache(folder, max_bytes=512_000_000, max_files=1000):
    """Best-effort eviction of this adapter's disposable flat source cache.

    Saved report assets, messages and QQ's own cache are never deleted.
    """
    entries = []
    try:
        for path in folder.glob('*.bin'):
            if path.is_symlink() or not re.fullmatch('[0-9a-f]{32}', path.stem):
                continue
            try:
                stat = path.stat()
                entries.append((stat.st_mtime_ns, stat.st_size, path))
            except OSError:
                pass
        total, count = sum(x[1] for x in entries), len(entries)
        for _, size, path in sorted(entries):
            if total <= max_bytes and count <= max_files:
                break
            try:
                path.unlink()
                total -= size
                count -= 1
                path.with_suffix('.json').unlink(missing_ok=True)
            except OSError:
                pass
    except OSError:
        pass


def fetch(paths, snapshot, selected, input_path, job):
    from ..media import store
    from ..media.plan import settings
    wanted = selected['selected']
    if hasattr(input_path,'messages') and hasattr(input_path.messages,'media'):
        account,group = input_path.meta.raw['account'],input_path.chat_info.group_id
        refs = input_path.messages.media(wanted)
    else:
        header = _read_header(str(input_path))
        account, group = header['metadata']['account'], header['chatInfo']['peerUid']
        refs = {key: [] for key in wanted}
        for raw in iter_raw_messages(str(input_path), force_stream=True):
            if job.cancel_flag.is_set():
                raise InterruptedError()
            for element in raw.get('elements') or []:
                pic = element.get('picElement') or {}
                key = str(pic.get('md5HexStr') or '').lower()
                if key in refs:
                    if len(refs[key]) >= 24:
                        refs[key].pop(12)
                    refs[key].append((str(raw['msgId']), pic))
    with store.LOCK:
        saved = store.state(paths, snapshot['analysisId'])
    options = settings(selected['options'])
    saved['options'] = options
    used = 0
    client, remote = Client(paths.root / 'napcat'), cdn.Client()
    last_query = 0.0
    connection_unavailable = False

    def query(ident, key, deadline, **params):
        nonlocal last_query, connection_unavailable
        if connection_unavailable:
            raise ConnectionError('QQ 尚未就绪；本次保留本地素材，连接恢复后可重试缺失项')
        while time.monotonic() < deadline:
            if job.cancel_flag.wait(max(0, .5 - (time.monotonic() - last_query))):
                raise InterruptedError()
            try:
                status = client.status()
                current = status.get('account') or {}
                if str(current.get('uin') or '') in {'', '0'}:
                    raise ConnectionError('QQ 尚未登录')
                if str(current.get('uin') or '') != str(account):
                    raise AccountChanged('请使用原账号获取此报告素材，当前账号不一致')
                if status.get('busy') or current.get('online') is False:
                    raise ConnectionError('正在等待 QQ 完成其他查询或重新登录')
                last_query = time.monotonic()
                return client.query('image', account, group=group, message=ident, md5=key,
                                    request_timeout=max(.1, min(65, deadline-time.monotonic())), **params)
            except ConnectionError:
                job.message = 'QQ 正在处理其他查询或暂未连接，等待后继续；可随时停止'
                if job.cancel_flag.wait(min(2, max(0, deadline-time.monotonic()))):
                    raise InterruptedError()
        connection_unavailable = True
        raise ConnectionError('QQ 未就绪或其他查询尚未完成；已保留成功素材，稍后重试')

    try:
        for index, key in enumerate(wanted):
            if job.cancel_flag.is_set():
                raise InterruptedError()
            job.stage, job.message = 'fetching', f'正在获取图片 {index + 1} / {len(wanted)}'
            job.progress = (index + 1) / max(1, len(wanted))
            asset = saved['assets'].get(key, {})
            if store.usable(paths, snapshot, asset, options) and used + asset['bytes'] <= options['mediaBytes']:
                used += asset['bytes']
                continue
            try:
                data, evidence = None, ''
                if not re.fullmatch('[0-9a-f]{32}', key):
                    raise ValueError('图片缺少原图 MD5，无法可靠核对')
                cached = paths.cache / 'napcat-media' / (key + '.bin')
                try:
                    data, evidence = read_cache(cached, key, account, refs[key])
                except (OSError, ValueError):
                    pass
                # Exhaust bounded, message-linked local sources before any network
                # request. Repeated occurrences often point at the same file.
                seen_paths = set()
                for pos in occurrence_indices(len(refs[key]), 24):
                    if data is not None:
                        break
                    if job.cancel_flag.is_set():
                        raise InterruptedError()
                    _, pic = refs[key][pos]
                    source = pic.get('sourcePath')
                    if not isinstance(source, str) or source.casefold() in seen_paths:
                        continue
                    seen_paths.add(source.casefold())
                    try:
                        candidate = read_image(local_path(source))
                        kind = accept_image(candidate, key, pic, source=source)
                        data, evidence = candidate, ('napcat-local-md5' if kind == 'md5' else 'napcat-message-source-reencoded')
                    except (OSError, ValueError):
                        pass
                deadline = time.monotonic() + 90
                for pos in occurrence_indices(len(refs[key]), 12):
                    if data is not None or time.monotonic() >= deadline:
                        break
                    ident, pic = refs[key][pos]
                    # Native download is preferred: no rkey/CDN resolution needed
                    # when QQ can satisfy the request from its own cache/service.
                    try:
                        result = query(ident, key, deadline, download=True)
                        candidate = read_image(local_path(result.get('path')))
                        binding = result.get('binding') or {}
                        bound = (binding.get('account') == str(account) and binding.get('group') == str(group)
                                 and binding.get('message') == ident and binding.get('md5') == key
                                 and str(binding.get('element') or '').isdigit())
                        kind = accept_image(candidate, key, result.get('picture') or pic, bound=bound)
                        data, evidence = candidate, ('napcat-download-md5' if kind == 'md5' else 'napcat-download-reencoded')
                        break
                    except AccountChanged:
                        raise
                    except ConnectionError:
                        raise
                    except (OSError, ValueError):
                        pass
                    try:
                        # URLs stay on the backend; arbitrary host downloads and
                        # unverified CDN transcodes are never accepted.
                        result = query(ident, key, deadline, url=True)
                        data, _ = remote.original(key, result.get('url', ''), job.cancel_flag, deadline=deadline)
                        evidence = 'napcat-url-md5'
                    except AccountChanged:
                        raise
                    except ConnectionError:
                        raise
                    except ValueError:
                        pass
                if data is None:
                    raise ValueError('尚未取到可核对的源图片；请保持原账号在线，历史图片可能已经过期')
                save_cache(cached, data, account, evidence)
                payload, info = prepare(data, options['edge'])
                if used + len(payload) > options['mediaBytes']:
                    raise ValueError('图片超过报告素材预算，请减少图片数量或尺寸')
                rid = asset_store.publish(paths.assets, snapshot['provenance'].get('uploadId', snapshot['analysisId']), payload)
                asset = dict(status='ready', resourceId=rid, bytes=len(payload), sourceBytes=len(data),
                             evidence=evidence, edge=options['edge'], **info)
                used += len(payload)
            except AccountChanged:
                raise
            except (OSError, ValueError) as error:
                asset = dict(status='missing', reason=str(error) if isinstance(error, ValueError) else '图片读取失败，请重试')
            saved['assets'][key] = asset
            with store.LOCK:
                current = store.state(paths, snapshot['analysisId'])
                current['options'] = options
                current['assets'][key] = asset
                store.save(paths, snapshot['analysisId'], current)
    finally:
        client.close()
        remote.close()
    return dict(ready=sum(saved['assets'].get(key, {}).get('status') == 'ready' for key in wanted), total=len(wanted))
