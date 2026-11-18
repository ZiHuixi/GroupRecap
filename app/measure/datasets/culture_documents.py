"""Bounded working indexes for exact expression reconciliation.

The long miner keys documents by filtered ordinal; reconciliation keys them
by original message ordinal. Re-key on disk instead of expanding every body
into Python objects. These temporary indexes never become report facts.
"""
from collections.abc import Mapping, Collection
from functools import lru_cache
from pathlib import Path
import sqlite3
import tempfile

from ..artifacts import CURRENT_BUILD, close_after_build


def _check():
    build = CURRENT_BUILD.get()
    if build:
        if build[0].should_stop():
            raise InterruptedError()
        build[0].check_space()


class _Index:
    def __init__(self):
        build = CURRENT_BUILD.get()
        # Root-level files are included in ArtifactStore's working-disk budget.
        # Close the temporary OS handle before SQLite opens it on Windows.
        with tempfile.NamedTemporaryFile(prefix='culture-', suffix='.tmp.sqlite3',
                dir=build[0].root if build else None, delete=False) as file:
            self.path = Path(file.name)
        try:
            close_after_build(self)
            self.db = sqlite3.connect(self.path, uri=True)
            self.db.executescript('''PRAGMA cache_size=-8192; PRAGMA temp_store=FILE;
                PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;''')
            self.db.set_progress_handler(self._progress, 4096)
        except BaseException:
            self.close()
            raise

    @staticmethod
    def _progress():
        build = CURRENT_BUILD.get()
        return int(bool(build and build[0].should_stop()))

    def close(self):
        try:
            if hasattr(self, 'db'):
                self.db.close()
        finally:
            self.path.unlink(missing_ok=True)

    def execute(self, sql, parameters=()):
        try:
            return self.db.execute(sql, parameters)
        except sqlite3.OperationalError:
            _check()
            raise


class MessageDocuments(_Index, Mapping):
    """Last document for each message, exactly like the former dict re-key."""
    def __init__(self, source):
        super().__init__()
        self.db.execute('''CREATE TABLE documents(
            message INTEGER PRIMARY KEY,body TEXT,sender TEXT,ts INTEGER)''')
        from .source_documents import SourceDocuments
        if isinstance(source, SourceDocuments):
            self.db.execute('ATTACH DATABASE ? AS source',
                            (source.path.resolve().as_uri() + '?mode=ro',))
            try:
                self.db.execute('''INSERT OR REPLACE INTO documents
                    SELECT message,body,sender,ts FROM source.documents ORDER BY doc''')
                self.db.commit()
            except sqlite3.OperationalError:
                self.db.rollback()
                _check()
                raise
            finally:
                self.db.execute('DETACH DATABASE source')
        else:
            for index, record in enumerate(source.values()):
                if index % 256 == 0:
                    _check()
                self.db.execute('INSERT OR REPLACE INTO documents VALUES(?,?,?,?)',
                    (record['message'], record['body'], record['sender'], record['ts']))
            self.db.commit()
        self.length = self.db.execute('SELECT count(*) FROM documents').fetchone()[0]
        self._lookup = lru_cache(maxsize=4096)(self._read)
        _check()

    def _read(self, key):
        if type(key) is not int:
            raise KeyError(key)
        row = self.db.execute('SELECT message,body,sender,ts FROM documents WHERE message=?',
                              (key,)).fetchone()
        if row is None:
            raise KeyError(key)
        return dict(message=row[0], body=row[1], sender=row[2], ts=row[3])

    def __getitem__(self, key):
        return self._lookup(key)

    def __iter__(self):
        return (row[0] for row in self.db.execute('SELECT message FROM documents ORDER BY message'))

    def __len__(self):
        return self.length

    def close(self):
        if hasattr(self, '_lookup'):
            self._lookup.cache_clear()
        super().close()


class NormalizedDocuments(Mapping):
    """Normalize only requested short-source records, with a bounded cache."""
    def __init__(self, source, normalize):
        self.source, self.normalize = source, normalize
        self._lookup = lru_cache(maxsize=4096)(self._read)

    def _read(self, key):
        record = self.source[key]
        return dict(record, body=self.normalize(record['body']))

    def __getitem__(self, key):
        return self._lookup(key)

    def __iter__(self):
        return iter(self.source)

    def __len__(self):
        return len(self.source)


class BodyIndex(_Index):
    """Complete normalized body membership, without all-message Python sets."""
    def __init__(self, rows, normalize, max_length):
        super().__init__()
        self.db.execute('CREATE TABLE bodies(body TEXT,message INTEGER PRIMARY KEY)')
        for index, (_pid, _ts, _length, text, _images) in enumerate(rows):
            if index % 256 == 0:
                _check()
            if text:
                body = normalize(text)
                if len(body) <= max_length:
                    self.db.execute('INSERT INTO bodies VALUES(?,?)', (body, index))
        self.execute('CREATE INDEX body_messages ON bodies(body,message)')
        self.db.commit()
        _check()

    def __getitem__(self, body):
        return _BodyMatches(self.db, body)


class _BodyMatches(Collection):
    def __init__(self, db, body):
        self.db, self.body = db, body
        self.length = db.execute('SELECT count(*) FROM bodies WHERE body=?', (body,)).fetchone()[0]

    def __len__(self):
        return self.length

    def __contains__(self, key):
        return self.db.execute('SELECT 1 FROM bodies WHERE body=? AND message=?',
                               (self.body, key)).fetchone() is not None

    def __iter__(self):
        for index, row in enumerate(self.db.execute(
                'SELECT message FROM bodies WHERE body=? ORDER BY message', (self.body,))):
            if index % 256 == 0:
                _check()
            yield row[0]
