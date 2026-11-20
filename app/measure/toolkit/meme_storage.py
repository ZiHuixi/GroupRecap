"""Disposable disk working sets for exact, untruncated phrase evidence."""
from collections import Counter, OrderedDict, defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from collections.abc import Mapping,Sequence
from functools import lru_cache, wraps
import pickle
import sqlite3
import uuid
from dataclasses import dataclass
from itertools import islice

import zstandard

from ...infra.performance import span
from ..artifacts import BodyPositions, CURRENT_BUILD, IndexedMapping
from ..datasets.frozen import freeze
from .matching import PhraseMatcher
from .meme_ownership import EMPTY_COVERAGE, OwnerCoverage

SHORT_WORKSPACE = ContextVar('short_mining_workspace',default=None)
PHRASE_WORKSPACE = ContextVar('phrase_working_facts', default=None)


def phrase_working_set(function):
    """Share compact document facts for the duration of one complete source."""
    @wraps(function)
    def run(*args, **kwargs):
        if not CURRENT_BUILD.get() or PHRASE_WORKSPACE.get() is not None:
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
    if isinstance(positions, WorkingPositions):
        for index, payload, sender, ts, length in positions.rows('h.spans,d.sender,d.ts,d.length'):
            yield index, decode_spans(payload), sender, ts, length
        return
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
    if isinstance(positions, WorkingPositions):
        for index, payload, body, source in positions.rows('h.spans,d.body,d.source'):
            yield index, decode_spans(payload), body, source
        return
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


def seal_long_positions(docs, collected):
    """Write exact source positions, encoding shared spans once per stored body."""
    from ..datasets.frozen import freeze_pairs

    db = PHRASE_WORKSPACE.get()
    if db is None:
        return {text: {source: tuple(spans) for _, spans, _, source in document_rows(docs, entry['positions'])
                       if source is not None} for text, entry in collected.items()}

    from ..datasets.source_documents import seal_database
    store, signature = CURRENT_BUILD.get()
    target = store.root / (store.key(signature, 'long-spans', uuid.uuid4().hex) + '.positions.sqlite3')
    compressor = zstandard.ZstdCompressor(level=3, write_checksum=True)

    def encode(spans):
        return compressor.compress(pickle.dumps(spans, protocol=5))

    cached = lru_cache(maxsize=4096)(encode)

    def encode_bounded(spans):
        return cached(spans) if len(spans) <= 16 else encode(spans)

    db.create_function('encode_long_spans', 1, lambda payload: encode_bounded(tuple(pickle.loads(payload))),
                       deterministic=True)
    namespaces = []
    try:
        with seal_database(db, store, target):
            db.execute('''CREATE TABLE sealed.positions(namespace INTEGER,position INTEGER CHECK(position>=0),
                value BLOB,PRIMARY KEY(namespace,position)) WITHOUT ROWID''')
            db.execute('CREATE TABLE sealed.namespaces(namespace INTEGER PRIMARY KEY,length INTEGER)')
            grouped = any(isinstance(entry['positions'], WorkingPositions) for entry in collected.values())
            if grouped:
                db.executescript("""CREATE TABLE sealed.evidence_docs(position INTEGER PRIMARY KEY,body INTEGER);
                    CREATE TABLE sealed.body_hits(namespace INTEGER,body INTEGER,value BLOB,
                        PRIMARY KEY(namespace,body)) WITHOUT ROWID;""")
                db.execute("""INSERT INTO sealed.evidence_docs
                    SELECT source,body_id FROM documents WHERE source IS NOT NULL AND body_id IS NOT NULL
                    ORDER BY source""")
                db.execute("""CREATE TEMP TABLE evidence_counts AS
                    SELECT body,count(*) AS n FROM sealed.evidence_docs GROUP BY body""")
            for namespace, (text, entry) in enumerate(collected.items(), 1):
                positions = entry['positions']
                if isinstance(positions, WorkingPositions):
                    db.execute("""INSERT INTO sealed.body_hits
                        SELECT ?,body,encode_long_spans(spans) FROM hits WHERE candidate=?""",
                        (namespace, positions.candidate))
                    count = db.execute("""SELECT coalesce(sum(c.n),0) FROM evidence_counts c
                        CROSS JOIN sealed.body_hits h ON h.body=c.body AND h.namespace=?""",
                        (namespace,)).fetchone()[0]
                    mapping = BodyPositions
                else:
                    count = db.executemany('INSERT INTO sealed.positions VALUES(?,?,?)',
                        ((namespace, source, encode_bounded(tuple(spans)))
                         for _, spans, _, source in document_rows(docs, positions) if source is not None)).rowcount
                    mapping = IndexedMapping
                db.execute('INSERT INTO sealed.namespaces VALUES(?,?)', (namespace, count))
                namespaces.append((text, namespace, count, mapping))
    finally:
        db.create_function('encode_long_spans', 1, None)
        cached.cache_clear()
    stat = target.stat()
    revision = str(target.resolve()), stat.st_mtime_ns, stat.st_size
    return freeze_pairs((text, mapping(target, namespace, _known=((*revision, namespace), count)))
                        for text, namespace, count, mapping in namespaces)


