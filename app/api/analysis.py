"""Analysis resources and their derived views and exports."""
from __future__ import annotations

import hashlib
import base64
import json
import uuid
import asyncio
import logging
import time
import threading
import sqlite3
from stat import S_ISREG
from functools import lru_cache
from copy import deepcopy
from datetime import datetime
from datetime import timezone, timedelta
from pathlib import Path

from fastapi import APIRouter, Body, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, StreamingResponse, Response, JSONResponse
from starlette.concurrency import run_in_threadpool

from .system import _require_local_origin
from .diagnostics import DiagnosticHTTPError, from_request
from ..infra.diagnostics import DiagnosticError, error_evidence, merge_evidence

from ..declare.analysis import validate_analysis, fingerprint
from ..declare.params import PARAMS
from ..declare.input_settings import FILTER_SPECS, input_settings as normalize_settings
from ..declare.privacy import schemas_for_analysis
from ..declare.registry import ITEMS_BY_ID
from ..declare.sources import effective_keys, shares_word_assignment
from ..infra import analysis_store, asset_store, plan_store, report_versions
from ..infra.storage import bytes_at, corpus_storage, storage_path
from ..infra.performance import timed, span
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
from ..deliver.raster_avatars import AvatarCache
from ..deliver.site import SiteBudgetError, archive_preview, site_archive
from ..declare.avatars import remote_avatar
from ..deliver.exports import safe_name, write_export
from ..deliver.export_jobs import ExportCancelled, ExportFailure
from ..deliver.export_limits import MIB, export_limits

router = APIRouter(prefix="/api/analysis")
export_router = APIRouter(prefix="/api/export")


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


def _operational_settings(request, snapshot):
    """Restore local settings without copying measurements or loading evidence."""
    restored = deepcopy({key: snapshot[key] for key in ("provenance", "params")})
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
    return restored


def _operational_snapshot(request, snapshot):
    """Only the reanalysis worker needs the previous facts and candidate pools."""
    restored = {**snapshot, **_operational_settings(request, snapshot)}
    if snapshot.get("privacy", {}).get("hide"):
        restored["results"] = {}
        restored["measures"] = {}
    elif restored['provenance'].get('localEvidence'):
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
    except ValueError as error:
        exc = HTTPException(409, "分析数据结构不兼容，需要重新分析")
        exc._diagnostic_evidence = merge_evidence(error_evidence(error), {'subReason': 'analysis_corrupt'})
        raise exc from None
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
    versions = request.app.state.db.get_report_versions(analysis_id)
    if report_versions.snapshot_status(versions) == "newer":
        raise HTTPException(409, "这份报告由更新版本创建，请升级 GroupRecap 后打开")
    try:
        return _validated_snapshot(*_revision(request, analysis_id))
    except FileNotFoundError as error:
        exc = HTTPException(404, "没有这份分析")
        exc._diagnostic_evidence = error_evidence(error)
        raise exc from None
    except ValueError as error:
        exc = HTTPException(400, "无效的分析标识或文件")
        exc._diagnostic_evidence = merge_evidence(error_evidence(error), {'subReason': 'analysis_corrupt'})
        raise exc from None


def _review_load(request, analysis_id):
    try:
        _,revision = _revision(request,analysis_id)
        header = request.app.state.db.get_review_header(analysis_id,revision)
        if header is not None and header['provenance'].get('localEvidence'):
            return header
    except (FileNotFoundError,ValueError):
        pass
    snapshot = _load(request,analysis_id)
    if not snapshot['provenance'].get('localEvidence'):
        raise HTTPException(409, '这份报告缺少当前版本的文字审计数据，请重新分析')
    header = _review_header(snapshot)
    request.app.state.db.save_review_header(analysis_id,_revision(request,analysis_id)[1],header)
    return header


def _review_header(snapshot):
    from ..view.text_review import review_token
    header = {key:snapshot[key] for key in ('analysisId','provenance','params','group','roster','privacy')}
    return dict(header,_reviewToken=review_token(snapshot))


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
                for key in ("exclude_uins", "exclude_interaction_uins", "only_uins"):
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
        raise


@timed('pipeline', 'compute_publish')
def _calculate_publish(request, session, analysis_id, *, previous=None, changes=None, item_ids=None, upload_id=None, policy=None, progress=None, should_stop=None):
    if previous is None:
        # Local vocabulary seeds the shared word settings and the independent
        # expression settings for each new analysis.
        words = request.app.state.db.words_of() + request.app.state.db.words_of(str(session.export.chat_info.group_id))
        if words:
            changes = deepcopy(changes or {})
            key = 'analyze.extra_words'
            selected = [ITEMS_BY_ID[name] for name in (ITEMS_BY_ID if item_ids is None else item_ids)]
            shared = [item for item in selected if shares_word_assignment(item)]
            explicit = {item.id for item in shared if key in changes.get(item.id, {})}
            seeded = explicit or ({shared[0].id} if shared else set())
            for item in selected:
                if item.id in seeded or (item not in shared and key in effective_keys(item)):
                    values = changes.setdefault(item.id, {})
                    values[key] = list(dict.fromkeys([*words, *values.get(key, [])]))
    try:
        snapshot = session.run(analysis_id, previous=previous, changes=changes, item_ids=item_ids,
                               progress=progress, should_stop=should_stop)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    snapshot["provenance"]["uploadId"] = upload_id or analysis_id
    if session.engine.errors:
        item, error = next(iter(session.engine.errors.items()))
        raise DiagnosticError('analysis.worker.failed', 'analysis', 'measure',
            evidence=dict(error_evidence(error), itemId=item, failedCount=len(session.engine.errors))) from error
    reference = session.export.meta.raw.get('dataset')
    report_progress = getattr(progress, 'publish', None)
    if reference:
        snapshot['provenance']['dataset'] = reference
        from ..corpus.review_build import build_review
        if report_progress:
            report_progress('review')
        with span('pipeline', 'review.build'):
            build_review(snapshot,session.export,session.identity,should_stop=should_stop,
                         progress=(lambda event: report_progress(**event)) if report_progress else None,
                         expression_evidence=session.expression_review_evidence(snapshot))
    if report_progress:
        report_progress('privacy')
    policy = policy or PrivacyPolicy.from_mode("private")
    from .. import providers
    providers.for_export(session.export).avatar.publish(request, session.export, snapshot, policy)
    with span('pipeline', 'privacy.project'):
        published = apply_analysis_privacy(snapshot, policy, schemas_for_analysis(snapshot), reuse_unredacted=True)
    if reference:
        from ..corpus.evidence import EvidenceStore
        from ..corpus.report_evidence import publish_projection
        if report_progress:
            report_progress('review_index')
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
    summary_saved = False
    db = request.app.state.db
    if report_progress:
        report_progress('save')
    try:
        if should_stop and should_stop():
            raise InterruptedError("Analysis cancelled")
        with span('pipeline', 'report.publish'):
            # Make the index durable before the atomic snapshot rename. The
            # list only exposes it once the immutable file actually exists.
            db.save_analysis_summary(published)
            summary_saved = True
            target = analysis_store.publish(request.app.state.paths.analyses, published)
            stat = target.stat()
            db.save_review_header(analysis_id,(stat.st_mtime_ns,stat.st_ctime_ns,stat.st_size),_review_header(published))
    except Exception:
        if target is not None:
            target.unlink(missing_ok=True)
        if summary_saved:
            db.delete_analysis_summary(analysis_id)
        db.delete_analysis_config(analysis_id)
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


