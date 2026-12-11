"""One entry point for managed QQ startup, durable acquisition and analysis."""
from __future__ import annotations

import logging
import json
import sqlite3
import time
from datetime import datetime

from fastapi import APIRouter, Body, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from .system import _require_local_origin
from ..napcat.history import History, HistoryNotFound, date_range, TZ
from ..napcat.client import ConnectionError
from ..infra import analysis_store
from ..infra.storage import bytes_at, corpus_storage
from ..napcat.runtime import atomic_json, error_message
from ..corpus import Corpus
from ..corpus.archive_cleanup import delete_unreferenced, unreferenced
from ..corpus.store import corpus_db_bytes, corpus_path
from ..corpus.snapshot import open_export,SELECT_MESSAGE
from ..infra.log import get
from ..infra.diagnostics import error_evidence, merge_evidence
from .diagnostics import DiagnosticHTTPError

router = APIRouter(prefix='/api/napcat')
_LOG = get('napcat')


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
        _LOG.info('QQ 连接 · 运行环境已准备')
        return runtime.status()
    except (ValueError, OSError) as error:
        logging.getLogger(__name__).exception('NapCat runtime preparation failed')
        raise DiagnosticHTTPError(
            400, error_message(error), 'acquire.source.unavailable', 'acquire', 'prepare',
            provider='napcat',
            evidence=merge_evidence(error_evidence(error),
                                    {'subReason': 'runtime_prepare_failed', 'failureStage': 'runtime_start'}),
        ) from None


@router.post('/bridge')
def configure_bridge(request: Request, body: dict = Body(...)):
    try:
        runtime = local(request)
        result = runtime.configure_bridge(body)
        _LOG.info('QQ 连接 · 桥接模式已更新为 %s', result.get('mode'))
        return result
    except (ValueError, OSError) as error:
        logging.getLogger(__name__).exception('NapCat bridge configuration failed')
        raise DiagnosticHTTPError(
            400, error_message(error), 'acquire.source.unavailable', 'acquire', 'prepare',
            provider='napcat',
            evidence=merge_evidence(error_evidence(error), {'subReason': 'bridge_config_failed'}),
        ) from None


@router.get('/external/plugin')
def external_plugin(request: Request):
    try:
        return local(request).external_plugin_setup()
    except (ValueError, OSError) as error:
        logging.getLogger(__name__).exception('NapCat external plugin setup failed')
        raise DiagnosticHTTPError(
            400, error_message(error), 'acquire.source.unavailable', 'acquire', 'prepare',
            provider='napcat',
            evidence=merge_evidence(error_evidence(error), {'subReason': 'plugin_export_failed'}),
        ) from None


@router.post('/start')
def start(request: Request):
    try:
        return local(request).start()
    except (ValueError, OSError) as error:
        logging.getLogger(__name__).exception('NapCat managed startup failed')
        raise DiagnosticHTTPError(
            400, error_message(error), 'acquire.source.not_ready', 'acquire', 'connect',
            provider='napcat',
            evidence=merge_evidence(error_evidence(error),
                                    {'subReason': 'runtime_start_failed', 'failureStage': 'runtime_start'}),
        ) from None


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
    except (ValueError, OSError, KeyError, TypeError) as error:
        raise DiagnosticHTTPError(
            503, '群列表暂不可用，请确认 QQ 已登录后重试',
            'acquire.source.unavailable', 'acquire', 'discover', provider='napcat',
            evidence=merge_evidence(error_evidence(error), {'subReason': 'groups_fetch_failed'}),
        ) from None


@router.get('/tasks')
def tasks(request: Request):
    local(request)
    manager = request.app.state.napcat_tasks
    with manager.lock:
        rows = [_analysis_states(request, row) for row in manager.list()]
    sizes = {ident: corpus_db_bytes(manager.root, ident)
             for ident in dict.fromkeys(row['spec']['corpusId'] for row in rows)}
    for row in rows:
        row['corpusDbBytes'] = sizes[row['spec']['corpusId']]
    return rows


