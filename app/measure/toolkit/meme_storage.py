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
PHRASE_WORKSPACE = ContextVar('phrase_working_facts', default=None)


def phrase_working_set(function):
    """Share compact document facts for the duration of one complete source."""
    @wraps(function)
    def run(*args, **kwargs):
        if not CURRENT_BUILD.get():
            return function(*args, **kwargs)
        with working_database() as db:
            token = PHRASE_WORKSPACE.set(db)
            try:
                return function(*args, **kwargs)
            finally:
                PHRASE_WORKSPACE.reset(token)
    return run


def support_rows(docs, positions):
    """Read compact facts in bounded batches, preserving evidence order."""
    db = PHRASE_WORKSPACE.get()
    if db is None:
        for index, spans in positions.items():
            doc = docs[index]
            yield index, spans, doc.sender, doc.ts, len(doc.norm)
        return
    from itertools import islice
    rows = iter(positions.items())
    while batch := list(islice(rows, 256)):
        if CURRENT_BUILD.get()[0].should_stop():
            raise InterruptedError()
        facts = {row[0]: row[1:] for row in db.execute(
            'SELECT doc,sender,ts,length FROM documents WHERE doc IN (' + ','.join('?' for _ in batch) + ')',
            [index for index, spans in batch])}
        for index, spans in batch:
            sender, ts, length = facts[index]
            yield index, spans, sender, ts, length


def document_rows(docs, positions):
    """Read original bodies and source positions without per-hit artifact decoding."""
    db = PHRASE_WORKSPACE.get()
    if db is None:
        for index, spans in positions.items():
            doc = docs[index]
            yield index, spans, doc.norm, doc.source_index
        return
    from itertools import islice
    rows = iter(positions.items())
    while batch := list(islice(rows, 256)):
        if CURRENT_BUILD.get()[0].should_stop():
            raise InterruptedError()
        facts = {index: (body, source) for index, body, source in db.execute(
            'SELECT doc,body,source FROM documents WHERE doc IN (' + ','.join('?' for _ in batch) + ')',
            [index for index, _spans in batch])}
        for index, spans in batch:
            body, source = facts[index]
            yield index, spans, body, source


def source_documents(docs):
    """Keep every source-bearing document using the already populated facts."""
    db = PHRASE_WORKSPACE.get()
    if db is not None:
        from ..datasets.source_documents import seal_documents
        store, signature = CURRENT_BUILD.get()
        return seal_documents(db, store, signature)
    from ..datasets.frozen import freeze_pairs
    return freeze_pairs((index, dict(message=doc.source_index, body=doc.norm,
                                   sender=doc.sender, ts=doc.ts))
                        for index, doc in enumerate(docs) if doc.source_index is not None)


def support_summary(docs, text, positions):
    senders, occurrences, count = set(), 0, 0
    first = last = None
    for _index, spans, sender, ts, _length in support_rows(docs, positions):
        senders.add(sender)
        occurrences += len(spans)
        count += 1
        first = ts if first is None else min(first, ts)
        last = ts if last is None else max(last, ts)
    return dict(text=text, n=count, senders=len(senders), occurrences=occurrences,
                first_ts=first, last_ts=last)


def time_bounds(stamps):
    if isinstance(stamps, WorkingSupportColumn):
        return stamps.bounds
    return min(stamps), max(stamps)


