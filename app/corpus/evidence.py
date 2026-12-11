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
CREATE TABLE IF NOT EXISTS review_match_groups(
    group_id INTEGER PRIMARY KEY, build_id TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS review_groups_by_build ON review_match_groups(build_id);
CREATE TABLE IF NOT EXISTS review_group_scores(
    group_id INTEGER NOT NULL REFERENCES review_match_groups ON DELETE CASCADE,
    query_id INTEGER NOT NULL REFERENCES review_queries ON DELETE CASCADE,
    occurrences INTEGER NOT NULL, PRIMARY KEY(group_id,query_id)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS review_scores_by_query ON review_group_scores(query_id,group_id);
CREATE TABLE IF NOT EXISTS review_group_messages(
    group_id INTEGER NOT NULL REFERENCES review_match_groups ON DELETE CASCADE,
    position INTEGER NOT NULL, mvid INTEGER NOT NULL,
    PRIMARY KEY(group_id,position)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS review_examples(
    query_id INTEGER NOT NULL REFERENCES review_queries ON DELETE CASCADE,
    ordinal INTEGER NOT NULL, position INTEGER NOT NULL, body_id INTEGER NOT NULL,
    PRIMARY KEY(query_id,ordinal), UNIQUE(query_id,body_id)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS review_exact_spans(
    query_id INTEGER NOT NULL REFERENCES review_queries ON DELETE CASCADE,
    position INTEGER NOT NULL, spans TEXT NOT NULL,
    PRIMARY KEY(query_id,position)) WITHOUT ROWID;
'''


def prune_match_groups(db, build_id=None):
    """Remove message groups whose last attached query has been removed."""
    if build_id is None and not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='review_match_groups'"
    ).fetchone():
        return
    condition = 'build_id=? AND ' if build_id is not None else ''
    db.execute(f'''DELETE FROM review_match_groups WHERE {condition}NOT EXISTS (
        SELECT 1 FROM review_group_scores s WHERE s.group_id=review_match_groups.group_id)''',
        (build_id,) if build_id is not None else ())


def match_rows(db, query_id):
    """Read per-message occurrences in source order from either storage format."""
    direct = 'SELECT position,mvid,occurrences FROM review_matches WHERE query_id=?'
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='review_group_scores'"
    ).fetchone():
        return db.execute(direct + ' ORDER BY position', (query_id,))
    return db.execute(direct + ''' UNION ALL
        SELECT m.position,m.mvid,s.occurrences FROM review_group_scores s
        CROSS JOIN review_group_messages m ON m.group_id=s.group_id
        WHERE s.query_id=? ORDER BY position''', (query_id, query_id))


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
                db = sqlite3.connect(self.path,timeout=30,uri=True)
                db.execute('PRAGMA foreign_keys=ON')
                db.execute('PRAGMA journal_mode=WAL')
                shared[self.path] = db
            yield shared[self.path]
            return
        db = sqlite3.connect(self.path,timeout=30,uri=True)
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
    def positions(self):
        # Unlike the index sequence, include repeated message bodies too.
        from contextlib import closing
        with closing(sqlite3.connect(self.path)) as db:
            for position, _, _ in match_rows(db, self.query_id):
                yield position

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
        self.recent_examples = set()

    def append(self,position,occurrences,*,spans=None):
        self.batch.append((position,occurrences,spans))
        if len(self.batch) >= 256:
            self.flush()

    def flush(self):
        if not self.batch:
            return
        if shutil.disk_usage(self.store.path.parent).free<DISK_RESERVE_BYTES:
            import errno
            raise OSError(errno.ENOSPC, '审核证据磁盘可用空间不足 256 MiB，请释放空间后重试')
        # ATTACH is read-only here. All result publication happens in the
        # evidence DB; no transaction is claimed across the two databases.
        with self.store.connect() as db:
            self._write_unresolved(db)
            if BULK_CONNECTION.get() is not None and db.total_changes-getattr(self.store,'_bulk_committed',0)>=65536:
                db.commit()
                self.store._bulk_committed = db.total_changes
        self.batch.clear()

    def _write_unresolved(self, db):
        if not any(row[1] == 'corpus' for row in db.execute('PRAGMA database_list')):
            db.execute('ATTACH DATABASE ? AS corpus', (str(self.store.messages.path),))
        db.execute('CREATE TEMP TABLE IF NOT EXISTS incoming(position INTEGER PRIMARY KEY,occurrences INTEGER)')
        db.execute('DELETE FROM incoming')
        db.executemany('INSERT INTO incoming VALUES(?,?)', ((position, count) for position,count,_ in self.batch))
        db.execute('''CREATE TEMP TABLE IF NOT EXISTS resolved(
            position INTEGER PRIMARY KEY,occurrences INTEGER,mvid INTEGER,body_id INTEGER)''')
        db.execute('DELETE FROM resolved')
        count = db.execute('''INSERT INTO resolved SELECT i.position,i.occurrences,d.mvid,v.body_id
            FROM incoming i CROSS JOIN corpus.scoped_messages d ON d.ordinal=i.position
            CROSS JOIN corpus.message_versions v ON v.mvid=d.mvid WHERE d.scope_id=?''',
            (self.store.messages.scope_id,)).rowcount
        if count != len(self.batch):
            raise ValueError('审核证据消息范围不一致')
        db.execute('INSERT INTO review_matches SELECT ?,position,mvid,occurrences FROM resolved', (self.query_id,))
        db.executemany('INSERT INTO review_exact_spans VALUES(?,?,?)',
                       ((self.query_id, position, dumps(spans)) for position, _, spans in self.batch if spans is not None))
        self._write_examples(db, 'SELECT body_id,min(position) AS position FROM resolved WHERE occurrences>0 GROUP BY body_id')

    def _write_examples(self, db, examples_sql):
        cursor = db.execute(f'''INSERT INTO review_examples
            SELECT ?,?+row_number() OVER(ORDER BY candidate.position)-1,candidate.position,candidate.body_id
            FROM ({examples_sql}) AS candidate WHERE NOT EXISTS (SELECT 1 FROM review_examples AS example
                WHERE example.query_id=? AND example.body_id=candidate.body_id)''',
            (self.query_id, self.distinct, self.query_id))
        self.distinct += cursor.rowcount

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