class _BoundedEvidenceCache:
    def __init__(self, limit):
        self.limit = limit
        self.used = 0
        self.rows = OrderedDict()

    def get(self, key):
        row = self.rows.get(key)
        if row is not None:
            self.rows.move_to_end(key)
            return row[0]
        return None

    def remove(self, key):
        row = self.rows.pop(key, None)
        if row is not None:
            self.used -= row[1]

    def put(self, key, value, charge):
        if charge > self.limit:
            return
        self.remove(key)
        while self.used + charge > self.limit:
            _, (_, removed) = self.rows.popitem(last=False)
            self.used -= removed
        self.rows[key] = value, charge
        self.used += charge


@dataclass(frozen=True, slots=True)
class _EvidenceFact:
    senders: tuple
    count: int
    first: int
    last: int


class EvidenceSummary:
    """The only fields an absorbed expression publishes; no span lists."""
    __slots__ = ('senders', 'count', 'occurrences', 'first', 'last')

    def __init__(self):
        self.senders = set()
        self.count = self.occurrences = 0
        self.first = self.last = None

    def add(self, fact, occurrences):
        self.senders.update(fact.senders)
        self.count += fact.count
        self.occurrences += fact.count * occurrences
        if self.first is None or fact.first < self.first:
            self.first = fact.first
        if self.last is None or fact.last > self.last:
            self.last = fact.last

    def as_dict(self, text):
        return dict(text=text, n=self.count, senders=len(self.senders), occurrences=self.occurrences,
                    first_ts=self.first, last_ts=self.last)


class EvidenceFacts:
    """Immutable support metadata, read only for matched rows in bounded batches."""
    def __init__(self, docs, *, body_db=None):
        self.docs = docs
        self.db = body_db if body_db is not None else PHRASE_WORKSPACE.get()
        self.by_body = body_db is not None
        self.cache = _BoundedEvidenceCache(8 * 1024**2)

    def rows(self, entries):
        entries = iter(entries)
        while batch := list(islice(entries, 256)):
            if self.db is None:
                for index, value in batch:
                    doc = self.docs[index]
                    yield value, _EvidenceFact((doc.sender,), 1, doc.ts, doc.ts)
                continue
            if CURRENT_BUILD.get()[0].should_stop():
                raise InterruptedError()
            facts = {}
            missing = {}
            for index, _ in batch:
                cached = self.cache.get(index)
                if cached is None:
                    missing[index] = None
                else:
                    facts[index] = cached
            if missing:
                marks = ','.join('?' for _ in missing)
                if self.by_body:
                    from itertools import groupby
                    source = self.db.execute(f'''SELECT body,sender,weight,first_ts,last_ts
                        FROM body_senders WHERE body IN ({marks}) ORDER BY body''', tuple(missing))
                    for index, group in groupby(checked(source), lambda row: row[0]):
                        senders, total = [], 0
                        first = last = None
                        for _, sender, count, low, high in group:
                            senders.append(sender)
                            total += count
                            first = low if first is None else min(first, low)
                            last = high if last is None else max(last, high)
                        facts[index] = _EvidenceFact(tuple(senders), total, first, last)
                else:
                    for index, sender, ts in checked(self.db.execute(f'''SELECT doc,sender,ts
                            FROM documents WHERE doc IN ({marks})''', tuple(missing))):
                        facts[index] = _EvidenceFact((sender,), 1, ts, ts)
                for index in missing:
                    fact = facts[index]
                    charge = 256 + sum(64 + (4 * len(sender) if isinstance(sender, str) else 0)
                                       for sender in fact.senders)
                    self.cache.put(index, fact, charge)
            for index, value in batch:
                yield value, facts[index]

    def summarize(self, text, occurrence_counts):
        summary = EvidenceSummary()
        for count, fact in self.rows(occurrence_counts):
            summary.add(fact, count)
        return summary.as_dict(text)


