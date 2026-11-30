"""Language formulae and experimental text algorithms; no named report outputs."""

from collections import Counter, defaultdict
from dataclasses import replace
import math
from .context import kaomoji_of, date_label, entropy, is_punct_only
from .datasets.frozen import freeze
from .datasets.language import LanguageRows, PUNCT_FEATURES
from .toolkit.segment import is_junk_token
from .toolkit.words import WordMiningOptions, finalize_word_frequency
from .options import options_for
from .toolkit.word_keys import word_key, fold_counts


def _word_label(dataset, key):
    return (getattr(dataset, 'word_labels', None) or {}).get(key, key)


def language_summary(dataset):
    return dataset


def lexical_density(dataset, *, minimum):
    scores = {
        pid: dataset.token_count.get(pid, 0) / count
        for pid, count in dataset.cjk.items()
        if count >= minimum
    }
    overall = sum(dataset.token_count.values()) / (sum(dataset.cjk.values()) or 1)
    return freeze((scores, overall))


def repeated_words(dataset, *, minimum):
    counts = {
        pid: sum((n for maximum, n in rows.items() if maximum >= minimum))
        for pid, rows in dataset.repeat_maxima.items()
    }
    examples = {pid: text for pid, (peak, text) in dataset.repeat_examples.items()
                if peak >= minimum and peak > 0}
    return freeze(dict(counts=counts, examples=examples))


def kaomoji(dataset, *, maximum):
    rows = dataset.rows
    observations = (rows.lexical.body_weights() if isinstance(rows, LanguageRows) else
                    ((text, 1) for _, _, text, _ in rows))
    counts = Counter()
    for text, weight in observations:
        face = kaomoji_of(text, max_chars=maximum)
        if face and face not in dataset.excluded_words:
            counts[face] += weight
    return freeze(counts)


def word_preferences(dataset, *, frequencies):
    from .toolkit.words import is_plausible_word

    freq = fold_counts(dict(frequencies))
    total = sum(freq.values()) or 1
    preferences = {}
    for pid, counts in dataset.profiles.items():
        profile_total = sum(counts.values())
        days = dataset.personal_daily.get(pid, {})
        preferences[pid] = [
            {
                'word': _word_label(dataset, word),
                'score': math.sqrt(count) * math.log1p(min(
                    30, (count + 1) / (profile_total + 20) / ((freq[word] + 1) / (total + 20)))),
                'count': count,
            }
            for word, count in counts.items()
            if count >= 3 and word in freq and 2 <= len(word) <= 16
            and len(days.get(word, ())) >= 2 and is_plausible_word(word, freq)
        ]
    return freeze(preferences)


