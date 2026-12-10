"""Exact lexical projections with one stored body and token row per body ID."""
from collections.abc import Sequence
from functools import lru_cache
import json
from pathlib import Path
import pickle
import sqlite3
import uuid

from ..artifacts import CURRENT_BUILD, _artifact_db, _query_one
from ..progress import DETAIL, StepEstimate, report
from .source_documents import seal_database


class LexicalRows(Sequence):
    """Source-ordered rows shared by the text and segmentation consumers."""

    def __init__(self, path, token_path=None):
        self.path = Path(path)
        self.token_path = Path(token_path) if token_path else None
        stat = self.path.stat()
        self.revision = str(self.path.resolve()), stat.st_mtime_ns, stat.st_size
        with _artifact_db(self.path) as db:
            self.length = db.execute('SELECT count FROM info').fetchone()[0]

    def __len__(self):
        return self.length

    def _attach_tokens(self, db):
        db.execute('ATTACH DATABASE ? AS token_data',
                   (self.token_path.resolve().as_uri() + '?mode=ro&immutable=1',))

    def _query(self, columns):
        names = ('b.text', 'd.person', 'd.link', 'd.ts', 'd.position', 't.filtered', 't.bounded', 'b.original')
        select = ','.join(names[column] for column in columns)
        joins = ' FROM documents d'
        if 0 in columns or 7 in columns:
            joins += ' CROSS JOIN bodies b ON b.id=d.body'
        if any(column in (5, 6) for column in columns):
            joins += ' CROSS JOIN token_data.tokens t ON t.body=d.body'
        return 'SELECT ' + select + joins

    def project(self, columns):
        token_indices = tuple(i for i, column in enumerate(columns) if column in (5, 6))
        link_indices = tuple(i for i, column in enumerate(columns) if column == 2)
        decode = lru_cache(maxsize=16384)(pickle.loads)
        build = CURRENT_BUILD.get()
        with _artifact_db(self.path) as db:
            if token_indices:
                self._attach_tokens(db)
            cursor = db.execute(self._query(columns) + ' ORDER BY d.doc')
            while batch := cursor.fetchmany(1024):
                if build and build[0].should_stop():
                    raise InterruptedError()
                if not (token_indices or link_indices):
                    yield from batch
                    continue
                for row in batch:
                    values = list(row)
                    for index in token_indices:
                        payload = values[index]
                        values[index] = decode(payload) if len(payload) <= 384 else pickle.loads(payload)
                    for index in link_indices:
                        values[index] = bool(values[index])
                    yield tuple(values)

    @property
    def columns(self):
        return tuple(range(7 if self.token_path else 5))

    def __iter__(self):
        return self.project(self.columns)

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[key] for key in range(*index.indices(self.length))]
        if index < 0:
            index += self.length
        if not 0 <= index < self.length:
            raise IndexError(index)
        query = self._query(self.columns) + ' WHERE d.doc=?'
        if self.token_path:
            with _artifact_db(self.path) as db:
                self._attach_tokens(db)
                row = db.execute(query, (index + 1,)).fetchone()
        else:
            row = _query_one(self.revision, query, (index + 1,))
        if row is None:
            raise IndexError(index)
        text, person, link, ts, position, *tokens = row
        return (text, person, bool(link), ts, position, *map(pickle.loads, tokens))

    def body_weights(self):
        """Yield exact cleaned strings and frequencies in first-message order."""
        with _artifact_db(self.path) as db:
            yield from db.execute('SELECT text,sum(n) FROM bodies GROUP BY text ORDER BY min(first_doc)')

    def token_weights(self, column):
        """Yield each body's chosen token row and exact message count."""
        if column not in ('filtered', 'bounded'):
            raise ValueError('Unknown token column')
        build = CURRENT_BUILD.get()
        with _artifact_db(self.path) as db:
            self._attach_tokens(db)
            rows = db.execute(f'''SELECT b.text,t.{column},b.n FROM bodies b
                CROSS JOIN token_data.tokens t ON t.body=b.id ORDER BY b.first_doc''')
            for index, (text, payload, count) in enumerate(rows):
                if index % 256 == 0 and build and build[0].should_stop():
                    raise InterruptedError()
                yield text, pickle.loads(payload), count

    def person_token_weights(self, *, include_text=False):
        """Yield weighted person/body groups in first-message order."""
        build = CURRENT_BUILD.get()
        with _artifact_db(self.path) as db:
            self._attach_tokens(db)
            if build:
                db.set_progress_handler(lambda: int(build[0].should_stop()), 8192)
            # First occurrence order preserves all downstream tie breaks.
            text_columns = (',b.text' if include_text == 'cleaned' else ',b.original,b.text') if include_text else ''
            text_join = ' CROSS JOIN bodies b ON b.id=g.body' if include_text else ''
            try:
                rows = db.execute(f"""SELECT g.person,t.filtered,g.n{text_columns} FROM (
                    SELECT d.person,d.body,count(*) AS n,min(d.doc) AS first_doc
                    FROM documents d GROUP BY d.person,d.body
                ) g CROSS JOIN token_data.tokens t ON t.body=g.body{text_join} ORDER BY g.first_doc""")
                decode = lru_cache(maxsize=16384)(pickle.loads)
                for person, payload, weight, *texts in rows:
                    tokens = decode(payload) if len(payload) <= 384 else pickle.loads(payload)
                    yield person, tokens, weight, *texts
            except sqlite3.OperationalError:
                if build and build[0].should_stop():
                    raise InterruptedError() from None
                raise

    def text_sample_rows(self, limit):
        """Emit only the first `limit` occurrences of each body in source order."""
        build = CURRENT_BUILD.get()
        with _artifact_db(self.path) as db:
            self._attach_tokens(db)
            if build:
                db.set_progress_handler(lambda: int(build[0].should_stop()), 8192)
            try:
                rows = db.execute("""SELECT b.text,t.filtered FROM bodies b
                    CROSS JOIN token_data.tokens t ON t.body=b.id
                    CROSS JOIN documents d ON d.doc IN (
                        SELECT doc FROM documents WHERE body=b.id ORDER BY doc LIMIT ?
                    ) ORDER BY d.doc""", (limit,))
                decode = lru_cache(maxsize=16384)(pickle.loads)
                for text, payload in rows:
                    yield text, decode(payload) if len(payload) <= 384 else pickle.loads(payload)
            except sqlite3.OperationalError:
                if build and build[0].should_stop():
                    raise InterruptedError() from None
                raise


