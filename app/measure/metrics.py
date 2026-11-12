"""Metric evaluation cached by dataset identity and exact argument values."""
from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from ..declare.metrics import METRICS
from ..declare.analysis import fingerprint
from .metric_resources import stickers, sticker_spread, media
from .metric_activity import calendar_summary, silence, rhythm, weekend_offset, hour_contrast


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


def co_participation(dataset):
    """RepeatDataset already stores unique participants and member-pair counts."""
    return dataset


METRIC_EVALUATORS = MappingProxyType({
    "activity.hourShare": hour_share,
    "activity.distribution": distribution,
    "repeat.coParticipation": co_participation,
    "resource.stickers": stickers,
    "resource.stickerSpread": sticker_spread,
    "resource.media": media,
    "activity.calendar": calendar_summary,
    "activity.silence": silence,
    "activity.rhythm": rhythm,
    "activity.weekendOffset": weekend_offset,
    "activity.hourContrast": hour_contrast,
})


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
            if metric_id not in METRIC_EVALUATORS:
                raise ValueError("Metric implementation unavailable: " + metric_id)
            value = METRIC_EVALUATORS[metric_id](dataset, **arguments)
            self.cache[key] = value
            self.evaluations[metric_id] = self.evaluations.get(metric_id, 0) + 1
        return self.cache[key]
