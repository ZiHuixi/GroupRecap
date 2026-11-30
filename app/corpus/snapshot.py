"""Immutable indexed message sequence. Batches release SQLite read transactions."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from collections import OrderedDict
import json
import sqlite3

from .codec import decode_message, SCALARS
from .store import Corpus, Dataset, corpus_path

SELECT_MESSAGE = '''SELECT d.ordinal,m.id,m.seq,m.ts,v.mvid,v.kind,v.detail,v.raw_id,
    b.original_text,s.value AS sender
    FROM dataset_messages d
    JOIN message_versions v ON v.mvid=d.mvid JOIN messages m ON m.mid=v.mid
    JOIN message_bodies b ON b.body_id=v.body_id JOIN senders s ON s.sender_id=v.sender_id'''
SELECT_MESSAGE = SELECT_MESSAGE.replace('v.mvid,v.kind',','.join('v.'+key for key in SCALARS)+',v.mvid,v.kind')

SELECT_MEDIA = '''SELECT m.id,m.seq,COALESCE(json_extract(a.media,'$."'||o.element_no||'"'),o.native) native
    FROM media_occurrences o
    CROSS JOIN dataset_messages d INDEXED BY snapshot_versions ON d.mvid=o.mvid AND d.snapshot_id=?
    JOIN message_versions v ON v.mvid=o.mvid JOIN messages m ON m.mid=v.mid
    LEFT JOIN raw_observations a ON a.mid=m.mid
    WHERE o.resource_key=? AND o.kind=?'''


class MessageSequence(Sequence):
    """No list(source), all-message object cache or open cursor between batches."""
    def __init__(self, path, dataset):
        self.path, self.dataset = path, dataset
        with Corpus(path, readonly=True) as store:
            frozen = store.dataset(dataset.dataset_id)
            if frozen != dataset:
                raise ValueError('数据集版本不匹配')
            self.snapshot_id = store.db.execute('SELECT snapshot_id FROM datasets WHERE dataset_id=?', (dataset.dataset_id,)).fetchone()[0]
            self.length = store.db.execute('SELECT COALESCE(MAX(ordinal)+1,0) FROM dataset_messages WHERE snapshot_id=?', (self.snapshot_id,)).fetchone()[0]
        self.select_sql = SELECT_MESSAGE.replace('d.ordinal,','d.ordinal,d.ordinal AS source_ordinal,',1)
        self.scope_column = 'snapshot_id'
        self.scope_id = self.snapshot_id
        self.should_stop = None
        self._pages = OrderedDict()
        self._page_bytes = 0

    def __len__(self):
        return self.length

    def __iter__(self):
        with Corpus(self.path, readonly=True) as store:
            after = -1
            while True:
                from ..measure.artifacts import CURRENT_BUILD
                build = CURRENT_BUILD.get()
                if (self.should_stop and self.should_stop()) or (build and build[0].should_stop()):
                    raise InterruptedError()
                rows = store.db.execute(self.select_sql + f' WHERE d.{self.scope_column}=? AND d.ordinal>? ORDER BY d.ordinal LIMIT 256',
                    (self.scope_id,after)).fetchall()
                if not rows:
                    return
                for row in rows:
                    after = row['ordinal']
                    yield decode_message(row, row['source_ordinal'])

    def __getitem__(self, key):
        if isinstance(key,slice):
            return [self[i] for i in range(*key.indices(len(self))) ]
        if key < 0:
            key += len(self)
        if not 0 <= key < len(self):
            raise IndexError(key)
        first = key // 128 * 128
        # Indexed algorithms repeatedly inspect neighbours and reply targets.
        # Keep a byte-bounded set of small pages, never one connection per row.
        pages = getattr(self,'_pages',None)
        if pages is None:
            self._pages,self._page_bytes = OrderedDict(),0
            pages = self._pages
        if first in pages:
            pages.move_to_end(first)
            return pages[first][0][key-first]
        with Corpus(self.path, readonly=True) as store:
            rows = store.db.execute(self.select_sql + f' WHERE d.{self.scope_column}=? AND d.ordinal>=? AND d.ordinal<? ORDER BY d.ordinal',
                (self.scope_id,first,first+128)).fetchall()
        values = [decode_message(row,row['source_ordinal']) for row in rows]
        size = sum(len(row['original_text'].encode('utf-8'))+len(row['detail'].encode('utf-8'))+1024 for row in rows)
        if size <= 1024*1024:
            while pages and self._page_bytes+size > 1024*1024:
                _,(_,removed) = pages.popitem(last=False)
                self._page_bytes -= removed
            pages[first] = (values,size)
            self._page_bytes += size
        return values[key-first]

    def message(self, message_id):
        with Corpus(self.path, readonly=True) as store:
            row = store.db.execute(self.select_sql + f' WHERE d.{self.scope_column}=? AND m.id=?', (self.scope_id,str(message_id))).fetchone()
            if row is None:
                raise KeyError(message_id)
            return decode_message(row,row['source_ordinal'])

    def id_positions(self, *, first=False):
        return IdPositions(self, first=first)

    def identity_references(self):
        """Three-pass identity input without decoding bodies or media details.

        Preserve sender-first ordering and every event endpoint occurrence: both
        majority ties and display-name/title choices depend on that order.
        """
        from ..ingest.models import SenderRef
        from ..measure.artifacts import CURRENT_BUILD

        senders, sender_bytes = OrderedDict(), 0

        def sender(key, value):
            nonlocal sender_bytes
            if key in senders:
                senders.move_to_end(key)
                return senders[key][0]
            result = SenderRef(**json.loads(value))
            charge = len(value.encode('utf-8'))*4+512
            if charge <= 2*1024*1024:
                while senders and sender_bytes+charge > 2*1024*1024:
                    _, (_, removed) = senders.popitem(last=False)
                    sender_bytes -= removed
                senders[key] = result, charge
                sender_bytes += charge
            return result

        table = 'scoped_messages' if self.scope_column == 'scope_id' else 'dataset_messages'
        source = f' FROM {table} d JOIN message_versions v ON v.mvid=d.mvid'
        queries = (
            ('SELECT d.ordinal,s.sender_id,s.value AS value'+source+' JOIN senders s ON s.sender_id=v.sender_id', True),
            ("SELECT d.ordinal,json_extract(v.detail,'$.joined_members') AS value"+source, False),
        )
        with Corpus(self.path, readonly=True) as store:
            for query, count_sender in queries:
                after = -1
                while True:
                    build = CURRENT_BUILD.get()
                    if (self.should_stop and self.should_stop()) or (build and build[0].should_stop()):
                        raise InterruptedError()
                    rows = store.db.execute(query + f' WHERE d.{self.scope_column}=? AND d.ordinal>? ORDER BY d.ordinal LIMIT 256',
                        (self.scope_id, after)).fetchall()
                    if not rows:
                        break
                    for row in rows:
                        after = row['ordinal']
                        if count_sender:
                            yield sender(row['sender_id'], row['value']), True
                        else:
                            for target in json.loads(row['value'] or '[]'):
                                yield SenderRef(**target), False

    def weighted_identity_references(self):
        """Count frozen sender observations while preserving first/last positions.

        All sender observations precede joined-member observations, exactly as
        identity_references(). SQL grouping reduces repeated historical sender
        versions to one row; its count and extrema retain identity tie semantics.
        """
        import sqlite3
        from ..ingest.models import SenderRef
        self._check_selection()
        cached = getattr(self, '_weighted_identity_refs', None)
        if cached is not None:
            for index, row in enumerate(cached):
                if index % 256 == 0:
                    self._check_selection()
                yield row
            return
        table = 'scoped_messages' if self.scope_column == 'scope_id' else 'dataset_messages'
        scope = f'd.{self.scope_column}=?'
        source = f'FROM {table} d JOIN message_versions v ON v.mvid=d.mvid '
        queries = (
            (f"""SELECT s.value,g.n,g.first,g.last FROM (
                SELECT v.sender_id,count(*) AS n,min(d.ordinal) AS first,max(d.ordinal) AS last
                {source} WHERE {scope} GROUP BY v.sender_id
                ) g CROSS JOIN senders s ON s.sender_id=g.sender_id ORDER BY g.first""", (self.scope_id,), True),
            (f'''WITH endpoints AS (
                SELECT j.value AS value,row_number() OVER(ORDER BY d.ordinal,CAST(j.key AS INTEGER))-1+? AS position
                {source} JOIN json_each(v.detail,'$.joined_members') j WHERE {scope})
                SELECT value,count(*),min(position),max(position) FROM endpoints
                GROUP BY value ORDER BY min(position)''', (len(self),self.scope_id), False),
        )
        saved, charge = [], 0
        with Corpus(self.path, readonly=True) as store:
            store.db.set_progress_handler(lambda: int(self._selection_stopped()), 1000)
            try:
                for query, arguments, count_sender in queries:
                    for index, (value, weight, first, last) in enumerate(store.db.execute(query, arguments)):
                        if index % 256 == 0:
                            self._check_selection()
                        row = SenderRef(**json.loads(value)), count_sender, weight, first, last
                        if saved is not None:
                            charge += len(value.encode('utf8')) * 4 + 768
                            if charge <= 8 * 1024 * 1024:
                                saved.append(row)
                            else:
                                saved = None
                        yield row
            except sqlite3.OperationalError as error:
                if self._selection_stopped():
                    raise InterruptedError() from error
                raise
            finally:
                store.db.set_progress_handler(None, 0)
        self._check_selection()
        if saved is not None:
            self._weighted_identity_refs = tuple(saved)

    def participant_keys(self, identity):
        """Resolve the exact event participant set from distinct narrow facts.

        Membership is unordered. Repeated sender versions and endpoint values
        need identity resolution only once, including references to silent users.
        """
        import sqlite3
        from ..ingest.models import Mention, SenderRef
        table = 'scoped_messages' if self.scope_column == 'scope_id' else 'dataset_messages'
        source = f' FROM {table} d JOIN message_versions v ON v.mvid=d.mvid '
        where = f' WHERE d.{self.scope_column}=? '
        query = ("SELECT s.value,o.joined,o.interact,o.source_uid,o.target_uid,o.mentions,o.reply FROM ("
                 "SELECT DISTINCT v.sender_id,json_extract(v.detail,'$.joined_members') joined,"
                 "json_type(v.detail,'$.interact') interact,json_extract(v.detail,'$.interact.from_uid') source_uid,"
                 "json_extract(v.detail,'$.interact.to_uid') target_uid,json_extract(v.detail,'$.mentions') mentions,"
                 "json_extract(v.detail,'$.reply_to.sender_uin') reply" + source + where
                 + ') o JOIN senders s ON s.sender_id=o.sender_id')
        participants = set()
        self._check_selection()
        with Corpus(self.path, readonly=True) as store:
            store.db.set_progress_handler(lambda: int(self._selection_stopped()), 1000)
            try:
                for index, row in enumerate(store.db.execute(query, (self.scope_id,))):
                    if index % 256 == 0:
                        self._check_selection()
                    sender, joined, interact, source_uid, target_uid, mentions, reply = row
                    participants.update(identity.participant_key(SenderRef(**target))
                                        for target in json.loads(joined or '[]'))
                    if interact == 'object':
                        participants.update(identity.uid_to_key.get(uid) for uid in (source_uid, target_uid))
                    else:
                        participants.add(identity.participant_key(SenderRef(**json.loads(sender))))
                    for value in json.loads(mentions or '[]'):
                        mention = Mention(**value)
                        if mention.at_type != 1:
                            participants.add(identity.key_of_mention(mention))
                    if reply:
                        participants.add(identity.key_of_uin(reply))
            except sqlite3.OperationalError as error:
                if self._selection_stopped():
                    raise InterruptedError() from error
                raise
            finally:
                store.db.set_progress_handler(None, 0)
        self._check_selection()
        participants.intersection_update(identity.senders)
        return participants

    def _projected_rows(self, columns, *, textual=False, bodies=True, senders=True, headers=True, predicate=''):
        """Read selected facts without constructing full message objects."""
        from ..measure.artifacts import CURRENT_BUILD
        table = 'scoped_messages' if self.scope_column == 'scope_id' else 'dataset_messages'
        sql = (f'SELECT d.ordinal,{columns} FROM {table} d '
               'JOIN message_versions v ON v.mvid=d.mvid '
               + ('JOIN senders s ON s.sender_id=v.sender_id ' if senders else '')
               + ('JOIN messages m ON m.mid=v.mid ' if headers else '')
               + ('JOIN message_bodies b ON b.body_id=v.body_id ' if bodies else ''))
        with Corpus(self.path, readonly=True) as store:
            after = -1
            while True:
                build = CURRENT_BUILD.get()
                if (self.should_stop and self.should_stop()) or (build and build[0].should_stop()):
                    raise InterruptedError()
                rows = store.db.execute(sql + f'WHERE d.{self.scope_column}=? AND d.ordinal>? '
                    + ("AND b.original_text<>'' " if textual else '')
                    + (f'AND ({predicate}) ' if predicate else '')
                    + 'ORDER BY d.ordinal LIMIT 1024', (self.scope_id, after)).fetchall()
                if not rows:
                    return
                for row in rows:
                    after = row['ordinal']
                    yield row

    def fact_rows(self, fields):
        """Exact selected normalized attributes without full-message decoding."""
        from .projections import projected_facts
        return projected_facts(self, fields)

    def text_rows(self):
        """Nonempty text, sender and link flag in retained scope order."""
        for row in self.fact_rows(('text', 'sender', 'has_link')):
            if row.text:
                yield row.text, row.sender, row.has_link

    def cached_sender_counts(self):
        """Use the frozen sender totals already collected for identity resolution."""
        cached = getattr(self, '_weighted_identity_refs', None)
        if cached is None:
            return None
        self._check_selection()
        return ((sender, count) for sender, is_sender, count, _, _ in cached if is_sender)

    def sender_counts(self):
        """Count frozen sender versions without decoding bodies or detail JSON."""
        from ..ingest.models import SenderRef
        from ..measure.artifacts import CURRENT_BUILD
        table = 'scoped_messages' if self.scope_column == 'scope_id' else 'dataset_messages'
        def stopped():
            build = CURRENT_BUILD.get()
            return bool((self.should_stop and self.should_stop()) or (build and build[0].should_stop()))
        with Corpus(self.path, readonly=True) as store:
            store.db.set_progress_handler(lambda: int(stopped()), 1000)
            try:
                if stopped():
                    raise InterruptedError()
                rows = store.db.execute(f"""SELECT s.value,g.n FROM (
                    SELECT v.sender_id,count(*) AS n,min(d.ordinal) AS first
                    FROM {table} d CROSS JOIN message_versions v ON v.mvid=d.mvid
                    WHERE d.{self.scope_column}=? GROUP BY v.sender_id
                    ) g CROSS JOIN senders s ON s.sender_id=g.sender_id ORDER BY g.first""", (self.scope_id,))
                for row in rows:
                    if stopped():
                        raise InterruptedError()
                    yield SenderRef(**json.loads(row['value'])), row['n']
            except Exception as error:
                if stopped():
                    raise InterruptedError() from error
                raise
            finally:
                store.db.set_progress_handler(None, 0)

    def weighted_sender_texts(self):
        """Yield exact sender/body multiplicities for repeated-text classifiers."""
        import sqlite3
        table = 'scoped_messages' if self.scope_column == 'scope_id' else 'dataset_messages'
        self._check_selection()
        with Corpus(self.path, readonly=True) as store:
            store.db.set_progress_handler(lambda: int(self._selection_stopped()), 1000)
            try:
                rows = store.db.execute(f'''WITH weights AS (
                    SELECT v.sender_id,v.body_id,count(*) AS weight
                    FROM {table} d JOIN message_versions v ON v.mvid=d.mvid
                    WHERE d.{self.scope_column}=? GROUP BY v.sender_id,v.body_id
                    ) SELECT w.sender_id,s.value,b.original_text,w.weight FROM weights w
                    JOIN senders s ON s.sender_id=w.sender_id
                    JOIN message_bodies b ON b.body_id=w.body_id''', (self.scope_id,))
                for index, row in enumerate(rows):
                    if index % 256 == 0:
                        self._check_selection()
                    yield row
            except sqlite3.OperationalError:
                self._check_selection()
                raise
            finally:
                store.db.set_progress_handler(None, 0)

    def activity_rows(self):
        """Frozen sender and exact millisecond timestamp, without reading bodies."""
        for row in self.fact_rows(('sender', 'timestamp_ms')):
            yield row.sender, row.timestamp_ms

    def activity_summary(self, key_of):
        """Counts and distinct local days per identity, in first-message order."""
        import sqlite3

        from ..ingest.models import SenderRef, SHANGHAI_OFFSET_SECONDS
        table = 'scoped_messages' if self.scope_column == 'scope_id' else 'dataset_messages'
        offset = SHANGHAI_OFFSET_SECONDS * 1000
        adjusted = f"(COALESCE(json_extract(v.detail,'$._timestamp_ms'),m.ts*1000)+{offset})"
        # SQLite divides negative integers toward zero; local_day floors them.
        day = f'({adjusted}/86400000-({adjusted}%86400000<0))'
        self._check_selection()
        with Corpus(self.path, readonly=True) as store:
            db = store.db
            db.set_progress_handler(lambda: int(self._selection_stopped()), 8192)
            try:
                db.execute('CREATE TEMP TABLE sender_keys(sender_id INTEGER PRIMARY KEY, person TEXT)')
                db.executemany('INSERT INTO sender_keys VALUES(?,?)',
                    ((sender_id, key_of(SenderRef(**json.loads(sender))) or None)
                     for sender_id, sender in db.execute('SELECT sender_id,value FROM senders')))
                yield from db.execute(f'''SELECT k.person,count(*),count(DISTINCT {day}),
                    min({day}),max({day})
                    FROM {table} d CROSS JOIN message_versions v ON v.mvid=d.mvid
                    CROSS JOIN messages m ON m.mid=v.mid
                    CROSS JOIN sender_keys k ON k.sender_id=v.sender_id
                    WHERE d.{self.scope_column}=? GROUP BY k.person ORDER BY min(d.ordinal)''', (self.scope_id,))
                self._check_selection()
            except sqlite3.OperationalError:
                self._check_selection()
                raise
            finally:
                db.set_progress_handler(None, 0)

    def calendar_rows(self):
        """Calendar inputs without constructing nested message/media objects."""
        for row in self.fact_rows(('sender', 'timestamp_ms', 'hour', 'char_count', 'image_count', 'kind')):
            yield row.sender, row.timestamp_ms, row.hour, row.char_count, row.image_count, row.kind.value

    def select(self, signature, build, *, metadata=None):
        """Persist a lazy filter's integer membership; never collect message objects.

        build() yields messages and optionally updates metadata. A completed
        signature becomes visible only after every bounded batch is committed.
        """
        from .codec import dumps
        with Corpus(self.path) as store:
            ready = store.db.execute('SELECT scope_id FROM message_scopes WHERE signature=? AND dataset_id=?',
                (signature,self.dataset.dataset_id)).fetchone()
            if ready:
                return ScopedMessageSequence(self.path,self.dataset,ready[0])
            with store.db:
                scope = store.db.execute('INSERT INTO message_scopes(dataset_id) VALUES(?)',(self.dataset.dataset_id,)).lastrowid
            try:
                batch,position = [],0
                with store.db:
                    for message in build():
                        if position % 256 == 0:
                            self._check_selection()
                        batch.append((position,message.index))
                        position += 1
                        if len(batch) >= 256:
                            self._save_selection(store,scope,batch)
                            batch.clear()
                            if position % 8192 == 0:
                                store.db.commit()
                    self._save_selection(store,scope,batch)
                self._check_selection()
                with store.db:
                    # Concurrent identical builders can discard their staging.
                    ready = store.db.execute('SELECT scope_id FROM message_scopes WHERE signature=?',(signature,)).fetchone()
                    if ready:
                        store.db.execute('DELETE FROM message_scopes WHERE scope_id=?',(scope,))
                        scope = ready[0]
                    else:
                        store.db.execute('UPDATE message_scopes SET signature=?,metadata=? WHERE scope_id=?',
                            (signature,dumps(metadata() if metadata else {}),scope))
                return ScopedMessageSequence(self.path,self.dataset,scope)
            except BaseException:
                with store.db:
                    store.db.execute('DELETE FROM message_scopes WHERE scope_id=? AND signature IS NULL',(scope,))
                raise

    def _save_selection(self,store,scope,batch):
        if batch:
            # One prepared statement per batch, rather than one indexed SELECT
            # and INSERT per retained message. Two parameters per row also fit
            # the conservative SQLite limit of 999 variables.
            rows = ','.join('(?,?)' for _ in batch)
            values = [value for row in batch for value in row]
            store.db.execute(f'''WITH selected(ordinal,source_ordinal) AS (VALUES {rows})
                INSERT INTO scoped_messages
                SELECT ?,s.ordinal,s.source_ordinal,d.mvid FROM selected s
                JOIN dataset_messages d ON d.snapshot_id=? AND d.ordinal=s.source_ordinal
                ORDER BY s.ordinal''', (*values,scope,self.snapshot_id))

    def _check_selection(self):
        if self._selection_stopped():
            raise InterruptedError()

    def _selection_stopped(self):
        from ..measure.artifacts import CURRENT_BUILD
        build = CURRENT_BUILD.get()
        return bool((self.should_stop and self.should_stop()) or (build and build[0].should_stop()))

    def select_default_filter(self, signature, identity):
        """Apply the default scope to frozen versions without decoding each row."""
        from .codec import dumps
        from dataclasses import asdict
        from ..ingest.filters import detect_bots, FilterStats
        from ..ingest.identity import is_system_sender
        from ..ingest.models import SenderRef
        import json
        import sqlite3

        bots = detect_bots(self, identity)
        bot_keys = {bot.key for bot in bots}
        stats = FilterStats(bots=list(bots))
        table = 'scoped_messages' if self.scope_column == 'scope_id' else 'dataset_messages'
        original = 'd.source_ordinal' if self.scope_column == 'scope_id' else 'd.ordinal'
        recalled = 'COALESCE(v.is_recalled,0)'
        bot = 'v.sender_id IN (SELECT id FROM filter_bots)' if bots else '0'
        source = f'FROM {table} d CROSS JOIN message_versions v ON v.mvid=d.mvid'
        scope_filter = f'WHERE d.{self.scope_column}=?'
        self._check_selection()
        with Corpus(self.path) as store:
            db = store.db
            db.set_progress_handler(lambda: int(self._selection_stopped()), 4096)
            try:
                with db:
                    refs = [(sid, SenderRef(**json.loads(raw)))
                            for sid, raw in db.execute('SELECT sender_id,value FROM senders')]
                    system_senders = [(sid,) for sid, ref in refs if is_system_sender(ref)]
                    unknown_senders = [(sid,) for sid, ref in refs
                                       if not (str(ref.uin or '').strip() or str(ref.uid or '').strip())]
                    if system_senders or unknown_senders:
                        db.execute('CREATE TEMP TABLE filter_system_senders(id INTEGER PRIMARY KEY)')
                        db.executemany('INSERT INTO filter_system_senders VALUES(?)',
                                       [(sid,) for sid in {sid for sid, in system_senders + unknown_senders}])
                    system = "(COALESCE(v.is_system,0) OR v.kind='system'" + (
                        " OR v.sender_id IN (SELECT id FROM filter_system_senders)"
                        if system_senders or unknown_senders else ""
                    ) + ")"
                    kept = f'NOT ({system} OR {recalled} OR {bot})'
                    if bots:
                        db.execute('CREATE TEMP TABLE filter_bots(id INTEGER PRIMARY KEY)')
                        db.executemany('INSERT INTO filter_bots VALUES(?)',
                            ((sid,) for sid, ref in refs if identity.key_of(ref) in bot_keys))
                    stats.total_input, stats.dropped_system, stats.dropped_recalled, stats.dropped_bot, stats.text_messages = db.execute(f'''
                        SELECT count(*),count(*) FILTER(WHERE {system}),
                        count(*) FILTER(WHERE NOT {system} AND {recalled}),
                        count(*) FILTER(WHERE NOT {system} AND NOT {recalled} AND {bot}),
                        count(*) FILTER(WHERE {kept} AND b.original_text<>'')
                        {source} CROSS JOIN message_bodies b ON b.body_id=v.body_id {scope_filter}''',
                        (self.scope_id,)).fetchone()
                    stats.kept = stats.total_input-stats.dropped_system-stats.dropped_recalled-stats.dropped_bot
                    stats.textless_kept = stats.kept-stats.text_messages
                    cursor = db.execute('INSERT OR IGNORE INTO message_scopes(dataset_id,signature,metadata) VALUES(?,?,?)',
                        (self.dataset.dataset_id, signature, dumps(asdict(stats))))
                    if not cursor.rowcount:
                        scope_id = db.execute('SELECT scope_id FROM message_scopes WHERE signature=?',
                                             (signature,)).fetchone()[0]
                    else:
                        scope_id = cursor.lastrowid
                        if stats.kept == stats.total_input:
                            db.execute(f'''INSERT INTO scoped_messages SELECT ?,d.ordinal,{original},d.mvid
                                FROM {table} d WHERE d.{self.scope_column}=? ORDER BY d.ordinal''', (scope_id,self.scope_id))
                        else:
                            db.execute(f'''INSERT INTO scoped_messages
                                SELECT ?,row_number() OVER(ORDER BY d.ordinal)-1,{original},d.mvid
                                {source} {scope_filter} AND {kept} ORDER BY d.ordinal''', (scope_id,self.scope_id))
                    self._check_selection()
            except sqlite3.OperationalError:
                self._check_selection()
                raise
            finally:
                db.set_progress_handler(None, 0)
        return ScopedMessageSequence(self.path,self.dataset,scope_id), stats

    def select_range(self, signature, start_ms=0, end_ms=0):
        """Freeze an inclusive date range directly in SQLite, preserving indices.

        Zero bounds mean unbounded, matching report input settings. An unbounded
        range reuses this immutable handle without creating a redundant scope.
        """
        import sqlite3
        if not start_ms and not end_ms:
            return self
        self._check_selection()
        with Corpus(self.path) as store:
            ready = store.db.execute('SELECT scope_id FROM message_scopes WHERE signature=? AND dataset_id=?',
                (signature,self.dataset.dataset_id)).fetchone()
            if ready:
                return ScopedMessageSequence(self.path,self.dataset,ready[0])
            with store.db:
                scope = store.db.execute('INSERT INTO message_scopes(dataset_id) VALUES(?)',
                    (self.dataset.dataset_id,)).lastrowid
            table = 'scoped_messages' if self.scope_column == 'scope_id' else 'dataset_messages'
            original = 'd.source_ordinal' if self.scope_column == 'scope_id' else 'd.ordinal'
            stamp = "COALESCE(json_extract(v.detail,'$._timestamp_ms'),m.ts*1000)"
            where, arguments = [f'd.{self.scope_column}=?'], [self.scope_id]
            if start_ms:
                where.append(stamp + '>=?')
                arguments.append(start_ms)
            if end_ms:
                where.append(stamp + '<=?')
                arguments.append(end_ms)
            try:
                with store.db:
                    store.db.set_progress_handler(lambda: int(self._selection_stopped()), 1000)
                    try:
                        store.db.execute(f'''INSERT INTO scoped_messages
                            SELECT ?,row_number() OVER(ORDER BY d.ordinal)-1,{original},d.mvid
                            FROM {table} d JOIN message_versions v ON v.mvid=d.mvid
                            JOIN messages m ON m.mid=v.mid WHERE {' AND '.join(where)}
                            ORDER BY d.ordinal''', (scope,*arguments))
                    except sqlite3.OperationalError as error:
                        if self._selection_stopped():
                            raise InterruptedError() from error
                        raise
                    finally:
                        store.db.set_progress_handler(None, 0)
                self._check_selection()
                with store.db:
                    ready = store.db.execute('SELECT scope_id FROM message_scopes WHERE signature=?',
                        (signature,)).fetchone()
                    if ready:
                        store.db.execute('DELETE FROM message_scopes WHERE scope_id=?', (scope,))
                        scope = ready[0]
                    else:
                        store.db.execute('UPDATE message_scopes SET signature=? WHERE scope_id=?',
                            (signature,scope))
                return ScopedMessageSequence(self.path,self.dataset,scope)
            except BaseException:
                with store.db:
                    store.db.execute('DELETE FROM message_scopes WHERE scope_id=? AND signature IS NULL', (scope,))
                raise

    def media(self, keys, *, limit=24,kind='image'):
        """Bounded per-resource occurrence samples, using the resource-key index."""
        result = {}
        with Corpus(self.path, readonly=True) as store:
            for key in keys:
                args = (self.snapshot_id,key,kind,max(1,limit//2))
                rows = store.db.execute(SELECT_MEDIA + ' ORDER BY d.ordinal ASC LIMIT ?',args).fetchall()
                tail = store.db.execute(SELECT_MEDIA + ' ORDER BY d.ordinal DESC LIMIT ?',args).fetchall()
                rows = list({(row['id'],row['native']):row for row in [*rows,*reversed(tail)]}.values())
                if kind == 'qce-image':
                    result[key] = [dict(messageId=row['id'],seq=str(row['seq']),peerUid=store.meta['group'],chatType=2,
                        **json.loads(row['native'])) for row in rows]
                else:
                    result[key] = [(row['id'],json.loads(row['native'])) for row in rows]
        return result

    def media_candidates(self, limit, should_stop):
        """Find popular native picture originals in this frozen capture."""
        with Corpus(self.path, readonly=True) as store:
            store.db.set_progress_handler(lambda: int(should_stop()), 4096)
            try:
                return [row[0] for row in store.db.execute('''
                    SELECT o.resource_key FROM dataset_messages d
                    JOIN media_occurrences o ON o.mvid=d.mvid
                    WHERE d.snapshot_id=? AND o.kind='image' AND length(o.resource_key)=32
                    GROUP BY o.resource_key ORDER BY count(*) DESC, o.resource_key LIMIT ?
                ''', (self.snapshot_id, limit))]
            except sqlite3.OperationalError:
                if should_stop():
                    return []
                raise

    def media_occurrences(self, key):
        """Stream every referenced native image for a local cache lookup."""
        with Corpus(self.path, readonly=True) as store:
            for row in store.db.execute(SELECT_MEDIA, (self.snapshot_id, key, 'image')):
                yield json.loads(row['native'])

    def search(self, query, *, after=-1, limit=50, should_stop=lambda: False):
        """Original-text substring query; FTS is only a coarse filter.

        Short queries deliberately scan the frozen scope, checking cancellation
        every batch. Domain-specific candidate evidence is a separate service.
        """
        if not query or not 1 <= limit <= 200:
            raise ValueError('检索文字和分页大小无效')
        found = []
        with Corpus(self.path, readonly=True) as store:
            store.db.set_progress_handler(lambda: 1 if should_stop() else 0, 1000)
            try:
                predicate, args = '', []
                if len(query) >= 3:
                    predicate = ' AND v.body_id IN (SELECT rowid FROM body_fts WHERE body_fts MATCH ?)'
                    args.append('"' + query.replace('"','""') + '"')
                    # Scope/order-first is excellent for common phrases but
                    # otherwise scans millions of messages just to find zero
                    # hits. Bound a version-index probe, then force FTS-first
                    # for selective queries; exact matching still uses instr.
                    probe = store.db.execute('''SELECT v.mvid FROM body_fts
                        CROSS JOIN message_versions v INDEXED BY version_bodies
                        ON v.body_id=body_fts.rowid WHERE body_fts MATCH ? LIMIT 4097''',args).fetchall()
                    if len(probe)<=4096:
                        source = 'scoped_messages' if self.scope_column=='scope_id' else 'dataset_messages'
                        index = 'scoped_versions' if self.scope_column=='scope_id' else 'snapshot_versions'
                        selection = self.select_sql.split('FROM ',1)[0]
                        rows = store.db.execute(selection+f'''FROM body_fts
                            CROSS JOIN message_versions v INDEXED BY version_bodies ON v.body_id=body_fts.rowid
                            CROSS JOIN {source} d INDEXED BY {index} ON d.mvid=v.mvid
                            JOIN messages m ON m.mid=v.mid JOIN message_bodies b ON b.body_id=v.body_id
                            JOIN senders s ON s.sender_id=v.sender_id
                            WHERE body_fts MATCH ? AND d.{self.scope_column}=? AND d.ordinal>?
                            AND instr(b.original_text,?)>0 ORDER BY d.ordinal LIMIT ?''',
                            [args[0],self.scope_id,after,query,limit]).fetchall()
                        return [decode_message(row,row['source_ordinal']) for row in rows]
                position = after
                while len(found) < limit:
                    if should_stop():
                        raise InterruptedError()
                    rows = store.db.execute(self.select_sql + f''' WHERE d.{self.scope_column}=? AND d.ordinal>?
                        AND instr(b.original_text,?)>0''' + predicate + ' ORDER BY d.ordinal LIMIT ?',
                        [self.scope_id,position,query,*args,limit-len(found)]).fetchall()
                    if not rows:
                        break
                    for row in rows:
                        position = row['ordinal']
                        found.append(decode_message(row,row['source_ordinal']))
                return found
            except Exception as error:
                if should_stop():
                    raise InterruptedError() from error
                raise
            finally:
                store.db.set_progress_handler(None,0)


class ScopedMessageSequence(MessageSequence):
    def __init__(self,path,dataset,scope_id):
        super().__init__(path,dataset)
        self.scope_id = scope_id
        self.scope_column = 'scope_id'
        self.select_sql = SELECT_MESSAGE.replace('FROM dataset_messages d','FROM scoped_messages d').replace(
            'd.ordinal,','d.ordinal,d.source_ordinal,',1)
        with Corpus(path,readonly=True) as store:
            self.length = store.db.execute('SELECT COALESCE(MAX(ordinal)+1,0) FROM scoped_messages WHERE scope_id=?',(scope_id,)).fetchone()[0]


class IdPositions:
    def __init__(self,messages, *, first=False):
        import sqlite3
        self.messages = messages
        self.first = first
        self.db = sqlite3.connect(messages.path.resolve().as_uri()+'?mode=ro',uri=True)
        self.imported = self.db.execute("SELECT 1 FROM corpus_meta WHERE key='qce_header'").fetchone() is not None
    def get(self,message_id,default=None):
        source = 'scoped_messages' if self.messages.scope_column == 'scope_id' else 'dataset_messages'
        if self.imported:
            row = self.db.execute(f'''SELECT d.ordinal FROM message_versions v
                JOIN {source} d ON d.mvid=v.mvid
                WHERE json_extract(v.detail,'$._message_id')=? AND d.{self.messages.scope_column}=?
                ORDER BY d.ordinal {"ASC" if self.first else "DESC"} LIMIT 1''',(message_id,self.messages.scope_id)).fetchone()
            return row[0] if row else default
        row = self.db.execute(f'''SELECT d.ordinal FROM messages m
            CROSS JOIN message_versions v INDEXED BY message_version_ids ON v.mid=m.mid
            CROSS JOIN {source} d ON d.mvid=v.mvid WHERE m.id=? AND d.{self.messages.scope_column}=?''',
            (message_id,self.messages.scope_id)).fetchone()
        return row[0] if row else default
    def close(self):
        self.db.close()
    def __del__(self):
        self.close()


@dataclass
class CorpusExport:
    chat_info: object
    meta: object
    statistics: dict
    messages: MessageSequence
    source_path: str
    source_bytes: int
    streamed: bool = True


def open_export(root, reference):
    from ..ingest.qce import ChatInfo, ExportMeta
    path = corpus_path(root,reference['corpusId'])
    with Corpus(path, readonly=True) as store:
        dataset = store.dataset(reference['datasetId'])
        if dataset.as_dict() != reference:
            raise ValueError('数据集引用不匹配')
        row = store.db.execute('SELECT name,diagnostics FROM datasets WHERE dataset_id=?', (dataset.dataset_id,)).fetchone()
        meta = dict(source='corpus', account=store.meta['account'], dataset=reference,diagnostics=json.loads(row['diagnostics']))
        header = json.loads(store.meta.get('qce_header','{}'))
        if header:
            meta['importFormat'] = 'qce'
            if (header.get('metadata') or {}).get('groupReportImport'):
                meta['groupReportImport'] = header['metadata']['groupReportImport']
        chat = header.get('chatInfo') or {}
        original = header.get('metadata') or {}
        options = header.get('exportOptions') or {}
        statistics = header.get('statistics') or {}
        return CorpusExport(ChatInfo(name=row['name'],group_id=store.meta['group'],raw=chat,
            member_count=int(chat.get('memberCount') or len(statistics.get('senders') or ()))),
            ExportMeta(exporter=str(original.get('exporter') or original.get('name') or original.get('app') or 'GroupRecap / NapCat'),
                exported_at=str(original.get('exportedAt') or original.get('exportTime') or original.get('time') or ''),
                qce_version=str(original.get('version') or options.get('version') or options.get('qceVersion') or ''),raw=meta),
            statistics,MessageSequence(path,dataset),str(path),path.stat().st_size)
