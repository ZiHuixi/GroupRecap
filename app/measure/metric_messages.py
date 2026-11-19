"""Message readings keep their formula, denominator and evidence outside recipes."""

from collections import Counter, defaultdict, OrderedDict
from dataclasses import dataclass
from heapq import heappush, heapreplace, nsmallest
from itertools import islice
from .context import median
from .datasets.frozen import freeze


def message_flags(dataset):
    return dataset.flags


def message_summary(dataset):
    count = dataset.count
    chars = dataset.chars
    particle_people = defaultdict(Counter)
    from .context import _PARTICLES

    for pid, ts, length, text, images in dataset.rows:
        body = text.strip()
        if pid and body and (body[-1] in _PARTICLES):
            particle_people[body[-1]][pid] += 1
    return freeze(
        {
            "count": count,
            "chars": chars,
            "total": len(dataset.rows),
            "total_chars": sum((row[2] for row in dataset.rows)),
            "average": {pid: chars[pid] / n for pid, n in count.items()},
            "visual": {pid: dataset.visual.get(pid, 0) / n for pid, n in count.items()},
            "visual_group": sum(dataset.visual.values()) / len(dataset.rows)
            if dataset.rows
            else 0.0,
            "punctuation": {
                pid: round(dataset.punctuation[pid] / n * 1000, 1)
                for pid, n in dataset.text_lengths.items()
                if n >= 500
            },
            "punctuation_group": sum(dataset.punctuation.values())
            / sum(dataset.text_lengths.values())
            * 1000
            if sum(dataset.text_lengths.values())
            else 0.0,
            "particles": dataset.particles,
            "particle_people": particle_people,
            "lengthBins": length_bins(dataset.length_counts),
            "personalLengthBins": {pid: length_bins(rows) for pid, rows in dataset.personal_lengths.items()},
        }
    )


def length_bins(counts):
    """Disjoint character buckets, including messages without body text."""
    edges = ((0, 0), (1, 5), (6, 20), (21, 50), (51, 100), (101, None))
    return [dict(min=low, **({"max": high} if high is not None else {}),
                 count=sum(n for length, n in counts.items() if length >= low and (high is None or length <= high)))
            for low, high in edges]


def length_threshold(dataset, *, limit, mode):

    def matches(length):
        return length <= limit if mode == "short" else length >= limit

    denominators = {
        pid: sum((n for length, n in counts.items() if mode != "short" or length > 0))
        for pid, counts in dataset.personal_lengths.items()
    }
    numerators = {
        pid: sum(
            (
                n
                for length, n in counts.items()
                if matches(length) and (mode != "short" or length > 0)
            )
        )
        for pid, counts in dataset.personal_lengths.items()
    }
    ratios = {pid: n / denominators[pid] for pid, n in numerators.items() if denominators[pid]}
    total = sum(numerators.values())
    known = sum(denominators.values())
    return freeze(
        {
            "counts": numerators,
            "ratios": ratios,
            "overall": total / known if known else 0.0,
            "longest": dataset.longest,
            "total": total,
            "denominators": denominators,
        }
    )


def gap_medians(dataset, *, kind):
    samples = dataset.typing_gaps if kind == "typing" else dataset.reply_latency
    if kind == "typing":
        samples = {pid: [gap for gap in values if gap <= 60] for pid, values in samples.items()}
        return freeze(
            {
                pid: (round(sum(values) / len(values), 1), len(values))
                for pid, values in samples.items()
                if values
            }
        )
    return freeze({pid: (round(median(values), 1), len(values)) for pid, values in samples.items()})


def cold_share(dataset, *, seconds):
    observed = {
        pid: [gap if gap >= 0 else -gap - 1 for gap in raw if gap >= 0 or -gap - 1 > seconds]
        for pid, raw in dataset.other_gaps.items()
    }
    cold = {pid: sum((gap > seconds for gap in gaps)) for pid, gaps in observed.items() if gaps}
    quiet, segments = (Counter(), Counter())
    for before, after in zip(dataset.rows, islice(dataset.rows, 1, None)):
        gap = (after[1] - before[1]) / 1000
        if before[0] and gap > seconds:
            quiet[before[0]] += gap / 3600
            segments[before[0]] += 1
    return freeze(
        {
            "scores": {pid: n / len(observed[pid]) for pid, n in cold.items()},
            "overall": sum(cold.values()) / sum(map(len, observed.values()))
            if sum(map(len, observed.values()))
            else 0.0,
            "n": len(dataset.rows),
            "quietHours": quiet,
            "quietSegments": segments,
            "opportunities": {pid: len(gaps) for pid, gaps in observed.items()},
        }
    )


