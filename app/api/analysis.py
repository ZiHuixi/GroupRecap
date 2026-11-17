"""Analysis resources and their derived views and exports."""
from __future__ import annotations

import hashlib
import base64
import json
import uuid
import asyncio
import logging
import time
import shutil
import tempfile
import zipfile
import threading
from functools import lru_cache
from copy import deepcopy
from datetime import datetime
from datetime import timezone, timedelta
from pathlib import Path

from fastapi import APIRouter, Body, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, StreamingResponse, Response, JSONResponse
from starlette.concurrency import run_in_threadpool

from ..declare.analysis import validate_analysis, fingerprint
from ..declare.params import PARAMS, effective_values
from ..declare.input_settings import FILTER_SPECS, input_settings as normalize_settings
from ..declare.privacy import schemas_for_analysis
from ..declare.registry import ITEMS_BY_ID
from ..declare.sources import effective_keys
from ..infra import analysis_store, asset_store, plan_store
from ..infra.performance import timed, span
from ..ingest.bundle import MAX_INPUT_BYTES, safe_relative, export_source, merge_exports
from ..ingest.privacy import PrivacyPolicy, build_alias_map
from ..ingest.analysis_privacy import apply_analysis_privacy
from ..measure.analysis import AnalysisSession
from ..view.blocks import blocks
from ..view.roster import roster, summary
from ..view.review import review_catalog, review_rows
from ..view.reader import reader
from ..compose.expand import expand
from ..compose.manifest import LayoutError
from ..deliver import html as template_files
from ..deliver.analysis import render_analysis
from ..deliver.site import site_archive, budget
from ..deliver.assets import load_avatars
from ..declare.avatars import remote_avatar
from ..deliver.exports import write_export

router = APIRouter(prefix="/api/analysis")


def _policy(value):
    try:
        if not isinstance(value, dict) or set(value) - {"mode", "hide"}:
            raise ValueError("privacy 必须是包含 mode / hide 的对象")
        mode = value.get("mode", "private")
        preset = PrivacyPolicy.from_mode(mode)
        if "hide" not in value:
            return preset
        if not isinstance(value["hide"], list) or any(not isinstance(key, str) for key in value["hide"]):
            raise ValueError("privacy.hide 必须是字段名数组")
        return PrivacyPolicy.custom(value["hide"], mode=mode)
    except (ValueError, TypeError) as error:
        raise HTTPException(400, str(error)) from None


def _operational_snapshot(request, snapshot):
    """Restore only redacted settings locally; anonymous facts are never reused."""
    restored = deepcopy(snapshot)
    provenance = snapshot["provenance"]
    if provenance.get("inputSettingsRedacted") or provenance.get("redactedParams") or provenance.get('datasetRedacted'):
        config = request.app.state.db.get_analysis_config(snapshot["analysisId"])
        if config is None:
            raise HTTPException(424, "缺少本地私有配置，需要重新上传并设置消息范围、成员筛选和词典路径")
        if provenance.get("inputSettingsRedacted"):
            restored["provenance"]["inputSettings"] = config["inputSettings"]
        if provenance.get('datasetRedacted'):
            restored['provenance']['dataset'] = config['dataset']
        for item_id, values in config.get("params", {}).items():
            restored["params"][item_id].update(values)
    if snapshot.get("privacy", {}).get("hide"):
        restored["results"] = {}
        restored["measures"] = {}
    elif provenance.get('localEvidence') and 'measures' in restored:
        from ..corpus.report_evidence import restore_pools
        from ..corpus.store import corpus_path
        reference = restored['provenance']['dataset']
        restore_pools(corpus_path(request.app.state.paths.root/'napcat',reference['corpusId']).parent/'evidence.sqlite3',restored)
    return restored


def _dataset_reference(request, snapshot):
    provenance = snapshot['provenance']
    if provenance.get('datasetRedacted'):
        config = request.app.state.db.get_analysis_config(snapshot['analysisId'])
        if not config or 'dataset' not in config:
            raise HTTPException(424, '缺少本地消息库引用，需要重新获取聊天记录')
        return config['dataset']
    return provenance.get('dataset')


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


@lru_cache(maxsize=3)
def _validated_snapshot(path, stamp):
    # Borrowed read-only snapshots. Views and delivery must not mutate facts.
    with path.open(encoding="utf-8") as handle:
        snapshot = json.load(handle)
    try:
        validate_analysis(snapshot)
    except ValueError:
        raise HTTPException(409, "分析数据结构不兼容，需要重新分析") from None
    return snapshot


@lru_cache(maxsize=3)
def _view_cache(path, stamp):
    # The immutable file revision isolates all presentation corrections/privacy.
    return {}


def _revision(request, analysis_id):
    path = analysis_store.analysis_path(request.app.state.paths.analyses, analysis_id)
    stat = path.stat()
    return path, (stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size)


def _load(request, analysis_id):
    try:
        return _validated_snapshot(*_revision(request, analysis_id))
    except FileNotFoundError:
        raise HTTPException(404, "没有这份分析") from None
    except ValueError:
        raise HTTPException(400, "无效的分析标识或文件") from None


def _review_load(request, analysis_id):
    try:
        _,revision = _revision(request,analysis_id)
        header = request.app.state.db.get_review_header(analysis_id,revision)
        if header is not None:
            return header
    except (FileNotFoundError,ValueError):
        pass
    snapshot = _load(request,analysis_id)
    if snapshot['provenance'].get('localEvidence'):
        header = _review_header(snapshot)
        request.app.state.db.save_review_header(analysis_id,_revision(request,analysis_id)[1],header)
        return header
    return snapshot


def _review_header(snapshot):
    from ..view.text_review import review_token
    header = {key:snapshot[key] for key in ('analysisId','provenance','params','group','roster','privacy')}
    return dict(header,_reviewToken=review_token(snapshot))


def _review_token(snapshot):
    from ..view.text_review import review_token
    return snapshot['_reviewToken'] if '_reviewToken' in snapshot else review_token(snapshot)


