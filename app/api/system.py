"""Local application settings, templates and exports."""
from __future__ import annotations
import os
import sqlite3
import stat
from pathlib import Path
from typing import Any, Dict
from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import FileResponse, Response
from .. import __version__
from ..infra import lifecycle, updates
from ..infra import log as log_module
from ..infra import paths as paths_module
from ..infra.db import STORAGE_RECORDS
from ..infra.storage import (CLEANUP_TARGETS, STORAGE_LABELS, cleanup_storage, data_storage,
                             remove_napcat_runtime, storage_files, storage_path)
from ..napcat.client import ConnectionError as NapCatConnectionError
from ..napcat.locking import Lease
from ..napcat.runtime import AUTO_PREPARE_SETTING
from ..deliver import exports as exports_module
from ..deliver.export_limits import DEFAULT_LIMITS, LIMITS_KEY, export_limits, validate_limits
from ..deliver import html as templates_module
from ..declare.params import PARAMS
from ..declare.registry import ITEMS_BY_ID, DOMAIN_NAMES

router = APIRouter(prefix="/api")


@router.get("/templates/shared-assets/{asset_path:path}")
def shared_template_asset(asset_path: str):
    templates = templates_module
    from ..deliver.shared_assets import shared_asset_path

    try:
        path = shared_asset_path(templates.template_root(), asset_path)
        if not path.is_file() or path.suffix.lower() not in {'.webp', '.png', '.jpg', '.gif', '.svg', '.woff2'}:
            raise templates.TemplateError('unknown shared asset')
    except templates.TemplateError:
        raise HTTPException(404, '共享资源不存在') from None
    return FileResponse(path, media_type=templates.asset_media_type(path),
                        headers={"Cache-Control": "no-cache"})


@router.get("/templates/{template_id}/assets/{asset_path:path}")
async def theme_asset(request: Request, template_id: str, asset_path: str):
    """Serve declared local theme assets without bloating every editor preview."""
    try:
        base = templates_module.template_dir(template_id)
        manifest = templates_module.read_manifest(base)
        declared = {r["path"] for r in manifest.get("assets", [])}
        if asset_path not in declared:
            raise HTTPException(404, "主题未声明此资源")
        path = templates_module._safe_member(base, asset_path, "assets")
        if not path.is_file():
            raise HTTPException(404, "主题资源不存在")
    except templates_module.TemplateError as exc:
        raise HTTPException(404, str(exc)) from exc
    return _theme_file(request, path)


def _theme_file(request, path, *, media_type=None):
    try:
        stat = path.stat()
    except OSError as error:
        raise HTTPException(404, "主题文件不存在") from error
    media_type = media_type or templates_module.asset_media_type(path)
    response = FileResponse(path, stat_result=stat, media_type=media_type, headers={"Cache-Control": "no-cache"})
    etag = response.headers["ETag"]
    validators = request.headers.get("If-None-Match", "").split(",")
    if any(tag.strip().removeprefix("W/") in ("*", etag) for tag in validators):
        return Response(status_code=304, headers={"Cache-Control": "no-cache", "ETag": etag})
    return response

RESERVED_PREFIXES = frozenset({"api", "docs", "redoc", "openapi.json"})
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "[::1]", "::1", "testserver"})
def _paths(request): return request.app.state.paths
def _database(request): return request.app.state.db
def _bad(message, status=400): return HTTPException(status, message)


def _host_of(value: str) -> str:
    """把 Host / Origin 里的主机名抠出来（去掉端口与协议）。"""

    text = (value or "").strip().lower()
    if "://" in text:
        text = text.split("://", 1)[1]
    for sep in ("/", "?"):
        if sep in text:
            text = text.split(sep, 1)[0]
    if "@" in text:
        text = text.rsplit("@", 1)[1]
    if text.startswith("[") and "]" in text:
        return text[: text.index("]") + 1]
    if ":" in text:
        text = text.split(":", 1)[0]
    return text


async def require_local_api(request: Request) -> None:
    _require_local_origin(request)


