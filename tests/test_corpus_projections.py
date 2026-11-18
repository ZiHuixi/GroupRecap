"""Projected reads equal complete frozen messages without full decoding."""
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict, fields, is_dataclass
from types import SimpleNamespace

import pytest

from app.corpus import Corpus
from app.corpus.snapshot import MessageSequence
from app.corpus.store import corpus_id, corpus_path
from app.measure.artifacts import CURRENT_BUILD, ArtifactStore, close_readers
from app.measure.context import InsightContext
from app.measure.datasets.temporal import TemporalDataset
from tests.test_corpus import raw


def plain(value):
    if is_dataclass(value):
        return {field.name: plain(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, Mapping):
        return {key: plain(row) for key, row in value.items()}
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return tuple(map(plain, value))
    return value


@pytest.mark.parametrize('scoped', (False, True))
def test_projections_match_all_fields_and_calendar_aggregates(tmp_path, monkeypatch, scoped):
    with Corpus(corpus_path(tmp_path, corpus_id('123','456')), account='123', group='456') as corpus:
        records = [dict(raw(n+1, ('正文😀','', '含\x00零字节', 'https://example.test')[n%4]),
                       senderUin=str(123+n%3), senderUid='u_'+str(n%3), sendNickName=str(n%7))
                   for n in range(620)]
        corpus.ingest(records)
        corpus.project()
        sequence = MessageSequence(corpus.path, corpus.freeze(0,2**53,'合成群'))
        if scoped:
            sequence = sequence.select('alternating', lambda: (m for m in sequence if m.index%3))
        expected = list(sequence)
        expected_text = [(m.text,m.sender,bool(m.has_link)) for m in expected if m.text]
        counts = Counter(tuple(asdict(m.sender).items()) for m in expected)
        calendar = [(m.sender,m.timestamp_ms,m.hour,m.char_count,m.image_count,m.kind.value) for m in expected]
        reference = TemporalDataset.build(expected, lambda sender: sender.uin)
        def forbidden(*args, **kwargs):
            pytest.fail('Projection decoded a complete message')
        monkeypatch.setattr('app.corpus.snapshot.decode_message', forbidden)
        assert list(sequence.text_rows()) == expected_text
        assert {tuple(asdict(sender).items()): n for sender,n in sequence.sender_counts()} == counts
        assert list(sequence.calendar_rows()) == calendar
        assert list(sequence.activity_rows()) == [(m.sender,m.timestamp_ms) for m in expected]
        identity = SimpleNamespace(key_of=lambda sender: sender.uin)
        baseline, projected = InsightContext(expected, identity), InsightContext(sequence, identity)
        assert projected.keys_of() == baseline.keys_of()
        for attr in ('per', 'active_day_counts', 'total', 'start_day', 'end_day', 'day_count'):
            assert getattr(projected, attr) == getattr(baseline, attr)
        store = ArtifactStore(tmp_path/'derived')
        token = CURRENT_BUILD.set((store,'projected-calendar'))
        try:
            actual = TemporalDataset.build(sequence, lambda sender: sender.uin)
            assert plain(actual) == plain(reference)
            store.save('calendar',actual)
            close_readers()
            restored,_ = store.load('calendar')
            assert plain(restored) == plain(reference)
            store.should_stop = lambda: True
            for method in (sequence.text_rows, sequence.sender_counts, sequence.calendar_rows,
                           sequence.activity_rows, sequence.activity_counts):
                with pytest.raises(InterruptedError):
                    next(method())
        finally:
            CURRENT_BUILD.reset(token)
            close_readers()
