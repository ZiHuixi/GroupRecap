# -*- coding: utf-8 -*-
"""HTTP 接口层：把 app/pipeline.py 包成前端认的那几个 endpoint。

路由清单（与 web/src/api.ts 一一对应）：

* POST /api/report                 上传导出文件，起一个后台分析，回 report_id
* GET  /api/reports                历史报告列表（首页「历史报告」）
* DELETE /api/reports/{id}         删掉一份报告（json 文件 + 索引行）
* GET  /api/report/{id}            取完整 report.json
* GET  /api/report/{id}/status     轮询进度（SSE 不可用时的退路）
* GET  /api/report/{id}/events     SSE 进度流
* POST /api/report/{id}/cancel     取消一个还在跑的任务
* GET  /api/report/{id}/html       自包含 HTML（浏览器下载，保留兼容）
* POST /api/report/{id}/export     导出产物**写到服务端** data/exports/（HTML / PNG）
* GET  /api/report/{id}/exports    这份报告已经导出过哪些文件
* POST /api/export/reveal          在系统文件管理器里定位一个导出文件
* GET  /api/persons/{id}           这份报告有哪些人的个人卡（只回地址与名字）
* GET  /api/persons/{id}/{address} 一个人的个人卡（明文 uin / 假名 / hmac 三档都认）
* POST /api/persons/{id}/lookup    用 QQ 号查个人卡（hmac 档下由服务端算摘要，密钥不出本机）
* GET  /api/candidates/{id}        取舍界面的素材（候选包原样返回）
* GET  /api/blocks                 分析项目录（207 项的域名/名称/原语/默认开关）
* GET  /api/plan/{id}              读取舍方案（没有就返回 null）
* POST /api/plan/{id}              保存取舍方案（幂等整体覆盖）
* POST /api/export/{id}            按取舍渲染出最终报告，写 reports/<id>.json
* POST /api/export/{id}/html       按取舍渲染出单文件 HTML（模板 30 屏，可离线直开）
* GET  /api/templates              可用的报告模板列表（前端「选模板」用）
* GET  /api/report/{id}/words      热词（给「拼词微调」面板用）
* POST /api/report/{id}/words/merge  手工合并两个词
* GET  /api/params                 参数注册表 + 「我的默认」
* GET  /api/params/{id}            这份报告的参数注册表 + 当前值
* POST /api/params/defaults        把一组参数存成「我的默认」
* POST /api/reanalyze/{id}         带新参数重新分析（只重跑脏的那几层）
* POST /api/ai/copy                AI 文案（用户自填 key）
* GET  /api/health                 健康检查（桌面壳用它判断服务起来了没）
* GET  /api/alive                  前端心跳（桌面壳据此判断页面还开着没）
* POST /api/shutdown               请桌面壳退出（页面上「退出程序」按钮打的就是它）

设计上的三条硬规矩：

1. **接口层不写业务逻辑**。所有计算在 pipeline / core 里，这里只做参数解析、
   错误转 HTTP 状态、以及把结果换个形状。
2. **上传的文件必须落到 data/uploads/ 而不是系统临时目录**。用户可能在分析
   到一半的时候关掉程序，落到临时目录会被系统清理，重跑时找不到源文件。
3. **不信任 URL 里的 report_id**。它会被拼进文件路径，必须先过白名单正则，
   再解析成绝对路径做一次「仍在 reports/ 之内」的包含性检查——Windows 上
   反斜杠的父目录写法靠前者挡，符号链接与 8.3 短名靠后者挡。
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import os
import re
import threading
import time
import uuid
from dataclasses import replace
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response, StreamingResponse

from ..infra import db as db_module
from ..infra import heartbeat
from ..infra import lifecycle
from ..infra import log as log_module
from ..infra import paths as paths_module
from ..infra import analysis_store
from ..infra import plan_store
from ..declare.analysis import validate_analysis
from ..declare.registry import ITEMS_BY_ID
from ..view.report import report as analysis_report
from ..view.legacy_persons import persons as analysis_persons
from ..compose.expand import expand as expand_analysis, LayoutError as NativeLayoutError
from ..compose.normalize import normalize_plan as normalize_native_plan
from ..deliver.analysis import render_analysis, legacy_scene
from ..ingest.privacy import MODE_FIELDS
from ..core import params as params_module
from ..pipeline import (
    AnalysisResult,
    AnalyzeOptions,
    RunCache,
    new_report_id,
    run_analysis,
)
from ..deliver import assets as avatars_module
from ..render import blocks as blocks_module
from ..render import candidates as candidates_module
from ..deliver import exports as exports_module
from ..compose import _legacy_expand as layout_module
from ..render import ledger as ledger_module
from ..render import persons as persons_module
from ..render import plans as plans_module
from ..deliver import html as templates_module
from ..view import ops as values_module
from .jobs import REGISTRY, start_job

router = APIRouter(prefix="/api")

#: 上传大小上限。QCE 导出的 8 万条群聊约 64 MiB；给到 512 MiB 足够容纳
#: 百万条的超大群，同时挡住「手滑选了整个磁盘镜像」。
MAX_UPLOAD_BYTES = 512 * 1024 * 1024

#: 允许的扩展名。QCE 导出的报告是 .json；.zip 不在这里收（头像包单独传）。
ALLOWED_SUFFIXES = {".json"}

#: report_id 的白名单。new_report_id() 产出 20261027-143012-a1b2c3 这种形状，
#: 只含数字/字母/短线。**这个正则就是路径穿越的第一道闸门**：点、斜杠、反斜杠、
#: 冒号一律进不来，所以父目录写法与绝对路径在拼路径之前就被拒。
_REPORT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

#: 这些一级路径永远不该被 SPA 兜底吞掉（server.py 用它）。
RESERVED_PREFIXES = frozenset({"api", "docs", "redoc", "openapi.json"})


# ------------------------------------------------------------------ 小工具


def _paths(request: Optional[Request] = None):
    """取本次请求所属 app 的数据目录。

    优先用 app.state.paths（每个 create_app 一份，互不干扰），取不到才回退到
    模块级单例。后者只为兼容 python -m app.main 与直接调用 paths_module.get()。
    """

    if request is not None:
        holder = getattr(request.app.state, "paths", None)
        if holder is not None:
            return holder
    return paths_module.get()


def _database(request: Optional[Request] = None):
    """取本次请求所属 app 的数据库（取法与 _paths 相同的两级回退）。"""

    if request is not None:
        holder = getattr(request.app.state, "db", None)
        if holder is not None:
            return holder
    return db_module.get()


def _bad(message: str, status: int = 400) -> HTTPException:
    return HTTPException(status_code=status, detail=message)


def _native_snapshot(report_id, request=None):
    try:
        path = analysis_store.analysis_path(_paths(request).analyses, report_id)
        if not path.is_file():
            return None
        snapshot = analysis_store.read(_paths(request).analyses, report_id)
        validate_analysis(snapshot)
        return snapshot
    except (ValueError, OSError, KeyError, TypeError):
        raise _bad("分析数据不兼容或已损坏，需要重新分析", 409) from None


def _native_layout(snapshot, plan, template, viewport="deck"):
    manifest = templates_module.read_manifest(templates_module.template_dir(template))
    try:
        layout = expand_analysis(manifest, snapshot, plan, viewport=viewport)
    except NativeLayoutError as exc:
        raise _bad(str(exc)) from exc
    return manifest, layout


def _native_html_export(report_id, request, template="", name=""):
    from .analysis import export_html
    plan = plans_module.read_plan(_paths(request).plans, report_id)
    wanted = str(template or "").strip() or plans_module.plan_theme(plan) or templates_module.default_template()
    return export_html(request, report_id, {"template": wanted, "plan": plan, "name": name or "年度报告"})


def _normalize_editor_plan(payload, theme_id, report_id, request):
    if isinstance(payload, Mapping) and payload.get("version") == 5:
        if _native_snapshot(report_id, request) is None:
            raise _bad("此版面需要新版分析数据")
        try:
            return normalize_native_plan(payload, theme_id)
        except NativeLayoutError as exc:
            raise _bad(str(exc)) from exc
    return layout_module.normalize_plan(payload, theme_id)


#: 只允许这些主机来源打「请退出」这种有副作用的本地接口。
_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})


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
        raise _bad("只接受本机页面的退出请求", 403)
    host = _host_of(request.headers.get("host") or "")
    if host and host not in _LOCAL_HOSTS:
        raise _bad("只接受本机页面的退出请求", 403)


def _bool(value: Optional[str], default: bool = False) -> bool:
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _unlink_quietly(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


def _report_path(report_id: str, request: Optional[Request] = None) -> Path:
    """把 URL 里的 report_id 变成 reports/<id>.json，越界一律 404。

    两道检查：① 白名单正则（挡住所有路径分隔符与父目录）；② 解析成绝对路径后
    必须仍在 reports/ 之内（挡住软链与 Windows 8.3 短名之类的旁路）。失败统一
    抛 404——对攻击者不透露「格式不对」与「文件不存在」的区别。
    """

    if not _REPORT_ID_RE.match(str(report_id or "")):
        raise _bad("没有这个报告: %s" % report_id, 404)
    root = _paths(request).reports
    path = root / (report_id + ".json")
    try:
        resolved = path.resolve()
        root_resolved = root.resolve()
    except OSError as exc:  # pragma: no cover - 极端文件系统错误
        raise _bad("没有这个报告: %s" % report_id, 404) from exc
    if resolved != root_resolved and root_resolved not in resolved.parents:
        raise _bad("没有这个报告: %s" % report_id, 404)
    return path


async def _json_body(request: Request) -> Dict[str, Any]:
    """读 JSON 请求体，非法一律 400（而不是让解析异常冒成 500）。"""

    try:
        body = await request.json()
    except Exception as exc:  # noqa: BLE001 - 任何解析失败都算客户端错误
        raise _bad("请求体必须是合法的 JSON") from exc
    if not isinstance(body, dict):
        raise _bad("请求体必须是一个 JSON 对象")
    return body


def _limit_text(limit: int) -> str:
    """把字节上限说成人话（小于 1 MiB 时不要显示成「0 MiB」）。"""

    if limit >= 1024 * 1024:
        value = limit / (1024 * 1024)
        if abs(value - round(value)) < 1e-9:
            return "%d MiB" % int(round(value))
        return "%.1f MiB" % value
    if limit >= 1024:
        return "%.1f KiB" % (limit / 1024.0)
    return "%d 字节" % limit


#: 13 位毫秒时间戳的合理下界（2001-09-09）。用户把日期填错成 20260 年时用它兜底。
_MIN_DATE_MS = 1_000_000_000_000


def _parse_date_to_ms(value: Optional[str], *, end_of_day: bool = False) -> int:
    """把前端的 YYYY-MM-DD 解析成毫秒时间戳，失败返回 0（= 不限）。

    只认 ISO 日期与 YYYY/MM/DD 两种写法；空串、非法值一律当「不限」，
    不报错——上传页的时间范围是可选的辅助条件，填错不该挡住分析。
    """

    if not value:
        return 0
    text = str(value).strip().replace("/", "-")
    if not text:
        return 0
    try:
        parsed = date.fromisoformat(text[:10])
    except ValueError:
        return 0
    base = datetime(parsed.year, parsed.month, parsed.day, tzinfo=timezone.utc)
    ms = int(base.timestamp() * 1000)
    if ms < _MIN_DATE_MS:
        return 0
    if end_of_day:
        ms += 86_400_000 - 1
    return ms


def _date_range(start_date: Optional[str], end_date: Optional[str]) -> Tuple[int, int]:
    """把两个日期字符串换成 AnalyzeOptions 要的毫秒区间；起止颠倒时自动交换。"""

    start_ms = _parse_date_to_ms(start_date)
    end_ms = _parse_date_to_ms(end_date, end_of_day=True)
    if start_ms and end_ms and start_ms > end_ms:
        start_ms, end_ms = _parse_date_to_ms(end_date), _parse_date_to_ms(start_date, end_of_day=True)
    return start_ms, end_ms


def _save_upload(upload: UploadFile, target: Path) -> int:
    """把上传的文件写到 target，返回字节数。超限立刻中断并删掉半截文件。"""

    target.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    with target.open("wb") as handle:
        while True:
            chunk = upload.file.read(1024 * 1024)
            if not chunk:
                break
            written += len(chunk)
            if written > MAX_UPLOAD_BYTES:
                handle.close()
                _unlink_quietly(target)
                raise _bad("文件超过 %s 上限" % _limit_text(MAX_UPLOAD_BYTES), 413)
            handle.write(chunk)
    return written


def _lexicon_words(request: Request) -> Tuple[str, ...]:
    """从 SQLite 词表里取用户自己加过的词，交给分词器当自定义词典。

    `/report/{id}/words/merge` 只是把词写进库里；这里才是它**生效**的地方 ——
    不做这一步，用户加的词要等到有人手工去改配置才会被用上（等于白加）。
    读库失败不该挡住分析：词表只是「多认识几个词」，不是必需条件。
    """

    try:
        words = _database(request).words_of()
    except Exception:  # noqa: BLE001 - 词表读不出来就按没有处理
        return ()
    return tuple(word for word in words if word)


#: 隐私档位的合法取值，直接取后端隐私模块的键集（三处写死容易漂）。
PRIVACY_MODES = tuple(sorted(MODE_FIELDS))


def _privacy_mode(value: Optional[str]) -> str:
    """把表单里的 privacy_mode 收成合法值，空串/缺省都当 private。

    非法值**报 400 而不是静默回落**：隐私是用户明确表达过的意图，把它悄悄
    改回默认档（或悄悄降级成更松的档）比直接拒绝更危险。
    """

    text = str(value or "").strip().lower()
    if not text:
        return "private"
    if text not in MODE_FIELDS:
        raise _bad("privacy_mode 只能是 %s" % " / ".join(PRIVACY_MODES))
    return text


def _check_upload(upload: Optional[UploadFile], expected: str, message: str) -> bool:
    """先校验后缀再落盘；返回「是否真的带了这个文件」。"""

    if upload is None or not upload.filename:
        return False
    if Path(upload.filename).suffix.lower() != expected:
        raise _bad(message)
    return True


# ------------------------------------------------------------------ 上传与分析


@router.post("/report")
async def create_report(
    request: Request,
    file: UploadFile = File(...),
    avatars: Optional[UploadFile] = File(None),
    auto_select: Optional[str] = Form(None),
    use_stopwords: Optional[str] = Form(None),
    start_date: Optional[str] = Form(None),
    end_date: Optional[str] = Form(None),
    ai_enabled: Optional[str] = Form(None),
    privacy_mode: Optional[str] = Form(None),
    params: Optional[str] = Form(None),
) -> Dict[str, Any]:
    """收下导出文件，起一个后台分析任务。

    params 是一段可选的 JSON（key -> value），形状与 POST /api/reanalyze 一致；
    不带就沿用「我的默认」。
    """

    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise _bad("只支持 .json（QQ Chat Exporter 导出的报告）")

    #: 头像包的后缀必须先校验：否则主文件已经落盘才报 400，会留下孤儿的 upload
    has_avatars = _check_upload(avatars, ".zip", "头像包必须是 .zip")

    report_id = new_report_id()
    data_paths = _paths(request)
    data_paths.ensure()

    export_path = data_paths.uploads / (report_id + ".json")
    size = _save_upload(file, export_path)
    if size == 0:
        _unlink_quietly(export_path)
        raise _bad("文件是空的")

    avatar_path = ""
    if has_avatars:
        target = data_paths.uploads / (report_id + "-avatars.zip")
        try:
            _save_upload(avatars, target)
        except HTTPException:
            #: 头像包超限时主文件也不该孤零零留着
            _unlink_quietly(export_path)
            raise
        avatar_path = str(target)

    #: auto_select=True 表示「自动剔机器人」；关掉它就把过滤权全交给用户
    auto = _bool(auto_select, True)
    start_ms, end_ms = _date_range(start_date, end_date)
    #: 隐私档在**生成时**生效：被隐藏的字段根本不会写进 report.json，
    #: 而不是渲染时再打码（那样 JSON 里仍有原始数据，发给别人就露了）。
    mode = _privacy_mode(privacy_mode)
    #: 参数面板来的那组先铺底，再用这一页上显式勾的东西盖上去（见 _with_form_fields）。
    chosen = _params_form(params)
    base = params_module.apply(AnalyzeOptions(), _saved_defaults(request))
    base = params_module.apply(base, chosen) if chosen else base
    options = _with_form_fields(
        base,
        use_stopwords=use_stopwords,
        auto_select=auto_select,
        start_ms=start_ms,
        end_ms=end_ms,
        avatars_path=avatar_path,
        privacy_mode=mode,
        extra_words=_lexicon_words(request),
    )
    #: ai_enabled 有意不在分析期预生成文案：模型调用按次计费，而用户可能只是想看数字。
    #: 真正的消费点在 POST /api/ai/copy —— 前端在报告页按需请求一次（带 X-API-Key），
    #: 失败就降级成「不显示 AI 段落」，不影响报告本身。
    _ = _bool(ai_enabled, False)
    _write_params_snapshot(data_paths, report_id, options)
    report_path = data_paths.reports / (report_id + ".json")
    start_job(
        report_id,
        str(export_path),
        options,
        str(report_path),
        on_success=lambda result: (
            _write_candidates(result, request),
            _write_persons(result, request),
            _index_report(result.report, report_id, result.json_path, result.json_bytes, request),
        ),
    )
    return {
        "report_id": report_id,
        "stage": "queued",
        "auto_select": auto,
        "start_ms": start_ms,
        "end_ms": end_ms,
        "privacy_mode": mode,
    }


@router.post("/report/sync")
async def create_report_sync(
    request: Request,
    file: UploadFile = File(...),
    avatars: Optional[UploadFile] = File(None),
    auto_select: Optional[str] = Form(None),
    use_stopwords: Optional[str] = Form(None),
    start_date: Optional[str] = Form(None),
    end_date: Optional[str] = Form(None),
    privacy_mode: Optional[str] = Form(None),
    params: Optional[str] = Form(None),
) -> Dict[str, Any]:
    """同步分析（给命令行/测试用，网页不用这个：8 万条要等 20 秒）。"""

    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise _bad("只支持 .json")

    has_avatars = _check_upload(avatars, ".zip", "头像包必须是 .zip")

    report_id = new_report_id()
    data_paths = _paths(request)
    data_paths.ensure()
    export_path = data_paths.uploads / (report_id + ".json")
    _save_upload(file, export_path)

    avatar_path = ""
    if has_avatars:
        target = data_paths.uploads / (report_id + "-avatars.zip")
        try:
            _save_upload(avatars, target)
        except HTTPException:
            _unlink_quietly(export_path)
            raise
        avatar_path = str(target)

    start_ms, end_ms = _date_range(start_date, end_date)
    mode = _privacy_mode(privacy_mode)
    chosen = _params_form(params)
    base = params_module.apply(AnalyzeOptions(), _saved_defaults(request))
    base = params_module.apply(base, chosen) if chosen else base
    options = _with_form_fields(
        base,
        use_stopwords=use_stopwords,
        auto_select=auto_select,
        start_ms=start_ms,
        end_ms=end_ms,
        avatars_path=avatar_path,
        privacy_mode=mode,
        extra_words=_lexicon_words(request),
    )
    _write_params_snapshot(data_paths, report_id, options)
    try:
        result = run_analysis(
            str(export_path),
            options=options,
            report_id=report_id,
            output_path=str(data_paths.reports / (report_id + ".json")),
        )
    except Exception as exc:  # noqa: BLE001
        #: 内部异常原文（含解析器行列号、真实路径）只进日志，不回显给客户端
        _log_failure(report_id, exc)
        raise _bad("分析失败，请确认这是一份完整的 QCE 导出文件", 500) from exc
    _write_candidates(result, request)
    _write_persons(result, request)
    _index_report(result.report, report_id, result.json_path, result.json_bytes, request)
    payload = dict(result.report)
    payload["report_id"] = report_id
    return payload


def _index_report(
    report: Dict[str, Any],
    report_id: str,
    json_path: Path,
    json_bytes: int,
    request: Optional[Request] = None,
) -> None:
    """把刚生成的报告登记进 SQLite 索引（首页「历史报告」与 /health 都读它）。

    索引是旁路：任何异常都吞掉并写日志，绝不能让一次已经成功的分析因为写库
    失败而变成失败。表字段全部从 report["meta"] 里取，取不到的给空串/0。
    """

    try:
        meta = report.get("meta") or {}
        source_file = str(meta.get("source_file") or "")
        _database(request).upsert_report(
            {
                "id": report_id,
                "file_name": Path(source_file).name if source_file else "",
                "group_name": str(meta.get("group_name") or ""),
                "group_id": str(meta.get("group_id") or ""),
                "title": str(meta.get("title") or ""),
                "source_bytes": int(meta.get("source_bytes") or 0),
                "total_messages": int(meta.get("total_messages") or 0),
                "analyzed_messages": int(meta.get("analyzed_messages") or 0),
                "json_path": str(json_path),
                "json_bytes": int(json_bytes or 0),
                "generated_at": str(meta.get("generated_at") or ""),
            }
        )
    except Exception:  # noqa: BLE001 - 索引失败不影响报告
        try:
            from ..infra import log as log_module

            log_module.get("api").exception("报告 %s 写索引失败", report_id)
        except Exception:  # noqa: BLE001
            pass


def _write_persons_payload(
    report: Mapping[str, Any],
    report_id: str,
    ledger: Optional[Mapping[str, Any]],
    request: Optional[Request] = None,
    shape: Optional[Mapping[str, Any]] = None,
) -> None:
    """按一份报告 + 一份台账重建个人切片。导出与重新分析都要调它。

    导出时必须重建：plan 可能删掉一整块分析项或一整张榜，主报告里已经没有
    了，个人切片还留着就是「报告里查无此项、个人页却有」的自相矛盾。台账
    里那些项则原样保留 —— plan 删的是榜单这一屏，不是「我在这项上是什么值」。
    """

    choice = _addressing_choice(request)
    try:
        payload = persons_module.build_persons(
            report,
            ledger,
            address=choice["addressing"],
            hmac_key=choice["hmac_key"],
            shape=shape,
        )
    except (ValueError, TypeError):
        try:
            log_module.get("api").exception("个人切片 %s 生成失败", report_id)
        except Exception:  # noqa: BLE001
            pass
        return
    try:
        persons_module.write_persons(_paths(request).candidates, report_id, payload)
    except OSError:
        try:
            log_module.get("api").exception("个人切片 %s 落盘失败", report_id)
        except Exception:  # noqa: BLE001
            pass


def _write_persons(result: AnalysisResult, request: Optional[Request] = None) -> None:
    """把台账与个人切片写盘。与候选包同一时机、同样旁路（失败只记日志）。

    用**正式报告**（result.report）切，不用候选包：候选包是宽口径素材
    （榜单 200 行），而用户拿到的个人卡必须与主报告逐行一致 —— 两边用不同
    的 top_n 切，会出现「主报告里我是第 12 名、个人页里我是第 3 名」。

    台账单独落 ledger.json：它比切片活得久 —— 重建切片（换寻址档、导出后
    定稿）不需要重算分析，反过来切片一律由「报告 + 台账」现拼，不再往盘上
    存第二份可推导的数据。
    """

    data = _paths(request)
    ledger = result.ledger if isinstance(result.ledger, dict) else {}
    try:
        ledger_module.write_ledger(data.candidates, result.report_id, ledger)
    except OSError:
        try:
            log_module.get("api").exception("台账 %s 落盘失败", result.report_id)
        except Exception:  # noqa: BLE001
            pass
    #: 作息向量与台账同时落盘：它和台账一样是「分析期的产物」，比切片活得久；
    #: 重建切片时不该重算分析，所以必须能单独读回来。
    shape = result.shape if isinstance(result.shape, dict) else {}
    try:
        ledger_module.write_shape(data.candidates, result.report_id, shape)
    except OSError:
        try:
            log_module.get("api").exception("作息向量 %s 落盘失败", result.report_id)
        except Exception:  # noqa: BLE001
            pass
    _write_persons_payload(result.report, result.report_id, ledger, request, shape)


def _write_candidates(result: AnalysisResult, request: Optional[Request] = None) -> None:
    """把候选包写盘。跟 _index_report 一样是旁路：失败只记日志，不让分析失败。

    候选包含头像（avatar 字节单独传，落成 avatars/*.webp），所以这里必须把
    result.candidate_avatars 一起交给写盘函数 —— 两者是同一次分析产出的，
    分开写会留下「有 JSON 没头像」的半份状态。
    """

    payload = result.candidates
    if payload:
        try:
            candidates_module.write_candidates(
                _paths(request).candidates,
                result.report_id,
                payload,
                result.candidate_avatars,
            )
        except Exception:  # noqa: BLE001
            try:
                log_module.get("api").exception("候选包 %s 落盘失败", result.report_id)
            except Exception:  # noqa: BLE001
                pass


def _log_failure(report_id: str, exc: BaseException) -> None:
    """把同步分析的真实异常写进日志；客户端只看到一句人话。"""

    try:
        from ..infra import log as log_module

        log_module.get("api").exception("报告 %s 分析失败: %s", report_id, exc)
    except Exception:  # noqa: BLE001 - 日志写不进去也不能影响响应
        pass


def _write_params_snapshot(
    data_paths: Any, report_id: str, options: AnalyzeOptions
) -> None:
    """把这次分析用的那一组参数落在候选包旁边（旁路，失败只记日志）。

    必须在**起任务前**写：任务一跑完前端就可能读 /api/params/{id}，那时快照
    必须已经是这一轮的，否则界面会把刚改的参数画回上一组。
    """

    try:
        candidates_module.write_params(
            data_paths.candidates, report_id, params_module.public_values(options)
        )
    except OSError:
        try:
            log_module.get("api").exception("参数快照 %s 落盘失败", report_id)
        except Exception:  # noqa: BLE001
            pass


# ------------------------------------------------------------------ 历史报告


@router.get("/reports")
async def list_reports(request: Request, limit: int = 50) -> Dict[str, Any]:
    """历史报告列表。数据源是 SQLite 索引，但每行会标出「文件还在不在」。

    索引与磁盘会漂移：老报告（索引是后加的）、用户手工删了 json、索引写失败
    的那几次，都会让两者对不上。所以这里不隐藏漂移，而是逐行给 exists 字段，
    并把两个数一起返回（indexed / on_disk），让前端能如实告诉用户
    「这一份只剩索引了」。

    还要把「索引里没有、但磁盘上有」的 json 补进来：那种报告用户明明能打开，
    列表里却没有，比多一行脏数据更糟。
    """

    data_paths = _paths(request)
    limit = max(1, min(int(limit or 50), 500))

    rows: List[Dict[str, Any]] = []
    try:
        rows = _database(request).list_reports(limit=limit)
    except Exception:  # noqa: BLE001 - 索引读不出来就让磁盘兜底
        rows = []

    known = {str(row.get("id") or "") for row in rows}
    try:
        on_disk = len(list(data_paths.reports.glob("*.json"))) + len(list(data_paths.analyses.glob("*.json")))
    except OSError:
        on_disk = 0

    #: 磁盘上有、索引里没有的 -> 补成「半行」，字段能给多少给多少
    if len(rows) < limit:
        try:
            extra = sorted(
                (p for folder in (data_paths.reports, data_paths.analyses) for p in folder.glob("*.json") if p.stem not in known),
                key=lambda item: item.stat().st_mtime,
                reverse=True,
            )[: limit - len(rows)]
        except OSError:
            extra = []
        for path in extra:
            try:
                stat = path.stat()
            except OSError:  # pragma: no cover - 竞态：列目录后被删
                continue
            rows.append(
                {
                    "id": path.stem,
                    "file_name": "",
                    "group_name": "",
                    "group_id": "",
                    "title": "",
                    "source_bytes": 0,
                    "total_messages": 0,
                    "analyzed_messages": 0,
                    "json_path": str(path),
                    "json_bytes": stat.st_size,
                    "generated_at": "",
                    "created_ts": int(stat.st_mtime),
                }
            )

    items: List[Dict[str, Any]] = []
    for row in rows:
        report_id = str(row.get("id") or "")
        path = data_paths.reports / (report_id + ".json")
        native_path = data_paths.analyses / (report_id + ".json")
        if native_path.is_file():
            path = native_path
        try:
            exists = path.is_file()
        except OSError:  # pragma: no cover
            exists = False
        items.append(
            {
                "id": report_id,
                "file_name": str(row.get("file_name") or ""),
                "group_name": str(row.get("group_name") or ""),
                "group_id": str(row.get("group_id") or ""),
                "title": str(row.get("title") or ""),
                "source_bytes": int(row.get("source_bytes") or 0),
                "total_messages": int(row.get("total_messages") or 0),
                "analyzed_messages": int(row.get("analyzed_messages") or 0),
                "json_bytes": int(row.get("json_bytes") or 0),
                "generated_at": str(row.get("generated_at") or ""),
                "created_ts": int(row.get("created_ts") or 0),
                "exists": exists,
            }
        )
    return {"reports": items, "indexed": len(known), "on_disk": on_disk}


@router.delete("/reports/{report_id}")
async def delete_report(report_id: str, request: Request) -> Dict[str, Any]:
    """删掉一份报告：json 文件 + 索引行 + 上传的原文件。

    索引行删失败不算失败（文件已经没了，用户看到的就是没了）；反过来，**文件
    删失败必须报出来**，否则用户以为删干净了、下次启动列表里又冒出来。
    """

    path = _report_path(report_id, request)
    if _native_snapshot(report_id, request) is not None:
        from .analysis import delete_analysis
        deleted = delete_analysis(request, report_id)
        return dict(deleted, ok=True, report_id=report_id, file_removed=True, index_removed=True)

    file_removed = False
    try:
        if path.is_file():
            path.unlink()
            file_removed = True
    except OSError as exc:
        raise _bad("删不掉报告文件（可能正被占用）：%s" % exc, 500) from exc

    index_removed = False
    try:
        index_removed = bool(_database(request).delete_report(report_id))
    except Exception:  # noqa: BLE001 - 索引是旁路
        try:
            from ..infra import log as log_module

            log_module.get("api").exception("删索引行失败: %s", report_id)
        except Exception:  # noqa: BLE001
            pass

    #: 上传的原文件按 report_id 命名，顺手一起清（不删也不影响正确性，
    #: 但 uploads/ 会越积越大 —— 一份 64 MiB 的导出留着纯属浪费）
    _unlink_quietly(_paths(request).uploads / (report_id + ".json"))
    _unlink_quietly(_paths(request).uploads / (report_id + "-avatars.zip"))
    #: 候选包与取舍方案一起清：它们是这次分析的派生物，报告没了就没人再读得懂
    #: 里面的 sender_key（plan 里存的就是那些 key）。
    candidates_module.remove_candidates(_paths(request).candidates, report_id)
    _unlink_quietly(_paths(request).plans / (report_id + ".json"))
    #: 导出产物里嵌着完整报告 JSON，报告删了它们就是没人认领的数据副本
    exports_module.remove_exports(_paths(request).exports, report_id)

    if not file_removed and not index_removed:
        raise _bad("没有这个报告: %s" % report_id, 404)
    return {"ok": True, "deleted": True, "file": file_removed, "index": index_removed}


@router.post("/report/{report_id}/cancel")
async def cancel_report(report_id: str, request: Request) -> Dict[str, Any]:
    """请求取消一个还在跑的任务。

    语义是「**请求**」不是「立刻停」：流水线在段边界检查取消标志（见
    pipeline._Progress），所以这里立刻返回、后台线程自己收尾。前端拿
    cancelled: true 表示标志已置上，之后仍要听 SSE 的 cancelled 事件
    才能确认真的停了。

    任务已经跑完 / 不存在都返回 200 且 cancelled=false —— 用户点取消的
    时候正好跑完是正常情况，不该变成一个红色错误。
    """

    job = REGISTRY.get(report_id)
    if job is None:
        #: 也许它是上一次运行落盘的报告：那不是「在跑的任务」，没什么可取消
        raise _bad("没有这个任务: %s" % report_id, 404)
    if job.done:
        return {"ok": True, "cancelled": False, "reason": "任务已经结束"}
    job.request_cancel()
    return {"ok": True, "cancelled": True}


# ------------------------------------------------------------------ 读取


@router.get("/avatar/{report_id}/{name}")
async def get_avatar(report_id: str, name: str, request: Request) -> Response:
    """候选包外置的头像（取舍界面按需取，导出时再内联回 report.json）。

    头像名是程序生成的 a0001.webp，所以在 candidates.avatar_path 里过一遍
    白名单，任何别的东西（包括 uin）都拿不到文件，也不必担心路径穿越。
    """

    snapshot = _native_snapshot(report_id, request)
    if snapshot is not None:
        from .analysis import _avatar_bytes
        resource_id = name[:-5] if name.endswith(".webp") else name
        return Response(_avatar_bytes(request, snapshot, resource_id), media_type="image/webp",
                        headers={"Cache-Control": "private, max-age=86400"})
    path = candidates_module.avatar_path(_paths(request).candidates, report_id, name)
    if path is not None and path.is_file():
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise _bad("读不到这张头像: %s" % name, 500) from exc
        #: 头像是不可变的（分析期生成，重新分析会整个目录重建），所以可以放心长缓存。
        return Response(
            content=data,
            media_type="image/webp",
            headers={"Cache-Control": "public, max-age=86400"},
        )
    #: 接口档：候选包里没有头像文件，name 直接就是 uin（分析期只记了 uin 没下载）。
    #: 这里由后端同源代理腾讯 —— 四个 qlogo 域名都没有 CORS 头，浏览器直连取不到。
    fetched = _proxy_avatar(name, request)
    if fetched is not None:
        return fetched
    raise _bad("没有这张头像: %s" % name, 404)


#: 接口档头像的后端缓存。键是 uin，值是 (字节, media_type, 取回时刻)。
#: 为什么要在后端缓存：模板一屏就能挂几十张头像，用户翻页/导出会反复请求同一个 uin；
#: 腾讯那边虽然给了 30 天 Cache-Control，但浏览器能缓的只有我们自己这一层（无 CORS 直连不了）。
_AVATAR_CACHE: Dict[str, Tuple[bytes, str, float]] = {}
_AVATAR_CACHE_LOCK = threading.Lock()
#: 缓存条数上限。2000 人的群也就 2000 条、每条 7 KB 左右，这里取 512 条足够翻完一个报告。
_AVATAR_CACHE_MAX = 512
#: 缓存有效期（秒）。30 天太长（用户中途换了头像就永远看不到新的），1 天足够。
_AVATAR_CACHE_TTL = 86400.0
#: 只允许纯数字的 QQ 号，长度按真实范围收窄（5–12 位）。
_UIN_ONLY_RE = re.compile("^[0-9]{5,12}$")
#: PNG / JPEG / GIF / WEBP 的魔数。用 fromhex 而不是转义字面量，省得编辑器与 linter 互相打架。
_PNG_MAGIC = bytes.fromhex("89504e470d0a1a0a")


def _sniff_image_type(data: bytes) -> str:
    """按魔数判图片类型。判不出来返回空串（调用方据此决定是不是要 404）。"""

    if data[:8] == _PNG_MAGIC:
        return "image/png"
    if data[:3] == bytes.fromhex("ffd8ff"):
        return "image/jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return ""


def _proxy_avatar(name: str, request: Request) -> Optional[Response]:
    """把 /api/avatar/<rid>/<uin> 代理到腾讯头像接口。

    只对纯数字 uin 生效；候选包里真有 a0001.webp 这种文件名的走上面那条路径，
    两条路径不会互相抢。取不到（网络失败 / 这张是腾讯的默认灰头像）一律返回 None，
    让调用方 404 —— 前端 Avatar.vue 与模板的 en-av-blank 都会退成昵称首字，
    这正是「断网就用昵称占位」的设计。
    """

    uin = str(name or "").strip()
    if not _UIN_ONLY_RE.match(uin):
        return None

    now = time.time()
    with _AVATAR_CACHE_LOCK:
        hit = _AVATAR_CACHE.get(uin)
    if hit is not None and now - hit[2] < _AVATAR_CACHE_TTL:
        return Response(
            content=hit[0],
            media_type=hit[1],
            headers={"Cache-Control": "public, max-age=86400"},
        )

    raw = avatars_module._fetch_one(uin, avatars_module.AVATAR_API_DEFAULT_SIZE, avatars_module.AVATAR_API_TIMEOUT)
    if not raw or avatars_module._is_default_avatar(raw):
        return None
    media_type = _sniff_image_type(raw)
    if not media_type:
        return None

    with _AVATAR_CACHE_LOCK:
        if len(_AVATAR_CACHE) >= _AVATAR_CACHE_MAX:
            _AVATAR_CACHE.clear()
        _AVATAR_CACHE[uin] = (raw, media_type, now)
    return Response(
        content=raw,
        media_type=media_type,
        headers={"Cache-Control": "public, max-age=86400"},
    )


def _data_url_suffix(header: str) -> str:
    """从 `data:image/png;base64` 这样的头部判出后缀；判不出来抛 400。

    只认 PNG 与 HTML 两种 —— 这个接口是导出用的，不是通用文件上传。
    """

    head = header.lower()
    if "image/png" in head:
        return ".png"
    if "text/html" in head:
        return ".html"
    raise _bad("只支持导出 PNG 或 HTML，收到的是 %s" % (header.split(";")[0] or "空类型"))


async def _export_body(request: Request) -> Tuple[str, str, bytes]:
    """把导出请求体解开成 (后缀, 名字, 字节)。

    两种形态都收：

    * JSON：`{"name": "...", "dataUrl": "data:image/png;base64,..."}`
    * 裸字节：`Content-Type: image/png`（或 `text/html`）+ `?name=...`

    为什么要收裸字节：PNG 长图在 scale=2 下常到 10–20 MB，base64 会再胀 33%，
    而前端本来就已经有一份 Blob 了 —— 直接把 blob 当请求体发，少一次编解码。
    """

    content_type = (request.headers.get("content-type") or "").lower()
    if "application/json" in content_type:
        body = await _json_body(request)
        data_url = str(body.get("dataUrl") or "").strip()
        if not data_url:
            raise _bad("请求体里缺 dataUrl")
        header, sep, payload = data_url.partition(",")
        if not sep or ";base64" not in header.lower():
            raise _bad("dataUrl 必须是 base64 编码的 data URL")
        suffix = _data_url_suffix(header)
        try:
            data = base64.b64decode(payload, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise _bad("dataUrl 不是合法的 base64") from exc
        return suffix, str(body.get("name") or "").strip(), data

    #: 裸字节的形态下类型由 Content-Type 决定，不猜后缀
    head = content_type.split(";")[0].strip()
    suffix = ""
    if head == "image/png":
        suffix = ".png"
    elif head in {"text/html", "application/xhtml+xml"}:
        suffix = ".html"
    data = await request.body()
    if not suffix:
        raise _bad("裸字节导出必须在 Content-Type 里写明 image/png 或 text/html")
    if not data:
        raise _bad("请求体是空的")
    return suffix, str(request.query_params.get("name") or "").strip(), data


@router.post("/report/{report_id}/export")
async def create_export(report_id: str, request: Request) -> Dict[str, Any]:
    """把导出产物写到服务端 data/exports/，返回绝对路径。

    **这是本程序唯一推荐的导出方式**。走浏览器 `<a download>` 的那条路（
    `GET /report/{id}/html`）保留着兼容，但它把落盘交给浏览器，在受限环境里
    会弹「没有权限在此位置保存文件」—— 失败发生在浏览器内部，我们既拿不到
    异常也写不进日志。后端写盘则是确定性的：写成功了就一定有这个文件。
    """

    if not _REPORT_ID_RE.match(str(report_id or "")):
        raise _bad("没有这个报告: %s" % report_id, 404)
    suffix, name, data = await _export_body(request)
    if _native_snapshot(report_id, request) is not None:
        from .analysis import save_client_export
        record = save_client_export(request, report_id, suffix, data, name)
        return dict(record, ok=True, dir=str(Path(record["path"]).parent), suffix=suffix)
    try:
        path = exports_module.write_export(
            _paths(request).exports, report_id, name, suffix, data
        )
    except ValueError as exc:
        raise _bad(str(exc)) from exc
    except OSError as exc:
        #: 磁盘满 / 目录被占用 / 杀软锁文件：这是真失败，必须说出来
        raise _bad("导出写盘失败：%s" % exc, 500) from exc
    return {
        "ok": True,
        "name": path.name,
        "path": str(path),
        "dir": str(path.parent),
        "suffix": suffix,
        "bytes": len(data),
    }


@router.post("/report/{report_id}/export/html")
async def create_html_export(report_id: str, request: Request, name: str = Query("")) -> Dict[str, Any]:
    """把自包含 HTML 直接写到服务端的 data/exports/，返回绝对路径。

    为什么不复用 `POST /report/{id}/export`：那条要前端把整份 HTML（一份报告
    的 standalone 通常是 1–3 MiB，带头像的报告能到 10 MiB 以上）先 fetch 下来
    再上传回去 —— 白白多走两趟本机 HTTP。HTML 本来就是后端拼的，在这里写完
    路径回给前端最省事。
    """

    if not _REPORT_ID_RE.match(str(report_id or "")):
        raise _bad("没有这个报告: %s" % report_id, 404)
    if _native_snapshot(report_id, request) is not None:
        record = _native_html_export(report_id, request, name=name)
        return dict(record, ok=True, dir=str(Path(record["path"]).parent), suffix=".html")
    report = _load_report(report_id, request)
    html = _standalone_html(report)
    if html is None:
        raise _bad(
            "前端还没构建 standalone.html，导不出自包含 HTML；请先运行 npm run build:standalone",
            503,
        )
    data = html.encode("utf-8")
    try:
        path = exports_module.write_export(
            _paths(request).exports, report_id, name, ".html", data
        )
    except ValueError as exc:
        raise _bad(str(exc)) from exc
    except OSError as exc:
        raise _bad("导出写盘失败：%s" % exc, 500) from exc
    return {
        "ok": True,
        "name": path.name,
        "path": str(path),
        "dir": str(path.parent),
        "suffix": ".html",
        "bytes": len(data),
    }


@router.get("/report/{report_id}/exports")
async def list_report_exports(report_id: str, request: Request) -> Dict[str, Any]:
    """这份报告已经导出过哪些文件（修改时间新的在前）。"""

    if not _REPORT_ID_RE.match(str(report_id or "")):
        raise _bad("没有这个报告: %s" % report_id, 404)
    if _native_snapshot(report_id, request) is not None:
        rows = [dict(row, suffix="." + row["format"],
                     modified=datetime.fromisoformat(row["createdAt"]).timestamp(),
                     exists=Path(row["path"]).is_file())
                for row in _database(request).list_analysis_exports(report_id)]
    else:
        rows = exports_module.list_exports(_paths(request).exports, report_id)
    return {"exports": rows, "dir": str(_paths(request).exports)}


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


@router.get("/alive")
async def alive() -> Dict[str, Any]:
    """前端心跳。页面每 10 秒敲一次，桌面壳据此判断窗口还开着。

    刻意极简：只写一个进程内的 monotonic 时间戳，无 IO、无锁竞争（一把
    几乎不争用的 Lock）、不写日志。它会被调用得很频繁，任何多余的动作都
    是自找麻烦。

    浏览器在后台会节流定时器（Chrome 隐藏标签页最低 1 分钟一次，隐藏超过
    5 分钟后还有 intensive throttling），所以 launcher 那边的静默阈值取
    300 秒 —— 这里不需要知道阈值，只负责如实回答「最后一次是几时」。
    """

    heartbeat.touch()
    return {"ok": True}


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


@router.get("/report/{report_id}")
async def get_report(report_id: str, request: Request) -> Dict[str, Any]:
    return _load_report(report_id, request)


@router.get("/report/{report_id}/status")
async def get_status(report_id: str, request: Request) -> Dict[str, Any]:
    job = REGISTRY.get(report_id)
    if job is None:
        # 可能是上次运行时落盘的报告：当成已完成
        path = _report_path(report_id, request)
        if path.exists():
            return {
                "report_id": report_id,
                "stage": "done",
                "message": "报告已生成",
                "progress": 1.0,
                "done": True,
                "json_bytes": path.stat().st_size,
            }
        raise _bad("没有这个任务: %s" % report_id, 404)
    return job.snapshot()


def _sse(event: str, payload: Dict[str, Any]) -> str:
    body = json.dumps(payload, ensure_ascii=False)
    return "event: %s\ndata: %s\n\n" % (event, body)


@router.get("/report/{report_id}/events")
async def stream_events(report_id: str) -> StreamingResponse:
    """SSE 进度流：先补齐已经发生过的事件，再等后续。"""

    job = REGISTRY.get(report_id)
    if job is None:
        raise _bad("没有这个任务: %s" % report_id, 404)

    async def generator():
        cursor = 0
        idle = 0
        while True:
            while cursor < len(job.events):
                event, payload = job.events[cursor]
                cursor += 1
                yield _sse(event, payload)
                idle = 0
            if job.done or job.error:
                if job.error:
                    yield _sse("error", {"message": job.error})
                # done 允许空 data：前端解析失败也当完成
                yield "event: done\ndata: \n\n"
                return
            idle += 1
            # 每 0.15 秒看一眼，20 秒没有任何新事件就发一个心跳注释帧，
            # 避免中间的代理/浏览器把长连接掐掉
            if idle % 133 == 0:
                yield ": ping\n\n"
            await asyncio.sleep(0.15)

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _load_report(report_id: str, request: Request) -> Dict[str, Any]:
    """取一份报告：**落盘的 reports/<id>.json 优先**，内存里的任务报告兜底。

    为什么是盘优先而不是内存优先：分析跑完就已经把 json 写下去了（pipeline 里
    先 write_text 再返回），所以内存里的那份永远不比盘上更新；而 POST
    /api/export/{id} 会把用户取舍后的版本**覆盖写**回同一个文件 —— 如果这里
    还优先取内存，用户刚点完导出、刷新页面看到的仍是取舍前的全量版本。

    内存兜底覆盖的是「任务刚跑完、json 还在写」那个窗口。
    """

    _report_path(report_id, request)  # Preserve the legacy route's identity validation.
    native = _native_snapshot(report_id, request)
    if native is not None:
        return analysis_report(native)
    path = _report_path(report_id, request)
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise _bad("报告文件损坏: %s" % report_id, 500) from exc
    job = REGISTRY.get(report_id)
    if job is not None and job.report is not None:
        return job.report
    raise _bad("没有这个报告: %s" % report_id, 404)


def _standalone_html(report: Dict[str, Any]) -> Optional[str]:
    """把报告塞进 standalone.html 模板；模板缺失时返回 None。"""

    shell = _standalone_shell()
    if shell is None:
        return None
    payload = json.dumps(report, ensure_ascii=False, separators=(",", ":"))
    # </script> 必须转义，否则报告正文里出现这个字符串会把页面截断
    payload = payload.replace("</", "<\\/")
    return shell.replace('"__GROUPREPORT_DATA__"', payload)


@router.get("/report/{report_id}/html")
async def get_html(report_id: str, request: Request) -> Response:
    """自包含 HTML：把报告 JSON 塞进前端构建产物，单文件可离线打开。

    **这是旧路**（交给浏览器下载，落盘发生在浏览器内部）。前端现在默认走
    `POST /report/{id}/export/html`，那条路由把文件写在服务的 data/exports/ 里。
    这条保留着，因为「另存为」的浏览器行为对某些用户仍然顺手，而且它是唯一
    不依赖后端写权限的兜底。
    """

    if _native_snapshot(report_id, request) is not None:
        from .analysis import preview_html
        plan = plans_module.read_plan(_paths(request).plans, report_id)
        wanted = plans_module.plan_theme(plan) or templates_module.default_template()
        return preview_html(request, report_id, {"template": wanted, "plan": plan})
    report = _load_report(report_id, request)
    html = _standalone_html(report)
    if html is None:
        # 前端还没构建：退化成「下载 JSON」，比报 500 有用
        return Response(
            content=json.dumps(report, ensure_ascii=False),
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="%s.json"' % report_id},
        )
    return Response(
        content=html,
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="%s.html"' % report_id},
    )


def _standalone_shell() -> Optional[str]:
    """读前端构建出来的 standalone.html 模板。

    构建脚本会把它放在 web/dist/standalone.html，并用 __GROUPREPORT_DATA__
    占位符表示「报告 JSON 插这里」。找不到就返回 None。
    """

    root = paths_module.program_dir()
    for candidate in (
        root / "web" / "dist" / "standalone.html",
        root / "web" / "dist-standalone" / "standalone.html",
    ):
        if candidate.exists():
            return candidate.read_text(encoding="utf-8")
    return None


# ------------------------------------------------------------------ 热词微调


@router.get("/report/{report_id}/words")
async def get_words(report_id: str, request: Request) -> Dict[str, Any]:
    """返回热词表 + 拼词建议（拼词微调面板的数据源）。"""

    report = await get_report(report_id, request)
    words = report.get("topWords") or []
    job = REGISTRY.get(report_id)
    pairs: List[Dict[str, Any]] = []
    if job is not None and getattr(job, "word_pairs", None):
        pairs = job.word_pairs
    return {"words": words, "pairs": pairs}


@router.post("/report/{report_id}/words/merge")
async def merge_words(report_id: str, request: Request) -> Dict[str, Any]:
    """把两个词合成一个（用户手工微调），结果记进 SQLite 的词表。

    这里只写词表、不动已有的 report.json：合并是「下次生成时生效」的事，
    当场改旧报告会让同一份文件前后不一致。
    """

    body = await _json_body(request)
    word = str(body.get("word") or "").strip()
    if not word:
        raise _bad("word 不能为空")
    group_id = str(body.get("group_id") or "")

    raw_weight = body.get("weight", 1000)
    if raw_weight is None or raw_weight == "":
        raw_weight = 1000
    try:
        weight = int(raw_weight)
    except (TypeError, ValueError) as exc:
        raise _bad("weight 必须是整数") from exc

    database = _database(request)
    entry_id = database.add_lexicon(word, group_id=group_id, kind="word", weight=weight)
    return {"ok": True, "id": entry_id, "word": word}


# ------------------------------------------------------------------ AI


@router.post("/ai/copy")
async def ai_copy(request: Request) -> Dict[str, Any]:
    """AI 文案：用户自己填 key，我们不内置也没有默认 key。

    只写总览一段。老客户端可能还在 body 里传 `scope`，这里不读它 ——
    报告顶层早已不再分条列出各个榜单，按榜逐个点评这条路没有数据可依。
    """

    body = await _json_body(request)
    api_key = request.headers.get("X-API-Key") or str(body.get("api_key") or "")
    if not api_key:
        raise _bad("没有 API Key：请在设置里填一个（本程序不内置 key）", 400)
    report_id = str(body.get("report_id") or "")
    prompt = str(body.get("prompt") or "")
    if not report_id:
        raise _bad("report_id 不能为空")
    report = await get_report(report_id, request)
    from ..render.ai import compose_copy

    #: compose_copy 的约定是「任何失败都抛 ValueError」，由这里翻成人话：
    #: 没装 openai 包、网关不通、key 被拒都是这一类。不接就是 500 + 一句
    #: Internal Server Error —— 用户看不出是 key 错了还是网络断了。
    #: 用 502 而不是 400：这是上游服务的问题，不是用户请求写错了。
    try:
        text = compose_copy(
            report,
            prompt=prompt,
            api_key=api_key,
            base_url=str(body.get("base_url") or ""),
        )
    except ValueError as exc:
        raise _bad(str(exc), 502) from exc
    return {"text": text}


# ------------------------------------------------------------------ 杂项


@router.get("/health")
async def health(request: Request) -> Dict[str, Any]:
    """健康检查。reports 是已有报告的数量，reports_dir 才是目录路径。

    reports 以**磁盘上的 json 为准**，不以索引表为准：索引是后加的旁路，
    老报告（以及索引写失败的那几次）不在表里，但文件在，用户就还能打开。
    indexed 单独给出，用来发现「文件有、索引没有」的漂移。
    """

    data_paths = _paths(request)
    try:
        report_count = len(list(data_paths.reports.glob("*.json")))
    except OSError:  # noqa: BLE001 - 健康检查绝不能因为磁盘问题而 500
        report_count = 0
    try:
        indexed = len(_database(request).list_reports(limit=1000))
    except Exception:  # noqa: BLE001
        indexed = 0
    return {
        "ok": True,
        "version": _version(),
        "data_root": str(data_paths.root),
        "portable": data_paths.portable,
        "reports": report_count,
        "indexed": indexed,
        "reports_dir": str(data_paths.reports),
    }


def _version() -> str:
    from .. import __version__

    return __version__

# ------------------------------------------------------------------ 取舍（plan）

#: 候选包 / plan / 导出三段流水线的接口。设计见 docs/UX-UPGRADE-PLAN.md §1.2：
#: analyze 写 candidates/，select 写 plans/，render（本组的 export）才写 reports/。
#:
#: 为什么导出要重新写一份 reports/<rid>.json：分析时直接产出的那份是全量版本，
#: 用户取舍之后它就不是「最终产物」了。覆盖它才能保证后面所有读
#: reports/<rid>.json 的地方（HTML 导出、历史列表）看到的是同一份。
#:
#: 注意路由顺序：POST /export/reveal 在本文件前面就声明了，所以这里的
#: POST /export/{report_id} 不会把它吃掉 —— FastAPI 按声明顺序匹配。



# ---------------------------------------------------------------- 参数（§1.6）

#: 「我的默认」存在 SQLite 的 meta 表里（db.set_setting）。存一份 key -> value
#: 的扁平字典，而不是另开一张表：就一组设置，用不着为它加 schema 迁移。
DEFAULT_PARAMS_KEY = "params.defaults"


def _params_root(request: Optional[Request] = None) -> Path:
    """参数快照跟候选包放同一个目录（candidates/<rid>/params.json）。"""

    return _paths(request).candidates


def _default_values() -> Dict[str, Any]:
    """全默认的那一组参数（去掉本机路径）。"""

    return dict(params_module.public_values(AnalyzeOptions()))


def _saved_defaults(request: Optional[Request] = None) -> Dict[str, Any]:
    """读「我的默认」。读不出来就当没存过 —— 一份坏 JSON 不该让参数面板打不开。"""

    try:
        stored = _database(request).get_setting(DEFAULT_PARAMS_KEY, {})
    except Exception:  # noqa: BLE001
        return {}
    if not isinstance(stored, Mapping):
        return {}
    known = _default_values()
    return {str(key): value for key, value in stored.items() if str(key) in known}


def _current_params(report_id: str, request: Optional[Request] = None) -> Dict[str, Any]:
    """这份报告当前用的那一组参数。

    优先级：候选包旁边那份快照（这次分析真的用了什么）→ 全默认。快照存的是
    完整的一组而不是只记改动：重新分析时前端要能显示每一个滑块的当前位置，
    缺项会让界面把用户改过的值画回默认值。
    """

    current = _default_values()
    snapshot = candidates_module.read_params(_params_root(request), report_id)
    if not snapshot:
        return current
    for key, value in snapshot.items():
        if key in current:
            current[key] = value
    return current


def _param_payload(current: Mapping[str, Any], saved: Mapping[str, Any]) -> Dict[str, Any]:
    """参数接口的统一响应形状。前端只认这一份，注册表变了也不用改解析。"""

    return {
        "groups": params_module.describe(current),
        "values": dict(current),
        "defaults": _default_values(),
        "saved": dict(saved),
        "levels": params_module.levels(),
        "layers": [
            {"key": key, "label": label, "cost": params_module.LAYER_COST.get(key, 0.0)}
            for key, label in params_module.LAYERS
        ],
        "total": len(params_module.order()),
    }


def _checked_values(payload: Any, known: Mapping[str, Any], *, allow_derived: bool = False) -> Dict[str, Any]:
    """把前端传来的一组值过一遍注册表。认不出的键只警告，不整单作废。

    为什么不直接 params_module.validate 一刀切：界面上可能还留着上一版前端的
    键名（比如换了个字段名），一个陌生键让整次提交 400，用户只会看到「保存失败」
    而不知道该删哪一行。真正的类型/范围错误仍然抛 ParamError —— 那个必须报。
    """

    if not isinstance(payload, Mapping):
        raise _bad("参数要一个对象（key -> value）")
    usable = {str(key): value for key, value in payload.items() if str(key) in known}
    if allow_derived:
        #: 重新分析允许整份快照贴回来：快照里天然带着 filters.drop_bots 这类
        #: 跟着 analyze.drop_bots 走的只读项（params.public_values 不会把它们删掉）。
        #: 把这些项当错误，等于要求调用方自己拆两半 —— 它们本来就是派生值，丢掉最安全。
        specs = params_module.specs()
        usable = {
            key: value
            for key, value in usable.items()
            if not (key in specs and specs[key].derived)
        }
    return params_module.validate(usable)


def _params_form(value: Optional[str]) -> Dict[str, Any]:
    """解析上传时一起带上来的参数 JSON（可选）。

    为什么用 Form 里一个 JSON 字符串而不是一百多个 Form 字段：注册表会随时加
    参数，一条一条列成 Form 字段的话每加一个都得改签名、改前端、改测试；而
    JSON 串让上传页与取舍页共用同一套「key -> value」的形状。
    """
    text = (value or "").strip()
    if not text:
        return {}
    try:
        payload = json.loads(text)
    except ValueError as exc:
        raise _bad("params 必须是一段 JSON：%s" % exc)
    try:
        return _checked_values(payload, _default_values())
    except params_module.ParamError as exc:
        raise _bad(str(exc)) from exc


def _remembered_avatar_zip(report_id: str, request: Optional[Request] = None) -> str:
    """上传时带头像包，它的路径要跟着这份报告走一辈子。

    为什么必须记回来：头像包在 uploads/ 里被改名成 `<report_id>-avatars.zip`，
    而 pipeline 的 `find_avatar_zip` 只在导出文件**同级**的 avatars/ 目录里按
    `group_avatars_<群名>_<群号>_<ts>.zip` 匹配 —— 改名之后永远匹配不上。
    于是任何一次「重新分析」只要 options.avatars_path 是空的，头像就会全丢，
    而且不报错（前端只是把头像换成首字占位），用户点了才知道。

    返回 "" 表示这份报告本来就没有头像包，或者文件已经被清掉了。
    """

    if not _REPORT_ID_RE.match(str(report_id or "")):
        return ""
    target = _paths(request).uploads / (report_id + "-avatars.zip")
    return str(target) if target.exists() else ""


def _with_form_fields(
    options: AnalyzeOptions,
    *,
    use_stopwords: Optional[str],
    auto_select: Optional[str],
    start_ms: int,
    end_ms: int,
    avatars_path: str,
    privacy_mode: Optional[str],
    extra_words: Tuple[str, ...],
) -> AnalyzeOptions:
    """把「这一次上传的物理选择」盖在参数之上。

    顺序有意如此：参数面板里的一组是**默认值**（下次分析还用它们），而这一页上
    显式勾的东西（选哪天、勾了哪份头像包）只对这一次有效 —— 后者必须赢。
    没给的项保持参数里那一份，不会把用户调过的值悄悄复位成默认。
    """
    return replace(
        options,
        use_stopwords=_bool(use_stopwords, options.use_stopwords),
        drop_bots=_bool(auto_select, options.drop_bots),
        start_ms=start_ms or options.start_ms,
        end_ms=end_ms or options.end_ms,
        avatars_path=avatars_path,
        privacy_mode=_privacy_mode(privacy_mode) if privacy_mode else options.privacy_mode,
        extra_words=extra_words or options.extra_words,
    )

@router.get("/params")
async def get_param_schema(request: Request) -> Dict[str, Any]:
    """不带 report_id 时只出注册表 + 我的默认（上传页在分析前就要画控件）。"""

    saved = _saved_defaults(request)
    current = _default_values()
    current.update(saved)
    return _param_payload(current, saved)


@router.get("/params/{report_id}")
async def get_report_params(report_id: str, request: Request) -> Dict[str, Any]:
    """这份报告的参数：注册表 + 它自己的当前值 + 我的默认。"""

    if not _REPORT_ID_RE.match(str(report_id or "")):
        raise _bad("没有这个报告: %s" % report_id, 404)
    known = _report_path(report_id, request).exists() or candidates_module.candidate_dir(
        _params_root(request), report_id
    ).exists()
    if not known:
        raise _bad("没有这个报告: %s" % report_id, 404)
    return _param_payload(_current_params(report_id, request), _saved_defaults(request))


@router.post("/params/defaults")
async def save_param_defaults(request: Request) -> Dict[str, Any]:
    """把一组参数存成「我的默认」。body 只带想改的那些项，服务端按同一套规则校验。

    body: {"values": {...}} 或直接把参数对象放顶层；{"clear": true} 清空。
    """

    body = await _json_body(request)
    if body.get("clear") is True:
        values: Dict[str, Any] = {}
    else:
        payload = body.get("values") if isinstance(body.get("values"), Mapping) else body
        try:
            checked = _checked_values(payload, _default_values())
        except params_module.ParamError as exc:
            raise _bad(str(exc)) from exc
        values = dict(_saved_defaults(request))
        values.update({key: value for key, value in checked.items()})
    try:
        _database(request).set_setting(DEFAULT_PARAMS_KEY, values)
    except Exception as exc:  # noqa: BLE001
        raise _bad("存不下这组默认参数：%s" % exc, 500) from exc
    current = _default_values()
    current.update(values)
    return {"ok": True, "count": len(values), "values": current}


@router.post("/reanalyze/{report_id}")
async def reanalyze(report_id: str, request: Request) -> Dict[str, Any]:
    """带新参数重新分析这份报告。

    body: {"values": {key: value, ...}} —— **只带改动过的项**，没带的沿用这份
    报告当前那一组。服务端自己 diff 出脏集合，再由 params.layers_for 决定重跑
    哪几层；中间结果留在 job.cache 里，下一轮继续复用。
    """

    if not _REPORT_ID_RE.match(str(report_id or "")):
        raise _bad("没有这个报告: %s" % report_id, 404)

    data_paths = _paths(request)
    export_path = data_paths.uploads / (report_id + ".json")
    if not export_path.exists():
        #: 源文件被清理过（用户手动删了 data/uploads），就再也跑不出同样的报告了
        raise _bad("这份报告的源文件已经不在 data/uploads 里了，没法重新分析", 404)

    job = REGISTRY.get(report_id)
    if job is not None and not job.done:
        raise _bad("这份报告正在分析中，等它跑完再改参数")

    body = await _json_body(request)
    payload = body.get("values") if isinstance(body.get("values"), Mapping) else body

    before = _current_params(report_id, request)
    try:
        checked = _checked_values(payload, before, allow_derived=True)
    except params_module.ParamError as exc:
        raise _bad(str(exc)) from exc

    after = dict(before)
    after.update(checked)
    changed = params_module.changed_keys(before, after)
    if not changed:
        #: 一个都没变就不该重跑：用户点两下按钮不该白烧 10 秒
        return {
            "report_id": report_id,
            "stage": "unchanged",
            "message": "参数没有变化，不用重跑",
            "changed": [],
            "layers": [],
            "estimate": 0.0,
            "values": before,
        }

    #: before 是一份完整快照（含 derived 只读项），所以走 apply_snapshot 而不是 apply
    base = params_module.apply_snapshot(AnalyzeOptions(), before)
    options = params_module.apply(base, checked)
    #: 头像包路径不进参数快照（`params.public_values` 特意把它剔掉，本机路径跟着
    #: 报告外流没有意义），所以这里必须自己补回来。不补的后果是「点过一次重新
    #: 分析，头像就永久消失」—— pipeline 找不到头像包时什么都不报，只是产出空头像。
    #: 只认这份报告上传时那一份（uploads/<rid>-avatars.zip），用户后来换头像包要
    #: 重新上传，不能靠路径猜测去捞别人的。
    options = replace(options, avatars_path=_remembered_avatar_zip(report_id, request))
    layers = params_module.layers_for(changed)
    estimate = params_module.estimate_seconds(layers)

    #: 复用同一个 job：SSE 不用重连，前端那根进度条接着跑就行。中间结果留在
    #: job.cache 上，所以第二次改参数只重跑真正脏的那几层。
    cache = job.cache if job is not None and job.cache is not None else RunCache()
    cache.prepare(layers)
    cache.report_id = report_id
    if job is not None:
        job.cache = cache
    else:
        job = REGISTRY.create(report_id)
        job.cache = cache

    #: 参数快照在**起任务前**写：任务一跑完前端就可能立刻读 /api/params/{id}，
    #: 那时快照必须已经是这一轮的。写失败只记日志（跟候选包同一级别）。
    try:
        candidates_module.write_params(
            data_paths.candidates, report_id, params_module.public_values(options)
        )
    except OSError:
        try:
            log_module.get("api").exception("参数快照 %s 落盘失败", report_id)
        except Exception:  # noqa: BLE001
            pass

    report_path = data_paths.reports / (report_id + ".json")
    start_job(
        report_id,
        str(export_path),
        options,
        str(report_path),
        on_success=lambda result: (
            _write_candidates(result, request),
            _write_persons(result, request),
            _index_report(result.report, report_id, result.json_path, result.json_bytes, request),
        ),
        cache=cache,
        job=job,
    )

    return {
        "report_id": report_id,
        "stage": "queued",
        "changed": list(changed),
        "layers": list(layers),
        "estimate": estimate,
        "values": params_module.public_values(options),
    }

def _load_candidates(report_id: str, request: Optional[Request] = None) -> Dict[str, Any]:
    """读候选包；找不到 404。"""

    if not _REPORT_ID_RE.match(str(report_id or "")):
        raise _bad("没有这个报告: %s" % report_id, 404)
    native = _native_snapshot(report_id, request)
    if native is not None:
        return analysis_report(native, top=200)
    try:
        return candidates_module.read_candidate(_paths(request).candidates, report_id)
    except FileNotFoundError as exc:
        raise _bad("没有这份候选包（可能已删除，或还没分析完）: %s" % report_id, 404) from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise _bad("候选包损坏: %s" % report_id, 500) from exc


# ---------------------------------------------------------------- 个人页寻址（I-3）

#: 「我的默认」参数之外的第二组设置：个人页用哪一档寻址，以及 hmac 档的密钥。
#: 密钥只存在本机 SQLite，**不进导出包** —— 它就是「包里没有盐」的那一半。
ADDRESS_KEY_SETTING = "persons.addressing"

#: 默认档：明文 QQ 号（小群自己玩，谁都能查谁）。
DEFAULT_ADDRESSING = persons_module.ADDRESS_UIN


def _addressing_choice(request: Optional[Request] = None) -> Dict[str, str]:
    """当前选的寻址档 + 密钥。读不出来就当 uin 档（默认）。"""

    try:
        stored = _database(request).get_setting(ADDRESS_KEY_SETTING, {})
    except Exception:  # noqa: BLE001
        return {"addressing": DEFAULT_ADDRESSING, "hmac_key": ""}
    if not isinstance(stored, Mapping):
        return {"addressing": DEFAULT_ADDRESSING, "hmac_key": ""}
    mode = str(stored.get("addressing") or DEFAULT_ADDRESSING)
    if mode not in persons_module.ADDRESS_MODES:
        mode = DEFAULT_ADDRESSING
    return {"addressing": mode, "hmac_key": str(stored.get("hmac_key") or "")}


def _save_addressing_choice(
    mode: str, hmac_key: str = "", request: Optional[Request] = None
) -> Dict[str, str]:
    """存寻址档。hmac 档第一次用时自动生成一把随机密钥并**复用**它。

    为什么复用而不是每次导出新生成：密钥一换，之前导出的包里那批地址就全
    查不出来了 —— 用户会以为「升级后个人页坏了」。密钥是这份安装的资产。
    """

    if mode not in persons_module.ADDRESS_MODES:
        mode = DEFAULT_ADDRESSING
    current = _addressing_choice(request)
    key = str(hmac_key or "").strip()
    if mode == persons_module.ADDRESS_HMAC and not key:
        key = current.get("hmac_key") or ""
    if mode == persons_module.ADDRESS_HMAC and not key:
        key = uuid.uuid4().hex + uuid.uuid4().hex
    if mode != persons_module.ADDRESS_HMAC:
        key = current.get("hmac_key") or ""
    payload = {"addressing": mode, "hmac_key": key}
    try:
        _database(request).set_setting(ADDRESS_KEY_SETTING, payload)
    except Exception:  # noqa: BLE001
        #: 存不进去不影响本次导出 —— 用本次算出来的档位继续。
        try:
            log_module.get("api").exception("个人页寻址档保存失败")
        except Exception:  # noqa: BLE001
            pass
    return payload


def _load_persons(report_id: str, request: Optional[Request] = None) -> Dict[str, Any]:
    """读个人切片；没有就按当前报告**现建一份**并落盘。

    为什么允许现建：老报告（切片功能上线前分析的那些）候选包目录里没有
    persons.json，让它们直接 404 等于「升级完旧报告的个人页全废」。现建一次
    是 0.28 秒的纯筛，比让用户重新分析 20 秒划算得多。
    """

    if not _REPORT_ID_RE.match(str(report_id or "")):
        raise _bad("没有这个报告: %s" % report_id, 404)
    choice = _addressing_choice(request)
    native = _native_snapshot(report_id, request)
    if native is not None:
        return analysis_persons(native, address=choice["addressing"], hmac_key=choice["hmac_key"])
    data_paths = _paths(request)
    cached = persons_module.read_persons(data_paths.candidates, report_id)
    #: 缓存只有在**档位一致**时才能用：用户把寻址从 uin 换成 hmac 之后，盘上
    #: 那份还是明文地址的旧切片，直接发出去等于「选了加密但没加密」。
    #: shape 那一条是「老切片要重建一次」：热力图字段是本轮才加的，盘上那份
    #: 没有它。重建是 0.28 秒的纯筛，比重算分析便宜得多；重建之后缓存里就有
    #: 了（哪怕是空 dict），不会每次都重建。
    if (
        isinstance(cached, dict)
        and cached.get("version") == persons_module.VERSION
        and persons_module.addressing_of_report(cached) == choice["addressing"]
        and isinstance(cached.get("shape"), dict)
    ):
        return cached

    report = _load_report(report_id, request)
    #: 台账是分析期的产物，不会因为换寻址档或改 plan 而变 —— 它比切片活得久。
    #: 没有台账只有两种可能：这份报告是在台账功能之前分析的（重分析一次就有），
    #: 或者台账文件被删了。两种都不该拿「0 项」冒充「这个人在这些项上都是 0」，
    #: 所以如实回 424，让前端去说「这份报告还没算个人页，重新分析一次」。
    ledger = ledger_module.read_ledger(data_paths.candidates, report_id)
    if ledger is None:
        raise _bad("这份报告还没算过个人页（缺台账），重新分析一次即可", 424)
    #: 作息向量可以缺：老报告的切片功能早于它，读不到就当没有 —— 个人页少
    #: 一张热力图，其余 165 项照常。它不该像台账那样把整页拒成 424。
    shape = ledger_module.read_shape(data_paths.candidates, report_id) or {}
    try:
        payload = persons_module.build_persons(
            report,
            ledger,
            address=choice["addressing"],
            hmac_key=choice["hmac_key"],
            shape=shape,
        )
    except (ValueError, TypeError) as exc:
        raise _bad("这份报告切不出个人页：%s" % exc, 500) from exc
    try:
        persons_module.write_persons(data_paths.candidates, report_id, payload)
    except OSError:
        #: 落盘失败不影响本次返回 —— 用户要的是卡片，不是缓存文件。
        try:
            log_module.get("api").exception("个人切片 %s 落盘失败", report_id)
        except Exception:  # noqa: BLE001
            pass
    return payload


#: 寻址档的两条路由必须排在 /persons/{report_id} 之前 ——
#: 否则 "addressing" 会被当成一个报告号吃掉（路由按声明顺序匹配）。
@router.get("/persons/addressing")
async def read_addressing(request: Request) -> Dict[str, Any]:
    """个人页寻址档（设置页与导出前都用它显示当前选的是哪一档）。"""

    choice = _addressing_choice(request)
    return {
        "addressing": choice["addressing"],
        "modes": list(persons_module.ADDRESS_MODES),
        "has_key": bool(choice["hmac_key"]),
    }


@router.post("/persons/addressing")
async def write_addressing(request: Request) -> Dict[str, Any]:
    """改个人页寻址档。hmac 档第一次开启时自动生成密钥并复用。"""

    body = await _json_body(request)
    mode = str((body.get("addressing") if isinstance(body, Mapping) else "") or "").strip()
    if mode not in persons_module.ADDRESS_MODES:
        raise _bad("寻址方式只能是 %s 之一" % " / ".join(persons_module.ADDRESS_MODES), 400)
    saved = _save_addressing_choice(mode, request=request)
    return {
        "addressing": saved["addressing"],
        "modes": list(persons_module.ADDRESS_MODES),
        "has_key": bool(saved["hmac_key"]),
    }


@router.get("/persons/{report_id}")
async def list_persons(report_id: str, request: Request) -> Dict[str, Any]:
    """这份报告有哪些人的个人页，以及怎么寻址。

    只回「地址 + 名字 + 条数」，不回格子：2000 人的完整列式是 270 KB，
    而列表页只需要一个可点的名单。点进去再按地址拉单卡。
    """

    payload = _load_persons(report_id, request)
    return {
        "report_id": str(payload.get("report_id") or report_id),
        "addressing": str(payload.get("addressing") or ""),
        "count": int(payload.get("count") or 0),
        "group": payload.get("group") or {},
        "persons": persons_module.list_persons(payload),
    }


#: group-items 必须排在 /persons/{report_id}/{address} 之前 —— 否则
#: "group-items" 会被当成一个人的地址吃掉（路由按声明顺序匹配）。
@router.get("/persons/{report_id}/group-items")
async def get_group_items(report_id: str, request: Request) -> Dict[str, Any]:
    """群级项（42 项）：个人页里那一截「你在群里的位置」。

    这些项没有个人维度（发言基尼、群活跃曲线），但少了它们，个人页就只剩
    「我的数字」而没有「这数字放在哪个群里」。原样回报告块里的 payload，
    不做任何再加工 —— 同一份数据在两个页面由同一份代码解释。
    """

    payload = _load_persons(report_id, request)
    return {
        "report_id": str(payload.get("report_id") or report_id),
        "group": payload.get("group") or {},
        "items": payload.get("group_items") if isinstance(payload.get("group_items"), Mapping) else {},
    }


@router.get("/persons/{report_id}/{address}")
async def get_person(report_id: str, address: str, request: Request) -> Dict[str, Any]:
    """一个人的个人卡。

    地址三档都认（明文 uin / 假名 key / hmac 摘要），见 persons.find_person：
    寻址档会随隐私档变，让「查不到」只发生在「真的没有这个人」。
    """

    payload = _load_persons(report_id, request)
    card = persons_module.person_cells(payload, address)
    if card is None:
        raise _bad("这份报告里没有这个人: %s" % address, 404)
    return {
        "report_id": str(payload.get("report_id") or report_id),
        "addressing": str(payload.get("addressing") or ""),
        "group": payload.get("group") or {},
        "person": card["person"],
        "items": card["items"],
        "cells": card["cells"],
        #: 作息向量（24 小时 + 7 天）。老报告没有这一段就回空对象 —— 前端整块
        #: 不画热力图，其余 165 格照常。
        "shape": card.get("shape") or {},
        "group_items": (
            payload.get("group_items") if isinstance(payload.get("group_items"), Mapping) else {}
        ),
    }


@router.post("/persons/{report_id}/lookup")
async def lookup_person(report_id: str, request: Request) -> Dict[str, Any]:
    """用 **QQ 号** 查个人卡。

    为什么要这个路由，而不是让前端直接拼地址：
    hmac 档下地址是 hmac_sha256(key, uin)[:16]，密钥在服务端（本机 SQLite）。
    把密钥发给浏览器等于把它写进 HTML，那这档加密就白做了。所以前端只提交
    「我输入的号码」，换算在这里发生。

    uin 档下这个路由是等价的（地址就是号码本身），但**仍然推荐走它**：
    一份报告的档位可能被用户在设置里改过，前端不该自己判断该拼什么。
    """

    if not _REPORT_ID_RE.match(str(report_id or "")):
        raise _bad("没有这个报告: %s" % report_id, 404)
    body = await _json_body(request)
    raw = body.get("uin") if isinstance(body, Mapping) else None
    token = str(raw or "").strip()
    if not token:
        raise _bad("要查谁？给一个 QQ 号", 400)

    payload = _load_persons(report_id, request)
    mode = persons_module.addressing_of_report(payload)
    if mode == persons_module.ADDRESS_KEY:
        #: 匿名档没有 uin 可言，号码换算不出任何地址 —— 如实说，不要装作查了。
        raise _bad("这份报告是匿名档，个人页只能按名字查，QQ 号查不了", 400)
    key = _addressing_choice(request).get("hmac_key") or ""
    try:
        address = persons_module.address_for_input(token, "", address=mode, hmac_key=key)
    except ValueError as exc:
        raise _bad(str(exc), 500) from exc
    card = persons_module.person_cells(payload, address)
    if card is None:
        raise _bad("这份报告里没有这个人: %s" % token, 404)
    return {
        "report_id": str(payload.get("report_id") or report_id),
        "addressing": mode,
        "address": address,
        "group": payload.get("group") or {},
        "person": card["person"],
        "items": card["items"],
        "cells": card["cells"],
        "shape": card.get("shape") or {},
        "group_items": (
            payload.get("group_items") if isinstance(payload.get("group_items"), Mapping) else {}
        ),
    }


@router.get("/candidates/{report_id}")
async def get_candidates(report_id: str, request: Request) -> Dict[str, Any]:
    """取舍界面的素材：榜单 200 行、热词全量、头像名（图片另走 /api/avatar）。

    返回的就是候选包本身 —— 它与正式报告同形，前端一套类型能用两次。
    """

    return _load_candidates(report_id, request)


@router.get("/blocks")
async def get_blocks() -> Dict[str, Any]:
    """分析项目录：207 项的域 / 名称 / 原语 / 默认开关。

    取舍页只靠这一份渲染，前端不硬编码任何分析项 —— 加一项只改
    app/core/insights/meta.py 与对应域模块，接口自动跟上。
    """

    return blocks_module.describe()

@router.get("/plan/{report_id}")
async def get_plan(report_id: str, request: Request) -> Dict[str, Any]:
    """读取舍方案。没有 plan 不算错误（用户还没改过任何东西），返回 null。"""

    if not _REPORT_ID_RE.match(str(report_id or "")):
        raise _bad("没有这个报告: %s" % report_id, 404)
    if _native_snapshot(report_id, request) is not None:
        try:
            plan = plan_store.read(_paths(request).plans, report_id)
        except (OSError, ValueError):
            raise _bad("保存的版面无法读取；原文件已保留，请修复后重试", 409) from None
        return {"report_id": report_id, "plan": plan}
    plan = plans_module.read_plan(_paths(request).plans, report_id)
    return {"report_id": report_id, "plan": plan}


@router.post("/plan/{report_id}")
async def save_plan(report_id: str, request: Request) -> Dict[str, Any]:
    """保存版式方案。编辑器每改一次就调一次，所以这里是**幂等整体覆盖**。

    请求体可以是 {"plan": {...}}，也可以直接是一份 plan。传 null 等于清空
    （删掉 plan 文件，回到主题的默认版式）。

    这里只做两件事：把 plan 收成规范形状，并确认它记着的主题真的装着 ——
    认不出的结构由 app/render/layout.py 的 normalize_plan 丢掉，**不报错**；
    plan 是用户可手改的文件，一份写坏的 plan 不该让保存按钮报红。
    """

    if not _REPORT_ID_RE.match(str(report_id or "")):
        raise _bad("没有这个报告: %s" % report_id, 404)
    body = await _json_body(request)
    payload: object = body.get("plan") if "plan" in body else body

    plans_root = _paths(request).plans
    if _native_snapshot(report_id, request) is not None:
        try:
            current = plan_store.read(plans_root, report_id)
        except (OSError, ValueError):
            raise _bad("保存的版面无法读取；原文件已保留，请修复后重试", 409) from None
        if current is not None and current.get("version") == 5 and not (
            isinstance(payload, Mapping) and payload.get("version") == 5
        ):
            raise _bad("此版面使用新版输出引用，请通过新版版面 API 修改", 409)
    if payload is None:
        plans_module.remove_plan(plans_root, report_id)
        return {
            "ok": True,
            "report_id": report_id,
            "plan": plans_module.empty_plan(),
            "path": "",
        }

    theme_id = plans_module.plan_theme(payload if isinstance(payload, Mapping) else None)
    plan = _normalize_editor_plan(payload, theme_id, report_id, request)
    #: 主题必须是装着的：plan 里记一个不存在的主题，导出时会 503，而用户那时
    #: 已经离开编辑器了 —— 报错要报在还能改的地方。
    wanted = plans_module.plan_theme(plan)
    if wanted:
        try:
            templates_module.template_dir(wanted)
        except templates_module.TemplateError as exc:
            raise _bad(str(exc), 400) from exc
    path = plans_module.write_plan(plans_root, report_id, plan)
    return {"ok": True, "report_id": report_id, "plan": plan, "path": str(path)}


def _inline_avatars(
    report: Mapping[str, Any],
    report_id: str,
    request: Optional[Request] = None,
) -> Dict[str, Any]:
    """把候选包里的头像文件名换回 data URI。

    候选包的 avatars 是 {uin: "a0001.webp"}（浏览器按需拿、能缓存）；导出的报告
    必须是自包含的，所以这里读回文件再 base64 一遍。同一张头像只读一次。
    """

    mapping = report.get("avatars")
    if not isinstance(mapping, dict) or not mapping:
        return dict(report)

    root = _paths(request).candidates
    cache: Dict[str, str] = {}
    inline: Dict[str, str] = {}
    for key, value in mapping.items():
        name = str(value or "")
        if _UIN_ONLY_RE.match(name):
            #: 接口档：值是裸 uin 而不是文件名。这里刻意不下载、不内联 ——
            #: 单文件 HTML 的定案是「头像由 /api/avatar 现取，取不到就用昵称首字」，
            #: 内联 222 张头像会给报告再加 814 KB，换来的却只是离线也能看到头像。
            inline[str(key)] = name
            continue
        uri = cache.get(name)
        if uri is None:
            uri = ""
            path = candidates_module.avatar_path(root, report_id, name) if name else None
            if path is not None and path.is_file():
                try:
                    data = path.read_bytes()
                except OSError:
                    data = b""
                if data:
                    uri = "data:image/webp;base64," + base64.b64encode(data).decode("ascii")
            cache[name] = uri
        if uri:
            inline[str(key)] = uri

    out = dict(report)
    out["avatars"] = inline
    return out


def _finalize_meta(report: Mapping[str, Any]) -> Dict[str, Any]:
    """把候选包专属的 meta 标记摘掉，换成最终口径。

    候选包的 meta 里有两个只对取舍界面有意义的键：candidate（这是候选包）与
    candidateTopN（榜里留了多少行）。最终报告不能带着它们 —— 别的程序看到
    candidate=true 会以为手上是一份半成品；而 top_n 必须换成真实行数，否则
    meta 会声称「只保留 10 行」而实际有 200 行。
    """

    meta = report.get("meta")
    if not isinstance(meta, dict):
        return dict(report)
    out = dict(meta)
    top_n = out.pop("candidateTopN", None)
    out.pop("candidate", None)
    if isinstance(top_n, int) and top_n > 0:
        out["top_n"] = top_n
    result = dict(report)
    result["meta"] = out
    return result


#: 「plan 没指定，读盘上那份」的哨兵。用它而不是 None，是因为 None
#: 本身有含义（「这次不套任何改动」），两者不能混成一个默认值。
_PLAN_FROM_DISK: Any = object()


def _build_final_report(
    report_id: str,
    request: Optional[Request] = None,
    plan: Any = _PLAN_FROM_DISK,
    avatars: bool = True,
) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """把候选包整理成最终报告（不写盘），并把用到的 plan 一起带回来。

    三段里的第三段。返回 (报告, plan)：plan 原样带回是为了让渲染用**同一份**
    版式 —— 两处各读一次盘上的 plan，读到不同版本的话，导出的报告 JSON 与导出的
    HTML 会显示不同的内容。

    ``plan`` 三种传法：

    * 不传（哨兵 ``_PLAN_FROM_DISK``）→ 按盘上那份 plan 走。导出走这条，因为
      「导出」的语义就是「把已经存下来的版式落成成品」。
    * 显式传 ``None`` → 不套任何改动（就是主题的默认版式）。
    * 传一个 Mapping → 用这一份。**预览走这条**：用户在编辑器里改的东西还没保存，
      预览必须反映屏幕上那一份，绝不能悄悄读盘上的旧 plan。

    avatars 为假时跳过内联头像。**结构接口（/api/layout）走这条**：它只回版面
    结构，一个 base64 头像都用不上，而内联两百多张要多读两百多个文件 —— 那是
    每次拖拽都要付的成本。要出画面的那条（/preview、两个导出）必须内联。

    **这个函数不动数据。** 报告里有什么分析项就是什么 —— 哪一项画进报告是主题的
    事（见 app/render/layout.py），不是这里筛的。
    """

    report = _load_candidates(report_id, request)
    if plan is _PLAN_FROM_DISK:
        plan = plans_module.read_plan(_paths(request).plans, report_id)
    if avatars:
        report = _inline_avatars(report, report_id, request)
    report = _finalize_meta(report)
    return report, plan


def _build_layout(
    report: Mapping[str, Any],
    plan: Optional[Mapping[str, Any]],
    template_id: str,
    viewport: str = layout_module.VIEWPORT_DECK,
) -> Dict[str, Any]:
    """按主题清单把报告解成一棵可渲染的屏树（layout.build 的返回值）。

    这是「主题说了算」的落点：清单声明有哪些模块、默认版式怎么排，plan 记着用户
    改了什么，两者一合就是最终画面。前端与后端不再各写一份解析 —— 解析只有这一份。

    ``viewport`` 决定舞台看不看得到滚动条：编辑器里的两条接口（/layout、
    /preview）传 ``flat``，成品与导出用默认的 ``deck``。主题在 ``flat`` 下必须
    让出滚动 —— 编辑器要能滚、能跳屏、能拖到第 87 屏，主题接管推进就没有落点。

    主题清单本身坏掉（缺 defaultPlan、formatVersion 不对）时抛 LayoutError，
    由接口层翻 503：那是「主题没装好」，不是用户请求错。
    """

    manifest = templates_module.read_manifest(templates_module.template_dir(template_id))
    items, order = blocks_module.items_and_order(report)
    return layout_module.build(manifest, plan, items, order, viewport)


def _write_final_report(
    report_id: str, report: Mapping[str, Any], request: Optional[Request] = None
) -> Tuple[Path, str]:
    """把最终报告写到 reports/<rid>.json（原子写），返回 (路径, 文本)。

    **盘优先**的读接口（_load_report）就是靠这一步：导出之后 GET /api/report
    必须跟着变，不能还读内存里那份分析期的全量报告。
    """

    text = json.dumps(report, ensure_ascii=False, separators=(",", ":"))
    target = _report_path(report_id, request)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_name(target.name + ".tmp")
        temp.write_text(text, encoding="utf-8")
        os.replace(temp, target)
    except OSError as exc:
        raise _bad("导出写盘失败：%s" % exc, 500) from exc
    return target, text


def _export_summary(report_id: str, target: Path, text: str, report: Mapping[str, Any]) -> Dict[str, Any]:
    blocks = report.get("blocks")
    meta = report.get("meta")
    return {
        "ok": True,
        "report_id": report_id,
        "path": str(target),
        "bytes": len(text.encode("utf-8")),
        "topN": int(meta.get("top_n") or 0) if isinstance(meta, dict) else 0,
        #: 报告里一共有多少个分析项（不是「画出来几个」—— 画几个由主题决定）。
        "items": len(blocks.get("items") or {}) if isinstance(blocks, dict) else 0,
    }


@router.post("/export/{report_id}")
async def export_plan(report_id: str, request: Request) -> Dict[str, Any]:
    """把候选包整理成最终报告，落到 reports/<rid>.json。

    这是三段里的第三段。与 POST /report/{id}/export 不同：那个是「把已经渲染好
    的报告导成 HTML / PNG」，这个是「把候选包定稿成这份报告」。
    """

    if not _REPORT_ID_RE.match(str(report_id or "")):
        raise _bad("没有这个报告: %s" % report_id, 404)

    snapshot = _native_snapshot(report_id, request)
    if snapshot is not None:
        target = analysis_store.analysis_path(_paths(request).analyses, report_id)
        return {"report_id": report_id, "path": str(target), "bytes": target.stat().st_size,
                "items": len(snapshot["measures"]), "topN": 0, "immutable": True}
    report, _plan = _build_final_report(report_id, request)
    target, text = _write_final_report(report_id, report, request)
    #: 个人切片跟着这份最终报告重建：plan 删掉的榜 / 分析项，个人页里也不该再有。
    #: 台账不跟着 plan 走 —— 它记的是「我在这项上是什么值」，不是「这一屏要不要展示」。
    ledger = ledger_module.read_ledger(_paths(request).candidates, report_id)
    shape = ledger_module.read_shape(_paths(request).candidates, report_id) or {}
    _write_persons_payload(report, report_id, ledger, request, shape)
    return _export_summary(report_id, target, text, report)


@router.get("/templates")
async def list_templates(request: Request) -> Dict[str, Any]:
    """可用的报告模板（前端「选模板」下拉用）。

    读不出 manifest 的模板目录会被跳过 —— 一个坏模板不该让整个列表 500，也不该
    出现在下拉里让用户点进去看白屏。
    """

    rows = templates_module.list_templates()
    default = rows[0]["id"] if rows else ""
    return {"templates": rows, "default": default}


@router.get("/templates/{template_id}")
async def template_detail(template_id: str) -> Dict[str, Any]:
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


def _public_instance(instance: Mapping[str, Any], items: Mapping[str, Any]) -> Dict[str, Any]:
    """把屏树里的一个模块实例换成编辑器认的形状。

    与 build() 的实例只差一处：**payload 换成 outline**。整份 payload 动辄几百行
    （词云 200 行、榜单 200 行），编辑器一次要拉几十屏，原样回会把响应撑到几 MB；
    它真正需要的只是「这个实例画了哪几行、每行叫什么」，好画齿轮面板的勾选表。

    数值一个都不回 —— 编辑器改不了数值（R6），回了只会诱使前端去显示它。
    """

    source_ref = instance.get("sourceRef")
    if isinstance(source_ref, Mapping):
        source = str(source_ref.get("itemId") or "") + "::" + str(source_ref.get("outputId") or "main")
    else:
        source = str(instance.get("source") or "")
    item = items.get(source)
    prim = ""
    outline: Dict[str, Any] = {"slot": "", "count": 0, "rows": []}
    if isinstance(source_ref, Mapping) and isinstance(instance.get("payload"), Mapping):
        ref = source_ref
        prim = ITEMS_BY_ID[ref["itemId"]].outputs[ref["outputId"]].prim
        outline = values_module.outline(instance["payload"], prim)
    elif isinstance(item, Mapping):
        prim = str(item.get("prim") or "")
        outline = values_module.outline(
            values_module.apply(item.get("payload"), prim, instance.get("ops")), prim
        )
    return {
        "module": str(instance.get("module") or ""),
        "tier": str(instance.get("tier") or ""),
        "source": source,
        **({"sourceRef": instance["sourceRef"]} if "sourceRef" in instance else {}),
        "prim": prim,
        "ops": instance.get("ops") or {},
        "options": instance.get("options") or {},
        "outline": outline,
    }


def _public_scene(scene: Mapping[str, Any], items: Mapping[str, Any]) -> Dict[str, Any]:
    """屏树里的一屏，换成编辑器认的形状（background 与 modules 都过一遍）。"""

    background = scene.get("background")
    modules = scene.get("modules")
    return {
        "id": str(scene.get("id") or ""),
        "no": str(scene.get("no") or ""),
        "index": int(scene.get("index") or 0),
        "tier": str(scene.get("tier") or ""),
        "motion": dict(scene.get("motion") or {}),
        #: 这两项是给编辑器物化（插屏 / 删屏 / 拖排序）用的：屏树已经压平，
        #: 不给分段 id 就还原不出原来的分段。主题画图不看它们。
        "group": str(scene.get("group") or ""),
        "groupBoundary": str(scene.get("groupBoundary") or ""),
        "background": dict(background) if isinstance(background, Mapping) else None,
        "modules": [
            _public_instance(row, items)
            for row in (modules if isinstance(modules, list) else [])
            if isinstance(row, Mapping)
        ],
    }


@router.post("/layout/{report_id}")
async def read_layout(report_id: str, request: Request, template: str = Query("")) -> Dict[str, Any]:
    """把「当前这份 plan 会画成什么样」解成 JSON，**不渲染 HTML、不落盘**。

    与 POST /preview/{id}/html 的分工：那个给的是成品画面（iframe 里那一张），
    这个给的是画面背后的结构 —— 有哪几屏、每屏用哪些模块、每个模块画的是哪一项
    分析项、它内部有哪几行。编辑器左栏的屏卡、悬停齿轮面板、拖拽落点判定全读它。

    之所以合在一条接口里同时回 capabilities：编辑器每改一次都要同时刷新「结构」
    与「这个模块能改什么」，拆两条等于每次改动多一轮往返。

    body: {"plan": {...} | null, "template": "ring"}；两个键都可缺，语义与
    /preview 完全一致（缺 plan 键 = 读盘上那份，plan 为 null = 不套任何改动）。
    """

    if not _REPORT_ID_RE.match(str(report_id or "")):
        raise _bad("没有这个报告: %s" % report_id, 404)

    body = await _json_body(request)
    if "plan" in body:
        payload = body.get("plan")
        if payload is None:
            plan: Optional[Dict[str, Any]] = None
        else:
            theme_id = plans_module.plan_theme(payload if isinstance(payload, Mapping) else None)
            plan = _normalize_editor_plan(payload, theme_id, report_id, request)
    else:
        plan = plans_module.read_plan(_paths(request).plans, report_id)

    wanted = (
        str(body.get("template") or "").strip()
        or str(template or "").strip()
        or plans_module.plan_theme(plan)
    )
    try:
        if not wanted:
            wanted = templates_module.default_template()
        snapshot = _native_snapshot(report_id, request)
        if snapshot is not None:
            report = analysis_report(snapshot)
            _manifest, native_layout = _native_layout(snapshot, plan, wanted, viewport="flat")
            layout = legacy_scene(native_layout)
        else:
            report, plan = _build_final_report(report_id, request, plan, avatars=False)
            layout = _build_layout(report, plan, wanted, layout_module.VIEWPORT_FLAT)
    except layout_module.LayoutError as exc:
        raise _bad("主题的版式解析不出来：%s" % exc, 503) from exc
    except templates_module.TemplateError as exc:
        raise _bad("主题解析不出来：%s" % exc, 503) from exc

    items, _order = blocks_module.items_and_order(report)
    return {
        "report_id": report_id,
        "theme": layout["theme"],
        "mode": layout["mode"],
        "standard": layout["standard"],
        "motion": layout["motion"],
        "viewport": layout["viewport"],
        "scenes": [_public_scene(scene, items) for scene in layout["scenes"]],
        "issues": layout["issues"],
        "capabilities": values_module.capabilities(),
        "plan": plan,
    }


@router.post("/preview/{report_id}/html")
async def preview_plan_html(
    report_id: str,
    request: Request,
    template: str = Query(""),
) -> Response:
    """按**请求里带的**版式渲染一份 HTML，只为预览，不落盘。

    与 POST /export/{id}/html 的三点不同（每一点都是刻意为之）：

    * **不读盘上的 plan**：取舍页上改的东西还没保存，预览必须反映屏幕上那一份。
      所以 plan 从请求体来，缺了才退回读盘。
    * **不写 reports/<rid>.json**：预览一秒钟可能跑几次，写盘就等于每敲一下
      键盘就把报告的「最终形态」改一次。导出才是定稿。
    * **不写 data/exports/**：返回值就是 HTML 本身，前端塞进 iframe。

    body: {"plan": {...} | null, "template": "emoji"}；两个键都可缺。
    """

    if not _REPORT_ID_RE.match(str(report_id or "")):
        raise _bad("没有这个报告: %s" % report_id, 404)

    body = await _json_body(request)

    #: plan 走一遍与保存时**同一套**规范化，否则预览会显示一个「存下来就变了」的
    #: 结果 —— 用户会以为是渲染 bug。
    plans_root = _paths(request).plans
    if "plan" in body:
        payload = body.get("plan")
        if payload is None:
            plan: Optional[Dict[str, Any]] = None
        else:
            theme_id = plans_module.plan_theme(
                payload if isinstance(payload, Mapping) else None
            )
            plan = _normalize_editor_plan(payload, theme_id, report_id, request)
    else:
        plan = plans_module.read_plan(plans_root, report_id)

    wanted = (
        str(body.get("template") or "").strip()
        or str(template or "").strip()
        or plans_module.plan_theme(plan)
    )
    try:
        if not wanted:
            wanted = templates_module.default_template()
        snapshot = _native_snapshot(report_id, request)
        if snapshot is not None:
            manifest, resolved = _native_layout(snapshot, plan, wanted, viewport="flat")
            from .analysis import inline_avatars
            html = render_analysis(snapshot, resolved, manifest_version=manifest["formatVersion"],
                                   avatars=inline_avatars(request, snapshot))
        else:
            report, plan = _build_final_report(report_id, request, plan)
            resolved = _build_layout(report, plan, wanted, layout_module.VIEWPORT_FLAT)
            html = templates_module.render(wanted, report, resolved)
    except layout_module.LayoutError as exc:
        raise _bad("主题的版式解析不出来：%s" % exc, 503) from exc
    except templates_module.TemplateError as exc:
        raise _bad("模板渲染不出来：%s" % exc, 503) from exc

    #: 预览是要随时变的，任何一层缓存都会让用户看到上一版。
    return Response(
        content=html.encode("utf-8"),
        media_type="text/html; charset=utf-8",
        headers={"Cache-Control": "no-store, max-age=0"},
    )


@router.post("/export/{report_id}/html")
async def export_plan_html(
    report_id: str,
    request: Request,
    template: str = Query(""),
    name: str = Query(""),
) -> Dict[str, Any]:
    """按版式渲染出一份**单文件 HTML**，写到 data/exports/。

    与 POST /export/{id} 的区别：那条只写 reports/<rid>.json（给网页版报告页
    读），这条额外产出一份能拷走、能 file:// 直开的成品。两条都写 reports/<rid>.json，
    因为「导出了成品」就等于「这份报告的最终形态确定了」。

    单文件里三样东西被内联掉：模板的 css/js（否则拷出去就散架）、报告数据、
    头像（data URI）。plan 也一起内联 —— 模板渲染时会再套一次，保证 HTML 里
    的榜序/标题与导出的 JSON 逐格一致。
    """

    if not _REPORT_ID_RE.match(str(report_id or "")):
        raise _bad("没有这个报告: %s" % report_id, 404)

    snapshot = _native_snapshot(report_id, request)
    if snapshot is not None:
        record = _native_html_export(report_id, request, template, name)
        target = analysis_store.analysis_path(_paths(request).analyses, report_id)
        return dict(record, report_id=report_id, path=str(target), bytes=target.stat().st_size,
                    items=len(snapshot["measures"]), topN=0, immutable=True,
                    htmlPath=record["path"], htmlDir=str(Path(record["path"]).parent), htmlBytes=record["bytes"])
    report, plan = _build_final_report(report_id, request)
    target, text = _write_final_report(report_id, report, request)

    #: 主题优先级：本次请求显式传的 > plan 里记着的 > 默认主题。plan 里那一份是
    #: 用户在编辑器里选过的，导出时不该被悄悄换掉。
    wanted = str(template or "").strip() or plans_module.plan_theme(plan)
    try:
        if not wanted:
            wanted = templates_module.default_template()
        resolved = _build_layout(report, plan, wanted)
        html = templates_module.render(wanted, report, resolved)
    except layout_module.LayoutError as exc:
        raise _bad("主题的版式解析不出来：%s" % exc, 503) from exc
    except templates_module.TemplateError as exc:
        #: 模板缺失/损坏/锚点对不上：这是「没装好」，不是用户请求错，用 503
        raise _bad("模板渲染不出来：%s" % exc, 503) from exc

    data = html.encode("utf-8")
    if not name:
        meta = report.get("meta")
        group = str(meta.get("group") or "") if isinstance(meta, dict) else ""
        name = ("%s-%s" % (group, wanted)).strip("-")
    try:
        path = exports_module.write_export(
            _paths(request).exports, report_id, name, ".html", data
        )
    except ValueError as exc:
        raise _bad(str(exc)) from exc
    except OSError as exc:
        raise _bad("导出写盘失败：%s" % exc, 500) from exc

    summary = _export_summary(report_id, target, text, report)
    summary.update(
        {
            "template": wanted,
            "name": path.name,
            "htmlPath": str(path),
            "htmlDir": str(path.parent),
            "htmlBytes": len(data),
        }
    )
    return summary

