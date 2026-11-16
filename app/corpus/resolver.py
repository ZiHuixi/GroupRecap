"""NativeParser mappings backed by indexed corpus queries rather than Python IDs."""
import json
from collections.abc import Mapping


class Lookup(Mapping):
    def __init__(self, corpus, mode):
        self.corpus, self.mode = corpus, mode

    def __getitem__(self, key):
        db = self.corpus.db
        if self.mode == 'ids':
            row = db.execute('SELECT native_sender FROM messages WHERE id=?', (str(key),)).fetchone()
            if row is None:
                raise KeyError(key)
            return json.loads(row[0])
        column = 'seq' if self.mode == 'seqs' else 'client_seq'
        if self.mode == 'seqs':
            try:
                key = int(key)
            except (ValueError,TypeError):
                raise KeyError(key) from None
            if not 0 < key < 2**63:
                raise KeyError(key)
        rows = db.execute(f'SELECT id FROM messages WHERE {column}=? LIMIT 2', (key,)).fetchall()
        if not rows:
            raise KeyError(key)
        return rows[0][0] if len(rows) == 1 else None

    def __iter__(self):
        raise TypeError('Native lookup supports point queries only')

    def __len__(self):
        return self.corpus.db.execute('SELECT COUNT(*) FROM messages').fetchone()[0]


def parser_for(corpus):
    from ..ingest.napcat import NativeParser
    parser = NativeParser(())
    parser.ids = Lookup(corpus, 'ids')
    parser.seqs = Lookup(corpus, 'seqs')
    parser.clients = Lookup(corpus, 'clients')
    # Names are bounded by members, not messages. Preserve latest observed name.
    for row in corpus.db.execute('SELECT native_sender FROM messages ORDER BY ts,seq,length(id),id'):
        raw = json.loads(row[0])
        name = raw.get('sendMemberName') or raw.get('sendNickName') or ''
        for key in ('senderUid','senderUin'):
            if raw.get(key) and name:
                parser.names[str(raw[key])] = name
    return parser