def _require_local_origin(request: Request) -> None:
    """挡住跨站请求打本地有副作用的接口。

    服务只绑 127.0.0.1，但**浏览器里的任意网页都能对着 localhost 发请求** ——
    一个「能关掉别人程序」的接口不该给它们留口子。两条判据：

    1. 有 `Origin` 头（浏览器发的跨站请求一定带）时，它的主机必须是本机；
       命令行工具（curl / 测试客户端）不带 Origin，放行。
    2. `Host` 头必须是本机 —— 挡 DNS rebinding（把 evil.com 解析到 127.0.0.1，
       这时 Host 头是 evil.com）。
    """

    origin = request.headers.get("origin") or ""
    if origin and _host_of(origin) not in _LOCAL_HOSTS:
        raise _bad("只接受本机页面的请求", 403)
    host = _host_of(request.headers.get("host") or "")
    if host and host not in _LOCAL_HOSTS:
        raise _bad("只接受本机页面的请求", 403)


async def _json_body(request: Request) -> Dict[str, Any]:
    """读 JSON 请求体，非法一律 400（而不是让解析异常冒成 500）。"""

    try:
        body = await request.json()
    except Exception as exc:  # noqa: BLE001 - 任何解析失败都算客户端错误
        raise _bad("请求体必须是合法的 JSON") from exc
    if not isinstance(body, dict):
        raise _bad("请求体必须是一个 JSON 对象")
    return body


@router.post("/export/reveal")
async def reveal_export(request: Request) -> Dict[str, Any]:
    """在文件管理器里选中刚导出的文件。

    **只接受 data/exports/ 之内的路径**：这个接口会拿前端给的字符串去起
    explorer 子进程，不做包含性检查的话它就是个「打开任意路径」的开关。
    """

    body = await _json_body(request)
    raw = str(body.get("path") or "").strip()
    if not raw:
        raise _bad("缺 path")
    root = _paths(request).exports
    try:
        target = Path(raw).resolve()
        base = root.resolve()
    except OSError as exc:
        raise _bad("路径不合法：%s" % exc) from exc
    if target != base and base not in target.parents:
        raise _bad("只能定位 data/exports 下的文件", 403)
    if not exports_module.reveal_in_explorer(target):
        raise _bad("文件不在了，或者系统文件管理器打不开", 404)
    return {"ok": True, "path": str(target)}


@router.post("/shutdown")
async def shutdown(request: Request) -> Dict[str, Any]:
    """请桌面壳退出。

    页面上那个「退出程序」按钮打的就是它。它只置一个进程内的 Event，**不直接
    kill 自己**：桌面壳的等待循环（launcher._wait_for_exit）在下一个 0.5 秒
    的 poll 里看到它，才会 orderly 地 `server.should_exit = True` 并 join
    uvicorn 线程。这样正在跑的分析有机会被 SSE 通知、SQLite 有机会收尾，
    不会留下半个文件。

    安全性：只允许**本机**来源（127.0.0.1 / localhost / ::1）。服务本来就只绑
    127.0.0.1，但浏览器里的任意网页都可能对着 localhost 发 POST —— 一个
    「能关掉别人程序」的接口不该给跨站请求留口子。Origin / Host 头校验失败
    一律 403，并且不置位。
    """

    _require_local_origin(request)
    lifecycle.request_shutdown()
    log_module.get("api").info("收到退出请求（来自 %s），桌面壳将在下一次轮询时退出", request.client)
    return {"ok": True}


@router.get("/sample/report")
def sample_report(download: bool = False):
    from ..deliver.sample import sample_document
    from ..deliver.site import site_archive

    try:
        document = sample_document()
    except (OSError, ValueError, templates_module.TemplateError) as error:
        raise HTTPException(503, "示例报告资源不可用，请检查应用包是否完整") from error
    if download:
        archive, _ = site_archive(document)
        return Response(archive, media_type="application/zip", headers={
            "Content-Disposition": 'attachment; filename="GroupRecap-sample.zip"',
        })
    return Response(document, media_type="text/html")


@router.get("/templates")
def list_templates(request: Request) -> Dict[str, Any]:
    """可用的报告模板（前端「选模板」下拉用）。

    读不出 manifest 的模板目录会被跳过 —— 一个坏模板不该让整个列表 500，也不该
    出现在下拉里让用户点进去看白屏。
    """

    rows = templates_module.list_templates()
    default = rows[0]["id"] if rows else ""
    return {"templates": rows, "default": default}


@router.get("/templates/{template_id}")
def template_detail(template_id: str) -> Dict[str, Any]:
    """单个主题的素材库（编辑器左栏用）。

    与 GET /api/templates 的区别：列表那边只给下拉框要的十几个字段，这边多给
    catalog —— 这个主题声明了哪些模块、哪些背景、哪些模块组、哪些过渡名。
    编辑器拿它画「能拖什么」，不自己发明这套集合。
    """

    try:
        row = templates_module.template_detail(template_id)
    except templates_module.TemplateError as exc:
        raise _bad(str(exc), 404) from exc
    return {"template": row}


