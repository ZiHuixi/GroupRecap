"""Candidate use, verdict membership and repeat/chain summary metrics."""

from collections import Counter, defaultdict
from .datasets.frozen import freeze
from .toolkit.matching import PhraseMatcher


def candidate_use(dataset):
    rows = dataset.candidates
    shown = [
        row for row in rows if dataset.mode != "meme" or row.get("verdict") in ("梗", "通用短语")
    ]
    authoritative = getattr(dataset, "usage", {}) or {}
    fallback_phrases = [row["text"] for row in rows
                        if dataset.mode == "numeric" or row["text"] not in authoritative]
    matcher = PhraseMatcher(fallback_phrases)
    hits = defaultdict(Counter)
    distinct = defaultdict(set)
    examples = defaultdict(list)
    for phrase, counts in authoritative.items():
        for pid, count in counts.items():
            if pid and count:
                hits[pid][phrase] = count
                distinct[pid].add(phrase)
    for pid, ts, length, text, images in (dataset.rows if fallback_phrases else ()):
        if pid and text:
            found = matcher.matches(text)
            # dict_keys is not a set: set subtraction may walk every known
            # phrase for every message. Probe only the actual matches.
            unmatched = {phrase for phrase in found if phrase not in authoritative}
            hits[pid].update(unmatched)
            distinct[pid].update(unmatched)
            if dataset.mode == "numeric":
                for phrase in found:
                    if len(examples[phrase]) < 3 and text[:400] not in examples[phrase]:
                        examples[phrase].append(text[:400])
    allowed = {row["text"] for row in shown}
    best, personal_top = {}, {}
    for pid, counts in hits.items():
        valid = [(text, n) for text, n in counts.items() if text in allowed]
        if valid:
            best[pid] = min(valid, key=lambda row: (-row[1], row[0]))
            personal_top[pid] = [dict(text=text, count=n) for text, n in sorted(valid, key=lambda row: (-row[1], row[0]))[:8]]
    verdicts = {}
    verdict_by_text = {row["text"]: row["verdict"] for row in rows if row.get("verdict")}
    for pid, found in distinct.items():
        counts = Counter(verdict_by_text[text] for text in found if text in verdict_by_text)
        if counts:
            verdicts[pid] = counts
    return freeze(
        dict(
            mode=dataset.mode,
            candidates=rows,
            shown=shown,
            suppressed=dataset.suppressed,
            stats=dataset.stats,
            verdicts=dataset.verdicts,
            best=best,
            personal_top=personal_top,
            personal_verdicts=verdicts,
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
