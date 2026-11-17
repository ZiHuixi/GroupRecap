"""Disposable disk working sets for exact, untruncated phrase evidence."""
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from collections.abc import Mapping,Sequence
from functools import wraps
import pickle
import sqlite3
import uuid

from ..artifacts import CURRENT_BUILD
from ..datasets.frozen import freeze
from .matching import PhraseMatcher

SHORT_WORKSPACE = ContextVar('short_mining_workspace',default=None)


def external_short_working_sets(function):
    @wraps(function)
    def wrapped(*args,**kwargs):
        if not CURRENT_BUILD.get():
            return function(*args,**kwargs)
        with working_database() as db:
            workspace = Workspace(db)
            token = SHORT_WORKSPACE.set(workspace)
            try:
                return function(*args,**kwargs)
            finally:
                SHORT_WORKSPACE.reset(token)
    return wrapped


class Workspace:
    def __init__(self,db):
        self.db,self.serial,self.pending = db,0,0
        db.execute('CREATE TABLE nested(space INTEGER,owner TEXT,key INTEGER,value BLOB,PRIMARY KEY(space,owner,key)) WITHOUT ROWID')
    def table(self,*,vectors=False):
        self.serial += 1
        return Nested(self,self.serial,vectors)
    def wrote(self):
        self.pending += 1
        if self.pending>=4096:
            self.db.commit()
            self.pending = 0
            store,_ = CURRENT_BUILD.get()
            store.check_space()
            if store.should_stop(): raise InterruptedError()


class Nested(Mapping):
    def __init__(self,workspace,space,vectors):
        self.workspace,self.space,self.vectors = workspace,space,vectors
        self.lengths = {}
    def __iter__(self):
        return (row[0] for row in self.workspace.db.execute('SELECT DISTINCT owner FROM nested WHERE space=? ORDER BY owner',(self.space,)))
    def __len__(self):
        return self.workspace.db.execute('SELECT count(DISTINCT owner) FROM nested WHERE space=?',(self.space,)).fetchone()[0]
    def __getitem__(self,key):
        return Vector(self,key) if self.vectors else Inner(self,key)
    def get(self,key,default=None):
        return self[key] if len(self[key]) else default
    def setdefault(self,key,default=None):
        return self[key]


class Inner(Mapping):
    def __init__(self,parent,owner):
        self.parent,self.owner = parent,owner
    @property
    def args(self): return self.parent.space,self.owner
    @property
    def db(self): return self.parent.workspace.db
    def __len__(self):
        return self.db.execute('SELECT count(*) FROM nested WHERE space=? AND owner=?',self.args).fetchone()[0]
    def __iter__(self):
        return (row[0] for row in self.db.execute('SELECT key FROM nested WHERE space=? AND owner=? ORDER BY key',self.args))
    def __getitem__(self,key):
        row = self.db.execute('SELECT value FROM nested WHERE space=? AND owner=? AND key=?',(*self.args,key)).fetchone()
        if row is None: raise KeyError(key)
        return pickle.loads(row[0])
    def __setitem__(self,key,value):
        self.db.execute('INSERT OR REPLACE INTO nested VALUES(?,?,?,?)',(*self.args,key,pickle.dumps(value,protocol=5)))
        self.parent.workspace.wrote()
    def items(self):
        return ((key,pickle.loads(value)) for key,value in self.db.execute(
            'SELECT key,value FROM nested WHERE space=? AND owner=? ORDER BY key',self.args))


class Vector(Sequence):
    def __init__(self,parent,owner):
        self.inner = Inner(parent,owner)
    def __len__(self): return len(self.inner)
    def __iter__(self): return (value for key,value in self.inner.items())
    def __getitem__(self,key):
        if isinstance(key,slice):
            return [self[index] for index in range(*key.indices(len(self)))]
        if key<0: key += len(self)
        try: return self.inner[key]
        except KeyError as error: raise IndexError(key) from error
    def append(self,value):
        counts = self.inner.parent.lengths
        index = counts.get(self.inner.owner,0)
        self.inner[index] = value
        counts[self.inner.owner] = index+1


@contextmanager
def working_database():
    store, _signature = CURRENT_BUILD.get()
    store.check_space()
    path = store.root / (uuid.uuid4().hex+'.mining.tmp')
    db = sqlite3.connect(path)
    try:
        # This is restartable scratch work, never the authoritative corpus.
        db.executescript('PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; PRAGMA cache_size=-16384; PRAGMA temp_store=FILE;')
        yield db
    finally:
        db.close()
        path.unlink(missing_ok=True)


def collect(docs, candidates, *, blocked_spans=None):
    """Scan once to disk; materialize one candidate's support at a time."""
    from .memes import _support_from_positions
    store, signature = CURRENT_BUILD.get()
    names = dict(zip(candidates, range(len(candidates))))
    matcher = PhraseMatcher(candidates)
    with working_database() as db:
        db.execute('CREATE TABLE hits(candidate INTEGER,doc INTEGER,spans BLOB)')
        batch = []
        for index, doc in enumerate(docs):
            positions = defaultdict(list)
            for text, start, end in matcher.spans(doc.norm):
                if blocked_spans and any(left <= start and end <= right
                                        for left, right in blocked_spans.get(index, ())):
                    continue
                positions[text].append((start,end))
            batch.extend((names[text],index,pickle.dumps(spans,protocol=5))
                         for text,spans in positions.items())
            if len(batch)>=4096:
                db.executemany('INSERT INTO hits VALUES(?,?,?)',batch)
                batch.clear()
                db.commit()
                store.check_space()
                if store.should_stop():
                    raise InterruptedError()
        db.executemany('INSERT INTO hits VALUES(?,?,?)',batch)
        db.execute('CREATE INDEX hit_candidate ON hits(candidate,doc)')
        db.commit()
        def entries():
            for text, number in names.items():
                positions = store.positions(signature,((index,pickle.loads(spans)) for index,spans in
                    db.execute('SELECT doc,spans FROM hits WHERE candidate=? ORDER BY doc',(number,))))
                yield text,freeze(_support_from_positions(docs,text,positions))
        return dict(entries())


class Owners:
    """Mutable occurrence ownership with bounded SQLite pages instead of N dicts."""
    def __init__(self,db):
        self.db = db
        self.pending = 0
        db.execute('CREATE TABLE owners(doc INTEGER,start INTEGER,end INTEGER,owner TEXT)')
        db.execute('CREATE INDEX owner_doc ON owners(doc)')

    def get(self,index,default=()):
        return self.db.execute('SELECT start,end,owner FROM owners WHERE doc=?',(index,)).fetchall()

    def add(self,index,spans):
        self.db.executemany('INSERT INTO owners VALUES(?,?,?,?)',((index,*span) for span in spans))
        self.pending += 1
        if self.pending>=4096:
            self.db.commit()
            self.pending = 0
            store, _ = CURRENT_BUILD.get()
            store.check_space()
            if store.should_stop():
                raise InterruptedError()