@router.get("")
def list_analyses(request: Request, limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
                  includeMissing: bool = False):
    rows = []
    state = request.app.state
    with state.db.analysis_summaries() as summaries:
        for entry in summaries:
            try:
                path = analysis_store.analysis_path(state.paths.analyses, entry['analysis_id'])
                try:
                    info = path.stat()
                except FileNotFoundError:
                    if not includeMissing:
                        continue
                    info = None
                if info is not None and not S_ISREG(info.st_mode):
                    continue
                summary = json.loads(entry['value'])
            except (OSError, ValueError):
                logging.getLogger(__name__).warning('Skipping unreadable analysis summary %s', entry.get('analysis_id'), exc_info=True)
                continue
            if offset:
                offset -= 1
                continue
            versions = summary.pop('versions', {})
            compatibility = report_versions.snapshot_status(versions)
            if report_versions.newer_plan(versions):
                compatibility = 'newer'
            versions.pop('outputs', None)
            if 'provider' not in summary:
                from .. import providers
                gid = str((summary.get('group') or {}).get('id') or '')
                inferred = 'wechat' if gid.endswith('@chatroom') or summary.get('addressing') == 'uid' else 'napcat'
                spec = providers.get(inferred)
                summary['provider'] = spec.id
                summary['providerName'] = spec.display_name
            rows.append(dict(summary, analysisId=entry['analysis_id'], createdAt=entry['created_at'],
                             versions=versions, compatibility=compatibility,
                             bytes=info.st_size if info is not None else 0, exists=info is not None))
            if len(rows) == limit:
                break
    return {"analyses": rows}


@router.get('/jobs')
def active_analysis_jobs(request: Request):
    return {'jobs':request.app.state.analysis_supervisor.active_jobs()}


@router.get('/{analysis_id}/storage')
def analysis_storage(request: Request, analysis_id: str):
    _require_local_origin(request)
    paths = request.app.state.paths
    db = request.app.state.db
    root = paths.root.resolve()
    rows = []

    def add(key, label, files, *, shared=False):
        size = sum(bytes_at(root, path) for path in files)
        if size:
            rows.append(dict(key=key, label=label, bytes=size, shared=shared))

    try:
        target, input_id, archive, _ = _analysis_storage_sources(paths, db, analysis_id)
        add('result', '分析结果', [target])
        add('plan', '报告版式', [analysis_store.analysis_path(paths.plans, analysis_id)])
        add('review', '文本审核记录', [analysis_store.analysis_path(root / 'text-reviews', analysis_id)])
        add('media', '素材配置与记录', [analysis_store.analysis_path(root / 'media' / 'reports', analysis_id)])
        if input_id:
            shared_input = db.analysis_input_references(input_id) > 1
            add('assets', '报告素材', [analysis_store.analysis_path(paths.assets, input_id).with_suffix('')],
                shared=shared_input)
        export_root = paths.exports.resolve()
        exports = {Path(record['path']) for record in db.list_analysis_exports(analysis_id)}
        add('exports', '报告导出文件', [path for path in exports if path.is_relative_to(export_root)])
        if archive:
            rows.extend(corpus_storage(root, archive.parent))
    except (OSError, ValueError) as error:
        raise DiagnosticHTTPError(
            500, '无法读取分析任务的磁盘占用', 'operation.failed', 'storage', 'read',
            evidence=merge_evidence(error_evidence(error), {'subReason': 'storage_inspect_failed'}),
        ) from None
    return dict(rows=rows)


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


def _analysis_storage_sources(paths, db, analysis_id):
    from ..corpus.store import corpus_path

    try:
        target = analysis_store.analysis_path(paths.analyses, analysis_id)
        target, info = storage_path(paths.root, 'analyses/' + target.name, missing_ok=True)
        if info is not None and not S_ISREG(info.st_mode):
            raise ValueError('分析路径无效')
    except ValueError as error:
        raise HTTPException(400, '无效的分析标识或文件') from error
    provenance = None
    try:
        value = analysis_store.read(paths.analyses, analysis_id)
        if isinstance(value, dict) and isinstance(value.get('provenance'), dict):
            provenance = value['provenance']
    except FileNotFoundError:
        if not db.has_analysis_summary(analysis_id):
            raise HTTPException(404, '没有这份分析') from None
    except ValueError:
        pass  # Damaged or unreadable JSON can still be removed using its index.
    input_id = db.analysis_input(analysis_id)
    config = db.get_analysis_config(analysis_id) or {}
    reference = config.get('dataset')
    if provenance is not None:
        input_id = input_id or provenance.get('uploadId', analysis_id)
        reference = reference or provenance.get('dataset')
    if input_id:
        try:
            analysis_store.analysis_path(paths.assets, input_id)
        except ValueError:
            input_id = None
    archive = None
    if isinstance(reference, dict) and isinstance(reference.get('corpusId'), str):
        try:
            archive = corpus_path(paths.root / 'napcat', reference['corpusId'])
        except ValueError:
            pass
    unknown = not input_id or (archive is None and (provenance is None or reference is not None
                              or provenance.get('datasetRedacted')))
    return target, input_id, archive, bool(unknown)


