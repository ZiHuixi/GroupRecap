"""Metric evaluation cached by dataset identity and exact argument values."""
from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from ..declare.metrics import METRICS
from ..declare.analysis import fingerprint


@dataclass(frozen=True, slots=True)
class Reading:
    value: float | None
    numerator: int
    denominator: int
    n: int
    state: str


@dataclass(frozen=True, slots=True)
class Distribution:
    labels: tuple[str, ...]
    group: tuple[int, ...]
    people: Mapping[str, tuple[int, ...]]


def hour_share(dataset, *, start, end):
    if type(start) is not int or type(end) is not int or not 0 <= start < 24 or not 0 <= end <= 24 or start == end:
        raise ValueError("Invalid hour interval")
    hours = tuple(range(start, end)) if start < end else (*range(start, 24), *range(end))
    def reading(vector):
        numerator, denominator = sum(vector[hour] for hour in hours), sum(vector)
        return Reading(numerator / denominator if denominator else None, numerator, denominator, denominator,
                       "ok" if denominator else "not_applicable")
    return reading(dataset.group_hour), MappingProxyType({pid: reading(vector) for pid, vector in dataset.person_hour.items()})


def distribution(dataset, *, dimension):
    if dimension == "hour":
        return Distribution(tuple("%02d 点" % hour for hour in range(24)), dataset.group_hour, dataset.person_hour)
    if dimension == "weekday":
        return Distribution(("周一", "周二", "周三", "周四", "周五", "周六", "周日"), dataset.group_weekday, dataset.person_weekday)
    if dimension == "month":
        observed = sorted(dataset.group_month)
        def month_number(label):
            year, month = map(int, label.split("-"))
            return year * 12 + month - 1
        months = tuple("%04d-%02d" % (number // 12, number % 12 + 1)
                       for number in range(month_number(observed[0]), month_number(observed[-1]) + 1)) if observed else ()
        def counts(values):
            return tuple(values.get(month, 0) for month in months)
        return Distribution(months, counts(dataset.group_month), MappingProxyType({pid: counts(values) for pid, values in dataset.person_month.items()}))
    raise ValueError("Unknown calendar dimension")


class MetricStore:
    def __init__(self):
        self.cache = {}
        self.evaluations = {}

    def evaluate(self, context, metric_id, arguments):
        decl = METRICS[metric_id]
        if set(arguments) != set(decl.parameters):
            raise ValueError("Metric argument mismatch")
        dataset = getattr(context, decl.dataset)
        key = metric_id, decl.computeRevision, id(dataset), fingerprint(arguments)
        if key not in self.cache:
            if metric_id == "activity.hourShare":
                value = hour_share(dataset, **arguments)
            elif metric_id == "activity.distribution":
                value = distribution(dataset, **arguments)
            else:
                value = dataset
            self.cache[key] = value
            self.evaluations[metric_id] = self.evaluations.get(metric_id, 0) + 1
        return self.cache[key]
