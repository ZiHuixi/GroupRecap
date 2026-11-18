"""Exact weighted repeated word sets, retaining their first observation order."""
from collections import Counter
from contextlib import contextmanager
import pickle
import sqlite3

from ..artifacts import CURRENT_BUILD
from ..toolkit.meme_storage import working_database


@contextmanager
def weighted_personal_rows(rows, *, weighted=False):
    """Consume (person, canonical word tuple), yield (person, words, weight).

    Canonicalization and group-wide statistics belong to the caller's input
    generator, which is consumed once. Empty word sets still represent people.
    Repeated messages are weighted, never removed from their frequency counts.
    With weighted=True, inputs already include an exact count as a third field.
    """
    if not weighted:
        rows = ((pid, words, 1) for pid, words in rows)
    build = CURRENT_BUILD.get()
    if build is None:
        counts = Counter()
        for pid, words, weight in rows:
            counts[pid, tuple(words)] += weight
        yield ((pid,words,n) for (pid,words),n in counts.items())
        return
    store,_ = build
    with working_database() as db:
        db.set_progress_handler(lambda:1 if store.should_stop() else 0,1000)
        try:
            db.execute('''CREATE TABLE word_sets(person TEXT,words BLOB,n INTEGER,first INTEGER,
                PRIMARY KEY(person,words)) WITHOUT ROWID''')
            batch = []
            for index,(pid,words,weight) in enumerate(rows):
                if index % 256 == 0:
                    if store.should_stop(): raise InterruptedError()
                    store.check_space()
                batch.append((pid,pickle.dumps(tuple(words),protocol=5),weight,index))
                if len(batch)>=4096:
                    _write(db,batch)
            _write(db,batch)
            db.execute('CREATE INDEX word_set_order ON word_sets(first)')
            def grouped():
                for index,(pid,payload,n) in enumerate(db.execute('SELECT person,words,n FROM word_sets ORDER BY first')):
                    if index % 256 == 0 and store.should_stop(): raise InterruptedError()
                    yield pid,pickle.loads(payload),n
            yield grouped()
        except sqlite3.OperationalError as error:
            if store.should_stop(): raise InterruptedError() from error
            raise


def _write(db,batch):
    db.executemany('''INSERT INTO word_sets VALUES(?,?,?,?) ON CONFLICT(person,words)
        DO UPDATE SET n=word_sets.n+excluded.n''',batch)
    db.commit()
    batch.clear()
