# -*- coding: utf-8 -*-
"""FastAPI 应用装配：只做 wiring，不写业务。

启动顺序：解析数据目录 -> 建目录 -> 初始化 SQLite -> 挂路由 -> 挂静态资源。
前端构建产物在 web/dist/，离线报告由模板交付层生成。

**每个 app 一份数据目录与数据库**。二者既写进 app.state（请求期按 app 取，
互不干扰），也写回模块级单例（供命令行入口使用）。
同一个进程里建多个 app 不会互相踩：同进程多实例只发生在测试与「一键对比
两份数据目录」的场景，这里显式支持它。
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import Response
from starlette.staticfiles import NotModifiedResponse
from starlette.types import Scope

from . import __version__
from .api.system import RESERVED_PREFIXES, require_local_api, router as api_router
from .api.analysis import export_router, router as analysis_router
from .api.plans import router as plans_router
from .api.ai_cost import router as ai_cost_router
from .api.ai_batch import router as ai_batch_router
from .api.ai_jobs import router as ai_jobs_router
from .api.ai_manual import router as ai_manual_router
from .deliver.ai_jobs import Jobs as AiCopyJobs
from .api.media import router as media_router
from .api.napcat import router as napcat_router
from .api.providers import router as providers_router
from .api.diagnostics import DiagnosticHTTPError, from_request, router as diagnostics_router
from .api.wechat import Workspace as WeChatWorkspace, router as wechat_router
from .napcat.runtime import AUTO_PREPARE_SETTING, Runtime, error_message as napcat_error_message
from .napcat.history import Tasks
from contextlib import asynccontextmanager, suppress
from starlette.concurrency import run_in_threadpool
from .infra import db as db_module
from .infra import log as log_module
from .infra.mime import media_type_for_path
from .infra import paths as paths_module
from .infra.jobs import JobRegistry
from .infra.updates import UpdateStatus
from .infra.desktop_update import DesktopUpdate
from .infra.diagnostics import error_evidence, format_summary, merge_evidence, operation_id, record
from .deliver.export_jobs import ExportJobs
from .infra.analysis_worker import AnalysisSupervisor
from .infra.input_lock import InputLock
from .view.text_review_context import ReviewSourceCache


def create_app(data_dir: Optional[str] = None, *, auto_check_updates: bool = False, update_home=None,
               restart_args=(), trial_event=None) -> FastAPI:
    """构造应用。测试里可以传 data_dir 把数据写进临时目录。"""

    #: 显式传了就用它；没传就沿用进程级单例 —— main.py 的 --data-dir 已经在启动时
    #: 落到那里了，这里再调一次 init() 会把命令行指定的目录悄悄覆盖回「程序目录/data」。
    data_paths = paths_module.init(override=data_dir) if data_dir else paths_module.get()
    data_paths.ensure()
    log_module.setup(data_paths.logs)
    database = db_module.init(data_paths.db)
    database.initialize()
    update_status = UpdateStatus(database)
    desktop_update = DesktopUpdate(update_home, data_paths, update_status, restart_args=restart_args) if update_home else None

    runtime = Runtime(data_paths)
    history_tasks = Tasks(runtime, recover=trial_event is None)
    ai_copy_jobs = AiCopyJobs(database, data_paths)
    export_jobs = ExportJobs(data_paths.root)
    trial_ready = threading.Event()

    async def finish_startup():
        if trial_event is not None:
            await run_in_threadpool(history_tasks.recover)
            await run_in_threadpool(app.state.analysis_supervisor.recover)
        bundled = paths_module.program_dir() / 'napcat-runtime'
        if (runtime.mode() == 'managed' and database.get_setting(AUTO_PREPARE_SETTING, True)
                and not runtime.configured() and bundled.is_dir()):
            try:
                await run_in_threadpool(runtime.prepare, bundled)
            except (OSError, ValueError) as error:
                logging.getLogger(__name__).exception('Bundled NapCat preparation failed')
                runtime.error = napcat_error_message(error)
                record(data_paths.root, 'acquire.source.unavailable', 'acquire', 'prepare', provider='napcat',
                       evidence=merge_evidence(error_evidence(error),
                                               {'subReason': 'runtime_prepare_failed', 'failureStage': 'runtime_start'}))
        # Preparing bundled files must not launch QQ. Only /api/napcat/start
        # starts the managed runtime after the user clicks Start connection.
        if auto_check_updates:
            update_status.schedule()

    @asynccontextmanager
    async def lifespan(app):
        startup = None
        if trial_event is None:
            await finish_startup()
        else:
            async def finish_trial():
                while not trial_event.is_set():
                    await asyncio.sleep(.1)
                try:
                    await finish_startup()
                except Exception as error:
                    record(data_paths.root, 'operation.failed', 'update', 'recovery',
                           evidence=merge_evidence(error_evidence(error),
                                                   {'subReason': 'update_recovery_failed', 'failureStage': 'update_rollback'}))
                    logging.getLogger(__name__).exception('Post-update task recovery failed')
                finally:
                    trial_ready.set()
            startup = asyncio.create_task(finish_trial())
        try:
            yield
        finally:
            if startup is not None:
                startup.cancel()
                with suppress(asyncio.CancelledError):
                    await startup
            operation = operation_id()
            actions = (('update', update_status.close, (), None, 'desktop_shutdown'),
                       ('export', export_jobs.close, (), None, 'export_save'),
                       ('analysis', app.state.analysis_supervisor.close, (), None, 'worker_cleanup'),
                       ('ai', ai_copy_jobs.close, (), None, 'ai_request'),
                       ('acquire', history_tasks.close, (), 'napcat', 'bridge_request'),
                       ('acquire', runtime.close, (), 'napcat', 'runtime_start'),
                       ('archive', app.state.wechat.close, (data_paths,), 'wechat', 'cleanup'))
            for component, close, args, provider, failure_stage in actions:
                try:
                    await run_in_threadpool(close, *args)
                except Exception as error:
                    value = record(data_paths.root, 'desktop.cleanup.failed', component, 'cleanup',
                        recovery='cleanup_pending', provider=provider, operation=operation,
                        evidence=merge_evidence(error_evidence(error),
                                                {'subReason': 'shutdown_step_failed', 'failureStage': failure_stage}))
                    logging.getLogger(__name__).exception('Shutdown step failed · %s', format_summary(value))

    app = FastAPI(title="GroupRecap", version=__version__, docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan,
                  dependencies=[Depends(require_local_api)])
    #: 本 app 自己的数据目录与数据库；接口层优先用它（见 api/system.py 的 _paths）
    app.state.paths = data_paths
    app.state.db = database
    app.state.update_status = update_status
    app.state.desktop_update = desktop_update
    app.state.ai_copy_jobs = ai_copy_jobs
    app.state.export_jobs = export_jobs
    app.state.analysis_jobs = JobRegistry()
    app.state.analysis_input_lock = InputLock(data_paths.root/'jobs/inputs.lock')
    app.state.review_artifacts_lock = InputLock(data_paths.root/'jobs/review-artifacts.lock')
    app.state.analysis_supervisor = AnalysisSupervisor(data_paths, database, app.state.analysis_jobs,
                                                        app.state.analysis_input_lock, recover=trial_event is None)
    app.state.media_jobs = JobRegistry()
    app.state.napcat = runtime
    app.state.napcat_tasks = history_tasks
    app.state.wechat = WeChatWorkspace()
    app.state.text_review_sources = ReviewSourceCache()

    if desktop_update or trial_event:
        @app.middleware('http')
        async def desktop_update_gate(request, call_next):
            writes = request.method in ('POST', 'PUT', 'PATCH', 'DELETE')
            if trial_event is not None and request.url.path != '/api/health':
                if not trial_event.is_set() or (writes and not trial_ready.is_set()):
                    return JSONResponse({'detail': '正在验证新版本', 'operationState': 'waiting'}, status_code=503)
            if (not desktop_update or not writes
                    or request.url.path == '/api/settings/desktop-update/install'):
                return await call_next(request)
            with desktop_update.lock:
                if desktop_update.result['phase'] == 'installing':
                    return JSONResponse({'detail': '正在安装更新', 'operationState': 'waiting'}, status_code=503)
                desktop_update.pending_requests += 1
            try:
                return await call_next(request)
            finally:
                with desktop_update.lock:
                    desktop_update.pending_requests -= 1

    #: 报告体与分析项都是几 MB 的 JSON，个人切片（2000 人）也有几百 KB。
    #: 本机回环也吃这一趟：序列化后压缩比常在 10 倍以上，而解压是浏览器的事。
    #: 阈值 1 KB —— 健康检查那种几十字节的响应压完反而更大，必须原样回。
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    #: 桌面版只服务本机，但开发时前端在 5173 端口，需要放行
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    _install_error_handlers(app)
    app.include_router(api_router)
    app.include_router(analysis_router)
    app.include_router(export_router)
    app.include_router(plans_router)
    app.include_router(ai_cost_router)
    app.include_router(ai_batch_router)
    app.include_router(ai_jobs_router)
    app.include_router(ai_manual_router)
    app.include_router(media_router)
    app.include_router(napcat_router)
    app.include_router(providers_router)
    app.include_router(diagnostics_router)
    app.include_router(wechat_router)

    dist = _web_dist()
    if dist is not None:
        assets = dist / "assets"
        if assets.is_dir():
            app.mount("/assets", _StaticAssets(directory=str(assets)), name="assets")

        @app.get("/", include_in_schema=False)
        async def index() -> FileResponse:
            return _index_response(dist)

        @app.get("/favicon.ico", include_in_schema=False)
        async def favicon() -> JSONResponse:
            return JSONResponse({"ok": False}, status_code=404)

        @app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
        async def spa(path: str, request: Request):  # noqa: ANN202 - FastAPI 路由
            """其余路径全交给前端路由（hash 模式下其实很少命中）。

            /api 下的路径必须在这里被挡住并给 404：否则拼错的接口地址会拿到
            200 + index.html，前端读出来是一段 HTML 而不是 JSON 错误。
            """

            head = path.split("/", 1)[0]
            if head in RESERVED_PREFIXES:
                return JSONResponse(
                    {"ok": False, "message": "没有这个接口",
                     "diagnostic": await run_in_threadpool(from_request, request, 404)}, status_code=404
                )
            candidate = dist / path
            try:
                resolved = candidate.resolve()
                inside = resolved == dist.resolve() or dist.resolve() in resolved.parents
            except OSError:  # pragma: no cover - 极端文件系统错误
                inside = False
            if candidate.is_file() and inside:
                return FileResponse(
                    str(candidate),
                    media_type=media_type_for_path(candidate),
                    headers={"Cache-Control": "no-cache"},
                )
            return _index_response(dist)

    return app


def _install_error_handlers(app: FastAPI) -> None:
    """把所有错误统一成前端读得懂的形状。

    FastAPI 默认返回 {"detail": "..."}，而前端 readError 只认 error 与 message，
    会退化成把整个 JSON 当错误文案显示。这里补上 message，同时保留 detail
    不破坏既有调用方与测试。
    """

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail
        if isinstance(detail, (dict, list)):
            message = json.dumps(detail, ensure_ascii=False)
        else:
            message = str(detail)
        content = {"ok": False, "message": message, "detail": detail}
        # Reject non-local callers and avoid recording searches for expired diagnostics.
        if (exc.status_code != 403 and not getattr(exc, 'cancelled', False)
                and getattr(request.scope.get('route'), 'path', '').startswith('/api/')):
            if not request.url.path.startswith('/api/diagnostics'):
                diagnostic = (getattr(exc, 'diagnostic', None)
                              or await run_in_threadpool(from_request, request, exc.status_code, exc))
                content['diagnostic'] = diagnostic
                api_log = log_module.get('api')
                if exc.status_code >= 500:
                    cause = None if isinstance(exc, DiagnosticHTTPError) else getattr(exc, '__cause__', None)
                    api_log.error('接口失败 · %s', format_summary(diagnostic),
                                  exc_info=cause if cause is not None else False)
                elif isinstance(exc, DiagnosticHTTPError) or (diagnostic.get('evidence') or {}).get('subReason'):
                    api_log.warning('接口拒绝 · %s', format_summary(diagnostic))
        if getattr(exc, 'cancelled', False):
            content['operationState'] = 'cancelled'
        return JSONResponse(
            status_code=exc.status_code,
            content=content,
            headers=getattr(exc, "headers", None) or None,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        dependant = getattr(request.scope.get('route'), 'dependant', None)
        declared = {kind: {field.alias for field in getattr(dependant, kind + '_params', ())}
                    for kind in ('query', 'path', 'header', 'cookie')}
        detail = []
        for row in exc.errors():
            loc = row['loc']
            named = len(loc) > 1 and loc[1] in declared.get(loc[0], ())
            detail.append({'type': row['type'], 'loc': loc[:2] if named else loc[:1]})
        return JSONResponse(
            status_code=422,
            content={"ok": False, "message": "请求参数不合法", "detail": detail,
                     "diagnostic": await run_in_threadpool(
                         from_request, request, 422, code='request.invalid',
                         evidence={'subReason': 'validation_failed', 'invalidCount': len(detail)})},
        )

    @app.exception_handler(Exception)
    async def _unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        diagnostic = await run_in_threadpool(from_request, request, 500, exc)
        logging.getLogger(__name__).error('Unhandled request failure · %s', diagnostic['id'],
                                          exc_info=exc)
        return JSONResponse(status_code=500, content={"ok": False, "message": diagnostic["message"],
                                                     "diagnostic": diagnostic})


class _StaticAssets(StaticFiles):
    """Serve built frontend assets with explicit MIME types and version-scoped ETags."""

    def file_response(
        self,
        full_path: str | Path,
        stat_result,
        scope: Scope,
        status_code: int = 200,
    ) -> Response:
        request_headers = Headers(scope=scope)
        media_type = media_type_for_path(full_path)
        response = FileResponse(
            full_path,
            status_code=status_code,
            stat_result=stat_result,
            media_type=media_type,
            headers={"Cache-Control": "no-cache"},
        )
        raw_etag = response.headers.get("etag", "").strip('"')
        if raw_etag:
            response.headers["etag"] = f'"{__version__}-{raw_etag}"'
        if self.is_not_modified(response.headers, request_headers):
            return NotModifiedResponse(response.headers)
        return response

    def is_not_modified(self, response_headers: Headers, request_headers: Headers) -> bool:
        try:
            if_none_match = request_headers["if-none-match"]
            etag = response_headers["etag"]
            if etag in [tag.strip(" W/") for tag in if_none_match.split(",")]:
                return True
        except KeyError:
            pass
        return False


def _index_response(dist: Path) -> FileResponse:
    return FileResponse(
        str(dist / "index.html"),
        media_type="text/html",
        headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
    )


def _web_dist() -> Optional[Path]:
    root = paths_module.program_dir()
    candidate = root / "web" / "dist"
    return candidate if (candidate / "index.html").exists() else None