def _target(store, signature, label):
    return store.root / (store.key(signature, label, uuid.uuid4().hex) + '.lexical.sqlite3')


def project_text(messages, key_of, *, clean=None):
    from ...corpus.projections import TIMESTAMP_SQL
    from ...ingest.models import SenderRef
    from ..toolkit.meme_storage import working_database
    from ..toolkit.text_clean import strip_urls

    store, signature = CURRENT_BUILD.get()
    table, column = ('scoped_messages', 'scope_id') if messages.scope_column == 'scope_id' else (
        'dataset_messages', 'snapshot_id')
    target = _target(store, signature, 'text')
    with working_database() as db:
        db.execute('ATTACH DATABASE ? AS corpus', (messages.path.resolve().as_uri() + '?mode=ro',))
        db.execute('CREATE TEMP TABLE lexical_senders(id INTEGER PRIMARY KEY,person TEXT)')
        db.executemany('INSERT INTO lexical_senders VALUES(?,?)', (
            (ident, key_of(SenderRef(**json.loads(value))))
            for ident, value in db.execute('SELECT sender_id,value FROM corpus.senders')
        ))
        db.create_function('clean_lexical', 1, clean or strip_urls, deterministic=True)
        with seal_database(db, store, target):
            db.execute('''CREATE TABLE sealed.documents(
                doc INTEGER PRIMARY KEY,body INTEGER,person TEXT,link INTEGER,ts INTEGER,position INTEGER)''')
            db.execute('''CREATE TABLE sealed.bodies(
                id INTEGER PRIMARY KEY,text TEXT,n INTEGER,first_doc INTEGER,links INTEGER,original TEXT)''')
            db.execute('CREATE TABLE sealed.info(count INTEGER NOT NULL)')
            count = db.execute(f'''INSERT INTO sealed.documents(body,person,link,ts,position)
                SELECT v.body_id,k.person,v.has_link,{TIMESTAMP_SQL},d.ordinal FROM corpus.{table} d
                CROSS JOIN corpus.message_versions v ON v.mvid=d.mvid
                CROSS JOIN corpus.message_bodies b ON b.body_id=v.body_id
                CROSS JOIN corpus.messages m ON m.mid=v.mid
                CROSS JOIN lexical_senders k ON k.id=v.sender_id
                WHERE d.{column}=? AND b.original_text<>'' ORDER BY d.ordinal''', (messages.scope_id,)).rowcount
            db.execute('''INSERT INTO sealed.bodies
                SELECT g.body,clean_lexical(b.original_text),g.n,g.first_doc,g.links,b.original_text
                FROM (SELECT body,count(*) AS n,min(doc) AS first_doc,sum(link) AS links FROM sealed.documents GROUP BY body) g
                CROSS JOIN corpus.message_bodies b ON b.body_id=g.body''')
            db.execute('CREATE INDEX sealed.documents_by_body ON documents(body,doc)')
            db.execute('INSERT INTO sealed.info VALUES(?)', (count,))
    return LexicalRows(target)


def project_tokens(rows, tokenize, *, transform=False):
    from ..toolkit.meme_storage import working_database

    store, signature = CURRENT_BUILD.get()
    target = _target(store, signature, 'tokens')
    with working_database() as db, _artifact_db(rows.path) as text_db:
        source = 'SELECT id,text FROM bodies ORDER BY id'
        if transform:
            rows._attach_tokens(text_db)
            source = '''SELECT b.id,b.text,t.filtered,t.bounded FROM bodies b
                CROSS JOIN token_data.tokens t ON t.body=b.id ORDER BY b.id'''
        estimate = StepEstimate() if DETAIL.get() else None
        total = text_db.execute('SELECT count(*) FROM bodies').fetchone()[0] if estimate else 0
        with seal_database(db, store, target):
            db.execute('CREATE TABLE sealed.tokens(body INTEGER PRIMARY KEY,filtered BLOB,bounded BLOB)')
            def values():
                for index, (ident, text, *payloads) in enumerate(text_db.execute(source)):
                    if index % 256 == 0:
                        if store.should_stop():
                            raise InterruptedError()
                        if estimate and (measurement := estimate.observe(index, total, '消息分词', '种文本')):
                            report('消息分词', measurement)
                    filtered, bounded = tokenize(text, *map(pickle.loads, payloads))
                    yield ident, pickle.dumps(filtered, protocol=5), pickle.dumps(bounded, protocol=5)
            db.executemany('INSERT INTO sealed.tokens VALUES(?,?,?)', values())
            if estimate:
                report('正在保存分词结果')
    return LexicalRows(rows.path, target)