class WorkingSupportColumn(Sequence):
    """Sequential statistics, read only if a candidate needs full scoring.

    Most collected candidates are absorbed. Keep their timestamps/coverage in
    the working tables rather than eagerly freezing millions of unused rows.
    These views never leave the source; published evidence is sealed separately.
    """
    def __init__(self, positions, *, coverage=False):
        self.positions, self.coverage = positions, coverage

    def __len__(self):
        return len(self.positions)

    def _query(self, suffix='', args=()):
        columns = 'd.length,h.spans' if self.coverage else 'd.ts'
        return self.positions.query(columns, suffix, args)

    def _value(self, row):
        if not self.coverage:
            return row[0]
        length, payload = row
        return (len(self.positions.text)/length,
                any(end == length for _start, end in decode_spans(payload)))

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


def checked(rows):
    store, _signature = CURRENT_BUILD.get()
    for index, row in enumerate(rows):
        if index % 4096 == 0 and store.should_stop():
            raise InterruptedError()
        yield row


@lru_cache(maxsize=4096)
def decode_spans(payload):
    return tuple(pickle.loads(payload))


class WorkingPositions(Mapping):
    """Immutable candidate view, valid only inside the source's working set.

    Final source evidence is explicitly sealed by freeze_positions before the
    working database closes; intermediate support need not be recompressed.
    """
    def __init__(self, db, candidate, text, length, document_count):
        self.db, self.candidate, self.text = db, candidate, text
        self.length, self.document_count = length, document_count

    def query(self, columns, suffix='', args=()):
        # An ordinal scan avoids sorting millions of rows for prevalent hits.
        if self.length * 3 > self.document_count:
            source = 'documents d CROSS JOIN hits h ON h.body=d.body_id AND h.candidate=?'
        else:
            source = 'hits h CROSS JOIN documents d ON d.body_id=h.body WHERE h.candidate=?'
        return self.db.execute(f'SELECT {columns} FROM {source} ORDER BY d.doc' + suffix,
                               (self.candidate, *args))

    def rows(self, columns):
        return checked(self.query('d.doc,' + columns))

    def scoring_bodies(self):
        """Return span/weight facts in first-document order for stable slot ties."""
        rows = self.db.execute("""SELECT b.id,b.body,h.spans,b.weight FROM hits h
            CROSS JOIN bodies b ON b.id=h.body WHERE h.candidate=?
            ORDER BY (SELECT min(s.first_doc) FROM body_senders s WHERE s.body=b.id)""",
            (self.candidate,))
        return ((body, text, decode_spans(payload), weight)
                for body, text, payload, weight in checked(rows))

    def scoring_rows(self, *, by_body=False):
        # For unit coverage, timestamp order can be discarded. Use the covering
        # body index without making SQLite sort or reload document pages.
        if by_body:
            rows = self.db.execute("""SELECT d.ts,d.body_id FROM hits h
                CROSS JOIN documents d ON d.body_id=h.body WHERE h.candidate=?""",
                (self.candidate,))
        else:
            rows = self.query('d.ts,d.body_id')
        return checked(rows)

    def bodies(self):
        return ((body, decode_spans(payload), weight) for body, payload, weight in checked(self.db.execute(
            'SELECT h.body,h.spans,b.weight FROM hits h CROSS JOIN bodies b ON b.id=h.body'
            ' WHERE h.candidate=? ORDER BY h.body',
            (self.candidate,))))

    def __len__(self):
        return self.length

    def __iter__(self):
        return (row[0] for row in checked(self.query('d.doc')))

    def __getitem__(self, index):
        row = self.db.execute('SELECT spans FROM documents d JOIN hits h ON h.body=d.body_id '
                              'WHERE h.candidate=? AND d.doc=?', (self.candidate, index)).fetchone()
        if row is None:
            raise KeyError(index)
        return decode_spans(row[0])

    def items(self):
        return ((index, decode_spans(payload)) for index, payload in self.rows('h.spans'))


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
    def __init__(self, db):
        self.db = db


