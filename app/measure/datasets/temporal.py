"""Canonical calendar and member activity facts built once per analysis input."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from ..context import local_day, weekday_of, date_label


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

        for message in messages:
            key = key_of(message.sender)
            hour = int(message.hour)
            day = local_day(message.timestamp_ms)
            month = date_label(day)[:7]
            weekday = weekday_of(day)
            group_hour[hour] += 1
            group_day[day] += 1
            group_month[month] += 1
            group_weekday[weekday] += 1
            if key:
                person_hour[key][hour] += 1
                person_day[key][day] += 1
                day_people[day].add(key)
                person_month[key][month] += 1
                person_weekday[key][weekday] += 1

        return cls(
            tuple(group_hour),
            MappingProxyType({key: tuple(values) for key, values in person_hour.items()}),
            MappingProxyType(dict(group_day)),
            MappingProxyType({key: MappingProxyType(dict(values)) for key, values in person_day.items()}),
            MappingProxyType({day: frozenset(keys) for day, keys in day_people.items()}),
            MappingProxyType(dict(group_month)),
            MappingProxyType({key: MappingProxyType(dict(values)) for key, values in person_month.items()}),
            tuple(group_weekday),
            MappingProxyType({key: tuple(values) for key, values in person_weekday.items()}),
            len(messages),
        )

    def hours_for(self, person):
        return self.person_hour.get(person, (0,) * 24)

    def days_for(self, person):
        return self.person_day.get(person, {})

    def months_for(self, person):
        return self.person_month.get(person, {})

    def weekdays_for(self, person):
        return self.person_weekday.get(person, (0,) * 7)
