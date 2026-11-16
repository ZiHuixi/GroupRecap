# -*- coding: utf-8 -*-
"""QCE v6 导出读取。

策略（实测 63.7 MiB / 81016 条）：

* 文件 < STREAM_THRESHOLD_BYTES（80 MB）时整份解析：有 orjson 就用 orjson
  （实测 1.14s），没有则回退标准库 json.load（实测 1.72-2.13s）。一次性拿到
  chatInfo / statistics / metadata，最省事。
* 更大时用 ijson 流式：ijson.items(f, "messages.item") 逐条产出，
  RSS 峰值 51 MiB（vs json.load 541 MiB），耗时反而更快。

产出的是 NormalizedMessage，字段只留分析必需的部分。
"""

from __future__ import annotations

import gc
import json
import os
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Dict, Iterator, List, Optional, Sequence

from .elements import summarize_elements
from .models import NormalizedMessage, SenderRef, hour_from_ms

#: 超过这个大小就走流式（实测 80 MB 以下 json.load 更快）。
STREAM_THRESHOLD_BYTES = 80 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class ChatInfo:
    """chatInfo 的投影。"""

    name: str = ""
    group_id: str = ""
    member_count: int = 0
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ExportMeta:
    """metadata / exportOptions 的投影。"""

    exported_at: str = ""
    exporter: str = ""
    qce_version: str = ""
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class QceExport:
    """一次导出的全部内容。"""

    chat_info: ChatInfo
    meta: ExportMeta
    statistics: Dict[str, Any]
    messages: List[NormalizedMessage]
    source_path: str = ""
    source_bytes: int = 0
    streamed: bool = False


#: sender 缓存上限。真实群最多几千人，留足余量又不至于无界增长。
_SENDER_CACHE_LIMIT = 8192
_SENDER_CACHE: Dict[Any, SenderRef] = {}


def _opt_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    return str(value)


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _sender_ref(raw: Optional[Dict[str, Any]]) -> SenderRef:
    """sender 字典 → SenderRef。

    真实导出 81016 条里只有 326 种不同的 sender 取值（群成员就那么多），
    每条都重新拼 7 次 str() 纯属浪费，因此按 7 元组做一层进程内缓存。
    SenderRef 是 frozen dataclass，共享同一个实例不会带来别名问题；
    缓存键包含全部字段，任何字段不同都会生成新的实例。
    """

    if not isinstance(raw, dict):
        return SenderRef()
    key = (
        raw.get("uin"),
        raw.get("uid"),
        raw.get("name") or "",
        raw.get("nickname") or "",
        raw.get("groupCard") or "",
        raw.get("remark") or "",
        raw.get("title") or "",
    )
    try:
        return _SENDER_CACHE[key]
    except KeyError:
        pass
    except TypeError:  # 极少数 sender 里带不可哈希的值：直接按原路走，不缓存
        return _build_sender_ref(raw)
    ref = _build_sender_ref(raw)
    if len(_SENDER_CACHE) < _SENDER_CACHE_LIMIT:
        _SENDER_CACHE[key] = ref
    return ref


def _build_sender_ref(raw: Dict[str, Any]) -> SenderRef:
    return SenderRef(
        uin=_opt_str(raw.get("uin")),
        uid=_opt_str(raw.get("uid")),
        name=str(raw.get("name") or ""),
        nickname=str(raw.get("nickname") or ""),
        group_card=str(raw.get("groupCard") or ""),
        remark=str(raw.get("remark") or ""),
        title=str(raw.get("title") or ""),
    )


