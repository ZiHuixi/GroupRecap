"""Typed immutable long-expression documents, copied within SQLite once."""
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
import os
import uuid


class SourceDocuments(Mapping):
    """Preserve full source dictionaries and ordinal lookups without row pickles."""
    def __init__(self, path):
        from ..artifacts import _artifact_db, ArtifactCorruption
        self.path = Path(path)
        stat = self.path.stat()
        self.revision = str(self.path.resolve()), stat.st_mtime_ns, stat.st_size
        with _artifact_db(self.path) as db:
            row = db.execute("SELECT value FROM info WHERE key='length'").fetchone()
            if row is None:
                raise ArtifactCorruption('缺少完整原文文档表')
            self.length = row[0]

    def __len__(self):
        return self.length

    def __iter__(self):
        from ..artifacts import _artifact_db
        with _artifact_db(self.path) as db:
            for row in db.execute('SELECT doc FROM documents ORDER BY doc'):
                yield row[0]

    @staticmethod
    def _value(row):
        return MappingProxyType(dict(message=row[0], body=row[1], sender=row[2], ts=row[3]))

    def __getitem__(self, key):
        from ..artifacts import _query_one
        if type(key) is not int:
            raise KeyError(key)
        row = _query_one(self.revision,
            'SELECT message,body,sender,ts FROM documents WHERE doc=?', (key,))
        if row is None:
            raise KeyError(key)
        return self._value(row)

    def items(self):
        from ..artifacts import _artifact_db, CURRENT_BUILD
        with _artifact_db(self.path) as db:
            cursor = db.execute('SELECT doc,message,body,sender,ts FROM documents ORDER BY doc')
            while rows := cursor.fetchmany(256):
                build = CURRENT_BUILD.get()
                if build and build[0].should_stop():
                    raise InterruptedError()
                for row in rows:
                    yield row[0], self._value(row[1:])

    def values(self):
        return (value for _key, value in self.items())


def seal_documents(db, store, signature):
    """Atomically publish all source-bearing working documents in native columns."""
    from ..artifacts import close_readers
    store.freeze_counter += 1
    # A sealed document handle may outlive a source cache rebuild. Never replace
    # its file: immutable SQLite readers must retain their original snapshot.
    target = store.root / (store.key(signature, 'source-documents', store.freeze_counter,
                                    uuid.uuid4().hex) + '.documents.sqlite3')
    temporary = target.with_suffix('.' + uuid.uuid4().hex + '.tmp')
    attached = False
    try:
        if store.should_stop():
            raise InterruptedError()
        store.check_space()
        db.commit()
        db.execute('ATTACH DATABASE ? AS sealed_documents', (str(temporary),))
        attached = True
        db.execute('PRAGMA sealed_documents.journal_mode=OFF')
        db.execute('PRAGMA sealed_documents.synchronous=OFF')
        db.execute('''CREATE TABLE sealed_documents.documents(
            doc INTEGER PRIMARY KEY,message INTEGER,body TEXT,sender TEXT,ts INTEGER)''')
        db.execute('CREATE TABLE sealed_documents.info(key TEXT PRIMARY KEY,value INTEGER) WITHOUT ROWID')
        db.set_progress_handler(lambda: int(store.should_stop()), 4096)
        try:
            db.execute('''INSERT INTO sealed_documents.documents
                SELECT doc,source,body,sender,ts FROM main.documents
                WHERE source IS NOT NULL ORDER BY doc''')
            db.execute('''INSERT INTO sealed_documents.info
                SELECT 'length',count(*) FROM sealed_documents.documents''')
            db.commit()
        except Exception:
            db.rollback()
            if store.should_stop():
                raise InterruptedError() from None
            raise
        finally:
            db.set_progress_handler(None, 0)
        db.execute('DETACH DATABASE sealed_documents')
        attached = False
        if store.should_stop():
            raise InterruptedError()
        store.check_space()
        close_readers(target)
        os.replace(temporary, target)
        return SourceDocuments(target)
    finally:
        if attached:
            db.rollback()
            db.execute('DETACH DATABASE sealed_documents')
        temporary.unlink(missing_ok=True)
