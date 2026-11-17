"""Immutable indexed personal pairs without a compressed Python object per edge."""
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from ..artifacts import _artifact_db, _query_one, CURRENT_BUILD, ArtifactCorruption


class PairPeople(Mapping):
    def __init__(self, path):
        self.path = Path(path)
        stat = self.path.stat()
        self.revision = str(self.path.resolve()), stat.st_mtime_ns, stat.st_size
        with _artifact_db(self.path) as db:
            if db.execute('PRAGMA user_version').fetchone()[0] != 1:
                raise ArtifactCorruption('词对产物版本无效')
            self.length = db.execute('SELECT count(*) FROM people').fetchone()[0]

    def __len__(self): return self.length
    def __iter__(self): return (pid for pid, _rows in self.items())
    def __getitem__(self, pid):
        row = _query_one(self.revision, 'SELECT id,pairs FROM people WHERE person=?', (pid,))
        if row is None: raise KeyError(pid)
        return PairRows(self, row[0], row[1])

    def items(self):
        with _artifact_db(self.path) as db:
            for index, (person, pid, size) in enumerate(db.execute('SELECT id,person,pairs FROM people ORDER BY id')):
                if index % 256 == 0: _check_cancel()
                yield pid, PairRows(self, person, size)

    def summary(self, pid):
        row = _query_one(self.revision, '''SELECT a.label,b.label,p.best_n,p.pairs FROM people p
            LEFT JOIN words a ON a.id=p.best_a LEFT JOIN words b ON b.id=p.best_b WHERE p.person=?''', (pid,))
        return ((row[0], row[1]), row[2], row[3]) if row is not None and row[3] else None


def _check_cancel():
    build = CURRENT_BUILD.get()
    if build and build[0].should_stop(): raise InterruptedError()


@dataclass(frozen=True, slots=True, eq=False)
class PairRows(Mapping):
    table: PairPeople
    person: int
    length: int

    def __len__(self): return self.length
    def __iter__(self): return (pair for pair, _n in self.items())
    def __getitem__(self, pair):
        if not isinstance(pair, tuple) or len(pair) != 2: raise KeyError(pair)
        row = _query_one(self.table.revision, '''SELECT p.n FROM pairs p
            WHERE person=? AND a=(SELECT id FROM words WHERE label=?)
            AND b=(SELECT id FROM words WHERE label=?)''', (self.person, *pair))
        if row is None: raise KeyError(pair)
        return row[0]

    def items(self):
        with _artifact_db(self.table.path) as db:
            for index, (a,b,n) in enumerate(db.execute('''SELECT a.label,b.label,p.n FROM pairs p
                JOIN words a ON a.id=p.a JOIN words b ON b.id=p.b WHERE person=? ORDER BY seq''', (self.person,))):
                if index % 256 == 0: _check_cancel()
                yield (a,b),n


@dataclass(frozen=True, slots=True, eq=False)
class PairSummaries(Mapping):
    table: PairPeople
    def __len__(self): return len(self.table)
    def __iter__(self): return iter(self.table)
    def __getitem__(self, pid):
        # Missing and present-but-empty remain distinct Mapping cases.
        self.table[pid]
        return self.table.summary(pid)
    def get(self, pid, default=None):
        row = self.table.summary(pid)
        if row is not None: return row
        return default if pid not in self.table else None
