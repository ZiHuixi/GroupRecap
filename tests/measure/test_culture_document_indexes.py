"""Reconciliation keeps doc/source IDs exact without whole-document copies."""
from collections.abc import Mapping
import sqlite3

import pytest

from app.measure.artifacts import ArtifactStore, CURRENT_BUILD, close_readers, spooled
from app.measure.datasets.culture_documents import MessageDocuments, BodyIndex, NormalizedDocuments
from app.measure.datasets.source_documents import seal_documents
from app.measure.datasets import culture_groups
from tests.measure.test_culture_expression_groups import _fixture


@pytest.mark.parametrize('native', [False, True])
def test_message_index_rekeys_filtered_ordinals_with_last_document_winning(tmp_path, native):
    records = {2: dict(message=7, body='old', sender='a', ts=10),
               5: dict(message=3, body='other', sender='b', ts=20),
               9: dict(message=7, body='new', sender='c', ts=30)}
    if native:
        with sqlite3.connect(':memory:') as db:
            db.execute('CREATE TABLE documents(doc INTEGER PRIMARY KEY,source INTEGER,body TEXT,sender TEXT,ts INTEGER)')
            db.executemany('INSERT INTO documents VALUES(?,?,?,?,?)',
                ((key, row['message'], row['body'], row['sender'], row['ts']) for key, row in records.items()))
            source = seal_documents(db, ArtifactStore(tmp_path), 'source')
    else:
        source = records

    @spooled
    def run():
        index = MessageDocuments(source)
        assert len(index) == 2
        assert index[7] == records[9]
        assert index[3] == records[5]
        assert 2 not in index and 5 not in index and 9 not in index
        with pytest.raises(KeyError):
            index[2]
        return index.path

    from pathlib import Path
    assert not Path(run()).exists()
    close_readers()


def test_no_full_document_scan_when_there_is_no_group_proposal():
    class Unneeded(Mapping):
        def __len__(self):
            return 3000000
        def __iter__(self):
            raise AssertionError('No proposal needs a source scan')
        def __getitem__(self, key):
            raise AssertionError('No proposal needs a source read')
    args = _fixture()
    args[1]._source_documents = Unneeded()
    for candidates, families in ((args[0], []), (args[0][1:], args[-1])):
        result = culture_groups.reconcile_expression_groups(candidates, *args[1:-1], families)
        assert result[:3] == (candidates, args[4], families)
        assert result[-1]['expressionGroups'] == 0


def test_full_group_projection_uses_disk_lookup_without_iterating_rekeyed_documents(tmp_path, monkeypatch):
    args = _fixture()
    expected = culture_groups.reconcile_expression_groups(*args)
    with sqlite3.connect(':memory:') as db:
        db.execute('CREATE TABLE documents(doc INTEGER PRIMARY KEY,source INTEGER,body TEXT,sender TEXT,ts INTEGER)')
        db.executemany('INSERT INTO documents VALUES(?,?,?,?,?)',
            ((key, row['message'], row['body'], row['sender'], row['ts'])
             for key, row in args[1]._source_documents.items()))
        args[1]._source_documents = seal_documents(db, ArtifactStore(tmp_path), 'source')
    def forbidden(self):
        raise AssertionError('Reconciliation must not copy every indexed document')
    monkeypatch.setattr(MessageDocuments, '__iter__', forbidden)
    assert culture_groups.reconcile_expression_groups(*args) == expected
    close_readers()


def test_body_index_preserves_empty_normalization_media_and_exact_membership():
    rows = (('a', 1, 3, ' X ', 0), ('b', 2, 1, 'x', 1),
            ('c', 3, 0, '', 0), ('d', 4, 1, ' ', 0), ('e', 5, 9, 'too long', 0))
    @spooled
    def run():
        index = BodyIndex(rows, lambda text: text.strip().lower(), 3)
        assert list(index['x']) == [0, 1]
        assert len(index['x']) == 2 and 1 in index['x'] and 2 not in index['x']
        assert list(index['']) == [3]
        assert not index['too long'] and not index['missing']
    run()


