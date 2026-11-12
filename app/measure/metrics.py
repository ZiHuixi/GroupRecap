"""Metric evaluation cached by dataset identity and exact argument values."""

from .metric_activity import calendar_summary, hour_contrast, rhythm, silence, weekend_offset
from .metric_calendar import (
    cohort,
    daily_record,
    golden,
    half_period,
    month_changes,
    month_drift,
    month_leaders,
    night_comparison,
    phase,
    weekly,
)
from .metric_cross import (
    card_crowd,
    cohort_comparison,
    period_comparison,
    population_comparison,
    reply_bond,
)
from .metric_culture import candidate_use, chain_summary, repeat_summary
from .metric_emotes import expression_summary, inventory
from .metric_history import archaeology, event_summary, qa_roles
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
    sentiment,
    surge,
    topic_migration,
    vocabulary_divergence,
    word_preferences,
    word_structure,
)
from .metric_members import member_air, member_ghost, member_summary, member_twins, playful_types
from .metric_messages import (
    cold_share,
    content_repetition,
    flood_runs,
    gap_medians,
    image_bursts,
    length_by_hour,
    length_shape,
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
    proximity,
    relation_events,
    relation_summary,
    shared_targets,
)
from .metric_report import report_readings
from .metric_resources import link_types, media, sticker_popularity, sticker_spread, stickers
from .metric_structure import activity_structure, length_entropy, network_density, repeat_lengths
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
    if (
        type(start) is not int
        or type(end) is not int
        or not 0 <= start < 24
        or not 0 <= end <= 24
        or start == end
    ):
        raise ValueError("Invalid hour interval")
    hours = tuple(range(start, end)) if start < end else (*range(start, 24), *range(end))

    def reading(vector):
        numerator, denominator = sum(vector[hour] for hour in hours), sum(vector)
        return Reading(
            numerator / denominator if denominator else None,
            numerator,
            denominator,
            denominator,
            "ok" if denominator else "not_applicable",
        )

    return reading(dataset.group_hour), MappingProxyType(
        {pid: reading(vector) for pid, vector in dataset.person_hour.items()}
    )


def distribution(dataset, *, dimension):
    if dimension == "hour":
        return Distribution(
            tuple("%02d 点" % hour for hour in range(24)), dataset.group_hour, dataset.person_hour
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
                "%04d-%02d" % (number // 12, number % 12 + 1)
                for number in range(month_number(observed[0]), month_number(observed[-1]) + 1)
            )
            if observed
            else ()
        )

        def counts(values):
            return tuple(values.get(month, 0) for month in months)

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
        "chain.summary": chain_summary,
        "repeat.summary": repeat_summary,
        "culture.numeric": candidate_use,
        "culture.short": candidate_use,
        "culture.memes": candidate_use,
        "population.comparison": population_comparison,
        "resource.cardCrowd": card_crowd,
        "relation.replyBond": reply_bond,
        "cross.cohorts": cohort_comparison,
        "cross.periods": period_comparison,
        "resource.stickerPopularity": sticker_popularity,
        "member.playfulTypes": playful_types,
        "member.twins": member_twins,
        "member.air": member_air,
        "member.ghost": member_ghost,
        "member.summary": member_summary,
        "report.readings": report_readings,
        "relation.qaRoles": qa_roles,
        "relation.archaeology": archaeology,
        "event.summary": event_summary,
        "repeat.lengths": repeat_lengths,
        "message.lengthEntropy": length_entropy,
        "relation.density": network_density,
        "activity.structure": activity_structure,
        "expression.inventory": inventory,
        "expression.summary": expression_summary,
        "activity.denseWindow": golden,
        "activity.nightComparison": night_comparison,
        "activity.monthDrift": month_drift,
        "activity.cohort": cohort,
        "activity.phase": phase,
        "activity.monthLeaders": month_leaders,
        "activity.dailyRecord": daily_record,
        "activity.weekly": weekly,
        "activity.halfPeriod": half_period,
        "activity.monthChanges": month_changes,
        "message.summary": message_summary,
        "message.lengthThreshold": length_threshold,
        "message.gapMedians": gap_medians,
        "message.coldShare": cold_share,
        "message.floodRuns": flood_runs,
        "message.lengthShape": length_shape,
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
        "relation.proximity": proximity,
        "relation.interactions": interaction_pairs,
        "relation.oneArrow": one_arrow,
        "relation.sharedTargets": shared_targets,
        "language.cloud": cloud,
        "language.summary": language_summary,
        "language.density": lexical_density,
        "language.repeatedWords": repeated_words,
        "language.kaomoji": kaomoji,
        "language.preferences": word_preferences,
        "language.punctuationPersona": punctuation_persona,
        "language.pairContributions": pair_contributions,
        "language.divergence": vocabulary_divergence,
        "language.structure": word_structure,
        "language.surge": surge,
        "language.cooccurrence": cooccurrence,
        "language.migration": topic_migration,
        "language.sentiment": sentiment,
        "language.proper": proper_words,
        "resource.linkTypes": link_types,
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
    }
)


class MetricStore:
    def __init__(self):
        self.cache = {}
        self.evaluations = {}

    def evaluate(self, context, metric_id, arguments):
        decl = METRICS[metric_id]
        if set(arguments) != set(decl.parameters):
            raise ValueError("Metric argument mismatch")
        dataset = (
            context.word_mining if decl.dataset == "word_freq" else getattr(context, decl.dataset)
        )
        key = metric_id, decl.computeRevision, id(dataset), fingerprint(arguments)
        if key not in self.cache:
            if metric_id not in METRIC_EVALUATORS:
                raise ValueError("Metric implementation unavailable: " + metric_id)
            value = METRIC_EVALUATORS[metric_id](dataset, **arguments)
            self.cache[key] = value
            self.evaluations[metric_id] = self.evaluations.get(metric_id, 0) + 1
        return self.cache[key]
