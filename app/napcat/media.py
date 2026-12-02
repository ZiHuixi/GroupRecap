"""Selected report pictures from QQ originals and the bundled NapCat bridge."""
from __future__ import annotations

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from hashlib import md5, sha256
from io import BytesIO
from itertools import chain
import json
from pathlib import Path
import re
import time
import uuid

from PIL import Image

from .client import Client, AccountChanged, BridgeBusy, BridgeTimeout, ConnectionError, LoginRequired
from .runtime import atomic_json
from ..media import cdn
from ..media.local import read_image, occurrence_indices
from ..media.images import needs_animation_refresh, prepare
from ..media.progress import MediaProgress
from ..infra import asset_store
from ..infra.log import get

LOG = get('media')
PUBLIC_DOWNLOAD_WORKERS = 4


class ImageDecodeError(ValueError):
    pass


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


def original_paths(pic):
    thumbs = pic.get('thumbPath')
    return (pic.get('sourcePath'), thumbs.get('0') if isinstance(thumbs, dict) else None)


def prefetch_originals(export, folder, cancel, *, limit, seconds):
    """Warm the same original-image cache used by the report editor."""
    deadline = time.monotonic() + seconds
    def stopped():
        return cancel.is_set() or time.monotonic() >= deadline

    keys = [key for key in export.messages.media_candidates(limit * 3, stopped)
            if re.fullmatch('[0-9a-f]{32}', key)]
    account, group = export.meta.raw['account'], export.chat_info.group_id
    ready = attempted = 0
    remote = cdn.Client()

    def acquire(key, refs):
        try:
            read_cache(folder / (key + '.bin'), key, account, refs)
            return b'', ''
        except (OSError, ValueError):
            pass
        for _, pic in refs:
            for name in original_paths(pic):
                if stopped():
                    return None
                try:
                    path = local_path(name)
                    data = read_image(path)
                    kind = accept_image(data, key, pic, source=path)
                    return data, 'napcat-message-source-reencoded' if kind == 'reencoded' else 'napcat-local-md5'
                except (OSError, ValueError):
                    continue
        try:
            candidates = [dict(peerUid=group, chatType=2), *(dict(url=pic.get('originImageUrl')) for _, pic in refs)]
            return remote.acquire(key, candidates, cancel, deadline=min(deadline, time.monotonic() + 6))
        except (OSError, ValueError, InterruptedError):
            return None

    try:
        with ThreadPoolExecutor(max_workers=PUBLIC_DOWNLOAD_WORKERS) as pool:
            while attempted < len(keys) and ready < limit and not stopped():
                batch = keys[attempted:attempted + min(PUBLIC_DOWNLOAD_WORKERS, limit - ready)]
                refs = export.messages.media(batch, limit=6)
                work = [pool.submit(acquire, key, refs[key]) for key in batch]
                for key, future in zip(batch, work):
                    result = future.result()
                    attempted += 1
                    if result is None:
                        continue
                    data, evidence = result
                    if data:
                        save_cache(folder / (key + '.bin'), data, account, evidence)
                    ready += 1
    finally:
        remote.close()
    return dict(ready=ready, attempted=attempted, target=min(limit, len(keys)))


def qq_original_root(path):
    folder = path.parent
    month = folder.parent
    pictures = month.parent
    if (folder.name.casefold() in {'ori', 'original'} and re.fullmatch(r'\d{4}-\d{2}', month.name)
            and pictures.name.casefold() in {'pic', 'emoji-recv'}):
        return pictures, folder.name


def qq_originals(roots, wanted, cancel):
    matches = {}
    for pictures, name in sorted(roots):
        try:
            for month in pictures.iterdir():
                if cancel.is_set():
                    raise InterruptedError()
                if not re.fullmatch(r'\d{4}-\d{2}', month.name) or month.is_symlink():
                    continue
                folder = month / name
                if not folder.is_dir() or folder.is_symlink():
                    continue
                for path in folder.iterdir():
                    if cancel.is_set():
                        raise InterruptedError()
                    key = path.name[:32].lower()
                    if key in wanted and not path.is_symlink():
                        matches.setdefault(key, []).append(path)
        except InterruptedError:
            raise
        except OSError:
            continue
    return matches


