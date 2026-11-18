"""Expand exact body-level review scores into ordered per-message evidence."""
import shutil
import sqlite3
from contextlib import contextmanager
from uuid import uuid4

from .evidence import prune_match_groups

from .store import DISK_RESERVE_BYTES


# Keep this predicate aligned with toolkit.memes._is_pure_text. Face and @
# counts do not affect eligibility, and empty strings behave like SQL NULLs.
_PURE = '''NOT (COALESCE(v.image_count,0) OR COALESCE(v.sticker_count,0)
    OR COALESCE(v.forward_count,0) OR COALESCE(v.card_title,'')<>''
    OR COALESCE(v.has_video,0) OR COALESCE(v.has_audio,0)
    OR COALESCE(v.has_file,0) OR COALESCE(v.has_wallet,0))'''


@contextmanager
def _interruptible(db, should_stop):
    db.set_progress_handler(lambda: int(should_stop()), 8192)
    try:
        yield
    except sqlite3.OperationalError:
        if should_stop():
            raise InterruptedError('Review build cancelled') from None
        raise
    finally:
        db.set_progress_handler(None, 0)


class ReviewBatch:
    """Score each immutable body and eligibility pair once per retained scope."""

    def __init__(self, store, plans, count_scores, should_stop):
        self.store = store
        self.plans = plans
        self.count_scores = count_scores
        self.should_stop = should_stop or (lambda: False)
        self.writers = {plan['writer'].query_id: plan['writer'] for plan in plans.values()}
        self.build_id = uuid4().hex

    def run(self, score, notify):
        messages = self.store.messages
        if messages.scope_column == 'scope_id':
            table, column = 'scoped_messages', 'scope_id'
        else:
            table, column = 'dataset_messages', 'snapshot_id'
        self._check_space()
        with self.store.connect() as db:
            if not any(row[1] == 'corpus' for row in db.execute('PRAGMA database_list')):
                db.execute('ATTACH DATABASE ? AS corpus', (messages.path.resolve().as_uri()+'?mode=ro',))
            db.execute('''CREATE TEMP TABLE review_native_documents(
                position INTEGER PRIMARY KEY,mvid INTEGER NOT NULL,body INTEGER NOT NULL,pure INTEGER NOT NULL)''')
            db.execute('''CREATE TEMP TABLE review_native_groups(
                body INTEGER,pure INTEGER,group_id INTEGER,PRIMARY KEY(body,pure)) WITHOUT ROWID''')
            db.execute('''CREATE TEMP TABLE review_native_examples(
                query_id INTEGER,body INTEGER,position INTEGER,PRIMARY KEY(query_id,body)) WITHOUT ROWID''')
            try:
                with _interruptible(db, self.should_stop):
                    db.execute(f'''INSERT INTO review_native_documents
                        SELECT d.ordinal,d.mvid,v.body_id,{_PURE} FROM corpus.{table} d
                        CROSS JOIN corpus.message_versions v ON v.mvid=d.mvid
                        WHERE d.{column}=? AND v.body_id IS NOT NULL ORDER BY d.ordinal''',
                        (messages.scope_id,))
                    self._score_groups(db, score, notify)
                    self._check_space()
                    db.execute('''INSERT INTO review_group_messages
                        SELECT g.group_id,d.position,d.mvid FROM review_native_documents d
                        CROSS JOIN review_native_groups g ON g.body=d.body AND g.pure=d.pure
                        ORDER BY g.group_id,d.position''')
                    db.execute('''INSERT INTO review_examples
                        SELECT query_id,row_number() OVER(PARTITION BY query_id ORDER BY position)-1,position,body
                        FROM review_native_examples''')
                    for query, count in db.execute('SELECT query_id,count(*) FROM review_native_examples GROUP BY query_id'):
                        self.writers[query].distinct = count
            finally:
                db.execute('DROP TABLE review_native_examples')
                db.execute('DROP TABLE review_native_groups')
                db.execute('DROP TABLE review_native_documents')

    def _score_groups(self, db, score, notify):
        rows = db.execute('''SELECT g.body,g.pure,g.position,g.weight,b.original_text FROM (
            SELECT body,pure,min(position) AS position,count(*) AS weight
            FROM review_native_documents GROUP BY body,pure
        ) g CROSS JOIN corpus.message_bodies b ON b.body_id=g.body''')
        scanned = 0
        for index, (body, pure, position, weight, text) in enumerate(rows):
            if index % 256 == 0:
                notify(scanned)
                self._check_space()
            scanned += weight
            matches = score(text, bool(pure))
            if not matches:
                continue
            self.count_scores(self.plans, matches, weight)
            group = db.execute('INSERT INTO review_match_groups(build_id) VALUES(?)', (self.build_id,)).lastrowid
            db.execute('INSERT INTO review_native_groups VALUES(?,?,?)', (body, pure, group))
            scores, examples = [], []
            for query_key, count, _, _ in matches:
                query = self.plans[query_key]['writer'].query_id
                scores.append((group, query, count))
                if count:
                    examples.append((query, body, position))
            db.executemany('INSERT INTO review_group_scores VALUES(?,?,?)', scores)
            db.executemany('''INSERT INTO review_native_examples VALUES(?,?,?)
                ON CONFLICT(query_id,body) DO UPDATE SET position=min(position,excluded.position)''', examples)
        notify(scanned)

    def _check_space(self):
        if shutil.disk_usage(self.store.path.parent).free < DISK_RESERVE_BYTES:
            raise OSError('审核证据磁盘可用空间不足 256 MiB，请释放空间后重试')

    def prune(self):
        with self.store.connect() as db:
            prune_match_groups(db, self.build_id)
