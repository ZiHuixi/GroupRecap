"""Message readings keep their formula, denominator and evidence outside recipes."""

from collections import Counter, defaultdict

from .context import median
from .datasets.frozen import freeze


def message_flags(dataset):
    return dataset.flags


def message_summary(dataset):
    count = dataset.count
    chars = dataset.chars
    return freeze(
        {
            "count": count,
            "chars": chars,
            "total": len(dataset.rows),
            "total_chars": sum(row[2] for row in dataset.rows),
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
        }
    )


def length_threshold(dataset, *, limit, mode):
    def matches(length):
        return length <= limit if mode == "short" else length >= limit

    numerators = {
        pid: sum(n for length, n in counts.items() if matches(length))
        for pid, counts in dataset.personal_lengths.items()
    }
    ratios = {pid: n / dataset.count[pid] for pid, n in numerators.items()}
    total = sum(numerators.values())
    known = sum(dataset.count.values())
    return freeze(
        {
            "counts": numerators,
            "ratios": ratios,
            "overall": total / known if known else 0.0,
            "longest": dataset.longest,
            "total": total,
        }
    )


def gap_medians(dataset, *, kind):
    samples = dataset.typing_gaps if kind == "typing" else dataset.reply_latency
    return freeze({pid: (round(median(values), 1), len(values)) for pid, values in samples.items()})


def cold_share(dataset, *, seconds):
    cold = {pid: sum(gap > seconds for gap in gaps) for pid, gaps in dataset.other_gaps.items()}
    return freeze(
        {
            "scores": {pid: n / dataset.chances[pid] for pid, n in cold.items()},
            "overall": sum(cold.values()) / sum(dataset.chances.values())
            if dataset.chances
            else 0.0,
            "n": len(dataset.rows),
        }
    )


def flood_runs(dataset, *, seconds, minimum):
    segments, longest = Counter(), Counter()
    run_key, run_len, previous = "", 0, 0
    best = (0, "")

    def finish():
        if run_key and run_len >= minimum:
            segments[run_key] += 1
            longest[run_key] = max(longest[run_key], run_len)

    for pid, ts, *_ in dataset.rows:
        if pid and pid == run_key and (seconds is None or ts - previous <= seconds * 1000):
            run_len += 1
        else:
            finish()
            run_key, run_len = pid, 1 if pid else 0
        previous = ts
        if run_len > best[0]:
            best = run_len, run_key
    finish()
    return freeze((segments, longest, best))


def length_shape(dataset, *, width, buckets):
    def hist(counts):
        result = Counter()
        for length, n in counts.items():
            slot = length // width
            result[min(buckets - 1, slot) if buckets else slot] += n
        return result

    group = hist(dataset.length_counts)
    personal = {pid: hist(row) for pid, row in dataset.personal_lengths.items()}
    from .context import entropy

    scores = {}
    if buckets and dataset.rows:

        def cdf(row):
            total = sum(row.values()) or 1
            cumulative = 0
            result = []
            for pos in range(buckets):
                cumulative += row.get(pos, 0)
                result.append(cumulative / total)
            return result

        base = cdf(group)
        scores = {
            pid: round(max(abs(a - b) for a, b in zip(base, cdf(row))), 4)
            for pid, row in personal.items()
        }
    return freeze(
        {
            "histogram": group,
            "personal": personal,
            "ks": scores,
            "entropy": entropy(list(group.values())),
        }
    )


LENGTH_EDGES = (0, 6, 10, 13, 18, 23)


def length_by_hour(dataset):
    def summarize(hours):
        buckets = [[] for _ in LENGTH_EDGES]
        for hour, values in hours.items():
            slot = max(pos for pos, edge in enumerate(LENGTH_EDGES) if hour >= edge)
            buckets[slot].extend(values)
        return tuple(
            (round(median(values), 1), len(values)) if values else None for values in buckets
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
    counts, personal = Counter(), {}
    for pid, texts in dataset.personal_texts.items():
        counts[pid] = sum(n for text, n in texts.items() if text in eligible)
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
                pid: 1 - len(texts) / dataset.count[pid]
                for pid, texts in dataset.personal_texts.items()
            },
        }
    )


def message_records(dataset):
    seconds = dataset.second_people
    best_second = max(seconds, key=lambda second: len(seconds[second])) if seconds else 0
    personal_seconds = {}
    for pid, ts, *_ in dataset.rows:
        second = ts // 1000
        people = seconds.get(second, ())
        if pid and (pid not in personal_seconds or len(people) > personal_seconds[pid][0]):
            personal_seconds[pid] = len(people), second
    equal = Counter()
    equal_total = 0
    minute, personal_minutes = Counter(), defaultdict(Counter)
    bomb, personal_bombs = (0, None), {}
    from .toolkit.emoji import clusters

    for row in dataset.rows:
        pid, ts, length, text, images = row
        minute[ts // 60000] += 1
        if pid:
            personal_minutes[pid][ts // 60000] += 1
        glyphs = len(clusters(text)) if text else 0
        if glyphs > bomb[0]:
            bomb = glyphs, row
        if pid and glyphs > personal_bombs.get(pid, 0):
            personal_bombs[pid] = glyphs
    peak_minute = max(minute, key=lambda key: (minute[key], -key)) if minute else 0
    for before, after in zip(dataset.rows, dataset.rows[1:]):
        if before[1] == after[1]:
            equal_total += 1
            if after[0]:
                equal[after[0]] += 1
    return freeze(
        {
            "longest": dataset.longest,
            "personal_longest": dataset.personal_longest,
            "second": (best_second, tuple(seconds.get(best_second, ()))),
            "personal_seconds": personal_seconds,
            "multi_seconds": sum(len(people) >= 2 for people in seconds.values()),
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
    # Two pointers per member, O(messages); preserves the overlapping-window
    # count used by the original item without rescanning everyone's messages.
    by_person = defaultdict(list)
    for index, (pid, ts, chars, text, images) in enumerate(dataset.rows):
        if pid and images > 0:
            by_person[pid].append((index, ts, images))
    bursts, best = Counter(), (0, "", len(dataset.rows))
    for pid, rows in by_person.items():
        right, total = 0, 0
        for left, (index, ts, images) in enumerate(rows):
            while right < len(rows) and rows[right][1] <= ts + seconds * 1000:
                total += rows[right][2]
                right += 1
            if total >= minimum:
                bursts[pid] += 1
                if total > best[0] or total == best[0] and index < best[2]:
                    best = total, pid, index
            total -= images
    return freeze((bursts, best[0], best[1]))