@router.get('/corpora/unreferenced')
def unreferenced_corpora(request: Request):
    runtime = local(request)
    return unreferenced(runtime.root.parent)


@router.delete('/corpora/{corpus_id}')
def delete_unreferenced_corpus(request: Request, corpus_id: str):
    local(request)
    manager = request.app.state.napcat_tasks
    with manager.lock:
        if manager.thread and manager.thread.is_alive():
            raise HTTPException(409, '请先暂停聊天获取，再清理本机归档')
        if not manager.lease.acquire():
            raise HTTPException(409, '另一个程序正在使用聊天归档')
        try:
            try:
                result = delete_unreferenced(manager.root.parent, corpus_id,
                                             capture_lease=manager.lease)
            except ValueError as error:
                raise HTTPException(400, str(error)) from None
            except RuntimeError as error:
                raise HTTPException(409, str(error)) from None
            except OSError as error:
                raise DiagnosticHTTPError(
                    500, '无法移除聊天归档文件，请关闭其他程序后重试', 'operation.failed',
                    'storage', 'write', provider='napcat',
                    evidence=merge_evidence(error_evidence(error), {'subReason': 'archive_delete_failed'}),
                ) from None
        finally:
            manager.lease.release()
    if result is None:
        raise HTTPException(404, '找不到可清理的孤立归档')
    return result


def _analysis_states(request, state):
    folder = request.app.state.napcat.root / 'tasks' / state['id']
    if 'analyses' not in state and state.get('dataset'):
        recovered = []
        for file in request.app.state.paths.analyses.glob('*.json'):
            try:
                snapshot = analysis_store.read(request.app.state.paths.analyses, file.stem)
                from .analysis import _dataset_reference
                if _dataset_reference(request,snapshot) == state['dataset']:
                    recovered.append(dict(analysisId=file.stem, stage='done', done=True,
                                          privacy=snapshot.get('privacy', {}).get('mode', 'private')))
            except (OSError, ValueError, HTTPException):
                continue
        state['analyses'] = list(reversed(recovered))
        atomic_json(folder / 'analyses.json', state['analyses'])
    analyses = []
    for row in state.get('analyses', []):
        job = request.app.state.analysis_supervisor.refresh(row['analysisId'])
        path = analysis_store.analysis_path(request.app.state.paths.analyses, row['analysisId'])
        if job:
            row.update(job.snapshot())
        elif path.is_file():
            row.update(done=True, stage='done', progress=1.0, message='分析已完成')
        else:
            continue
        if row['stage'] == 'done':
            try:
                row['bytes'] = path.stat().st_size
            except FileNotFoundError:
                continue
        analyses.append(row)
    if 'analyses' in state:
        state['analyses'] = analyses
    return state


@router.post('/tasks')
def create_task(request: Request, body: dict = Body(...)):
    runtime = local(request)
    manager = request.app.state.napcat_tasks
    try:
        login = runtime.client.status()['account']
        account = login['uin']
        if not account or account == '0' or login.get('online') is False:
            raise ValueError('请先在 QQ 窗口登录或完成验证')
        start, end = date_range(body.get('start', ''), body.get('end', ''))
        refresh = body.get('refresh') is True
        prefetch_media = body.get('prefetchMedia', True)
        if type(prefetch_media) is not bool:
            raise ValueError('报告素材预取选项无效')
        with manager.lock:
            if not refresh:
                for saved in manager.list():
                    spec = saved['spec']
                    same_end_day = datetime.fromtimestamp(spec['end'], TZ).date() == datetime.fromtimestamp(end, TZ).date()
                    if spec['account'] == str(account) and spec['group'] == str(body.get('group', '')) and spec['start'] == start and same_end_day:
                        # A repeated click reopens saved work. Updating through now is explicit.
                        return _analysis_states(request, dict(saved, reused=True))
            if manager.thread and manager.thread.is_alive():
                raise ValueError('当前已有获取任务，请先暂停或等待完成')
            job_id = History.create(runtime.root, account, body.get('group', ''), body.get('name', ''),
                                    body.get('start', ''), body.get('end', ''), refresh=refresh,
                                    prefetch_media=prefetch_media)
            return manager.start(job_id)
    except (ValueError, KeyError) as error:
        raise HTTPException(400, str(error) if isinstance(error, ValueError) else '请先登录 QQ') from None