@router.get("/templates/{template_id}/preview")
def theme_preview(request: Request, template_id: str):

    try:
        base = templates_module.template_dir(template_id)
    except templates_module.TemplateError as exc:
        raise HTTPException(404, str(exc)) from exc
    path = templates_module.template_preview(base)
    if path is None:
        raise HTTPException(404, "此模板没有预览图")
    return _theme_file(request, path, media_type="image/webp")


@router.get("/health")
def health(request: Request):
    paths = _paths(request)
    return {"ok": True, "version": __version__, "data_root": str(paths.root), "portable": paths.portable,
            "analyses": len(list(paths.analyses.glob("*.json"))), "analyses_dir": str(paths.analyses)}

@router.get("/params")
def get_param_schema(request: Request):
    specs = [spec for spec in PARAMS.values() if not spec.derived]
    saved = _database(request).get_setting("param_defaults", {})
    groups = []
    for name in dict.fromkeys(spec.group or spec.key.partition(".")[0] for spec in specs):
        groups.append({"key": name, "label": name, "hint": "", "params": [spec.as_dict() for spec in specs if (spec.group or spec.key.partition(".")[0]) == name]})
    return {"groups": groups, "saved": saved, "defaults": {spec.key: spec.as_dict()["default"] for spec in specs},
            "values": {spec.key: saved.get(spec.key, spec.as_dict()["default"]) for spec in specs},
            "total": len(specs)}


@router.get('/settings/version')
def get_version():
    return {
        'version': __version__,
        'releasesPage': updates.RELEASES_PAGE,
        'templates': [
            {'id': row['id'], 'name': row['name'], 'version': row['version']}
            for row in templates_module.list_templates()
        ],
    }


@router.get('/settings/update-status')
def get_update_status(request: Request):
    return request.app.state.update_status.snapshot(templates_module.list_templates)


@router.get('/settings/desktop-update')
def desktop_update_status(request: Request):
    installer = request.app.state.desktop_update
    return installer.view() if installer else {'phase': 'idle', 'available': False}


@router.post('/settings/desktop-update/download')
def download_desktop_update(request: Request):
    _require_local_origin(request)
    installer = request.app.state.desktop_update
    if not installer:
        raise _bad('请从发布页手动下载安装', 409)
    try:
        return installer.prepare()
    except (ValueError, OSError) as error:
        raise _bad(str(error), 409) from error


@router.post('/settings/desktop-update/install')
def install_desktop_update(request: Request):
    _require_local_origin(request)
    state = request.app.state
    installer = state.desktop_update
    if not installer:
        raise _bad('请从发布页手动下载安装', 409)

    def busy():
        with state.ai_copy_jobs.lock:
            return bool(state.ai_copy_jobs.active or state.napcat_tasks.active
                        or state.analysis_supervisor.active_jobs()
                        or any(not job.done for job in state.media_jobs.all())
                        or any(row['status'] in ('queued', 'running', 'cancelling') for row in state.export_jobs.list()))

    try:
        return installer.install(busy)
    except (ValueError, OSError) as error:
        raise _bad(str(error), 409) from error


@router.post('/settings/check-update')
def check_update(request: Request):
    _require_local_origin(request)
    try:
        request.app.state.update_status.refresh()
        return get_update_status(request)
    except updates.UpdateCheckError as error:
        from .diagnostics import DiagnosticHTTPError
        from ..infra.diagnostics import error_evidence
        raise DiagnosticHTTPError(
            502, str(error), 'operation.failed', 'update', 'fetch',
            evidence=error_evidence(error),
        ) from None


@router.get('/settings/storage')
def get_storage(request: Request):
    _require_local_origin(request)
    try:
        return data_storage(_paths(request).root)
    except OSError as error:
        from .diagnostics import DiagnosticHTTPError
        from ..infra.diagnostics import error_evidence, merge_evidence
        raise DiagnosticHTTPError(
            500, '无法读取本机数据大小，请检查数据目录后重试', 'operation.failed',
            'storage', 'read',
            evidence=merge_evidence(error_evidence(error), {'subReason': 'storage_inspect_failed'}),
        ) from None


