"""Lossless normalized facts and independently decodable Zstandard blocks."""
from __future__ import annotations

from dataclasses import asdict, fields
import json

from ..ingest.models import (
    Face, Interact, MarketFace, Mention, MessageKind, NormalizedMessage,
    ReplyRef, Resource, SenderRef, hour_from_ms,
)

# Scalars are directly queryable without parsing a per-message JSON document.
SCALARS = {
    'hour':'INTEGER', 'has_link':'INTEGER', 'is_system':'INTEGER', 'is_recalled':'INTEGER',
    'system_subtype':'INTEGER', 'image_count':'INTEGER', 'sticker_count':'INTEGER',
    'face_count':'INTEGER', 'market_face_count':'INTEGER', 'forward_count':'INTEGER',
    'forward_message_count':'INTEGER', 'forward_unknown_count':'INTEGER',
    'card_title':'TEXT', 'card_url':'TEXT', 'has_video':'INTEGER', 'has_audio':'INTEGER',
    'has_file':'INTEGER', 'has_wallet':'INTEGER',
}
BOOLEANS = {'has_link','is_system','is_recalled','has_video','has_audio','has_file','has_wallet'}


def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), sort_keys=True)


DETAIL_FIELDS = tuple(field.name for field in fields(NormalizedMessage)
                      if field.name not in SCALARS and field.name not in {
                          'index', 'message_id', 'seq', 'timestamp_ms', 'text', 'sender', 'kind',
                      })


def split_message(message):
    scalars = {key: getattr(message, key) for key in SCALARS}
    detail = {key: getattr(message, key) for key in DETAIL_FIELDS}
    if not message.source_details:
        del detail['source_details']
    return dumps(asdict(message.sender)), scalars, json.dumps(
        detail, ensure_ascii=False, separators=(',', ':'), sort_keys=True, default=asdict)


def decode_message(row, index):
    detail = json.loads(row['detail'])
    detail.update({key: bool(row[key]) if key in BOOLEANS else row[key] for key in SCALARS})
    for key, cls in (('mentions', Mention), ('resources', Resource), ('faces', Face),
                     ('market_faces', MarketFace), ('joined_members', SenderRef)):
        detail[key] = tuple(cls(**value) for value in detail.get(key, ()))
    for key, cls in (('reply_to', ReplyRef), ('interact', Interact)):
        if detail.get(key) is not None:
            detail[key] = cls(**detail[key])
    # Older WeChat snapshots stored the correct seconds but an incorrect hour.
    timestamp_ms = row['ts'] * 1000
    detail['hour'] = hour_from_ms(timestamp_ms)
    return NormalizedMessage(index=index, message_id=row['id'], seq=str(row['seq']),
        timestamp_ms=timestamp_ms, text=row['original_text'],
        sender=SenderRef(**json.loads(row['sender'])), kind=MessageKind(row['kind']), **detail)
