"""Bounded short-expression metadata and evidence storage."""
from functools import lru_cache
from collections import Counter, defaultdict
from io import BytesIO
from itertools import islice
from types import MappingProxyType

import zstandard

from ..artifacts import ArtifactPickler, CURRENT_BUILD, IndexedMapping
from ..datasets.frozen import freeze_pairs
from ..datasets.source_documents import SourceDocuments, document_target, seal_database
from ...infra.performance import span


class ShortDocuments:
    def __init__(self, workspace, texts, senders, links, stamps):
        self.workspace = workspace
        self.texts, self.senders, self.links, self.stamps = texts, senders, links, stamps
        self.pending = []
        self.pending_bytes = 0
        if workspace:
            workspace.db.execute('''CREATE TABLE short_documents(
                doc INTEGER PRIMARY KEY,sender TEXT,linked INTEGER,body TEXT,ts INTEGER,source INTEGER)''')

    def append(self, index, sender, linked, body, stamp, source=None):
        if self.workspace:
            self.pending.append((index, sender, bool(linked), body, stamp, index if source is None else source))
            self.pending_bytes += 256 + 4 * len(body)
            if len(self.pending) >= 4096 or self.pending_bytes >= 2 * 1024**2:
                self.flush()

    def flush(self):
        if not self.pending:
            return
        store, _ = CURRENT_BUILD.get()
        if store.should_stop():
            raise InterruptedError()
        self.workspace.db.executemany('INSERT INTO short_documents VALUES(?,?,?,?,?,?)', self.pending)
        self.pending.clear()
        self.pending_bytes = 0
        self.workspace.db.commit()
        store.check_space()

    def rows(self, indices, *, bodies=True):
        """Preserve caller order, including set order used for legacy examples."""
        self.flush()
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
        group_limit = max(1, 8192 // max(1, len(variants)))
        recent = {}
        source = iter(indices)
        while batch := list(islice(source, batch_size)):
            if self.workspace:
                lookup = dict(self.workspace.db.execute(
                    'SELECT doc,frame_group FROM short_frame_docs WHERE doc IN ('
                    + ','.join('?' for _ in batch)+')', batch))
                missing = tuple(group for group in dict.fromkeys(lookup.values()) if group not in recent)
                found = {group: {} for group in missing}
                if missing:
                    for start in range(0, len(variants), 128):
                        if CURRENT_BUILD.get()[0].should_stop():
                            raise InterruptedError()
                        owners = variants[start:start+128]
                        for owner, group, left, right, width in self.workspace.db.execute(
                            'SELECT owner,frame_group,left_token,right_token,width FROM short_family_frames '
                            'WHERE owner IN (' + ','.join('?' for _ in owners)+') AND frame_group IN ('
                            + ','.join('?' for _ in missing)+')',
                            (*map(frames.owner_ids.__getitem__, owners), *missing)):
                            found[group][frames.spellings[owner]] = (left, right, width)
                for row in self.rows(batch):
                    group = lookup[row[0]]
                    yield row, found.get(group) or recent[group]
                # Keep the decoded vocabulary bounded even with wide families.
                for group, rows in found.items():
                    recent[group] = rows
                    if len(recent) > group_limit:
                        recent.pop(next(iter(recent)))
                continue
            for row in self.rows(batch):
                index = row[0]
                yield row, {text: frames.memory[text][index] for text in variants
                            if index in frames.memory[text]}


class ShortFamilyFrames:
    """Store a frame template once for each group of identical token rows."""
    def __init__(self, workspace):
        self.workspace = workspace
        self.memory = defaultdict(dict) if workspace is None else None
        self.owner_ids, self.spellings = {}, []
        self.pending = []
        self.pending_frames = []
        self.pending_totals = []
        self.group = 0
        if workspace:
            workspace.db.execute('''CREATE TABLE short_family_frames(
                frame_group INTEGER,owner INTEGER,left_token TEXT,right_token TEXT,width INTEGER,
                PRIMARY KEY(frame_group,owner)) WITHOUT ROWID''')
            workspace.db.execute('CREATE INDEX short_frames_by_owner ON short_family_frames(owner,frame_group)')
            workspace.db.execute('CREATE TABLE short_frame_docs(doc INTEGER PRIMARY KEY,frame_group INTEGER)')
            workspace.db.execute('CREATE TABLE short_frame_totals(frame_group INTEGER PRIMARY KEY,n INTEGER,links INTEGER)')

    def project(self, owner, left, right, width):
        if self.workspace is None:
            return owner, (left, right, width)
        owner_id = self.owner_ids.get(owner)
        if owner_id is None:
            owner_id = len(self.spellings)
            self.spellings.append(owner)
            self.owner_ids[owner] = owner_id
        return owner_id, (left, right, width)

    def append_group(self, indices, frames, linked_count=0):
        if not frames:
            return
        if self.workspace is None:
            for owner, value in frames:
                self.memory[owner].update(dict.fromkeys(indices, value))
            return
        group = self.group
        self.group += 1
        self.pending_totals.append((group, len(indices), linked_count))
        self.pending_frames.extend((group, owner, *value) for owner, value in frames)
        pending = iter(indices)
        while batch := list(islice(pending, 4096)):
            self.pending.extend((index, group) for index in batch)
            if len(self.pending) + len(self.pending_frames) >= 4096:
                self.flush()

    def flush(self):
        if not (self.pending or self.pending_frames):
            return
        self.workspace.db.executemany('INSERT INTO short_frame_totals VALUES(?,?,?)', self.pending_totals)
        self.workspace.db.executemany('INSERT INTO short_family_frames VALUES(?,?,?,?,?)', self.pending_frames)
        self.workspace.db.executemany('INSERT INTO short_frame_docs VALUES(?,?)', self.pending)
        self.pending_totals.clear()
        self.pending_frames.clear()
        self.pending.clear()
        self.workspace.db.commit()
        store, _ = CURRENT_BUILD.get()
        store.check_space()
        if store.should_stop():
            raise InterruptedError()

    def finish(self):
        self.flush()
        if self.workspace:
            self.workspace.db.execute('CREATE INDEX short_docs_by_group ON short_frame_docs(frame_group,doc)')

    def indices(self, owner):
        if self.workspace is None:
            return self.memory[owner].keys()
        return (doc for (doc,) in self.workspace.db.execute(
            'SELECT d.doc FROM short_family_frames f CROSS JOIN short_frame_docs d '
            'ON d.frame_group=f.frame_group WHERE f.owner=? ORDER BY d.doc', (self.owner_ids[owner],)))


    def family_counts(self, variants, occurrences):
        """Weigh each admitted token group once, with the same spelling priority."""
        selected = {}
        for text in variants:
            rows = self.workspace.db.execute('''SELECT f.frame_group,f.left_token,f.right_token,
                       f.width,t.n,t.links FROM short_family_frames f
                CROSS JOIN short_frame_totals t ON t.frame_group=f.frame_group WHERE f.owner=?''',
                (self.owner_ids[text],))
            for index, (group, left, right, width, count, links) in enumerate(rows):
                if index % 4096 == 0 and CURRENT_BUILD.get()[0].should_stop():
                    raise InterruptedError()
                priority = (width, occurrences[text], text)
                previous = selected.get(group)
                if previous is None or priority > previous[0]:
                    selected[group] = (priority, (left, right), count, links)
                # Very diverse corpora stay within the original streaming bound.
                if len(selected) >= 65536:
                    return None
        counts = Counter()
        linked = total = 0
        for _, frame, count, links in selected.values():
            counts[frame] += count
            total += count
            linked += links
        return total, counts, linked


def match_record(row):
    text, start, end, left, right = row
    return dict(text=text, span=(start, end), left=left, right=right)


class ShortEvidence:
    """Encode match groups once, then copy only retained groups in SQLite."""
    def __init__(self, workspace):
        self.workspace = workspace
        self.memory = {} if workspace is None else None
        self.pending = []
        self.pending_bytes = 0
        if workspace:
            workspace.db.execute('''CREATE TABLE short_hits(
                owner TEXT,doc INTEGER,value BLOB,PRIMARY KEY(owner,doc)) WITHOUT ROWID''')
            root = CURRENT_BUILD.get()[0].root
            compressor = zstandard.ZstdCompressor(level=3, write_checksum=True)

            def encode(matches):
                buffer = BytesIO()
                ArtifactPickler(buffer, root).dump(tuple(MappingProxyType(match_record(row)) for row in matches))
                return compressor.compress(buffer.getvalue())

            self.encode = encode
            self.reuse = lru_cache(maxsize=4096)(encode)

    def add(self, owner, index, matches):
        if self.workspace is None:
            self.memory.setdefault(owner, {})[index] = [match_record(row) for row in matches]
            return
        # Reuse exact spellings, contexts and original offsets; cap both key
        # size and entry count so an unusual message cannot inflate the cache.
        if len(matches) <= 8 and sum(len(text) + len(left) + len(right)
                                      for text, _, _, left, right in matches) <= 256:
            value = self.reuse(tuple(matches))
        else:
            value = self.encode(matches)
        self.pending.append((owner, index, value))
        self.pending_bytes += 128 + 4 * len(owner) + len(value)
        if len(self.pending) >= 4096 or self.pending_bytes >= 2 * 1024**2:
            self.flush()

    def flush(self):
        if not self.pending:
            return
        store, _ = CURRENT_BUILD.get()
        if store.should_stop():
            raise InterruptedError()
        self.workspace.db.executemany('INSERT INTO short_hits VALUES(?,?,?)', self.pending)
        self.pending.clear()
        self.pending_bytes = 0
        self.workspace.db.commit()
        store.check_space()

    def seal(self, kept, documents, source_index):
        self.flush()
        documents.flush()
        if self.workspace is None:
            with span('short', 'seal_positions'):
                positions = {owner: {source_index(index): rows for index, rows in matches.items()}
                             for owner, matches in self.memory.items() if owner in kept}
            with span('short', 'seal_documents'):
                indices = {index for name in kept for index in self.memory.get(name, ())}
                source_docs = {source: dict(message=source, body=body, sender=sender, ts=stamp, link=bool(linked))
                               for index, sender, linked, body, stamp in documents.rows(indices)
                               for source in (source_index(index),)}
            return positions, source_docs

        self.reuse.cache_clear()
        db = self.workspace.db
        store, signature = CURRENT_BUILD.get()
        target = document_target(store, signature)
        db.execute('CREATE TEMP TABLE kept_owners(owner TEXT PRIMARY KEY) WITHOUT ROWID')
        db.executemany('INSERT INTO kept_owners VALUES(?)', ((name,) for name in sorted(kept)))
        namespaces = []
        with seal_database(db, store, target):
            with span('short', 'seal_positions'):
                db.execute('''CREATE TABLE sealed.positions(namespace INTEGER,position INTEGER CHECK(position>=0),
                    value BLOB,PRIMARY KEY(namespace,position)) WITHOUT ROWID''')
                db.execute('CREATE TABLE sealed.namespaces(namespace INTEGER PRIMARY KEY,length INTEGER)')
                owners = db.execute('''SELECT owner FROM kept_owners k
                    WHERE EXISTS (SELECT 1 FROM short_hits h WHERE h.owner=k.owner) ORDER BY owner''')
                for namespace, (owner,) in enumerate(owners, 1):
                    count = db.execute('''INSERT INTO sealed.positions
                        SELECT ?,d.source,h.value FROM short_hits h
                        CROSS JOIN short_documents d ON d.doc=h.doc WHERE h.owner=?''', (namespace, owner)).rowcount
                    db.execute('INSERT INTO sealed.namespaces VALUES(?,?)', (namespace, count))
                    namespaces.append((owner, namespace, count))
            with span('short', 'seal_documents'):
                db.execute('''CREATE TABLE sealed.documents(doc INTEGER PRIMARY KEY,
                    message INTEGER,body TEXT,sender TEXT,ts INTEGER,linked INTEGER)''')
                db.execute('CREATE TABLE sealed.info(key TEXT PRIMARY KEY,value INTEGER) WITHOUT ROWID')
                count = db.execute('''INSERT INTO sealed.documents
                    SELECT d.doc,d.source,d.body,d.sender,d.ts,d.linked FROM (
                        SELECT DISTINCT h.doc FROM kept_owners k
                        CROSS JOIN short_hits h ON h.owner=k.owner ORDER BY h.doc
                    ) AS hits CROSS JOIN short_documents d ON d.doc=hits.doc''').rowcount
                db.execute('CREATE UNIQUE INDEX sealed.document_message ON documents(message)')
                db.execute("INSERT INTO sealed.info VALUES('linked',1),('length',?)", (count,))
        stat = target.stat()
        revision = str(target.resolve()), stat.st_mtime_ns, stat.st_size
        positions = freeze_pairs((owner, IndexedMapping(target, namespace,
                                 _known=((*revision, namespace), count))) for owner, namespace, count in namespaces)
        return positions, SourceDocuments(target)


class ShortSupport:
    """Keep exact support positions in source order and derive distinct senders."""
    def __init__(self, workspace):
        self.workspace = workspace
        self.memory = defaultdict(list) if workspace is None else None
        self.people = defaultdict(set) if workspace is None else None
        self.counts = Counter()
        self.pending = []
        if workspace:
            workspace.db.execute('''CREATE TABLE short_support(
                owner TEXT,doc INTEGER,PRIMARY KEY(owner,doc)) WITHOUT ROWID''')

    def add(self, owner, index, sender):
        self.counts[owner] += 1
        if self.workspace:
            self.pending.append((owner, index))
            if len(self.pending) >= 4096:
                self.flush()
        else:
            self.memory[owner].append(index)
            self.people[owner].add(sender)

    def flush(self):
        if self.pending:
            self.workspace.db.executemany('INSERT INTO short_support VALUES(?,?)', self.pending)
            self.pending.clear()
            self.workspace.db.commit()
            store, _ = CURRENT_BUILD.get()
            store.check_space()
            if store.should_stop():
                raise InterruptedError()

    def people_count(self, owner):
        if self.workspace is None:
            return len(self.people.get(owner, ()))
        return self.workspace.db.execute('''SELECT count(*) FROM (
            SELECT DISTINCT d.sender FROM short_support s
            CROSS JOIN short_documents d ON d.doc=s.doc WHERE s.owner=?)''', (owner,)).fetchone()[0]

    def indices(self, owner):
        if self.workspace is None:
            return iter(self.memory.get(owner, ()))
        return (index for (index,) in self.workspace.db.execute(
            'SELECT doc FROM short_support WHERE owner=? ORDER BY doc', (owner,)))
