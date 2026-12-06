"""NativeParser mappings backed by indexed corpus queries rather than Python IDs."""
import json
from collections.abc import Mapping

from .schema import NAME_KEYS, NATIVE_NAME, alias_field


def alias_name(db, key):
    """Find the latest named observation in either alias index."""
    matches = []
    for field in NAME_KEYS:
        row = db.execute(f"""SELECT ts,seq,length(id),id,{NATIVE_NAME} FROM messages
            WHERE {alias_field(field)}=? AND {NATIVE_NAME}<>''
            ORDER BY ts DESC,seq DESC,length(id) DESC,id DESC LIMIT 1""", (key,)).fetchone()
        if row is not None:
            matches.append(tuple(row))
    return max(matches)[-1] if matches else ''


class Lookup(Mapping):
    def __init__(self, corpus, mode, dependencies):
        self.corpus, self.mode, self.dependencies = corpus, mode, dependencies

    def __getitem__(self, key):
        db = self.corpus.db
        if self.mode == 'seqs':
            try:
                key = int(key)
            except (ValueError, TypeError):
                raise KeyError(key) from None
            if not 0 < key < 2**63:
                raise KeyError(key)
        else:
            key = str(key)
        if not key:
            raise KeyError(key)
        self.dependencies.add((self.mode, str(key)))
        if self.mode == 'ids':
            row = db.execute('SELECT native_sender FROM messages WHERE id=?', (key,)).fetchone()
            if row is None:
                raise KeyError(key)
            return json.loads(row[0])
        if self.mode == 'names':
            name = alias_name(db, key)
            if not name:
                raise KeyError(key)
            return name
        column = 'seq' if self.mode == 'seqs' else 'client_seq'
        rows = db.execute(f'SELECT id FROM messages WHERE {column}=? LIMIT 2', (key,)).fetchall()
        if not rows:
            raise KeyError(key)
        return rows[0][0] if len(rows) == 1 else None

    def __iter__(self):
        raise TypeError('Native lookup supports point queries only')

    def __len__(self):
        return self.corpus.db.execute('SELECT COUNT(*) FROM messages').fetchone()[0]


def parser_for(corpus, dependencies=None):
    dependencies = set() if dependencies is None else dependencies
    if corpus.meta.get('provider') == 'wechat':
        from ..wechat.projection import Parser
        return Parser(corpus, Lookup(corpus, 'ids', dependencies))
    from ..ingest.napcat import NativeParser
    parser = NativeParser(())
    for mode in ('ids', 'seqs', 'clients', 'names'):
        setattr(parser, mode, Lookup(corpus, mode, dependencies))
    return parser
