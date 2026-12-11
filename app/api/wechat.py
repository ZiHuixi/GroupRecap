"""Local workbench for authorized, already readable Windows WeChat snapshots."""
from __future__ import annotations

from collections import OrderedDict
from datetime import date, datetime, time, timedelta, timezone
import json
from pathlib import Path
import re
import shutil
import sqlite3
from threading import Condition
from time import monotonic
from uuid import uuid4

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import Response

from .diagnostics import DiagnosticHTTPError
from .system import require_local_api
from ..corpus.store import Corpus, corpus_path
from ..infra.diagnostics import DiagnosticError, error_evidence, format_summary, merge_evidence, record
from ..infra.jobs import JobRegistry, start_task
from ..napcat.locking import Lease
from ..wechat.archive import PROVIDER, acquire, archive_group_avatar, preview
from ..wechat import discovery, native
from ..wechat.discovery import DiscoveryError
from ..wechat.keys import KeyRecoveryError
from ..wechat.keystore import Keystore
from ..wechat.source import MAX_TIME, SnapshotError, load

router = APIRouter(prefix='/api/wechat', dependencies=[Depends(require_local_api)])
TOKEN_TTL = 30 * 60
IDENT = re.compile(r'[a-f0-9]{32}\Z')
TZ = timezone(timedelta(hours=8))


class Workspace:
    def __init__(self):
        self.lock = Condition()
        self.running = False
        self.closing = False
        self.inputs = OrderedDict()
        self.previews = OrderedDict()
        self.jobs = JobRegistry(max_jobs=12)
        #: Keys and account state from the last successful connection. Never serialized.
        self.selection = None

    def remember(self, cache, data):
        token = uuid4().hex
        with self.lock:
            cache[token] = monotonic() + TOKEN_TTL, data
            while len(cache) > 8:
                cache.popitem(last=False)
        return token

    def get(self, cache, ident):
        with self.lock:
            row = cache.get(ident) if isinstance(ident, str) else None
        if not row or row[0] < monotonic():
            raise DiagnosticHTTPError(409, '快照预览已过期，请重新读取', 'acquire.snapshot.expired',
                                      'acquire', 'preview', provider=PROVIDER,
                                      evidence={'subReason': 'snapshot_expired', 'failureStage': 'preview'})
        return row[1]

    def start(self, paths, work, *, label, component, stage):
        with self.lock:
            if self.closing or self.running:
                raise HTTPException(409, '请等待当前微信任务完成或取消后再试')
            lease = _plaintext_lease(paths)
            if not lease.acquire():
                raise HTTPException(409, '另一个实例正在使用微信临时数据')
            self.running = True

            def finish():
                with self.lock:
                    try:
                        lease.release()
                    finally:
                        self.running = False
                        self.lock.notify_all()

            try:
                return start_task(self.jobs, uuid4().hex, work, label=label, root=paths.root,
                                  component=component, stage=stage, provider=PROVIDER, on_finish=finish)
            except Exception:
                finish()
                raise

    def clear(self, paths):
        with self.lock:
            lease = _plaintext_lease(paths)
            if self.running or not lease.acquire():
                raise DiagnosticError('archive.cleanup.busy', 'archive', 'cleanup', provider=PROVIDER,
                                      evidence={'subReason': 'cleanup_busy', 'failureStage': 'cleanup'})
            try:
                root = paths.provider_dir(PROVIDER) / 'live'
                try:
                    shutil.rmtree(root)
                except FileNotFoundError:
                    if root.exists():
                        raise
                    return False
                return True
            except OSError as error:
                raise DiagnosticError('archive.cleanup.failed', 'archive', 'cleanup', provider=PROVIDER,
                                      recovery='cleanup_pending',
                                      evidence=merge_evidence(error_evidence(error),
                                                              {'subReason': 'cleanup_io_failed', 'failureStage': 'cleanup'})) from None
            finally:
                lease.release()

    def close(self, paths):
        with self.lock:
            self.closing = True
            for job in self.jobs.all():
                if not job.done:
                    job.request_cancel()
            self.lock.wait_for(lambda: not self.running, timeout=6)
        try:
            self.clear(paths)
        except (DiagnosticError, OSError) as error:
            value = record(paths.root, 'archive.cleanup.failed', 'archive', 'cleanup', provider=PROVIDER,
                           recovery='cleanup_pending',
                           evidence=merge_evidence(getattr(error, 'evidence', None), error_evidence(error),
                                                   {'subReason': 'cleanup_io_failed', 'failureStage': 'cleanup'}))
            from ..infra.log import get
            get('wechat').warning('%s · %s', value['message'], format_summary(value))


