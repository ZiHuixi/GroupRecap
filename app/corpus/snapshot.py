"""Immutable indexed message sequence. Batches release SQLite read transactions."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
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
            self.length = store.db.execute('SELECT COUNT(*) FROM dataset_messages WHERE snapshot_id=?', (self.snapshot_id,)).fetchone()[0]
        self.select_sql = SELECT_MESSAGE.replace('d.ordinal,','d.ordinal,d.ordinal AS source_ordinal,',1)
        self.scope_column = 'snapshot_id'
        self.scope_id = self.snapshot_id

    def __len__(self):
        return self.length

    def __iter__(self):
        with Corpus(self.path, readonly=True) as store:
            after = -1
            while True:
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
        with Corpus(self.path, readonly=True) as store:
            row = store.db.execute(self.select_sql + f' WHERE d.{self.scope_column}=? AND d.ordinal=?', (self.scope_id,key)).fetchone()
            return decode_message(row,row['source_ordinal'])

    def message(self, message_id):
        with Corpus(self.path, readonly=True) as store:
            row = store.db.execute(self.select_sql + f' WHERE d.{self.scope_column}=? AND m.id=?', (self.scope_id,str(message_id))).fetchone()
            if row is None:
                raise KeyError(message_id)
            return decode_message(row,row['source_ordinal'])

    def select(self, signature, build):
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
                        store.db.execute('UPDATE message_scopes SET signature=? WHERE scope_id=?',(signature,scope))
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

    def media(self, keys, *, limit=24):
        """Bounded per-resource occurrence samples, using the resource-key index."""
        result = {}
        with Corpus(self.path, readonly=True) as store:
            for key in keys:
                rows = store.db.execute('''SELECT m.id,o.native FROM media_occurrences o
                    JOIN dataset_messages d ON d.mvid=o.mvid AND d.snapshot_id=?
                    JOIN message_versions v ON v.mvid=o.mvid JOIN messages m ON m.mid=v.mid
                    WHERE o.resource_key=? AND o.kind='image' ORDER BY d.ordinal LIMIT ?''',
                    (self.snapshot_id,key,limit)).fetchall()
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
            self.length = store.db.execute('SELECT COUNT(*) FROM scoped_messages WHERE scope_id=?',(scope_id,)).fetchone()[0]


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
        return CorpusExport(ChatInfo(name=row['name'],group_id=store.meta['group']),
            ExportMeta(exporter='GroupReport / NapCat',raw=meta),{},MessageSequence(path,dataset),
            str(path),path.stat().st_size)