def test_short_document_normalization_only_reads_requested_records():
    class LookupOnly(dict):
        def __iter__(self):
            raise AssertionError('No full short-source scan')
        def items(self):
            raise AssertionError('No full short-source copy')
    source = LookupOnly({7: dict(body=' X ', sender='a', message=7, ts=1, link=True)})
    view = NormalizedDocuments(source, str.strip)
    assert view[7] == dict(body='X', sender='a', message=7, ts=1, link=True)
    assert source[7]['body'] == ' X '


def test_cancelled_index_build_removes_temporary_files(tmp_path):
    store = ArtifactStore(tmp_path, should_stop=lambda: True)
    token = CURRENT_BUILD.set((store, 'test'))
    try:
        @spooled
        def run():
            MessageDocuments({0: dict(message=7, body='text', sender='a', ts=1)})
        with pytest.raises(InterruptedError):
            run()
        assert not list(tmp_path.iterdir())
    finally:
        CURRENT_BUILD.reset(token)


@pytest.mark.parametrize('kind', ('documents', 'bodies'))
def test_temporary_index_growth_counts_toward_disk_budget_and_cleans_on_failure(tmp_path, monkeypatch, kind):
    from app.measure import artifacts
    monkeypatch.setattr(artifacts, 'DISK_WORK_BYTES', 1)
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'test'))
    try:
        @spooled
        def run():
            if kind == 'documents':
                index = MessageDocuments({0: dict(message=7, body='text', sender='a', ts=1)})
            else:
                index = BodyIndex([('a', 1, 4, 'text', 0)], str.lower, 300)
            assert index.path.parent == tmp_path and index.path.is_file()
            # The normal disk check is intentionally throttled to once/second.
            store._space_checked = -1
            store.check_space()
        with pytest.raises(OSError, match='32 GiB'):
            run()
        assert not list(tmp_path.iterdir())
    finally:
        CURRENT_BUILD.reset(token)


def test_failed_sqlite_connection_removes_index_file(tmp_path, monkeypatch):
    from app.measure.datasets import culture_documents
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'test'))
    def failed(*_args, **_kwargs):
        raise sqlite3.OperationalError('Synthetic connection failure')
    monkeypatch.setattr(culture_documents.sqlite3, 'connect', failed)
    try:
        @spooled
        def run():
            MessageDocuments({})
        with pytest.raises(sqlite3.OperationalError, match='Synthetic'):
            run()
        assert not list(tmp_path.iterdir())
    finally:
        CURRENT_BUILD.reset(token)


def test_crash_orphan_work_indexes_are_removed_by_next_worker_trim(tmp_path):
    from app.measure.artifacts import trim_cache
    from app.measure.datasets.culture_support import observation_db
    store = ArtifactStore(tmp_path)
    token = CURRENT_BUILD.set((store, 'test'))
    orphan_paths = []
    try:
        @spooled
        def run():
            view = MessageDocuments({0: dict(message=7, body='text', sender='a', ts=1)})
            with observation_db() as db:
                path = next(row[2] for row in db.execute('PRAGMA database_list') if row[1] == 'main')
                from pathlib import Path
                for live in (view.path, Path(path)):
                    assert '.tmp' in live.name
                    orphan = tmp_path / ('orphan-' + live.name)
                    orphan.write_bytes(b'private temporary observations')
                    orphan_paths.append(orphan)
        run()
        sealed = tmp_path / 'published.documents.sqlite3'
        sealed.write_bytes(b'keep sealed result')
        assert trim_cache(tmp_path) > 0
        assert sealed.read_bytes() == b'keep sealed result'
        assert not any(path.exists() for path in orphan_paths)
    finally:
        CURRENT_BUILD.reset(token)
