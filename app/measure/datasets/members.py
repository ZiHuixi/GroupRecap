"""Member observations and seven-period cross tables, collected once."""

from ...corpus.projections import fact_rows
from dataclasses import dataclass
from collections import Counter, defaultdict
from .frozen import freeze
from ..context import local_day

HOUR_BUCKETS = (
    ("凌晨 0–5", 0, 6),
    ("早上 6–8", 6, 9),
    ("上午 9–11", 9, 12),
    ("午间 12–13", 12, 14),
    ("下午 14–17", 14, 18),
    ("傍晚 18–22", 18, 23),
    ("深夜 23", 23, 24),
)


def hour_bucket(hour):
    return next(label for label, left, right in HOUR_BUCKETS if left <= hour < right)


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
            for m in fact_rows(messages, ('sender', 'timestamp_ms', 'hour', 'kind', 'char_count', 'image_count', 'face_count', 'market_face_count', 'sticker_count', 'reply_to', 'mentions', 'has_link')):
                pid = identity.key_of(m.sender)
                day = local_day(m.timestamp_ms)
                days.add(day)
                label = hour_bucket(m.hour)
                for row in (periods[label], personal[pid][label]) if pid else (periods[label],):
                    row["count"] += 1
                    row["images"] += m.image_count
                    row["emotes"] += m.face_count + m.market_face_count + m.sticker_count
                    row["kinds"][str(getattr(m.kind, "value", m.kind))] += 1
                    if pid:
                        row["people"].add(pid)
                if pid in people:
                    row = people[pid]
                    for k, n in (
                        ("count", 1),
                        ("chars", m.char_count),
                        ("images", m.image_count),
                        ("stickers", m.sticker_count),
                        ("faces", m.face_count),
                        ("market", m.market_face_count),
                        ("replies", m.reply_to is not None),
                        ("mentions", sum(x.at_type != 1 for x in m.mentions)),
                        ("links", bool(m.has_link)),
                    ):
                        row[k] += n
                    row["hours"][m.hour] += 1
                    row["days"].add(day)
                    row["lengths"][m.char_count] += 1
                    if not row["first_ts"]:
                        row["first_ts"] = m.timestamp_ms
                if previous is not None and previous[0]:
                    yield previous[0], (m.timestamp_ms - previous[1]) / 1000
                previous = pid, m.timestamp_ms

        from ..artifacts import CURRENT_BUILD
        build = CURRENT_BUILD.get()
        adjacent = (build[0].rows(build[1], 'member-adjacent', observations())
                    if build else tuple(observations()))
        return cls(freeze(people), freeze(periods), freeze(personal), adjacent, len(days))
