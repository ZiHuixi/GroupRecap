"""Time-window and monthly comparisons, independent of output schemas."""

from collections import Counter, defaultdict
from dataclasses import dataclass

from .context import date_label, js_divergence
from .datasets.frozen import freeze


def densest_window(counts, minutes=15):
    """Half-open minute window [start, start+minutes), earliest maximum wins."""
    best, left, total = (0, 0, 0), 0, 0
    ordered = sorted(counts)
    for right, minute in enumerate(ordered):
        total += counts[minute]
        while minute - ordered[left] >= minutes:
            total -= counts[ordered[left]]
            left += 1
        if total > best[0]:
            best = total, ordered[left], minute
    return best


def golden(dataset):
    ordered = sorted(dataset.minute)
    total, right, candidates = 0, 0, []
    for left, minute in enumerate(ordered):
        while right < len(ordered) and ordered[right] < minute + 15:
            total += dataset.minute[ordered[right]]
            right += 1
        candidates.append((total, minute))
        total -= dataset.minute[minute]
    chosen = []
    for count, minute in sorted(candidates, key=lambda r:(-r[0],r[1])):
        if all(minute+15 <= start or minute >= start+15 for _,start in chosen):
            chosen.append((count,minute))
            if len(chosen) == 10:
                break
    return densest_window(dataset.minute), freeze(
        {pid: densest_window(row) for pid, row in dataset.person_minute.items()}
    ), tuple(chosen)


def night_comparison(dataset, *, start, end):
    hours = set(range(start, end)) if start < end else set(range(start, 24)) | set(range(end))

    def compare(days, totals):
        observed = [day for day, active in days.items() if hours.intersection(active)]
        if not observed:
            return None
        n = len(observed)
        after = sum(totals.get(day + 1, 0) for day in observed) / n
        before = sum(totals.get(day - 1, 0) for day in observed) / n
        return n, after, before, (after - before) / before if before else 0.0

    return compare(dataset.day_hour, dataset.group_day), freeze(
        {
            pid: compare(days, dataset.person_day[pid])
            for pid, days in dataset.person_day_hour.items()
        }
    )


