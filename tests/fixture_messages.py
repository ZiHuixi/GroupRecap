"""In-memory synthetic message fixtures for analysis unit tests."""
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from app.ingest.elements import summarize_elements
from app.ingest.identity import is_system_sender
from app.ingest.models import NormalizedMessage, SenderRef, hour_from_ms

_SENDER_CACHE_LIMIT = 8192
_SENDER_CACHE = {}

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
class FixtureExport:
    """一次导出的全部内容。"""

    chat_info: ChatInfo
    meta: ExportMeta
    statistics: Dict[str, Any]
    messages: List[NormalizedMessage]
    source_path: str = ""
    source_bytes: int = 0
    streamed: bool = False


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
    sender = _sender_ref(raw.get("sender"))
    declared_type = str(raw.get("type") or "")
    is_system = bool(raw.get("system")) or declared_type == "system" or is_system_sender(sender)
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
        sender=sender,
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


def load_export(path, *, force_stream=False, limit=None):
    payload = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    chat = payload.get('chatInfo') or {}
    header = payload.get('metadata') or {}
    stats = payload.get('statistics') or {}
    messages = [normalize_message(raw, index) for index, raw in enumerate(payload['messages'][:limit])]
    messages.sort(key=lambda msg: msg.timestamp_ms)
    return FixtureExport(ChatInfo(str(chat.get('name') or ''), str(chat.get('peerUid') or chat.get('groupId') or chat.get('uin') or ''),
                                  int(chat.get('memberCount') or len(stats.get('senders') or ())), chat),
                         ExportMeta(str(header.get('exportedAt') or header.get('exportTime') or header.get('time') or ''),
                                    str(header.get('exporter') or header.get('name') or header.get('app') or ''),
                                    str(header.get('version') or ''), header),
                         stats, messages, str(path), Path(path).stat().st_size, force_stream)


def kind_histogram(messages: Sequence[NormalizedMessage]):
    from collections import Counter
    return dict(Counter(message.kind.value for message in messages))


def native_messages(records):
    """Project synthetic test records onto the NapCat wire shape."""
    for record in records:
        sender = record['sender']
        elements = []
        forwards = {}
        for element in record['content']['elements']:
            kind, data = element['type'], element.get('data', {})
            if kind == 'text':
                converted = {'textElement': {'content': data.get('text', '')}}
            elif kind == 'at':
                converted = {'textElement': {'content': '@' + str(data.get('name', '')),
                    'atType': data.get('atType', 2), 'atUid': data.get('uin'), 'atNtUid': data.get('uid')}}
            elif kind in ('face', 'market_face'):
                converted = {'faceElement': {'faceIndex': data.get('id'), 'faceText': data.get('name'),
                    'faceType': data.get('faceType'), 'packId': data.get('packId')}} if kind == 'face' else {
                    'marketFaceElement': {'faceName': data.get('name'), 'emojiId': data.get('emojiId'),
                                          'emojiPackageId': data.get('emojiPackageId')}}
            elif kind == 'image':
                converted = {'picElement': {'fileName': data.get('filename'), 'fileSize': data.get('size'),
                    'picWidth': data.get('width'), 'picHeight': data.get('height'), 'md5HexStr': data.get('md5'),
                    'picSubType': int(data.get('subType') == 'sticker'), 'originImageUrl': data.get('url'),
                    'sourcePath': data.get('sourcePath')}}
            elif kind == 'reply':
                converted = {'replyElement': {'referencedMessageId': data.get('messageId'), 'senderUin': data.get('senderUin')}}
            elif kind == 'forward':
                res_id = f'forward-{len(forwards)}'
                forwards[res_id] = [{}] * int(data.get('messageCount', 0))
                converted = {'multiForwardMsgElement': {'resId': res_id}}
            elif kind in ('audio', 'file', 'video', 'wallet'):
                tag = {'audio': 'ptt', 'video': 'video', 'file': 'file', 'wallet': 'wallet'}[kind]
                converted = {tag + 'Element': {'fileName': data.get('filename'), 'fileSize': data.get('size'),
                                              'duration': data.get('duration')}}
            elif kind == 'system':
                gray_tip = {'subElementType': data.get('subType', 0), 'groupElement': {'content': data.get('text', '')}}
                if data.get('items'):
                    gray_tip['jsonGrayTipElement'] = {'jsonStr': json.dumps({'items': [
                        {**item, 'txt': item.get('text', ''), 'nm': item.get('text', '')}
                        for item in data['items']
                    ]})}
                converted = {'grayTipElement': gray_tip}
            else:
                converted = {}
            elements.append(converted)
        result = dict(msgId=record['id'], msgSeq=record.get('seq') or 0, msgTime=record['timestamp'] // 1000,
                      senderUid=sender.get('uid'), senderUin=sender.get('uin'),
                      sendNickName=sender.get('nickname') or sender.get('name'),
                      sendMemberName=sender.get('groupCard'), sendRemarkName=sender.get('remark'),
                      msgType=5 if record.get('system') else 1, recallTime=int(record.get('recalled', False)),
                      elements=elements)
        if forwards:
            result['_groupreportForwards'] = forwards
        yield result


def fixture_capture(root, source, name):
    from app.corpus.store import Corpus, corpus_id, corpus_path
    from app.corpus.snapshot import open_export

    payload = json.loads(source if isinstance(source, bytes) else Path(source).read_bytes())
    chat = payload['chatInfo']
    group = str(chat.get('peerUid', '926399373'))
    raws = list(native_messages(payload['messages']))
    target = corpus_path(root, corpus_id(name, group))
    with Corpus(target, account=name, group=group, name=chat.get('name', '')) as corpus:
        corpus.ingest(raws)
        corpus.project()
        times = [raw['msgTime'] for raw in raws] or [0]
        dataset = corpus.freeze(min(times) * 1000, max(times) * 1000 + 999, chat.get('name', ''))
    return open_export(root, dataset.as_dict())


def analyze_fixture(client, raw, *, data=None, wait=True):
    import time
    from hashlib import sha256
    from httpx import Response
    from app.api.analysis import _identity, _policy
    from app.corpus.store import Corpus
    from app.declare.input_settings import input_settings
    from app.declare.registry import ITEMS_BY_ID
    from app.declare.params import effective_values
    from app.declare.sources import effective_keys

    data = data or {}
    try:
        settings = input_settings(json.loads(data.get('input_settings', '{}')))
        policy = _policy(json.loads(data.get('privacy', '{}')))
        changes = json.loads(data.get('params', '{}'))
        for item, values in changes.items():
            effective_values(effective_keys(ITEMS_BY_ID[item]), changes=values)
    except (ValueError, KeyError) as error:
        return Response(400, json={'detail': str(error)})
    state = client.app.state
    export = fixture_capture(state.napcat.root, raw, 'fixture-' + sha256(raw).hexdigest())
    analysis_id = _identity()
    with Corpus(export.messages.path) as corpus:
        corpus.pin(analysis_id, export.messages.dataset)
    job = state.analysis_supervisor.submit(dict(operation='native', analysisId=analysis_id,
        dataset=export.meta.raw['dataset'], settings=settings, changes=changes,
        privacy=dict(mode=policy.mode, hide=sorted(policy.hide))))
    if not wait:
        return Response(200, json=dict(analysisId=analysis_id, stage=job.stage))
    while not job.done:
        time.sleep(.02)
    if job.error or job.cancelled:
        return Response(400, json={'detail': job.error or job.message})
    return client.get('/api/analysis/' + analysis_id)