@contextmanager
def working_database():
    store, _signature = CURRENT_BUILD.get()
    if store.should_stop():
        raise InterruptedError()
    store.check_space()
    path = store.root / (uuid.uuid4().hex+'.mining.tmp')
    db = sqlite3.connect(path, uri=True)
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
    from .long_stage import LongTokens
    if isinstance(getattr(tokenized, 'tokens', None), LongTokens):
        yield tokenized.tokens.weighted
        return
    store, _signature = CURRENT_BUILD.get()
    with working_database() as db:
        db.execute('CREATE TABLE token_sequences(tokens BLOB PRIMARY KEY,weight INTEGER NOT NULL) WITHOUT ROWID')
        # The candidate loop never uses documents. Avoid decoding their column
        # through a second cursor when a token-only view is available.
        tokens = getattr(tokenized, 'tokens', None)
        source = tokens if tokens is not None else (row[0] for row in tokenized)
        counts = Counter()
        charge = 0

        def flush():
            db.executemany('''INSERT INTO token_sequences VALUES(?,?)
                ON CONFLICT(tokens) DO UPDATE SET weight=weight+excluded.weight''',
                ((pickle.dumps(tokens, protocol=5), weight) for tokens, weight in counts.items()))
            counts.clear()
            db.commit()
            store.check_space()

        for index, row in enumerate(source):
            if index % 4096 == 0 and store.should_stop():
                raise InterruptedError()
            if index % 100000 == 0:
                report(f'长梗：分词序列聚合，已处理 {index:,} 条')
            row = tuple(row)
            previous = counts.get(row)
            if previous is None:
                charge += 256 + sum(128 + 4 * len(token) for token in row)
                counts[row] = 1
                if charge >= 48 * 1024**2:
                    flush()
                    charge = 0
            else:
                counts[row] = previous + 1
        flush()
        def rows():
            for index, (payload, weight) in enumerate(db.execute('SELECT tokens,weight FROM token_sequences')):
                if index % 4096 == 0 and store.should_stop():
                    raise InterruptedError()
                yield pickle.loads(payload), weight
        yield rows