def adjacent_months(start_day, end_day, start_limit):
    if start_day > end_day:
        return (), ""
    low, high = date_label(start_day), date_label(end_day)
    first, last = int(low[:4]) * 12 + int(low[5:7]) - 1, int(high[:4]) * 12 + int(high[5:7]) - 1
    excluded = low[:7] if int(low[8:]) > start_limit else ""
    first += bool(excluded)
    return tuple(
        "%04d-%02d" % (value // 12, value % 12 + 1) for value in range(first, last + 1)
    ), excluded


def month_drift(dataset):
    def drift(vectors):
        months = sorted(vectors)
        pairs = [
            (before, after, js_divergence(vectors[before], vectors[after]))
            for before, after in zip(months, months[1:])
            if (int(after[:4]) * 12 + int(after[5:7])) - (int(before[:4]) * 12 + int(before[5:7]))
            == 1
        ]
        return len(months), pairs

    return freeze(
        (
            drift(dataset.month_hour),
            {pid: drift(vectors) for pid, vectors in dataset.person_month_hour.items()},
        )
    )


def weekly(dataset):
    def weeks(days):
        counts = Counter()
        for day, count in days.items():
            counts[day // 7] += count
        return counts

    group = weeks(dataset.group_day)
    people = defaultdict(set)
    personal = {pid: weeks(days) for pid, days in dataset.person_day.items()}
    for pid, row in personal.items():
        for week in row:
            people[week].add(pid)
    return freeze((group, {week: len(pids) for week, pids in people.items()}, personal))


def daily_record(dataset):
    from heapq import nlargest
    personal, best = {}, (0, "", 0)
    for pid, days in dataset.person_day.items():
        day = max(days, key=lambda day: (days[day], -day))
        personal[pid] = day, days[day], len(days)
        for day, count in days.items():
            if count > best[0]:
                best = count, pid, day
    return freeze(
        {
            "record": (*best, len(personal), sum(map(len, dataset.person_day.values()))),
            "personal": personal,
            "records": [dict(pid=pid, ts=day*86400000-28800000, end_ts=(day+1)*86400000-28800000, value=n)
                        for n,day,pid in nlargest(20, ((n,day,pid) for pid,days in dataset.person_day.items() for day,n in days.items()))],
        }
    )


def month_leaders(dataset, *, top, sort_keys):
    order = dict(sort_keys)
    by_month = defaultdict(dict)
    for pid, months in dataset.person_month.items():
        for month, count in months.items():
            by_month[month][pid] = count
    appearances, champions, podium = Counter(), [], []
    for month, counts in sorted(by_month.items()):
        ordered = sorted(counts, key=lambda pid: (-counts[pid], order[pid]))
        appearances.update(ordered[:top])
        winner = ordered[0]
        champions.append((month, winner, counts[winner]))
        podium.append((month, tuple((pid, counts[pid]) for pid in ordered[:3])))
    return freeze((len(by_month), appearances, champions, podium))


def half_period(dataset, *, start_day, end_day):
    middle = start_day + (end_day - start_day + 1) // 2

    def halves(days):
        before = sum(count for day, count in days.items() if day < middle)
        after = sum(count for day, count in days.items() if day >= middle)
        return before, after, (after - before) / before if before else None

    personal = {pid: halves(days) for pid, days in dataset.person_day.items()}
    totals = halves(dataset.group_day)
    people = [sum(row[index] > 0 for row in personal.values()) for index in (0, 1)]
    chars = halves(dataset.day_chars)
    comparison = []
    for label, before, after, unit in (
        ("消息条数", float(totals[0]), float(totals[1]), "条"),
        ("活跃人数", float(people[0]), float(people[1]), "人"),
        (
            "人均条数",
            round(totals[0] / max(people[0], 1), 1),
            round(totals[1] / max(people[1], 1), 1),
            "条",
        ),
        (
            "平均字数",
            round(chars[0] / totals[0], 1) if totals[0] else 0.0,
            round(chars[1] / totals[1], 1) if totals[1] else 0.0,
            "字",
        ),
    ):
        comparison.append(
            (label, before, after, unit, (after - before) / before * 100 if before else 0.0)
        )
    return freeze(
        {
            "middle": middle,
            "totals": totals,
            "people": people,
            "chars": chars,
            "personal": personal,
            "comparison": comparison,
        }
    )


def cohort(dataset, *, start, end, sort_keys):
    order = dict(sort_keys)
    ordered = sorted(dataset.person_day, key=lambda pid: (min(dataset.person_day[pid]), order[pid]))
    size = len(ordered) // 3
    if not size:
        return (), freeze({})
    hours = set(range(start, end)) if start < end else set(range(start, 24)) | set(range(end))
    groups, personal = [], {}
    for members in (ordered[:size], ordered[size : size * 2], ordered[size * 2 :]):
        counts = {pid: sum(dataset.person_day[pid].values()) for pid in members}
        total = sum(counts.values())
        average = total / len(members)
        chars = sum(dataset.person_chars[pid] for pid in members)
        night = sum(dataset.person_hour[pid][hour] for pid in members for hour in hours)
        groups.append(
            (len(members), total, average, chars / len(members), night / total if total else 0)
        )
        for pid, count in counts.items():
            personal[pid] = (
                count,
                average,
                len(members),
                (count - average) / average if average else 0.0,
            )
    return freeze((groups, personal))


@dataclass(frozen=True, slots=True)
class MonthChange:
    before: int
    after: int
    previous: str
    current: str
    value: float | None
    n: int
    minimum: int
    state: str
    reason: str


def change_reading(before, after, previous, current, floor, combined=0):
    if not before:
        return MonthChange(
            before, after, previous, current, None, 0, 0, "not_applicable", "zero_baseline"
        )
    if before < floor:
        return MonthChange(
            before,
            after,
            previous,
            current,
            None,
            before,
            floor,
            "insufficient",
            "baseline_samples",
        )
    if before + after < combined:
        return MonthChange(
            before,
            after,
            previous,
            current,
            None,
            before + after,
            combined,
            "insufficient",
            "combined_samples",
        )
    return MonthChange(
        before,
        after,
        previous,
        current,
        round((after - before) / before * 100, 1),
        before,
        0,
        "ok",
        "",
    )


def month_changes(dataset, *, start_day, end_day, start_limit, floor, combined):
    months, excluded = adjacent_months(start_day, end_day, start_limit)
    pairs = tuple(zip(months, months[1:]))
    group = tuple(
        change_reading(
            dataset.group_month.get(a, 0), dataset.group_month.get(b, 0), a, b, floor, combined
        )
        for a, b in pairs
    )
    personal = {
        pid: tuple(
            change_reading(counts.get(a, 0), counts.get(b, 0), a, b, floor) for a, b in pairs
        )
        for pid, counts in dataset.person_month.items()
    }
    return months, excluded, group, freeze(personal)


def phase(dataset, *, start_day, end_day, start_limit, minimum_change, minimum_points):
    months, excluded = adjacent_months(start_day, end_day, start_limit)

    def changes(counts):
        return tuple(
            (a, b, (counts.get(b, 0) - counts[a]) / counts[a])
            for a, b in zip(months, months[1:])
            if counts.get(a, 0)
        )

    transitions = changes(dataset.group_month)
    # Preserve the experimental RMS convention, and name it correctly.
    rms = (
        (sum(row[2] ** 2 for row in transitions) / len(transitions)) ** 0.5 if transitions else 0.0
    )
    threshold = max(minimum_change, 2 * rms)
    rows = (
        tuple(
            (
                month,
                dataset.group_month.get(month, 0),
                next((row[2] for row in transitions if row[1] == month), None),
            )
            for month in months
        )
        if len(months) >= minimum_points
        else ()
    )
    return freeze(
        (
            rows,
            threshold,
            {pid: changes(counts) for pid, counts in dataset.person_month.items()},
            len(months),
            excluded,
        )
    )
