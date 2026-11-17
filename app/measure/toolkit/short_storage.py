"""Bounded metadata reads for short-expression evidence inside one source."""
from itertools import islice
import pickle

from ..artifacts import CURRENT_BUILD


class ShortDocuments:
    def __init__(self, workspace, texts, senders, links, stamps):
        self.workspace = workspace
        self.texts, self.senders, self.links, self.stamps = texts, senders, links, stamps
        if workspace:
            workspace.db.execute('''CREATE TABLE short_documents(
                doc INTEGER PRIMARY KEY,sender TEXT,linked INTEGER,body TEXT,ts INTEGER)''')

    def append(self, index, sender, linked, body, stamp):
        if self.workspace:
            self.workspace.db.execute('INSERT INTO short_documents VALUES(?,?,?,?,?)',
                (index, sender, bool(linked), body, stamp))
            self.workspace.wrote()

    def rows(self, indices, *, bodies=True):
        """Preserve caller order, including set order used for legacy examples."""
        if not self.workspace:
            for index in indices:
                yield index, self.senders[index], bool(self.links[index]), self.texts[index] if bodies else '', (
                    self.stamps[index] if self.stamps is not None else 0)
            return
        source = iter(indices)
        while batch := list(islice(source, 256)):
            if CURRENT_BUILD.get()[0].should_stop():
                raise InterruptedError()
            rows = {row[0]: row for row in self.workspace.db.execute(
                'SELECT doc,sender,linked,'+('body' if bodies else "''")+',ts FROM short_documents WHERE doc IN ('
                + ','.join('?' for _ in batch)+')', batch)}
            for index in batch:
                yield rows[index]

    def family_rows(self, frames, variants, indices):
        """Read all spellings for a bounded document batch in one query."""
        variants = tuple(variants)
        # Bound both SQL parameters and the decoded frame matrix. Families can
        # contain many spellings; batching must never drop any of them.
        batch_size = min(256, max(1, 32768 // max(1, len(variants))))
        source = iter(indices)
        while batch := list(islice(source, batch_size)):
            if self.workspace:
                found = {}
                for start in range(0, len(variants), 128):
                    if CURRENT_BUILD.get()[0].should_stop():
                        raise InterruptedError()
                    owners = variants[start:start+128]
                    for offset, (owner, index, value) in enumerate(self.workspace.db.execute(
                        'SELECT owner,key,value FROM nested WHERE space=? AND owner IN ('
                        + ','.join('?' for _ in owners)+') AND key IN ('
                        + ','.join('?' for _ in batch)+')', (frames.space, *owners, *batch))):
                        if offset % 256 == 0 and CURRENT_BUILD.get()[0].should_stop():
                            raise InterruptedError()
                        found.setdefault(index, {})[owner] = pickle.loads(value)
            else:
                found = {index: {text: frames[text][index] for text in variants
                                 if index in frames[text]} for index in batch}
            for row in self.rows(batch):
                yield row, found[row[0]]


class ShortPeople:
    """Distinct support senders on disk; no second all-candidate sender graph."""
    def __init__(self, workspace):
        self.workspace = workspace
        self.people = {} if workspace is None else None
        if workspace:
            workspace.db.execute('CREATE TABLE short_people(owner TEXT,sender TEXT,PRIMARY KEY(owner,sender)) WITHOUT ROWID')

    def add(self, owner, sender):
        if self.workspace:
            self.workspace.db.execute('INSERT OR IGNORE INTO short_people VALUES(?,?)', (owner,sender))
            self.workspace.wrote()
        else:
            self.people.setdefault(owner, set()).add(sender)

    def count(self, owner):
        if self.workspace:
            return self.workspace.db.execute('SELECT count(*) FROM short_people WHERE owner=?', (owner,)).fetchone()[0]
        return len(self.people.get(owner, ()))