def collect(docs, candidates, *, defer_senders=False):
    """Reuse exact body matches without collapsing message ordinals."""
    from collections import Counter
    from ..progress import report
    store, signature = CURRENT_BUILD.get()
    names = dict(zip(candidates, range(len(candidates))))
    matcher = PhraseMatcher(candidates)
    shared = PHRASE_WORKSPACE.get() is not None
    with collection_database() as db:
        db.executescript('''
            CREATE TABLE bodies(id INTEGER PRIMARY KEY, body TEXT UNIQUE, weight INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE documents(doc INTEGER PRIMARY KEY,sender TEXT,ts INTEGER,length INTEGER,
                                   body TEXT,source INTEGER,body_id INTEGER);
            CREATE TABLE hits(candidate INTEGER,body INTEGER,spans BLOB,occurrences INTEGER,
                              PRIMARY KEY(candidate,body)) WITHOUT ROWID;
        ''')

        @lru_cache(maxsize=32768)
        def body_id(text, /):
            positions = defaultdict(list)
            for phrase, start, end in matcher.spans(text):
                positions[phrase].append((start, end))
            # Most bodies in a diverse corpus have no match. They still belong
            # in documents, but need no candidate index or support rows.
            if not positions:
                return None
            row = db.execute('SELECT id FROM bodies WHERE body=?', (text,)).fetchone()
            if row is not None:
                return row[0]
            body = db.execute('INSERT INTO bodies(body) VALUES(?)', (text,)).lastrowid
            db.executemany('INSERT INTO hits VALUES(?,?,?,?)',
                ((names[phrase], body, pickle.dumps(spans, protocol=5), len(spans))
                 for phrase, spans in positions.items()))
            return body

        with span('long', 'collect.match_bodies') as measurement:
            measurement['candidates'] = len(names)
            from .long_stage import LongDocuments
            if isinstance(docs, LongDocuments) and docs.db is db:
                db.execute('CREATE TEMP TABLE staged_hits(staged_body INTEGER PRIMARY KEY, body_id INTEGER)')
                for index, (ident, text) in enumerate(docs.bodies()):
                    if index % 256 == 0 and store.should_stop():
                        raise InterruptedError()
                    match = body_id(text)
                    if match is not None:
                        db.execute('INSERT INTO staged_hits VALUES(?,?)', (ident, match))
                db.set_progress_handler(lambda: int(store.should_stop()), 10000)
                try:
                    db.execute('''INSERT INTO documents
                        SELECT d.doc,d.sender,d.ts,b.length,b.norm,d.source,h.body_id
                        FROM stage_docs d CROSS JOIN stage_bodies b ON b.id=d.body
                        LEFT JOIN staged_hits h ON h.staged_body=b.id ORDER BY d.doc''')
                except sqlite3.OperationalError:
                    if store.should_stop():
                        raise InterruptedError() from None
                    raise
                finally:
                    db.set_progress_handler(None, 0)
                db.execute('DROP TABLE staged_hits')
                document_count = len(docs)
            else:
                pending = []
                document_count = 0
                total_label = f'/{len(docs):,}' if hasattr(docs, '__len__') else ''
                for index, doc in enumerate(docs):
                    if index % 100000 == 0:
                        report(f'长梗：匹配候选原文，已处理 {index:,}{total_label} 条')
                    pending.append((index, doc.sender, doc.ts, len(doc.norm), doc.norm, doc.source_index, body_id(doc.norm)))
                    if len(pending) >= 4096:
                        db.executemany('INSERT INTO documents VALUES(?,?,?,?,?,?,?)', pending)
                        pending.clear()
                        db.commit()
                        store.check_space()
                        if store.should_stop():
                            raise InterruptedError()
                    document_count += 1
                db.executemany('INSERT INTO documents VALUES(?,?,?,?,?,?,?)', pending)
            body_id.cache_clear()
            measurement.update(documents=document_count)
        report('长梗：汇总重复正文的成员与时间')
        with span('long', 'collect.index_support') as measurement:
            measurement['documents'] = document_count
            db.set_progress_handler(lambda: int(store.should_stop()), 10000)
            try:
                db.executescript('''
                    CREATE INDEX document_body ON documents(body_id,doc,ts) WHERE body_id IS NOT NULL;
                    UPDATE bodies SET weight=(SELECT count(*) FROM documents d WHERE d.body_id=bodies.id);
                    CREATE TABLE body_senders(body INTEGER,sender TEXT,weight INTEGER,first_doc INTEGER,
                                              first_ts INTEGER,last_ts INTEGER,PRIMARY KEY(body,sender)) WITHOUT ROWID;
                    INSERT INTO body_senders SELECT body_id,sender,count(*),min(doc),min(ts),max(ts)
                        FROM documents WHERE body_id IS NOT NULL GROUP BY body_id,sender;
                ''')
            except sqlite3.OperationalError:
                if store.should_stop():
                    raise InterruptedError() from None
                raise
            finally:
                db.set_progress_handler(None, 0)
            db.commit()
            store.check_space()

        entries = {}
        with span('long', 'collect.summarize_candidates') as measurement:
            measurement['candidates'] = len(names)
            for ordinal, (text, number) in enumerate(names.items()):
                if ordinal % 128 == 0:
                    report(f'长梗：汇总候选证据 {ordinal:,}/{len(names):,}')
                    if store.should_stop():
                        raise InterruptedError()
                support = working_support(db, number, text, document_count,
                                          defer_senders=shared and defer_senders)
                if not shared:
                    positions = support['positions']
                    support['ts'] = list(support['ts'])
                    support['cover'] = list(support['cover'])
                    support['positions'] = store.positions(signature, positions.items())
                entries[text] = freeze(support)
        return entries


