"""Exact projected facts and all basic consumers, using public synthetic data."""
from dataclasses import fields
from types import SimpleNamespace

import pytest

from tests.fixture_messages import fixture_capture
from app.ingest.identity import build_identity_index
from app.ingest.models import NormalizedMessage
from app.measure.artifacts import ArtifactStore, CURRENT_BUILD, close_readers
from app.measure.datasets.emotes import EmoteDataset
from app.measure.datasets.events import EventDataset
from app.measure.datasets.gaps import GapDataset
from app.measure.datasets.members import MemberDataset
from app.measure.datasets.messages import MessageDataset
from app.measure.datasets.relations import RelationDataset
from app.measure.datasets.report import ReportDataset, quality_observations
from app.measure.datasets.resources import ResourceDataset
from app.measure.metric_activity import silence
from tests._helpers import leaderboard_fixture, write_export
from tests.test_corpus_projections import plain


@pytest.mark.parametrize('scoped', (False, True))
def test_every_normalized_attribute_and_basic_dataset_matches_memory(tmp_path, monkeypatch, scoped):
    export = fixture_capture(tmp_path / 'corpus', write_export(tmp_path, leaderboard_fixture()),
                        'synthetic-compact-facts')
    source = export.messages
    if scoped:
        source = source.select('odd-facts', lambda: (m for m in source if m.index % 3))
    expected = list(source)
    names = tuple(field.name for field in fields(NormalizedMessage)) + ('char_count',)
    for projected, message in zip(source.fact_rows(names), expected):
        assert tuple(projected) == tuple(getattr(message, name) for name in names)
    identity = build_identity_index(expected)
    relations = RelationDataset.build(expected, identity, expected)
    def report(rows):
        return ReportDataset.build(SimpleNamespace(messages=rows), identity, rows,
            SimpleNamespace(as_dict=lambda: {}))
    builders = (
        lambda rows: MessageDataset.build(rows, identity.key_of),
        lambda rows: GapDataset.build(rows, identity.key_of),
        lambda rows: EventDataset.build(rows, rows, identity),
        lambda rows: ResourceDataset.build(rows, identity.key_of),
        lambda rows: RelationDataset.build(rows, identity, rows),
        lambda rows: MemberDataset.build(rows, identity, relations),
        lambda rows: EmoteDataset.build(rows, identity.key_of),
        report,
        quality_observations,
    )
    def observable(dataset):
        if isinstance(dataset, GapDataset):
            # Native gap facts store only a corpus reference plus the summaries.
            # Compare ordered observations and exact retained evidence instead of private storage.
            return (list(dataset.adjacent()), plain(dataset.personal), plain(silence(dataset, seconds=0)))
        return plain(dataset)

    references = [observable(build(expected)) for build in builders]
    # Evidence may perform a small number of indexed full-message reads. Only
    # sequential full decoding is prohibited: each builder must select its facts.
    def forbidden(*args, **kwargs):
        raise AssertionError('basic facts decoded the full message sequence')
    monkeypatch.setattr(type(source), '__iter__', forbidden)
    store = ArtifactStore(tmp_path / 'derived')
    try:
        for index, build in enumerate(builders):
            signature = 'compact-' + str(index)
            token = CURRENT_BUILD.set((store, signature))
            try:
                actual = build(source)
                assert observable(actual) == references[index], index
                store.save(signature, actual)
                close_readers()
                restored, _ = ArtifactStore(store.root).load(signature)
                assert observable(restored) == references[index], index
            finally:
                CURRENT_BUILD.reset(token)
        token = CURRENT_BUILD.set((store, 'cancelled'))
        try:
            store.should_stop = lambda: True
            with pytest.raises(InterruptedError):
                next(source.fact_rows(('sender', 'timestamp_ms')))
        finally:
            CURRENT_BUILD.reset(token)
    finally:
        close_readers()


def test_projection_rejects_unknown_fields(tmp_path):
    export = fixture_capture(tmp_path / 'corpus', write_export(tmp_path, leaderboard_fixture()),
                        'synthetic-compact-facts')
    with pytest.raises(ValueError, match='Unknown normalized projection field'):
        next(export.messages.fact_rows(('untrusted_sql',)))
