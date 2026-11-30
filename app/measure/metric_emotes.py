"""Reusable expression inventories, concentration readings and time peaks."""

from dataclasses import dataclass

from .datasets.frozen import freeze
from .toolkit.emoji import cat_of


@dataclass(frozen=True, slots=True)
class Inventory:
    dataset: object
    counts: object
    users: object
    personal: object
    categories: object
    personal_categories: object


def inventory(dataset, *, kind):
    counts = dataset.names[kind]
    personal = dataset.personal_names[kind]
    category = cat_of if kind == "emoji" else lambda _: ""

    def categorize(values):
        from collections import Counter

        result = Counter()
        for label, count in values.items():
            result[category(label)] += count
        return result

    return Inventory(
        dataset,
        counts,
        freeze({label: len(users) for label, users in dataset.users[kind].items()}),
        personal,
        freeze(categorize(counts)),
        freeze({pid: categorize(row) for pid, row in personal.items()}),

    )


def ranked_emote_choices(counts, limit=4):
    """Small, deterministic per-member shelf; tie-break matches best_of."""
    return [
        {"label": str(label), "count": int(count)}
        for label, count in sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))[:limit]
    ]


def expression_summary(dataset):
    return dataset
