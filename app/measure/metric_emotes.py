"""Reusable expression inventories, concentration readings and time peaks."""

from dataclasses import dataclass

from .context import entropy, gini
from .datasets.frozen import freeze
from .toolkit.emoji import cat_of
from .toolkit.emote_labels import _mood_of


@dataclass(frozen=True, slots=True)
class Inventory:
    dataset: object
    counts: object
    users: object
    personal: object
    categories: object
    personal_categories: object
    total: int
    distinct: int
    concentration: float
    spread: float
    top: object
    personal_spread: object


def inventory(dataset, *, kind):
    counts = dataset.names[kind]
    personal = dataset.personal_names[kind]
    category = cat_of if kind == "emoji" else _mood_of

    def categorize(values):
        from collections import Counter

        result = Counter()
        for label, count in values.items():
            result[category(label)] += count
        return result

    values = sorted(counts.values(), reverse=True)
    return Inventory(
        dataset,
        counts,
        freeze({label: len(users) for label, users in dataset.users[kind].items()}),
        personal,
        freeze(categorize(counts)),
        freeze({pid: categorize(row) for pid, row in personal.items()}),
        sum(values),
        len(counts),
        gini(values),
        entropy(values),
        freeze({n: sum(values[:n]) for n in (3, 10, 30)}),
        freeze({pid: entropy(list(row.values())) for pid, row in personal.items()}),
    )


def expression_summary(dataset):
    return dataset
