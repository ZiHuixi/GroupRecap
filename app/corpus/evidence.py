"""Durable exact review search results; message/occurrence/body units stay separate."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import shutil
from .store import DISK_RESERVE_BYTES

from .codec import dumps
from functools import wraps


def bulk_review(function):
    @wraps(function)
    def wrapped(snapshot,export,identity,**kwargs):
        # This private build may share one connection across all candidates.
        # Published readers use their own short read transactions as before.
        token = BULK_CONNECTION.set({})
        succeeded = False
        try:
            result = function(snapshot,export,identity,**kwargs)
            succeeded = True
            return result
        finally:
            connections = BULK_CONNECTION.get()
            BULK_CONNECTION.reset(token)
            for db in connections.values():
                try:
                    if succeeded: db.commit()
                    else: db.rollback()
                finally: db.close()
    return wrapped


BULK_CONNECTION = ContextVar('review_bulk_connection',default=None)

DDL = '''
CREATE TABLE IF NOT EXISTS review_query_pins(analysis_id TEXT,signature TEXT,PRIMARY KEY(analysis_id,signature));
CREATE TABLE IF NOT EXISTS review_scope_pins(analysis_id TEXT,signature TEXT,PRIMARY KEY(analysis_id,signature));
CREATE TABLE IF NOT EXISTS review_rosters(signature TEXT PRIMARY KEY,payload BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS review_queries(
    query_id INTEGER PRIMARY KEY, signature TEXT UNIQUE, summary TEXT);
CREATE TABLE IF NOT EXISTS review_matches(
    query_id INTEGER NOT NULL REFERENCES review_queries ON DELETE CASCADE,
    position INTEGER NOT NULL, mvid INTEGER NOT NULL, occurrences INTEGER NOT NULL,
    PRIMARY KEY(query_id,position)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS review_examples(
    query_id INTEGER NOT NULL REFERENCES review_queries ON DELETE CASCADE,
    ordinal INTEGER NOT NULL, position INTEGER NOT NULL, body_id INTEGER NOT NULL,
    PRIMARY KEY(query_id,ordinal), UNIQUE(query_id,body_id)) WITHOUT ROWID;
'''


class EvidenceStore:
    def __init__(self, messages, settings):
        self.messages = messages
        self.path = Path(messages.path).parent / 'evidence.sqlite3'
        self.base = dumps(['review-v1',messages.dataset.as_dict(),messages.scope_id,settings])
        with self.connect() as db:
            db.executescript(DDL)
        from .report_evidence import initialize
        initialize(self)

    @contextmanager
    def connect(self):
        shared = BULK_CONNECTION.get()
        if shared is not None:
            if self.path not in shared:
                db = sqlite3.connect(self.path,timeout=30)
                db.execute('PRAGMA foreign_keys=ON')
                db.execute('PRAGMA journal_mode=WAL')
                shared[self.path] = db
            yield shared[self.path]
            return
        db = sqlite3.connect(self.path,timeout=30)
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA journal_mode=WAL')
        try:
            with db:
                yield db
        finally:
            db.close()

    def key(self,pattern):
        return sha256(dumps([self.base,pattern]).encode()).hexdigest()

    def get(self,pattern):
        with self.connect() as db:
            row = db.execute('SELECT query_id,summary FROM review_queries WHERE signature=?',(self.key(pattern),)).fetchone()
        if row is None:
            return None
        total,messages,distinct,summary = json.loads(row[1])
        return total,messages,distinct,EvidenceIndices(self.path,row[0],distinct),summary

    def begin(self,pattern):
        return EvidenceWriter(self,pattern)


class EvidenceIndices:
    def __init__(self,path,query_id,length):
        self.path,self.query_id,self.length = path,query_id,length
    def __len__(self):
        return self.length
    def __getitem__(self,key):
        if not isinstance(key,slice):
            index = key if key >= 0 else self.length+key
            result = self[index:index+1]
            if not result:
                raise IndexError(key)
            return result[0]
        start,end,step = key.indices(self.length)
        with sqlite3.connect(self.path) as db:
            rows = db.execute('SELECT position FROM review_examples WHERE query_id=? AND ordinal>=? AND ordinal<? ORDER BY ordinal',
                (self.query_id,start,end)).fetchall()
        return [row[0] for row in rows][::step]


class EvidenceWriter:
    def __init__(self,store,pattern):
        self.store,self.pattern = store,pattern
        with store.connect() as db:
            self.query_id = db.execute('INSERT INTO review_queries DEFAULT VALUES').lastrowid
        self.batch = []
        self.distinct = 0

    def append(self,position,occurrences):
        self.batch.append((position,occurrences))
        if len(self.batch) >= 256:
            self.flush()

    def append_resolved(self,position,occurrences,mvid,body_id):
        """Append IDs read in the same immutable scope pass as the match.

        The bulk builder already has these frozen IDs. Retaining them avoids
        resolving every matching position through the corpus a second time.
        """
        self.batch.append((position,occurrences,mvid,body_id))
        if len(self.batch) >= 256:
            self.flush()

    def flush(self):
        if not self.batch:
            return
        if shutil.disk_usage(self.store.path.parent).free<DISK_RESERVE_BYTES:
            raise OSError('审核证据磁盘可用空间不足 256 MiB，请释放空间后重试')
        # ATTACH is read-only here. All result publication happens in the
        # evidence DB; no transaction is claimed across the two databases.
        with self.store.connect() as db:
            if len(self.batch[0]) == 2 and not any(row[1]=='corpus' for row in db.execute('PRAGMA database_list')):
                db.execute('ATTACH DATABASE ? AS corpus',(str(self.store.messages.path),))
            # Reuse a single fixed-schema table for every candidate batch.
            # Repeated DROP/CREATE invalidated SQLite statements thousands of
            # times during complete-catalog publication.
            db.execute('''CREATE TEMP TABLE IF NOT EXISTS resolved(
                position INTEGER PRIMARY KEY,occurrences INTEGER,mvid INTEGER,body_id INTEGER)''')
            db.execute('DELETE FROM resolved')
            if len(self.batch[0]) == 4:
                db.executemany('INSERT INTO resolved VALUES(?,?,?,?)',self.batch)
            else:
                db.execute('CREATE TEMP TABLE IF NOT EXISTS incoming(position INTEGER PRIMARY KEY,occurrences INTEGER)')
                db.execute('DELETE FROM incoming')
                db.executemany('INSERT INTO incoming VALUES(?,?)',self.batch)
                db.execute('''INSERT INTO resolved SELECT i.position,i.occurrences,d.mvid,v.body_id
                    FROM incoming i CROSS JOIN corpus.scoped_messages d ON d.ordinal=i.position
                    CROSS JOIN corpus.message_versions v ON v.mvid=d.mvid WHERE d.scope_id=?''',
                    (self.store.messages.scope_id,))
            if db.execute('SELECT count(*) FROM resolved').fetchone()[0]!=len(self.batch):
                raise ValueError('审核证据消息范围不一致')
            db.execute('INSERT INTO review_matches SELECT ?,position,mvid,occurrences FROM resolved',(self.query_id,))
            db.execute('''INSERT INTO review_examples SELECT ?,?+row_number() OVER(ORDER BY position)-1,position,body_id
                FROM (SELECT body_id,min(position) position FROM resolved WHERE occurrences>0
                    AND NOT EXISTS (SELECT 1 FROM review_examples e
                        WHERE e.query_id=? AND e.body_id=resolved.body_id) GROUP BY body_id)''',
                (self.query_id,self.distinct,self.query_id))
            self.distinct += db.execute('SELECT changes()').fetchone()[0]
            if BULK_CONNECTION.get() is not None and db.total_changes-getattr(self.store,'_bulk_committed',0)>=65536:
                db.commit()
                self.store._bulk_committed = db.total_changes
        self.batch.clear()

    def finish(self,total,messages,summary):
        self.flush()
        with self.store.connect() as db:
            existing = db.execute('SELECT query_id FROM review_queries WHERE signature=?',(self.store.key(self.pattern),)).fetchone()
            if existing:
                db.execute('DELETE FROM review_queries WHERE query_id=?',(self.query_id,))
            else:
                db.execute('UPDATE review_queries SET signature=?,summary=? WHERE query_id=?',
                    (self.store.key(self.pattern),dumps([total,messages,self.distinct,summary]),self.query_id))
        return self.store.get(self.pattern)

    def abort(self):
        with self.store.connect() as db:
            db.execute('DELETE FROM review_queries WHERE query_id=? AND signature IS NULL',(self.query_id,))
