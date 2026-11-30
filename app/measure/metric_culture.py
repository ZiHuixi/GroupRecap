"""Candidate use, observed reuse evidence and repeat/chain summary metrics."""

from collections import Counter, defaultdict
from collections.abc import Mapping
from .datasets.frozen import freeze
from .toolkit.matching import PhraseMatcher
from .toolkit.shortmeme import NUMERIC_RE


def _report_evidence(value):
    """Keep miner diagnostics out of the public evidence contract."""
    if isinstance(value, Mapping):
        return {key: _report_evidence(child) for key, child in value.items()
                if key not in {"verdict", "verdicts", "verdictCounts", "verdict_counts",
                               "梗", "通用短语", "接龙", "模板", "长尾"}}
    if isinstance(value, (list, tuple)):
        return [_report_evidence(child) for child in value]
    return value


def _usage_dimensions(row):
    variants = {variant["text"] for variant in row.get("variants", ())
                if variant.get("text") and variant.get("count", 0) > 0}
    return {
        "多人使用": row.get("senders", 0) >= 2,
        "跨日使用": row.get("days", 0) >= 2,
        "多轮复用": row.get("reuse_episodes", 0) >= 2,
        "有字面变体": len(variants) >= 2,
    }


def _numeric_matches(text, allowed, examples):
    found = set()
    for match in NUMERIC_RE.finditer(text):
        number = match.group()
        if number not in allowed or number in found:
            continue
        found.add(number)
        samples = examples[number]
        if len(samples) < 3:
            # Keep the complete match visible even beyond the usual prefix.
            end = max(400, match.end())
            start = min(end - 400, match.start())
            sample = text[start:end]
            if sample not in samples:
                samples.append(sample)
    return found


def candidate_use(dataset):
    # The miners have already applied support and ownership gates. A diagnostic
    # classification must not silently remove otherwise qualified expressions.
    rows = [_report_evidence(row) for row in dataset.candidates]
    shown = rows
    authoritative = getattr(dataset, "usage", {}) or {}
    allowed = {row["text"] for row in rows}
    numeric = dataset.mode == "numeric"
    fallback_phrases = allowed if numeric else allowed.difference(authoritative)
    matcher = None if numeric else PhraseMatcher(fallback_phrases)
    hits = defaultdict(Counter)
    distinct = defaultdict(set)
    examples = defaultdict(list)
    for phrase, counts in authoritative.items():
        for pid, count in counts.items():
            if pid and count:
                hits[pid][phrase] = count
                distinct[pid].add(phrase)
    for pid, _ts, _length, text, _images in (dataset.rows if fallback_phrases else ()):
        if pid and text:
            found = _numeric_matches(text, allowed, examples) if numeric else matcher.matches(text)
            # dict_keys is not a set: set subtraction may walk every known
            # phrase for every message. Probe only the actual matches.
            unmatched = {phrase for phrase in found if phrase not in authoritative}
            hits[pid].update(unmatched)
            distinct[pid].update(unmatched)
    best, personal_top = {}, {}
    senders_by_phrase = defaultdict(list)
    for pid, counts in hits.items():
        valid = [(text, n) for text, n in counts.items() if text in allowed]
        if dataset.mode == "meme":
            for text, count in valid:
                senders_by_phrase[text].append(dict(pid=pid, count=count))
        if valid:
            best[pid] = min(valid, key=lambda row: (-row[1], row[0]))
            personal_top[pid] = [dict(text=text, count=n) for text, n in sorted(valid, key=lambda row: (-row[1], row[0]))[:8]]
    evidence = Counter({label: 0 for label in ("多人使用", "跨日使用", "多轮复用", "有字面变体")})
    for row in rows:
        evidence.update(label for label, present in _usage_dimensions(row).items() if present)
    personal_totals = {pid: len(found & allowed) for pid, found in distinct.items()}
    return freeze(
        dict(
            mode=dataset.mode,
            candidates=rows,
            shown=shown,
            suppressed=_report_evidence(dataset.suppressed),
            stats=_report_evidence(dataset.stats),
            evidence=evidence,
            best=best,
            personal_top=personal_top,
            personal_totals=personal_totals,
            sender_samples={
                text: sorted(senders, key=lambda sender: (-sender["count"], sender["pid"]))[:6]
                for text, senders in senders_by_phrase.items()
            },
            examples=examples,
        )
    )


def repeat_summary(dataset):
    events = []
    for index, e in enumerate(dataset.events):
        members = list(e.participant_keys)
        events.append(
            dict(
                text=e.text,
                count=e.count,
                members=members,
                senders=len(members) or e.sender_count,
                initiator=e.initiator_key,
                ts=e.start_ts,
                durationSeconds=e.duration_seconds,
                first_index=e.first_index,
                index=index,
            )
        )
    return freeze(dict(events=events, followers=dataset.followers, initiators=dataset.initiators))
