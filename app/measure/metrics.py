"""Metric evaluation cached by dataset identity and exact argument values."""

from .metric_activity import calendar_summary, hour_contrast, rhythm, silence, weekend_offset
from .metric_calendar import daily_record, golden, half_period, month_changes, month_leaders
from .metric_cross import card_crowd, cohort_comparison, population_comparison
from .metric_culture import candidate_use, repeat_summary
from .metric_emotes import expression_summary, inventory
from .metric_history import archaeology, event_summary, newcomers
from .metric_language import (
    cloud,
    cooccurrence,
    kaomoji,
    language_summary,
    lexical_density,
    pair_contributions,
    proper_words,
    punctuation_persona,
    repeated_words,
    surge,
    topic_migration,
    vocabulary_divergence,
    word_preferences,
)
from .metric_members import member_returns, member_summary, member_twins, playful_types
from .metric_messages import (
    cold_share,
    content_repetition,
    flood_runs,
    gap_medians,
    image_bursts,
    length_by_hour,
    length_threshold,
    message_flags,
    message_records,
    message_summary,
)
from .metric_relations import (
    cited_share,
    graph_topology,
    ignored,
    interaction_pairs,
    one_arrow,
    pagerank,
    participation,
    relation_events,
    relation_summary,
)
from .metric_report import quality_readings, report_readings
from .metric_resources import link_types, media, sticker_spread, stickers
from .metric_structure import activity_structure
from dataclasses import dataclass
from types import MappingProxyType
from collections import OrderedDict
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
    if (
        type(start) is not int
        or type(end) is not int
        or (not 0 <= start < 24)
        or (not 0 <= end <= 24)
        or (start == end)
    ):
        raise ValueError("Invalid hour interval")
    hours = tuple(range(start, end)) if start < end else (*range(start, 24), *range(end))

    def reading(vector):
        numerator, denominator = (sum((vector[hour] for hour in hours)), sum(vector))
        return Reading(
            numerator / denominator if denominator else None,
            numerator,
            denominator,
            denominator,
            "ok" if denominator else "not_applicable",
        )

    return (
        reading(dataset.group_hour),
        MappingProxyType({pid: reading(vector) for pid, vector in dataset.person_hour.items()}),
    )


