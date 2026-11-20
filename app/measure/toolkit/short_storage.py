"""Bounded short-expression metadata and evidence storage."""
from functools import lru_cache
from collections import Counter, defaultdict
from io import BytesIO
from itertools import islice
from types import MappingProxyType

import pickle

import zstandard

from ..artifacts import BodyPositions, CURRENT_BUILD, IndexedMapping, _restore_proxy
from ..datasets.frozen import freeze_pairs
from ..datasets.source_documents import SourceDocuments, document_target, seal_database
from ...infra.performance import span


class ShortDocuments:
    def __init__(self, workspace, texts, senders, links, stamps, lexical=None):
        self.workspace = workspace
        self.texts, self.senders, self.links, self.stamps = texts, senders, links, stamps
        self.pending = []
        self.pending_bytes = 0
        self.lexical = lexical
        if lexical is not None:
            uri = lexical.path.resolve().as_uri() + '?mode=ro&immutable=1'
            workspace.db.execute('ATTACH DATABASE ? AS lexical', (uri,))
        elif workspace:
            workspace.db.execute('''CREATE TABLE short_documents(
                doc INTEGER PRIMARY KEY,sender TEXT,linked INTEGER,body TEXT,ts INTEGER,source INTEGER)''')

    def append(self, index, sender, linked, body, stamp, source=None):
        if self.workspace and self.lexical is None:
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
            marks = ','.join('?' for _ in batch)
            if self.lexical is not None:
                select = 'SELECT d.doc-1,d.person,d.link,' + ('b.text' if bodies else "''") + ',d.ts'
                tables = ' FROM lexical.documents d' + (
                    ' CROSS JOIN lexical.bodies b ON b.id=d.body' if bodies else '')
                result = self.workspace.db.execute(select + tables + f' WHERE d.doc IN ({marks})',
                                                   [index + 1 for index in batch])
            else:
                select = 'SELECT doc,sender,linked,' + ('body' if bodies else "''") + ',ts'
                result = self.workspace.db.execute(select + f' FROM short_documents WHERE doc IN ({marks})', batch)
            rows = {row[0]: row for row in result}
            for index in batch:
                yield rows[index]

    def weighted_bodies(self, *, with_people=False):
        """Yield exact message weights, link counts and first two source positions."""
        db = self.workspace.db
        if not any(name == 'lexical_tokens' for _, name, _ in db.execute('PRAGMA database_list')):
            db.execute('ATTACH DATABASE ? AS lexical_tokens',
                       (self.lexical.token_path.resolve().as_uri() + '?mode=ro&immutable=1',))
        sql = '''SELECT b.id,b.text,t.bounded,b.n,b.links,b.first_doc-1,
                  (SELECT d.doc-1 FROM lexical.documents d
                   WHERE d.body=b.id AND d.doc>b.first_doc ORDER BY d.doc LIMIT 1)
          FROM lexical.bodies b CROSS JOIN lexical_tokens.tokens t ON t.body=b.id ORDER BY b.first_doc'''
        cursor = db.execute(sql)
        try:
            for ident, text, payload, count, links, first, second in cursor:
                people = ()
                if with_people:
                    people = {person for person, in db.execute(
                        'SELECT DISTINCT person FROM lexical.documents WHERE body=?', (ident,))}
                yield ident, text, pickle.loads(payload), count, links, first, second, people
        finally:
            cursor.close()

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
                if self.lexical is not None:
                    lookup = dict(self.workspace.db.execute(
                        'SELECT doc-1,body FROM lexical.documents WHERE doc IN ('
                        + ','.join('?' for _ in batch)+')', [index + 1 for index in batch]))
                else:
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
    def __init__(self, workspace, *, lexical=False):
        self.workspace = workspace
        self.lexical = lexical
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
            if not lexical:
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

    def append_body(self, body, count, links, frames):
        if frames:
            self.pending_totals.append((body, count, links))
            self.pending_frames.extend((body, owner, *value) for owner, value in frames)
            if len(self.pending_frames) >= 4096:
                self.flush()

    def flush(self):
        if not (self.pending or self.pending_frames):
            return
        self.workspace.db.executemany('INSERT INTO short_frame_totals VALUES(?,?,?)', self.pending_totals)
        self.workspace.db.executemany('INSERT INTO short_family_frames VALUES(?,?,?,?,?)', self.pending_frames)
        if self.pending:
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
        if self.workspace and not self.lexical:
            self.workspace.db.execute('CREATE INDEX short_docs_by_group ON short_frame_docs(frame_group,doc)')

    def indices(self, owner):
        if self.workspace is None:
            return self.memory[owner].keys()
        sql = ('''SELECT d.doc-1 FROM short_family_frames f CROSS JOIN lexical.documents d
                  ON d.body=f.frame_group WHERE f.owner=? ORDER BY d.doc''' if self.lexical else
               '''SELECT d.doc FROM short_family_frames f CROSS JOIN short_frame_docs d
                  ON d.frame_group=f.frame_group WHERE f.owner=? ORDER BY d.doc''')
        return (doc for doc, in self.workspace.db.execute(sql, (self.owner_ids[owner],)))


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
    def __init__(self, workspace, *, grouped=False):
        self.workspace = workspace
        self.grouped = grouped
        self.memory = {} if workspace is None else None
        self.pending = []
        self.pending_bytes = 0
        if workspace:
            workspace.db.execute('''CREATE TABLE short_hits(
                owner TEXT,doc INTEGER,value BLOB,PRIMARY KEY(owner,doc)) WITHOUT ROWID''')
    def add(self, owner, index, matches):
        if self.workspace is None:
            self.memory.setdefault(owner, {})[index] = [match_record(row) for row in matches]
            return
        # Only the retained owners need full immutable evidence encoding.
        value = pickle.dumps(matches, protocol=5)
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

        db = self.workspace.db
        store, signature = CURRENT_BUILD.get()
        target = document_target(store, signature)
        db.execute('CREATE TEMP TABLE kept_owners(owner TEXT PRIMARY KEY) WITHOUT ROWID')
        db.executemany('INSERT INTO kept_owners VALUES(?)', ((name,) for name in sorted(kept)))
        namespaces = []
        compressor = zstandard.ZstdCompressor(level=3, write_checksum=True)

        def encode(payload):
            buffer = BytesIO()
            matches = tuple(MappingProxyType(match_record(row)) for row in pickle.loads(payload))
            pickler = pickle.Pickler(buffer, protocol=5)
            pickler.dispatch_table = {MappingProxyType: lambda row: (_restore_proxy, (dict(row),))}
            pickler.dump(matches)
            return compressor.compress(buffer.getvalue())

        cached_encode = lru_cache(maxsize=4096)(encode)
        db.create_function('encode_short_hits', 1,
                           lambda payload: cached_encode(payload) if len(payload) <= 1024 else encode(payload))
        try:
            with seal_database(db, store, target):
                with span('short', 'seal_positions'):
                    db.execute('CREATE TABLE sealed.namespaces(namespace INTEGER PRIMARY KEY,length INTEGER)')
                    if self.grouped:
                        db.execute('CREATE TABLE sealed.evidence_docs(position INTEGER PRIMARY KEY,body INTEGER)')
                        db.execute("""CREATE TABLE sealed.body_hits(namespace INTEGER,body INTEGER,value BLOB,
                            PRIMARY KEY(namespace,body)) WITHOUT ROWID""")
                    else:
                        db.execute('''CREATE TABLE sealed.positions(namespace INTEGER,position INTEGER CHECK(position>=0),
                            value BLOB,PRIMARY KEY(namespace,position)) WITHOUT ROWID''')
                    owners = db.execute("""SELECT owner FROM kept_owners k
                        WHERE EXISTS (SELECT 1 FROM short_hits h WHERE h.owner=k.owner) ORDER BY owner""")
                    for namespace, (owner,) in enumerate(owners, 1):
                        if self.grouped:
                            db.execute("""INSERT INTO sealed.body_hits
                                SELECT ?,doc,encode_short_hits(value) FROM short_hits WHERE owner=?""",
                                (namespace, owner))
                            count = db.execute("""SELECT sum(b.n) FROM short_hits h
                                CROSS JOIN lexical.bodies b ON b.id=h.doc WHERE h.owner=?""", (owner,)).fetchone()[0]
                        else:
                            count = db.execute("""INSERT INTO sealed.positions
                                SELECT ?,d.source,encode_short_hits(h.value) FROM short_hits h
                                CROSS JOIN short_documents d ON d.doc=h.doc WHERE h.owner=?""",
                                (namespace, owner)).rowcount
                        db.execute('INSERT INTO sealed.namespaces VALUES(?,?)', (namespace, count))
                        namespaces.append((owner, namespace, count))
                with span('short', 'seal_documents'):
                    db.execute("""CREATE TABLE sealed.documents(doc INTEGER PRIMARY KEY,
                        message INTEGER,body TEXT,sender TEXT,ts INTEGER,linked INTEGER)""")
                    db.execute('CREATE TABLE sealed.info(key TEXT PRIMARY KEY,value INTEGER) WITHOUT ROWID')
                    if self.grouped:
                        db.execute('CREATE TEMP TABLE kept_bodies(body INTEGER PRIMARY KEY)')
                        db.execute("""INSERT OR IGNORE INTO kept_bodies SELECT h.doc
                            FROM kept_owners k CROSS JOIN short_hits h ON h.owner=k.owner""")
                        db.execute("""INSERT INTO sealed.evidence_docs SELECT d.position,d.body
                            FROM kept_bodies k CROSS JOIN lexical.documents d ON d.body=k.body""")
                        sql = """SELECT d.doc-1,d.position,b.text,d.person,d.ts,d.link FROM lexical.documents d
                            CROSS JOIN lexical.bodies b ON b.id=d.body
                            WHERE d.body IN (SELECT body FROM kept_bodies) ORDER BY d.doc"""
                    else:
                        sql = """SELECT d.doc,d.source,d.body,d.sender,d.ts,d.linked FROM (
                                SELECT DISTINCT h.doc FROM kept_owners k
                                CROSS JOIN short_hits h ON h.owner=k.owner ORDER BY h.doc
                            ) AS hits CROSS JOIN short_documents d ON d.doc=hits.doc"""
                    count = db.execute('INSERT INTO sealed.documents ' + sql).rowcount
                    db.execute('CREATE UNIQUE INDEX sealed.document_message ON documents(message)')
                    db.execute("INSERT INTO sealed.info VALUES('linked',1),('length',?)", (count,))
        finally:
            db.create_function('encode_short_hits', 1, None)
            cached_encode.cache_clear()
        stat = target.stat()
        revision = str(target.resolve()), stat.st_mtime_ns, stat.st_size
        mapping = BodyPositions if self.grouped else IndexedMapping
        positions = freeze_pairs((owner, mapping(target, namespace,
                                 _known=((*revision, namespace), count))) for owner, namespace, count in namespaces)
        return positions, SourceDocuments(target)