def _session(request, snapshot, settings_changes=None):
    reference = snapshot['provenance'].get('dataset')
    if not reference:
        raise HTTPException(424,'缺少本地消息库引用，需要重新获取或导入')
    from ..corpus.snapshot import open_export
    export = open_export(request.app.state.paths.root / 'napcat',reference)
    raw_fingerprint = fingerprint(reference)
    if raw_fingerprint != snapshot["provenance"]["inputFingerprint"]:
        raise HTTPException(409, "分析输入已变化，需要重新分析")
    identity = _corpus_identity(export)
    settings = dict(snapshot["provenance"].get("inputSettings", {}))
    if settings_changes is not None:
        if not isinstance(settings_changes, dict):
            raise HTTPException(400, "inputSettings 必须是对象")
        merged = dict(settings, **settings_changes)
        if "filters" in settings_changes:
            if not isinstance(settings_changes["filters"], dict):
                raise HTTPException(400, "filters 必须是对象")
            filters = dict(settings_changes["filters"])
            if "uin" in snapshot.get("privacy", {}).get("hide", []):
                # UI selections refer to the visible roster. Resolve aliases
                # against the original selection before applying new filters.
                original = AnalysisSession(export, identity, raw_fingerprint, input_settings=settings)
                aliases = build_alias_map([{"key": row["pid"], "uin": row["address"], "message_count": row["messages"]}
                                           for row in original.roster()])
                visible_to_raw = {alias: pid for pid, alias in aliases.items()}
                for key in ("exclude_uins", "only_uins"):
                    if isinstance(filters.get(key), list):
                        filters[key] = [visible_to_raw.get(value, value) for value in filters[key]]
            merged["filters"] = dict(settings.get("filters", {}), **filters)
        settings = merged
    try:
        session = AnalysisSession(export, identity, raw_fingerprint,
                                  input_settings=settings)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    session.preprocessing.graph.resource_resolver = _dictionary_fingerprints
    resource_roster = AnalysisSession(export, identity, raw_fingerprint,
                         input_settings=snapshot["provenance"].get("inputSettings", {})).roster()
    aliases = build_alias_map([{"key": row["pid"], "uin": row["address"], "message_count": row["messages"]}
                               for row in resource_roster]) if "uin" in snapshot.get("privacy", {}).get("hide", []) else {}
    resources = {row["pid"]: row["avatarRef"] for row in snapshot["roster"] if row.get("avatarRef")}
    session.avatar_refs = {row["pid"]: resources[aliases.get(row["pid"], row["pid"])] for row in resource_roster
                           if aliases.get(row["pid"], row["pid"]) in resources}
    return session


@timed('pipeline', 'session.open')
def _corpus_session(root, reference, settings):
    from ..corpus.snapshot import open_export
    export = open_export(root,reference)
    session = AnalysisSession(export,_corpus_identity(export),fingerprint(reference),input_settings=settings)
    session.preprocessing.graph.resource_resolver = _dictionary_fingerprints
    return session


def _corpus_identity(export):
    from ..corpus.identity import identity_index
    return identity_index(export)


def _compute_publish(request, session, analysis_id, **kwargs):
    with request.app.state.analysis_input_lock:
        request.app.state.db.reserve_analysis_input(analysis_id, kwargs.get("upload_id") or analysis_id)
    try:
        return _calculate_publish(request, session, analysis_id, **kwargs)
    except Exception:
        with request.app.state.analysis_input_lock:
            request.app.state.db.release_analysis_input(analysis_id)
            if not kwargs.get("upload_id") and not analysis_store.analysis_path(request.app.state.paths.analyses, analysis_id).exists():
                asset_store.delete_input(request.app.state.paths.assets, analysis_id)
                analysis_store.analysis_path(request.app.state.paths.uploads, analysis_id).unlink(missing_ok=True)
                (request.app.state.paths.uploads / (analysis_id + "-avatars.zip")).unlink(missing_ok=True)
        raise


@timed('pipeline', 'compute_publish')
def _calculate_publish(request, session, analysis_id, *, previous=None, changes=None, item_ids=None, upload_id=None, policy=None, progress=None, should_stop=None, avatar_source="none"):
    if previous is None:
        # Local vocabulary seeds each new analysis. It becomes an explicit
        # per-item parameter, so later edits and signatures remain isolated.
        words = request.app.state.db.words_of() + request.app.state.db.words_of(str(session.export.chat_info.group_id))
        if words:
            changes = deepcopy(changes or {})
            for item in ITEMS_BY_ID.values():
                if "analyze.extra_words" in effective_keys(item):
                    values = changes.setdefault(item.id, {})
                    values["analyze.extra_words"] = list(dict.fromkeys([*words, *values.get("analyze.extra_words", [])]))
    try:
        snapshot = session.run(analysis_id, previous=previous, changes=changes, item_ids=item_ids,
                               progress=progress, should_stop=should_stop)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    snapshot["provenance"]["uploadId"] = upload_id or analysis_id
    if session.engine.errors:
        raise RuntimeError('Analysis contains failed computations: '+','.join(session.engine.errors))
    reference = session.export.meta.raw.get('dataset')
    if reference:
        snapshot['provenance']['dataset'] = reference
        from ..corpus.review_build import build_review
        with span('pipeline', 'review.build'):
            build_review(snapshot,session.export,session.identity,should_stop=should_stop)
    policy = policy or PrivacyPolicy.from_mode("private")
    if not policy.hides("avatar") and "avatar" not in (previous or {}).get("privacy", {}).get("hide", []):
        if previous is not None:
            resources = getattr(session, "avatar_refs", {})
            remote = {row["pid"]: row["avatarUrl"] for row in previous["roster"] if row.get("avatarUrl")}
            for row in snapshot["roster"]:
                resource = resources.get(row["pid"])
                if resource:
                    row["avatarRef"] = resource
                elif row["pid"] in remote:
                    row["avatarUrl"] = remote[row["pid"]]
        else:
            wanted = [row["address"] for row in snapshot["roster"]]
            archive = request.app.state.paths.uploads / (analysis_id + "-avatars.zip")
            bundle = load_avatars(str(archive), wanted) if avatar_source in ("zip", "auto") and archive.exists() else None
            if bundle is None and avatar_source in ("api", "auto"):
                for row in snapshot["roster"]:
                    url = remote_avatar(row["address"])
                    if url:
                        row["avatarUrl"] = url
            if bundle is not None:
                for row in snapshot["roster"]:
                    asset = bundle.assets.get(row["address"])
                    if asset:
                        row["avatarRef"] = asset_store.publish(request.app.state.paths.assets, analysis_id, asset.payload)
    with span('pipeline', 'privacy.project'):
        published = apply_analysis_privacy(snapshot, policy, schemas_for_analysis(snapshot))
    if reference:
        from ..corpus.evidence import EvidenceStore
        from ..corpus.report_evidence import publish_projection
        with span('pipeline', 'review.project'):
            publish_projection(EvidenceStore(session.preprocessing.messages({},{}).kept,session.preprocessing.input_settings),snapshot,published)
    with span('pipeline', 'report.validate'):
        validate_analysis(published)
    # Keep only settings omitted from the public artifact, in a local table.
    # This is not another copy of the facts or their views.
    config = {}
    if published['provenance'].get('datasetRedacted'):
        config['dataset'] = reference
    if published["provenance"].get("inputSettingsRedacted"):
        config["inputSettings"] = snapshot["provenance"]["inputSettings"]
    for field in published["provenance"].get("redactedParams", []):
        config.setdefault("params", {}).setdefault(field["itemId"], {})[field["key"]] = snapshot["params"][field["itemId"]][field["key"]]
    if config:
        request.app.state.db.save_analysis_config(analysis_id, config)
    target = None
    try:
        if should_stop and should_stop():
            raise InterruptedError("Analysis cancelled")
        with span('pipeline', 'report.publish'):
            target = analysis_store.publish(request.app.state.paths.analyses, published)
            stat = target.stat()
            request.app.state.db.save_review_header(analysis_id,(stat.st_mtime_ns,stat.st_ctime_ns,stat.st_size),_review_header(published))
    except Exception:
        if target is not None:
            target.unlink(missing_ok=True)
        request.app.state.db.delete_analysis_config(analysis_id)
        raise
    return published