def normalize_message(raw: Dict[str, Any], index: int) -> NormalizedMessage:
    """把一条原始消息字典转成 NormalizedMessage。"""

    content = raw.get("content") or {}
    elements = content.get("elements") or ()
    is_system = bool(raw.get("system"))
    declared_type = str(raw.get("type") or "")
    summary = summarize_elements(elements, is_system=is_system, declared_type=declared_type)
    timestamp_ms = _as_int(raw.get("timestamp"))

    return NormalizedMessage(
        index=index,
        message_id=str(raw.get("id") or ""),
        seq=str(raw.get("seq") or ""),
        timestamp_ms=timestamp_ms,
        hour=hour_from_ms(timestamp_ms),
        kind=summary.kind,
        text=summary.text,
        sender=_sender_ref(raw.get("sender")),
        mentions=summary.mentions,
        reply_to=summary.reply_to,
        resources=summary.resources,
        has_link=summary.has_link,
        is_system=is_system,
        is_recalled=bool(raw.get("recalled")),
        system_subtype=summary.system_subtype,
        interact=summary.interact,
        faces=summary.faces,
        market_faces=summary.market_faces,
        image_count=summary.image_count,
        sticker_count=summary.sticker_count,
        face_count=summary.face_count,
        market_face_count=summary.market_face_count,
        forward_count=summary.forward_count,
        forward_message_count=summary.forward_message_count,
        forward_unknown_count=summary.forward_unknown_count,
        joined_members=summary.joined_members,
        card_title=summary.card_title,
        card_url=summary.card_url,
        has_video=summary.has_video,
        has_audio=summary.has_audio,
        has_file=summary.has_file,
        has_wallet=summary.has_wallet,
    )


def _read_json(path: str) -> Dict[str, Any]:
    """读整份 JSON。

    优先 orjson：同一份 63.7 MiB 真实导出同进程交替实测 1.14s vs 标准库
    1.72s（约 1.5x），且解析结果的字符串类型与标准库一致。orjson 不在时
    静默回退——导入层不应该因为可选依赖缺失而拒绝工作。

    比较解析器性能时，应在同一进程内交替测量。
    """

    with open(path, "rb") as handle:
        raw = handle.read()
    try:
        import orjson  # type: ignore

        return orjson.loads(raw)
    except ImportError:  # pragma: no cover - 环境相关
        return json.loads(raw.decode("utf-8"))


def iter_raw_messages(path: str, *, force_stream: bool = False) -> Iterator[Dict[str, Any]]:
    """逐条产出原始消息字典（流式读取的唯一入口）。"""

    size = os.path.getsize(path)
    if not force_stream and size < STREAM_THRESHOLD_BYTES:
        payload = _read_json(path)
        for raw in payload.get("messages") or ():
            if isinstance(raw, dict):
                yield raw
        return

    import ijson  # 延迟导入：小文件路径不需要它

    with open(path, "rb") as handle:
        for raw in ijson.items(handle, "messages.item"):
            if isinstance(raw, dict):
                yield raw


def _read_header(path: str, *, keys=("chatInfo", "metadata", "exportOptions", "statistics")) -> Dict[str, Any]:
    """Project requested top-level headers, including those after messages.

    Native exports do not have QCE's optional exportOptions/statistics fields;
    requesting them would scan the entire large file once per absent field.
    Keep ijson's C-level projection so skipped message objects stay unbuilt.
    """

    import ijson

    header: Dict[str, Any] = {}
    with open(path, "rb") as handle:
        for key in keys:
            handle.seek(0)
            for value in ijson.items(handle, key):
                header[key] = value
                break
    return header


@contextmanager
def _gc_frozen() -> Iterator[None]:
    """在临界区内临时冻结循环垃圾回收，退出时按原状态恢复。

    这段代码只建对象（dict / list / frozen dataclass），不产生循环引用，
    GC 扫到的全是没有垃圾的年轻代。实测 63.7 MiB / 81016 条的真实导出：
    开着 GC 是 2.27s，冻结后 1.25s —— 几乎一半的时间花在无谓的分代扫描上，
    而 RSS 峰值不变（303 MiB）。不改变任何产出，调用方原本禁用 GC 时也不
    会被我们擅自打开。
    """

    was_enabled = gc.isenabled()
    if was_enabled:
        gc.disable()
    try:
        yield
    finally:
        if was_enabled:
            gc.enable()