class WorkingSupportColumn(Sequence):
    """Sequential statistics, read only if a candidate needs full scoring.

    Most collected candidates are absorbed. Keep their timestamps/coverage in
    the working tables rather than eagerly freezing millions of unused rows.
    These views never leave the source; published evidence is sealed separately.
    """
    def __init__(self, positions, *, coverage=False, bounds=None):
        self.positions, self.coverage, self.bounds = positions, coverage, bounds

    def __len__(self):
        return len(self.positions)

    def _query(self, suffix='', args=()):
        columns = 'd.length,h.spans' if self.coverage else 'd.ts'
        return self.positions.db.execute(
            'SELECT ' + columns + ' FROM hits h JOIN documents d ON d.doc=h.doc '
            'WHERE h.candidate=? ORDER BY h.doc' + suffix, (self.positions.candidate, *args))

    def _value(self, row):
        if not self.coverage:
            return row[0]
        length, payload = row
        return (len(self.positions.text)/length,
                any(end == length for _start, end in pickle.loads(payload)))

    def __iter__(self):
        for index, row in enumerate(self._query()):
            if index % 4096 == 0 and CURRENT_BUILD.get()[0].should_stop():
                raise InterruptedError()
            yield self._value(row)

    def __getitem__(self, index):
        if isinstance(index, slice):
            return tuple(self[n] for n in range(*index.indices(len(self))))
        if index < 0:
            index += len(self)
        if not 0 <= index < len(self):
            raise IndexError(index)
        return self._value(self._query(' LIMIT 1 OFFSET ?', (index,)).fetchone())


class WorkingPositions(Mapping):
    """Immutable candidate view, valid only inside the source's working set.

    Final source evidence is explicitly sealed by freeze_positions before the
    working database closes; intermediate support need not be recompressed.
    """
    def __init__(self, db, candidate, text=''):
        self.db, self.candidate, self.text = db, candidate, text
        self.length = db.execute('SELECT count(*) FROM hits WHERE candidate=?', (candidate,)).fetchone()[0]

    def __len__(self):
        return self.length

    def __iter__(self):
        return (row[0] for row in self.db.execute('SELECT doc FROM hits WHERE candidate=? ORDER BY doc', (self.candidate,)))

    def __getitem__(self, index):
        row = self.db.execute('SELECT spans FROM hits WHERE candidate=? AND doc=?', (self.candidate, index)).fetchone()
        if row is None:
            raise KeyError(index)
        return tuple(pickle.loads(row[0]))

    def items(self):
        return ((index, tuple(pickle.loads(payload))) for index, payload in self.db.execute(
            'SELECT doc,spans FROM hits WHERE candidate=? ORDER BY doc', (self.candidate,)))


@contextmanager
def collection_database():
    db = PHRASE_WORKSPACE.get()
    if db is not None:
        yield db
    else:
        with working_database() as db:
            yield db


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
    if store.should_stop():
        raise InterruptedError()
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


@contextmanager
def weighted_tokens(tokenized):
    """Count identical token sequences once; weights retain message frequency."""
    from ..progress import report
    report('长梗：聚合相同分词序列，保留全部消息权重')
    if not CURRENT_BUILD.get():
        yield lambda: ((tokens, 1) for tokens, _doc in tokenized)
        return
    store, _signature = CURRENT_BUILD.get()
    with working_database() as db:
        db.execute('CREATE TABLE token_sequences(tokens BLOB PRIMARY KEY,weight INTEGER NOT NULL) WITHOUT ROWID')
        # The candidate loop never uses documents. Avoid decoding their column
        # through a second cursor when a token-only view is available.
        tokens = getattr(tokenized, 'tokens', None)
        source = tokens if tokens is not None else (row[0] for row in tokenized)
        batch = []
        for index, row in enumerate(source):
            if index % 100000 == 0:
                report(f'长梗：分词序列聚合，已处理 {index:,} 条')
            batch.append((pickle.dumps(tuple(row), protocol=5),))
            if len(batch) >= 4096:
                db.executemany('INSERT INTO token_sequences VALUES(?,1) ON CONFLICT(tokens) DO UPDATE SET weight=weight+1', batch)
                batch.clear()
                db.commit()
                store.check_space()
                if store.should_stop():
                    raise InterruptedError()
        db.executemany('INSERT INTO token_sequences VALUES(?,1) ON CONFLICT(tokens) DO UPDATE SET weight=weight+1', batch)
        db.commit()
        def rows():
            for index, (payload, weight) in enumerate(db.execute('SELECT tokens,weight FROM token_sequences')):
                if index % 4096 == 0 and store.should_stop():
                    raise InterruptedError()
                yield pickle.loads(payload), weight
        yield rows


