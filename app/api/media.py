"""Report demand manifests and explicit selective downloads."""

from pathlib import Path
import sqlite3
import sys
import uuid

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import Response

from .analysis import (
    _load, _revision, _scene, _UNSET_PLAN, _saved_plan, _dataset_reference, _report_expressions,
    export_privacy, inline_avatars,
)
from .system import _require_local_origin
from ..compose.expand import expand
from ..declare.analysis import fingerprint
from ..deliver import html as template_files
from ..deliver.analysis import render_analysis
from ..deliver.export_limits import MIB, export_limits
from ..deliver.raster_avatars import AvatarCache
from ..deliver.site import measure_baseline
from ..infra import asset_store, plan_store
from ..infra.jobs import start_task
from ..infra.diagnostics import error_evidence, merge_evidence, record
from .diagnostics import DiagnosticHTTPError
from ..infra.paths import is_frozen
from ..media import plan, store
from ..media.budget import MediaBudget

router = APIRouter(prefix="/api")


def _baseline_build_revision():
    files = (Path(sys.executable),) if is_frozen() else (
        Path(__file__), Path(render_analysis.__code__.co_filename), Path(measure_baseline.__code__.co_filename),
    )
    return [(str(path), template_files._manifest_stamp(path)) for path in files]


def layouts(request, analysis_id, body, privacy, limits):
    path, revision = _revision(request, analysis_id)
    snapshot, manifest, group = _scene(
        request, analysis_id, body.get("template"), body.get("plan", _UNSET_PLAN),
        privacy,
    )
    personal = personal_layout(manifest, snapshot, group)
    avatars = inline_avatars(request, snapshot)
    expressions = _report_expressions(request, snapshot, manifest, group)
    avatar_cache = AvatarCache(request.app.state.paths.root, offline=True)
    template_dir = template_files.template_dir(manifest["id"])
    key = fingerprint([
        "media-baseline-v1", _baseline_build_revision(),
        str(path), revision, snapshot["privacy"], group.get("plan"), limits,
        manifest, template_files.runtime_revision(template_dir, manifest),
        avatars, avatar_cache.revision(avatars.values()), expressions,
    ])
    cache = request.app.state.paths.cache / "media-baselines"
    if body.get("remeasure") is not True:
        try:
            saved = plan_store.read(cache, analysis_id)
        except (OSError, ValueError):
            saved = None
        if saved and saved.get("key") == key and isinstance(saved.get("baseline"), dict):
            return snapshot, group, personal, saved["baseline"]
    baseline = media_baseline(snapshot, group, avatars, expressions, avatar_cache, limits)
    try:
        plan_store.write(cache, analysis_id, {"key": key, "baseline": baseline})
    except OSError:
        pass  # Measurement remains usable when the optional cache cannot be written.
    return snapshot, group, personal, baseline


def media_baseline(snapshot, layout, avatars, expressions, avatar_cache, limits):
    document = render_analysis(snapshot, layout, avatars=avatars, review_expressions=expressions,
                               avatar_cache=avatar_cache)
    return measure_baseline(document, file_limit=limits["fileLimitMb"] * MIB,
                            total_limit=limits["totalLimitMb"] * MIB, zip_limit=limits["zipLimitMb"] * MIB,
                            file_count_limit=limits["fileCountLimit"])


def personal_layout(manifest, snapshot, group):
    if "personal_entry" in snapshot.get("privacy", {}).get("hide", []):
        return {"scenes": []}
    layout = expand(manifest, snapshot, group.get("plan"), scope="person")
    limit = manifest.get("personalImageLimit", plan.DEFAULTS["personalTop"])
    slots = (manifest["modules"].get(module.get("module"), {}).get("personalImageSlots", limit)
             for module in plan.modules(layout) if plan.uses_personal_images(module))
    return {**layout, "personalImageLimit": min(limit, max(slots, default=0))}


def render_bundle(request, snapshot, manifest, layout, *, preview=False, full_plan=_UNSET_PLAN, budget=None):
    if layout.get("scope") == "person":
        group = expand(
            manifest,
            snapshot,
            _saved_plan(request, snapshot["analysisId"]) if full_plan is _UNSET_PLAN else full_plan,
        )
    else:
        group = layout
    personal = personal_layout(manifest, snapshot, group)
    return store.bundle(request.app.state.paths, snapshot, group, personal, preview=preview, budget=budget)


@router.post("/analysis/{analysis_id}/media/manifest")
def manifest(request: Request, analysis_id: str, body: dict = Body(...)):
    snapshot, group, personal, baseline = layouts(
        request, analysis_id, body, export_privacy(request, analysis_id), export_limits(request.app.state.db),
    )
    budget = MediaBudget.from_site(baseline)
    export = _optional_source_export(request, snapshot)
    from .. import providers
    spec = providers.for_export(export) if export is not None else providers.get(snapshot.get("provenance", {}).get("provider"))
    result = store.selection(request.app.state.paths, snapshot, group, personal, budget=budget, export=export)
    result["capacity"] = dict(bytes=budget.bytes, files=budget.files, fileBytes=budget.file_bytes,
                              baseline=baseline)
    result["provider"] = spec.id
    result["providerName"] = spec.display_name
    result["connectionRequired"] = spec.media.connection_state(request.app.state, export).required if export is not None else (spec.id == providers.DEFAULT_PROVIDER)
    active = active_job(request, analysis_id)
    result["activeJob"] = active.analysis_id if active else None
    return result


