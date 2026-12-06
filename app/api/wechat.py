"""Local workbench for authorized, already readable Windows WeChat snapshots."""
from __future__ import annotations

from collections import OrderedDict
from datetime import date, datetime, time, timedelta, timezone
import json
from pathlib import Path
import re
import sqlite3
from threading import Lock
from time import monotonic
from uuid import uuid4

from fastapi import APIRouter, Body, Depends, HTTPException, Request

from .analysis import _identity, _policy
from .system import require_local_api
from ..corpus.store import Corpus, corpus_path
from ..declare.input_settings import input_settings
from ..infra.jobs import JobRegistry, TaskFailure, start_task
from ..wechat.archive import PROVIDER, acquire, preview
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
    return request.app.state.paths.root / 'napcat'


def _snapshot_error(error):
    if isinstance(error, SnapshotError):
        return str(error)
    return '读取或写入快照失败，请核对本地文件完整性和可用空间'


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