@router.delete("/{analysis_id}")
def delete_analysis(request: Request, analysis_id: str):
    from .media import active_job
    from ..corpus.maintenance import remove_report_evidence
    from ..corpus.store import Corpus

    _require_local_origin(request)
    state = request.app.state
    paths, db = state.paths, state.db
    supervisor = state.analysis_supervisor
    ai_jobs = state.ai_copy_jobs
    with state.analysis_input_lock, ai_jobs.lock:
        target, upload_id, archive, unknown = _analysis_storage_sources(paths, db, analysis_id)
        job = supervisor.refresh(analysis_id)
        if (job and not job.done) or supervisor.cleanup_pending(analysis_id):
            raise HTTPException(409, '请先取消正在运行的分析并等待退出')
        if supervisor.references_parent(analysis_id):
            raise HTTPException(409, '有任务正在使用这份分析，请先完成或取消任务')
        if active_job(request, analysis_id):
            raise HTTPException(409, '请先停止正在获取的素材')
        if state.export_jobs.active(analysis_id):
            raise HTTPException(409, '请先完成或取消这份报告的导出')
        if any(row['report_id'] == analysis_id and row['status'] in ('running', 'pausing')
               for row in db.list_ai_jobs()):
            raise HTTPException(409, '请先暂停这份报告正在运行的 AI 文案任务')

        retained = not upload_id or bool(db.analysis_input_references(upload_id, excluding=analysis_id))
        archive_result = None
        try:
            root = paths.root.resolve()
            files = []
            for record in db.list_analysis_exports(analysis_id):
                exported = Path(record['path'])
                if exported.is_relative_to(root / 'exports'):
                    files.append(exported.relative_to(root).as_posix())
            for folder in (paths.plans, paths.root / 'reviews', paths.root / 'text-reviews',
                           paths.root / 'media' / 'reports'):
                files.append((folder.relative_to(paths.root) / target.name).as_posix())
            local_files = []
            for relative in files:
                path, info = storage_path(root, relative, missing_ok=True)
                if info is not None and not S_ISREG(info.st_mode):
                    raise ValueError('报告关联文件路径无效')
                local_files.append(path)
            if archive:
                storage_path(root, archive.relative_to(paths.root).as_posix(), missing_ok=True)
                evidence = archive.with_name('evidence.sqlite3')
                storage_path(root, evidence.relative_to(paths.root).as_posix(), missing_ok=True)
            if not retained:
                storage_path(root, 'assets/' + upload_id, missing_ok=True)
            for path in local_files:
                path.unlink(missing_ok=True)
            if not retained:
                asset_store.delete_input(paths.assets, upload_id)
            if archive and archive.is_file():
                remove_report_evidence(evidence, analysis_id)
                with Corpus(archive) as corpus:
                    corpus.unpin(analysis_id)
            supervisor.forget(analysis_id)
            target.unlink(missing_ok=True)
        except (OSError, ValueError, sqlite3.Error) as error:
            raise DiagnosticHTTPError(
                500, '无法清理分析文件，请关闭正在使用文件的程序后重试', 'operation.failed', 'analysis', 'write',
                evidence=merge_evidence(error_evidence(error), {'subReason': 'analysis_delete_failed'}),
            ) from None
        db.delete_report_metadata(analysis_id)
        state.export_jobs.forget_report(analysis_id)
        state.analysis_jobs.discard(analysis_id)
        if archive and archive.is_file():
            manager = state.napcat_tasks
            with manager.lock:
                if not manager.thread or not manager.thread.is_alive():
                    from ..corpus.archive_cleanup import delete_unreferenced
                    try:
                        archive_result = delete_unreferenced(
                            paths.root, archive.parent.name, capture_lease=manager.lease
                        )
                    except (RuntimeError, OSError) as error:
                        logging.getLogger(__name__).warning(
                            'Deferred unreferenced archive cleanup after analysis delete · %s',
                            error_evidence(error),
                        )
    return {'analysisId': analysis_id, 'removed': True, 'inputRetained': retained,
            'referencesUnknown': unknown,
            'archiveRemoved': bool(archive_result),
            'reclaimedBytes': archive_result['reclaimedBytes'] if archive_result else 0}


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
    if report_versions.newer_plan(request.app.state.db.get_report_versions(analysis_id)):
        raise HTTPException(409, "保存的版面需要更新版本的 GroupRecap，原文件已保留")
    try:
        return plan_store.read(request.app.state.paths.plans, analysis_id)
    except (OSError, ValueError) as error:
        exc = HTTPException(409, "保存的版面无法读取；原文件已保留，请修复后重试")
        exc._diagnostic_evidence = merge_evidence(error_evidence(error), {'subReason': 'plan_read_failed'})
        raise exc from None