def fetch(paths, snapshot, selected, export, job):
    from ..media import store
    from ..media.plan import settings
    wanted = selected['selected']
    wanted_keys = set(wanted)
    cancel = job.cancel_flag
    account, group = export.meta.raw['account'], export.chat_info.group_id
    if cancel.is_set():
        raise InterruptedError()
    progress = MediaProgress(job, len(wanted))
    refs = export.messages.media(wanted)
    with store.LOCK:
        saved = store.state(paths, snapshot['analysisId'])
    options = settings(selected['options'])
    saved['options'] = options
    used = 0
    client, remote = Client(paths.root / 'napcat'), cdn.Client()
    last_query = 0.0
    online_skip_reason = ''
    online_skipped = 0
    decode_failures = {}
    public_issues = {}
    roots, indexed_roots = set(), set()
    cached_originals = {}
    deferred = []

    def render(source, evidence):
        try:
            payload, info = prepare(source, options['edge'])
        except ValueError as error:
            raise ImageDecodeError(str(error)) from None
        except OSError:
            raise ImageDecodeError('已找到原文件，但图片无法完整解码') from None
        return source, evidence, payload, info

    def render_local(key, source, evidence):
        try:
            return render(source, evidence)
        except ImageDecodeError as error:
            decode_failures[key] = str(error)
            raise

    def local(key, cached):
        try:
            return render_local(key, *read_cache(cached, key, account, refs[key]))
        except (OSError, ValueError):
            pass
        sample = (refs[key][pos][1] for pos in occurrence_indices(len(refs[key]), 24))
        seen = set()
        for pic in chain(sample, export.messages.media_occurrences(key)):
            if cancel.is_set():
                raise InterruptedError()
            for value in original_paths(pic):
                if not isinstance(value, str) or value.casefold() in seen:
                    continue
                seen.add(value.casefold())
                try:
                    path = local_path(value)
                    if root := qq_original_root(path):
                        roots.add(root)
                    source = read_image(path)
                    kind = accept_image(source, key, pic, source=value)
                    evidence = 'napcat-local-md5' if kind == 'md5' else 'napcat-message-source-reencoded'
                    return render_local(key, source, evidence)
                except (OSError, ValueError):
                    continue
        unindexed = roots - indexed_roots
        for digest, matches in qq_originals(unindexed, wanted_keys, cancel).items():
            cached_originals.setdefault(digest, []).extend(matches)
        indexed_roots.update(unindexed)
        for path in cached_originals.get(key, []):
            try:
                source = read_image(path)
                if md5(source).hexdigest() == key:
                    return render_local(key, source, 'napcat-local-md5')
            except (OSError, ValueError):
                continue

    def public_original(key):
        candidates = [dict(peerUid=group, chatType=2)]
        candidates.extend(dict(url=pic.get('originImageUrl')) for _, pic in refs[key])
        return render(*remote.acquire(key, candidates, cancel, deadline=time.monotonic() + 6))

    def query(ident, key, deadline, **params):
        nonlocal last_query
        if cancel.wait(max(0, .5 - (time.monotonic() - last_query))):
            raise InterruptedError()
        try:
            status = client.status()
        except BridgeTimeout:
            raise
        except ConnectionError:
            raise LoginRequired('NapCat 未连接，已跳过在线获取；启动连接后可重试') from None
        current = status.get('account') or {}
        if str(current.get('uin') or '') in {'', '0'} or current.get('online') is False:
            raise LoginRequired('QQ 尚未在线，已跳过在线获取；请登录原账号后重试')
        if str(current['uin']) != str(account):
            raise AccountChanged('当前 QQ 与报告原账号不一致，已跳过在线获取')
        if status.get('busy'):
            raise BridgeBusy('QQ 正忙，这张图片的在线查询待重试')
        last_query = time.monotonic()
        remaining = deadline - last_query
        if remaining <= 0:
            raise BridgeTimeout('这张图片的 QQ 在线获取超时，可单独重试')
        return client.query('image', account, group=group, message=ident, md5=key,
                            request_timeout=min(10, remaining), **params)

    def native(key):
        deadline = time.monotonic() + 15
        for pos in occurrence_indices(len(refs[key]), 12):
            if time.monotonic() >= deadline:
                break
            ident, pic = refs[key][pos]
            try:
                result = query(ident, key, deadline, download=True, downloadTimeoutMs=7000)
                candidate = read_image(local_path(result.get('path')))
                binding = result.get('binding') or {}
                bound = (binding.get('account') == str(account) and binding.get('group') == str(group)
                         and binding.get('message') == ident and binding.get('md5') == key
                         and str(binding.get('element') or '').isdigit())
                kind = accept_image(candidate, key, result.get('picture') or pic, bound=bound)
                evidence = 'napcat-download-md5' if kind == 'md5' else 'napcat-download-reencoded'
                return render_local(key, candidate, evidence)
            except (AccountChanged, ConnectionError, InterruptedError):
                raise
            except (OSError, ValueError):
                pass
            try:
                result = query(ident, key, deadline, url=True)
                data, _ = remote.original(key, result.get('url', ''), cancel, deadline=deadline)
                return render_local(key, data, 'napcat-url-md5')
            except (AccountChanged, ConnectionError, InterruptedError):
                raise
            except (OSError, ValueError):
                pass

    def persist(key, asset):
        saved['assets'][key] = asset
        with store.LOCK:
            current = store.state(paths, snapshot['analysisId'])
            current['options'] = options
            current['assets'][key] = asset
            store.save(paths, snapshot['analysisId'], current)
        progress.settle(asset['status'])

    def save_image(key, image):
        nonlocal used
        source, evidence, payload, info = image
        if used + len(payload) > options['mediaBytes']:
            persist(key, dict(status='missing', reason='图片超过报告素材预算，请减少图片数量或尺寸'))
            return
        try:
            save_cache(paths.cache / 'napcat-media' / (key + '.bin'), source, account, evidence)
            rid = asset_store.publish(paths.assets, snapshot['provenance'].get('uploadId', snapshot['analysisId']), payload)
        except (OSError, ValueError):
            persist(key, dict(status='missing', reason='无法写入报告素材，请检查数据目录是否可写'))
            return
        used += len(payload)
        persist(key, dict(status='ready', resourceId=rid, bytes=len(payload), sourceBytes=len(source),
                          evidence=evidence, edge=options['edge'], **info))

    def acquire_native(key, *, retry=False):
        nonlocal online_skip_reason, online_skipped
        try:
            if not refs[key]:
                raise ValueError('缺少可用于 QQ 查询的原消息引用')
            if online_skip_reason:
                raise LoginRequired(online_skip_reason)
            if image := native(key):
                save_image(key, image)
                return
            reason = 'QQ 未返回可校验的原图'
        except InterruptedError:
            raise
        except (AccountChanged, LoginRequired) as error:
            online_skip_reason = reason = str(error)
            online_skipped += 1
        except BridgeBusy as error:
            if not retry:
                deferred.append(key)
                return
            reason = str(error)
            online_skipped += 1
        except ConnectionError as error:
            LOG.info('素材任务 %s · 图片 %s 的 NapCat 请求未完成 · %s',
                     job.analysis_id[-8:], key[:8], type(error).__name__)
            reason = '这张图片的 QQ 在线获取超时或中断，可重试'
        except (OSError, ValueError) as error:
            reason = str(error) if isinstance(error, ValueError) else '图片读取失败，请重试'
        if detail := decode_failures.get(key):
            if detail != reason:
                reason = f'{detail}；{reason}'
        elif detail := public_issues.get(key):
            reason = f'{detail}；{reason}'
        persist(key, dict(status='missing', reason=reason))

    try:
        pending = []
        for key in wanted:
            if cancel.is_set():
                raise InterruptedError()
            asset = saved['assets'].get(key, {})
            if (store.usable(paths, snapshot, asset, options) and not needs_animation_refresh(asset)
                    and used + asset['bytes'] <= options['mediaBytes']):
                used += asset['bytes']
                progress.settle('ready')
            else:
                pending.append(key)

        progress.start('正在检查本机原图', len(pending))
        public_pending = []
        for key in pending:
            if cancel.is_set():
                raise InterruptedError()
            if not re.fullmatch('[0-9a-f]{32}', key):
                persist(key, dict(status='missing', reason='图片缺少原图 MD5，无法可靠核对'))
            elif image := local(key, paths.cache / 'napcat-media' / (key + '.bin')):
                save_image(key, image)
            else:
                public_pending.append(key)
            progress.advance()

        progress.start('正在并行获取腾讯原图', len(public_pending))
        native_pending = set()
        if public_pending:
            with ThreadPoolExecutor(max_workers=PUBLIC_DOWNLOAD_WORKERS) as pool:
                queue = iter(public_pending)
                running = {pool.submit(public_original, key): key
                           for key in (next(queue, None) for _ in range(PUBLIC_DOWNLOAD_WORKERS)) if key is not None}
                while running:
                    if cancel.is_set():
                        raise InterruptedError()
                    completed, _ = wait(running, timeout=.25, return_when=FIRST_COMPLETED)
                    for task in completed:
                        key = running.pop(task)
                        try:
                            image = task.result()
                        except InterruptedError:
                            raise
                        except (ValueError, OSError) as error:
                            native_pending.add(key)
                            if isinstance(error, ImageDecodeError):
                                decode_failures[key] = str(error)
                            else:
                                public_issues[key] = str(error) if isinstance(error, ValueError) else '腾讯原图读取失败'
                        else:
                            save_image(key, image)
                        progress.advance()
                        next_key = next(queue, None)
                        if next_key is not None and not cancel.is_set():
                            running[pool.submit(public_original, next_key)] = next_key

        progress.start('正在通过 QQ 补取原图', len(native_pending))
        for key in public_pending:
            if key in native_pending:
                if cancel.is_set():
                    raise InterruptedError()
                acquire_native(key)
                progress.advance()
        if deferred:
            progress.start('正在重试 QQ 忙碌时暂缓的图片', len(deferred))
            deadline = time.monotonic() + 5
            while not online_skip_reason and time.monotonic() < deadline:
                try:
                    if not client.status().get('busy'):
                        break
                except ConnectionError:
                    break
                if cancel.wait(.5):
                    raise InterruptedError()
            for key in deferred:
                if cancel.is_set():
                    raise InterruptedError()
                acquire_native(key, retry=True)
                progress.advance()
    finally:
        client.close()
        remote.close()
    return dict(ready=progress.ready, total=len(wanted), onlineSkipped=online_skipped)