@router.get("/catalog")
def catalog():
    return {"params": {key: spec.as_dict() for key, spec in PARAMS.items() if not spec.derived},
            "inputSettings": normalize_settings(),
            "filters": [{**spec.as_dict(), "field": field} for field, spec in FILTER_SPECS.items()],
            "items": [{"id": item.id, "name": item.name, "desc": item.desc,
             "domain": item.domain, "grade": item.grade,
             "keys": list(effective_keys(item)),
             "outputs": {key: {"subject": output.subject, "prim": output.prim,
                 "schemaRevision": output.schemaRevision} for key, output in item.outputs.items()}}
             for item in ITEMS_BY_ID.values()]}


async def _prepare_upload(request, file, params, input_settings, privacy):
    try:
        changes = json.loads(params)
        settings = json.loads(input_settings)
        policy_value = json.loads(privacy)
        if not isinstance(changes, dict) or any(not isinstance(v, dict) for v in changes.values()):
            raise ValueError("参数必须按分析项分组")
    except (ValueError, TypeError):
        raise HTTPException(400, "参数必须是 {itemId: {key: value}}") from None
    policy = _policy(policy_value)
    try:
        settings = normalize_settings(settings)
        for item_id, values in changes.items():
            if item_id not in ITEMS_BY_ID:
                raise ValueError("没有这个分析项：" + item_id)
            effective_values(effective_keys(ITEMS_BY_ID[item_id]), changes=values)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    analysis_id = _identity()
    path = analysis_store.analysis_path(request.app.state.paths.uploads, analysis_id)
    try:
        with tempfile.TemporaryDirectory(prefix="upload-", dir=request.app.state.paths.cache) as directory:
            root = Path(directory)
            staged, total = [], 0
            for upload in file:
                relative = safe_relative(upload.filename or "")
                if relative.suffix.lower() not in (".json", ".jsonl", ".zip"):
                    raise ValueError("请选择 QCE JSON、完整分片目录或导出 ZIP")
                target = root / relative
                if target.exists():
                    raise ValueError("上传文件路径重复")
                target.parent.mkdir(parents=True, exist_ok=True)
                size = 0
                with target.open("xb") as stream:
                    while block := await upload.read(1024 * 1024):
                        total += len(block)
                        size += len(block)
                        if total > MAX_INPUT_BYTES:
                            raise HTTPException(413, "选中的导出文件总量超过 512 MiB")
                        stream.write(block)
                if not size:
                    raise ValueError("导出文件是空的")
                staged.append(target)
            await run_in_threadpool(_materialize_input, root, staged, path)
        raw_fingerprint = await run_in_threadpool(_input_fingerprint, path)
    except (ValueError, OSError, zipfile.BadZipFile) as error:
        path.unlink(missing_ok=True)
        raise HTTPException(400, str(error) if isinstance(error, ValueError) else "导出包损坏或文件无法读取") from None
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return analysis_id, path, raw_fingerprint, changes, settings, policy


