"""Typed source documents retain complete private maps across publication."""
from hashlib import sha256
import sqlite3

import pytest

from app.measure.artifacts import ArtifactStore, CURRENT_BUILD, close_readers
from app.measure.datasets.frozen import freeze
from app.measure.datasets.source_documents import SourceDocuments, seal_documents


def working_documents(db, count=8):
    db.execute('''CREATE TABLE documents(doc INTEGER PRIMARY KEY,source INTEGER,
        body TEXT,sender TEXT,ts INTEGER)''')
    rows = [(index, index * 3 if index % 3 else None, '完整正文😀' + str(index),
             'member-' + str(index % 4), 1790000000000 + index)
            for index in range(count)]
    db.executemany('INSERT INTO documents VALUES(?,?,?,?,?)', rows)
    return {index: dict(message=source, body=body, sender=sender, ts=stamp)
            for index, source, body, sender, stamp in rows if source is not None}


def test_typed_documents_preserve_gaps_order_immutability_and_restart(tmp_path):
    store = ArtifactStore(tmp_path)
    with sqlite3.connect(':memory:') as db:
        expected = working_documents(db)
        result = seal_documents(db, store, 'source')
    assert dict(result.items()) == expected
    assert list(result) == list(expected)
    assert result[7] == expected[7]
    for key in (0, -1, 100, '7', True):
        with pytest.raises(KeyError):
            result[key]
    with pytest.raises(TypeError):
        result[7]['body'] = 'changed'
    token = CURRENT_BUILD.set((store, 'source'))
    try:
        assert freeze(result) is result
        store.save('published', result)
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()
    restored, _charge = ArtifactStore(tmp_path).load('published')
    assert isinstance(restored, SourceDocuments)
    assert dict(restored.items()) == expected
    assert list(restored) == list(expected)
    assert not list(tmp_path.glob('*.tmp'))
    close_readers()


def test_cancelled_sql_copy_preserves_previous_target_and_cleans_attachment(tmp_path):
    store = ArtifactStore(tmp_path)
    with sqlite3.connect(':memory:') as db:
        expected = working_documents(db, 5000)
        first = seal_documents(db, store, 'source')
        before = sha256(first.path.read_bytes()).digest()
        replacement = ArtifactStore(tmp_path)
        checks = 0
        def stopped():
            nonlocal checks
            checks += 1
            return checks > 3
        replacement.should_stop = stopped
        with pytest.raises(InterruptedError):
            seal_documents(db, replacement, 'source')
        assert [row[1] for row in db.execute('PRAGMA database_list')] == ['main']
        assert db.execute('SELECT count(*) FROM documents').fetchone()[0] == 5000
    assert sha256(first.path.read_bytes()).digest() == before
    assert dict(first.items()) == expected
    assert not list(tmp_path.glob('*.tmp'))
    close_readers()


def test_sql_copy_reports_disk_budget_failure_and_cleans_attachment(tmp_path):
    store = ArtifactStore(tmp_path)
    checks = 0

    def check_space():
        nonlocal checks
        checks += 1
        if checks == 2:
            raise OSError('disk budget exceeded')

    store.check_space = check_space
    with sqlite3.connect(':memory:') as db:
        working_documents(db, 5000)
        with pytest.raises(OSError, match='disk budget exceeded'):
            seal_documents(db, store, 'source')
        assert [row[1] for row in db.execute('PRAGMA database_list')] == ['main']
        assert db.execute('SELECT count(*) FROM documents').fetchone()[0] == 5000
    assert not list(tmp_path.iterdir())


def test_same_signature_rebuild_preserves_every_existing_document_handle(tmp_path):
    store = ArtifactStore(tmp_path)
    with sqlite3.connect(':memory:') as db:
        expected = working_documents(db)
        first = seal_documents(db, store, 'same-source')
        # Keep both an indexed reader and a sequential reader open while a
        # separate store restarts its counter and rebuilds the same signature.
        assert first[1] == expected[1]
        iterator = first.items()
        head = next(iterator)
        db.execute('UPDATE documents SET body=? WHERE doc=?', ('重建后的不同正文', 1))
        second = seal_documents(db, ArtifactStore(tmp_path), 'same-source')
        assert second.path != first.path
        assert second[1]['body'] == '重建后的不同正文'
        assert first[1] == expected[1]
        assert dict([head, *iterator]) == expected
        assert dict(first.items()) == expected
        store.save('old-source', first)
        store.save('new-source', second)
    close_readers()
    old, _ = ArtifactStore(tmp_path).load('old-source')
    new, _ = ArtifactStore(tmp_path).load('new-source')
    assert dict(old.items()) == expected
    assert new[1]['body'] == '重建后的不同正文'
    assert not list(tmp_path.glob('*.tmp'))
    close_readers()


def test_complete_mining_private_result_matches_memory_oracle_and_restart(tmp_path):
    from collections.abc import Mapping, Sequence
    from dataclasses import fields, is_dataclass
    from types import SimpleNamespace
    from app.measure.toolkit.memes import MemeOptions, mine_memes
    def plain(value):
        if is_dataclass(value):
            return {field.name: plain(getattr(value, field.name)) for field in fields(value)}
        if isinstance(value, Mapping):
            return {key: plain(row) for key, row in value.items()}
        if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
            return tuple(plain(row) for row in value)
        return value
    patterns = ('今天我们一起去看天上的星星', '今天我们马上去看天上的星星',
                '今天我们都要去看天上的星星', '新的测试方案终于全部通过', '',
                '新的测试方案终于全部通过新的测试方案终于全部通过')
    messages = [SimpleNamespace(text=patterns[index % len(patterns)],
        sender='member-' + str(index % 4), timestamp_ms=1790000000000 + index * 3600000)
        for index in range(120)]
    options = MemeOptions(min_count=3, max_tokens=6)
    expected = mine_memes(messages, key_of=str, cut=list, options=options)
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'mining'))
    try:
        actual = mine_memes(messages, key_of=str, cut=list, options=options)
        assert isinstance(actual._source_documents, SourceDocuments)
        assert plain(actual) == plain(expected)
        assert list(actual._source_documents) == list(expected._source_documents)
        assert list(actual._candidate_evidence) == list(expected._candidate_evidence)
        store.save('result', actual)
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()
    restored, _charge = ArtifactStore(tmp_path).load('result')
    assert plain(restored) == plain(expected)
    assert not list(tmp_path.glob('*.tmp'))
    close_readers()
