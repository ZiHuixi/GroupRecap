"""Bounded, exact text evidence; one scan matches all requested phrases."""
from collections import Counter, defaultdict

from .datasets.message_rows import MessageFactRows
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
    """Attach up to three examples from each window in observation order."""
    def observations():
        if isinstance(rows, MessageFactRows) and rows.chronological:
            for window in windows:
                yield window, rows.time_range(window["ts"], window["end_ts"])
            return

        cursor = 0
        for window in sorted(windows, key=lambda row: row["ts"]):
            while cursor < len(rows) and rows[cursor][1] < window["ts"]:
                cursor += 1
            yield window, interval(cursor, window["end_ts"])

    def interval(index, end_ts):
        while index < len(rows):
            observation = rows[index]
            if observation[1] >= end_ts:
                break
            yield observation
            index += 1

    for row, source in observations():
        excerpts = []
        people = set()
        for pid, _, _, text, _ in source:
            if pid:
                people.add(pid)
            if text and len(excerpts) < 3:
                excerpts.append(text[:300])
        row["text"] = "\n\n".join(excerpts)
        row["people"] = len(people)
        row["members"] = sorted(people)[:8]
    return windows