def kmeans(points, k, rounds=12):
    if not points:
        return []
    if len(points) <= k:
        return list(range(len(points)))
    ordered = sorted(range(len(points)), key=lambda i: points[i][0])
    centers = [list(points[ordered[len(points) * (j + 1) // (k + 1)]]) for j in range(k)]
    labels = [0] * len(points)
    for _ in range(rounds):
        moved = False
        for i, point in enumerate(points):
            best = min(
                range(k), key=lambda pos: sum(((a - b) ** 2 for a, b in zip(point, centers[pos])))
            )
            if labels[i] != best:
                labels[i], moved = (best, True)
        for pos in range(k):
            members = [points[i] for i in range(len(points)) if labels[i] == pos]
            if members:
                centers[pos] = [sum(values) / len(members) for values in zip(*members)]
        if not moved:
            break
    return labels


def punctuation_persona(dataset, *, minimum, counts):
    population = dict(counts)
    vectors = {
        pid: tuple((row.get(char, 0) * 1000 / dataset.text_lengths[pid] for char in PUNCT_FEATURES))
        for pid, row in dataset.punctuation.items()
        if population.get(pid, 0) >= minimum and dataset.text_lengths[pid] >= 100
    }
    if len(vectors) < 4:
        return freeze(({}, {}))
    keys, points = (list(vectors), list(vectors.values()))
    labels = kmeans(points, 2)
    groups = defaultdict(list)
    for index, label in enumerate(labels):
        groups[label].append(index)
    names = {}
    for label, members in groups.items():
        mean = [
            sum((points[i][dim] for i in members)) / len(members)
            for dim in range(len(PUNCT_FEATURES))
        ]
        names[label] = "感叹型" if mean[2] + mean[3] >= mean[0] + mean[1] else "平稳型"
    return freeze(({pid: names[labels[i]] for i, pid in enumerate(keys)}, vectors))


def cloud(dataset, *, settings, keep):
    options = replace(options_for("words", WordMiningOptions, dict(settings)), top_n=keep + 1)
    rows = {}
    for output, mining in (("main", dataset.raw), ("dedup", dataset.dedup)):
        if mining is not None:
            entries = finalize_word_frequency(mining, options)
            evidence = []
            for word in sorted(mining.discovery_evidence,
                               key=lambda word: (-mining.discovery_evidence[word]["freq"], -len(word), word)):
                if word not in mining.discovered:
                    continue
                entry = {"text": word, **mining.discovery_evidence[word],
                         "appliedCount": mining.applied_count(word)}
                key = word_key(word)
                frequency = mining.word_freq.get(key, 0)
                # Discovered terms have at least two characters. Apply the
                # cloud's other quality filters before making them searchable.
                if (frequency >= max(1, options.min_freq) and options.min_word_len <= len(key) <= options.max_word_len
                        and not is_junk_token(key)):
                    entry.update(finalFrequency=frequency, displayText=mining.word_labels.get(key, word))
                evidence.append(entry)
            applied = sum(mining.applied_count(word) > 0 for word in mining.discovered)
            rows[output] = {
                "truncated": len(entries) > keep,
                "totalOccurrences": sum(mining.word_freq.values()),
                "discoveryEvidence": evidence,
                "discoverySummary": {"discovered": len(mining.discovered), "applied": applied,
                                     "unapplied": len(mining.discovered) - applied},
                "entries": tuple(
                    ((e.word, e.freq, e.sample, e.top_sender) for e in entries[:keep])
                ),
            }
    return freeze(rows)


def pair_contributions(dataset, *, pairs):
    personal = defaultdict(Counter)
    phrases = tuple((str(row[2]) or str(row[0]) + str(row[1]) for row in pairs))
    if not phrases:
        return freeze(personal)
    from .toolkit.matching import PhraseMatcher

    matcher = PhraseMatcher(phrases)
    multiplicity = Counter(phrases)
    from functools import lru_cache

    @lru_cache(maxsize=16384)
    def short_matches(text):
        return tuple(matcher.matches(text))

    rows = dataset.rows
    observations = (((pid, text, weight) for pid, _, weight, text in
                     rows.lexical.person_token_weights(include_text='cleaned')) if isinstance(rows, LanguageRows) else
                    ((pid, text, 1) for pid, _, text, _ in rows))
    for pid, text, weight in observations:
        if pid:
            matches = short_matches(text) if len(text) <= 128 else matcher.matches(text)
            for phrase in matches:
                personal[pid][phrase] += multiplicity[phrase] * weight
    return freeze(personal)


def vocabulary_divergence(dataset, *, frequencies):
    freq = fold_counts(dict(frequencies))
    total = sum(freq.values()) or 1
    base = {word: n / total for word, n in freq.items()}
    result = {}
    for pid, profile in dataset.content_profiles.items():
        n = sum(profile.values())
        score = (
            sum(
                (
                    value / n * math.log(value / n / max(base.get(word, 1e-09), 1e-09))
                    for word, value in profile.items()
                )
            )
            if n and base
            else None
        )
        result[pid] = (score, n, len(profile))
    return freeze((bool(base), result))


def surge(dataset, *, start_day, end_day, minimum, z_limit, personal_minimum):

    def inspect(daily, first, last, min_total, min_peak):
        rows = []
        span = last - first + 1
        if span <= 0:
            return rows
        for word, counts in daily.items():
            total = sum(counts.values())
            if total < min_total:
                continue
            peak = max(counts.values())
            if peak < min_peak:
                continue
            mean = total / span
            variance = sum((n * n for n in counts.values())) / span - mean * mean
            deviation = max(0.0, variance) ** 0.5
            z = (peak - mean) / deviation if deviation else 0.0
            day = min((day for day, n in counts.items() if n == peak))
            rows.append(
                {
                    "word": _word_label(dataset, word),
                    "day": date_label(day),
                    "count": peak,
                    "z": z,
                    "mean": mean,
                    "deviation": deviation,
                    "total": total,
                }
            )
        return rows

    group = [
        row
        for row in inspect(dataset.daily, start_day, end_day, minimum, 0)
        if row["deviation"] and row["z"] >= z_limit
    ]
    personal = {}
    for pid, daily in dataset.personal_daily.items():
        first, last = dataset.first_last[pid]
        rows = inspect(daily, first, last, 0, personal_minimum)
        if rows:
            personal[pid] = min(
                rows, key=lambda row: (-round(row["z"], 12), -row["count"], row["word"], row["day"])
            )
    return freeze((group, personal))


def cooccurrence(dataset, *, frequencies, top):
    from functools import lru_cache
    from .datasets.pair_counts import personal_pair_counts
    from .datasets.pair_groups import weighted_personal_rows
    allowed = {word for word, n in sorted(fold_counts(dict(frequencies)).items(), key=lambda row: (-row[1], row[0]))[:top]}
    pairs, occurrences, total = (Counter(), Counter(), 0)
    from itertools import combinations

    label = lru_cache(maxsize=16384)(lambda word:_word_label(dataset,word))
    rows = dataset.rows
    observations = (rows.lexical.person_token_weights() if isinstance(rows, LanguageRows) else
                    ((pid, tokens, 1) for pid, _, _, tokens in rows))

    def canonicalize(tokens):
        canonical = {word_key(token) for token in tokens}
        return tuple(sorted(canonical)), tuple(sorted(canonical & allowed))

    cached = lru_cache(maxsize=16384)(canonicalize)
    def personal_rows():
        nonlocal total
        for pid, tokens, weight in observations:
            tokens = tuple(tokens)
            canonical, words = cached(tokens) if len(tokens) <= 16 else canonicalize(tokens)
            if len(words) >= 2:
                total += weight
                for word in words:
                    occurrences[word] += weight
                for pair in combinations(words, 2):
                    pairs[pair] += weight
            if pid:
                yield pid, canonical, weight
    with weighted_personal_rows(personal_rows(), weighted=True) as grouped, personal_pair_counts() as personal:
        from ..infra.analysis_execution import counting_workers
        from .artifacts import CURRENT_BUILD
        workers = counting_workers() if CURRENT_BUILD.get() and len(dataset.rows) >= 20000 else 1
        if workers > 1:
            from .datasets.pair_parallel import populate_parallel
            from ..infra.performance import span
            from dataclasses import asdict
            with span('parallel', 'personal_pairs') as attributes:
                attributes.update(asdict(populate_parallel(personal,grouped,workers)))
        else:
            for pid,words,weight in grouped:
                personal.update_tokens(pid,words,weight)
        personal = personal.freeze(label)
    readings = {
        pair: (count, math.log2(count * total / (occurrences[pair[0]] * occurrences[pair[1]])))
        for pair, count in pairs.items()
    }
    pair_label = lambda pair: tuple(map(label, pair))
    # PersonalPairs already seals all rows and its exact summaries. Passing it
    # through generic Mapping freeze would re-read and discard those summaries.
    return (*freeze(({label(word) for word in allowed},
                   {pair_label(pair): value for pair, value in readings.items()},
                   {label(word): count for word, count in occurrences.items()}, total)),
            personal)


def topic_migration(dataset, *, top, personal_top):

    def transitions(monthly, limit):
        result = []
        months = sorted(monthly)
        for a, b in zip(months, months[1:]):
            before = {
                word
                for word, n in sorted(monthly[a].items(), key=lambda row: (-row[1], row[0]))[:limit]
            }
            after = {
                word
                for word, n in sorted(monthly[b].items(), key=lambda row: (-row[1], row[0]))[:limit]
            }
            if before and after:
                result.append(
                    {
                        "from": a,
                        "to": b,
                        "jaccard": round(len(before & after) / len(before | after), 3),
                        "shared": len(before & after),
                        "fresh": len(after - before),
                        "removed": len(before - after),
                        "beforeWords": sorted(_word_label(dataset, word) for word in before),
                        "afterWords": sorted(_word_label(dataset, word) for word in after),
                    }
                )
        return (len(months), result)

    return freeze(
        (
            transitions(dataset.monthly, top),
            {
                pid: transitions(months, personal_top)
                for pid, months in dataset.personal_monthly.items()
            },
        )
    )


def proper_words(dataset, *, frequencies, known_words):
    known = {word_key(word) for word in known_words} if known_words is not None else None
    return freeze(
        {
            _word_label(dataset, word): n
            for word, n in fold_counts(dict(frequencies)).items()
            if len(word) >= 2 and (known is None or word not in known)
        }
    )
