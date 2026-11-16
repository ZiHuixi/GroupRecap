"""Report demand manifests, local QCE linkage and explicit selective downloads."""

import uuid

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import Response

from .analysis import _load, _scene, _UNSET_PLAN, _saved_plan, _dataset_reference
from .system import _require_local_origin
from ..compose.expand import expand
from ..infra import analysis_store, asset_store, plan_store
from ..infra.jobs import start_task
from ..media import plan, qce, store, discovery

router = APIRouter(prefix="/api")


@router.get("/settings/qce")
def get_settings(request: Request):
    return store.connection(request.app.state.paths)


@router.put("/settings/qce")
def put_settings(request: Request, body: dict = Body(...)):
    _require_local_origin(request)
    try:
        value = qce.settings(body)
        plan_store.write(request.app.state.paths.root / "media", "qce", value)
        return value
    except ValueError as error:
        raise HTTPException(400, str(error)) from None


@router.post("/settings/qce/test")
def test_connection(request: Request):
    _require_local_origin(request)
    bridge = qce.Bridge(store.connection(request.app.state.paths)["bridgeUrl"])
    try:
        return bridge.health()
    except Exception:
        return dict(
            connected=False,
            message="未连通；请在本机启动 QQ 和 QCE/NapCat，并核对桥接端口（与 QCE 普通 API 端口不同）",
        )
    finally:
        bridge.close()


@router.post("/settings/qce/discover")
def discover(request: Request, body: dict = Body(...)):
    _require_local_origin(request)
    try:
        return discovery.locate(qce.settings(body))
    except ValueError as error:
        raise HTTPException(400, str(error)) from None


def layouts(request, analysis_id, body):
    snapshot, manifest, group = _scene(
        request, analysis_id, body.get("template"), body.get("plan", _UNSET_PLAN)
    )
    personal = expand(manifest, snapshot, group.get("plan"), scope="person")
    return snapshot, group, personal


def render_bundle(request, snapshot, manifest, layout, *, preview=False, full_plan=_UNSET_PLAN):
    if layout.get("scope") == "person":
        group = expand(
            manifest,
            snapshot,
            _saved_plan(request, snapshot["analysisId"]) if full_plan is _UNSET_PLAN else full_plan,
        )
        personal = layout
    else:
        group, personal = layout, expand(manifest, snapshot, layout.get("plan"), scope="person")
    return store.bundle(request.app.state.paths, snapshot, group, personal, preview=preview)


@router.post("/analysis/{analysis_id}/media/manifest")
def manifest(request: Request, analysis_id: str, body: dict = Body(...)):
    snapshot, group, personal = layouts(request, analysis_id, body)
    result = store.selection(request.app.state.paths, snapshot, group, personal)
    from ..ingest.napcat import is_native
    source = analysis_store.analysis_path(request.app.state.paths.uploads, snapshot['provenance'].get('uploadId', analysis_id))
    reference = _dataset_reference(request,snapshot)
    if reference:
        from ..corpus.snapshot import open_export
        result['acquisitionSource'] = 'qce' if open_export(request.app.state.paths.root/'napcat',reference).meta.raw.get('importFormat') == 'qce' else 'napcat'
    else:
        result['acquisitionSource'] = 'napcat' if is_native(source) else 'qce'
    active = active_job(request, analysis_id)
    result["activeJob"] = active.analysis_id if active else None
    return result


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
    input_path = analysis_store.analysis_path(
        request.app.state.paths.uploads, snapshot["provenance"].get("uploadId", analysis_id)
    )
    reference = _dataset_reference(request,snapshot)
    if reference:
        from ..corpus.snapshot import open_export
        input_path = open_export(request.app.state.paths.root / 'napcat',reference)
    elif not input_path.is_file():
        raise HTTPException(424, "缺少原始聊天文件，无法定位消息；请重新获取或上传")
    job_id = "media-" + uuid.uuid4().hex

    def work(job):
        job.json_path = analysis_id
        return store.fetch(request.app.state.paths, snapshot, selected, input_path, job)

    with request.app.state.analysis_input_lock, store.LOCK:
        _load(request, analysis_id)
        active = active_job(request, analysis_id)
        if active:
            return {"jobId": active.analysis_id}
        current = store.selection(request.app.state.paths, snapshot, group, personal)
        if current["selected"] != selected["selected"] or current["options"] != selected["options"]:
            raise HTTPException(409, "素材需求已变化，请刷新清单")
        job = start_task(request.app.state.media_jobs, job_id, work)
        job.json_path = analysis_id
    return {"jobId": job_id}


@router.get("/media/jobs/{job_id}")
def status(request: Request, job_id: str):
    job = request.app.state.media_jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "没有这次素材任务")
    return {**job.snapshot(), "result": job.result}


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
