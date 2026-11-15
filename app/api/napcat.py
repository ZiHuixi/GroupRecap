"""One entry point for managed QQ startup, durable acquisition and analysis."""
from __future__ import annotations

import shutil
import logging
import json
import time
from datetime import datetime

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import FileResponse

from .system import _require_local_origin
from ..napcat.history import History, date_range, TZ
from ..napcat.client import ConnectionError
from ..infra import analysis_store
from ..infra.jobs import start_task
from ..napcat.runtime import atomic_json, error_message

router = APIRouter(prefix='/api/napcat')


def local(request):
    _require_local_origin(request)
    return request.app.state.napcat


@router.get('/status')
def status(request: Request):
    return local(request).status()


@router.post('/prepare')
def prepare(request: Request, body: dict = Body(...)):
    try:
        runtime = local(request)
        runtime.prepare(body.get('source', ''), body.get('qq', ''))
        return runtime.status()
    except (ValueError, OSError) as error:
        logging.getLogger(__name__).exception('NapCat runtime preparation failed')
        raise HTTPException(400, error_message(error)) from None


@router.post('/start')
def start(request: Request):
    try:
        return local(request).start()
    except (ValueError, OSError) as error:
        logging.getLogger(__name__).exception('NapCat managed startup failed')
        raise HTTPException(400, error_message(error)) from None


@router.post('/stop')
def stop(request: Request):
    runtime = local(request)
    tasks = request.app.state.napcat_tasks
    if tasks.active:
        tasks.pause(tasks.active)
    runtime.stop()
    return runtime.status()


@router.get('/groups')
def groups(request: Request, cached: bool = False):
    runtime = local(request)
    try:
        if cached:
            try:
                saved = json.loads((runtime.root / 'groups.json').read_text(encoding='utf-8'))
                account = (runtime.client.status().get('account') or {}).get('uin')
                return saved['groups'] if str(account) == str(saved['account']) else []
            except (OSError, ValueError, KeyError):
                return []
        account = runtime.client.status()['account']['uin']
        result = runtime.client.query('groups', account)
        if isinstance(result, dict):
            result = result.get('groupList') or result.get('data') or list(result.values())
        if not isinstance(result, list):
            raise ValueError('群列表返回格式无效')
        rows = []
        for group in result:
            if not isinstance(group, dict):
                continue
            ident = str(group.get('groupCode') or group.get('group_id') or '')
            if not ident.isascii() or not ident.isdigit():
                continue
            rows.append(dict(id=ident, name=group.get('groupName') or group.get('group_name') or '',
                             members=group.get('memberCount') or 0,
                             avatar=f'https://p.qlogo.cn/gh/{ident}/{ident}/100'))
        atomic_json(runtime.root / 'groups.json', dict(account=str(account), groups=rows))
        return rows
    except (ValueError, ConnectionError):
        raise HTTPException(503, '群列表暂不可用，请确认 QQ 已登录后重试') from None


@router.get('/tasks')
def tasks(request: Request):
    local(request)
    return [_analysis_states(request, row) for row in request.app.state.napcat_tasks.list()]


def _analysis_states(request, state):
    folder = request.app.state.napcat.root / 'tasks' / state['id']
    if 'analyses' not in state and state.get('sha256'):
        # Recover editor links created before explicit task/report associations.
        recovered = []
        for file in request.app.state.paths.analyses.glob('*.json'):
            try:
                snapshot = analysis_store.read(request.app.state.paths.analyses, file.stem)
                if snapshot.get('provenance', {}).get('inputFingerprint') == 'sha256:' + state['sha256']:
                    recovered.append(dict(analysisId=file.stem, stage='done', done=True,
                                          privacy=snapshot.get('privacy', {}).get('mode', 'private')))
            except (OSError, ValueError):
                continue
        state['analyses'] = list(reversed(recovered))
        atomic_json(folder / 'analyses.json', state['analyses'])
    for row in state.get('analyses', []):
        job = request.app.state.analysis_jobs.get(row['analysisId'])
        if job:
            row.update(job.snapshot())
        elif analysis_store.analysis_path(request.app.state.paths.analyses, row['analysisId']).is_file():
            row.update(done=True, stage='done', progress=1.0, message='分析已完成')
        elif row.get('stage') not in ('error', 'cancelled'):
            row.update(done=True, stage='interrupted', message='上次分析未完成，可使用已保存记录重新分析')
    return state


@router.post('/tasks')
def create_task(request: Request, body: dict = Body(...)):
    runtime = local(request)
    manager = request.app.state.napcat_tasks
    try:
        account = runtime.client.status()['account']['uin']
        if not account or account == '0':
            raise ValueError('请先登录 QQ')
        start, end = date_range(body.get('start', ''), body.get('end', ''))
        with manager.lock:
            for saved in manager.list():
                spec = saved['spec']
                same_end_day = datetime.fromtimestamp(spec['end'], TZ).date() == datetime.fromtimestamp(end, TZ).date()
                if spec['account'] == str(account) and spec['group'] == str(body.get('group', '')) and spec['start'] == start and same_end_day:
                    # A repeated click reopens saved work. Updating through now is explicit.
                    return _analysis_states(request, dict(saved, reused=True))
            if manager.thread and manager.thread.is_alive():
                raise ValueError('当前已有获取任务，请先暂停或等待完成')
            job_id = History.create(runtime.root, account, body.get('group', ''), body.get('name', ''),
                                    body.get('start', ''), body.get('end', ''))
            return manager.start(job_id)
    except (ValueError, KeyError) as error:
        raise HTTPException(400, str(error) if isinstance(error, ValueError) else '请先登录 QQ') from None


