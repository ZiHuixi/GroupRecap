"""Typed scratch rows for one long-expression analysis."""
from collections import OrderedDict
from collections.abc import Sequence
import json
import pickle
import sqlite3

from ...infra.performance import timed

from ..artifacts import CURRENT_BUILD
from .meme_storage import PHRASE_WORKSPACE


class LongDocuments(Sequence):
    def __init__(self, db, length):
        self.db = db
        self.length = length

    def __len__(self):
        return self.length

    def __iter__(self):
        from .memes import _Doc
        store, _ = CURRENT_BUILD.get()
        rows = self.db.execute('''SELECT b.norm,d.sender,d.ts,d.source FROM stage_docs d
            CROSS JOIN stage_bodies b ON b.id=d.body ORDER BY d.doc''')
        for index, row in enumerate(rows):
            if index % 4096 == 0 and store.should_stop():
                raise InterruptedError()
            yield _Doc(*row)

    def __getitem__(self, key):
        from .memes import _Doc
        if isinstance(key, slice):
            return [self[index] for index in range(*key.indices(self.length))]
        if key < 0:
            key += self.length
        row = self.db.execute('''SELECT b.norm,d.sender,d.ts,d.source FROM stage_docs d
            CROSS JOIN stage_bodies b ON b.id=d.body WHERE d.doc=?''', (key,)).fetchone()
        if row is None:
            raise IndexError(key)
        return _Doc(*row)

    def bodies(self):
        return self.db.execute('SELECT id,norm FROM stage_bodies ORDER BY id')

    def weighted_bodies(self):
        return self.db.execute('SELECT id,norm,weight FROM stage_bodies ORDER BY id')

    def frequencies(self):
        return self.db.execute('SELECT norm,weight FROM stage_bodies ORDER BY id')

    def persona_senders(self, minimum):
        if not self.db.execute('SELECT 1 FROM stage_bodies WHERE length>=? LIMIT 1', (minimum,)).fetchone():
            return ()
        return self.db.execute('''SELECT b.norm,d.sender FROM stage_docs d
            CROSS JOIN stage_bodies b ON b.id=d.body WHERE b.length>=? GROUP BY b.id,d.sender''', (minimum,))

    def matching_bodies(self, selected):
        """Read metadata in document order for the matching normalized bodies."""
        from .memes import _Doc
        store, _ = CURRENT_BUILD.get()
        self.db.execute('CREATE TEMP TABLE stage_selected(id INTEGER PRIMARY KEY)')
        rows = None
        try:
            self.db.executemany('INSERT INTO stage_selected VALUES(?)', ((ident,) for ident in selected))
            rows = self.db.execute('''SELECT d.doc,b.id,b.norm,d.sender,d.ts,d.source FROM stage_docs d
                CROSS JOIN stage_selected s ON s.id=d.body
                CROSS JOIN stage_bodies b ON b.id=d.body ORDER BY d.doc''')
            for index, (ordinal, ident, *doc) in enumerate(rows):
                if index % 4096 == 0 and store.should_stop():
                    raise InterruptedError()
                yield ordinal, ident, _Doc(*doc)
        finally:
            if rows is not None:
                rows.close()
            self.db.execute('DROP TABLE stage_selected')


class LongTokens(Sequence):
    def __init__(self, docs):
        self.docs = docs

    def __len__(self):
        return len(self.docs)

    def __getitem__(self, key):
        if isinstance(key, slice):
            return [self[index] for index in range(*key.indices(len(self)))]
        if key < 0:
            key += len(self)
        row = self.docs.db.execute('''SELECT b.tokens FROM stage_docs d
            CROSS JOIN stage_bodies b ON b.id=d.body WHERE d.doc=?''', (key,)).fetchone()
        if row is None:
            raise IndexError(key)
        return pickle.loads(row[0])

    def __iter__(self):
        store, _ = CURRENT_BUILD.get()
        rows = self.docs.db.execute('''SELECT b.tokens FROM stage_docs d
            CROSS JOIN stage_bodies b ON b.id=d.body ORDER BY d.doc''')
        for index, (tokens,) in enumerate(rows):
            if index % 4096 == 0 and store.should_stop():
                raise InterruptedError()
            yield pickle.loads(tokens)

    def weighted(self):
        store, _ = CURRENT_BUILD.get()
        rows = self.docs.db.execute('SELECT tokens,weight FROM stage_bodies ORDER BY id')
        for index, (tokens, weight) in enumerate(rows):
            if index % 256 == 0 and store.should_stop():
                raise InterruptedError()
            # Distinct normalized strings may tokenize identically. Their
            # separate weights are additive in every candidate pass.
            yield pickle.loads(tokens), weight


def _create_tables(db):
    db.executescript('''CREATE TABLE stage_bodies(
        id INTEGER PRIMARY KEY,norm TEXT NOT NULL UNIQUE,length INTEGER NOT NULL,
        tokens BLOB NOT NULL,weight INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE stage_docs(doc INTEGER PRIMARY KEY,body INTEGER NOT NULL,sender TEXT,ts INTEGER,source INTEGER);''')