def load_export(
    path: str,
    *,
    force_stream: bool = False,
    limit: Optional[int] = None,
) -> QceExport:
    """读取一份 QCE v6 导出。

    limit 只用于测试/采样：截断消息条数，不影响 chatInfo。
    """

    from .bundle import export_source

    with export_source(path) as source, _gc_frozen():
        result = _load_export(str(source), force_stream=force_stream, limit=limit)
        result.source_path = str(path)
        return result


def _load_export(
    path: str,
    *,
    force_stream: bool = False,
    limit: Optional[int] = None,
) -> QceExport:
    from .napcat import is_native, load_native
    if is_native(path):
        return load_native(path, limit=limit)
    size = os.path.getsize(path)
    streamed = force_stream or size >= STREAM_THRESHOLD_BYTES

    chat_info = ChatInfo()
    meta = ExportMeta()
    statistics: Dict[str, Any] = {}
    messages: List[NormalizedMessage] = []

    if not streamed:
        payload = _read_json(path)
        chat_raw = payload.get("chatInfo") or {}
        meta_raw = payload.get("metadata") or {}
        options_raw = payload.get("exportOptions") or {}
        statistics = payload.get("statistics") or {}
        for index, raw in enumerate(payload.get("messages") or ()):
            if not isinstance(raw, dict):
                continue
            messages.append(normalize_message(raw, index))
            if limit is not None and len(messages) >= limit:
                break
    else:
        header = _read_header(path)
        chat_raw = header.get("chatInfo") or {}
        meta_raw = header.get("metadata") or {}
        options_raw = header.get("exportOptions") or {}
        statistics = header.get("statistics") or {}
        for index, raw in enumerate(iter_raw_messages(path, force_stream=True)):
            messages.append(normalize_message(raw, index))
            if limit is not None and len(messages) >= limit:
                break

    # 实测 QCE 0.1.0 的 chatInfo 只有 avatar/name/peerUid/selfName/selfUid/selfUin/type，
    # 没有 groupId / memberCount：群号在 peerUid 上，成员数只能从 statistics.senders 数。
    chat_info = ChatInfo(
        name=str(chat_raw.get("name") or ""),
        group_id=str(
            chat_raw.get("peerUid") or chat_raw.get("groupId") or chat_raw.get("uin") or ""
        ),
        member_count=_as_int(
            chat_raw.get("memberCount")
            or (len(statistics.get("senders") or ()) if isinstance(statistics, dict) else 0)
        ),
        raw=chat_raw,
    )
    meta = ExportMeta(
        exported_at=str(
            meta_raw.get("exportedAt") or meta_raw.get("exportTime") or meta_raw.get("time") or ""
        ),
        # metadata.name 才是导出器名字（QQChatExporter），没有 exporter 字段
        exporter=str(meta_raw.get("exporter") or meta_raw.get("name") or meta_raw.get("app") or ""),
        qce_version=str(
            meta_raw.get("version")
            or options_raw.get("version")
            or options_raw.get("qceVersion")
            or ""
        ),
        raw=meta_raw,
    )

    # Temporal algorithms use adjacent messages and forward windows. QCE files
    # can contain out-of-order records; preserve input order only for timestamp
    # ties, so split and single-file inputs have the same chronological contract.
    messages.sort(key=lambda message: message.timestamp_ms)
    return QceExport(
        chat_info=chat_info,
        meta=meta,
        statistics=statistics,
        messages=messages,
        source_path=path,
        source_bytes=size,
        streamed=streamed,
    )


def kind_histogram(messages: Sequence[NormalizedMessage]) -> Dict[str, int]:
    """按 MessageKind 统计条数（报告里的「过滤前后按类型对比表」用）。"""

    counts: Dict[str, int] = {}
    for message in messages:
        key = message.kind.value
        counts[key] = counts.get(key, 0) + 1
    return counts