@router.get('/tasks/{job_id}')
def task(request: Request, job_id: str):
    local(request)
    manager = request.app.state.napcat_tasks
    try:
        with manager.lock:
            state = _analysis_states(request, manager.get(job_id))
    except HistoryNotFound as error:
        raise HTTPException(404, str(error)) from None
    except ValueError as error:
        raise HTTPException(404, str(error)) from None
    except OSError as error:
        raise DiagnosticHTTPError(
            500, '无法读取聊天任务文件', 'operation.failed', 'acquire', 'read',
            provider='napcat',
            evidence=merge_evidence(error_evidence(error), {'subReason': 'storage_inspect_failed'}),
        ) from None
    state['corpusDbBytes'] = corpus_db_bytes(manager.root, state['spec']['corpusId'])
    return state


@router.get('/tasks/{job_id}/members')
def task_members(request: Request, job_id: str, startMs: int = Query(0, ge=0), endMs: int = Query(0, ge=0)):
    local(request)
    if endMs and startMs > endMs:
        raise HTTPException(400, '开始时间不能晚于结束时间')
    state = task(request, job_id)
    if state['status'] not in ('complete', 'complete_with_warnings') or not state.get('dataset'):
        raise HTTPException(409, '请先完成并核验聊天获取任务')
    from ..corpus.members import list_corpus_members
    from .analysis import _corpus_identity
    try:
        export = open_export(request.app.state.napcat.root, state['dataset'])
        identity = _corpus_identity(export)
        members = list_corpus_members(export, identity, start_ms=startMs, end_ms=endMs)
    except (OSError, ValueError, sqlite3.Error) as error:
        detail = str(error) if isinstance(error, ValueError) else '请检查归档数据或权限后重试'
        raise DiagnosticHTTPError(
            409, '无法读取聊天记录成员列表：' + detail, 'request.rejected',
            'archive', 'read', provider='napcat',
            evidence=merge_evidence(error_evidence(error), {'subReason': 'archive_members_failed'}),
        ) from None
    return {'members': members, 'addressing': 'uin'}


@router.get('/tasks/{job_id}/storage')
def task_storage(request: Request, job_id: str):
    local(request)
    manager = request.app.state.napcat_tasks
    try:
        with manager.lock:
            saved = manager.get(job_id)
        root = request.app.state.paths.root.resolve()
        archive = corpus_path(manager.root, saved['spec']['corpusId']).parent
        rows = corpus_storage(root, archive)
        size = bytes_at(root, manager.root / 'tasks' / job_id)
    except ValueError as error:
        raise HTTPException(404, str(error)) from None
    except OSError as error:
        raise DiagnosticHTTPError(
            500, '无法读取聊天任务的磁盘占用', 'operation.failed',
            'storage', 'read', provider='napcat',
            evidence=merge_evidence(error_evidence(error), {'subReason': 'storage_inspect_failed'}),
        ) from None
    if size:
        rows.append(dict(key='task', label='获取任务文件', bytes=size, shared=False))
    return dict(rows=rows)


