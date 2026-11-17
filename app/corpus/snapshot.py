"""Immutable indexed message sequence. Batches release SQLite read transactions."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from collections import OrderedDict
import json

from .codec import decode_message, SCALARS
from .store import Corpus, Dataset, corpus_path

SELECT_MESSAGE = '''SELECT d.ordinal,m.id,m.seq,m.ts,v.mvid,v.kind,v.detail,v.raw_id,
    b.original_text,s.value AS sender
    FROM dataset_messages d
    JOIN message_versions v ON v.mvid=d.mvid JOIN messages m ON m.mid=v.mid
    JOIN message_bodies b ON b.body_id=v.body_id JOIN senders s ON s.sender_id=v.sender_id'''
SELECT_MESSAGE = SELECT_MESSAGE.replace('v.mvid,v.kind',','.join('v.'+key for key in SCALARS)+',v.mvid,v.kind')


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

    def _projected_rows(self, columns, *, textual=False, bodies=True):
        """Read selected facts without constructing full message objects."""
        from ..measure.artifacts import CURRENT_BUILD
        table = 'scoped_messages' if self.scope_column == 'scope_id' else 'dataset_messages'
        sql = (f'SELECT d.ordinal,{columns} FROM {table} d '
               'JOIN message_versions v ON v.mvid=d.mvid '
               'JOIN senders s ON s.sender_id=v.sender_id '
               'JOIN messages m ON m.mid=v.mid '
               + ('JOIN message_bodies b ON b.body_id=v.body_id ' if bodies else ''))
        with Corpus(self.path, readonly=True) as store:
            after = -1
            while True:
                build = CURRENT_BUILD.get()
                if (self.should_stop and self.should_stop()) or (build and build[0].should_stop()):
                    raise InterruptedError()
                rows = store.db.execute(sql + f'WHERE d.{self.scope_column}=? AND d.ordinal>? '
                    + ("AND b.original_text<>'' " if textual else '')
                    + 'ORDER BY d.ordinal LIMIT 256', (self.scope_id, after)).fetchall()
                if not rows:
                    return
                for row in rows:
                    after = row['ordinal']
                    yield row

    def text_rows(self):
        """Nonempty text, sender and link flag in retained scope order."""
        from ..ingest.models import SenderRef
        for row in self._projected_rows('b.original_text,s.value AS sender,v.has_link', textual=True):
            yield row['original_text'], SenderRef(**json.loads(row['sender'])), bool(row['has_link'])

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
                rows = store.db.execute(f'''SELECT s.value,count(*) AS n FROM {table} d
                    JOIN message_versions v ON v.mvid=d.mvid JOIN senders s ON s.sender_id=v.sender_id
                    WHERE d.{self.scope_column}=? GROUP BY s.sender_id ORDER BY min(d.ordinal)''', (self.scope_id,))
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

    def activity_rows(self):
        """Frozen sender and exact millisecond timestamp, without reading bodies."""
        from ..ingest.models import SenderRef
        for row in self._projected_rows("s.value AS sender,COALESCE(json_extract(v.detail,'$._timestamp_ms'),m.ts*1000) AS stamp", bodies=False):
            yield SenderRef(**json.loads(row['sender'])), row['stamp']

    def calendar_rows(self):
        """Calendar inputs without constructing nested message/media objects."""
        from ..ingest.models import SenderRef
        for row in self._projected_rows("s.value AS sender,b.original_text,v.hour,v.image_count,v.kind,COALESCE(json_extract(v.detail,'$._timestamp_ms'),m.ts*1000) AS stamp"):
            # SQLite length stops at NUL; Python len matches char_count.
            yield (SenderRef(**json.loads(row['sender'])),row['stamp'],row['hour'],
                   len(row['original_text']),row['image_count'],row['kind'])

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
                for message in build():
                    batch.append((scope,position,message.index,self.snapshot_id,message.index))
                    position += 1
                    if len(batch) >= 256:
                        self._save_selection(store, batch)
                        batch.clear()
                self._save_selection(store,batch)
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

    @staticmethod
    def _save_selection(store,batch):
        if batch:
            with store.db:
                store.db.executemany('''INSERT INTO scoped_messages
                    SELECT ?,?,?,mvid FROM dataset_messages WHERE snapshot_id=? AND ordinal=?''',batch)

    def media(self, keys, *, limit=24,kind='image'):
        """Bounded per-resource occurrence samples, using the resource-key index."""
        result = {}
        with Corpus(self.path, readonly=True) as store:
            for key in keys:
                sql = '''SELECT m.id,m.seq,COALESCE(json_extract(a.media,'$."'||o.element_no||'"'),o.native) native FROM media_occurrences o
                    JOIN dataset_messages d ON d.mvid=o.mvid AND d.snapshot_id=?
                    JOIN message_versions v ON v.mvid=o.mvid JOIN messages m ON m.mid=v.mid
                    LEFT JOIN raw_observations a ON a.mid=m.mid
                    WHERE o.resource_key=? AND o.kind=? ORDER BY d.ordinal {direction} LIMIT ?'''
                args = (self.snapshot_id,key,kind,max(1,limit//2))
                rows = store.db.execute(sql.format(direction='ASC'),args).fetchall()
                tail = store.db.execute(sql.format(direction='DESC'),args).fetchall()
                rows = list({(row['id'],row['native']):row for row in [*rows,*reversed(tail)]}.values())
                if kind == 'qce-image':
                    result[key] = [dict(messageId=row['id'],seq=str(row['seq']),peerUid=store.meta['group'],chatType=2,
                        **json.loads(row['native'])) for row in rows]
                else:
                    result[key] = [(row['id'],json.loads(row['native'])) for row in rows]
        return result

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
            ExportMeta(exporter=str(original.get('exporter') or original.get('name') or original.get('app') or 'GroupReport / NapCat'),
                exported_at=str(original.get('exportedAt') or original.get('exportTime') or original.get('time') or ''),
                qce_version=str(original.get('version') or options.get('version') or options.get('qceVersion') or ''),raw=meta),
            statistics,MessageSequence(path,dataset),str(path),path.stat().st_size)