def _plaintext_lease(paths):
    return Lease(paths.provider_dir(PROVIDER) / 'live.lock')


def _root(request):
    return request.app.state.paths.corpora_root


def _snapshot_error(error):
    if isinstance(error, SnapshotError):
        return str(error)
    return '读取或写入快照失败，请核对本地文件完整性和可用空间'


def _source_code(error, default='acquire.source.unavailable'):
    return {'not_ready': 'acquire.source.not_ready', 'unsupported': 'acquire.source.unsupported',
            'changed': 'acquire.snapshot.changed'}.get(getattr(error, 'reason', None), default)


def _live_root(request):
    return request.app.state.paths.provider_dir('wechat') / 'live'


def _keystore(request):
    return Keystore(request.app.state.paths.provider_dir('wechat') / 'keys.bin')


@router.get('/accounts')
def list_accounts():
    """Report where the local WeChat client keeps its data, without reading any of it."""
    try:
        found = [dict(wxid=discovery.account_wxid(folder.name), folder=str(folder))
                 for folder in discovery.accounts()]
        return dict(accounts=found, version=discovery.install_version())
    except (OSError, ValueError) as error:
        raise DiagnosticHTTPError(503, '无法列出本机微信数据目录', 'acquire.source.unavailable',
            'acquire', 'discover', provider=PROVIDER,
            evidence=merge_evidence(error_evidence(error),
                                    {'subReason': 'data_root_not_found', 'failureStage': 'discover'})) from None


@router.post('/connect', status_code=202)
def connect_client(request: Request, body: dict = Body(default={})):
    """List the groups in the running client. No message database is decrypted."""
    workspace = request.app.state.wechat
    folder = body.get('folder')
    if folder is not None and (not isinstance(folder, str) or len(folder) > 4096):
        raise HTTPException(400, '请选择有效的微信数据目录')
    target = _live_root(request) / 'discovery'
    store = _keystore(request)

    def work(job):
        def progress(message):
            job.stage = 'connect'
            job.message = message
        try:
            selection = native.connect((folder or '').strip() or _default_folder(), target,
                                       keystore=store, stopped=job.cancel_flag.is_set, progress=progress)
        except InterruptedError:
            raise
        except (SnapshotError, DiscoveryError, KeyRecoveryError, OSError, sqlite3.Error) as error:
            # The task runner logs exceptions. Keep native paths and source values out of logs.
            raise DiagnosticError(
                _source_code(error), 'acquire', 'connect', provider=PROVIDER,
                evidence=merge_evidence(error_evidence(error), {'failureStage': 'connect'}),
                message=str(error) if isinstance(error, (SnapshotError, DiscoveryError, KeyRecoveryError)) else None,
            ) from None
        # The keys stay in this process; the workbench only ever sees the group list.
        workspace.selection = selection
        return dict(wechatVersion=selection['wechatVersion'], archiveKey=selection['archiveKey'],
                    groups=[dict(id=group['id'], name=group['name']) for group in selection['groups']])

    job = workspace.start(request.app.state.paths, work, label='连接微信', component='acquire', stage='connect')
    return {'jobId': job.analysis_id}


