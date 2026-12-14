"""Member observations and seven-period cross tables, collected once."""

import json

from ...corpus import Corpus
from ...corpus.projections import HOUR_SQL, TIMESTAMP_SQL, fact_rows
from ...corpus.snapshot import MessageSequence
from ...ingest.models import SenderRef
from dataclasses import dataclass
from collections import Counter, defaultdict
from .frozen import freeze
from ..context import local_day
from ..toolkit.emoji import clusters

HOUR_BUCKETS = (
    ("凌晨 0–5", 0, 6),
    ("早上 6–8", 6, 9),
    ("上午 9–11", 9, 12),
    ("午间 12–13", 12, 14),
    ("下午 14–17", 14, 18),
    ("傍晚 18–22", 18, 23),
    ("深夜 23", 23, 24),
)


_LABELS = tuple(label for label, start, stop in HOUR_BUCKETS for _ in range(start, stop))


def cube():
    return dict(count=0, images=0, emotes=0, kinds=Counter(), people=set())


@dataclass(frozen=True, slots=True)
class MemberDataset:
    people: object
    periods: object
    personal_periods: object
    adjacent: tuple
    active_days: int

    @classmethod
    def build(cls, messages, identity, relations):
        people = {
            pid: dict(
                count=0,
                chars=0,
                images=0,
                stickers=0,
                faces=0,
                market=0,
                emoji_glyphs=0,
                replies=0,
                mentions=0,
                links=0,
                hours=[0] * 24,
                days=set(),
                lengths=Counter(),
                first_ts=0,
                aliases=tuple(sender.aliases or ()),
                title=sender.title or "",
                uin=sender.uin or "",
                sort_key=identity.sort_key(pid),
                received=relations.received.get(pid, 0),
                mentioned=relations.mentioned.get(pid, 0),
            )
            for pid, sender in identity.senders.items()
        }
        periods = defaultdict(cube)
        personal = defaultdict(lambda: defaultdict(cube))
        days = set()
        def observations():
            previous = None
            for (pid, stamp, hour, kind, text, images, faces, market, stickers,
                 reply, mentions, link) in _observations(messages, identity.key_of):
                day = local_day(stamp)
                days.add(day)
                label = _LABELS[hour]
                emotes = faces + market + stickers
                for row in (periods[label], personal[pid][label]) if pid else (periods[label],):
                    row["count"] += 1
                    row["images"] += images
                    row["emotes"] += emotes
                    row["kinds"][kind] += 1
                    if pid:
                        row["people"].add(pid)
                if pid in people:
                    row = people[pid]
                    row['count'] += 1
                    chars = len(text)
                    row['chars'] += chars
                    row['images'] += images
                    row['stickers'] += stickers
                    row['faces'] += faces
                    row['market'] += market
                    row['emoji_glyphs'] += len(clusters(text))
                    row['replies'] += reply
                    row['mentions'] += mentions
                    row['links'] += link
                    row["hours"][hour] += 1
                    row["days"].add(day)
                    row["lengths"][chars] += 1
                    if not row["first_ts"]:
                        row["first_ts"] = stamp
                if previous is not None and previous[0]:
                    yield previous[0], (stamp - previous[1]) / 1000
                previous = pid, stamp

        from ..artifacts import CURRENT_BUILD
        build = CURRENT_BUILD.get()
        adjacent = (build[0].rows(build[1], 'member-adjacent', observations())
                    if build else tuple(observations()))
        return cls(freeze(people), freeze(periods), freeze(personal), adjacent, len(days))


def _observations(messages, key_of):
    if isinstance(messages, MessageSequence):
        with Corpus(messages.path, readonly=True) as corpus:
            senders = {sender: key_of(SenderRef(**json.loads(value)))
                       for sender, value in corpus.db.execute('SELECT sender_id,value FROM senders')}
        for row in messages._projected_rows(f"""v.sender_id,{TIMESTAMP_SQL},{HOUR_SQL},v.kind,
            b.original_text,v.image_count,v.face_count,v.market_face_count,v.sticker_count,
            json_type(v.detail,'$.reply_to')='object',
            CASE WHEN json_array_length(v.detail,'$.mentions')>0 THEN (
                SELECT count(*) FROM json_each(v.detail,'$.mentions')
                WHERE json_extract(value,'$.at_type') IS NOT 1) ELSE 0 END,v.has_link""", senders=False):
            _, sender, stamp, hour, kind, text, images, faces, market, stickers, reply, mentions, link = row
            yield (senders[sender], stamp, hour, kind, text, images, faces, market, stickers,
                   bool(reply), mentions, bool(link))
        return
    fields = ('sender', 'timestamp_ms', 'hour', 'kind', 'text', 'image_count', 'face_count',
              'market_face_count', 'sticker_count', 'reply_to', 'mentions', 'has_link')
    for message in fact_rows(messages, fields):
        yield (key_of(message.sender), message.timestamp_ms, message.hour,
               str(getattr(message.kind, 'value', message.kind)), message.text,
               message.image_count, message.face_count, message.market_face_count, message.sticker_count,
               message.reply_to is not None, sum(mention.at_type != 1 for mention in message.mentions),
               bool(message.has_link))
