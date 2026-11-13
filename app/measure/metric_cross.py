"""Cross-dimension formulae over shared member, reply and resource observations."""

from collections import Counter
from .datasets.members import HOUR_BUCKETS
from .datasets.frozen import freeze
from .context import median


def cohort_comparison(dataset, *, mode, floor, seconds):
    people = {pid: row for pid, row in dataset.people.items() if row["count"]}
    active = [pid for pid, row in people.items() if row["count"] >= floor]
    average = {pid: row["chars"] / row["count"] for pid, row in people.items()}
    baseline = sum(average.values()) / len(average) if average else 0
    chances, dead = (Counter(), Counter())
    for pid, gap in dataset.adjacent:
        chances[pid] += 1
        dead[pid] += gap > seconds
    personal = {}
    groups = []
    cutoff = None
    if mode == "length":
        personal = {
            pid: dict(value=round(v, 3), messages=people[pid]["count"], average=v)
            for pid, v in average.items()
        }
        if len(active) >= 4:
            counts = sorted((people[pid]["count"] for pid in active), reverse=True)
            cutoff = counts[len(counts) // 2]
            groups = (
                [pid for pid in active if people[pid]["count"] >= cutoff],
                [pid for pid in active if people[pid]["count"] < cutoff],
            )
    elif mode == "title":
        personal = {
            pid: dict(
                value=round((v - baseline) / baseline, 4) if baseline else 0.0,
                messages=people[pid]["count"],
                average=v,
                baseline=baseline,
            )
            for pid, v in average.items()
        }
        groups = (
            [pid for pid in active if people[pid]["title"].strip()],
            [pid for pid in active if not people[pid]["title"].strip()],
        )
    elif mode == "cold":
        personal = {
            pid: dict(value=round(dead[pid] / n * 100, 3), chance=n, cold=dead[pid])
            for pid, n in chances.items()
            if n
        }
        eligible = [pid for pid, n in chances.items() if n >= floor]
        eligible.sort(key=lambda pid: (-dead[pid] / chances[pid], people[pid]["sort_key"]))
        if len(eligible) >= 4:
            size = max(1, len(eligible) // 4)
            groups = (eligible[:size], eligible[-size:])
    readings = []
    if groups and all(groups):
        for keys in groups:
            if mode == "cold":
                n = sum((chances[pid] for pid in keys))
                hits = sum((dead[pid] for pid in keys))
                readings.append(
                    dict(
                        value=round(hits / n * 100, 1),
                        people=len(keys),
                        chances=n,
                        cold=hits,
                        members=sorted(keys),
                    )
                )
            else:
                total = sum((people[pid]["count"] for pid in keys))
                chars = sum((people[pid]["chars"] for pid in keys))
                readings.append(
                    dict(
                        value=round(chars / total, 1) if mode == "length" else total,
                        people=len(keys),
                        messages=total,
                        average=round(total / len(keys), 1),
                        charsPerMessage=round(chars / total, 1),
                        members=sorted(keys),
                    )
                )
    observations = [
        dict(pid=pid, chances=n, cold=dead[pid]) for pid, n in sorted(chances.items()) if n >= floor
    ]
    return freeze(
        dict(personal=personal, groups=readings, cutoff=cutoff, observations=observations)
    )


def card_crowd(dataset, *, counts):
    total = dict(counts)
    cards = Counter((pid for pid, title, url in dataset.cards if pid))
    return freeze(
        {
            pid: dict(count=n, share=round(n / total[pid] * 100, 1))
            for pid, n in cards.items()
            if total.get(pid)
        }
    )


def population_comparison(dataset):
    bots = set(dataset["botKeys"])
    counts = dataset["counts"]
    bot = sum((n for pid, n in counts.items() if pid in bots))
    human = sum((n for pid, n in counts.items() if pid not in bots))
    total = bot + human
    return freeze(
        dict(
            bots=bots,
            bot=bot,
            human=human,
            total=total,
            botPeople=len(bots),
            humanPeople=sum((pid not in bots for pid in counts)),
            botShare=bot / total if total else None,
            humanShare=human / total if total else None,
        )
    )