@router.post('/settings/storage/cleanup')
def clean_storage(request: Request, body: dict = Body(...)):
    _require_local_origin(request)
    keys = body.get('keys')
    if (not isinstance(keys, list) or not keys or len(keys) > len(CLEANUP_TARGETS)
            or any(not isinstance(key, str) or key not in CLEANUP_TARGETS for key in keys)
            or len(keys) != len(set(keys))):
        raise _bad('请选择有效的清理项目')
    if body.get('confirmed') is not True:
        raise _bad('请先确认清理范围')
    state = request.app.state
    # Serialize cleanup requests and guard against a new media job starting
    # between checking its registry and deleting cached files.
    with state.analysis_input_lock:
        return cleanup_storage(_paths(request).root, keys,
                               media_busy=lambda: any(not job.done for job in state.media_jobs.all()))


@router.get('/settings/storage/files')
def list_storage_files(request: Request, category: str, after: str = '', limit: int = 50):
    _require_local_origin(request)
    if category not in STORAGE_LABELS or not 1 <= limit <= 100:
        raise _bad('存储类别或页大小无效')
    try:
        return storage_files(_paths(request).root, category, after, limit)
    except OSError as error:
        from .diagnostics import DiagnosticHTTPError
        from ..infra.diagnostics import error_evidence, merge_evidence
        raise DiagnosticHTTPError(
            500, '无法读取目录明细，请检查文件权限后重试', 'operation.failed',
            'storage', 'read',
            evidence=merge_evidence(error_evidence(error), {'subReason': 'storage_inspect_failed'}),
        ) from None


@router.post('/settings/storage/reveal')
def reveal_storage(request: Request, body: dict = Body(...)):
    _require_local_origin(request)
    root = _paths(request).root
    try:
        relative = body.get('path')
        if relative == '':
            if not exports_module.open_in_file_manager(root):
                raise OSError('file manager unavailable')
        else:
            path, info = storage_path(root, relative)
            if stat.S_ISDIR(info.st_mode):
                if not exports_module.open_in_file_manager(path):
                    raise OSError('file manager unavailable')
            elif not exports_module.reveal_in_explorer(path):
                raise OSError('file manager unavailable')
    except ValueError as error:
        raise _bad(str(error)) from error
    except (AttributeError, OSError) as error:
        raise _bad('系统文件管理器无法定位此路径，可以复制路径手动打开', 409) from error
    return {'ok': True}


@router.post('/settings/storage/delete-export')
def delete_storage_export(request: Request, body: dict = Body(...)):
    _require_local_origin(request)
    relative = body.get('path')
    if body.get('confirmed') is not True or not isinstance(relative, str) or not relative.startswith('exports/'):
        raise _bad('请选择并确认要删除的导出文件')
    state = request.app.state
    with state.analysis_input_lock:
        if any(row['status'] in ('queued', 'running', 'cancelling') for row in state.export_jobs.list()):
            raise _bad('请先等待正在进行的导出结束', 409)
        try:
            path, info = storage_path(state.paths.root, relative, missing_ok=True)
            if info is not None and not stat.S_ISREG(info.st_mode):
                raise ValueError('请选择单个导出文件')
            export_ids = {row['exportId'] for row in state.db.list_analysis_exports()
                          if Path(row['path']) == path}
            path.unlink(missing_ok=True)
            if export_ids:
                state.db.delete_export_records(export_ids)
                state.export_jobs.forget_exports(export_ids)
            return {'reclaimedBytes': info.st_size if info else 0}
        except ValueError as error:
            raise _bad(str(error)) from error
        except (OSError, sqlite3.Error) as error:
            raise _bad('导出清理未完成，请关闭占用文件的程序后重试', 409) from error


@router.get('/settings/storage/database')
def storage_database(request: Request):
    _require_local_origin(request)
    return _database(request).storage_usage()


@router.post('/settings/storage/database')
def maintain_storage_database(request: Request, body: dict = Body(...)):
    _require_local_origin(request)
    action = body.get('action')
    if body.get('confirmed') is not True or action not in (*STORAGE_RECORDS, 'compact'):
        raise _bad('请选择并确认数据库维护操作')
    state = request.app.state
    with state.analysis_input_lock, state.ai_copy_jobs.lock:
        if state.ai_copy_jobs.active:
            raise _bad('请先完成或暂停正在运行的 AI 文案任务', 409)
        try:
            removed = state.db.maintain_storage(action)
            return {'removedRecords': removed, **state.db.storage_usage()}
        except sqlite3.Error as error:
            raise _bad('数据库维护未完成，请等任务结束并确认磁盘有足够临时空间后重试', 409) from error