@router.get('/tasks/{job_id}')
def task(request: Request, job_id: str):
    local(request)
    try:
        return _analysis_states(request, request.app.state.napcat_tasks.get(job_id))
    except ValueError as error:
        raise HTTPException(404, str(error)) from None


@router.post('/tasks/{job_id}/resume')
def resume(request: Request, job_id: str):
    local(request)
    try:
        return request.app.state.napcat_tasks.start(job_id)
    except ValueError as error:
        raise HTTPException(409, str(error)) from None


@router.post('/tasks/{job_id}/pause')
def pause(request: Request, job_id: str):
    local(request)
    return request.app.state.napcat_tasks.pause(job_id)


@router.post('/tasks/{job_id}/extend')
def extend(request: Request, job_id: str, body: dict = Body(...)):
    local(request)
    try:
        manager = request.app.state.napcat_tasks
        with manager.lock:
            manager.extend(job_id, body.get('start', ''), body.get('end', ''))
            return manager.start(job_id)
    except (ValueError, OSError) as error:
        raise HTTPException(409, error_message(error)) from None


@router.get('/tasks/{job_id}/download')
def download(request: Request, job_id: str):
    state = task(request, job_id)
    if state['status'] not in ('complete', 'complete_with_warnings'):
        raise HTTPException(409, '任务尚未完成，请先续传')
    return FileResponse(request.app.state.napcat.root / 'tasks' / job_id / 'messages.json',
                        filename='napcat-history.json', media_type='application/json')


@router.post('/tasks/{job_id}/analyze')
def analyze(request: Request, job_id: str, body: dict = Body(default={})):
    from .analysis import _identity, _input_fingerprint, _uploaded_session, _compute_publish, _policy
    from ..declare.input_settings import input_settings
    from ..declare.registry import ITEMS_BY_ID
    state = task(request, job_id)
    if state['status'] not in ('complete', 'complete_with_warnings'):
        raise HTTPException(409, '请先完成并核验聊天获取任务')
    policy = _policy(body.get('privacy', {}))
    try:
        settings = input_settings(body.get('inputSettings', {}))
    except (ValueError, TypeError) as error:
        raise HTTPException(400, str(error)) from None
    analysis_id = _identity()
    target = analysis_store.analysis_path(request.app.state.paths.uploads, analysis_id)
    source = request.app.state.napcat.root / 'tasks' / job_id / 'messages.json'
    def work(job):
        job.stage, job.message = 'load', '正在读取已获取的聊天记录'
        # Independent input retained for reanalysis even if acquisition history is archived.
        shutil.copyfile(source, target)
        fingerprint = _input_fingerprint(target)
        if fingerprint != 'sha256:' + state['sha256']:
            target.unlink(missing_ok=True)
            raise ValueError('消息快照已变化，请重新核验')
        session = _uploaded_session(target, fingerprint, settings)
        atomic_json(source.parent / 'diagnostics.json', session.export.meta.raw.get('diagnostics', {}))
        def progress(item_id, index, total):
            job.stage = 'measure' if item_id else 'publish'
            job.message = '正在分析：' + ITEMS_BY_ID[item_id].name if item_id else '正在保存分析'
            job.progress = .05 + .9 * index / max(total, 1)
            job.push('progress', job.snapshot())
        result = _compute_publish(request, session, analysis_id, policy=policy, progress=progress,
                                  should_stop=job.cancel_flag.is_set, avatar_source='api')
        return dict(analysisId=result['analysisId'])
    manager = request.app.state.napcat_tasks
    with manager.lock:
        state = task(request, job_id)
        if state['status'] not in ('complete', 'complete_with_warnings'):
            raise HTTPException(409, '聊天记录正在更新，请完成后再分析；已生成报告仍可打开')
        for row in state.get('analyses', []):
            if not row.get('done'):
                return dict(analysisId=row['analysisId'], stage=row.get('stage', 'queued'))
        # Persist the editor entry separately: history progress updates must not
        # erase it, and opening the app again must not require re-fetching QQ.
        rows = state.get('analyses', [])
        rows.insert(0, dict(analysisId=analysis_id, created=int(time.time()), stage='queued',
                            privacy=policy.mode, snapshotSha256=state['sha256']))
        atomic_json(source.parent / 'analyses.json', rows)
        start_task(request.app.state.analysis_jobs, analysis_id, work)
    return dict(analysisId=analysis_id, stage='queued')