@router.delete('/tasks/{job_id}')
def delete_task(request: Request, job_id: str):
    local(request)
    try:
        result = request.app.state.napcat_tasks.delete(job_id)
    except HistoryNotFound as error:
        raise HTTPException(404, str(error)) from None
    except ValueError as error:
        raise HTTPException(409, str(error)) from None
    except (OSError, sqlite3.Error) as error:
        raise DiagnosticHTTPError(
            500, '无法删除聊天记录，请检查数据目录后重试', 'operation.failed',
            'archive', 'write', provider='napcat',
            evidence=merge_evidence(error_evidence(error), {'subReason': 'archive_delete_failed'}),
        ) from None
    return result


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
        raise DiagnosticHTTPError(
            409, error_message(error), 'request.rejected',
            'acquire', 'prepare', provider='napcat',
            evidence=error_evidence(error),
        ) from None


@router.get('/tasks/{job_id}/download')
def download(request: Request, job_id: str):
    root = local(request).root
    try:
        state = request.app.state.napcat_tasks.get(job_id)
    except ValueError as error:
        raise HTTPException(404, str(error)) from None
    if state['status'] not in ('complete', 'complete_with_warnings'):
        raise HTTPException(409, '任务尚未完成，请先续传')
    reference = state['dataset']
    def stream():
        import zstandard
        from ..corpus.codec import dumps
        compressor = zstandard.ZstdCompressor(level=3).compressobj()
        _LOG.info('聊天记录下载 %s · 开始 · %d 条', job_id[:8], state['messages'])
        # StreamingResponse can resume each sequential chunk on a different worker thread.
        with Corpus(corpus_path(root,reference['corpusId']),readonly=True,check_same_thread=False) as corpus:
            corpus.db.execute('BEGIN')
            dataset = corpus.dataset(reference['datasetId'])
            if dataset.as_dict() != reference:
                raise ValueError('数据集版本不匹配')
            header = dict(format='groupreport-raw-ndjson',version=1,dataset=reference,
                account=corpus.meta['account'],group=corpus.meta['group'],name=state['spec']['name'])
            pending = bytearray((dumps(header)+'\n').encode())
            for message in corpus.snapshot_raw_bytes(dataset.dataset_id):
                if len(pending) + len(message) >= 128 * 1024:
                    block = compressor.compress(pending)
                    if block:
                        yield block
                    pending.clear()
                pending.extend(message)
                pending.append(10)
            if pending:
                block = compressor.compress(pending)
                if block:
                    yield block
            yield compressor.flush()
        _LOG.info('聊天记录下载 %s · 已完成', job_id[:8])
    return StreamingResponse(stream(),media_type='application/zstd',
        headers={'Content-Disposition':'attachment; filename="napcat-history.jsonl.zst"'})


@router.post('/tasks/{job_id}/analyze')
def analyze(request: Request, job_id: str, body: dict = Body(default={})):
    from .analysis import _identity, _policy
    from ..declare.input_settings import input_settings
    state = task(request, job_id)
    if state['status'] not in ('complete', 'complete_with_warnings'):
        raise HTTPException(409, '请先完成并核验聊天获取任务')
    policy = _policy(body.get('privacy', {}))
    try:
        settings = input_settings(body.get('inputSettings', {}))
    except (ValueError, TypeError) as error:
        raise HTTPException(400, str(error)) from None
    analysis_id = _identity()
    folder = request.app.state.napcat.root / 'tasks' / job_id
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
                            privacy=policy.mode, dataset=state['dataset']))
        reference = state['dataset']
        try:
            atomic_json(folder / 'analyses.json', rows)
            request.app.state.analysis_supervisor.submit(dict(operation='native',analysisId=analysis_id,
                historyTaskId=job_id,dataset=reference,settings=settings,privacy=dict(mode=policy.mode,hide=sorted(policy.hide))))
        except Exception:
            try:
                atomic_json(folder / 'analyses.json', [row for row in rows if row['analysisId'] != analysis_id])
            except OSError:
                _LOG.exception('Cannot remove unqueued analysis from history')
            raise
    return dict(analysisId=analysis_id, stage='queued')