@router.post('/prepare', status_code=202)
def prepare_group(request: Request, body: dict = Body(...)):
    """Decrypt and narrow the shards down to one group and one date range."""
    workspace = request.app.state.wechat
    group_id = body.get('group')
    if not isinstance(group_id, str) or not group_id.endswith('@chatroom') or len(group_id) > 256:
        raise HTTPException(400, '请选择有效的群聊')
    # The range is mandatory: a copy without one would put the group's whole history
    # on disk for a report that only reads part of it.
    start, end = _dates(body)
    selection = workspace.selection
    if not selection:
        raise DiagnosticHTTPError(409, '请先连接微信并读取群列表', 'acquire.source.not_ready',
                                  'acquire', 'prepare', provider=PROVIDER,
                                  evidence={'subReason': 'not_connected', 'failureStage': 'prepare'})
    if not any(group['id'] == group_id for group in selection['groups']):
        raise HTTPException(404, '所选群聊不在当前微信会话中')
    target = _live_root(request) / 'scoped'

    def work(job):
        def progress(message):
            job.stage = 'prepare'
            job.message = message
        try:
            info = native.prepare(selection, group_id, target, start=start, end=end,
                                  stopped=job.cancel_flag.is_set, progress=progress)
        except InterruptedError:
            raise
        except (SnapshotError, DiscoveryError, KeyRecoveryError, OSError, sqlite3.Error) as error:
            raise DiagnosticError(
                _source_code(error), 'acquire', 'prepare', provider=PROVIDER,
                evidence=merge_evidence(error_evidence(error), {'failureStage': 'prepare'}),
                message=str(error) if isinstance(error, (SnapshotError, DiscoveryError, KeyRecoveryError)) else None,
            ) from None
        return dict(manifest=info['manifest'], decryptedShards=info['decryptedShards'],
                    plaintextBytes=info['plaintextBytes'], avatars=info['avatars'])

    job = workspace.start(request.app.state.paths, work, label='准备群聊数据', component='acquire', stage='prepare')
    return {'jobId': job.analysis_id}


@router.get('/plaintext')
def plaintext_usage(request: Request):
    """Report the decrypted copies currently on disk so the workbench can show them."""
    root = _live_root(request)
    total = 0
    files = 0
    for path in root.rglob('*') if root.is_dir() else ():
        try:
            if path.is_file():
                total += path.stat().st_size
                files += 1
        except OSError:
            continue
    return dict(bytes=total, files=files)


@router.post('/plaintext/clear')
def clear_plaintext(request: Request):
    """Delete every decrypted copy. Archived messages are untouched."""
    try:
        return dict(cleared=request.app.state.wechat.clear(request.app.state.paths))
    except DiagnosticError as error:
        status = 409 if error.code == 'archive.cleanup.busy' else 500
        raise DiagnosticHTTPError(status, str(error), error.code, error.component, error.stage,
                                  provider=PROVIDER, recovery=error.recovery, evidence=error.evidence) from None


@router.post('/keys/clear')
def clear_keys(request: Request):
    """Forget the saved database keys. The next connection scans memory again."""
    return dict(cleared=_keystore(request).clear())


def _default_folder():
    root = discovery.data_root()
    if root is None:
        raise SnapshotError('未找到微信数据目录，请在微信「设置 → 文件管理」确认位置后手动填写',
                            reason='not_ready',
                            evidence={'subReason': 'data_root_not_found', 'failureStage': 'discover'})
    return str(root)


@router.get('/connect-jobs/{job_id}')
def connect_status(request: Request, job_id: str):
    job = request.app.state.wechat.jobs.get(job_id)
    if not job:
        raise HTTPException(404, '找不到连接任务，请重新连接微信')
    return dict(job.snapshot(), result=job.result if job.done else None)


def _dates(body):
    try:
        first = date.fromisoformat(body['start'])
        last = date.fromisoformat(body['end'])
        start = int(datetime.combine(first, time.min, TZ).timestamp())
        end = int(datetime.combine(last, time(23, 59, 59), TZ).timestamp())
        if start < 0 or start > end or end > MAX_TIME:
            raise ValueError
        return start, end
    except (ValueError, TypeError, KeyError, OverflowError):
        raise HTTPException(400, '请选择有效的起止日期') from None


@router.post('/connect-jobs/{job_id}/cancel')
def cancel_connect(request: Request, job_id: str):
    job = request.app.state.wechat.jobs.get(job_id)
    if not job:
        raise HTTPException(404, '找不到连接任务，请重新连接微信')
    if not job.done:
        job.request_cancel()
    return connect_status(request, job_id)


@router.post('/inspect')
def inspect_source(request: Request, body: dict = Body(...)):
    path = body.get('path')
    if not isinstance(path, str) or not path.strip() or len(path) > 4096:
        raise HTTPException(400, '请输入本地快照清单的完整路径')
    try:
        snapshot = load(path.strip())
    except SnapshotError as error:
        raise DiagnosticHTTPError(
            400, _snapshot_error(error), _source_code(error), 'acquire', 'inspect', provider=PROVIDER,
            evidence=merge_evidence(error_evidence(error), {'failureStage': 'manifest_load'}),
        ) from None
    workspace = request.app.state.wechat
    token = workspace.remember(workspace.inputs, snapshot)
    return dict(sourceToken=token, wechatVersion=snapshot.version, shardCount=len(snapshot.shards),
                groups=[dict(id=group.id, name=group.name) for group in snapshot.groups])


