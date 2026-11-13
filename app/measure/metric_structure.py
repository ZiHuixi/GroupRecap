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
        )
    )
