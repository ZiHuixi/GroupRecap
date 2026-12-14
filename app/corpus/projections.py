"""Narrow immutable observations for consumers that need only selected facts.

These rows preserve normalized values and scope order, but never construct a
complete message or decode unrelated media. Sender versions use a bounded cache.
"""
from collections import OrderedDict, namedtuple
from functools import lru_cache
import json

from .codec import BOOLEANS, SCALARS
from ..ingest.models import (
    SHANGHAI_OFFSET_SECONDS,
    Face, Interact, MarketFace, Mention, MessageKind, ReplyRef, Resource, SenderRef,
)

_SENDER_CACHE_BYTES = 8 * 1024**2
_NESTED = {'mentions': Mention, 'resources': Resource, 'faces': Face,
           'market_faces': MarketFace, 'joined_members': SenderRef}
_OPTIONAL = {'reply_to': ReplyRef, 'interact': Interact}
TIMESTAMP_SQL = "m.ts*1000"
# Recompute from the immutable timestamp even for pre-1.1.3 WeChat snapshots.
# SQLite remainders may be negative, so normalize before dividing into hours.
HOUR_SQL = f"(((m.ts % 86400 + 86400 + {SHANGHAI_OFFSET_SECONDS}) % 86400) / 3600)"
# Face and mention counts do not affect pure-text eligibility.
PURE_TEXT_SQL = '''NOT (COALESCE(v.image_count,0) OR COALESCE(v.sticker_count,0)
    OR COALESCE(v.forward_count,0) OR COALESCE(v.card_title,'')<>''
    OR COALESCE(v.has_video,0) OR COALESCE(v.has_audio,0)
    OR COALESCE(v.has_file,0) OR COALESCE(v.has_wallet,0))'''
_DIRECT = {'scope_position': 'd.ordinal', 'sender': 's.value', 'text': 'b.original_text',
           'char_count': 'b.original_text', 'kind': 'v.kind',
           'source_details': "COALESCE(json_extract(v.detail,'$.source_details'),'{}')",
           'timestamp_ms': TIMESTAMP_SQL,
           'message_id': "m.id",
           'seq': "CAST(m.seq AS TEXT)"}


@lru_cache(maxsize=64)
def _row_type(fields):
    return namedtuple('MessageFacts', fields)


def fact_rows(messages, fields):
    """Project a frozen sequence; retain ordinary objects as the memory oracle."""
    if hasattr(messages, 'fact_rows'):
        return messages.fact_rows(fields)
    return iter(messages)


def event_facts(messages, fields, *, interactions=False):
    """Decode only versions capable of contributing to an event aggregate."""
    from .snapshot import MessageSequence
    if isinstance(messages, MessageSequence):
        predicate = ("json_type(v.detail,'$.interact')='object'" if interactions else
                     'v.is_system OR v.is_recalled')
        return projected_facts(messages, fields, predicate=predicate)
    return fact_rows(messages, fields)


def reply_facts(messages, *, mentions=True):
    """Keep scope positions while skipping rows without these references."""
    from .snapshot import MessageSequence
    fields = ('reply_to', 'mentions') if mentions else ('reply_to',)
    if isinstance(messages, MessageSequence):
        predicate = "json_type(v.detail,'$.reply_to')='object'"
        if mentions:
            predicate += " OR json_array_length(v.detail,'$.mentions')>0"
        return ((row.scope_position, row) for row in projected_facts(
            messages, ('scope_position', *fields), predicate=predicate))
    return enumerate(fact_rows(messages, fields))


def projected_facts(sequence, fields, *, predicate=''):
    fields = tuple(fields)
    row_type = _row_type(fields)
    source_index = 'd.source_ordinal' if sequence.scope_column == 'scope_id' else 'd.ordinal'
    expressions = []
    for field in fields:
        if field == 'index':
            expression = source_index
        elif field == 'hour':
            expression = HOUR_SQL
        elif field in SCALARS:
            expression = 'v.' + field
        elif field in _DIRECT:
            expression = _DIRECT[field]
        elif field in _NESTED or field in _OPTIONAL:
            expression = "json_extract(v.detail,'$." + field + "')"
        else:
            raise ValueError('Unknown normalized projection field: ' + field)
        expressions.append(expression + ' AS "' + field + '"')
    # The sender JSON is interned by the corpus. Cache by exact frozen JSON to
    # preserve historical names while avoiding one JSON decode per message.
    senders, sender_bytes = OrderedDict(), 0
    def sender(text):
        nonlocal sender_bytes
        cached = senders.get(text)
        if cached is not None:
            senders.move_to_end(text)
            return cached[0]
        value = SenderRef(**json.loads(text))
        charge = len(text.encode('utf8')) * 4 + 512
        if charge <= _SENDER_CACHE_BYTES:
            while senders and sender_bytes + charge > _SENDER_CACHE_BYTES:
                _, (_, removed) = senders.popitem(last=False)
                sender_bytes -= removed
            senders[text] = value, charge
            sender_bytes += charge
        return value

    def nested(cls):
        return lambda value: tuple(cls(**item) for item in json.loads(value or '[]'))

    def optional(cls):
        return lambda value: cls(**json.loads(value)) if value is not None else None

    # Plan decoding once, and use integer column positions. sqlite3.Row's named
    # lookup searches columns linearly, which adds substantial work to wide rows.
    decoders = []
    for index, field in enumerate(fields, 1):
        decoder = ({'sender': sender, 'char_count': len, 'kind': MessageKind,
                    'source_details': json.loads}.get(field)
                   or (nested(_NESTED[field]) if field in _NESTED else None)
                   or (optional(_OPTIONAL[field]) if field in _OPTIONAL else None)
                   or (bool if field in BOOLEANS else None))
        if decoder is not None:
            decoders.append((index - 1, decoder))
    for row in sequence._projected_rows(','.join(expressions),
                                        bodies=bool({'text', 'char_count'} & set(fields)),
                                        senders='sender' in fields,
                                        headers=bool({'timestamp_ms', 'hour', 'message_id', 'seq'} & set(fields)),
                                        predicate=predicate):
        values = list(row[1:])
        for index, decoder in decoders:
            values[index] = decoder(values[index])
        yield row_type._make(values)
