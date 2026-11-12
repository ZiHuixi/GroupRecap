"""One pass over four mutually exclusive visual-expression categories.

Named glyph inventories and occurrence counts are distinct: exports may provide
counts without names. Temporal rows include all four categories, once per use.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass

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
    packages: object
    personal_packages: object
    varieties: object
    kinds: object
    people_kinds: object
    personal_kinds: object
    temporal: object
    personal_temporal: object
    bare: object
    multi: object
    personal_multi: object
    messages: int
    people: int

    @classmethod
    def build(cls, messages, key_of):
        names = {kind: Counter() for kind in ("emoji", "face", "market")}
        personal = {kind: defaultdict(Counter) for kind in names}
        users = {kind: defaultdict(set) for kind in names}
        packages, personal_packages, varieties = Counter(), defaultdict(Counter), defaultdict(set)
        kinds, personal_kinds = Counter(), defaultdict(Counter)
        axes = ("hour", "week", "month", "day", "heat")
        temporal = {axis: Counter() for axis in axes}
        personal_temporal = {axis: defaultdict(Counter) for axis in axes}
        bare, multi, personal_multi, senders = Counter(), Counter(), Counter(), set()
        for message in messages:
            pid = key_of(message.sender)
            if pid:
                senders.add(pid)
            glyphs = [
                glyph
                for cluster, kind in clusters(message.text or "")
                if (glyph := norm(cluster)) and glyph[0] not in BW and (kind != "flag" or FLAG_OK)
            ]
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
            if len(glyphs) == 1 and message.text.strip() == glyphs[0]:
                bare[pid] += 1
            if len(glyphs) >= 2:
                multi["repeat" if len(set(glyphs)) == 1 else "mix"] += 1
                if pid:
                    personal_multi[pid] += 1
            total = sum(counts.values())
            if total:
                day = local_day(message.timestamp_ms)
                hour = (message.timestamp_ms // 3600000 + 8) % 24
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
                    packages,
                    personal_packages,
                    varieties,
                    kinds,
                    people_kinds,
                    personal_kinds,
                    temporal,
                    personal_temporal,
                    bare,
                    multi,
                    personal_multi,
                )
            ),
            len(messages),
            len(senders),
        )
