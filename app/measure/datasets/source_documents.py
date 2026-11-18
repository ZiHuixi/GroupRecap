"""Typed immutable expression documents, copied within SQLite once."""
from collections.abc import Mapping
from contextlib import contextmanager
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
            info = dict(db.execute('SELECT key,value FROM info'))
            if 'length' not in info:
                raise ArtifactCorruption('缺少完整原文文档表')
            self.length = info['length']
            self.linked = bool(info.get('linked'))

    def __len__(self):
        return self.length

    def __iter__(self):
        from ..artifacts import _artifact_db
        key = 'message' if self.linked else 'doc'
        with _artifact_db(self.path) as db:
            for row in db.execute(f'SELECT {key} FROM documents ORDER BY doc'):
                yield row[0]

    @staticmethod
    def _value(row):
        value = dict(message=row[0], body=row[1], sender=row[2], ts=row[3])
        if len(row) == 5:
            value['link'] = bool(row[4])
        return MappingProxyType(value)

    def __getitem__(self, key):
        from ..artifacts import _query_one
        if type(key) is not int:
            raise KeyError(key)
        sql = ('SELECT message,body,sender,ts,linked FROM documents WHERE message=?' if self.linked
               else 'SELECT message,body,sender,ts FROM documents WHERE doc=?')
        row = _query_one(self.revision, sql, (key,))
        if row is None:
            raise KeyError(key)
        return self._value(row)

    def items(self):
        from ..artifacts import _artifact_db, CURRENT_BUILD
        with _artifact_db(self.path) as db:
            sql = ('SELECT message,message,body,sender,ts,linked FROM documents ORDER BY doc' if self.linked
                   else 'SELECT doc,message,body,sender,ts FROM documents ORDER BY doc')
            cursor = db.execute(sql)
            while rows := cursor.fetchmany(256):
                build = CURRENT_BUILD.get()
                if build and build[0].should_stop():
                    raise InterruptedError()
                for row in rows:
                    yield row[0], self._value(row[1:])

    def values(self):
        return (value for _key, value in self.items())


def document_target(store, signature):
    # A sealed document handle may outlive a source cache rebuild. Never replace
    # its file: immutable SQLite readers must retain their original snapshot.
    return store.root / (store.key(signature, 'source-documents', uuid.uuid4().hex) + '.documents.sqlite3')


@contextmanager
def seal_database(db, store, target):
    """Copy scratch tables into a new immutable SQLite file and publish it."""
    temporary = target.with_suffix('.' + uuid.uuid4().hex + '.tmp')
    attached = False
    budget_error = None

    def interrupted():
        nonlocal budget_error
        if store.should_stop():
            return 1
        try:
            store.check_space()
        except OSError as error:
            # SQLite only receives the abort signal from a progress callback.
            budget_error = error
            return 1
        return 0

    try:
        if store.should_stop():
            raise InterruptedError()
        store.check_space()
        db.commit()
        db.execute('ATTACH DATABASE ? AS sealed', (str(temporary),))
        attached = True
        db.execute('PRAGMA sealed.journal_mode=OFF')
        db.execute('PRAGMA sealed.synchronous=OFF')
        db.execute('PRAGMA sealed.cache_size=-8192')
        db.set_progress_handler(interrupted, 4096)
        try:
            yield
            db.commit()
        except Exception:
            db.set_progress_handler(None, 0)
            db.rollback()
            if budget_error is not None:
                raise budget_error from None
            if store.should_stop():
                raise InterruptedError() from None
            raise
        finally:
            db.set_progress_handler(None, 0)
        db.execute('DETACH DATABASE sealed')
        attached = False
        if store.should_stop():
            raise InterruptedError()
        store.check_space()
        os.replace(temporary, target)
    finally:
        if attached:
            db.rollback()
            db.execute('DETACH DATABASE sealed')
        temporary.unlink(missing_ok=True)


def seal_documents(db, store, signature):
    """Atomically publish all source-bearing working documents in native columns."""
    target = document_target(store, signature)
    with seal_database(db, store, target):
        db.execute('''CREATE TABLE sealed.documents(
            doc INTEGER PRIMARY KEY,message INTEGER,body TEXT,sender TEXT,ts INTEGER)''')
        db.execute('CREATE TABLE sealed.info(key TEXT PRIMARY KEY,value INTEGER) WITHOUT ROWID')
        count = db.execute('''INSERT INTO sealed.documents
            SELECT doc,source,body,sender,ts FROM main.documents
            WHERE source IS NOT NULL ORDER BY doc''').rowcount
        db.execute("INSERT INTO sealed.info VALUES('length',?)", (count,))
    return SourceDocuments(target)
