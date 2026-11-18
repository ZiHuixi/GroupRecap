"""History and question/answer role metrics."""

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
    return (dataset.necro, dataset.personal_necro, dataset.necro_records)


def newcomers(dataset):
    """Only identified join events establish membership in the newcomer cohort."""
    people = {pid: dict(joined=True, joinTs=row["ts"], events=row["events"],
                        messages=dataset.newcomer_activity[pid][0], days=dataset.newcomer_activity[pid][1])
              for pid, row in dataset.joins.items()}
    unresolved = dataset.join_unknown
    return freeze(dict(people=people, unresolvedEvents=unresolved))
