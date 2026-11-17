"""Native scope writes preserve original indices, duplicates and atomicity."""
import sqlite3

import pytest

from app.corpus import Corpus
from app.corpus.snapshot import MessageSequence
from app.corpus.store import corpus_id, corpus_path
from tests.test_corpus import raw


@pytest.fixture
def messages(tmp_path):
    with Corpus(corpus_path(tmp_path, corpus_id('123', '456')), account='123', group='456') as corpus:
        corpus.ingest([raw(index + 1) for index in range(900)])
        corpus.project()
        # Imported timestamp overrides need not lie on a whole second.
        corpus.db.execute("UPDATE message_versions SET detail=json_set(detail,'$._timestamp_ms',1700000000123+mid*1001) WHERE body_id IS NOT NULL")
        corpus.db.commit()
        return MessageSequence(corpus.path, corpus.freeze(0, 2**53))


def trace_connections(monkeypatch, callback):
    original = sqlite3.connect
    def connect(*args, **kwargs):
        db = original(*args, **kwargs)
        db.set_trace_callback(callback)
        return db
    monkeypatch.setattr(sqlite3, 'connect', connect)


def assert_no_unpublished_scope(sequence):
    with Corpus(sequence.path, readonly=True) as corpus:
        assert corpus.db.execute('SELECT count(*) FROM message_scopes WHERE signature IS NULL').fetchone()[0] == 0
        assert corpus.db.execute('SELECT count(*) FROM scoped_messages s LEFT JOIN message_scopes p ON p.scope_id=s.scope_id WHERE p.scope_id IS NULL').fetchone()[0] == 0


def test_generic_selection_writes_one_statement_per_batch_and_preserves_duplicates(messages, monkeypatch):
    source = list(messages)
    positions = list(range(850, 10, -1)) + [20, 20, 899, 1]
    statements = []
    trace_connections(monkeypatch, lambda sql: statements.append(sql) if sql.startswith('WITH selected(') else None)
    selected = messages.select('reordered-duplicates', lambda: (source[index] for index in positions))
    assert [message.index for message in selected] == positions
    assert [message.message_id for message in selected] == [source[index].message_id for index in positions]
    assert len(statements) == (len(positions) + 255) // 256
    def forbidden():
        raise AssertionError('a published scope must reuse membership')
    cached = messages.select('reordered-duplicates', forbidden)
    assert cached.scope_id == selected.scope_id
    # Filtering a reordered scope retains the dataset's original source index.
    nested = selected.select_range('nested-range', source[20].timestamp_ms, source[25].timestamp_ms)
    assert [message.index for message in nested] == [index for index in positions if 20 <= index <= 25]
    assert_no_unpublished_scope(messages)


@pytest.mark.parametrize('start,end', ((0, 0), (0, 27), (20, 0), (20, 27), (27, 20)))
def test_native_date_range_matches_inclusive_exact_milliseconds(messages, start, end):
    source = list(messages)
    low = source[start].timestamp_ms if start else 0
    high = source[end].timestamp_ms if end else 0
    selected = messages.select_range('range-' + str((start, end)), low, high)
    expected = [message for message in source if (not low or message.timestamp_ms >= low)
                and (not high or message.timestamp_ms <= high)]
    assert list(selected) == expected
    if not low and not high:
        assert selected is messages
    else:
        cached = messages.select_range('range-' + str((start, end)), low, high)
        assert cached.scope_id == selected.scope_id
    assert_no_unpublished_scope(messages)


def test_generic_builder_failure_rolls_back_every_already_committed_batch(messages):
    def broken():
        for index, message in enumerate(messages):
            if index == 600:
                raise RuntimeError('synthetic failure after committed batches')
            yield message
    with pytest.raises(RuntimeError):
        messages.select('failed-builder', broken)
    assert_no_unpublished_scope(messages)
    with Corpus(messages.path, readonly=True) as corpus:
        assert corpus.db.execute('SELECT count(*) FROM scoped_messages').fetchone()[0] == 0


def test_duplicate_scope_builder_reuses_complete_winner_atomically(messages):
    source, winner = list(messages)[:600], []
    def outer():
        for index, message in enumerate(source):
            if index == 300:
                winner.append(messages.select('same-signature', lambda: iter(source)))
            yield message
    selected = messages.select('same-signature', outer)
    assert selected.scope_id == winner[0].scope_id
    assert list(selected) == source
    assert_no_unpublished_scope(messages)
    with Corpus(messages.path, readonly=True) as corpus:
        assert corpus.db.execute('SELECT count(*) FROM message_scopes').fetchone()[0] == 1
        assert corpus.db.execute('SELECT count(*) FROM scoped_messages').fetchone()[0] == len(source)


@pytest.mark.parametrize('native', (False, True))
def test_cancel_during_scope_write_never_publishes_partial_membership(messages, monkeypatch, native):
    source = list(messages)
    cancelled = False
    def trace(sql):
        nonlocal cancelled
        if sql.startswith('WITH selected(') or sql.startswith('INSERT INTO scoped_messages\n'):
            cancelled = True
    trace_connections(monkeypatch, trace)
    messages.should_stop = lambda: cancelled
    with pytest.raises(InterruptedError):
        if native:
            messages.select_range('cancelled-native', source[5].timestamp_ms, source[-5].timestamp_ms)
        else:
            messages.select('cancelled-generic', lambda: iter(source))
    assert cancelled
    assert_no_unpublished_scope(messages)
    with Corpus(messages.path, readonly=True) as corpus:
        assert corpus.db.execute('SELECT count(*) FROM scoped_messages').fetchone()[0] == 0
