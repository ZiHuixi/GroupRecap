"""Concentration and repeat shape formulae, independent of report outputs."""

from collections import Counter, defaultdict
import math
from .context import entropy, gini, median
from .datasets.frozen import freeze


def activity_structure(dataset):
    counts = sorted(
        (sum(days.values()) for days in dataset.person_day.values() if days), reverse=True
    )
    total = sum(counts)
    top = max(1, round(len(counts) * 0.2))
    return freeze(
        dict(
            counts=counts,
            total=total,
            top=top,
            topCount=sum(counts[:top]),
            share=sum(counts[:top]) / total if total else None,
            gini=gini(counts) if len(counts) > 1 else None,
            hhi=sum((n / total) ** 2 for n in counts) if total else None,
            entropy=entropy(dataset.group_hour),
            ceiling=math.log2(24),
        )
    )


def network_density(dataset, *, people):
    edges = sum(len(row) for row in dataset.weighted.values()) // 2
    possible = people * (people - 1) / 2
    return freeze(
        dict(
            nodes=people,
            edges=edges,
            possible=possible,
            value=edges / possible if possible else None,
        )
    )


def length_entropy(dataset, *, width):
    buckets = Counter()
    for length, n in dataset.length_counts.items():
        buckets[length // width] += n
    return freeze(dict(buckets=len(buckets), entropy=entropy(list(buckets.values())), width=width))


def repeat_lengths(dataset):
    lengths = []
    personal = defaultdict(list)
    for event in dataset.events:
        n = int(event.count or 0)
        if n <= 0:
            continue
        lengths.append(n)
        for pid in set(event.participant_keys) | {event.initiator_key}:
            if pid:
                personal[pid].append(n)
    edges = (2, 3, 5, 10, 20, 50, float("inf"))
    return freeze(
        dict(
            lengths=lengths,
            median=median(lengths) if lengths else None,
            bins=[sum(left <= n < right for n in lengths) for left, right in zip(edges, edges[1:])],
            personal={pid: (max(rows), len(rows)) for pid, rows in personal.items()},
        )
    )
