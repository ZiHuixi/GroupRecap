"""Local workbench for authorized, already readable Windows WeChat snapshots."""
from __future__ import annotations

from collections import OrderedDict
from datetime import date, datetime, time, timedelta, timezone
import json
from pathlib import Path
import re
import shutil
import sqlite3
from threading import Lock
from time import monotonic
from uuid import uuid4

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import Response

from .analysis import _identity, _policy
from .system import require_local_api
from ..corpus.store import Corpus, corpus_path
from ..declare.input_settings import input_settings
from ..infra.jobs import JobRegistry, TaskFailure, start_task
from ..wechat.archive import PROVIDER, acquire, archive_group_avatar, preview
from ..wechat import discovery, native
from ..wechat.keys import KeyRecoveryError
from ..wechat.keystore import Keystore
from ..wechat.source import MAX_TIME, SnapshotError, load

router = APIRouter(prefix='/api/wechat', dependencies=[Depends(require_local_api)])
TOKEN_TTL = 30 * 60
IDENT = re.compile(r'[a-f0-9]{32}\Z')
TZ = timezone(timedelta(hours=8))


class Workspace:
    def __init__(self):
        self.lock = Lock()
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
            raise HTTPException(409, '快照预览已过期，请重新读取')
        return row[1]


def _root(request):
    return request.app.state.paths.corpora_root


def _snapshot_error(error):
    if isinstance(error, SnapshotError):
        return str(error)
    return '读取或写入快照失败，请核对本地文件完整性和可用空间'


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
    except (OSError, ValueError):
        return dict(accounts=[], version='')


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
        except (SnapshotError, KeyRecoveryError, OSError, sqlite3.Error) as error:
            # The task runner logs exceptions. Keep native paths and source values out of logs.
            raise TaskFailure(_snapshot_error(error)) from None
        # The keys stay in this process; the workbench only ever sees the group list.
        workspace.selection = selection
        return dict(wechatVersion=selection['wechatVersion'], archiveKey=selection['archiveKey'],
                    groups=[dict(id=group['id'], name=group['name']) for group in selection['groups']])

    with workspace.lock:
        if any(not job.done for job in workspace.jobs.all()):
            raise HTTPException(409, '有微信任务正在运行，请等它完成或取消')
        job = start_task(workspace.jobs, uuid4().hex, work, label='连接微信')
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
        raise HTTPException(409, '请先连接微信并读取群列表')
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
        except (SnapshotError, KeyRecoveryError, OSError, sqlite3.Error) as error:
            raise TaskFailure(_snapshot_error(error)) from None
        return dict(manifest=info['manifest'], decryptedShards=info['decryptedShards'],
                    plaintextBytes=info['plaintextBytes'], avatars=info['avatars'])

    with workspace.lock:
        if any(not job.done for job in workspace.jobs.all()):
            raise HTTPException(409, '有微信任务正在运行，请等它完成或取消')
        job = start_task(workspace.jobs, uuid4().hex, work, label='准备群聊数据')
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
    root = _live_root(request)
    removed = False
    if root.is_dir():
        shutil.rmtree(root, ignore_errors=True)
        removed = True
    return dict(cleared=removed)


@router.post('/keys/clear')
def clear_keys(request: Request):
    """Forget the saved database keys. The next connection scans memory again."""
    return dict(cleared=_keystore(request).clear())


def _default_folder():
    root = discovery.data_root()
    if root is None:
        raise SnapshotError('未找到微信数据目录，请在微信「设置 → 文件管理」确认位置后手动填写')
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
        raise HTTPException(400, _snapshot_error(error)) from None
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
        raise HTTPException(400, _snapshot_error(error)) from None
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
            job.message = '正在提交原始记录' if stage == 'archive' else '正在归一化并核对'
            job.progress = (.70 if stage == 'project' else 0.) + min(
                processed / counts['read'], 1.) * (.25 if stage == 'project' else .70)
        try:
            return acquire(root, snapshot, group, start, end, counts, stopped=job.cancel_flag.is_set, progress=progress)
        except (SnapshotError, OSError, sqlite3.Error, ValueError) as error:
            # The task runner logs exceptions. Keep native paths and source value errors out of logs.
            raise TaskFailure(_snapshot_error(error)) from None

    with workspace.lock:
        if any(not job.done for job in workspace.jobs.all()):
            raise HTTPException(409, '有微信归档任务正在运行，请等它完成或取消')
        job = start_task(workspace.jobs, uuid4().hex, work, label='微信归档')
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


def _publications(path, dataset_id=None):
    with Corpus(path, readonly=True) as store:
        if store.meta.get('provider') != PROVIDER:
            return []
        if dataset_id:
            rows = store.db.execute('SELECT summary FROM wechat_publications WHERE dataset_id=?', (dataset_id,))
        else:
            rows = store.db.execute('''SELECT p.summary FROM wechat_publications p
                JOIN datasets d USING(dataset_id) ORDER BY d.snapshot_id DESC''')
        return [json.loads(row[0]) for row in rows]


@router.get('/archives')
def list_archives(request: Request):
    result = []
    for path in Path(_root(request)).glob('corpora/*/corpus.sqlite3'):
        if path.is_symlink() or path.parent.is_symlink():
            continue
        try:
            result.extend(_publications(path))
        except (OSError, ValueError, sqlite3.Error):
            continue
    return {'archives': result}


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
    policy = _policy(body.get('privacy', {}))
    try:
        path = corpus_path(_root(request), corpus_id)
        values = _publications(path, dataset_id) if path.is_file() else []
        if not values:
            raise HTTPException(404, '找不到已完成的微信归档')
        summary = values[0]
        if not summary['archived']:
            raise HTTPException(409, '归档没有可确定日期的消息')
        dataset = summary['dataset']
        settings = input_settings(dict(startMs=dataset['startMs'], endMs=dataset['endMs']))
        analysis_id = _identity()
        request.app.state.analysis_supervisor.submit(dict(operation='native', analysisId=analysis_id,
            historySource='wechat', dataset=dataset, settings=settings,
            privacy=dict(mode=policy.mode, hide=sorted(policy.hide))))
        return {'analysisId': analysis_id}
    except (ValueError, OSError, sqlite3.Error):
        raise HTTPException(409, '当前无法启动分析，请核对归档或稍后重试') from None
