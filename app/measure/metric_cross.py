"""Cross-dimension formulae over shared member, reply and resource observations."""

from collections import Counter
from .datasets.members import HOUR_BUCKETS
from .datasets.frozen import freeze
from .context import median


def period_comparison(dataset, *, mode):
    def reading(rows):
        result = {}
        for label, left, right in HOUR_BUCKETS:
            row = rows.get(label, {})
            n = row.get("count", 0)
            if mode == "time":
                value = n
            elif mode == "type":
                value = max(row.get("kinds", {}).values(), default=0) / n * 100 if n else None
            else:
                value = row.get("emotes" if mode == "emoji" else "images", 0) / n if n else None
            kinds = row.get("kinds", {})
            top = min(kinds, key=lambda kind: (-kinds[kind], kind)) if kinds else ""
            result[label] = dict(
                value=value,
                messages=n,
                amount=row.get("emotes" if mode == "emoji" else "images", 0),
                top=top,
                counts=kinds,
                members=sorted(row.get("people", ())),
            )
        return result

    group = reading(dataset.periods)
    personal = {}
    for pid, rows in dataset.personal_periods.items():
        readings = reading(rows)
        valid = [(label, row) for label, row in readings.items() if row["messages"]]
        if valid:
            personal[pid] = max(valid, key=lambda pair: pair[1]["value"])
    return freeze(dict(group=group, personal=personal))


def cohort_comparison(dataset, *, mode, floor, seconds):
    people = {pid: row for pid, row in dataset.people.items() if row["count"]}
    active = [pid for pid, row in people.items() if row["count"] >= floor]
    average = {pid: row["chars"] / row["count"] for pid, row in people.items()}
    baseline = sum(average.values()) / len(average) if average else 0
    chances, dead = Counter(), Counter()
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
                n = sum(chances[pid] for pid in keys)
                hits = sum(dead[pid] for pid in keys)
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
                total = sum(people[pid]["count"] for pid in keys)
                chars = sum(people[pid]["chars"] for pid in keys)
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


def reply_bond(dataset):
    pairs = []
    for (source, target), samples in dataset.reply_samples.items():
        strength = dataset.combined.get((source, target), 0) + dataset.combined.get(
            (target, source), 0
        )
        pairs.append(
            dict(
                fromPid=source,
                toPid=target,
                medianSeconds=round(median(samples), 1),
                strength=strength,
                count=len(samples),
                samplesSeconds=samples,
                eligible=len(samples) >= 3,
            )
        )
    qualified = [row for row in pairs if row["eligible"]]
    groups = []
    if len(qualified) >= 4:
        for strong in (True, False):
            rows = [row for row in qualified if (row["strength"] >= 20) == strong]
            groups.append(
                dict(
                    value=round(median([row["medianSeconds"] for row in rows]), 1)
                    if rows
                    else None,
                    people=len(rows),
                )
            )
    return freeze(dict(pairs=pairs, groups=groups, personal=dataset.reply_references))


def card_crowd(dataset, *, counts):
    total = dict(counts)
    cards = Counter(pid for pid, title, url in dataset.cards if pid)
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
    bot = sum(n for pid, n in counts.items() if pid in bots)
    human = sum(n for pid, n in counts.items() if pid not in bots)
    total = bot + human
    return freeze(
        dict(
            bots=bots,
            bot=bot,
            human=human,
            total=total,
            botPeople=len(bots),
            humanPeople=sum(pid not in bots for pid in counts),
            botShare=bot / total if total else None,
            humanShare=human / total if total else None,
        )
    )
