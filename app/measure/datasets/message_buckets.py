"""Immutable native maps from time buckets to active participants."""

from collections.abc import Mapping
import json
from pathlib import Path
import sqlite3
import uuid

from ..artifacts import ArtifactCorruption
from .source_documents import seal_database


class BucketPeople(Mapping):
    def __init__(self, path, seconds):
        from ..artifacts import _artifact_db

        if seconds not in (1, 60):
            raise ValueError('Invalid message bucket interval')
        self.path = Path(path)
        self.seconds = seconds
        stat = self.path.stat()
        self.revision = str(self.path.resolve()), stat.st_mtime_ns, stat.st_size
        with _artifact_db(self.path) as db:
            try:
                row = db.execute('SELECT length FROM info WHERE seconds=?', (seconds,)).fetchone()
            except sqlite3.DatabaseError as error:
                raise ArtifactCorruption('Invalid message bucket artifact') from error
        if row is None:
            raise ArtifactCorruption('Incomplete message buckets')
        self.length = row[0]

    def __len__(self):
        return self.length

    def __iter__(self):
        from ..artifacts import _artifact_db

        with _artifact_db(self.path) as db:
            for bucket, in db.execute('SELECT bucket FROM buckets WHERE seconds=? ORDER BY bucket', (self.seconds,)):
                yield bucket

    def __getitem__(self, bucket):
        from ..artifacts import _query_one

        if type(bucket) is not int or not -(2**63) <= bucket < 2**63:
            raise KeyError(bucket)
        row = _query_one(self.revision, 'SELECT people FROM buckets WHERE seconds=? AND bucket=?',
                         (self.seconds, bucket))
        if row is None:
            raise KeyError(bucket)
        return frozenset(json.loads(row[0]))

    def items(self):
        from ..artifacts import _artifact_db, CURRENT_BUILD

        with _artifact_db(self.path) as db:
            rows = db.execute('SELECT bucket,people FROM buckets WHERE seconds=? ORDER BY bucket', (self.seconds,))
            while batch := rows.fetchmany(256):
                build = CURRENT_BUILD.get()
                if build and build[0].should_stop():
                    raise InterruptedError()
                for bucket, people in batch:
                    yield bucket, frozenset(json.loads(people))

    def values(self):
        return (people for _, people in self.items())


def seal_people(db, store, signature):
    target = store.root / (store.key(signature, 'message-buckets', uuid.uuid4().hex) + '.buckets.sqlite3')
    with seal_database(db, store, target):
        db.execute('CREATE TABLE sealed.info(seconds INTEGER PRIMARY KEY,length INTEGER NOT NULL)')
        db.execute('''CREATE TABLE sealed.buckets(seconds INTEGER,bucket INTEGER,people TEXT NOT NULL,
            PRIMARY KEY(seconds,bucket)) WITHOUT ROWID''')
        for seconds in (1, 60):
            width = seconds * 1000
            count = db.execute('''INSERT INTO sealed.buckets
                SELECT ?,bucket,people FROM (
                    SELECT ts/?2-(ts%?2<0) AS bucket,json_group_array(DISTINCT person) AS people FROM main.facts
                    WHERE person IS NOT NULL GROUP BY bucket ORDER BY bucket
                )''', (seconds, width)).rowcount
            db.execute('INSERT INTO sealed.info VALUES(?,?)', (seconds, count))
    return BucketPeople(target, 1), BucketPeople(target, 60)
