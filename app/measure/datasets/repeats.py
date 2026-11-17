"""Canonical repeat-event facts shared by social, cross and play views."""

from collections import Counter
from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping
from .frozen import freeze
from ..artifacts import CURRENT_BUILD


@dataclass(frozen=True, slots=True)
class RepeatDataset:
    events: tuple
    pair_counts: Mapping[tuple[str, str], int]
    member_counts: Mapping[str, int]

    followers: Mapping[str, int]
    initiators: Mapping[str, int]

    @classmethod
    def build(cls, repeat_result):
        events = getattr(repeat_result, "events", repeat_result or ()) or ()
        if not CURRENT_BUILD.get():
            events = tuple(events)
        pairs = Counter()
        members = Counter()
        for event in events:
            keys = sorted(set(getattr(event, "participant_keys", ()) or ()))
            for left_index, left in enumerate(keys):
                members[left] += 1
                for right in keys[left_index + 1 :]:
                    pairs[(left, right)] += 1
        return cls(
            events,
            freeze(pairs),
            freeze(members),
            MappingProxyType(dict(getattr(repeat_result, "followers", {}) or {})),
            MappingProxyType(dict(getattr(repeat_result, "initiators", {}) or {})),
        )

    def for_person(self, person):
        return self.member_counts.get(person, 0)