@router.post('/preview')
def preview_source(request: Request, body: dict = Body(...)):
    workspace = request.app.state.wechat
    snapshot = workspace.get(workspace.inputs, body.get('sourceToken'))
    start, end = _dates(body)
    try:
        group = snapshot.group(body.get('group'))
        counts = preview(snapshot, group, start, end)
    except (SnapshotError, OSError, sqlite3.Error) as error:
        raise DiagnosticHTTPError(
            400, _snapshot_error(error), _source_code(error), 'acquire', 'preview', provider=PROVIDER,
            evidence=merge_evidence(error_evidence(error), {'failureStage': 'preview'}),
        ) from None
    token = workspace.remember(workspace.previews, (snapshot, group, start, end, counts))
    return dict({key: value for key, value in counts.items() if key != 'receipt'}, previewToken=token)


@router.post('/archive', status_code=202)
def start_archive(request: Request, body: dict = Body(...)):
    workspace = request.app.state.wechat
    snapshot, group, start, end, counts = workspace.get(workspace.previews, body.get('previewToken'))
    if not counts['read']:
        raise HTTPException(409, '所选日期范围没有可归档的记录')
    root = _root(request)

    def work(job):
        def progress(stage, processed):
            job.stage = stage
            job.message = {'archive': '正在提交原始记录', 'project': '正在归一化并核对',
                           'freeze': '正在冻结归档并校验发布'}[stage]
            offset, weight = {'archive': (0., .70), 'project': (.70, .25), 'freeze': (.95, .04)}[stage]
            job.progress = offset + min(processed / counts['read'], 1.) * weight
        try:
            return acquire(root, snapshot, group, start, end, counts, stopped=job.cancel_flag.is_set, progress=progress)
        except InterruptedError:
            raise
        except (OSError, sqlite3.Error, ValueError, RuntimeError) as error:
            # The task runner logs exceptions. Keep native paths and source value errors out of logs.
            raise DiagnosticError(
                _source_code(error, 'archive.write.failed'), 'archive', job.stage,
                recovery='not_published', provider=PROVIDER,
                evidence=merge_evidence(error_evidence(error), {'failureStage': 'archive_write'}),
                message=str(error) if isinstance(error, SnapshotError) else None,
            ) from None

    job = workspace.start(request.app.state.paths, work, label='微信归档', component='archive', stage='archive')
    return {'jobId': job.analysis_id}


def _archive_job(request, job_id):
    job = request.app.state.wechat.jobs.get(job_id)
    if not job:
        raise HTTPException(404, '找不到归档任务，请查看已完成归档或重新预览')
    return job


@router.get('/archive-jobs/{job_id}')
def archive_status(request: Request, job_id: str):
    job = _archive_job(request, job_id)
    return dict(job.snapshot(), result=job.result if job.done else None)


@router.post('/archive-jobs/{job_id}/cancel')
def cancel_archive(request: Request, job_id: str):
    job = _archive_job(request, job_id)
    if not job.done:
        job.request_cancel()
    return archive_status(request, job_id)


def _publications(store, dataset_id=None):
    if dataset_id:
        rows = store.db.execute('SELECT summary FROM wechat_publications WHERE dataset_id=?', (dataset_id,))
    else:
        rows = store.db.execute('''SELECT p.summary FROM wechat_publications p
            JOIN datasets d USING(dataset_id) ORDER BY d.snapshot_id DESC''')
    return [json.loads(row[0]) for row in rows]


@router.get('/archives')
def list_archives(request: Request):
    result = []
    failures = {}
    failure_evidence = {}
    for path in request.app.state.paths.corpora_root.glob('corpora/*/corpus.sqlite3'):
        if path.is_symlink() or path.parent.is_symlink():
            continue
        provider = None
        try:
            with Corpus(path, readonly=True) as store:
                if store.meta.get('provider') != PROVIDER:
                    continue
                provider = PROVIDER
                result.extend(_publications(store))
        except (OSError, ValueError, sqlite3.Error) as error:
            failures[provider] = failures.get(provider, 0) + 1
            if provider not in failure_evidence:
                failure_evidence[provider] = error_evidence(error)
    operation = getattr(request.state, 'archive_list_operation', None)
    diagnostics = [record(request.app.state.paths.root, 'archive.list.partial_failure', 'archive', 'list',
        recovery='partial_results', provider=provider,
        evidence=merge_evidence({'failedCount': count, 'subReason': 'archive_list_failed'},
                                failure_evidence.get(provider)),
        operation=operation)
        for provider, count in failures.items()]
    return {'archives': result, 'diagnostics': diagnostics}


