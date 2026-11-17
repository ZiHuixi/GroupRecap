"""Exact personal co-occurrence counts with a bounded disk working set."""
from collections import Counter,defaultdict
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
import sqlite3
from collections import OrderedDict
from itertools import combinations
import os
import uuid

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
    def update(self,pid,pairs): self.update_weighted(pid,pairs)
    def update_weighted(self,pid,pairs,weight=1):
        _validate_weight(weight)
        counts = self.values[pid]
        for pair in pairs: counts[pair] += weight
    def update_tokens(self,pid,tokens,weight=1):
        self.update_weighted(pid,combinations(tokens,2),weight)
    def freeze(self,label):
        rows = {pid:{tuple(map(label,pair)):n for pair,n in counts.items()}
                for pid,counts in self.values.items()}
        return PersonalPairs(freeze(rows), freeze({pid:_summary(counts) for pid,counts in rows.items()}))


def _validate_weight(weight):
    if type(weight) is not int or weight < 1:
        raise ValueError('词对权重必须是正整数')


class DiskCounts:
    def __init__(self,db):
        self.db,self.buffer,self.serial,self.people = db,{},0,{}
        self.word_cache = OrderedDict()
        store,_ = CURRENT_BUILD.get()
        db.set_progress_handler(lambda:1 if store.should_stop() else 0,1000)
        db.execute('CREATE TABLE words(id INTEGER PRIMARY KEY,word TEXT UNIQUE NOT NULL,label TEXT)')
        db.execute('CREATE TABLE counts(pid INTEGER,a INTEGER,b INTEGER,n INTEGER,seq INTEGER,PRIMARY KEY(pid,a,b)) WITHOUT ROWID')

    def word_id(self, word):
        if word in self.word_cache:
            self.word_cache.move_to_end(word)
            return self.word_cache[word]
        row = self.db.execute('SELECT id FROM words WHERE word=?',(word,)).fetchone()
        if row is None:
            value = self.db.execute('INSERT INTO words(word) VALUES(?)',(word,)).lastrowid
        else:
            value = row[0]
        self.word_cache[word] = value
        if len(self.word_cache)>16384: self.word_cache.popitem(last=False)
        return value

    def update(self,pid,pairs): self.update_weighted(pid,pairs)

    def update_weighted(self,pid,pairs,weight=1):
        _validate_weight(weight)
        person = self.people.setdefault(pid,len(self.people))
        self._update(person,((self.word_id(a),self.word_id(b)) for a,b in pairs),weight)

    def update_tokens(self,pid,tokens,weight=1):
        _validate_weight(weight)
        person = self.people.setdefault(pid,len(self.people))
        tokens = tuple(tokens)
        if len(tokens)<2: return
        words = [self.word_id(word) for word in tokens]
        self._update(person,combinations(words,2),weight)

    def _update(self,person,pairs,weight):
        for a,b in pairs:
            key = person,a,b
            if key in self.buffer:
                n,seq = self.buffer[key]
                self.buffer[key] = n+weight,seq
            else:
                self.buffer[key] = weight,self.serial
            self.serial += 1
            if len(self.buffer)>=4096: self.flush()

    def flush(self):
        self.db.executemany('''INSERT INTO counts VALUES(?,?,?,?,?) ON CONFLICT(pid,a,b)
            DO UPDATE SET n=counts.n+excluded.n''',
            ((pid,a,b,n,seq) for (pid,a,b),(n,seq) in self.buffer.items()))
        self.db.commit()
        self.buffer.clear()
        self.check()

    def check(self):
        store,_ = CURRENT_BUILD.get()
        if store.should_stop(): raise InterruptedError()
        store.check_space()

    def freeze(self,label):
        from .pair_storage import PairPeople,PairSummaries
        self.flush()
        cursor = self.db.execute('SELECT id,word FROM words ORDER BY id')
        while batch := cursor.fetchmany(256):
            self.db.executemany('UPDATE words SET label=? WHERE id=?',((label(word),wid) for wid,word in batch))
            self.check()
        self.db.execute('CREATE INDEX labels ON words(label)')
        collisions = self.db.execute('SELECT 1 FROM words GROUP BY label HAVING count(*)>1 LIMIT 1').fetchone()
        if collisions:
            self.db.execute('CREATE TABLE aliases AS SELECT w.id,g.display FROM words w JOIN (SELECT label,min(id) AS display FROM words GROUP BY label) g ON g.label=w.label')
            self.db.execute('CREATE UNIQUE INDEX alias_ids ON aliases(id)')
        store,_ = CURRENT_BUILD.get()
        target = store.root / (uuid.uuid4().hex+'.pairs.sqlite3')
        temporary = target.with_suffix('.tmp')
        db = sqlite3.connect(temporary)
        try:
            db.set_progress_handler(lambda:1 if store.should_stop() else 0,1000)
            db.executescript('''PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; PRAGMA cache_size=-16384;
                PRAGMA temp_store=FILE;
                CREATE TABLE words(id INTEGER PRIMARY KEY,label TEXT UNIQUE NOT NULL);
                CREATE TABLE people(id INTEGER PRIMARY KEY,person TEXT UNIQUE NOT NULL,
                    best_a INTEGER,best_b INTEGER,best_n INTEGER,pairs INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE pairs(person INTEGER,a INTEGER,b INTEGER,n INTEGER,seq INTEGER,
                    PRIMARY KEY(person,a,b)) WITHOUT ROWID;''')
            # Publish compact fixed-schema rows. File-backed working sets use
            # SQLite's native INSERT SELECT, avoiding millions of Python tuple
            # allocations and individual prepared-statement executions.
            self.db.commit()
            # The working DB may be in-memory in focused tests; backup a compact
            # SQL projection through bounded executemany batches in either case.
            def copy(sql,query,args=()):
                cursor = self.db.execute(query,args)
                while rows := cursor.fetchmany(4096):
                    db.executemany(sql,rows)
                    db.commit()
                    self.check()
            copy('INSERT INTO words VALUES(?,?)','SELECT min(id),label FROM words GROUP BY label')
            db.executemany('INSERT INTO people(id,person) VALUES(?,?)',((index,pid) for pid,index in self.people.items()))
            self._copy_pairs(db, bool(collisions), copy)
            db.execute('CREATE INDEX pair_order ON pairs(person,seq)')
            for pid,person in self.people.items():
                self.check()
                size = db.execute('SELECT count(*) FROM pairs WHERE person=?',(person,)).fetchone()[0]
                best = db.execute('''SELECT p.a,p.b,p.n FROM pairs p JOIN words a ON a.id=p.a
                    JOIN words b ON b.id=p.b WHERE person=? ORDER BY p.n DESC,a.label,b.label LIMIT 1''',(person,)).fetchone()
                db.execute('UPDATE people SET best_a=?,best_b=?,best_n=?,pairs=? WHERE id=?',
                    (*(best if best else (None,None,0)),size,person))
            db.execute('PRAGMA user_version=1')
            db.commit()
            self.check()
            db.close()
            os.replace(temporary,target)
            rows = PairPeople(target)
            return PersonalPairs(rows,PairSummaries(rows))
        finally:
            db.close()
            temporary.unlink(missing_ok=True)

    def _copy_pairs(self, target, collisions, copy):
        path = next(row[2] for row in self.db.execute('PRAGMA database_list') if row[1] == 'main')
        if not path:
            # Focused consumers can deliberately use an in-memory working DB.
            query = ('SELECT c.pid,a.display,b.display,c.n,c.seq FROM counts c '
                     'JOIN aliases a ON a.id=c.a JOIN aliases b ON b.id=c.b ORDER BY c.seq'
                     if collisions else 'SELECT pid,a,b,n,seq FROM counts')
            copy('''INSERT INTO pairs VALUES(?,?,?,?,?) ON CONFLICT(person,a,b)
                DO UPDATE SET n=excluded.n''', query)
            return
        store,_ = CURRENT_BUILD.get()
        self.check()
        target.execute('ATTACH DATABASE ? AS pair_work', (path,))
        try:
            if collisions:
                # Display-label collisions overwrite the count on later source
                # pairs while retaining the earliest pair's insertion position.
                target.execute('''INSERT INTO pairs SELECT c.pid,a.display,b.display,c.n,c.seq
                    FROM pair_work.counts c JOIN pair_work.aliases a ON a.id=c.a
                    JOIN pair_work.aliases b ON b.id=c.b WHERE 1 ORDER BY c.seq
                    ON CONFLICT(person,a,b) DO UPDATE SET n=excluded.n''')
            else:
                target.execute('INSERT INTO pairs SELECT pid,a,b,n,seq FROM pair_work.counts')
            target.commit()
            self.check()
        finally:
            target.rollback()
            # A pending cancel must not interrupt detaching the private source.
            target.set_progress_handler(None, 0)
            target.execute('DETACH DATABASE pair_work')
            target.set_progress_handler(lambda: 1 if store.should_stop() else 0, 1000)