def stage_documents(_label, pairs):
    db = PHRASE_WORKSPACE.get()
    store, _ = CURRENT_BUILD.get()
    _create_tables(db)
    ids = OrderedDict()
    charge = 0
    weights = {}
    pending = []
    length = 0

    def flush():
        db.executemany('INSERT INTO stage_docs VALUES(?,?,?,?,?)', pending)
        db.executemany('UPDATE stage_bodies SET weight=weight+? WHERE id=?',
                       ((count, ident) for ident, count in weights.items()))
        pending.clear()
        weights.clear()
        db.commit()
        store.check_space()
        if store.should_stop():
            raise InterruptedError()

    for index, (doc, tokens) in enumerate(pairs):
        norm = doc.norm
        hit = ids.get(norm)
        if hit is not None:
            ident, _ = hit
            ids.move_to_end(norm)
        else:
            row = db.execute('SELECT id FROM stage_bodies WHERE norm=?', (norm,)).fetchone()
            ident = row[0] if row else db.execute(
                'INSERT INTO stage_bodies(norm,length,tokens) VALUES(?,?,?)',
                (norm, len(norm), pickle.dumps(tokens, protocol=5))).lastrowid
            size = 256 + 4 * len(norm)
            if size <= 16 * 1024**2:
                while charge + size > 16 * 1024**2:
                    _, (_, removed) = ids.popitem(last=False)
                    charge -= removed
                ids[norm] = ident, size
                charge += size
        weights[ident] = weights.get(ident, 0) + 1
        pending.append((index, ident, doc.sender, doc.ts, doc.source_index))
        length = index + 1
        if len(pending) >= 8192:
            flush()
    flush()
    docs = LongDocuments(db, length)
    return docs, LongTokens(docs)

@timed('long', 'stage1.native')
def stage_frozen_messages(messages, *, key_of, cut, options, clean_input=None):
    """Normalize each eligible frozen body, then attach its message positions."""
    from ...corpus.projections import PURE_TEXT_SQL, TIMESTAMP_SQL
    from ...ingest.models import SenderRef
    from .memes import MemeStage1, STAGE1_MIN_LEN, clean_text, normalize_text
    from .text_clean import strip_urls

    clean_fn = clean_input or strip_urls

    if options.min_len < STAGE1_MIN_LEN:
        raise ValueError(f'MemeStage1 requires min_len >= {STAGE1_MIN_LEN}')
    db = PHRASE_WORKSPACE.get()
    store, _ = CURRENT_BUILD.get()
    _create_tables(db)
    table = 'scoped_messages' if messages.scope_column == 'scope_id' else 'dataset_messages'
    eligibility = f' AND {PURE_TEXT_SQL}' if options.pure_text_only else ''
    db.execute('ATTACH DATABASE ? AS corpus_stage', (messages.path.resolve().as_uri() + '?mode=ro',))
    db.executescript('''CREATE TEMP TABLE stage_senders(id INTEGER PRIMARY KEY, person TEXT);
        CREATE TABLE stage_raw(doc INTEGER PRIMARY KEY,body INTEGER,person TEXT,ts INTEGER);
        CREATE TABLE stage_body_map(raw INTEGER PRIMARY KEY,body INTEGER);''')
    db.executemany('INSERT INTO stage_senders VALUES(?,?)', (
        (ident, key_of(SenderRef(**json.loads(value))))
        for ident, value in db.execute('SELECT sender_id,value FROM corpus_stage.senders')))
    db.set_progress_handler(lambda: int(store.should_stop()), 8192)
    try:
        db.execute(f'''INSERT INTO stage_raw
            SELECT d.ordinal,v.body_id,s.person,{TIMESTAMP_SQL} FROM corpus_stage.{table} d
            CROSS JOIN corpus_stage.message_versions v ON v.mvid=d.mvid
            CROSS JOIN corpus_stage.message_bodies b ON b.body_id=v.body_id
            CROSS JOIN corpus_stage.messages m ON m.mid=v.mid
            CROSS JOIN stage_senders s ON s.id=v.sender_id
            WHERE d.{messages.scope_column}=? AND b.original_text<>''{eligibility}
            ORDER BY d.ordinal''', (messages.scope_id,))
        db.commit()
        store.check_space()
        bodies = db.execute('''SELECT g.body,b.original_text,g.weight FROM (
                SELECT body,min(doc) AS first_doc,count(*) AS weight FROM stage_raw GROUP BY body
            ) g CROSS JOIN corpus_stage.message_bodies b ON b.body_id=g.body ORDER BY g.first_doc''')
        for index, (raw, original, weight) in enumerate(bodies):
            if index % 256 == 0 and store.should_stop():
                raise InterruptedError()
            normalized = normalize_text(clean_text(clean_fn(original)))
            size = len(normalized)
            if not options.min_len <= size <= options.doc_cap:
                continue
            row = db.execute('SELECT id FROM stage_bodies WHERE norm=?', (normalized,)).fetchone()
            if row is None:
                body = db.execute('INSERT INTO stage_bodies(norm,length,tokens,weight) VALUES(?,?,?,?)',
                    (normalized, size, pickle.dumps(tuple(cut(normalized)), protocol=5), weight)).lastrowid
            else:
                body = row[0]
                db.execute('UPDATE stage_bodies SET weight=weight+? WHERE id=?', (weight, body))
            db.execute('INSERT INTO stage_body_map VALUES(?,?)', (raw, body))
        length = db.execute('''INSERT INTO stage_docs
            SELECT row_number() OVER (ORDER BY r.doc)-1,b.body,r.person,r.ts,r.doc
            FROM stage_raw r CROSS JOIN stage_body_map b ON b.raw=r.body ORDER BY r.doc''').rowcount
        db.executescript('DROP TABLE stage_raw; DROP TABLE stage_body_map; DROP TABLE stage_senders;')
        db.execute('DETACH DATABASE corpus_stage')
        store.check_space()
    except sqlite3.OperationalError:
        if store.should_stop():
            raise InterruptedError() from None
        raise
    finally:
        db.set_progress_handler(None, 0)
    docs = LongDocuments(db, length)
    return MemeStage1(docs=docs, tokens=LongTokens(docs), messages=len(messages),
                      pure_text_only=options.pure_text_only, bounds=(options.min_len, options.doc_cap))
