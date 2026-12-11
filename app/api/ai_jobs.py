"""Explicit content preview and durable, bounded AI generation jobs."""
from fastapi import APIRouter, HTTPException, Request, Query, Response
from PIL import Image

from .ai_batch import contexts, task_groups, excluded
from .analysis import _load
from .diagnostics import DiagnosticHTTPError
from ..deliver import ai_images, ai_cost
from ..deliver.ai import copy_transport, validate_config, request_messages
from ..deliver.ai_packing import prepare
from ..infra.diagnostics import error_evidence, merge_evidence

router = APIRouter(prefix='/api/ai')


def prepared(request, body):
    validate_config(body.get('base_url', ''), body.get('model', ''))
    copy_transport(body)
    for field in ('content_mode', 'analyze_images', 'review_images'):
        if type(body.get(field, False)) is not bool:
            raise ValueError('内容选项无效')
    if body.get('analyze_images') and not body.get('content_mode'):
        raise ValueError('统计模式不发送图片')
    excluded(body)
    snapshot, manifest, _ = contexts(request, body)
    body['report_id'], body['template'] = snapshot['analysisId'], manifest['id']
    for name, default in (('batch_members', 3), ('concurrency', 3), ('content_mode', False), ('analyze_images', False), ('image_limit', 20), ('base_url', ''), ('model', '')):
        body.setdefault(name, default)
    batches, owners = prepare(task_groups(request, body), body)
    resources, summary = [], {'referenced': 0, 'missing': 0, 'cached': 0, 'new': 0, 'omitted': 0, 'limit': 0}
    if body.get('analyze_images'):
        resources, summary = ai_images.plan(request.app.state.paths, snapshot, batches, body, request.app.state.db)
        ai_images.hydrate([t for batch in batches for t in batch], resources, request.app.state.db)
    return snapshot, batches, owners, resources, summary


@router.post('/batch-preview')
def preview(request: Request, body: dict):
    try:
        _, batches, owners, resources, summary = prepared(request, body)
        index = body.get('batch_index', 0)
        if type(index) is not int or index < 0:
            raise ValueError('预览批次无效')
        if batches and index >= len(batches):
            raise ValueError('预览批次超出范围')
        return {'batchCount': len(batches), 'batchIndex': index, 'owners': owners,
                'messages': request_messages(batches[index]) if batches else [], 'images': summary,
                'entries': [{'member': t['member'], 'label': t['label'], 'contentEvidence': t.get('contentEvidence', [])}
                            for t in (batches[index] if batches else [])],
                'thumbnails': [{'url': f"/api/analysis/{body['report_id']}/media/image/{r['key']}",
                                'cached': bool(request.app.state.db.get_ai_image(r['cacheId']))} for r in resources],
                'note': '下方展示本批内容样本；完整请求包含统计与写作要求，可展开核对。图片列表是全任务识图计划：未缓存图片先单独识别，再将描述分配给各自槽位。描述生成前，此预览不包含它。动态图片只取首帧。'}
    except ValueError as error:
        raise HTTPException(400, str(error)) from None


@router.post('/jobs')
def create(request: Request, body: dict):
    key = request.headers.get('X-API-Key', '').strip()
    if not key:
        raise HTTPException(400, '请填写 API Key')
    try:
        ai_cost.resolved_options(request.app.state.db, body.get('cost_options'))
        snapshot, batches, owners, resources, summary = prepared(request, body)
        state = request.app.state
        with state.analysis_input_lock:
            _load(request, snapshot['analysisId'])
            job_id = state.ai_copy_jobs.create(body, batches, owners, resources, summary, snapshot.get('roster', []), key)
            return state.ai_copy_jobs.view(job_id)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None


@router.get('/jobs/latest')
def latest(request: Request, report_id: str, template: str):
    job = next((j for j in request.app.state.db.list_ai_jobs() if j['report_id'] == report_id and j['template'] == template), None)
    return {'job': request.app.state.ai_copy_jobs.view(job['id']) if job else None}


@router.get('/jobs/{job_id}')
def status(request: Request, job_id: str, after: int = Query(0, ge=0)):
    try:
        return request.app.state.ai_copy_jobs.view(job_id, after)
    except ValueError as error:
        raise HTTPException(404, str(error)) from None


@router.get('/jobs/{job_id}/images')
def image_results(request: Request, job_id: str, response: Response):
    try:
        rows = request.app.state.ai_copy_jobs.image_results(job_id)
    except ValueError as error:
        raise HTTPException(404, str(error)) from None
    response.headers['Cache-Control'] = 'no-store'
    return {'images': rows}


@router.get('/jobs/{job_id}/images/{index}/thumbnail')
def image_thumbnail(request: Request, job_id: str, index: int):
    state = request.app.state
    job = state.db.get_ai_job(job_id)
    resources = job.get('resources', []) if job else []
    if not 0 <= index < len(resources):
        raise HTTPException(404, '本次任务没有这张图片')
    try:
        data = ai_images.thumbnail(state.paths, resources[index])
    except (OSError, ValueError, OverflowError, Image.DecompressionBombError) as error:
        raise DiagnosticHTTPError(
            404, '缩略图已无法读取', 'request.rejected', 'ai', 'fetch',
            evidence=merge_evidence(error_evidence(error), {'subReason': 'media_asset_missing'}),
        ) from None
    return Response(data, media_type='image/webp', headers={'Cache-Control': 'private, max-age=3600'})


@router.patch('/jobs/{job_id}/images/{index}')
def review_image(request: Request, job_id: str, index: int, body: dict):
    state = request.app.state
    with state.analysis_input_lock:
        job = state.db.get_ai_job(job_id)
        if not job:
            raise HTTPException(404, '任务不存在')
        snapshot = _load(request, job['report_id'])
        try:
            state.ai_copy_jobs.review_image(job_id, index, body.get('action'), body.get('description'), snapshot.get('roster', []))
        except ValueError as error:
            raise HTTPException(400, str(error)) from None
    return {'ok': True}


@router.post('/jobs/{job_id}/pause')
def pause(request: Request, job_id: str):
    try:
        request.app.state.ai_copy_jobs.pause(job_id)
        return request.app.state.ai_copy_jobs.view(job_id)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None


@router.post('/jobs/{job_id}/resume')
def resume(request: Request, job_id: str, body: dict | None = None):
    try:
        body = body or {}
        if 'cost_options' in body:
            ai_cost.resolved_options(request.app.state.db, body['cost_options'])
        state = request.app.state
        with state.analysis_input_lock:
            redo = body.get('redo_image')
            roster = []
            if redo is not None:
                if not isinstance(redo, dict):
                    raise ValueError('无效的重新识图选项')
                job = state.db.get_ai_job(job_id)
                if not job:
                    raise ValueError('任务不存在')
                roster = _load(request, job['report_id']).get('roster', [])
            state.ai_copy_jobs.resume(job_id, request.headers.get('X-API-Key', '').strip(),
                skip_images=body.get('skip_images') is True, concurrency=body.get('concurrency'),
                approve_images=body.get('approve_images') is True, redo=redo, roster=roster,
                cost_options=body.get('cost_options'), connection=body)
            return state.ai_copy_jobs.view(job_id)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
