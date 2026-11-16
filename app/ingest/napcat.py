"""NapCat raw records to the existing analysis model, without a QCE export.

Field semantics were checked against QQ Chat Exporter's GPL-3.0 parser and
NapCat's native service types. Raw records remain in the local snapshot.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import fields
import json
from pathlib import Path
import re
from xml.etree import ElementTree

from .elements import summarize_elements
from .models import NormalizedMessage, SenderRef, hour_from_ms

FACE_NAMES = json.loads((Path(__file__).parent / 'data' / 'qq_faces.json').read_text(encoding='utf-8'))['faces']


def is_native(path):
    if not Path(path).is_file():
        return False
    with open(path, 'rb') as file:
        prefix = file.read(512)
    return re.search(rb'"source"\s*:\s*"napcat"', prefix) is not None


def parsed(value):
    try:
        return json.loads(value) if isinstance(value, str) else value or {}
    except (ValueError, TypeError):
        return {}


def gray_tip(value, names):
    subtype = int(value.get('subElementType') or 0)
    data = parsed((value.get('jsonGrayTipElement') or {}).get('jsonStr'))
    if not isinstance(data, dict):
        data = {}
    items = []
    for item in data.get('items', []):
        if not isinstance(item, dict):
            continue
        kind = item.get('type')
        if kind == 'qq':
            items.append(dict(type='qq', uid=item.get('uid', ''), text=names.get(str(item.get('uid')), '') or item.get('nm') or item.get('jp') or item.get('uid', '')))
        elif kind in ('nor', 'url'):
            items.append(dict(type=kind, text=item.get('txt', ''), url=item.get('jp', '')))
        elif kind == 'img':
            items.append(dict(type='img', src=item.get('src', '')))
    text = data.get('prompt') or data.get('content') or ''.join(str(i.get('text', '')) for i in items)
    if not text:
        for key in ('groupElement', 'aioOpGrayTipElement', 'revokeElement'):
            child = value.get(key) or {}
            text = child.get('content') or child.get('wording') or ''
            if text:
                break
    return dict(subType=subtype, text=text or '系统提示', items=items, groupElement=value.get('groupElement') or {})


def card(value):
    data = parsed(value.get('bytesData'))
    if not isinstance(data, dict):
        data = {}
    meta = data.get('meta') or {}
    if not isinstance(meta, dict):
        meta = {}
    detail = next((v for v in meta.values() if isinstance(v, dict)), {})
    if data.get('app') == 'com.tencent.multimsg':
        return 'forward', dict(title=data.get('prompt') or '聊天记录', messageCount=0,
                               resId=detail.get('resid') or detail.get('m_resid') or '')
    return 'json', dict(title=detail.get('title') or data.get('prompt') or data.get('desc') or '卡片消息',
                        url=detail.get('qqdocurl') or detail.get('jumpUrl') or detail.get('url') or '',
                        preview=detail.get('preview') or '')


class NativeParser:
    def __init__(self, raws):
        self.ids = {}
        self.seqs = {}
        self.clients = {}
        self.names = {}
        self.warnings = Counter()
        senders = {}
        for raw in raws:
            ident = str(raw['msgId'])
            keys = ('senderUid', 'senderUin', 'sendMemberName', 'sendNickName', 'sendRemarkName')
            key = tuple(str(raw.get(k) or '') for k in keys)
            sender = senders.get(key)
            if sender is None:
                sender = dict(zip(keys, key))
                if len(senders) < 8192:
                    senders[key] = sender
            self.ids[ident] = sender
            for mapping, field in ((self.seqs, 'msgSeq'), (self.clients, 'clientSeq')):
                key = str(raw.get(field) or '')
                if key and key != '0':
                    mapping[key] = ident if key not in mapping else None  # never guess ambiguous replies
            name = raw.get('sendMemberName') or raw.get('sendNickName') or ''
            for field in ('senderUid', 'senderUin'):
                if raw.get(field) and name:
                    self.names[str(raw[field])] = name

    def elements(self, raw):
        output = []
        for e in raw.get('elements') or []:
            kind, data = '', {}
            if isinstance(e.get('textElement'), dict):
                t = e['textElement']
                at = int(t.get('atType') or 0)
                if at in (1, 2):
                    kind, data = 'at', dict(atType=at, uid='all' if at == 1 else t.get('atNtUid') or t.get('atUid', ''),
                                            uin='0' if at == 1 else t.get('atUid', ''), name=str(t.get('content', '')).lstrip('@'))
                else:
                    kind, data = 'text', dict(text=t.get('content') or '')
            elif isinstance(e.get('picElement'), dict):
                p = e['picElement']
                kind, data = 'image', dict(filename=p.get('fileName') or '', size=int(p.get('fileSize') or 0),
                    width=p.get('picWidth') or 0, height=p.get('picHeight') or 0, md5=p.get('md5HexStr') or '',
                    subType='sticker' if p.get('picSubType') == 1 else 'photo', url=p.get('originImageUrl') or '')
            elif isinstance(e.get('faceElement'), dict):
                p = e['faceElement']
                kind, data = 'face', dict(id=str(p.get('faceIndex') or ''), name=p.get('faceText') or FACE_NAMES.get(str(p.get('faceIndex'))) or '表情' + str(p.get('faceIndex', '')),
                                          faceType=p.get('faceType') or 0, packId=p.get('packId') or 0)
            elif isinstance(e.get('marketFaceElement'), dict):
                p = e['marketFaceElement']
                emoji = p.get('emojiId') or ''
                kind, data = 'market_face', dict(name=p.get('faceName') or '商城表情', emojiId=emoji,
                    emojiPackageId=p.get('emojiPackageId') or 0, url=f'https://gxh.vip.qq.com/club/item/parcel/item/{emoji[:2]}/{emoji}/300x300.png' if emoji else '')
            elif isinstance(e.get('replyElement'), dict):
                p = e['replyElement']
                ident = next((str(p[k]) for k in ('sourceMsgIdInRecords', 'replayMsgId', 'replyMsgId', 'referencedMessageId')
                              if str(p.get(k) or '') in self.ids), '')
                if not ident:
                    for mapping, fields in ((self.seqs, ('replayMsgSeq', 'replyMsgSeq', 'sourceMsgSeq')),
                                            (self.clients, ('replyMsgClientSeq', 'replayMsgClientSeq', 'sourceMsgClientSeq'))):
                        ident = next((mapping.get(str(p[k])) for k in fields if mapping.get(str(p.get(k) or ''))), '')
                        if ident:
                            break
                sender = self.ids.get(ident, {})
                if not ident:
                    self.warnings['unresolvedReplies'] += 1
                kind, data = 'reply', dict(messageId=ident, senderUin=sender.get('senderUin') or p.get('senderUin'),
                                          senderName=sender.get('sendMemberName') or sender.get('sendNickName') or '')
            elif isinstance(e.get('grayTipElement'), dict):
                kind, data = 'system', gray_tip(e['grayTipElement'], self.names)
            elif isinstance(e.get('multiForwardMsgElement'), dict):
                p = e['multiForwardMsgElement']
                count = 0
                try:
                    xml = ElementTree.fromstring(p.get('xmlContent') or '<msg/>')
                    summary = ''.join(xml.itertext())
                    match = re.search(r'(\d+)\s*条', summary)
                    count = int(match[1]) if match else 0
                except (ElementTree.ParseError, TypeError):
                    pass
                root = p.get('resId') or ''
                inner = (raw.get('_groupreportForwards') or {}).get(root)
                kind, data = 'forward', dict(messageCount=len(inner) if inner is not None else count, resId=root)
                if inner is None:
                    self.warnings['unexpandedForwards'] += 1
            elif isinstance(e.get('arkElement'), dict):
                kind, data = card(e['arkElement'])
                if kind == 'forward':
                    inner = (raw.get('_groupreportForwards') or {}).get(data.get('resId'))
                    if inner is not None:
                        data['messageCount'] = len(inner)
                    else:
                        self.warnings['unexpandedForwards'] += 1
            else:
                for field, label in (('fileElement', 'file'), ('videoElement', 'video'), ('pttElement', 'audio'), ('walletElement', 'wallet')):
                    if isinstance(e.get(field), dict):
                        p = e[field]
                        kind, data = label, dict(filename=p.get('fileName') or '', size=int(p.get('fileSize') or 0), duration=p.get('duration') or 0)
                        break
            if not kind:
                self.warnings['unknownElements'] += 1
                kind, data = 'unknown', {}
            output.append(dict(type=kind, data=data))
        return output

    def normalize(self, raw, index):
        elements = self.elements(raw)
        system = int(raw.get('msgType') or 0) == 5 or any(e['type'] == 'system' for e in elements)
        summary = summarize_elements(elements, is_system=system)
        values = {field.name: getattr(summary, field.name) for field in fields(summary)}
        timestamp = int(raw['msgTime']) * 1000
        uin = str(raw.get('senderUin') or '')
        uid = str(raw.get('senderUid') or '')
        sender = SenderRef(uin=uin if uin not in ('', '0') else None, uid=uid or None,
            name=raw.get('sendMemberName') or raw.get('sendNickName') or '',
            nickname=raw.get('sendNickName') or '', group_card=raw.get('sendMemberName') or '', remark=raw.get('sendRemarkName') or '')
        return NormalizedMessage(index=index, message_id=str(raw['msgId']), seq=str(raw['msgSeq']), timestamp_ms=timestamp,
            hour=hour_from_ms(timestamp), sender=sender, is_system=system, is_recalled=str(raw.get('recallTime') or '0') != '0', **values)


def load_native(path, limit=None):
    from .qce import QceExport, ChatInfo, ExportMeta, iter_raw_messages, _read_header
    # Native raw messages are larger than parsed exports; always stream.
    header = _read_header(path, keys=('chatInfo', 'metadata'))
    parser = NativeParser(iter_raw_messages(path, force_stream=True))
    messages = []
    for i, raw in enumerate(iter_raw_messages(path, force_stream=True)):
        messages.append(parser.normalize(raw, i))
        if limit is not None and len(messages) >= limit:
            break
    messages.sort(key=lambda m: m.timestamp_ms)
    meta = dict(header['metadata'], diagnostics=dict(parser.warnings))
    chat = header['chatInfo']
    return QceExport(chat_info=ChatInfo(name=chat.get('name', ''), group_id=chat['peerUid'], raw=chat),
                     meta=ExportMeta(exporter='GroupReport / NapCat', raw=meta), statistics={}, messages=messages,
                     source_path=str(path), source_bytes=Path(path).stat().st_size, streamed=True)