def collect(docs, candidates, *, blocked_spans=None):
    """Scan once to disk; materialize one candidate's support at a time."""
    store, signature = CURRENT_BUILD.get()
    from ..progress import report
    total_label = f'/{len(docs):,}' if hasattr(docs, '__len__') else ''
    names = dict(zip(candidates, range(len(candidates))))
    matcher = PhraseMatcher(candidates)
    with collection_database() as db:
        db.execute('CREATE TABLE hits(candidate INTEGER,doc INTEGER,spans BLOB)')
        db.execute('CREATE TABLE documents(doc INTEGER PRIMARY KEY,sender TEXT,ts INTEGER,length INTEGER,body TEXT,source INTEGER)')
        batch = []
        for index, doc in enumerate(docs):
            if index % 100000 == 0:
                report(f'长梗：匹配候选原文，已处理 {index:,}{total_label} 条')
            if index % 4096 == 0:
                db.commit()
                store.check_space()
                if store.should_stop():
                    raise InterruptedError()
            db.execute('INSERT INTO documents VALUES(?,?,?,?,?,?)',
                (index,doc.sender,doc.ts,len(doc.norm),doc.norm,doc.source_index))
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
            from collections import Counter
            shared = PHRASE_WORKSPACE.get() is not None
            for ordinal, (text, number) in enumerate(names.items()):
                if ordinal % 128 == 0:
                    report(f'长梗：汇总候选证据 {ordinal:,}/{len(names):,}')
                    if store.should_stop():
                        raise InterruptedError()
                sender_counts, stamps, covers = Counter(), [], []
                occurrences = 0
                first = last = None
                def support():
                    nonlocal occurrences, first, last
                    # Join compact facts once instead of querying and decoding
                    # the original document separately for every candidate hit.
                    for index,payload,sender,ts,length in db.execute('''
                        SELECT h.doc,h.spans,d.sender,d.ts,d.length FROM hits h
                        JOIN documents d ON d.doc=h.doc WHERE h.candidate=? ORDER BY h.doc''',(number,)):
                        spans = pickle.loads(payload)
                        sender_counts[sender] += 1
                        first = ts if first is None else min(first, ts)
                        last = ts if last is None else max(last, ts)
                        if not shared:
                            stamps.append(ts)
                            covers.append((len(text)/length,any(end==length for _start,end in spans)))
                        occurrences += len(spans)
                        yield index,spans
                if shared:
                    positions = WorkingPositions(db, number, text)
                    # Populate statistics through the compact fact join once.
                    for _ in support():
                        pass
                    stamps = WorkingSupportColumn(positions, bounds=(first, last))
                    covers = WorkingSupportColumn(positions, coverage=True)
                else:
                    positions = store.positions(signature,support())
                yield text,freeze(dict(n=len(positions),occurrences=occurrences,
                    senders=set(sender_counts),sender_counts=sender_counts,ts=stamps,
                    docHits=len(positions),cover=covers,positions=positions))
        return dict(entries())


class Owners:
    """Mutable occurrence ownership with bounded SQLite pages instead of N dicts."""
    def __init__(self,db):
        self.db = db
        self.pending = 0
        db.execute('CREATE TABLE owners(doc INTEGER,start INTEGER,end INTEGER,owner TEXT)')
        db.execute('CREATE INDEX owner_doc ON owners(doc)')

    def rows(self, positions):
        from itertools import islice
        rows = iter(positions.items())
        while batch := list(islice(rows, 256)):
            owners = defaultdict(list)
            for index, start, end, owner in self.db.execute(
                'SELECT doc,start,end,owner FROM owners WHERE doc IN (' + ','.join('?' for _ in batch) + ')',
                [index for index, spans in batch]):
                owners[index].append((start, end, owner))
            if CURRENT_BUILD.get()[0].should_stop():
                raise InterruptedError()
            for index, spans in batch:
                yield index, spans, owners[index]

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