class ShortSupport:
    """Keep exact support positions in source order and derive distinct senders."""
    def __init__(self, workspace, *, grouped=False):
        self.workspace = workspace
        self.grouped = grouped
        self.memory = defaultdict(list) if workspace is None else None
        self.people = defaultdict(set) if workspace is None else None
        self.counts = Counter()
        self.pending = []
        if workspace:
            workspace.db.execute('''CREATE TABLE short_support(
                owner TEXT,doc INTEGER,PRIMARY KEY(owner,doc)) WITHOUT ROWID''')

    def add(self, owner, index, sender, weight=1):
        self.counts[owner] += weight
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
        if self.grouped:
            return self.workspace.db.execute('''SELECT count(*) FROM (
                SELECT DISTINCT d.person FROM short_support s CROSS JOIN lexical.documents d
                ON d.body=s.doc WHERE s.owner=?)''', (owner,)).fetchone()[0]
        return self.workspace.db.execute('''SELECT count(*) FROM (
            SELECT DISTINCT d.sender FROM short_support s
            CROSS JOIN short_documents d ON d.doc=s.doc WHERE s.owner=?)''', (owner,)).fetchone()[0]

    def indices(self, owner):
        if self.workspace is None:
            return iter(self.memory.get(owner, ()))
        sql = ('SELECT d.doc-1 FROM short_support s CROSS JOIN lexical.documents d ON d.body=s.doc '
               'WHERE s.owner=? ORDER BY d.doc' if self.grouped else
               'SELECT doc FROM short_support WHERE owner=? ORDER BY doc')
        return (index for (index,) in self.workspace.db.execute(sql, (owner,)))