def distribution(dataset, *, dimension):
    if dimension == "hour":
        return Distribution(
            tuple(("%02d 点" % hour for hour in range(24))), dataset.group_hour, dataset.person_hour
        )
    if dimension == "weekday":
        return Distribution(
            ("周一", "周二", "周三", "周四", "周五", "周六", "周日"),
            dataset.group_weekday,
            dataset.person_weekday,
        )
    if dimension == "month":
        observed = sorted(dataset.group_month)

        def month_number(label):
            year, month = map(int, label.split("-"))
            return year * 12 + month - 1

        months = (
            tuple(
                (
                    "%04d-%02d" % (number // 12, number % 12 + 1)
                    for number in range(month_number(observed[0]), month_number(observed[-1]) + 1)
                )
            )
            if observed
            else ()
        )

        def counts(values):
            return tuple((values.get(month, 0) for month in months))

        return Distribution(
            months,
            counts(dataset.group_month),
            MappingProxyType({pid: counts(values) for pid, values in dataset.person_month.items()}),
        )
    raise ValueError("Unknown calendar dimension")


def co_participation(dataset):
    """RepeatDataset already stores unique participants and member-pair counts."""
    return dataset


METRIC_EVALUATORS = MappingProxyType(
    {
        "relation.citedShare": cited_share,
        "relation.participation": participation,
        "repeat.summary": repeat_summary,
        "culture.numeric": candidate_use,
        "culture.short": candidate_use,
        "culture.memes": candidate_use,
        "population.comparison": population_comparison,
        "resource.cardCrowd": card_crowd,
        "cross.cohorts": cohort_comparison,
        "member.playfulTypes": playful_types,
        "member.twins": member_twins,
        "member.returns": member_returns,
        "member.summary": member_summary,
        "report.readings": report_readings,
        "report.quality": quality_readings,
        "relation.archaeology": archaeology,
        "event.summary": event_summary,
        "event.newcomers": newcomers,
        "activity.structure": activity_structure,
        "expression.inventory": inventory,
        "expression.summary": expression_summary,
        "activity.denseWindow": golden,
        "activity.monthLeaders": month_leaders,
        "activity.dailyRecord": daily_record,
        "activity.halfPeriod": half_period,
        "activity.monthChanges": month_changes,
        "message.summary": message_summary,
        "message.lengthThreshold": length_threshold,
        "message.gapMedians": gap_medians,
        "message.coldShare": cold_share,
        "message.floodRuns": flood_runs,
        "message.lengthByHour": length_by_hour,
        "message.contentRepetition": content_repetition,
        "message.records": message_records,
        "message.imageBursts": image_bursts,
        "message.flags": message_flags,
        "relation.events": relation_events,
        "relation.summary": relation_summary,
        "relation.topology": graph_topology,
        "relation.pagerank": pagerank,
        "relation.ignored": ignored,
        "relation.interactions": interaction_pairs,
        "relation.oneArrow": one_arrow,
        "language.cloud": cloud,
        "language.summary": language_summary,
        "language.density": lexical_density,
        "language.repeatedWords": repeated_words,
        "language.kaomoji": kaomoji,
        "language.preferences": word_preferences,
        "language.punctuationPersona": punctuation_persona,
        "language.pairContributions": pair_contributions,
        "language.divergence": vocabulary_divergence,
        "language.surge": surge,
        "language.cooccurrence": cooccurrence,
        "language.migration": topic_migration,
        "language.proper": proper_words,
        "resource.linkTypes": link_types,
        "activity.hourShare": hour_share,
        "activity.distribution": distribution,
        "repeat.coParticipation": co_participation,
        "resource.stickers": stickers,
        "resource.stickerSpread": sticker_spread,
        "resource.media": media,
        "share.summary": lambda dataset: dataset,
        "activity.calendar": calendar_summary,
        "activity.silence": silence,
        "activity.rhythm": rhythm,
        "activity.weekendOffset": weekend_offset,
        "activity.hourContrast": hour_contrast,
    }
)


class MetricStore:
    def __init__(self,artifacts=None):
        self.cache = OrderedDict()
        self.evaluations = {}
        self.artifacts = artifacts
        self.charges,self.cache_bytes = {},0
        self.budget = 128*1024*1024

    def evaluate(self, context, metric_id, arguments):
        from ..infra.performance import span
        with span('metric', metric_id) as measurement:
            return self._evaluate(context, metric_id, arguments, measurement)

    def _evaluate(self, context, metric_id, arguments, measurement):
        decl = METRICS[metric_id]
        if set(arguments) != set(decl.parameters):
            raise ValueError("Metric argument mismatch")
        dataset = (
            context.word_mining if decl.dataset == "word_freq" else getattr(context, decl.dataset)
        )
        source_identity = getattr(context,'source_signatures',{}).get(decl.dataset)
        key = (metric_id, decl.computeRevision, source_identity or id(dataset), fingerprint(arguments))
        measurement['cache'] = 'memory'
        if key not in self.cache:
            if metric_id not in METRIC_EVALUATORS:
                raise ValueError("Metric implementation unavailable: " + metric_id)
            signature = fingerprint(['metric-v1',key])
            artifacts = self.artifacts if source_identity else None
            stored = artifacts.load(signature) if artifacts else None
            if stored is not None:
                value,charge = stored
                measurement['cache'] = 'disk'
            else:
                measurement['cache'] = 'build'
                from .artifacts import CURRENT_BUILD
                token = CURRENT_BUILD.set((artifacts,signature) if artifacts else None)
                if artifacts:
                    artifacts.freeze_counter = 0
                try:
                    value = METRIC_EVALUATORS[metric_id](dataset, **arguments)
                finally:
                    CURRENT_BUILD.reset(token)
                charge = artifacts.save(signature,value) if artifacts else 0
                self.evaluations[metric_id] = self.evaluations.get(metric_id, 0) + 1
            self.cache[key] = value
            self.charges[key] = charge
            self.cache_bytes += charge
        self.cache.move_to_end(key)
        value = self.cache[key]
        while self.cache_bytes > self.budget and self.cache:
            expired,_ = self.cache.popitem(last=False)
            self.cache_bytes -= self.charges.pop(expired)
        return value