@dataclass(frozen=True)
class FloodReading:
    segments: object
    longest: object
    best: tuple
    totals: object
    examples: object


def flood_runs(dataset, *, seconds, minimum):
    segments, longest = (Counter(), Counter())
    totals, examples = (Counter(), {})
    run_key, run_len, previous = ("", 0, 0)
    run_start, run_text = (0, [])
    best = (0, "")

    def finish():
        if run_key and run_len >= minimum:
            segments[run_key] += 1
            totals[run_key] += run_len
            if run_len > longest.get(run_key, 0):
                examples[run_key] = dict(ts=run_start, end_ts=previous, text="\n".join(run_text))
            longest[run_key] = max(longest[run_key], run_len)

    for pid, ts, chars, text, images in dataset.rows:
        if pid and pid == run_key and (seconds is None or ts - previous <= seconds * 1000):
            run_len += 1
        else:
            finish()
            run_key, run_len = (pid, 1 if pid else 0)
            run_start, run_text = (ts, [])
        if len(run_text) < 12:
            run_text.append(text[:240] or ("[图片]" if images else "[无正文消息]"))
        previous = ts
        if run_len > best[0]:
            best = (run_len, run_key)
    finish()
    return FloodReading(freeze(segments), freeze(longest), best, freeze(totals), freeze(examples))


LENGTH_EDGES = tuple(range(24))


def length_by_hour(dataset):

    def summarize(hours):
        buckets = [[] for _ in LENGTH_EDGES]
        for hour, values in hours.items():
            slot = max((pos for pos, edge in enumerate(LENGTH_EDGES) if hour >= edge))
            buckets[slot].extend(values)
        return tuple(
            (
                (round(sum(values) / len(values), 1), len(values)) if values else None
                for values in buckets
            )
        )

    return freeze(
        (
            summarize(dataset.hour_lengths),
            {pid: summarize(hours) for pid, hours in dataset.personal_hour_lengths.items()},
        )
    )


def content_repetition(dataset, *, min_chars, min_hits):
    repeated = {text: count for text, count in dataset.texts.items() if count > 1}
    eligible = {
        text: count
        for text, count in dataset.texts.items()
        if len(text) >= min_chars and count >= min_hits
    }
    counts, personal = (Counter(), {})
    for pid, texts in dataset.personal_texts.items():
        counts[pid] = sum((n for text, n in texts.items() if text in eligible))
        personal[pid] = {text: n for text, n in texts.items() if text in repeated}
    import hashlib

    biggest = (
        max(
            eligible,
            key=lambda text: (eligible[text], hashlib.md5(text.encode("utf-8")).hexdigest()),
        )
        if eligible
        else ""
    )
    return freeze(
        {
            "repeated": repeated,
            "personal": personal,
            "copies": {pid: n for pid, n in counts.items() if n},
            "groups": len(eligible),
            "biggest": (biggest, eligible.get(biggest, 0)),
            "ratios": {
                pid: 1
                - sum((bool(text) for text in texts))
                / sum((n for text, n in texts.items() if text))
                for pid, texts in dataset.personal_texts.items()
                if any(texts.keys())
            },
        }
    )


