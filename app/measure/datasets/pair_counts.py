"""Exact personal co-occurrence counts with a bounded disk working set."""
from collections import Counter,defaultdict
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
import sqlite3

from ..artifacts import CURRENT_BUILD
from ..toolkit.meme_storage import working_database
from .frozen import freeze, freeze_pairs


@dataclass(frozen=True, slots=True, eq=False)
class PersonalPairs(Mapping):
    """All exact pairs plus a sufficient statistic for the personal reading.

    The full mapping remains available. Summaries use the final displayed keys,
    including overwrite semantics when distinct source keys share a label.
    Nested disk mappings use the existing artifact persistent references.
    """
    rows: object
    summaries: object

    def __len__(self): return len(self.rows)
    def __iter__(self): return iter(self.rows)
    def __getitem__(self, key): return self.rows[key]
    def summary(self, key): return self.summaries.get(key)


def _summary(rows):
    if not rows:
        return None
    pair, count = min(rows.items(), key=lambda row: (-row[1], row[0]))
    return pair, count, len(rows)


@contextmanager
def personal_pair_counts():
    if CURRENT_BUILD.get():
        with working_database() as db:
            try:
                yield DiskCounts(db)
            except sqlite3.OperationalError as error:
                if CURRENT_BUILD.get()[0].should_stop():
                    raise InterruptedError() from error
                raise
    else:
        yield MemoryCounts()


class MemoryCounts:
    def __init__(self): self.values = defaultdict(Counter)
    def update(self,pid,pairs): self.values[pid].update(pairs)
    def freeze(self,label):
        rows = {pid:{tuple(map(label,pair)):n for pair,n in counts.items()}
                for pid,counts in self.values.items()}
        return PersonalPairs(freeze(rows), freeze({pid:_summary(counts) for pid,counts in rows.items()}))


class DiskCounts:
    def __init__(self,db):
        self.db,self.buffer,self.serial,self.people = db,{},0,{}
        store,_ = CURRENT_BUILD.get()
        db.set_progress_handler(lambda:1 if store.should_stop() else 0,1000)
        db.execute('CREATE TABLE counts(pid TEXT,a TEXT,b TEXT,n INTEGER,seq INTEGER,PRIMARY KEY(pid,a,b)) WITHOUT ROWID')
    def update(self,pid,pairs):
        self.people.setdefault(pid,len(self.people))
        for a,b in pairs:
            key = pid,a,b
            if key in self.buffer:
                n,seq = self.buffer[key]
                self.buffer[key] = n+1,seq
            else:
                self.buffer[key] = 1,self.serial
            self.serial += 1
            if len(self.buffer)>=4096: self.flush()
    def flush(self):
        self.db.executemany('''INSERT INTO counts VALUES(?,?,?,?,?) ON CONFLICT(pid,a,b)
            DO UPDATE SET n=counts.n+excluded.n''',
            ((pid,a,b,n,seq) for (pid,a,b),(n,seq) in self.buffer.items()))
        self.db.commit()
        self.buffer.clear()
        store,_ = CURRENT_BUILD.get()
        store.check_space()
        if store.should_stop(): raise InterruptedError()
    def freeze(self,label):
        self.flush()
        # Resolve each distinct token once. Per-edge label point reads used to
        # churn the bounded artifact cache for vocabularies larger than its LRU.
        self.db.execute('CREATE TABLE labels(word TEXT PRIMARY KEY,label TEXT NOT NULL) WITHOUT ROWID')
        cursor = self.db.execute('SELECT a FROM counts UNION SELECT b FROM counts')
        store,_ = CURRENT_BUILD.get()
        while batch := cursor.fetchmany(256):
            self.db.executemany('INSERT INTO labels VALUES(?,?)',((word,label(word)) for word, in batch))
            if store.should_stop(): raise InterruptedError()
            store.check_space()
        self.db.execute('CREATE INDEX label_values ON labels(label)')
        collisions = self.db.execute('SELECT 1 FROM labels GROUP BY label HAVING count(*)>1 LIMIT 1').fetchone()
        if collisions:
            # Match dict assignment exactly: retain first key order but the last
            # source pair's value, rather than summing unrelated canonical keys.
            self.db.execute('CREATE TABLE displayed(pid TEXT,a TEXT,b TEXT,n INTEGER,seq INTEGER,PRIMARY KEY(pid,a,b)) WITHOUT ROWID')
            self.db.execute('''INSERT INTO displayed SELECT c.pid,l.label,r.label,c.n,c.seq
                FROM counts c JOIN labels l ON l.word=c.a JOIN labels r ON r.word=c.b
                WHERE 1 ORDER BY c.seq ON CONFLICT(pid,a,b) DO UPDATE SET n=excluded.n''')
            self.db.execute('CREATE INDEX displayed_order ON displayed(pid,seq)')
            query = 'SELECT a,b,n FROM displayed WHERE pid=? ORDER BY seq'
        else:
            self.db.execute('CREATE INDEX count_order ON counts(pid,seq)')
            query = '''SELECT l.label,r.label,c.n FROM counts c
                JOIN labels l ON l.word=c.a JOIN labels r ON r.word=c.b
                WHERE c.pid=? ORDER BY c.seq'''
        self.db.execute('CREATE TABLE summaries(pid TEXT PRIMARY KEY,a TEXT,b TEXT,n INTEGER,pairs INTEGER) WITHOUT ROWID')

        def people():
            for pid in self.people:
                best, size = None, 0
                def pairs():
                    nonlocal best, size
                    for a,b,n in self.db.execute(query,(pid,)):
                        pair = a,b
                        size += 1
                        if best is None or (-n,pair)<(-best[1],best[0]):
                            best = pair,n
                        yield pair,n
                rows = freeze_pairs(pairs())
                self.db.execute('INSERT INTO summaries VALUES(?,?,?,?,?)',
                    (pid,*best[0],best[1],size) if best is not None else (pid,None,None,0,0))
                yield pid,rows

        rows = freeze_pairs(people())
        summaries = freeze_pairs((pid,((a,b),n,size) if size else None)
            for pid,a,b,n,size in self.db.execute('SELECT pid,a,b,n,pairs FROM summaries'))
        return PersonalPairs(rows,summaries)
