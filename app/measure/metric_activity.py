"""Reusable calendar summaries and quiet-gap metrics without report formatting."""
from collections import Counter, defaultdict
from dataclasses import dataclass

from .context import date_label
from .context import cosine
from .datasets.frozen import freeze


@dataclass(frozen=True, slots=True)
class CalendarSummary:
    days: tuple
    volume: tuple
    moving_average: tuple
    active_people: tuple
    monthly_people: object
    concentration: object
    personal: object


def calendar_summary(dataset, *, start_day, end_day):
    days = tuple(range(start_day, end_day+1)) if dataset.group_day else ()
    volume = tuple(dataset.group_day.get(day, 0) for day in days)
    prefix = [0]
    for value in volume:
        prefix.append(prefix[-1]+value)
    moving = tuple(round((prefix[index+1]-prefix[max(0,index-6)])/min(7,index+1), 2) for index in range(len(days)))
    active = tuple(len(dataset.day_people.get(day, ())) for day in days)
    by_day, monthly_people = defaultdict(list), Counter()
    for pid, counts in dataset.person_day.items():
        for day, count in counts.items():
            by_day[day].append(count)
    for months in dataset.person_month.values():
        monthly_people.update(months.keys())
    concentration = {}
    known_totals = {day: sum(counts) for day, counts in by_day.items()}
    for day, counts in by_day.items():
        total = known_totals[day]
        if total >= 10:
            top = max(1, int(round(len(counts)*.2)))
            concentration[day] = sum(sorted(counts, reverse=True)[:top])/total, total
    personal = {}
    for pid, counts in dataset.person_day.items():
        first, last = min(counts), max(counts)
        run_start = previous = best_start = first
        best_end = first
        for day in sorted(counts):
            if day > previous + 1:
                run_start = day
            if day - run_start > best_end - best_start:
                best_start, best_end = run_start, day
            previous = day
        peak_day = max(counts, key=lambda day: (counts[day], -day))
        shares = [mine/known_totals[day] for day, mine in counts.items() if known_totals.get(day)]
        personal[pid] = {"first": first, "last": last, "span": last-first+1, "quiet": end_day-last,
                         "active": len(counts), "streakDays": best_end-best_start+1,
                         "streakStart": best_start, "streakEnd": best_end,
                         "peak_day": peak_day, "peak": counts[peak_day],
                         "messages": sum(counts.values()), "months": len(dataset.months_for(pid)),
                         "day_share": sum(shares)/len(shares) if shares else 0}
    return CalendarSummary(days, volume, moving, active, freeze(monthly_people), freeze(concentration), freeze(personal))


@dataclass(frozen=True, slots=True)
class SilenceSummary:
    count: int
    longest: object
    revived: object
    hours: object
    longest_by_person: object
    personal_gaps: object
    records: tuple


def silence(dataset, *, seconds):
    count, longest = 0, None
    revived, hours, longest_by_person = Counter(), Counter(), {}
    from itertools import islice
    from heapq import nsmallest
    def observations():
        nonlocal count, longest
        for index, (before, after) in enumerate(zip(dataset.timestamps, islice(dataset.timestamps, 1, None)), 1):
            gap = after-before
            if gap < seconds*1000:
                continue
            count += 1
            pid = dataset.people[index]
            if longest is None or gap > longest[0]:
                longest = gap, pid, dataset.people[index-1], before, after
            if pid:
                revived[pid] += 1
                hours[pid] += gap/3600000
                longest_by_person[pid] = max(longest_by_person.get(pid, 0), gap/3600000)
            yield dict(value=round(gap/3600000, 2), pid=dataset.people[index],
                                sourcePid=dataset.people[index-1], ts=before, end_ts=after,
                                text="收尾：" + dataset.texts[index-1][:600] + "\n再开口：" + dataset.texts[index][:600])
    records = nsmallest(20, observations(), key=lambda row: (-row["value"], row["ts"]))
    return SilenceSummary(count, longest, freeze(revived), freeze(hours), freeze(longest_by_person), dataset.personal,
                          tuple(records))


# Hand-authored reference curves, preserved from the experimental rhythm item.
ARCHETYPES = {
    "晨型": (1,.6,.3,.2,.2,1,6,9,8,6,5,5,6,5,5,5,5,5,6,6,5,4,3,2),
    "夜型": (9,8,6,4,2,1,1,1,2,3,4,4,5,4,4,4,4,4,5,6,7,8,9,9),
    "双峰": (2,1,1,1,1,1,2,3,4,4,4,5,9,8,6,5,5,5,6,8,9,8,6,4),
    "全天": (5,4,3,3,3,3,4,5,6,6,6,6,7,6,6,6,6,6,7,7,7,7,6,6),
    "脉冲": (2,1,1,1,1,1,1,2,3,3,3,3,4,4,4,4,4,5,6,8,10,9,5,3),
}


def rhythm(dataset):
    def norm(vector):
        total = sum(vector)
        return [value/total for value in vector] if total > 0 else [0.]*len(vector)
    reference = {label: norm(curve) for label, curve in ARCHETYPES.items()}
    rows = {}
    for pid, vector in dataset.person_hour.items():
        scores = {label: cosine(norm([float(v) for v in vector]), curve) for label, curve in reference.items()}
        best = max(scores, key=scores.get)
        rows[pid] = best, round(scores[best],3), sum(vector)
    return freeze(rows)


def weekend_offset(dataset):
    total = sum(sum(vector) for vector in dataset.person_weekday.values())
    group = sum(sum(vector[5:]) for vector in dataset.person_weekday.values())/total if total else 0.
    people = {}
    for pid, vector in dataset.person_weekday.items():
        count = sum(vector)
        numerator = sum(vector[5:])
        share = numerator/count if count else 0.
        people[pid] = share-group, share, numerator, count
    return group, freeze(people)


def hour_contrast(dataset, *, focus, baseline):
    if not focus or not baseline or any(type(hour) is not int or not 0 <= hour < 24 for hour in (*focus,*baseline)):
        raise ValueError("Invalid comparison hours")
    left = sum(dataset.group_hour[hour] for hour in focus)/len(focus)
    right = sum(dataset.group_hour[hour] for hour in baseline)/len(baseline)
    return left, right, left/right if right > 0 else None
