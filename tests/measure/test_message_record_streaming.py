"""Single-pass records preserve the established complete reading, ties and evidence."""
from collections import Counter, defaultdict
from heapq import nlargest, nsmallest
from itertools import islice
from random import Random
from types import SimpleNamespace

import pytest

from app.measure.artifacts import ArtifactStore, close_readers
from app.measure.datasets.frozen import freeze
from app.measure.metric_messages import message_records
from tests.test_corpus_projections import plain


# Deliberately simple multipass specification from the established calculator.
def reference_records(dataset):
    seconds = dataset.second_people
    best_second = max(seconds, key=lambda second: len(seconds[second])) if seconds else 0
    personal_seconds = {}
    for pid, ts, *_ in dataset.rows:
        second = ts // 1000
        people = seconds.get(second, ())
        if pid and (pid not in personal_seconds or len(people) > personal_seconds[pid][0]):
            personal_seconds[pid] = (len(people), second)
    equal = Counter()
    equal_total = 0
    minute, personal_minutes = (Counter(), defaultdict(Counter))
    bomb, personal_bombs = ((0, None), {})
    from app.measure.toolkit.emoji import clusters

    for row in dataset.rows:
        pid, ts, length, text, images = row
        minute[ts // 60000] += 1
        if pid:
            personal_minutes[pid][ts // 60000] += 1
        glyphs = len(clusters(text)) if text else 0
        if glyphs > bomb[0]:
            bomb = (glyphs, row)
        if pid and glyphs > personal_bombs.get(pid, 0):
            personal_bombs[pid] = glyphs
    peak_minute = max(minute, key=lambda key: (minute[key], -key)) if minute else 0
    for before, after in zip(dataset.rows, islice(dataset.rows, 1, None)):
        if before[1] == after[1]:
            equal_total += 1
            if after[0]:
                equal[after[0]] += 1
    return freeze(
        {
            "longest_records": [
                dict(pid=pid, ts=ts, value=chars, text=text[:12000], truncated=len(text) > 12000)
                for pid, ts, chars, text, images in nlargest(20, dataset.rows, key=lambda r: r[2])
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
                for s, pids in nsmallest(20, seconds.items(), key=lambda r: (-len(r[1]), r[0]))
                if len(pids) > 1
            ],
            "longest": dataset.longest,
            "personal_longest": dataset.personal_longest,
            "second": (best_second, tuple(seconds.get(best_second, ()))),
            "personal_seconds": personal_seconds,
            "multi_seconds": sum((len(people) >= 2 for people in seconds.values())),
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


@pytest.mark.parametrize('disk', (False, True))
@pytest.mark.parametrize('size', (0, 1, 850))
def test_record_readings_preserve_every_field_and_tie(tmp_path, disk, size):
    rng = Random(4619)
    texts = ('', '甲乙', '😀😀', '👩🏽‍💻🇨🇳❤️', 'x' * 13001)
    rows = tuple((('person-' + str(index % 9)) if index % 7 else '',
                  (rng.randrange(-5, 100) * 1000) + (index % 3),
                  (index % 6), texts[index % len(texts)], index % 2)
                 for index in range(size))
    seconds, minutes, personal = defaultdict(set), defaultdict(set), {}
    for row in rows:
        pid, stamp, length, _, _ = row
        if pid:
            seconds[stamp // 1000].add(pid)
            minutes[stamp // 60000].add(pid)
            if pid not in personal or length > personal[pid][2]:
                personal[pid] = row
    # Mapping insertion order controls best-second ties; this differs from the
    # chronological numeric ordering used by the displayed top records.
    seconds = {second: frozenset(people) for second, people in reversed(tuple(seconds.items()))}
    minutes = {minute: frozenset(people) for minute, people in minutes.items()}
    dataset = SimpleNamespace(rows=rows, second_people=seconds, minute_people=minutes,
        longest=max(rows, key=lambda row: row[2]) if rows else None, personal_longest=personal)
    expected = plain(reference_records(dataset))
    if disk:
        store = ArtifactStore(tmp_path / 'records')
        dataset.rows = store.rows('records', 'observations', rows, force=True)
        dataset.second_people = store.mapping('seconds', seconds)
        dataset.minute_people = store.mapping('minutes', minutes)
        dataset.personal_longest = store.mapping('personal', personal)
    try:
        actual = plain(message_records(dataset))
        assert actual == plain(reference_records(dataset))
        # Pickling a frozenset can change its internal iteration order. Preserve
        # the reference reading's observed tuple exactly on each storage path;
        # across storage paths those members are the same unordered collection.
        actual['second'] = actual['second'][0], tuple(sorted(actual['second'][1]))
        expected['second'] = expected['second'][0], tuple(sorted(expected['second'][1]))
        assert actual == expected
    finally:
        close_readers()


def test_record_observations_scan_once_without_random_second_reads(monkeypatch):
    class Once:
        calls = 0
        def __len__(self): return 9000
        def __iter__(self):
            self.calls += 1
            assert self.calls == 1
            return iter([('p', 1000, 1, '😀', 0)] * len(self))
    class StreamedSeconds:
        calls = 0
        def items(self):
            self.calls += 1
            assert self.calls == 1
            return iter([(1, frozenset({'p', 'q'}))])
        def get(self, *args):
            raise AssertionError('a record must not randomly read a second mapping')
    from app.measure.toolkit import emoji
    original, counts = emoji.clusters, []
    def clusters(text):
        counts.append(text)
        return original(text)
    monkeypatch.setattr(emoji, 'clusters', clusters)
    dataset = SimpleNamespace(rows=Once(), second_people=StreamedSeconds(),
        minute_people={0: frozenset({'p', 'q'})}, longest=None, personal_longest={})
    result = message_records(dataset)
    assert dataset.rows.calls == dataset.second_people.calls == 1
    assert len(counts) == 1
    assert result['equal_total'] == 8999
    assert result['personal_seconds']['p'] == (2, 1)
    assert result['bomb'][0] == 1


def test_glyph_memo_evicts_large_bodies_without_changing_counts(monkeypatch):
    from app.measure.toolkit import emoji
    calls = []
    def clusters(text):
        calls.append(text[0])
        return [None] * (ord(text[0]) % 4)
    monkeypatch.setattr(emoji, 'clusters', clusters)
    bodies = ['a' * 800000, 'b' * 800000, 'c' * 800000]
    rows = tuple(('p', 1000, len(text), text, 0) for text in (*bodies, bodies[0]))
    dataset = SimpleNamespace(rows=rows, second_people={1: frozenset({'p'})},
        minute_people={0: frozenset({'p'})}, longest=rows[0], personal_longest={'p': rows[0]})
    actual = message_records(dataset)
    assert calls == ['a', 'b', 'c', 'a']
    assert actual['bomb'][0] == 3
    assert actual['personal_bombs']['p'] == 3
