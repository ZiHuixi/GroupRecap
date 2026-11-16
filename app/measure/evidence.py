"""Bounded, exact text evidence; one scan matches all requested phrases."""
from collections import Counter, defaultdict

from .toolkit.matching import PhraseMatcher


def classification_examples(labels, *, score=None, maximum=3):
    groups = defaultdict(list)
    for pid, label in labels.items():
        groups[label].append(pid)
    return [dict(label=label, people=len(ids), examples=sorted(ids, key=lambda pid:(-(score or {}).get(pid,0),pid))[:maximum])
            for label,ids in sorted(groups.items())]


def phrase_evidence(rows, phrases, *, maximum=150, fold_ascii_case=False):
    phrases = tuple(dict.fromkeys(phrases))[:maximum]
    from .toolkit.word_keys import word_key

    key = word_key if fold_ascii_case else str
    names = defaultdict(list)
    for phrase in phrases:
        names[key(phrase)].append(phrase)
    matcher = PhraseMatcher(names)
    samples, users = defaultdict(list), defaultdict(Counter)
    for pid, ts, chars, text, images in rows:
        if not text:
            continue
        for matched in matcher.matches(key(text)):
            for phrase in names[matched]:
                if pid:
                    users[phrase][pid] += 1
                if len(samples[phrase]) < 3 and text[:400] not in samples[phrase]:
                    samples[phrase].append(text[:400])
    return {phrase: dict(samples=samples[phrase],
                         senders=[dict(pid=pid, count=n) for pid,n in sorted(users[phrase].items(), key=lambda r:(-r[1],r[0]))[:3]])
            for phrase in phrases}


def window_samples(rows, windows):
    """Attach up to three examples to disjoint windows in a single ordered pass."""
    ordered = sorted(windows, key=lambda r:r["ts"])
    cursor = 0
    for row in ordered:
        excerpts = []
        people = set()
        while cursor < len(rows) and rows[cursor][1] < row["ts"]:
            cursor += 1
        end = cursor
        while end < len(rows) and rows[end][1] < row["end_ts"]:
            if rows[end][0]:
                people.add(rows[end][0])
            if rows[end][3] and len(excerpts) < 3:
                excerpts.append(rows[end][3][:300])
            end += 1
        row["text"] = "\n\n".join(excerpts)
        row["people"] = len(people)
        row["members"] = sorted(people)[:8]
    return windows