def _optional_source_export(request, snapshot):
    """Best-effort source lookup; a missing store must not block the manifest."""
    try:
        return _source_export(request, snapshot)
    except HTTPException:
        return None


def _source_export(request, snapshot):
    from ..corpus.snapshot import open_export
    reference = _dataset_reference(request, snapshot)
    if not reference:
        raise HTTPException(424, '缺少消息库引用，请重新获取聊天记录')
    try:
        return open_export(request.app.state.paths.root / 'napcat', reference)
    except (OSError, ValueError, sqlite3.Error) as error:
        exc = HTTPException(424, '无法打开消息库，请重新获取聊天记录')
        exc._diagnostic_evidence = merge_evidence(
            error_evidence(error),
            {'subReason': 'media_source_unavailable', 'failureStage': 'media_fetch'},
        )
        raise exc from None


@router.get("/analysis/{analysis_id}/media/connection")
def media_connection(request: Request, analysis_id: str):
    _require_local_origin(request)
    from .. import providers
    export = _source_export(request, _load(request, analysis_id))
    return providers.for_export(export).media.connection_state(request.app.state, export).as_dict()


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
    privacy, limits = export_privacy(request, analysis_id), export_limits(request.app.state.db)
    snapshot, group, personal, baseline = layouts(request, analysis_id, body, privacy, limits)
    budget = MediaBudget.from_site(baseline)
    export = _optional_source_export(request, snapshot)
    selected = store.selection(request.app.state.paths, snapshot, group, personal, budget=budget, export=export)
    if body.get("keys") != selected["selected"]:
        raise HTTPException(409, "素材需求已变化，请刷新清单后重新获取")
    if not selected["selected"] and not selected["resources"]:
        raise HTTPException(400, "当前没有可获取的报告素材")
    export = _source_export(request, snapshot)
    job_id = "media-" + uuid.uuid4().hex

    def work(job):
        job.json_path = analysis_id
        result = store.fetch_to_target(request.app.state.paths, snapshot, group, personal, selected["options"],
                                       export, job, budget=budget)
        total = result.get('total', result.get('requested', 0))
        missing = total - result['ready'] - result.get('capacityExcluded', 0) - result.get('onlineSkipped', 0)
        if missing > 0 and not job.cancel_flag.is_set():
            sub_reason = 'media_cdn_refused' if result.get('refused') else 'media_partial_missing'
            job.diagnostic = record(request.app.state.paths.root, 'media.fetch.partial_failure', 'media', 'fetch',
                recovery='partial_results', provider=provider, operation=job.operation_id,
                evidence=dict(failedCount=missing, completedCount=result['ready'], requestedCount=total,
                              subReason=sub_reason, failureStage='media_fetch'))
        return result

    with request.app.state.analysis_input_lock, store.LOCK:
        _load(request, analysis_id)
        active = active_job(request, analysis_id)
        if active:
            return {"jobId": active.analysis_id}
        if export_privacy(request, analysis_id) != privacy:
            raise HTTPException(409, "导出隐私设置已变化，请刷新清单")
        if export_limits(request.app.state.db) != limits:
            raise HTTPException(409, "导出容量设置已变化，请刷新清单")
        current = store.selection(request.app.state.paths, snapshot, group, personal, budget=budget, export=export)
        if current["selected"] != selected["selected"] or current["options"] != selected["options"]:
            raise HTTPException(409, "素材需求已变化，请刷新清单")
        saved = store.state(request.app.state.paths, analysis_id)
        if saved["options"] is None:
            saved["options"] = selected["options"]
            store.save(request.app.state.paths, analysis_id, saved)
        from ..providers import provider_id_of_export
        provider = provider_id_of_export(export)
        job = start_task(request.app.state.media_jobs, job_id, work, label="报告素材获取",
                         root=request.app.state.paths.root, component='media', stage='fetch', provider=provider)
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
        excluded = result.get('capacityExcluded', 0)
        status['message'] = f'已获取 {ready} / {total} 张'
        if excluded:
            status['message'] += f'，{excluded} 张已处理但未分配到报告'
        if ready + excluded < total:
            status['message'] += f'，缺失 {total - ready - excluded} 张'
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
    except (OSError, ValueError) as error:
        raise DiagnosticHTTPError(
            404, "素材已缺失，请重新获取", 'request.rejected', 'media', 'fetch',
            evidence=merge_evidence(error_evidence(error),
                                    {'subReason': 'media_asset_missing', 'failureStage': 'media_fetch'}),
        ) from None
    return Response(
        data, media_type=asset["mime"], headers={"Cache-Control": "private, max-age=3600"}
    )
