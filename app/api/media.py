"""Report demand manifests and explicit selective downloads."""

import sqlite3
import uuid

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import Response

from .analysis import _load, _scene, _UNSET_PLAN, _saved_plan, _dataset_reference
from .system import _require_local_origin
from ..compose.expand import expand
from ..infra import asset_store, plan_store
from ..infra.jobs import start_task
from ..media import plan, store

router = APIRouter(prefix="/api")


def layouts(request, analysis_id, body):
    snapshot, manifest, group = _scene(
        request, analysis_id, body.get("template"), body.get("plan", _UNSET_PLAN)
    )
    personal = personal_layout(manifest, snapshot, group)
    return snapshot, group, personal


def personal_layout(manifest, snapshot, group):
    if "personal_entry" in snapshot.get("privacy", {}).get("hide", []):
        return {"scenes": []}
    return expand(manifest, snapshot, group.get("plan"), scope="person")


def render_bundle(request, snapshot, manifest, layout, *, preview=False, full_plan=_UNSET_PLAN):
    if layout.get("scope") == "person":
        group = expand(
            manifest,
            snapshot,
            _saved_plan(request, snapshot["analysisId"]) if full_plan is _UNSET_PLAN else full_plan,
        )
    else:
        group = layout
    personal = personal_layout(manifest, snapshot, group)
    return store.bundle(request.app.state.paths, snapshot, group, personal, preview=preview)


@router.post("/analysis/{analysis_id}/media/manifest")
def manifest(request: Request, analysis_id: str, body: dict = Body(...)):
    snapshot, group, personal = layouts(request, analysis_id, body)
    result = store.selection(request.app.state.paths, snapshot, group, personal)
    active = active_job(request, analysis_id)
    result["activeJob"] = active.analysis_id if active else None
    return result


def _source_export(request, snapshot):
    from ..corpus.snapshot import open_export
    reference = _dataset_reference(request, snapshot)
    if not reference:
        raise HTTPException(424, '缺少消息库引用，请重新获取聊天记录')
    try:
        return open_export(request.app.state.paths.root / 'napcat', reference)
    except (OSError, ValueError, sqlite3.Error):
        raise HTTPException(424, '无法打开消息库，请重新获取聊天记录') from None


@router.get("/analysis/{analysis_id}/media/connection")
def media_connection(request: Request, analysis_id: str):
    _require_local_origin(request)
    export = _source_export(request, _load(request, analysis_id))
    status = request.app.state.napcat.status()
    if not status['connected']:
        if status['running']:
            return dict(state='starting', message=status['message'])
        if not status['prepared']:
            return dict(state='unprepared', message='请先准备 NapCat 运行环境')
        return dict(state='stopped', message='NapCat 未连接')
    account = status.get('account') or {}
    uin = str(account.get('uin') or '')
    if uin in {'', '0'} or account.get('online') is False:
        return dict(state='login', message='请在 QQ 窗口登录或完成账号验证')
    if uin != str(export.meta.raw['account']):
        return dict(state='wrongAccount', message='请切换到此报告的原 QQ 账号')
    if status.get('busy'):
        return dict(state='busy', message='QQ 正在处理其他查询')
    return dict(state='ready', message='NapCat 已连接，原 QQ 账号在线')


def active_job(request, analysis_id):
    return next(
        (
            job
            for job in request.app.state.media_jobs.all()
            if not job.done and job.json_path == analysis_id
        ),
        None,
    )


@router.put("/analysis/{analysis_id}/media/options")
def options(request: Request, analysis_id: str, body: dict = Body(...)):
    _require_local_origin(request)
    _load(request, analysis_id)
    try:
        value = plan.settings(body)
        with store.LOCK:
            if active_job(request, analysis_id):
                raise HTTPException(409, "请先停止正在获取的任务，再修改素材配置")
            saved = store.state(request.app.state.paths, analysis_id)
            saved["options"] = value
            store.save(request.app.state.paths, analysis_id, saved)
        return value
    except ValueError as error:
        raise HTTPException(400, str(error)) from None


@router.post("/analysis/{analysis_id}/media/fetch")
def fetch(request: Request, analysis_id: str, body: dict = Body(...)):
    _require_local_origin(request)
    snapshot, group, personal = layouts(request, analysis_id, body)
    selected = store.selection(request.app.state.paths, snapshot, group, personal)
    if body.get("keys") != selected["selected"]:
        raise HTTPException(409, "素材需求已变化，请刷新清单后重新获取")
    export = _source_export(request, snapshot)
    job_id = "media-" + uuid.uuid4().hex

    def work(job):
        job.json_path = analysis_id
        return store.fetch_to_target(request.app.state.paths, snapshot, group, personal, selected["options"], export, job)

    with request.app.state.analysis_input_lock, store.LOCK:
        _load(request, analysis_id)
        active = active_job(request, analysis_id)
        if active:
            return {"jobId": active.analysis_id}
        current = store.selection(request.app.state.paths, snapshot, group, personal)
        if current["selected"] != selected["selected"] or current["options"] != selected["options"]:
            raise HTTPException(409, "素材需求已变化，请刷新清单")
        job = start_task(request.app.state.media_jobs, job_id, work, label="报告素材获取")
        job.json_path = analysis_id
    return {"jobId": job_id}


@router.get("/media/jobs/{job_id}")
def status(request: Request, job_id: str):
    job = request.app.state.media_jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "没有这次素材任务")
    status = job.snapshot()
    result = job.result
    if status['stage'] == 'done' and result is not None:
        ready = result['ready']
        total = result.get('total', result.get('requested', 0))
        status['message'] = f'已获取 {ready} / {total} 张'
        if ready < total:
            status['message'] += f'，缺失 {total - ready} 张'
        if skipped := result.get('onlineSkipped'):
            status['message'] += f'，其中 {skipped} 张未执行 NapCat 在线获取'
    return {**status, 'result': result}


@router.post("/media/jobs/{job_id}/cancel")
def cancel(request: Request, job_id: str):
    _require_local_origin(request)
    job = request.app.state.media_jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "没有这次素材任务")
    job.request_cancel()
    return job.snapshot()


@router.get("/analysis/{analysis_id}/media/image/{key:path}")
def image(request: Request, analysis_id: str, key: str):
    snapshot = _load(request, analysis_id)
    asset = store.state(request.app.state.paths, analysis_id)["assets"].get(key, {})
    if asset.get("status") != "ready":
        raise HTTPException(404, "素材未获取")
    try:
        data = asset_store.read(
            request.app.state.paths.assets,
            snapshot["provenance"].get("uploadId", analysis_id),
            asset["resourceId"],
        )
    except (OSError, ValueError):
        raise HTTPException(404, "素材已缺失，请重新获取") from None
    return Response(
        data, media_type=asset["mime"], headers={"Cache-Control": "private, max-age=3600"}
    )