def message_records(dataset):
    # The persisted mapping is cheap to stream but expensive to query once per
    # message. Retain only integer cardinalities, and select group records in the
    # same pass. Mapping order decides the original max() tie.
    second_sizes, second_heap = {}, []
    best_second, best_people, best_size, multi_seconds = 0, (), -1, 0
    for second, people in dataset.second_people.items():
        size = len(people)
        second_sizes[second] = size
        multi_seconds += size >= 2
        if size > best_size:
            best_second, best_people, best_size = second, tuple(people), size
        entry = (size, -second, second, people)
        if len(second_heap) < 20:
            heappush(second_heap, entry)
        elif entry[:2] > second_heap[0][:2]:
            heapreplace(second_heap, entry)
    personal_seconds = {}
    equal, equal_total = Counter(), 0
    minute, personal_minutes = Counter(), defaultdict(Counter)
    bomb, personal_bombs = (0, None), {}
    longest, previous_stamp = [], None
    from .toolkit.emoji import clusters
    from sys import getsizeof

    # A repeated exact body has exactly the same glyph count. Keep the cache
    # byte-bounded, including keys and bookkeeping, instead of retaining every
    # unique message or allowing one giant body to exhaust the budget.
    glyph_cache, glyph_bytes = OrderedDict(), 0
    glyph_budget = 2 * 1024 * 1024
    from .datasets.message_rows import MessageFactRows
    native = isinstance(dataset.rows, MessageFactRows)
    source = dataset.rows.with_glyph_counts() if native else dataset.rows
    for index, record in enumerate(source):
        row = record[:5] if native else record
        pid, ts, length, text, images = row
        second, this_minute = ts // 1000, ts // 60000
        size = second_sizes.get(second, 0)
        if pid and (pid not in personal_seconds or size > personal_seconds[pid][0]):
            personal_seconds[pid] = size, second
        minute[this_minute] += 1
        if pid:
            personal_minutes[pid][this_minute] += 1
        if index and previous_stamp == ts:
            equal_total += 1
            if pid:
                equal[pid] += 1
        previous_stamp = ts
        entry = (length, -index, row)
        if len(longest) < 20:
            heappush(longest, entry)
        elif length > longest[0][0]:
            heapreplace(longest, entry)
        glyphs = record[5] if native else 0
        if text and not native:
            cached = glyph_cache.get(text)
            if cached is not None:
                glyph_cache.move_to_end(text)
                glyphs = cached[0]
            else:
                glyphs = len(clusters(text))
                charge = getsizeof(text) + 256
                if charge <= glyph_budget:
                    while glyph_cache and glyph_bytes + charge > glyph_budget:
                        _, (_, removed) = glyph_cache.popitem(last=False)
                        glyph_bytes -= removed
                    glyph_cache[text] = glyphs, charge
                    glyph_bytes += charge
        if glyphs > bomb[0]:
            bomb = glyphs, row
        if pid and glyphs > personal_bombs.get(pid, 0):
            personal_bombs[pid] = glyphs
    peak_minute = max(minute, key=lambda key: (minute[key], -key)) if minute else 0
    return freeze(
        {
            "longest_records": [
                dict(pid=pid, ts=ts, value=chars, text=text[:12000], truncated=len(text) > 12000)
                for _, _, (pid, ts, chars, text, images) in sorted(longest, reverse=True)
                if chars
            ],
            "minute_records": [
                dict(
                    ts=m * 60000,
                    end_ts=(m + 1) * 60000,
                    value=n,
                    people=len(dataset.minute_people.get(m, ())),
                    members=sorted(dataset.minute_people.get(m, ()))[:8],
                )
                for m, n in nsmallest(20, minute.items(), key=lambda r: (-r[1], r[0]))
            ],
            "second_records": [
                dict(ts=s * 1000, end_ts=(s + 1) * 1000, value=len(pids), members=sorted(pids))
                for _, _, s, pids in sorted(second_heap, reverse=True)
                if len(pids) > 1
            ],
            "longest": dataset.longest,
            "personal_longest": dataset.personal_longest,
            "second": (best_second, best_people),
            "personal_seconds": personal_seconds,
            "multi_seconds": multi_seconds,
            "equal": equal,
            "equal_total": equal_total,
            "minute": (
                peak_minute,
                minute.get(peak_minute, 0),
                len(dataset.minute_people.get(peak_minute, ())),
            ),
            "personal_minutes": {
                pid: (
                    max(counts, key=lambda key: (counts[key], -key)),
                    max(counts.values()),
                    sum(counts.values()),
                )
                for pid, counts in personal_minutes.items()
            },
            "bomb": bomb,
            "personal_bombs": personal_bombs,
            "total": len(dataset.rows),
        }
    )


def image_bursts(dataset, *, seconds, minimum):
    by_person = defaultdict(list)
    for index, (pid, ts, chars, text, images) in enumerate(dataset.rows):
        if pid and images > 0:
            by_person[pid].append((index, ts, images))
    bursts, maxima, best = (Counter(), Counter(), (0, "", len(dataset.rows)))
    for pid, rows in by_person.items():
        right, total = (0, 0)
        for left, (index, ts, images) in enumerate(rows):
            while right < len(rows) and rows[right][1] <= ts + seconds * 1000:
                total += rows[right][2]
                right += 1
            if total >= minimum:
                bursts[pid] += 1
                maxima[pid] = max(maxima[pid], total)
                if total > best[0] or (total == best[0] and index < best[2]):
                    best = (total, pid, index)
            total -= images
    return freeze((bursts, best[0], best[1], maxima))