@router.post('/settings/storage/remove-napcat')
def remove_storage_napcat(request: Request, body: dict = Body(...)):
    _require_local_origin(request)
    if body.get('confirmed') is not True:
        raise _bad('请先确认移除 NapCat 运行环境')
    state = request.app.state
    runtime, tasks = state.napcat, state.napcat_tasks
    with state.analysis_input_lock, tasks.lock, runtime.lock:
        try:
            storage_path(state.paths.root, 'napcat')
        except FileNotFoundError:
            state.db.set_setting(AUTO_PREPARE_SETTING, False)
            return {'ok': True}
        except (ValueError, OSError) as error:
            raise _bad('NapCat 目录不可用', 409) from error
        lease = Lease(runtime.lease.path)
        if (tasks.active or (tasks.thread and tasks.thread.is_alive())
                or any(not job.done for job in state.media_jobs.all()) or not lease.acquire()):
            raise _bad('请先停止 QQ 连接及正在进行的聊天获取或素材任务', 409)
        try:
            try:
                runtime.client.status()
            except (ValueError, NapCatConnectionError):
                state.db.set_setting(AUTO_PREPARE_SETTING, False)
                remove_napcat_runtime(state.paths.root)
                runtime.error = ''
            else:
                raise _bad('请先停止 QQ 连接', 409)
        except (ValueError, OSError, sqlite3.Error) as error:
            raise _bad('运行环境清理未完成，请关闭占用文件的程序后重试', 409) from error
        finally:
            lease.release()
    return {'ok': True}


@router.get('/settings/export-limits')
def get_export_limits(request: Request):
    return {"limits": export_limits(_database(request)), "defaults": DEFAULT_LIMITS}


@router.put('/settings/export-limits')
def put_export_limits(request: Request, body: Dict[str, Any] = Body(...)):
    _require_local_origin(request)
    try:
        limits = validate_limits(body)
    except ValueError as error:
        raise _bad(str(error)) from None
    _database(request).set_setting(LIMITS_KEY, limits)
    return get_export_limits(request)


@router.get('/settings/analysis-execution')
def get_analysis_execution(request: Request):
    from ..infra.analysis_execution import SETTING_KEY, memory_limit_bytes, normalize_execution
    value = normalize_execution(_database(request).get_setting(SETTING_KEY))
    return dict(**value, memoryLimitBytes=memory_limit_bytes(value))


@router.put('/settings/analysis-execution')
async def save_analysis_execution(request: Request):
    from ..infra.analysis_execution import SETTING_KEY, memory_limit_bytes, normalize_execution
    try:
        value = normalize_execution(await _json_body(request))
    except ValueError as error:
        raise _bad(str(error)) from None
    _database(request).set_setting(SETTING_KEY,value)
    return dict(**value,memoryLimitBytes=memory_limit_bytes(value))

@router.post("/params/defaults")
async def save_param_defaults(request: Request):
    body = await _json_body(request)
    values = {} if body.get("clear") else body.get("values")
    if not isinstance(values, dict):
        raise _bad("values 必须是对象")
    try:
        checked = {}
        for key, value in values.items():
            if key not in PARAMS:
                raise ValueError("未知参数：" + key)
            checked[key] = PARAMS[key].validate(value)
    except ValueError as error:
        raise _bad(str(error)) from None
    _database(request).set_setting("param_defaults", checked)
    return {"values": checked}

@router.get("/blocks")
def directory():
    return {"domains": [{"key": key, "name": name, "trial": False,
                        "count": sum(item.domain == key for item in ITEMS_BY_ID.values())} for key, name in DOMAIN_NAMES.items()],
            "items": [{"key": item.id, "domain": item.domain, "domainName": DOMAIN_NAMES[item.domain],
            "name": item.name, "prim": item.outputs["main"].prim, "desc": item.desc, "tier": item.grade,
            "scope": item.outputs["main"].subject, "order": i, "outputs": {key: {"subject": out.subject, "prim": out.prim,
            "schemaRevision": out.schemaRevision} for key, out in item.outputs.items()}}
            for i, item in enumerate(ITEMS_BY_ID.values())]}

