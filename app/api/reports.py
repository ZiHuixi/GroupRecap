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
* GET  /api/candidates/{id}        取舍界面的素材（候选包原样返回）
* GET  /api/plan/{id}              读取舍方案（没有就返回 null）
* POST /api/plan/{id}              保存取舍方案（幂等整体覆盖）
* POST /api/export/{id}            按取舍渲染出最终报告，写 reports/<id>.json
* GET  /api/report/{id}/words      热词（给「拼词微调」面板用）
* POST /api/report/{id}/words/merge  手工合并两个词
* GET  /api/themes                 主题列表
* POST /api/ai/copy                AI 文案（用户自填 key）
* GET  /api/health                 健康检查（桌面壳用它判断服务起来了没）
* GET  /api/alive                  前端心跳（桌面壳据此判断窗口还开着没）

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
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response, StreamingResponse

from ..infra import db as db_module
from ..infra import heartbeat
from ..infra import log as log_module
from ..infra import paths as paths_module
from ..ingest.privacy import MODE_FIELDS
from ..pipeline import AnalysisResult, AnalyzeOptions, new_report_id, run_analysis
from ..render import candidates as candidates_module
from ..render import exports as exports_module
from ..render import plans as plans_module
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
) -> Dict[str, Any]:
    """收下导出文件，起一个后台分析任务。"""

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
    options = AnalyzeOptions(
        use_stopwords=_bool(use_stopwords, True),
        drop_bots=auto,
        start_ms=start_ms,
        end_ms=end_ms,
        avatars_path=avatar_path,
        title="",
        privacy_mode=mode,
        extra_words=_lexicon_words(request),
    )
    #: ai_enabled 有意不在分析期预生成文案：模型调用按次计费，而用户可能只是想看数字。
    #: 真正的消费点在 POST /api/ai/copy —— 前端在报告页按需请求一次（带 X-API-Key），
    #: 失败就降级成「不显示 AI 段落」，不影响报告本身。
    _ = _bool(ai_enabled, False)
    report_path = data_paths.reports / (report_id + ".json")
    start_job(
        report_id,
        str(export_path),
        options,
        str(report_path),
        on_success=lambda result: (
            _write_candidates(result, request),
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
    try:
        result = run_analysis(
            str(export_path),
            options=AnalyzeOptions(
                use_stopwords=_bool(use_stopwords, True),
                drop_bots=_bool(auto_select, True),
                start_ms=start_ms,
                end_ms=end_ms,
                avatars_path=avatar_path,
                privacy_mode=mode,
                extra_words=_lexicon_words(request),
            ),
            report_id=report_id,
            output_path=str(data_paths.reports / (report_id + ".json")),
        )
    except Exception as exc:  # noqa: BLE001
        #: 内部异常原文（含解析器行列号、真实路径）只进日志，不回显给客户端
        _log_failure(report_id, exc)
        raise _bad("分析失败，请确认这是一份完整的 QCE 导出文件", 500) from exc
    _write_candidates(result, request)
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
        on_disk = len(list(data_paths.reports.glob("*.json")))
    except OSError:
        on_disk = 0

    #: 磁盘上有、索引里没有的 -> 补成「半行」，字段能给多少给多少
    if len(rows) < limit:
        try:
            extra = sorted(
                (p for p in data_paths.reports.glob("*.json") if p.stem not in known),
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

    path = candidates_module.avatar_path(_paths(request).candidates, report_id, name)
    if path is None or not path.is_file():
        raise _bad("没有这张头像: %s" % name, 404)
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


@router.get("/report/{report_id}")
async def get_report(report_id: str, request: Request) -> Dict[str, Any]:
    job = REGISTRY.get(report_id)
    if job is not None and job.report is not None:
        return job.report
    path = _report_path(report_id, request)
    if not path.exists():
        raise _bad("没有这个报告: %s" % report_id, 404)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise _bad("报告文件损坏: %s" % report_id, 500) from exc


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
    """取一份报告：内存里在跑的任务优先，否则读落盘的 reports/<id>.json。

    抽出来是因为「出 HTML」现在有两条路（直接下载 / 服务端写盘），两条都必须
    拿同一份数据 —— 复制一遍读盘逻辑，迟早会出现两条路给出不同内容的怪事。
    """

    job = REGISTRY.get(report_id)
    if job is not None and job.report is not None:
        return job.report
    path = _report_path(report_id, request)
    if not path.exists():
        raise _bad("没有这个报告: %s" % report_id, 404)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise _bad("报告文件损坏: %s" % report_id, 500) from exc


def _standalone_html(report: Dict[str, Any]) -> Optional[str]:
    """把报告塞进 standalone.html 模板；模板缺失时返回 None。"""

    shell = _standalone_shell()
    if shell is None:
        return None
    payload = json.dumps(report, ensure_ascii=False, separators=(",", ":"))
    # </script> 必须转义，否则报告正文里出现这个字符串会把页面截断
    payload = payload.replace("</", "<\\/")
    return shell.replace('"__QQREPORT_DATA__"', payload)


@router.get("/report/{report_id}/html")
async def get_html(report_id: str, request: Request) -> Response:
    """自包含 HTML：把报告 JSON 塞进前端构建产物，单文件可离线打开。

    **这是旧路**（交给浏览器下载，落盘发生在浏览器内部）。前端现在默认走
    `POST /report/{id}/export/html`，那条路由把文件写在服务的 data/exports/ 里。
    这条保留着，因为「另存为」的浏览器行为对某些用户仍然顺手，而且它是唯一
    不依赖后端写权限的兜底。
    """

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

    构建脚本会把它放在 web/dist/standalone.html，并用 __QQREPORT_DATA__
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


# ------------------------------------------------------------------ 主题与 AI


@router.get("/themes")
async def get_themes(request: Request) -> List[Dict[str, Any]]:
    """主题列表。内置 4 套写在 Python 里，用户主题从 data/themes/ 读。"""

    from ..render.themes import builtin_themes, user_themes

    themes = list(builtin_themes())
    themes.extend(user_themes(_paths(request).root / "themes"))
    return themes


@router.post("/ai/copy")
async def ai_copy(request: Request) -> Dict[str, Any]:
    """AI 文案：用户自己填 key，我们不内置也没有默认 key。"""

    body = await _json_body(request)
    api_key = request.headers.get("X-API-Key") or str(body.get("api_key") or "")
    if not api_key:
        raise _bad("没有 API Key：请在设置里填一个（本程序不内置 key）", 400)
    report_id = str(body.get("report_id") or "")
    scope = str(body.get("scope") or "overview")
    prompt = str(body.get("prompt") or "")
    if not report_id:
        raise _bad("report_id 不能为空")
    report = await get_report(report_id, request)
    from ..render.ai import compose_copy

    text = compose_copy(
        report,
        scope=scope,
        prompt=prompt,
        api_key=api_key,
        base_url=str(body.get("base_url") or ""),
    )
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


def _load_candidates(report_id: str, request: Optional[Request] = None) -> Dict[str, Any]:
    """读候选包；找不到 404。"""

    if not _REPORT_ID_RE.match(str(report_id or "")):
        raise _bad("没有这个报告: %s" % report_id, 404)
    try:
        return candidates_module.read_candidate(_paths(request).candidates, report_id)
    except FileNotFoundError as exc:
        raise _bad("没有这份候选包（可能已删除，或还没分析完）: %s" % report_id, 404) from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise _bad("候选包损坏: %s" % report_id, 500) from exc


@router.get("/candidates/{report_id}")
async def get_candidates(report_id: str, request: Request) -> Dict[str, Any]:
    """取舍界面的素材：榜单 200 行、热词全量、头像名（图片另走 /api/avatar）。

    返回的就是候选包本身 —— 它与正式报告同形，前端一套类型能用两次。
    """

    return _load_candidates(report_id, request)


@router.get("/plan/{report_id}")
async def get_plan(report_id: str, request: Request) -> Dict[str, Any]:
    """读取舍方案。没有 plan 不算错误（用户还没改过任何东西），返回 null。"""

    if not _REPORT_ID_RE.match(str(report_id or "")):
        raise _bad("没有这个报告: %s" % report_id, 404)
    plan = plans_module.read_plan(_paths(request).plans, report_id)
    return {"report_id": report_id, "plan": plan}


@router.post("/plan/{report_id}")
async def save_plan(report_id: str, request: Request) -> Dict[str, Any]:
    """保存取舍方案。取舍界面每改一次就调一次，所以这里是**幂等整体覆盖**。

    请求体可以是 {"plan": {...}}，也可以直接是一份 plan。传 null 等于清空
    （删掉 plan 文件，回到全量导出）。
    """

    if not _REPORT_ID_RE.match(str(report_id or "")):
        raise _bad("没有这个报告: %s" % report_id, 404)
    body = await _json_body(request)
    payload: object = body.get("plan") if "plan" in body else body

    plans_root = _paths(request).plans
    if payload is None:
        plans_module.remove_plan(plans_root, report_id)
        empty = {"version": plans_module.PLAN_VERSION, "boards": []}
        return {"ok": True, "report_id": report_id, "plan": empty, "path": ""}

    #: 从候选包取榜的 key 顺序：它决定「推荐顺序」，也是未知榜的过滤器。
    #: 候选包读不到就退化成只做形状裁剪 —— 保存偏好本身不该因为读不到候选包失败。
    try:
        board_keys = plans_module.board_keys_from(_load_candidates(report_id, request))
    except HTTPException:
        board_keys = []

    plan = plans_module.normalize_plan(payload, board_keys)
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


@router.post("/export/{report_id}")
async def export_plan(report_id: str, request: Request) -> Dict[str, Any]:
    """把候选包 + plan 渲染成最终报告，落到 reports/<rid>.json。

    这是三段里的第三段。与 POST /report/{id}/export 不同：那个是「把已经渲染好
    的报告导成 HTML / PNG」，这个是「按用户的取舍**生成**这份报告」。
    """

    if not _REPORT_ID_RE.match(str(report_id or "")):
        raise _bad("没有这个报告: %s" % report_id, 404)

    candidates = _load_candidates(report_id, request)
    plan = plans_module.read_plan(_paths(request).plans, report_id)
    report = plans_module.apply_plan(candidates, plan)
    report = _inline_avatars(report, report_id, request)
    report = _finalize_meta(report)

    text = json.dumps(report, ensure_ascii=False, separators=(",", ":"))
    target = _report_path(report_id, request)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_name(target.name + ".tmp")
        temp.write_text(text, encoding="utf-8")
        os.replace(temp, target)
    except OSError as exc:
        raise _bad("导出写盘失败：%s" % exc, 500) from exc

    boards = report.get("leaderboards")
    meta = report.get("meta")
    return {
        "ok": True,
        "report_id": report_id,
        "path": str(target),
        "bytes": len(text.encode("utf-8")),
        "topN": int(meta.get("top_n") or 0) if isinstance(meta, dict) else 0,
        "boards": len(boards) if isinstance(boards, dict) else 0,
    }

