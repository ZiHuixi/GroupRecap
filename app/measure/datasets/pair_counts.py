"""Exact personal co-occurrence counts with a bounded disk working set."""
from collections import Counter,defaultdict
from contextlib import contextmanager

from ..artifacts import CURRENT_BUILD
from ..toolkit.meme_storage import working_database
from .frozen import freeze_pairs


@contextmanager
def personal_pair_counts():
    if CURRENT_BUILD.get():
        with working_database() as db:
            yield DiskCounts(db)
    else:
        yield MemoryCounts()


class MemoryCounts:
    def __init__(self): self.values = defaultdict(Counter)
    def update(self,pid,pairs): self.values[pid].update(pairs)
    def freeze(self,label):
        return {pid:{tuple(map(label,pair)):n for pair,n in counts.items()}
                for pid,counts in self.values.items()}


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
        self.db.execute('CREATE INDEX count_order ON counts(pid,seq)')
        return freeze_pairs((pid,freeze_pairs((tuple(map(label,(a,b))),n) for a,b,n in
            self.db.execute('SELECT a,b,n FROM counts WHERE pid=? ORDER BY seq',(pid,))))
            for pid in self.people)