def _scene(request, analysis_id, template_id=None, plan=_UNSET_PLAN, privacy=None, *, scope="group", member=None):
    snapshot = _load(request, analysis_id)
    if plan is _UNSET_PLAN:
        plan = _saved_plan(request, analysis_id)
    if not template_id:
        template_id = (plan.get("theme") if isinstance(plan, dict) else None) or template_files.default_template()
    text_keys = None
    if privacy is not None:
        original = snapshot
        snapshot = apply_analysis_privacy(snapshot, _policy(privacy), schemas_for_analysis(snapshot))
        from ..compose.privacy import redact_plan
        plan = redact_plan(plan, original, snapshot)
        if plan and {"excerpts", "nickname", "uin"}.intersection(snapshot["privacy"]["hide"]):
            # Keep private row keys out of the redacted snapshot and layout.
            def texts(report):
                return report["measures"].get("rec.topText", {}).get("main", {}).get("rows", {})
            text_keys = dict(zip(texts(original), texts(snapshot)))
    try:
        manifest = template_files.read_manifest(template_files.template_dir(template_id))
        layout = expand(manifest, snapshot, plan, scope=scope, member=member, text_keys=text_keys,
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
            group_ref = (snapshot.get("group") or {}).get("avatarRef")
            if group_ref and "avatar" not in snapshot.get("privacy", {}).get("hide", []):
                avatars["__group__"] = f"/api/analysis/{analysis_id}/assets/{group_ref}"
            return HTMLResponse(render_analysis(snapshot, layout, avatars=avatars, preview=True, media=media,
                                                review_expressions=_report_expressions(request, snapshot, manifest, layout),
                                                deferred_scenes=True))
        except (template_files.TemplateError, LayoutError) as error:
            raise HTTPException(400, str(error)) from None
    return _html_with_assets(request, snapshot, manifest, layout, full_plan=body.get("plan", _UNSET_PLAN))


@router.get("/{analysis_id}/editor")
def editor_data(request: Request, analysis_id: str):
    snapshot = _load(request, analysis_id)
    if not text_review_status(request, analysis_id)["confirmed"]:
        raise HTTPException(409, "请先完成文字审计，再进入报告编辑器")
    return {"group": snapshot["group"], "roster": snapshot["roster"], "privacy": snapshot["privacy"],
            "availableItems": [key for key, state in snapshot["results"].items() if state.get("status") == "ok"],
            "skippedItems": [key for key, state in snapshot["results"].items() if state.get("status") == "skipped"]}


@router.get("/{analysis_id}/preview-reader/{member}")
@router.get("/{analysis_id}/preview-reader/{theme}/{member}")
def preview_reader(request: Request, analysis_id: str, member: str, theme: str | None = None):
    snapshot = _load(request, analysis_id)
    if not any(row["pid"] == member for row in snapshot["roster"]):
        raise HTTPException(404, "成员不在报告中")
    limit = 10
    if theme:
        try:
            manifest = template_files.read_manifest(template_files.template_dir(theme))
        except template_files.TemplateError as error:
            raise HTTPException(400, str(error)) from None
        limit = max(limit, manifest.get("personalImageLimit", limit))
    return reader(snapshot, member=member, personal_image_limit=limit)


def _avatar_bytes(request, snapshot, resource_id):
    group_ref = (snapshot.get("group") or {}).get("avatarRef")
    if group_ref != resource_id and not any(row.get("avatarRef") == resource_id for row in snapshot["roster"]):
        raise HTTPException(404, "没有这张头像")
    try:
        return asset_store.read(request.app.state.paths.assets,
                                snapshot["provenance"].get("uploadId", snapshot["analysisId"]), resource_id)
    except (OSError, ValueError) as error:
        exc = HTTPException(404, "头像资源不存在或已损坏")
        exc._diagnostic_evidence = merge_evidence(error_evidence(error), {'subReason': 'media_asset_missing'})
        raise exc from None


def inline_avatars(request, snapshot):
    result = {}
    group_ref = (snapshot.get("group") or {}).get("avatarRef")
    if group_ref and "avatar" not in snapshot.get("privacy", {}).get("hide", []):
        try:
            data = _avatar_bytes(request, snapshot, group_ref)
            result["__group__"] = "data:image/webp;base64," + base64.b64encode(data).decode("ascii")
        except HTTPException:
            pass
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
    return prepare(snapshot, layout, manifest, inline_avatars(request, snapshot),
                   cache=AvatarCache(request.app.state.paths.root))


def _html_with_assets(request, snapshot, manifest, layout, *, full_plan=_UNSET_PLAN):
    from .media import render_bundle
    try:
        usage = {}
        document = render_analysis(snapshot, layout, avatars=inline_avatars(request, snapshot),
                                   media=render_bundle(request, snapshot, manifest, layout, full_plan=full_plan),
                                   review_expressions=_report_expressions(request, snapshot, manifest, layout),
                                   preview_usage=usage, avatar_cache=AvatarCache(request.app.state.paths.root))
        return HTMLResponse(document, headers={
            "X-Report-Copy": "1" if usage["copy"] else "0",
            "X-Report-Media": str(usage["media"]),
            "X-Report-Media-Selected": str(usage["media_selected"]),
        })
    except (template_files.TemplateError, LayoutError) as error:
        raise HTTPException(400, str(error)) from None


@router.get("/{analysis_id}/group-avatar")
def get_group_avatar(request: Request, analysis_id: str):
    snapshot = _load(request, analysis_id)
    if "avatar" in snapshot.get("privacy", {}).get("hide", []):
        raise HTTPException(404, "群头像已隐藏")
    group_ref = (snapshot.get("group") or {}).get("avatarRef")
    if group_ref:
        return Response(_avatar_bytes(request, snapshot, group_ref), media_type="image/webp",
                        headers={"Cache-Control": "private, max-age=3600"})
    reference = _dataset_reference(request, snapshot)
    if reference and (snapshot.get("provenance") or {}).get("provider") == "wechat":
        from ..corpus.store import corpus_path
        from ..wechat.archive import archive_group_avatar
        data = archive_group_avatar(corpus_path(request.app.state.paths.corpora_root, reference["corpusId"]),
                                    reference.get("datasetId"))
        if data:
            return Response(data, media_type="image/webp", headers={"Cache-Control": "private, max-age=3600"})
    raise HTTPException(404, "此报告没有可用的群头像")


@router.get("/{analysis_id}/assets/{resource_id}")
def get_asset(request: Request, analysis_id: str, resource_id: str):
    return Response(_avatar_bytes(request, _load(request, analysis_id), resource_id), media_type="image/webp",
                    headers={"Cache-Control": "private, max-age=86400"})


def _run_export(request, analysis_id, export_id, name, report_name, template, plan, privacy, limits, compress_images, advance):
    from .media import media_baseline, render_bundle
    from ..infra.log import get
    from ..media.budget import MediaBudget
    from ..media.store import state as media_state

    try:
        _require_text_review(request, analysis_id)
        snapshot, manifest, layout = _scene(request, analysis_id, template, plan, privacy)
        advance("assets", 15)
        avatars = inline_avatars(request, snapshot)
        expressions = _report_expressions(request, snapshot, manifest, layout)
        avatar_cache = AvatarCache(request.app.state.paths.root)
        media_budget = None
        if any(asset["status"] == "ready" for asset in media_state(request.app.state.paths, analysis_id)["assets"].values()):
            baseline = media_baseline(snapshot, layout, avatars, expressions, avatar_cache, limits)
            media_budget = MediaBudget.from_site(baseline)
            avatar_cache = AvatarCache(request.app.state.paths.root, offline=True)
        media = render_bundle(request, snapshot, manifest, layout, budget=media_budget)
        advance("render", 35)
        document = render_analysis(snapshot, layout, avatars=avatars, media=media,
                                   review_expressions=expressions, avatar_cache=avatar_cache)
        advance("package", 60)
        data, size_info = site_archive(document, file_limit=limits["fileLimitMb"] * MIB,
                                       total_limit=limits["totalLimitMb"] * MIB,
                                       file_count_limit=limits["fileCountLimit"],
                                       zip_limit=limits["zipLimitMb"] * MIB, compress_images=compress_images,
                                       update=advance)
        content_hash = "sha256:" + hashlib.sha256(data).hexdigest()
        render_signature = fingerprint({"analysis": fingerprint(snapshot), "manifest": manifest,
                                        "layout": layout, "contentHash": content_hash})
        advance("saving", 97)
        hidden = set(snapshot["privacy"]["hide"])
        scope = "群内分享" if not hidden else (
            "公开传播" if hidden == PrivacyPolicy.from_mode("public").hide else "自定义范围")
        target = write_export(request.app.state.paths.exports, export_id, f"{scope}-{name}", data, max_bytes=size_info["zipLimit"])
    except SiteBudgetError as error:
        raise ExportFailure(400, str(error), budget=error.info,
                            evidence=merge_evidence(error_evidence(error), {'subReason': 'export_budget_exceeded'})) from None
    except (ValueError, template_files.TemplateError, LayoutError) as error:
        raise ExportFailure(400, str(error),
                            evidence=merge_evidence(error_evidence(error), {'subReason': 'export_validation_failed'})) from None
    except HTTPException as error:
        if error.status_code < 500:
            raise ExportFailure(error.status_code, str(error.detail), evidence=error_evidence(error)) from None
        raise
    record = {"exportId": export_id, "analysisId": analysis_id, "reportName": report_name,
              "template": layout["theme"], "format": "site", "path": str(target), "name": target.name,
              "bytes": len(data), "site": size_info, "createdAt": datetime.now(timezone(timedelta(hours=8))).isoformat(),
              "privacy": snapshot["privacy"], "contentHash": content_hash, "renderSignature": render_signature}
    try:
        request.app.state.db.save_analysis_export(record)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    get("exports").info("报告导出 %s · ZIP 已保存 · %.1f MiB", export_id[-8:], len(data) / 1048576)
    return record


def _submit_export(request, analysis_id, body):
    _require_local_origin(request)
    state = request.app.state
    with state.analysis_input_lock:
        _require_text_review(request, analysis_id)
        if set(body) - {"template", "plan", "name", "privacy", "compressImages"}:
            raise HTTPException(400, "导出包含未知选项")
        compress_images = body.get("compressImages", True)
        if type(compress_images) is not bool:
            raise HTTPException(400, "是否允许压缩图片必须是布尔值")
        privacy = body.get("privacy")
        if privacy is None:
            privacy = export_privacy(request, analysis_id)
        _policy(privacy)
        plan = body["plan"] if "plan" in body else _saved_plan(request, analysis_id)
        name = safe_name(body.get("name") or "年度报告")
        report_name = safe_name(_load(request, analysis_id)["group"].get("name"), fallback="年度报告")
        limits = export_limits(state.db)
        export_id = _identity()
        try:
            return state.export_jobs.submit(export_id, analysis_id, report_name, lambda advance: _run_export(
                request, analysis_id, export_id, name, report_name, body.get("template"), plan, privacy, limits, compress_images, advance))
        except ExportFailure as error:
            raise HTTPException(error.status, str(error)) from None


@router.post("/{analysis_id}/exports/jobs", status_code=202)
def start_export(request: Request, analysis_id: str, body: dict = Body(...)):
    job, _ = _submit_export(request, analysis_id, body)
    return job


@router.post("/{analysis_id}/exports")
async def export_report(request: Request, analysis_id: str, body: dict = Body(...)):
    _, future = await run_in_threadpool(_submit_export, request, analysis_id, body)
    try:
        return await asyncio.shield(asyncio.wrap_future(future))
    except asyncio.CancelledError:
        if not future.cancelled():
            raise
        exc = HTTPException(409, "导出已取消")
        exc.cancelled = True
        raise exc from None
    except ExportCancelled:
        exc = HTTPException(409, "导出已取消")
        exc.cancelled = True
        raise exc from None
    except ExportFailure as error:
        response_error = HTTPException(error.status, str(error))
        response_error.diagnostic = getattr(error, 'diagnostic', None)
        raise response_error from None


@export_router.get("/jobs")
def list_export_jobs(request: Request, analysisId: str | None = None):
    return {"jobs": request.app.state.export_jobs.list(analysisId)}


@export_router.post("/jobs/{export_id}/cancel")
def cancel_export(request: Request, export_id: str):
    _require_local_origin(request)
    try:
        return request.app.state.export_jobs.cancel(export_id)
    except ExportFailure as error:
        raise HTTPException(error.status, str(error)) from None


def _export_records(request, analysis_id=None):
    return [dict(record, exists=Path(record["path"]).is_file())
            for record in request.app.state.db.list_analysis_exports(analysis_id) if record["format"] == "site"]


@export_router.post("/{export_id}/preview")
def preview_export(request: Request, export_id: str):
    _require_local_origin(request)
    state = request.app.state
    record = next((row for row in state.db.list_analysis_exports()
                   if row["exportId"] == export_id and row["format"] == "site"), None)
    if not record:
        raise HTTPException(404, "找不到这份导出记录")
    try:
        path = Path(record["path"]).resolve()
        if path.parent != state.paths.exports.resolve() or not path.is_file():
            raise HTTPException(404, "导出文件已移除或移动")
        with path.open("rb") as source:
            data = source.read(record["bytes"] + 1)
    except OSError:
        raise HTTPException(404, "无法读取这份导出文件") from None
    if "sha256:" + hashlib.sha256(data).hexdigest() != record.get("contentHash"):
        raise HTTPException(409, "文件与导出记录不一致，请确认文件或重新导出")
    return Response(archive_preview(data), media_type="text/plain",
                    headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@export_router.get("/history")
def export_history(request: Request):
    return {"exports": _export_records(request)}


@router.get("/{analysis_id}/exports")
def list_exports(request: Request, analysis_id: str):
    _load(request, analysis_id)
    return {"analysisId": analysis_id, "exports": _export_records(request, analysis_id)}


def _recovery_source(request, analysis_id):
    from ..corpus.snapshot import open_export

    state = request.app.state
    try:
        snapshot = analysis_store.read(state.paths.analyses, analysis_id)
        provenance = snapshot['provenance']
        reference = _dataset_reference(request, snapshot)
        if not reference:
            raise ValueError('No archive reference')
        open_export(state.paths.root / 'napcat', reference)
        settings = provenance.get('inputSettings', {})
        if provenance.get('inputSettingsRedacted'):
            settings = state.db.get_analysis_config(analysis_id)['inputSettings']
        policy = _policy(snapshot['privacy'])
        return reference, normalize_settings(settings), policy, provenance.get('uploadId', analysis_id)
    except (AttributeError, TypeError, KeyError, ValueError, OSError, sqlite3.Error, HTTPException):
        return None


@router.get("/{analysis_id}/compatibility")
def report_compatibility(request: Request, analysis_id: str):
    versions = request.app.state.db.get_report_versions(analysis_id)
    status = report_versions.snapshot_status(versions)
    if status == 'newer' or report_versions.newer_plan(versions):
        return dict(status='newer', message='此报告或保存的版面需要更新版本的 GroupRecap。')
    try:
        _load(request, analysis_id)
    except HTTPException as error:
        if error.status_code not in (400, 409):
            raise
        available = _recovery_source(request, analysis_id) is not None
        message = ('原消息仍可读取，可以重新分析并保留旧报告。' if available else
                   '无法读取报告或用于重算的消息快照。可以重新导入消息，或在导出中心打开已有导出。')
        return dict(status='reanalyze', message=message, canRecover=available)
    return dict(status='compatible')


@router.post("/{analysis_id}/recover")
def recover_report(request: Request, analysis_id: str):
    _require_local_origin(request)
    state = request.app.state
    with state.analysis_input_lock:
        compatibility = report_compatibility(request, analysis_id)
        if not compatibility.get('canRecover'):
            raise HTTPException(409, compatibility.get('message', '报告可以直接打开'))
        source = _recovery_source(request, analysis_id)
        if source is None:
            raise HTTPException(409, '无法读取用于重算的消息快照')
        reference, settings, policy, upload_id = source
        next_id = _identity()
        state.db.reserve_analysis_input(next_id, upload_id)
        try:
            job = state.analysis_supervisor.submit(dict(operation='recover', analysisId=next_id,
                previousId=analysis_id, dataset=reference, uploadId=upload_id, settings=settings,
                privacy=dict(mode=policy.mode, hide=sorted(policy.hide))))
        except Exception:
            state.db.release_analysis_input(next_id)
            raise
    return dict(analysisId=next_id, stage=job.stage)


def _copy_recovered_plan(request, previous_id, analysis_id):
    from ..compose.normalize import normalize_plan
    from ..compose.expand import plan_entries

    state = request.app.state
    with state.analysis_input_lock:
        try:
            plan = _saved_plan(request, previous_id)
            if plan:
                theme = plan['theme']
                plan = normalize_plan(plan, theme)
                manifest = template_files.installed_manifest(template_files.template_dir(theme))
                person_plan = normalize_plan(plan.get('personal'), theme, personal=True)
                if not plan_entries(manifest, plan, 'group')[1] and not plan_entries(manifest, person_plan, 'person')[1]:
                    plan_store.write(state.paths.plans, analysis_id, plan)
                    state.db.save_plan_versions(analysis_id, report_versions.plan_versions(manifest))
            privacy = plan_store.read(state.paths.root / 'export-privacy', previous_id)
            if privacy:
                plan_store.write(state.paths.root / 'export-privacy', analysis_id, privacy)
        except (HTTPException, LayoutError, template_files.TemplateError, KeyError, ValueError, OSError):
            logging.getLogger(__name__).warning('Saved plan remains with the original report', exc_info=True)


@router.post("/{analysis_id}/reanalyze")
async def reanalyze(request: Request, analysis_id: str, body: dict = Body(...), wait: bool = True):
    if not set(body) <= {"changes", "inputSettings", "privacy"} or "changes" not in body or not isinstance(body["changes"], dict) or any(not isinstance(v, dict) for v in body["changes"].values()):
        raise HTTPException(400, "请求必须包含按分析项分组的 changes")
    next_id = _identity()
    with request.app.state.analysis_input_lock:
        previous = _load(request, analysis_id)
        policy = _policy(body.get("privacy", previous["privacy"]))
        operational = _operational_settings(request, previous)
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
        error = HTTPException(400,job.error or job.message)
        error.diagnostic = job.diagnostic
        error.cancelled = job.cancelled
        raise error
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
    operational = _operational_settings(request, snapshot)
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

@router.post("/{analysis_id}/text-review/remember-word")
def remember_word(request: Request, analysis_id: str, body: dict = Body(...)):
    snapshot = _load(request, analysis_id)
    word = body.get('word')
    if set(body) != {'word'} or not isinstance(word, str) or not 0 < len(word.strip()) <= 120:
        raise HTTPException(400, '词语不能为空且最多 120 字')
    word = word.strip()
    reference = _dataset_reference(request, snapshot)
    if not reference:
        raise HTTPException(409, '找不到这份报告的消息库，请重新分析')
    from ..corpus.snapshot import open_export
    try:
        export = open_export(request.app.state.paths.root / 'napcat', reference)
    except (OSError, ValueError, sqlite3.Error) as error:
        raise DiagnosticHTTPError(
            409, '找不到这份报告的消息库，请重新分析', 'request.rejected', 'review', 'save',
            evidence=merge_evidence(error_evidence(error), {'subReason': 'text_review_unavailable'}),
        ) from None
    group = export.chat_info.group_id
    if not group:
        raise HTTPException(409, '这份报告缺少群号，无法记入群词库')
    request.app.state.db.add_lexicon(word, group_id=str(group), kind='word')
    return {'word': word}


def _require_text_review(request, analysis_id):
    if not text_review_status(request, analysis_id)["confirmed"]:
        raise HTTPException(409, "请先完成文字审计，再导出报告")


def _review_evidence_path(request, snapshot):
    from ..corpus.store import corpus_path

    reference = _dataset_reference(request, snapshot)
    if not reference:
        raise HTTPException(409, '找不到这份报告的消息库，请重新分析')
    return corpus_path(request.app.state.paths.root / 'napcat', reference['corpusId']).parent / 'evidence.sqlite3'


def _report_expressions(request, snapshot, manifest, layout):
    from ..deliver.analysis import allow_review_expressions
    from ..corpus.report_evidence import report_expressions

    if not allow_review_expressions(snapshot, manifest, layout.get('scope', 'group')):
        return None
    try:
        path = _review_evidence_path(request, snapshot)
        rows = report_expressions(path, snapshot['analysisId'])
    except (HTTPException, OSError, sqlite3.Error):
        return None
    return rows


@router.get("/{analysis_id}/text-review/status")
def text_review_status(request: Request, analysis_id: str):
    from ..corpus.report_evidence import require_projection

    snapshot = _review_load(request, analysis_id)
    evidence_path = _review_evidence_path(request, snapshot)
    try:
        require_projection(evidence_path, analysis_id)
    except (OSError, ValueError, sqlite3.Error) as error:
        raise DiagnosticHTTPError(
            409, '找不到这份报告的文字审计数据，请重新分析', 'request.rejected', 'review', 'read',
            evidence=merge_evidence(error_evidence(error), {'subReason': 'text_review_unavailable'}),
        ) from None
    token = snapshot['_reviewToken']
    saved = plan_store.read(request.app.state.paths.root / 'text-reviews', analysis_id) or {}
    return {"analysisId": analysis_id, "token": token, "confirmed": saved.get("token") == token}


@router.get("/{analysis_id}/members")
def analysis_members(request: Request, analysis_id: str):
    snapshot = _load(request, analysis_id)
    operational = _operational_settings(request, snapshot)
    op_settings = operational["provenance"]["inputSettings"]
    op_filters = op_settings.get("filters", {})
    hide = set(snapshot.get("privacy", {}).get("hide", ()))
    exclude_self = list(op_filters.get("exclude_uins", []))
    exclude_all = list(op_filters.get("exclude_interaction_uins", []))
    drop_bots = bool(op_filters.get("drop_bots", True))

    from ..corpus.members import list_corpus_members
    from ..corpus.snapshot import open_export

    reference = None
    try:
        reference = _dataset_reference(request, snapshot)
    except HTTPException:
        reference = None

    def _from_roster(bot_keys=frozenset()):
        return [
            {
                "pid": row["pid"],
                "address": row.get("address", row["pid"]),
                "name": row.get("name", row["pid"]),
                "aliases": list(row.get("aliases", ())),
                "messages": int(row.get("messages", 0)),
                "isBot": row["pid"] in bot_keys,
                "botReasons": [],
            }
            for row in snapshot["roster"]
        ]

    if "uin" in hide:
        bot_aliases = set()
        if reference:
            try:
                export = open_export(request.app.state.paths.corpora_root, reference)
                identity = _corpus_identity(export)
                corpus_rows = list_corpus_members(
                    export,
                    identity,
                    start_ms=op_settings.get("startMs", 0),
                    end_ms=op_settings.get("endMs", 0),
                )
                bot_raw_keys = {row["pid"] for row in corpus_rows if row["isBot"]}
                if bot_raw_keys:
                    session = AnalysisSession(
                        export,
                        identity,
                        fingerprint(reference),
                        input_settings=op_settings,
                    )
                    aliases = build_alias_map(
                        [
                            {
                                "key": row["pid"],
                                "uin": row["address"],
                                "message_count": row["messages"],
                            }
                            for row in session.roster()
                        ]
                    )
                    bot_aliases = {aliases[k] for k in bot_raw_keys if k in aliases}
            except (OSError, ValueError, sqlite3.Error, HTTPException):
                bot_aliases = set()
        return {
            "analysisId": analysis_id,
            "addressing": snapshot.get("addressing", "alias"),
            "privacyRedacted": True,
            "dropBots": drop_bots,
            "excludeUins": [],
            "excludeInteractionUins": [],
            "redactedExcludedCount": len(set(exclude_self) | set(exclude_all)),
            "members": _from_roster(bot_aliases),
        }

    members = None
    if reference:
        try:
            export = open_export(request.app.state.paths.corpora_root, reference)
            identity = _corpus_identity(export)
            members = list_corpus_members(
                export,
                identity,
                start_ms=op_settings.get("startMs", 0),
                end_ms=op_settings.get("endMs", 0),
                include_keys=(*exclude_self, *exclude_all),
            )
        except (OSError, ValueError, sqlite3.Error, HTTPException):
            members = None

    if members is None:
        members = _from_roster()
        known = {row["pid"] for row in members}
        for key in (*exclude_self, *exclude_all):
            if key and key not in known:
                known.add(key)
                members.append(
                    {
                        "pid": key,
                        "address": key,
                        "name": key,
                        "aliases": [],
                        "messages": 0,
                        "isBot": False,
                        "botReasons": [],
                    }
                )

    if "nickname" in hide:
        roster_names = {row["pid"]: row.get("name", row["pid"]) for row in snapshot["roster"]}
        for row in members:
            row["name"] = roster_names.get(row["pid"], "群友")
            row["aliases"] = []

    return {
        "analysisId": analysis_id,
        "addressing": snapshot.get("addressing", "uin"),
        "privacyRedacted": "nickname" in hide,
        "dropBots": drop_bots,
        "excludeUins": exclude_self,
        "excludeInteractionUins": exclude_all,
        "redactedExcludedCount": 0,
        "members": members,
    }


@router.get("/{analysis_id}/text-review")
def text_review(request: Request, analysis_id: str, offset: int = 0, limit: int = 200,
                domain: str = '', q: str = '', admitted: bool = False, kind: str = '',
                source: str = '', order: str = 'rank'):
    from ..corpus.report_evidence import projection
    snapshot = _review_load(request, analysis_id)
    token = snapshot['_reviewToken']
    saved = plan_store.read(request.app.state.paths.root / "text-reviews", analysis_id) or {}
    settings = snapshot["provenance"]["inputSettings"]
    if snapshot["provenance"].get("inputSettingsRedacted"):
        op_filters = _operational_settings(request, snapshot)["provenance"]["inputSettings"].get("filters", {})
    else:
        op_filters = settings.get("filters", {})
    excluded_member_count = len(
        set(op_filters.get("exclude_uins", [])) | set(op_filters.get("exclude_interaction_uins", []))
    )
    if (offset < 0 or not 1 <= limit <= 1000 or domain not in ('','word','meme') or len(q)>1000
            or kind not in ('', 'expression', 'numeric') or (kind and domain != 'meme')
            or len(source) > 1000 or order not in ('rank', 'count', 'cloud')
            or (order == 'cloud' and domain != 'word') or (order == 'count' and not domain)):
        raise HTTPException(400,'审核分页参数无效')
    evidence_path = _review_evidence_path(request, snapshot)
    try:
        projected = projection(evidence_path, analysis_id, offset=offset, limit=limit, domain=domain, query=q,
                               admitted=admitted, kind=kind, source=source, order=order)
    except (OSError, ValueError, sqlite3.Error) as error:
        raise DiagnosticHTTPError(
            409, '找不到这份报告的文字审计数据，请重新分析', 'request.rejected', 'review', 'read',
            evidence=merge_evidence(error_evidence(error), {'subReason': 'text_review_unavailable'}),
        ) from None
    return {"analysisId": analysis_id, "token": token, "confirmed": saved.get("token") == token,
            "hasParent": bool(snapshot["provenance"].get("parentAnalysisId")),
            **projected,
            "excludedMemberCount": excluded_member_count,
            "excludedWords": settings.get("excludedWords", []),
            "excludedMemes": settings.get("excludedMemes", []),
            "mergedWords": settings.get("mergedWords", {}), "joinedWords": settings.get("joinedWords", []),
            "splitWords": settings.get("splitWords", {}), "mergedMemes": settings.get("mergedMemes", {}),
            "splitMemes": settings.get("splitMemes", {}), "addedMemes": settings.get("addedMemes", [])}


@router.get("/{analysis_id}/text-review/word-changes")
def review_word_changes(request: Request, analysis_id: str):
    from ..corpus.report_evidence import final_word_counts
    from ..view.word_changes import word_changes

    current = _review_load(request, analysis_id)
    parent_id = current['provenance'].get('parentAnalysisId')
    if not parent_id:
        raise HTTPException(404, '这是首份分析，没有上一次结果可供对照')
    try:
        previous = _review_load(request, parent_id)
        reports = [_operational_settings(request, report) for report in (previous, current)]
        paths = [_review_evidence_path(request, report) for report in (previous, current)]
        if paths[0] != paths[1]:
            raise ValueError('消息库不同')
        counts = [final_word_counts(path, ident) for path, ident in zip(paths, (parent_id, analysis_id))]
    except (HTTPException, OSError, ValueError, sqlite3.Error):
        raise HTTPException(409, '上一次报告或本机审核数据不可用，无法对照。当前报告仍可继续审核。') from None
    return word_changes(*reports, *counts)


@router.get("/{analysis_id}/text-review/context")
def text_review_context(request: Request, analysis_id: str, word: str = Query(..., min_length=1, max_length=1000),
                        domain: str = Query("word", pattern="^(word|meme)$"),
                        limit: int = Query(5, ge=1, le=20), offset: int = Query(0, ge=0),
                        stream: bool = Query(False), variant_only: bool = Query(False, alias="variantOnly"),
                        owner: str | None = Query(None, min_length=1, max_length=1000),
                        counted: bool = Query(False)):
    # Complete repeated bodies can exceed a lexical query's limit. Keep the
    # word-domain bound while allowing saved expression representatives.
    if domain == "word" and len(word) > 120:
        raise HTTPException(422, "词语查询不能超过 120 个字符")
    snapshot = _review_load(request, analysis_id)
    if not word.strip():
        raise HTTPException(400, "请选择需要查看的词语")
    if not stream:
        return _text_review_context(request, snapshot, word.strip(), domain=domain, limit=limit, offset=offset,
                                    variant_only=variant_only, owner=owner, counted=counted)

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
                    offset=offset, variant_only=variant_only, owner=owner, counted=counted,
                    progress=lambda value: push(dict(type="progress", **value)), should_stop=cancelled.is_set)
                push({"type": "result", "result": result})
            except ContextCancelled:
                pass
            except Exception as error:
                logging.getLogger(__name__).exception("原文例句查找失败")
                status = error.status_code if isinstance(error, HTTPException) else 500
                push({"type": "error", "message": str(error.detail) if isinstance(error, HTTPException) else "查找原文失败，请重试",
                      "diagnostic": from_request(request, status, error)})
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


def _text_review_context(request, snapshot, word, *, domain, limit, offset, variant_only=False, owner=None, progress=None, should_stop=None, counted=False):
    from ..view.text_review_context import ContextCancelled, context, settings_json
    analysis_id = snapshot['analysisId']
    empty = {"analysisId": analysis_id, "word": word, "domain": domain, "available": False, "totalMatches": 0,
             "matchedMessages": 0, "examples": [], "hasMore": False}
    if "excerpts" in snapshot.get("privacy", {}).get("hide", []):
        return dict(empty, reason="分析阶段已隐藏原文。请使用保留原文的本地分析进行审核。")
    operational = _operational_settings(request, snapshot)
    try:
        reference = operational['provenance'].get('dataset')
        if not reference:
            raise ValueError('分析缺少固定数据集，请重新采集或导入')
        if fingerprint(reference) != snapshot['provenance']['inputFingerprint']:
            raise ValueError('消息库版本引用不匹配')
        evidence_source = request.app.state.text_review_sources.get_corpus(request.app.state.paths.root / 'napcat',
            reference,settings_json(operational['provenance']['inputSettings']),progress=progress,should_stop=should_stop)
    except (OSError, ValueError) as error:
        logging.getLogger(__name__).warning('Text review context source unavailable · %s', error_evidence(error))
        reason = "找不到消息数据集，请重新采集或导入以查看例句" if isinstance(error, OSError) else str(error)
        return dict(empty, reason=reason)
    counted_word = None
    if counted and domain == 'word':
        from ..corpus.report_evidence import review_word_frequency
        from ..declare.items.word import WORD_CLOUD_LATIN_BOUNDARIES_REVISION
        from ..measure.toolkit.words import counted_word_resolver

        store = evidence_source.evidence
        expected = review_word_frequency(store, analysis_id, word) if store else None

        def resolver():
            # The fallback can rebuild or read the shared on-disk analysis cache.
            with request.app.state.review_artifacts_lock:
                session = _corpus_session(request.app.state.paths.root / 'napcat', reference,
                                          operational['provenance']['inputSettings'])
                prep = session.preprocessing
                prep.graph.should_stop = should_stop
                values = operational['params']['word.cloud']
                # The review header omits result payloads. Read the published
                # computation revision when this fallback actually runs.
                revision = _load(request, analysis_id)['results']['word.cloud']['computeRevision']
                allow_latin_fragments = revision < WORD_CLOUD_LATIN_BOUNDARIES_REVISION
                try:
                    if allow_latin_fragments:
                        sources, _ = prep.graph.resolve(('tokens',), values, session._calculation_input())
                        mining = prep.words(sources, {**values, 'analyze.collapse_repeats': False},
                                            allow_latin_fragments=True)
                    else:
                        sources, _ = prep.graph.resolve(('word_freq',), values, session._calculation_input())
                        mining = sources['word_freq']
                except InterruptedError as error:
                    raise ContextCancelled() from error
                return counted_word_resolver(mining.raw, prep._forced_split_words, prep._joined_words,
                                             allow_latin_fragments=allow_latin_fragments)

        counted_word = expected, resolver
    return context(dict(snapshot, params=operational['params']), evidence_source, word,
                   domain=domain, limit=limit, offset=offset, variant_only=variant_only,
                   progress=progress, should_stop=should_stop, owner=owner,
                   counted_word=counted_word)


@router.post("/{analysis_id}/text-review/preview")
def preview_text_review(request: Request, analysis_id: str, body: dict = Body(...)):
    from ..view.text_review_context import preview
    snapshot = _review_load(request, analysis_id)
    keys = {"excludedWords", "mergedWords", "joinedWords", "splitWords"}
    if set(body) - keys - {"token", "text"}:
        raise HTTPException(400, "未知文字预览设置")
    if body.get("token") != snapshot['_reviewToken']:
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
    token = _review_load(request, analysis_id)['_reviewToken']
    if body.get("token") != token:
        raise HTTPException(409, "分析结果已变化，请重新检查文字审计")
    plan_store.write(request.app.state.paths.root / "text-reviews", analysis_id,
                     {"token": token, "confirmedAt": datetime.now(timezone(timedelta(hours=8))).isoformat()})
    return {"analysisId": analysis_id, "confirmed": True}


@router.post("/{analysis_id}/text-review")
async def apply_text_review(request: Request, analysis_id: str, body: dict = Body(...)):
    snapshot = _review_load(request, analysis_id)
    fields = {"excludedWords", "mergedWords", "joinedWords", "splitWords", "excludedMemes", "mergedMemes", "splitMemes", "addedMemes", "filters"}
    if set(body) - {"token", *fields}:
        raise HTTPException(400, "未知文字审计设置")
    if body.get("token") != snapshot['_reviewToken']:
        raise HTTPException(409, "分析结果已变化，请重新检查文字审计")
    # A submission from either domain must preserve rules in the other domain.
    settings = {key: body[key] for key in fields if key in body}
    if "filters" in settings:
        raw_filters = settings["filters"]
        if not isinstance(raw_filters, dict) or set(raw_filters) - {"exclude_uins", "exclude_interaction_uins"}:
            raise HTTPException(400, "成员屏蔽参数无效")
    try:
        normalize_settings(settings)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    if "filters" in settings:
        raw_filters = settings["filters"]
        raw_all = list(dict.fromkeys(raw_filters.get("exclude_interaction_uins", [])))
        all_set = set(raw_all)
        raw_self = [value for value in dict.fromkeys(raw_filters.get("exclude_uins", [])) if value not in all_set]
        if "uin" in snapshot.get("privacy", {}).get("hide", []):
            operational = _operational_settings(request, snapshot)
            op_settings = operational["provenance"]["inputSettings"]
            op_filters = op_settings.get("filters", {})
            reference = _dataset_reference(request, snapshot)
            from ..corpus.snapshot import open_export
            export = open_export(request.app.state.paths.corpora_root, reference)
            original = AnalysisSession(export, _corpus_identity(export), fingerprint(reference), input_settings=op_settings)
            aliases = build_alias_map(
                [
                    {"key": row["pid"], "uin": row["address"], "message_count": row["messages"]}
                    for row in original.roster()
                ]
            )
            visible_to_raw = {alias: pid for pid, alias in aliases.items()}
            resolved_all = list(
                dict.fromkeys([*op_filters.get("exclude_interaction_uins", []), *(visible_to_raw.get(v, v) for v in raw_all)])
            )
            resolved_all_set = set(resolved_all)
            resolved_self = [
                value
                for value in dict.fromkeys([*op_filters.get("exclude_uins", []), *(visible_to_raw.get(v, v) for v in raw_self)])
                if value not in resolved_all_set
            ]
            settings["filters"] = {
                "exclude_uins": resolved_self,
                "exclude_interaction_uins": resolved_all,
            }
        else:
            settings["filters"] = {
                "exclude_uins": raw_self,
                "exclude_interaction_uins": raw_all,
            }
    next_snapshot = await reanalyze(request, analysis_id, {"changes": {}, "inputSettings": settings})
    next_id = next_snapshot["analysisId"]
    plan = _saved_plan(request, analysis_id)
    if plan:
        plan_store.write(request.app.state.paths.plans, next_id, plan)
        versions = request.app.state.db.get_report_versions(analysis_id)
        if versions.get("plan"):
            request.app.state.db.save_plan_versions(next_id, versions["plan"])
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