def _input_fingerprint(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return "sha256:" + digest.hexdigest()


def _materialize_input(root, staged, target):
    if not staged:
        raise ValueError("请选择导出文件")
    if any(p.suffix.lower() == ".zip" for p in staged):
        if len(staged) != 1:
            raise ValueError("请一次选择一个完整导出 ZIP，或选择同群的完整分片目录")
        with export_source(staged[0]) as source:
            shutil.copyfile(source, target)
    elif len(staged) == 1 and staged[0].suffix.lower() == ".json" and staged[0].name != "manifest.json":
        with export_source(staged[0]) as source:
            shutil.copyfile(source, target)
    elif any(p.name == "manifest.json" for p in staged):
        merge_exports([p for p in staged if p.suffix.lower() == ".json"], target)
    else:
        if any(p.suffix.lower() != ".json" for p in staged):
            raise ValueError("JSONL 必须与 manifest.json 及完整分片一起选择")
        merge_exports(staged, target)


async def _prepare_avatars(request, analysis_id, avatars, avatar_source):
    if avatar_source not in ("none", "zip", "api", "auto"):
        raise HTTPException(400, "无效的头像来源")
    if avatars is None or not avatars.filename:
        return
    if not avatars.filename.lower().endswith(".zip"):
        raise HTTPException(400, "头像包必须是 ZIP 文件")
    raw = await avatars.read(128 * 1024 * 1024 + 1)
    if len(raw) > 128 * 1024 * 1024:
        raise HTTPException(413, "头像包超过 128 MiB")
    import io
    import zipfile
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            if len(archive.infolist()) > 10000 or sum(item.file_size for item in archive.infolist()) > 512 * 1024 * 1024:
                raise HTTPException(413, "头像包解压后过大")
    except zipfile.BadZipFile:
        raise HTTPException(400, "头像包已损坏") from None
    (request.app.state.paths.uploads / (analysis_id + "-avatars.zip")).write_bytes(raw)


async def _queue_import(request, file, params, input_settings, privacy, avatars, avatar_source, *, wait):
    ident,path,digest,changes,settings,policy = await _prepare_upload(request,file,params,input_settings,privacy)
    try:
        await _prepare_avatars(request,ident,avatars,avatar_source)
        job = request.app.state.analysis_supervisor.submit(dict(operation='import',analysisId=ident,
            inputFingerprint=digest,settings=settings,changes=changes,avatarSource=avatar_source,
            privacy=dict(mode=policy.mode,hide=sorted(policy.hide))))
    except Exception:
        path.unlink(missing_ok=True)
        raise
    if not wait:
        return dict(analysisId=ident,stage=job.stage)
    while not job.done:
        await asyncio.sleep(.05)
    if job.error or job.cancelled:
        raise HTTPException(400,job.error or job.message)
    return _load(request,ident)


@router.post('/sync')
async def analyze(request: Request, file: list[UploadFile] = File(...), params: str = Form('{}'),
                  input_settings: str = Form('{}'), privacy: str = Form('{}'),
                  avatars: UploadFile | None = File(None), avatar_source: str = Form('none')):
    return await _queue_import(request,file,params,input_settings,privacy,avatars,avatar_source,wait=True)


@router.post('')
async def start_analysis(request: Request, file: list[UploadFile] = File(...), params: str = Form('{}'),
                         input_settings: str = Form('{}'), privacy: str = Form('{}'),
                         avatars: UploadFile | None = File(None), avatar_source: str = Form('none')):
    return await _queue_import(request,file,params,input_settings,privacy,avatars,avatar_source,wait=False)


@router.get("")
def list_analyses(request: Request, limit: int = Query(50, ge=1, le=500)):
    rows = []
    for path in request.app.state.paths.analyses.glob("*.json"):
        try:
            snapshot = analysis_store.read(request.app.state.paths.analyses, path.stem)
            validate_analysis(snapshot)
            rows.append({"analysisId": snapshot["analysisId"], "createdAt": snapshot["createdAt"], "group": snapshot["group"],
                         "privacy": snapshot["privacy"], "addressing": snapshot["addressing"], "bytes": path.stat().st_size, "exists": True})
        except (OSError, ValueError):
            continue
    return {"analyses": sorted(rows, key=lambda row: row["createdAt"], reverse=True)[:limit]}


@router.get("/{analysis_id}/status")
def analysis_status(request: Request, analysis_id: str):
    job = request.app.state.analysis_supervisor.refresh(analysis_id)
    if job:
        return dict(job.snapshot(), analysisId=analysis_id)
    snapshot = _load(request, analysis_id)
    return {"analysisId": snapshot["analysisId"], "stage": "done", "message": "分析已完成", "done": True, "progress": 1.0}


@router.post("/{analysis_id}/cancel")
def cancel_analysis(request: Request, analysis_id: str):
    job = request.app.state.analysis_supervisor.refresh(analysis_id)
    if job is None:
        return dict(analysis_status(request, analysis_id), cancelled=False)
    if not job.done:
        job.request_cancel()
        request.app.state.analysis_supervisor.cancel(analysis_id)
    return dict(job.snapshot(), analysisId=analysis_id)


@router.get("/{analysis_id}/events")
def analysis_events(request: Request, analysis_id: str):
    job = request.app.state.analysis_supervisor.refresh(analysis_id)
    if job is None:
        state = analysis_status(request, analysis_id)
        return StreamingResponse(iter(["event: done\ndata: " + json.dumps(state, ensure_ascii=False) + "\n\n"]), media_type="text/event-stream")
    async def events():
        cursor, heartbeat, terminal_seen = job.event_base, time.monotonic(), False
        while True:
            request.app.state.analysis_supervisor.refresh(analysis_id)
            cursor = max(cursor,job.event_base)
            for event,payload in list(job.events[cursor-job.event_base:]):
                cursor += 1
                terminal_seen = terminal_seen or event in ("done", "cancelled", "error")
                yield "event: " + event + "\ndata: " + json.dumps(dict(payload, analysisId=analysis_id), ensure_ascii=False) + "\n\n"
            if job.done:
                if not terminal_seen:
                    yield "event: " + job.stage + "\ndata: " + json.dumps(dict(job.snapshot(), analysisId=analysis_id), ensure_ascii=False) + "\n\n"
                return
            if time.monotonic() - heartbeat >= 20:
                heartbeat = time.monotonic()
                yield ": ping\n\n"
            await asyncio.sleep(.15)
    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/{analysis_id}")
def get_analysis(request: Request, analysis_id: str):
    return _load(request, analysis_id)


@router.delete("/{analysis_id}")
def delete_analysis(request: Request, analysis_id: str):
    paths, db = request.app.state.paths, request.app.state.db
    with request.app.state.analysis_input_lock:
        snapshot = _load(request, analysis_id)
        job = request.app.state.analysis_jobs.get(analysis_id)
        if job and not job.done:
            raise HTTPException(409, "请先取消正在运行的分析")
        if request.app.state.analysis_supervisor.references_parent(analysis_id):
            raise HTTPException(409, '有任务正在使用这份分析，请先完成或取消任务')
        from .media import active_job
        if active_job(request, analysis_id):
            raise HTTPException(409, "请先停止正在获取的素材")
        upload_id = snapshot["provenance"].get("uploadId", analysis_id)
        reference = _dataset_reference(request,snapshot)
        target = analysis_store.analysis_path(paths.analyses, analysis_id)
        try:
            target.unlink()
        except OSError:
            raise HTTPException(500, "分析文件无法删除，可能正在被其他程序使用") from None
        exports = db.list_analysis_exports(analysis_id)
        for record in exports:
            exported = Path(record["path"]).resolve()
            if exported.is_relative_to(paths.exports.resolve()):
                exported.unlink(missing_ok=True)
        analysis_store.analysis_path(paths.plans, analysis_id).unlink(missing_ok=True)
        analysis_store.analysis_path(paths.root / "reviews", analysis_id).unlink(missing_ok=True)
        analysis_store.analysis_path(paths.root / "media" / "reports", analysis_id).unlink(missing_ok=True)
        db.delete_analysis_config(analysis_id)
        db.delete_analysis_exports(analysis_id)
        db.release_analysis_input(analysis_id)
        if reference:
            from ..corpus.store import Corpus,corpus_path
            with Corpus(corpus_path(paths.root/'napcat',reference['corpusId'])) as corpus:
                corpus.unpin(analysis_id)
        retained = bool(db.analysis_input_references(upload_id))
        if not retained:
            asset_store.delete_input(paths.assets, upload_id)
        if not retained:
            analysis_store.analysis_path(paths.uploads, upload_id).unlink(missing_ok=True)
            avatar_zip = paths.uploads / (upload_id + "-avatars.zip")
            if avatar_zip.resolve().parent == paths.uploads.resolve():
                avatar_zip.unlink(missing_ok=True)
        request.app.state.analysis_jobs.discard(analysis_id)
        request.app.state.analysis_supervisor.forget(analysis_id)
    return {"analysisId": analysis_id, "removed": True, "inputRetained": retained}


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
    snapshot = _load(request, analysis_id)
    return {"analysisId": analysis_id, "addressing": snapshot["addressing"],
            "group": summary(snapshot), "roster": roster(snapshot)}


@router.get("/{analysis_id}/params/{item_id}")
def get_params(request: Request, analysis_id: str, item_id: str):
    if item_id not in ITEMS_BY_ID:
        raise HTTPException(404, "没有这个分析项")
    snapshot = _load(request, analysis_id)
    return {"analysisId": analysis_id, "itemId": item_id,
            "values": snapshot.get("params", {}).get(item_id, {}),
            "specs": [PARAMS[key].as_dict() for key in effective_keys(ITEMS_BY_ID[item_id])]}


@router.get("/{analysis_id}/params")
def get_analysis_params(request: Request, analysis_id: str):
    snapshot = _load(request, analysis_id)
    return {"analysisId": analysis_id, "values": snapshot["params"],
            "items": [{"id": item.id, "name": item.name, "domain": item.domain, "keys": list(effective_keys(item))}
                      for item in ITEMS_BY_ID.values() if effective_keys(item)],
            "inputSettings": snapshot["provenance"]["inputSettings"],
            "inputSettingsRedacted": bool(snapshot["provenance"].get("inputSettingsRedacted")),
            "redactedParams": snapshot["provenance"].get("redactedParams", []),
            "filters": [{**spec.as_dict(), "field": field} for field, spec in FILTER_SPECS.items()]}


_UNSET_PLAN = object()


def _saved_plan(request, analysis_id):
    try:
        return plan_store.read(request.app.state.paths.plans, analysis_id)
    except (OSError, ValueError):
        raise HTTPException(409, "保存的版面无法读取；原文件已保留，请修复后重试") from None


def _scene(request, analysis_id, template_id=None, plan=_UNSET_PLAN, privacy=None, *, scope="group", member=None):
    snapshot = _load(request, analysis_id)
    if plan is _UNSET_PLAN:
        plan = _saved_plan(request, analysis_id)
    if not template_id:
        template_id = (plan.get("theme") if isinstance(plan, dict) else None) or template_files.default_template()
    if privacy is not None:
        original = snapshot
        snapshot = apply_analysis_privacy(snapshot, _policy(privacy), schemas_for_analysis(snapshot))
        from ..compose.privacy import redact_plan
        plan = redact_plan(plan, original, snapshot)
    try:
        manifest = template_files.read_manifest(template_files.template_dir(template_id))
        layout = expand(manifest, snapshot, plan, scope=scope, member=member,
                        view_cache=_view_cache(*_revision(request, analysis_id)) if privacy is None else {})
    except (template_files.TemplateError, LayoutError) as error:
        raise HTTPException(400, str(error)) from None
    return snapshot, manifest, layout


@router.get("/{analysis_id}/scene")
def get_scene(request: Request, analysis_id: str, template: str | None = None):
    return _scene(request, analysis_id, template)[2]


@router.post("/{analysis_id}/scene")
def preview_scene(request: Request, analysis_id: str, body: dict = Body(...)):
    return JSONResponse(_scene(request, analysis_id, body.get("template"), body.get("plan", _UNSET_PLAN), body.get("privacy"),
                  scope=body.get("scope", "group"), member=body.get("member"))[2])


@router.get("/{analysis_id}/html")
def get_html(request: Request, analysis_id: str, template: str | None = None, privacy_mode: str | None = None):
    snapshot, manifest, layout = _scene(request, analysis_id, template, privacy={"mode": privacy_mode} if privacy_mode else None)
    return _html_with_assets(request, snapshot, manifest, layout)


@router.post("/{analysis_id}/html")
def preview_html(request: Request, analysis_id: str, body: dict = Body(...)):
    snapshot, manifest, layout = _scene(request, analysis_id, body.get("template"), body.get("plan", _UNSET_PLAN), body.get("privacy"),
                                      scope=body.get("scope", "group"), member=body.get("member"))
    if body.get("editor") and body.get("privacy") is None:
        from .media import render_bundle
        media = render_bundle(request, snapshot, manifest, layout, preview=True, full_plan=body.get("plan", _UNSET_PLAN))
        layout = {**layout, "scenes": []}
        try:
            avatars = {row["pid"]: row.get("avatarUrl") or f"/api/analysis/{analysis_id}/assets/{row['avatarRef']}"
                       for row in snapshot["roster"] if row.get("avatarUrl") or row.get("avatarRef")}
            return HTMLResponse(render_analysis(snapshot, layout, avatars=avatars, preview=True, media=media))
        except (template_files.TemplateError, LayoutError) as error:
            raise HTTPException(400, str(error)) from None
    return _html_with_assets(request, snapshot, manifest, layout, full_plan=body.get("plan", _UNSET_PLAN))


@router.get("/{analysis_id}/editor")
def editor_data(request: Request, analysis_id: str):
    snapshot = _load(request, analysis_id)
    if not text_review(request, analysis_id)["confirmed"]:
        raise HTTPException(409, "请先完成文字审计，再进入报告编辑器")
    return {"group": snapshot["group"], "roster": snapshot["roster"],
            "availableItems": [key for key, state in snapshot["results"].items() if state.get("status") == "ok"]}


@router.get("/{analysis_id}/preview-reader/{member}")
def preview_reader(request: Request, analysis_id: str, member: str):
    snapshot = _load(request, analysis_id)
    if not any(row["pid"] == member for row in snapshot["roster"]):
        raise HTTPException(404, "成员不在报告中")
    return reader(snapshot, member=member)


def _avatar_bytes(request, snapshot, resource_id):
    if not any(row.get("avatarRef") == resource_id for row in snapshot["roster"]):
        raise HTTPException(404, "没有这张头像")
    try:
        return asset_store.read(request.app.state.paths.assets,
                                snapshot["provenance"].get("uploadId", snapshot["analysisId"]), resource_id)
    except (OSError, ValueError):
        raise HTTPException(404, "头像资源不存在或已损坏") from None


def inline_avatars(request, snapshot):
    result = {}
    for row in snapshot["roster"]:
        if row.get("avatarUrl"):
            result[row["pid"]] = row["avatarUrl"]
            continue
        if row.get("avatarRef"):
            try:
                data = _avatar_bytes(request, snapshot, row["avatarRef"])
            except HTTPException:
                continue  # Missing optional media falls back to initials.
            result[row["pid"]] = "data:image/webp;base64," + base64.b64encode(data).decode("ascii")
    return result


@router.get("/{analysis_id}/preview-raster-avatars")
def preview_raster_avatars(request: Request, analysis_id: str, template: str):
    """Prepare optional export images only when the editor's poster tool opens."""
    from ..deliver.raster_avatars import prepare
    snapshot, manifest, layout = _scene(request, analysis_id, template)
    if not manifest.get('rasterAvatars'):
        return {}
    return prepare(snapshot, layout, manifest, inline_avatars(request, snapshot))


def _html_with_assets(request, snapshot, manifest, layout, *, full_plan=_UNSET_PLAN):
    from .media import render_bundle
    try:
        return HTMLResponse(render_analysis(snapshot, layout, avatars=inline_avatars(request, snapshot),
                                            media=render_bundle(request, snapshot, manifest, layout, full_plan=full_plan)))
    except (template_files.TemplateError, LayoutError) as error:
        raise HTTPException(400, str(error)) from None


@router.get("/{analysis_id}/assets/{resource_id}")
def get_asset(request: Request, analysis_id: str, resource_id: str):
    return Response(_avatar_bytes(request, _load(request, analysis_id), resource_id), media_type="image/webp",
                    headers={"Cache-Control": "private, max-age=86400"})


@router.post("/{analysis_id}/exports")
def export_report(request: Request, analysis_id: str, body: dict = Body(...)):
    _require_text_review(request, analysis_id)
    if set(body) - {"template", "plan", "name", "privacy", "format"}:
        raise HTTPException(400, "导出包含未知选项")
    export_format = body.get("format", "site")
    if export_format not in ("site", "html"):
        raise HTTPException(400, "导出格式必须是 site 或 html")
    privacy = body.get("privacy")
    if privacy is None:
        privacy = export_privacy(request, analysis_id)
    snapshot, manifest, layout = _scene(request, analysis_id, body.get("template"),
                                        body.get("plan", _UNSET_PLAN), privacy)
    try:
        from .media import render_bundle
        document = render_analysis(snapshot, layout, avatars=inline_avatars(request, snapshot),
                                   media=render_bundle(request, snapshot, manifest, layout))
        if export_format == "site":
            data, size_info = site_archive(document)
        else:
            data = document.encode("utf-8")
            size_info = budget({"index.html": data})
        content_hash = "sha256:" + hashlib.sha256(data).hexdigest()
        render_signature = fingerprint({"analysis": fingerprint(snapshot), "manifest": manifest,
                                        "layout": layout, "contentHash": content_hash})
        export_id = _identity()
        target = write_export(request.app.state.paths.exports, export_id,
                              body.get("name") or "年度报告", ".zip" if export_format == "site" else ".html", data)
    except (ValueError, template_files.TemplateError) as error:
        raise HTTPException(400, str(error)) from None
    record = {"exportId": export_id, "analysisId": analysis_id, "template": layout["theme"],
              "format": export_format, "path": str(target), "name": target.name, "bytes": len(data), "site": size_info,
              "createdAt": datetime.now(timezone(timedelta(hours=8))).isoformat(),
              "privacy": snapshot["privacy"], "contentHash": content_hash, "renderSignature": render_signature}
    try:
        request.app.state.db.save_analysis_export(record)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return record


@router.get("/{analysis_id}/exports")
def list_exports(request: Request, analysis_id: str):
    _load(request, analysis_id)
    return {"analysisId": analysis_id, "exports": [dict(record, exists=Path(record["path"]).is_file())
             for record in request.app.state.db.list_analysis_exports(analysis_id)]}


def save_client_export(request, analysis_id, suffix, data, name):
    """Record a browser-rendered artifact against its immutable source snapshot."""
    _require_text_review(request, analysis_id)
    snapshot = _load(request, analysis_id)
    export_id = _identity()
    content_hash = "sha256:" + hashlib.sha256(data).hexdigest()
    target = write_export(request.app.state.paths.exports, export_id, name, suffix, data)
    record = {"exportId": export_id, "analysisId": analysis_id, "template": "", "format": suffix.lstrip("."),
              "path": str(target), "name": target.name, "bytes": len(data), "origin": "client",
              "createdAt": datetime.now(timezone(timedelta(hours=8))).isoformat(), "privacy": snapshot["privacy"],
              "contentHash": content_hash, "renderSignature": fingerprint({"analysis": fingerprint(snapshot),
                                                                            "origin": "client", "contentHash": content_hash})}
    try:
        request.app.state.db.save_analysis_export(record)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return record


@router.post("/{analysis_id}/reanalyze")
async def reanalyze(request: Request, analysis_id: str, body: dict = Body(...), wait: bool = True):
    if not set(body) <= {"changes", "inputSettings", "privacy"} or "changes" not in body or not isinstance(body["changes"], dict) or any(not isinstance(v, dict) for v in body["changes"].values()):
        raise HTTPException(400, "请求必须包含按分析项分组的 changes")
    next_id = _identity()
    with request.app.state.analysis_input_lock:
        previous = _load(request, analysis_id)
        policy = _policy(body.get("privacy", previous["privacy"]))
        operational = _operational_snapshot(request, previous)
        upload_id = previous["provenance"].get("uploadId", analysis_id)
        request.app.state.db.reserve_analysis_input(next_id, upload_id)
        try:
            job = request.app.state.analysis_supervisor.submit(dict(operation='reanalyze',analysisId=next_id,
                previousId=analysis_id,dataset=operational['provenance'].get('dataset'),uploadId=upload_id,
                changes=body['changes'],settingsChanges=body.get('inputSettings'),privacy=dict(mode=policy.mode,hide=sorted(policy.hide))))
        except Exception:
            request.app.state.db.release_analysis_input(next_id)
            raise
    if not wait:
        return dict(analysisId=next_id,stage=job.stage)
    while not job.done:
        await asyncio.sleep(.05)
    if job.error or job.cancelled:
        raise HTTPException(400,job.error or job.message)
    return _load(request,next_id)


@router.get("/{analysis_id}/review")
def get_review(request: Request, analysis_id: str):
    snapshot = _load(request, analysis_id)
    saved = plan_store.read(request.app.state.paths.root / "reviews", analysis_id) or {}
    return {"analysisId": analysis_id, "outputs": review_catalog(snapshot),
            "checked": saved.get("checked", []),
            "parentAnalysisId": snapshot["provenance"].get("parentAnalysisId"),
            "inputSettings": snapshot["provenance"].get("inputSettings", {})}


@router.put("/{analysis_id}/review")
def save_review(request: Request, analysis_id: str, body: dict = Body(...)):
    snapshot = _load(request, analysis_id)
    valid = {row["source"] for row in review_catalog(snapshot)}
    checked = body.get("checked")
    if set(body) != {"checked"} or not isinstance(checked, list) or len(checked) > len(valid) or any(not isinstance(key, str) or key not in valid for key in checked):
        raise HTTPException(400, "checked 必须是有效分析输出的数组")
    saved = {"checked": sorted(set(checked))}
    plan_store.write(request.app.state.paths.root / "reviews", analysis_id, saved)
    return saved


@router.get("/{analysis_id}/review/rows")
def get_review_rows(request: Request, analysis_id: str, source: str, q: str = Query("", max_length=120),
                    offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=200)):
    snapshot = _load(request, analysis_id)
    if source not in {row["source"] for row in review_catalog(snapshot)}:
        raise HTTPException(400, "无效的分析输出")
    return review_rows(snapshot, source, q, offset, limit)


