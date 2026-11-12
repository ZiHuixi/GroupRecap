"""History and question/answer role metrics."""

from collections import Counter, defaultdict
from .datasets.events import KIND_LABELS
from .datasets.frozen import freeze


def event_summary(dataset):
    return freeze(
        dict(
            monthly={
                month: dict(
                    total=sum(counts.values()),
                    counts=counts,
                    shares={
                        key: round(counts.get(key, 0) / sum(counts.values()) * 100, 1)
                        for key, label in KIND_LABELS
                    },
                )
                for month, counts in dataset.monthly.items()
            },
            personal_types=dataset.personal_types,
            systems=dataset.systems,
            personal_systems=dataset.personal_systems,
            recalls=dataset.recalls,
            event_count=dataset.event_count,
        )
    )


def archaeology(dataset):
    return dataset.necro, dataset.personal_necro, dataset.necro_records


def qa_roles(dataset, *, floor):
    pairs = dataset.qa
    scored = {pair: value for pair, value in pairs.items() if value >= floor} or dict(pairs)
    roles = defaultdict(Counter)
    partners = {}
    for (source, target), value in pairs.items():
        roles[source]["ask"] += value
        roles[target]["answer"] += value
        for me, other in ((source, target), (target, source)):
            if me not in partners or value > partners[me][1]:
                partners[me] = (other, value)
    return freeze(dict(pairs=pairs, scored=scored, roles=roles, partners=partners, floor=floor))
