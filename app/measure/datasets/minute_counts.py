"""Ordered exact group minute counts without one pickle per bucket."""
from collections.abc import Mapping
from pathlib import Path
import uuid

from ..artifacts import _artifact_db, _query_one, CURRENT_BUILD
from .source_documents import seal_database


class MinuteCounts(Mapping):
    def __init__(self, path):
        self.path = Path(path)
        stat = self.path.stat()
        self.revision = str(self.path.resolve()), stat.st_mtime_ns, stat.st_size
        with _artifact_db(self.path) as db:
            self.length = db.execute('SELECT n FROM info').fetchone()[0]

    def __len__(self):
        return self.length

    def __iter__(self):
        return (minute for minute, _ in self.items())

    def __getitem__(self, key):
        if type(key) is not int or not -(2**63) <= key < 2**63:
            raise KeyError(key)
        row = _query_one(self.revision, 'SELECT n FROM minutes WHERE minute=?', (key,))
        if row is None:
            raise KeyError(key)
        return row[0]

    def items(self):
        build = CURRENT_BUILD.get()
        with _artifact_db(self.path) as db:
            cursor = db.execute('SELECT minute,n FROM minutes ORDER BY minute')
            while batch := cursor.fetchmany(4096):
                if build and build[0].should_stop():
                    raise InterruptedError()
                yield from batch


def seal_minutes(db, store, signature):
    target = store.root / (store.key(signature, 'minute-counts', uuid.uuid4().hex) + '.minutes.sqlite3')
    with seal_database(db, store, target):
        db.execute('CREATE TABLE sealed.minutes(minute INTEGER PRIMARY KEY,n INTEGER NOT NULL)')
        db.execute('CREATE TABLE sealed.info(n INTEGER NOT NULL)')
        count = db.execute('''INSERT INTO sealed.minutes
            SELECT minute,sum(n) FROM main.minute_facts GROUP BY minute ORDER BY minute''').rowcount
        db.execute('INSERT INTO sealed.info VALUES(?)', (count,))
    return MinuteCounts(target)