@router.get('/archives/{corpus_id}/{dataset_id}/group-avatar')
def wechat_archive_group_avatar(request: Request, corpus_id: str, dataset_id: str):
    if not (IDENT.fullmatch(corpus_id) and IDENT.fullmatch(dataset_id)):
        raise HTTPException(400, '归档标识无效')
    path = corpus_path(_root(request), corpus_id)
    if not path.is_file():
        raise HTTPException(404, '找不到归档群头像')
    try:
        data = archive_group_avatar(path, dataset_id)
    except (OSError, ValueError, sqlite3.Error):
        data = None
    if not data:
        raise HTTPException(404, '该归档暂无群头像')
    return Response(data, media_type='image/webp', headers={'Cache-Control': 'private, max-age=3600'})


@router.post('/archives/{corpus_id}/{dataset_id}/analyze', status_code=202)
def analyze(request: Request, corpus_id: str, dataset_id: str, body: dict = Body(default={})):
    if not (IDENT.fullmatch(corpus_id) and IDENT.fullmatch(dataset_id)):
        raise HTTPException(400, '归档标识无效')
    from .providers import submit_archive
    return submit_archive(request, corpus_id, dataset_id, body, expected_provider=PROVIDER)


@router.delete('/archives/{corpus_id}/{dataset_id}')
def delete_archive(request: Request, corpus_id: str, dataset_id: str):
    if not (IDENT.fullmatch(corpus_id) and IDENT.fullmatch(dataset_id)):
        raise HTTPException(400, '归档标识无效')
    state = request.app.state
    paths = state.paths
    workspace = state.wechat
    path = corpus_path(paths.corpora_root.resolve(), corpus_id)
    with state.analysis_input_lock, workspace.lock:
        if workspace.running:
            raise HTTPException(409, '请等待当前微信任务完成或取消后再删除')
        if path.is_symlink() or path.parent.is_symlink() or not path.is_file():
            raise HTTPException(404, '找不到所选归档')
        if path.parent.resolve() != path.parent:
            raise HTTPException(404, '找不到所选归档')
        lease = Lease(path.parent / 'wechat.lock')
        if not lease.acquire():
            raise HTTPException(409, '该群归档正在写入，请稍后重试')
        try:
            try:
                with Corpus(path) as store:
                    if store.meta.get('provider') != PROVIDER:
                        raise HTTPException(404, '找不到所选归档')
                    has_table = store.db.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='wechat_publications'"
                    ).fetchone()
                    if not has_table:
                        raise HTTPException(404, '找不到所选归档')
                    row = store.db.execute(
                        'SELECT 1 FROM wechat_publications WHERE dataset_id=?', (dataset_id,)
                    ).fetchone()
                    if row is None:
                        raise HTTPException(404, '找不到所选归档')
                    with store.db:
                        store.db.execute('DELETE FROM wechat_publications WHERE dataset_id=?', (dataset_id,))
                        store.db.execute('DELETE FROM dataset_pins WHERE owner=?', ('wechat-' + dataset_id,))
            except HTTPException:
                raise
            except (OSError, ValueError, sqlite3.Error) as error:
                raise DiagnosticHTTPError(
                    500, '无法删除聊天记录，请检查数据目录后重试', 'operation.failed',
                    'archive', 'write', provider=PROVIDER,
                    evidence=merge_evidence(error_evidence(error),
                                            {'subReason': 'archive_delete_failed', 'failureStage': 'archive_write'}),
                ) from None
        finally:
            lease.release()
        archive_result = None
        manager = state.napcat_tasks
        with manager.lock:
            if not manager.thread or not manager.thread.is_alive():
                from ..corpus.archive_cleanup import delete_unreferenced
                try:
                    archive_result = delete_unreferenced(
                        paths.root, corpus_id, capture_lease=manager.lease
                    )
                except (RuntimeError, OSError):
                    pass
    return {
        'corpusId': corpus_id,
        'datasetId': dataset_id,
        'removed': True,
        'archiveRemoved': bool(archive_result),
        'reclaimedBytes': archive_result['reclaimedBytes'] if archive_result else 0,
    }