@router.post("/{analysis_id}/review/corrections")
async def apply_review_corrections(request: Request, analysis_id: str, body: dict = Body(...)):
    if set(body) - {"excludeMembers", "excludeWords", "excludeMemes"}:
        raise HTTPException(400, "未知的校对操作")
    snapshot = _load(request, analysis_id)
    members, words = body.get("excludeMembers", []), body.get("excludeWords", [])
    memes = body.get("excludeMemes", [])
    roster_ids = {row["pid"] for row in snapshot["roster"]}
    if not isinstance(members, list) or any(not isinstance(pid, str) or pid not in roster_ids for pid in members):
        raise HTTPException(400, "只能排除当前报告中的成员")
    try:
        normalize_settings({"excludedWords": words, "excludedMemes": memes})
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    operational = _operational_snapshot(request, snapshot)
    settings = operational["provenance"]["inputSettings"]
    changes = {}
    if members:
        # Existing exclusions may have been redacted publicly. Merge on the
        # server so adding a visible alias cannot undo earlier corrections.
        changes["filters"] = {"exclude_uins": list(dict.fromkeys([
            *settings.get("filters", {}).get("exclude_uins", []), *members]))}
    if words:
        changes["excludedWords"] = list(dict.fromkeys([*settings.get("excludedWords", []), *words]))
    if memes:
        changes["excludedMemes"] = list(dict.fromkeys([*settings.get("excludedMemes", []), *memes]))
    if not changes:
        raise HTTPException(400, "没有待应用的修正")
    return await reanalyze(request, analysis_id, {"changes": {}, "inputSettings": changes})

