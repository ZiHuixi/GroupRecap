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
    month_hour: object
    person_month_hour: object
    day_hour: object
    person_day_hour: object
    day_chars: object
    person_chars: object
    hour_details: object
    person_hour_details: object

    @classmethod
    def build(cls, messages, key_of):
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
        month_hour, person_month_hour = (
            defaultdict(lambda: [0] * 24),
            defaultdict(lambda: defaultdict(lambda: [0] * 24)),
        )
        day_hour, person_day_hour = defaultdict(set), defaultdict(lambda: defaultdict(set))
        day_chars, person_chars = Counter(), Counter()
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
            month_hour[month][hour] += 1
            day_hour[day].add(hour)
            day_chars[day] += message.char_count
            if key:
                person_minute[key][message.timestamp_ms // 60000] += 1
                person_month_hour[key][month][hour] += 1
                person_day_hour[key][day].add(hour)
                person_chars[key] += message.char_count
                person_hour[key][hour] += 1
                person_day[key][day] += 1
                day_people[day].add(key)
                person_month[key][month] += 1
                person_weekday[key][weekday] += 1

        return cls(
            tuple(group_hour),
            MappingProxyType({key: tuple(values) for key, values in person_hour.items()}),
            MappingProxyType(dict(group_day)),
            MappingProxyType(
                {key: MappingProxyType(dict(values)) for key, values in person_day.items()}
            ),
            MappingProxyType({day: frozenset(keys) for day, keys in day_people.items()}),
            MappingProxyType(dict(group_month)),
            MappingProxyType(
                {key: MappingProxyType(dict(values)) for key, values in person_month.items()}
            ),
            tuple(group_weekday),
            MappingProxyType({key: tuple(values) for key, values in person_weekday.items()}),
            len(messages),
            *(
                freeze(value)
                for value in (
                    minute,
                    person_minute,
                    month_hour,
                    person_month_hour,
                    day_hour,
                    person_day_hour,
                    day_chars,
                    person_chars,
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