def _copy_context(request, body):
    from ..deliver.ai import copy_tasks
    from .analysis import _scene
    if not isinstance(body.get("plan"), dict) or body.get("scope", "group") not in ("group", "person"):
        raise _bad("需要当前版面和有效的报告视角")
    member = body.get("member")
    if member is not None and not isinstance(member, str):
        raise _bad("成员编号必须是字符串")
    snapshot, manifest, layout = _scene(request, str(body.get("report_id") or ""),
        body.get("template"), body["plan"], scope=body.get("scope", "group"), member=member)
    try:
        if type(body.get('content_mode', False)) is not bool:
            raise ValueError('内容模式无效')
        tasks = copy_tasks(snapshot, manifest, layout, member=member, content=body.get("content_mode", False))
        if body.get('content_mode'):
            from ..deliver import ai_images
            resources, _ = ai_images.plan(request.app.state.paths, snapshot, [tasks], {**body, 'image_limit': 0}, request.app.state.db)
            ai_images.hydrate(tasks, resources, request.app.state.db)
        return tasks
    except ValueError as error:
        raise _bad(str(error)) from None


@router.post("/ai/slots")
def ai_slots(request: Request, body: dict):
    """Preview all slot requirements and the exact, bounded facts to be transmitted."""
    from ..deliver.ai import BATCH_SIZE
    tasks = _copy_context(request, body)
    return {"tasks": tasks, "batchSize": BATCH_SIZE}


def _ai_settings_connection(request: Request, body: dict, *, model=""):
    from ..deliver.ai import validate_config
    key = request.headers.get("X-API-Key", "").strip()
    if not key:
        raise _bad("请先填写 API Key")
    base_url = body.get("base_url", "")
    try:
        validate_config(base_url, model)
    except ValueError as error:
        raise _bad(str(error)) from None
    return key, base_url


@router.post("/ai/models")
def ai_models(request: Request, body: dict):
    from ..deliver.ai import list_model_ids
    key, base_url = _ai_settings_connection(request, body)
    try:
        return {"models": list_model_ids(api_key=key, base_url=base_url)}
    except ValueError as error:
        raise _ai_provider_failure(error, 'models') from None


@router.post("/ai/test-connection")
def ai_test_connection(request: Request, body: dict):
    from ..deliver.ai import check_connection
    model = body.get("model", "")
    key, base_url = _ai_settings_connection(request, body, model=model)
    try:
        check_connection(api_key=key, base_url=base_url, model=model)
    except ValueError as error:
        raise _ai_provider_failure(error, 'connection') from None
    return {"ok": True}


@router.post("/ai/modules")
def ai_modules(request: Request, body: dict):
    """Blocking provider work runs in FastAPI's thread pool, never its event loop."""
    from ..deliver.ai import copy_transport, validate_config, generation_tasks, BATCH_SIZE
    key = request.headers.get("X-API-Key", "").strip()
    if not key:
        raise _bad("请先在设置里填写 API Key")
    ids = body.get("tasks")
    if not isinstance(ids, list) or not 1 <= len(ids) <= BATCH_SIZE or any(not isinstance(i, str) for i in ids) or len(set(ids)) != len(ids):
        raise _bad("请指定本批要生成的文案槽位")
    try:
        validate_config(body.get("base_url", ""), body.get("model", ""))
        copy_transport(body)
        if 'run_id' in body:
            from uuid import UUID
            if not isinstance(body['run_id'], str) or len(body['run_id']) != 36:
                raise ValueError("文案任务标识无效")
            body['run_id'] = str(UUID(body['run_id']))
    except ValueError as error:
        raise _bad(str(error)) from None
    available = {task["id"]: task for task in _copy_context(request, body)}
    if set(ids) - set(available):
        raise _bad("部分模块已变化，请重新读取文案槽位")
    try:
        tasks = generation_tasks(list(available.values()), ids, body.get('covered_tasks', []))
    except ValueError as error:
        raise _bad(str(error)) from None
    from ..deliver import ai_cost as cost
    from ..deliver.ai_run import execute
    try:
        cost.resolved_options(_database(request), body.get('cost_options'))
    except ValueError as error:
        raise _bad(str(error)) from None
    try:
        return execute(_database(request), tasks, body, key)
    except ValueError as error:
        raise _ai_provider_failure(error, 'copy') from None


def _ai_provider_failure(error, kind):
    from .diagnostics import DiagnosticHTTPError
    from ..infra.diagnostics import error_evidence, merge_evidence
    return DiagnosticHTTPError(502, str(error), 'ai.request.failed', 'ai', 'fetch', recovery='retained',
        evidence=merge_evidence(
            error_evidence(error),
            {'requestKind': kind, 'providerHttpStatus': getattr(error, 'provider_status', None)},
        ))