@router.post("/{analysis_id}/exports/png")
async def export_png(request: Request, analysis_id: str, name: str = ""):
    if request.headers.get("content-type", "").split(";")[0] != "image/png":
        raise HTTPException(400, "请上传 PNG 图片")
    data = await request.body()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise HTTPException(400, "不是有效的 PNG 图片")
    record = save_client_export(request, analysis_id, ".png", data, name or "年度报告")
    return dict(record, dir=str(Path(record["path"]).parent), suffix=".png")

@router.post("/{analysis_id}/words/merge")
def merge_words(request: Request, analysis_id: str, body: dict = Body(...)):
    snapshot = _load(request, analysis_id)
    word = str(body.get("word") or "").strip()
    if not word:
        raise HTTPException(400, "word 不能为空")
    weight = body.get("weight", 1000)
    if type(weight) is not int:
        raise HTTPException(400, "weight 必须是整数")
    entry_id = request.app.state.db.add_lexicon(word, group_id=snapshot["group"]["id"], kind="word", weight=weight)
    return {"ok": True, "id": entry_id, "word": word}


def _require_text_review(request, analysis_id):
    if not text_review(request, analysis_id)["confirmed"]:
        raise HTTPException(409, "请先完成文字审计，再导出报告")


@router.get("/{analysis_id}/text-review")
def text_review(request: Request, analysis_id: str, offset: int = 0, limit: int = 200,
                domain: str = '', q: str = ''):
    from ..view.text_review import candidates, family_groups
    snapshot = _review_load(request, analysis_id)
    token = _review_token(snapshot)
    saved = plan_store.read(request.app.state.paths.root / "text-reviews", analysis_id) or {}
    settings = snapshot["provenance"]["inputSettings"]
    if not 0 <= offset or not 1 <= limit <= 1000 or domain not in ('','word','meme') or len(q)>1000:
        raise HTTPException(400,'审核分页参数无效')
    if snapshot['provenance'].get('localEvidence'):
        from ..corpus.report_evidence import projection
        from ..corpus.store import corpus_path
        reference = _dataset_reference(request,snapshot)
        projected = projection(corpus_path(request.app.state.paths.root/'napcat',reference['corpusId']).parent/'evidence.sqlite3',
            analysis_id,offset=offset,limit=limit,domain=domain,query=q)
    else:
        rows = candidates(snapshot)
        projected = dict(candidates=rows[offset:offset+limit],familyGroups=family_groups(snapshot),total=len(rows),hasMore=offset+limit<len(rows))
    return {"analysisId": analysis_id, "token": token, "confirmed": saved.get("token") == token,
            **projected,
            "excludedWords": settings.get("excludedWords", []),
            "excludedMemes": settings.get("excludedMemes", []),
            "mergedWords": settings.get("mergedWords", {}), "joinedWords": settings.get("joinedWords", []),
            "splitWords": settings.get("splitWords", {})}


