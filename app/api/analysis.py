"""Analysis v2 routes; legacy report routes stay available during migration."""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime
from datetime import timezone, timedelta
from pathlib import Path

from fastapi import APIRouter, Body, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse
from starlette.concurrency import run_in_threadpool

from ..declare.analysis import validate_analysis
from ..declare.params import PARAMS
from ..declare.registry import ITEMS_BY_ID
from ..declare.sources import effective_keys
from ..infra import analysis_store
from ..ingest.identity import build_identity_index
from ..ingest.qce import load_export
from ..measure.analysis import AnalysisSession
from ..view.blocks import blocks
from ..view.personal import personal
from ..view.roster import roster
from ..compose.expand import expand
from ..compose.manifest import LayoutError
from ..deliver import html as template_files
from ..deliver.analysis import render_analysis

router = APIRouter(prefix="/api/analysis")


def _identity():
    return datetime.now(timezone(timedelta(hours=8))).strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:12]


def _dictionary_fingerprints(values):
    result = {}
    for key, paths in values.items():
        if key.endswith("user_dict_paths"):
            for name in paths:
                path = Path(name).expanduser().resolve()
                result[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def _load(request, analysis_id):
    try:
        snapshot = analysis_store.read(request.app.state.paths.analyses, analysis_id)
    except FileNotFoundError:
        raise HTTPException(404, "没有这份分析") from None
    except ValueError:
        raise HTTPException(400, "无效的分析标识或文件") from None
    try:
        validate_analysis(snapshot)
    except ValueError:
        raise HTTPException(409, "分析数据结构不兼容，需要重新分析") from None
    return snapshot


def _session(request, snapshot, settings_changes=None):
    upload_id = snapshot["provenance"].get("uploadId", snapshot["analysisId"])
    path = analysis_store.analysis_path(request.app.state.paths.uploads, upload_id)
    try:
        raw_fingerprint = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        raise HTTPException(424, "原始导出文件不存在，需要重新上传") from None
    if raw_fingerprint != snapshot["provenance"]["inputFingerprint"]:
        raise HTTPException(409, "原始导出文件已变化，需要重新上传")
    export = load_export(str(path))
    settings = dict(snapshot["provenance"].get("inputSettings", {}))
    if settings_changes is not None:
        if not isinstance(settings_changes, dict):
            raise HTTPException(400, "inputSettings 必须是对象")
        merged = dict(settings, **settings_changes)
        if "filters" in settings_changes:
            if not isinstance(settings_changes["filters"], dict):
                raise HTTPException(400, "filters 必须是对象")
            merged["filters"] = dict(settings.get("filters", {}), **settings_changes["filters"])
        settings = merged
    try:
        session = AnalysisSession(export, build_identity_index(export.messages), raw_fingerprint,
                                  input_settings=settings)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    session.preprocessing.graph.resource_resolver = _dictionary_fingerprints
    return session


def _compute_publish(request, session, analysis_id, *, previous=None, changes=None, item_ids=None, upload_id=None):
    try:
        snapshot = session.run(analysis_id, previous=previous, changes=changes, item_ids=item_ids)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    snapshot["provenance"]["uploadId"] = upload_id or analysis_id
    validate_analysis(snapshot)
    analysis_store.publish(request.app.state.paths.analyses, snapshot)
    return snapshot


@router.get("/catalog")
def catalog():
    return {"items": [{"id": item.id, "name": item.name, "desc": item.desc,
             "domain": item.domain, "grade": item.grade,
             "outputs": {key: {"subject": output.subject, "prim": output.prim,
                 "schemaRevision": output.schemaRevision} for key, output in item.outputs.items()}}
             for item in ITEMS_BY_ID.values()]}


@router.post("/sync")
async def analyze(request: Request, file: UploadFile = File(...), params: str = Form("{}"), input_settings: str = Form("{}")):
    if not (file.filename or "").lower().endswith(".json"):
        raise HTTPException(400, "请选择 QCE JSON 导出文件")
    raw = await file.read(512 * 1024 * 1024 + 1)
    if len(raw) > 512 * 1024 * 1024:
        raise HTTPException(413, "导出文件超过 512 MiB")
    try:
        changes = json.loads(params)
        settings = json.loads(input_settings)
        if not isinstance(changes, dict) or any(not isinstance(v, dict) for v in changes.values()):
            raise ValueError("参数必须按分析项分组")
    except (ValueError, TypeError):
        raise HTTPException(400, "参数必须是 {itemId: {key: value}}") from None
    analysis_id = _identity()
    path = analysis_store.analysis_path(request.app.state.paths.uploads, analysis_id)
    path.write_bytes(raw)
    try:
        export = await run_in_threadpool(load_export, str(path))
    except (ValueError, KeyError, TypeError):
        path.unlink(missing_ok=True)
        raise HTTPException(400, "不能解析这份 QCE 导出文件") from None
    try:
        session = AnalysisSession(export, build_identity_index(export.messages), "sha256:" + hashlib.sha256(raw).hexdigest(),
                                  input_settings=settings)
    except ValueError as error:
        path.unlink(missing_ok=True)
        raise HTTPException(400, str(error)) from None
    session.preprocessing.graph.resource_resolver = _dictionary_fingerprints
    return await run_in_threadpool(_compute_publish, request, session, analysis_id, changes=changes)


@router.get("/{analysis_id}")
def get_analysis(request: Request, analysis_id: str):
    return _load(request, analysis_id)


@router.get("/{analysis_id}/blocks")
def get_blocks(request: Request, analysis_id: str, items: str | None = None,
               output: str = "main", top: int | None = Query(None, ge=1, le=5000)):
    try:
        return blocks(_load(request, analysis_id), items=items.split(",") if items else None,
                      output=output, rule={"top": top} if top else None)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None


@router.get("/{analysis_id}/roster")
def get_roster(request: Request, analysis_id: str):
    return {"analysisId": analysis_id, "roster": roster(_load(request, analysis_id))}


@router.get("/{analysis_id}/person/{pid}")
def get_person(request: Request, analysis_id: str, pid: str):
    try:
        return personal(_load(request, analysis_id), pid)
    except KeyError:
        raise HTTPException(404, "没有这位成员") from None


@router.get("/{analysis_id}/params/{item_id}")
def get_params(request: Request, analysis_id: str, item_id: str):
    if item_id not in ITEMS_BY_ID:
        raise HTTPException(404, "没有这个分析项")
    snapshot = _load(request, analysis_id)
    return {"analysisId": analysis_id, "itemId": item_id,
            "values": snapshot.get("params", {}).get(item_id, {}),
            "specs": [PARAMS[key].as_dict() for key in effective_keys(ITEMS_BY_ID[item_id])]}


def _scene(request, analysis_id, template_id, plan=None):
    snapshot = _load(request, analysis_id)
    try:
        manifest = template_files.read_manifest(template_files.template_dir(template_id))
        layout = expand(manifest, snapshot, plan)
    except (template_files.TemplateError, LayoutError) as error:
        raise HTTPException(400, str(error)) from None
    return snapshot, manifest, layout


@router.get("/{analysis_id}/scene")
def get_scene(request: Request, analysis_id: str, template: str = "ring"):
    return _scene(request, analysis_id, template)[2]


@router.post("/{analysis_id}/scene")
def preview_scene(request: Request, analysis_id: str, body: dict = Body(...)):
    return _scene(request, analysis_id, body.get("template", "ring"), body.get("plan"))[2]


@router.get("/{analysis_id}/html")
def get_html(request: Request, analysis_id: str, template: str = "ring"):
    snapshot, manifest, layout = _scene(request, analysis_id, template)
    try:
        html = render_analysis(snapshot, layout, manifest_version=manifest["formatVersion"])
    except template_files.TemplateError as error:
        raise HTTPException(400, str(error)) from None
    return HTMLResponse(html)


@router.post("/{analysis_id}/reanalyze")
async def reanalyze(request: Request, analysis_id: str, body: dict = Body(...)):
    if not set(body) <= {"changes", "inputSettings"} or "changes" not in body or not isinstance(body["changes"], dict) or any(not isinstance(v, dict) for v in body["changes"].values()):
        raise HTTPException(400, "请求必须包含按分析项分组的 changes")
    previous = _load(request, analysis_id)
    session = await run_in_threadpool(_session, request, previous, body.get("inputSettings"))
    return await run_in_threadpool(_compute_publish, request, session, _identity(),
             previous=previous, changes=body["changes"], upload_id=previous["provenance"].get("uploadId", analysis_id))
