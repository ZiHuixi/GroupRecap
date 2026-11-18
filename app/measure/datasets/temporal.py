"""Canonical calendar and member activity facts built once per analysis input."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from ..context import local_day, weekday_of, date_label
from .frozen import freeze


@dataclass(frozen=True, slots=True)
class TemporalDataset:
    group_hour: tuple[int, ...]
    person_hour: Mapping[str, tuple[int, ...]]
    group_day: Mapping[int, int]
    person_day: Mapping[str, Mapping[int, int]]
    day_people: Mapping[int, frozenset[str]]
    group_month: Mapping[str, int]
    person_month: Mapping[str, Mapping[str, int]]
    group_weekday: tuple[int, ...]
    person_weekday: Mapping[str, tuple[int, ...]]
    message_count: int
    minute: object
    person_minute: object
    day_chars: object
    hour_details: object
    person_hour_details: object

    @classmethod
    def build(cls, messages, key_of):
        from ..artifacts import CURRENT_BUILD
        if CURRENT_BUILD.get() and hasattr(messages,'scope_id'):
            from .temporal_sql import build
            return build(messages,key_of)
        group_hour = [0] * 24
        person_hour = defaultdict(lambda: [0] * 24)
        group_day = Counter()
        person_day = defaultdict(Counter)
        day_people = defaultdict(set)
        group_month = Counter()
        person_month = defaultdict(Counter)
        group_weekday = [0] * 7
        person_weekday = defaultdict(lambda: [0] * 7)
        minute, person_minute = Counter(), defaultdict(Counter)
        day_chars = Counter()
        def detail():
            return dict(images=0, kinds=Counter(), members=set())
        hour_details = defaultdict(detail)
        person_hour_details = defaultdict(lambda: defaultdict(detail))

        for message in messages:
            key = key_of(message.sender)
            hour = int(message.hour)
            day = local_day(message.timestamp_ms)
            month = date_label(day)[:7]
            weekday = weekday_of(day)
            group_hour[hour] += 1
            for row in (hour_details[hour], person_hour_details[key][hour]) if key else (hour_details[hour],):
                row["images"] += message.image_count
                row["kinds"][str(getattr(message.kind, "value", message.kind))] += 1
                if key:
                    row["members"].add(key)
            group_day[day] += 1
            group_month[month] += 1
            group_weekday[weekday] += 1
            minute[message.timestamp_ms // 60000] += 1
            day_chars[day] += message.char_count
            if key:
                person_minute[key][message.timestamp_ms // 60000] += 1
                person_hour[key][hour] += 1
                person_day[key][day] += 1
                day_people[day].add(key)
                person_month[key][month] += 1
                person_weekday[key][weekday] += 1

        return cls(
            tuple(group_hour),
            freeze(person_hour),
            freeze(group_day),
            freeze(person_day),
            freeze(day_people),
            freeze(group_month),
            freeze(person_month),
            tuple(group_weekday),
            freeze(person_weekday),
            len(messages),
            *(
                freeze(value)
                for value in (
                    minute,
                    person_minute,
                    day_chars,
                    hour_details,
                    person_hour_details,
                )
            ),
        )

    def hours_for(self, person):
        return self.person_hour.get(person, (0,) * 24)

    def days_for(self, person):
        return self.person_day.get(person, {})

    def months_for(self, person):
        return self.person_month.get(person, {})

    def weekdays_for(self, person):
        return self.person_weekday.get(person, (0,) * 7)