@router.get("/{analysis_id}/text-review/context")
def text_review_context(request: Request, analysis_id: str, word: str = Query(..., min_length=1, max_length=1000),
                        domain: str = Query("word", pattern="^(word|meme)$"),
                        limit: int = Query(5, ge=1, le=20), offset: int = Query(0, ge=0),
                        stream: bool = Query(False), variant_only: bool = Query(False, alias="variantOnly")):
    # Complete repeated bodies can exceed a lexical query's limit. Keep the
    # word-domain bound while allowing saved expression representatives.
    if domain == "word" and len(word) > 120:
        raise HTTPException(422, "词语查询不能超过 120 个字符")
    snapshot = _review_load(request, analysis_id)
    if not word.strip():
        raise HTTPException(400, "请选择需要查看的词语")
    if not stream:
        return _text_review_context(request, snapshot, word.strip(), domain=domain, limit=limit, offset=offset,
                                    variant_only=variant_only)

    async def events():
        from ..view.text_review_context import ContextCancelled
        loop = asyncio.get_running_loop()
        queue = asyncio.Queue(maxsize=32)
        cancelled = threading.Event()
        def push(event):
            if not cancelled.is_set():
                def deliver():
                    if queue.full():
                        queue.get_nowait()
                    queue.put_nowait(event)
                loop.call_soon_threadsafe(deliver)
        def work():
            try:
                result = _text_review_context(request, snapshot, word.strip(), domain=domain, limit=limit,
                    offset=offset, variant_only=variant_only,
                    progress=lambda value: push(dict(type="progress", **value)), should_stop=cancelled.is_set)
                push({"type": "result", "result": result})
            except ContextCancelled:
                pass
            except Exception as error:
                logging.getLogger(__name__).exception("原文例句查找失败")
                push({"type": "error", "message": str(error.detail) if isinstance(error, HTTPException) else "查找原文失败，请重试"})
        task = asyncio.create_task(run_in_threadpool(work))
        try:
            yield json.dumps({"type": "progress", "stage": "source"}) + "\n"
            while True:
                event = await queue.get()
                yield json.dumps(event, ensure_ascii=False) + "\n"
                if event["type"] in ("result", "error"):
                    break
        finally:
            cancelled.set()
            # Threadpool work observes cancellation at phase/scan boundaries.
            # Keep its wrapper alive to consume completion after disconnect.
            task.add_done_callback(lambda completed: completed.exception() if not completed.cancelled() else None)
    return StreamingResponse(events(), media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "Content-Encoding": "identity", "X-Accel-Buffering": "no"})


