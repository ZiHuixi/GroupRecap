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
    return (dataset.necro, dataset.personal_necro, dataset.necro_records)


def newcomers(dataset):
    """Only identified join events establish membership in the newcomer cohort."""
    counts, days = Counter(), defaultdict(set)
    for pid, ts in dataset.messages:
        joined = dataset.joins.get(pid)
        if joined and ts >= joined["ts"]:
            counts[pid] += 1
            from datetime import datetime, timezone, timedelta
            days[pid].add(datetime.fromtimestamp(ts / 1000, timezone(timedelta(hours=8))).date())
    from datetime import datetime, timezone, timedelta
    people = {pid: dict(joined=True, joinTs=row["ts"], events=row["events"],
                        messages=counts[pid], days=len(days[pid])) for pid, row in dataset.joins.items()}
    unresolved = dataset.join_unknown
    return freeze(dict(people=people, unresolvedEvents=unresolved))