def working_support(db, number, text, document_count, *, defer_senders=False):
    count, occurrences = db.execute('''SELECT coalesce(sum(b.weight),0), coalesce(sum(b.weight*h.occurrences),0)
        FROM hits h JOIN bodies b ON b.id=h.body WHERE h.candidate=?''', (number,)).fetchone()
    positions = WorkingPositions(db, number, text, count, document_count)
    support = dict(n=count, occurrences=occurrences, ts=WorkingSupportColumn(positions), docHits=count,
                   cover=WorkingSupportColumn(positions, coverage=True), positions=positions)
    if not defer_senders:
        support.update(working_sender_support(positions))
    return support


def working_sender_support(positions):
    """Exact per-sender support, needed only for an expression that will be scored."""
    sender_counts = dict(checked(positions.db.execute('''
        SELECT s.sender,sum(s.weight)
        FROM hits h CROSS JOIN body_senders s ON s.body=h.body WHERE h.candidate=?
        GROUP BY s.sender ORDER BY min(s.first_doc)''', (positions.candidate,))))
    return dict(senders=set(sender_counts), sender_counts=sender_counts)


class Owners:
    """Disk-backed ownership with a bounded cache of unchanged interval rows."""
    def __init__(self, db, *, cache_bytes=16 * 1024**2):
        self.db = db
        self.pending = 0
        self.cache = _BoundedEvidenceCache(cache_bytes)
        db.execute('CREATE TABLE owners(doc INTEGER,start INTEGER,end INTEGER,owner TEXT)')
        db.execute('CREATE INDEX owner_doc ON owners(doc)')

    def weighted_rows(self, positions):
        rows = iter(positions)
        while batch := list(islice(rows, 256)):
            if CURRENT_BUILD.get()[0].should_stop():
                raise InterruptedError()
            owners = {}
            missing = {}
            for index, _, _ in batch:
                cached = self.cache.get(index)
                if cached is None:
                    missing.setdefault(index, [])
                else:
                    owners[index] = cached
            if missing:
                marks = ','.join('?' for _ in missing)
                for index, start, end, owner in self.db.execute(
                    f'SELECT doc,start,end,owner FROM owners WHERE doc IN ({marks})', tuple(missing)
                ):
                    missing[index].append((start, end, owner))
                for index, intervals in missing.items():
                    owners[index] = coverage = OwnerCoverage(tuple(intervals)) if intervals else EMPTY_COVERAGE
                    charge = 256 + sum(288 + 4 * len(owner) for _, _, owner in intervals)
                    self.cache.put(index, coverage, charge)
            for index, spans, weight in batch:
                yield index, spans, weight, owners[index]

    def add(self,index,spans):
        self.cache.remove(index)
        self.db.executemany('INSERT INTO owners VALUES(?,?,?,?)',((index,*span) for span in spans))
        self.pending += 1
        if self.pending>=4096:
            self.db.commit()
            self.pending = 0
            store, _ = CURRENT_BUILD.get()
            store.check_space()
            if store.should_stop():
                raise InterruptedError()