def _text_review_context(request, snapshot, word, *, domain, limit, offset, variant_only=False, progress=None, should_stop=None):
    from ..view.text_review_context import context, settings_json
    analysis_id = snapshot['analysisId']
    empty = {"analysisId": analysis_id, "word": word, "domain": domain, "available": False, "totalMatches": 0,
             "matchedMessages": 0, "examples": [], "hasMore": False}
    if "excerpts" in snapshot.get("privacy", {}).get("hide", []):
        return dict(empty, reason="分析阶段已隐藏原文。请使用保留原文的本地分析进行审核。")
    # Context only needs local input settings and tokenization parameters.
    # Copying the full report's measurements for every clicked word is wasteful.
    operational = _operational_snapshot(request, {key: snapshot[key] for key in ('analysisId', 'provenance', 'params')})
    try:
        reference = operational['provenance'].get('dataset')
        if not reference:
            raise ValueError('分析缺少固定数据集，请重新采集或导入')
        if fingerprint(reference) != snapshot['provenance']['inputFingerprint']:
            raise ValueError('消息库版本引用不匹配')
        evidence_source = request.app.state.text_review_sources.get_corpus(request.app.state.paths.root / 'napcat',
            reference,settings_json(operational['provenance']['inputSettings']),progress=progress,should_stop=should_stop)
    except (OSError, ValueError) as error:
        reason = "找不到消息数据集，请重新采集或导入以查看例句" if isinstance(error, OSError) else str(error)
        return dict(empty, reason=reason)
    return context(dict(snapshot, params=operational['params']), evidence_source, word,
                   domain=domain, limit=limit, offset=offset, variant_only=variant_only,
                   progress=progress, should_stop=should_stop)


@router.post("/{analysis_id}/text-review/preview")
def preview_text_review(request: Request, analysis_id: str, body: dict = Body(...)):
    from ..view.text_review_context import preview
    snapshot = _review_load(request, analysis_id)
    keys = {"excludedWords", "mergedWords", "joinedWords", "splitWords"}
    if set(body) - keys - {"token", "text"}:
        raise HTTPException(400, "未知文字预览设置")
    if body.get("token") != _review_token(snapshot):
        raise HTTPException(409, "分析结果已变化，请重新检查文字审计")
    text = body.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > 2000:
        raise HTTPException(400, "预览文字不能为空且最多2000字")
    settings = dict(snapshot["provenance"]["inputSettings"])
    settings.update({key: body[key] for key in keys if key in body})
    try:
        settings = normalize_settings(settings)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    return preview(snapshot, text, settings)


@router.post("/{analysis_id}/text-review/confirm")
def confirm_text_review(request: Request, analysis_id: str, body: dict = Body(...)):
    token = _review_token(_review_load(request, analysis_id))
    if body.get("token") != token:
        raise HTTPException(409, "分析结果已变化，请重新检查文字审计")
    plan_store.write(request.app.state.paths.root / "text-reviews", analysis_id,
                     {"token": token, "confirmedAt": datetime.now(timezone(timedelta(hours=8))).isoformat()})
    return {"analysisId": analysis_id, "confirmed": True}


@router.post("/{analysis_id}/text-review")
async def apply_text_review(request: Request, analysis_id: str, body: dict = Body(...)):
    from ..view.text_review import review_token
    snapshot = _load(request, analysis_id)
    fields = {"excludedWords", "mergedWords", "joinedWords", "splitWords", "excludedMemes"}
    if set(body) - {"token", *fields}:
        raise HTTPException(400, "未知文字审计设置")
    if body.get("token") != review_token(snapshot):
        raise HTTPException(409, "分析结果已变化，请重新检查文字审计")
    # A submission from either domain must preserve rules in the other domain.
    settings = {key: body[key] for key in fields if key in body}
    try:
        normalize_settings(settings)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    next_snapshot = await reanalyze(request, analysis_id, {"changes": {}, "inputSettings": settings})
    next_id = next_snapshot["analysisId"]
    plan = _saved_plan(request, analysis_id)
    if plan:
        plan_store.write(request.app.state.paths.plans, next_id, plan)
    privacy = plan_store.read(request.app.state.paths.root / "export-privacy", analysis_id)
    if privacy:
        plan_store.write(request.app.state.paths.root / "export-privacy", next_id, privacy)
    return {"analysisId": next_id}


@router.get("/{analysis_id}/export-privacy")
def export_privacy(request: Request, analysis_id: str):
    _load(request, analysis_id)
    return plan_store.read(request.app.state.paths.root / "export-privacy", analysis_id) or {"mode": "share", "hide": []}


@router.put("/{analysis_id}/export-privacy")
def save_export_privacy(request: Request, analysis_id: str, body: dict = Body(...)):
    _load(request, analysis_id)
    policy = _policy(body)
    value = {"mode": policy.mode, "hide": sorted(policy.hide)}
    plan_store.write(request.app.state.paths.root / "export-privacy", analysis_id, value)
    return value
