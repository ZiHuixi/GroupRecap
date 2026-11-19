"""Immutable native message observations with one text and glyph count per body."""
from collections.abc import Sequence
from pathlib import Path
import operator
import uuid

from ..artifacts import CURRENT_BUILD, _artifact_db, _query_one
from ..toolkit.emoji import clusters
from .source_documents import seal_database


class MessageFactRows(Sequence):
    _SELECT = """SELECT r.person,r.ts,b.length,b.text,r.images
        FROM messages r CROSS JOIN bodies b ON b.id=r.body"""

    def __init__(self, path):
        self.path = Path(path)
        stat = self.path.stat()
        self.revision = str(self.path.resolve()), stat.st_mtime_ns, stat.st_size
        with _artifact_db(self.path) as db:
            self.length = db.execute('SELECT n FROM info').fetchone()[0]

    def __len__(self):
        return self.length

    def _read(self, sql):
        build = CURRENT_BUILD.get()
        with _artifact_db(self.path) as db:
            rows = db.execute(sql)
            while batch := rows.fetchmany(2048):
                if build and build[0].should_stop():
                    raise InterruptedError()
                yield from batch

    def __iter__(self):
        return self._read(self._SELECT + ' ORDER BY r.ordinal')

    def __getitem__(self, index):
        if isinstance(index, slice):
            return tuple(self[i] for i in range(*index.indices(len(self))))
        index = operator.index(index)
        if index < 0:
            index += len(self)
        if not 0 <= index < len(self):
            raise IndexError(index)
        return _query_one(self.revision, self._SELECT + ' WHERE r.ordinal=?', (index,))

    def with_glyph_counts(self):
        return self._read(self._SELECT.replace('r.images', 'r.images,b.glyphs') + ' ORDER BY r.ordinal')


def seal_rows(db, store, signature, total):
    target = store.root / (store.key(signature, 'native-message-rows', uuid.uuid4().hex) + '.rows.sqlite3')
    db.create_function('count_glyphs', 1, lambda text: len(clusters(text)), deterministic=True)
    try:
        with seal_database(db, store, target):
            db.execute('CREATE TABLE sealed.info(n INTEGER NOT NULL)')
            db.execute('INSERT INTO sealed.info VALUES(?)', (total,))
            db.execute('''CREATE TABLE sealed.messages(ordinal INTEGER PRIMARY KEY,
                person TEXT,ts INTEGER NOT NULL,body INTEGER NOT NULL,images INTEGER NOT NULL)''')
            db.execute('''INSERT INTO sealed.messages
                SELECT ordinal,ord_person,ts,body_id,images FROM facts ORDER BY ordinal''')
            db.execute('''CREATE TABLE sealed.bodies(id INTEGER PRIMARY KEY,
                text TEXT NOT NULL,length INTEGER NOT NULL,glyphs INTEGER NOT NULL)''')
            db.execute('''INSERT INTO sealed.bodies
                SELECT id,original,n,count_glyphs(original) FROM observed_bodies ORDER BY id''')
    finally:
        db.create_function('count_glyphs', 1, None)
    return MessageFactRows(target)
