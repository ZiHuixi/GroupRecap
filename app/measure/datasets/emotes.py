"""One pass over four mutually exclusive visual-expression categories.

Named glyph inventories and occurrence counts are distinct: exports may provide
counts without names. Temporal rows include all four categories, once per use.
"""

from collections import Counter, defaultdict
from ...corpus.projections import fact_rows
from ...ingest.models import hour_from_ms
from dataclasses import dataclass
from functools import lru_cache

from ..context import local_day, date_label, weekday_of
from ..toolkit.emoji import BW, FLAG_OK, clusters, norm
from ..toolkit.emote_labels import _bare
from .frozen import freeze

KINDS = ("face", "market", "sticker", "emoji")


@dataclass(frozen=True, slots=True)
class EmoteDataset:
    names: object
    personal_names: object
    users: object
    face_ids: object
    personal_face_ids: object
    packages: object
    personal_packages: object
    varieties: object
    kinds: object
    people_kinds: object
    personal_kinds: object
    temporal: object
    personal_temporal: object
    messages: int
    people: int

    @classmethod
    def build(cls, messages, key_of):
        names = {kind: Counter() for kind in ("emoji", "face", "market")}
        personal = {kind: defaultdict(Counter) for kind in names}
        users = {kind: defaultdict(set) for kind in names}
        face_ids = defaultdict(Counter)
        personal_face_ids = defaultdict(lambda: defaultdict(Counter))
        packages, personal_packages, varieties = Counter(), defaultdict(Counter), defaultdict(set)
        kinds, personal_kinds = Counter(), defaultdict(Counter)
        axes = ("hour", "week", "month", "day", "heat")
        temporal = {axis: Counter() for axis in axes}
        personal_temporal = {axis: defaultdict(Counter) for axis in axes}
        senders = set()
        def glyph_inventory(text):
            return tuple(glyph for cluster, kind in clusters(text)
                         if (glyph := norm(cluster)) and glyph[0] not in BW and (kind != "flag" or FLAG_OK))

        cached_glyphs = lru_cache(maxsize=16384)(glyph_inventory)
        zero_counts = dict.fromkeys(KINDS, 0)
        for message in fact_rows(messages, ('sender', 'timestamp_ms', 'text', 'faces', 'market_faces', 'face_count', 'market_face_count', 'sticker_count')):
            pid = key_of(message.sender)
            if pid:
                senders.add(pid)
            text = message.text or ""
            glyphs = cached_glyphs(text) if len(text) <= 128 else glyph_inventory(text)
            if not (glyphs or message.faces or message.market_faces or message.face_count
                    or message.market_face_count or message.sticker_count):
                if not kinds:
                    kinds.update(zero_counts)
                if pid and pid not in personal_kinds:
                    personal_kinds[pid].update(zero_counts)
                continue
            # Unicode inventories have always excluded unresolvable senders;
            # temporal totals still include their observable expressions.
            inventories = {
                "emoji": glyphs if pid else [],
                "face": [_bare(face.name) for face in message.faces],
                "market": [_bare(face.name) for face in message.market_faces],
            }
            for kind, values in inventories.items():
                for label in values:
                    if label:
                        names[kind][label] += 1
                        if pid:
                            personal[kind][pid][label] += 1
                            users[kind][label].add(pid)
            for face in message.faces:
                label = _bare(face.name)
                if label and face.face_id and face.face_id.isascii() and face.face_id.isdecimal():
                    face_ids[label][face.face_id] += 1
                    if pid:
                        personal_face_ids[pid][label][face.face_id] += 1
            for face in message.market_faces:
                if face.package_id:
                    package = int(face.package_id)
                    packages[package] += 1
                    if pid:
                        personal_packages[pid][package] += 1
                    if label := _bare(face.name):
                        varieties[package].add(label)
            counts = dict(
                zip(
                    KINDS,
                    (
                        message.face_count,
                        message.market_face_count,
                        message.sticker_count,
                        len(glyphs),
                    ),
                )
            )
            kinds.update(counts)
            if pid:
                personal_kinds[pid].update(counts)
            total = sum(counts.values())
            if total:
                day = local_day(message.timestamp_ms)
                hour = hour_from_ms(message.timestamp_ms)
                weekday = weekday_of(day)
                coordinates = (hour, weekday, date_label(day)[:7], day, (weekday, hour))
                for axis, key in zip(axes, coordinates):
                    temporal[axis][key] += total
                    if pid:
                        personal_temporal[axis][pid][key] += total
        people_kinds = {
            kind: sum(row[kind] > 0 for row in personal_kinds.values()) for kind in KINDS
        }
        return cls(
            *(
                freeze(value)
                for value in (
                    names,
                    personal,
                    users,
                    face_ids,
                    personal_face_ids,
                    packages,
                    personal_packages,
                    varieties,
                    kinds,
                    people_kinds,
                    personal_kinds,
                    temporal,
                    personal_temporal,
                )
            ),
            len(messages),
            len(senders),
        )
