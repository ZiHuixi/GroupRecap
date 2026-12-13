"""Revisioned corpus writer. Connections belong to their calling thread/process.

Pages are small transactions; raw blocks are bounded by decompressed bytes. A
dataset is a durable revision predicate, not a long-lived SQLite read transaction.
"""
from __future__ import annotations

from collections import Counter, OrderedDict
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sqlite3
import time
import uuid

import zstandard

from .codec import dumps, split_message, SCALARS
from .schema import DDL, NAME_KEYS, SCHEMA_VERSION
from .resolver import alias_name

BLOCK_BYTES = 1024 * 1024
MAX_RECORD_BYTES = 32 * 1024 * 1024
DISK_RESERVE_BYTES = 256 * 1024 * 1024


def native_business(value,*,picture=False):
    """Only known image locators are volatile; card/text URLs remain facts."""
    if isinstance(value,dict):
        return {key:native_business(item,picture=key=='picElement') for key,item in value.items()
                if not (picture and key in {'originImageUrl','sourcePath','thumbPath'})}
    if isinstance(value,list):
        return [native_business(item) for item in value]
    return value


def corpus_id(account, group):
    return sha256(dumps([str(account), str(group)]).encode()).hexdigest()[:32]


def corpus_path(root, ident):
    if len(ident) != 32 or any(c not in '0123456789abcdef' for c in ident):
        raise ValueError('无效的消息库标识')
    return Path(root) / 'corpora' / ident / 'corpus.sqlite3'


def corpus_db_bytes(root, ident):
    """File lengths for the shared message database and its SQLite sidecars."""
    try:
        path = corpus_path(root, ident)
        size = path.stat().st_size
        for suffix in ('-wal', '-shm'):
            try:
                size += path.with_name(path.name + suffix).stat().st_size
            except FileNotFoundError:
                continue  # Optional files may appear and disappear during checkpoints.
        return size
    except (OSError, ValueError):
        return None


@dataclass(frozen=True)
class Dataset:
    corpus_id: str
    dataset_id: str
    revision: int
    start_ms: int
    end_ms: int

    def as_dict(self):
        return dict(corpusId=self.corpus_id, datasetId=self.dataset_id,
                    revision=self.revision, startMs=self.start_ms, endMs=self.end_ms)


class Corpus:
    def __init__(self, path, *, account=None, group=None, name='', provider=None, readonly=False, check_same_thread=True):
        self.path = Path(path)
        self.ident = self.path.parent.name
        self.readonly = readonly
        if not readonly:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        uri = self.path.resolve().as_uri() + ('?mode=ro' if readonly else '?mode=rwc')
        self.db = sqlite3.connect(uri, uri=True, timeout=300, check_same_thread=check_same_thread)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.execute('PRAGMA busy_timeout=300000')
        self.db.execute('PRAGMA cache_size=-16384')
        if not readonly:
            if self.db.execute("SELECT 1 FROM sqlite_master WHERE name='corpus_meta'").fetchone():
                row = self.db.execute("SELECT value FROM corpus_meta WHERE key='schema'").fetchone()
                if row is None or row[0] != str(SCHEMA_VERSION):
                    self.close()
                    raise ValueError('消息库结构版本不支持')
            self.db.execute('PRAGMA journal_mode=WAL')
            self.db.execute('PRAGMA synchronous=FULL')
            self.db.executescript(DDL)
            with self.db:
                for key, value in (('schema', SCHEMA_VERSION), ('revision', 0),
                                   ('account', account), ('group', group), ('name', name), ('provider', provider)):
                    if value is not None:
                        self.db.execute('INSERT OR IGNORE INTO corpus_meta VALUES(?,?)', (key, str(value)))
        self.meta = dict(self.db.execute('SELECT key,value FROM corpus_meta'))
        if int(self.meta.get('schema', 0)) != SCHEMA_VERSION:
            self.close()
            raise ValueError('消息库结构版本不支持')
        for key, expected in (('account', account), ('group', group), ('provider', provider)):
            if expected is not None and self.meta.get(key) != str(expected):
                self.close()
                raise ValueError('消息库账号或群不匹配')
        self._blocks = OrderedDict()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        self.db.close()

    @property
    def revision(self):
        return int(self.db.execute("SELECT value FROM corpus_meta WHERE key='revision'").fetchone()[0])

    def _advance(self):
        self.db.execute("UPDATE corpus_meta SET value=CAST(value AS INTEGER)+1 WHERE key='revision'")
        return self.revision

    def _raw_block(self, entries):
        payload = b''.join(value for _, value in entries)
        block_id = self.db.execute('INSERT INTO raw_blocks(payload,raw_bytes,sha256) VALUES(?,?,?)',
            (zstandard.ZstdCompressor(level=3).compress(payload), len(payload), sha256(payload).digest())).lastrowid
        offset = 0
        output = []
        for raw, value in entries:
            digest = sha256(value).digest()
            raw_id = self.db.execute('INSERT INTO raw_records(block_id,byte_offset,byte_length,sha256) VALUES(?,?,?,?)',
                (block_id, offset, len(value), digest)).lastrowid
            output.append((raw, raw_id, digest))
            offset += len(value)
        return output

    def _queue_projection(self, mid, raw, previous, names_before):
        self.db.execute('INSERT OR IGNORE INTO projection_pending VALUES(?)', (mid,))
        changed = []
        old_sender = json.loads(previous['native_sender']) if previous else {}
        if previous is None:
            changed.append(('ids', str(raw['msgId'])))
            seq_num = int(raw['msgSeq'])
            if seq_num > 0:
                changed.append(('seqs', str(seq_num)))
        elif any(old_sender.get(key) != (raw.get(key) or '') for key in
                 ('senderUin', 'sendMemberName', 'sendNickName')):
            changed.append(('ids', str(raw['msgId'])))
        client = str(raw.get('clientSeq') or '')
        old_client = previous['client_seq'] if previous else ''
        if client != old_client:
            changed.extend(('clients', key) for key in {client, old_client} if key)
        current_name = raw.get('sendMemberName') or raw.get('sendNickName') or ''
        old_name = old_sender.get('sendMemberName') or old_sender.get('sendNickName') or ''
        aliases = {str(raw[key]) for key in NAME_KEYS if raw.get(key)} if current_name else set()
        old_aliases = {str(old_sender[key]) for key in NAME_KEYS if old_sender.get(key)} if old_name else set()
        aliases = aliases | old_aliases if current_name != old_name else aliases ^ old_aliases
        for alias in aliases:
            if alias not in names_before:
                has_dependents = self.db.execute("SELECT 1 FROM projection_dependencies WHERE kind='names' AND key=? LIMIT 1",
                                                 (alias,)).fetchone()
                names_before[alias] = alias_name(self.db, alias) if has_dependents else None
        self.db.executemany('''INSERT OR IGNORE INTO projection_pending SELECT mid
            FROM projection_dependencies WHERE kind=? AND key=?''', changed)

    def ingest(self, raws, *, checkpoint=None, forward_failures=-1, count_inserted=False, accepted_probe=None):
        """Insert one bounded page and optional (task_id,segment_id,cursor).

        A conflicting source ID or any failure rolls back blocks, facts and cursor.
        Duplicate pages do not generate new raw records or revisions.
        """
        if shutil.disk_usage(self.path.parent).free < DISK_RESERVE_BYTES:
            import errno
            raise OSError(errno.ENOSPC, '消息库磁盘可用空间不足 256 MiB，请释放空间后续传')
        count = inserted = 0
        with self.db:
            # Acquire the writer before comparing current versions.
            self.db.execute('BEGIN IMMEDIATE')
            entries, size, seen = [], 0, {}
            revision = None
            names_before = {}

            def flush():
                nonlocal entries, size, count, inserted, revision
                if not entries:
                    return
                if revision is None:
                    revision = self._advance()
                for raw, raw_id, digest in self._raw_block(entries):
                    ident, seq, stamp = str(raw['msgId']), int(raw['msgSeq']), int(raw['msgTime'])
                    sender = dumps({key: raw.get(key) or '' for key in (
                        'senderUid','senderUin','sendMemberName','sendNickName','sendRemarkName')})
                    previous = self.db.execute('SELECT mid,current_mvid,native_sender,client_seq FROM messages WHERE id=?',
                                               (ident,)).fetchone()
                    if previous is None:
                        mid = self.db.execute('INSERT INTO messages(id,seq,ts,client_seq,native_sender) VALUES(?,?,?,?,?)',
                            (ident, seq, stamp, '', '{}')).lastrowid
                        inserted += 1
                    else:
                        mid = previous['mid']
                        self.db.execute('DELETE FROM raw_observations WHERE mid=?', (mid,))
                        self.db.execute('UPDATE message_versions SET valid_to=? WHERE mvid=?',
                                        (revision, previous['current_mvid']))
                    self._queue_projection(mid, raw, previous, names_before)
                    failures = forward_failures
                    if failures < 0 and not any(element.get('multiForwardMsgElement') or element.get('arkElement')
                                                for element in raw.get('elements') or ()):
                        failures = 0
                    mvid = self.db.execute('INSERT INTO message_versions(mid,valid_from,raw_id,raw_hash,forward_failures) VALUES(?,?,?,?,?)',
                        (mid, revision, raw_id, digest, failures)).lastrowid
                    self.db.execute('UPDATE messages SET current_mvid=?,native_sender=?,client_seq=? WHERE mid=?',
                        (mvid,sender,str(raw.get('clientSeq') or ''),mid))
                    for no, element in enumerate(raw.get('elements') or ()):
                        for field, kind in (('picElement','image'),('videoElement','video'),('fileElement','file'),('pttElement','audio')):
                            value = element.get(field)
                            if isinstance(value, dict):
                                key = str(value.get('md5HexStr') or value.get('fileMd5') or '').lower()
                                self.db.execute('INSERT INTO media_occurrences VALUES(?,?,?,?,?)', (mvid,no,key,kind,dumps(value)))
                                break
                    count += 1
                entries, size = [], 0
            for raw in raws:
                ident = str(raw['msgId'])
                value = dumps(raw).encode('utf-8')
                if len(value) > MAX_RECORD_BYTES:
                    raise ValueError('单条原生消息超过 32 MiB，请核对异常转发或服务响应')
                digest = sha256(value).digest()
                existing = self.db.execute('''SELECT m.mid,m.seq,m.ts,COALESCE(o.raw_hash,v.raw_hash) raw_hash,
                    COALESCE(o.raw_id,v.raw_id) raw_id FROM messages m
                    JOIN message_versions v ON v.mvid=m.current_mvid LEFT JOIN raw_observations o ON o.mid=m.mid
                    WHERE m.id=?''', (ident,)).fetchone()
                if existing and (existing['seq'],existing['ts']) != (int(raw['msgSeq']),int(raw['msgTime'])):
                    raise ValueError('相同消息 ID 的序号或时间发生冲突')
                if ident in seen:
                    if seen[ident] != digest:
                        raise ValueError('同一页面包含相同消息 ID 的冲突内容')
                    continue
                seen[ident] = digest
                if existing and existing['raw_hash'] == digest:
                    if forward_failures >= 0:
                        self.db.execute('UPDATE message_versions SET forward_failures=? WHERE mvid=(SELECT current_mvid FROM messages WHERE id=?)', (forward_failures,ident))
                    continue
                if existing and native_business(raw)==native_business(self.raw(existing['raw_id'])):
                    for observed,raw_id,raw_hash in self._raw_block([(raw,value)]):
                        media = {str(no):element['picElement'] for no,element in enumerate(observed.get('elements') or ())
                                 if element.get('picElement') is not None}
                        self.db.execute('INSERT OR REPLACE INTO raw_observations VALUES(?,?,?,?)',
                            (existing['mid'],raw_id,raw_hash,dumps(media)))
                    continue
                if entries and size + len(value) > BLOCK_BYTES:
                    flush()
                entries.append((raw,value))
                size += len(value)
            flush()
            self.db.executemany("""INSERT OR IGNORE INTO projection_pending SELECT mid
                FROM projection_dependencies WHERE kind='names' AND key=?""",
                ((alias,) for alias, old in names_before.items()
                 if old is not None and alias_name(self.db, alias) != old))
            if checkpoint is not None:
                task, segment, cursor = checkpoint
                result = self.db.execute('UPDATE segments SET cursor=?,pages=pages+1,status=\'running\',error=\'\' WHERE id=? AND task_id=?',
                    (cursor,segment,task))
                if result.rowcount != 1:
                    raise ValueError('采集断点不属于当前任务')
            if accepted_probe is not None:
                task, primary, shared = accepted_probe
                additions = [(task, left, right) for left, right in shared]
                self.db.executemany('INSERT OR IGNORE INTO capture_probes VALUES(?,?,?)',
                                    [(task, *primary), *additions])
                self.db.executemany('INSERT OR IGNORE INTO capture_shared_probes VALUES(?,?,?)', additions)
        return inserted if count_inserted else count

    def raw(self, raw_id):
        row = self.db.execute('SELECT * FROM raw_records WHERE raw_id=?', (raw_id,)).fetchone()
        if row is None:
            raise KeyError(raw_id)
        return json.loads(self._raw_bytes(row))

    def _raw_bytes(self, row):
        block_id = row['block_id']
        payload = self._blocks.pop(block_id, None)
        if payload is None:
            block = self.db.execute('SELECT * FROM raw_blocks WHERE block_id=?', (block_id,)).fetchone()
            payload = zstandard.ZstdDecompressor().decompress(block['payload'], max_output_size=block['raw_bytes'])
            if len(payload) != block['raw_bytes'] or sha256(payload).digest() != block['sha256']:
                raise ValueError('原生消息块校验失败')
        self._blocks[block_id] = payload
        # Keep at most two ordinary blocks; a large single record is not cached.
        while self._blocks and sum(map(len,self._blocks.values())) > 2 * BLOCK_BYTES:
            self._blocks.popitem(last=False)
        value = payload[row['byte_offset']:row['byte_offset']+row['byte_length']]
        if sha256(value).digest() != row['sha256']:
            raise ValueError('原生消息记录校验失败')
        return value

    def snapshot_raw_bytes(self, dataset_id, *, batch_size=256):
        """Read the validated, original JSON in an immutable dataset's message order."""
        snapshot = self.db.execute('SELECT snapshot_id FROM datasets WHERE dataset_id=?', (dataset_id,)).fetchone()[0]
        after = -1
        while True:
            rows = self.db.execute('''SELECT d.ordinal,v.raw_id,r.block_id,r.byte_offset,r.byte_length,r.sha256
                FROM dataset_messages d JOIN message_versions v ON v.mvid=d.mvid
                LEFT JOIN raw_records r ON r.raw_id=v.raw_id WHERE d.snapshot_id=? AND d.ordinal>?
                ORDER BY d.ordinal LIMIT ?''', (snapshot, after, batch_size)).fetchall()
            if not rows:
                return
            for row in rows:
                if row['block_id'] is None:
                    raise KeyError(row['raw_id'])
                yield self._raw_bytes(row)
            after = rows[-1]['ordinal']

    def current_raws(self, start=0, end=2**63-1, *, batch_size=256):
        after = 0
        while True:
            rows = self.db.execute('SELECT m.mid,v.raw_id FROM messages m JOIN message_versions v ON v.mvid=m.current_mvid WHERE m.mid>? AND m.ts BETWEEN ? AND ? ORDER BY m.mid LIMIT ?',
                (after,start,end,batch_size)).fetchall()
            if not rows:
                return
            for row in rows:
                after = row['mid']
                yield self.raw(row['raw_id'])

    def project(self, *, should_stop=lambda: False, progress=None, batch_size=256):
        """Normalize pending messages and references in restartable batches.

        Keep lookup dependencies and diagnostics in the same transaction as
        normalized versions. Published snapshots retain their prior versions.
        """
        if should_stop():
            raise InterruptedError()
        from .resolver import parser_for
        columns = ','.join(SCALARS)
        assignments = ','.join(f'{key}=?' for key in SCALARS)
        placeholders = ','.join('?' for _ in SCALARS)
        dependencies = set()
        parser = parser_for(self, dependencies)
        count = processed = 0
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            initialized = self.db.execute("SELECT 1 FROM corpus_meta WHERE key='projection_initialized'").fetchone()
            if not initialized:
                self.db.execute('INSERT OR IGNORE INTO projection_pending SELECT mid FROM messages')
                self.db.execute("INSERT INTO corpus_meta VALUES('projection_initialized','1')")
            # Older NapCat projections removed only the URL prefix. Rebuild
            # affected current rows once, preserving frozen dataset versions.
            if self.meta.get('provider', 'napcat') == 'napcat' and self.db.execute(
                    "INSERT OR IGNORE INTO corpus_meta VALUES('projection_full_urls','1')").rowcount and initialized:
                self.db.execute('''INSERT OR IGNORE INTO projection_pending
                    SELECT m.mid FROM messages m JOIN message_versions v ON v.mvid=m.current_mvid
                    WHERE v.has_link=1''')
        while True:
            if should_stop():
                raise InterruptedError()
            with self.db:
                self.db.execute('BEGIN IMMEDIATE')
                rows = self.db.execute('''SELECT m.mid,m.current_mvid,v.body_id,v.raw_id,v.semantic_hash,w.counts
                    FROM projection_pending p CROSS JOIN messages m ON m.mid=p.mid
                    CROSS JOIN message_versions v ON v.mvid=m.current_mvid
                    LEFT JOIN projection_warnings w ON w.mid=m.mid ORDER BY p.mid LIMIT ?''', (batch_size,)).fetchall()
                if not rows:
                    diagnostics = dict(self.db.execute('SELECT kind,count FROM projection_totals WHERE count<>0'))
                    break
                revision = None
                warning_delta = Counter()
                for row in rows:
                    if should_stop():
                        raise InterruptedError()
                    dependencies.clear()
                    parser.warnings.clear()
                    raw = self.raw(row['raw_id'])
                    message = parser.normalize(raw, row['mid'])
                    sender, scalars, detail = split_message(message)
                    mid = row['mid']
                    self.db.execute('DELETE FROM projection_dependencies WHERE mid=?', (mid,))
                    self.db.executemany('INSERT INTO projection_dependencies VALUES(?,?,?)',
                                        ((kind, key, mid) for kind, key in sorted(dependencies)))
                    old_warnings = json.loads(row['counts']) if row['counts'] else {}
                    if old_warnings != parser.warnings:
                        warning_delta.subtract(old_warnings)
                        warning_delta.update(parser.warnings)
                        if parser.warnings:
                            self.db.execute('INSERT OR REPLACE INTO projection_warnings VALUES(?,?)',
                                            (mid, dumps(parser.warnings)))
                        else:
                            self.db.execute('DELETE FROM projection_warnings WHERE mid=?', (mid,))
                    semantic = sha256(dumps([message.text,sender,message.kind.value,scalars,detail]).encode()).digest()
                    if semantic == row['semantic_hash']:
                        continue
                    if revision is None:
                        revision = self._advance()
                    body_hash = sha256(message.text.encode()).digest()
                    body = self.db.execute('SELECT body_id FROM message_bodies WHERE body_hash=? AND original_text=?', (body_hash,message.text)).fetchone()
                    body_id = body[0] if body else self.db.execute('INSERT INTO message_bodies(body_hash,original_text) VALUES(?,?)', (body_hash,message.text)).lastrowid
                    self.db.execute('INSERT OR IGNORE INTO senders(value) VALUES(?)', (sender,))
                    sender_id = self.db.execute('SELECT sender_id FROM senders WHERE value=?', (sender,)).fetchone()[0]
                    facts = (body_id, sender_id, message.kind.value, detail, semantic, *scalars.values())
                    if row['body_id'] is None:
                        # Pending versions cannot be in a frozen dataset. Fill the existing
                        # version so its raw data and media rows keep their original links.
                        self.db.execute(f'''UPDATE message_versions SET valid_from=?,body_id=?,sender_id=?,
                            kind=?,detail=?,semantic_hash=?,{assignments} WHERE mvid=?''',
                            (revision, *facts, row['current_mvid']))
                    else:
                        self.db.execute('UPDATE message_versions SET valid_to=? WHERE mvid=?', (revision,row['current_mvid']))
                        mvid = self.db.execute(f'''INSERT INTO message_versions(mid,valid_from,raw_id,raw_hash,body_id,sender_id,kind,detail,semantic_hash,forward_failures,{columns})
                            SELECT mid,?,raw_id,raw_hash,?,?,?,?,?,forward_failures,{placeholders} FROM message_versions WHERE mvid=?''',
                            (revision, *facts, row['current_mvid'])).lastrowid
                        self.db.execute('UPDATE messages SET current_mvid=? WHERE mid=?', (mvid,row['mid']))
                        self.db.execute('INSERT INTO media_occurrences SELECT ?,element_no,resource_key,kind,native FROM media_occurrences WHERE mvid=?', (mvid,row['current_mvid']))
                    count += 1
                self.db.executemany('DELETE FROM projection_pending WHERE mid=?', ((row['mid'],) for row in rows))
                self.db.executemany('''INSERT INTO projection_totals VALUES(?,?)
                    ON CONFLICT(kind) DO UPDATE SET count=count+excluded.count''',
                    ((kind, value) for kind, value in warning_delta.items() if value))
            processed += len(rows)
            if progress:
                progress(processed)
        return count, diagnostics

    def freeze(self, start_ms, end_ms, name='', *, diagnostics=None):
        if start_ms > end_ms:
            raise ValueError('数据集时间范围无效')
        ident = uuid.uuid4().hex
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            bounds = (start_ms // 1000, end_ms // 1000)
            pending = self.db.execute('''SELECT 1 FROM projection_pending p
                CROSS JOIN messages m ON m.mid=p.mid WHERE m.ts BETWEEN ? AND ? LIMIT 1''', bounds).fetchone()
            if not pending and not self.db.execute(
                    "SELECT 1 FROM corpus_meta WHERE key='projection_initialized'").fetchone():
                pending = self.db.execute('''SELECT 1 FROM messages m JOIN message_versions v ON v.mvid=m.current_mvid
                    WHERE m.ts BETWEEN ? AND ? AND v.body_id IS NULL LIMIT 1''', bounds).fetchone()
            if pending:
                raise ValueError('消息归一化未完成，不能发布数据集')
            revision = self.revision
            existing = self.db.execute('SELECT dataset_id FROM datasets WHERE revision=? AND start_ms=? AND end_ms=? AND name=? AND diagnostics=?',
                (revision,start_ms,end_ms,name,dumps(diagnostics or {}))).fetchone()
            if existing:
                return self.dataset(existing[0])
            snapshot_id = self.db.execute('INSERT INTO datasets(dataset_id,revision,start_ms,end_ms,created,name,diagnostics) VALUES(?,?,?,?,?,?,?)',
                (ident,revision,start_ms,end_ms,int(time.time()),name,dumps(diagnostics or {}))).lastrowid
            timestamp = 'm.ts*1000'
            order = 'm.ts,m.seq,length(m.id),m.id'
            self.db.execute(f'''INSERT INTO dataset_messages
                SELECT ?,ROW_NUMBER() OVER(ORDER BY {order})-1,v.mvid
                FROM messages m JOIN message_versions v ON v.mvid=m.current_mvid
                WHERE m.ts BETWEEN ? AND ? AND {timestamp} BETWEEN ? AND ?''',
                (snapshot_id,start_ms//1000,end_ms//1000,start_ms,end_ms))
        return Dataset(self.ident,ident,revision,start_ms,end_ms)

    def dataset(self, ident):
        row = self.db.execute('SELECT * FROM datasets WHERE dataset_id=?', (ident,)).fetchone()
        if not row:
            raise ValueError('数据集不存在')
        return Dataset(self.ident,ident,row['revision'],row['start_ms'],row['end_ms'])

    def pin(self, owner, dataset):
        if self.dataset(dataset.dataset_id) != dataset:
            raise ValueError('数据集版本不匹配')
        with self.db:
            old = self.db.execute('SELECT dataset_id FROM dataset_pins WHERE owner=?',(owner,)).fetchone()
            if old and old[0] != dataset.dataset_id:
                raise ValueError('分析引用已固定到其他数据集')
            self.db.execute('INSERT OR IGNORE INTO dataset_pins VALUES(?,?)', (owner,dataset.dataset_id))

    def unpin(self, owner):
        with self.db:
            self.db.execute('DELETE FROM dataset_pins WHERE owner=?', (owner,))

    def backup(self, target):
        with sqlite3.connect(target) as output:
            self.db.backup(output, pages=256)

    def prune(self):
        """Collect unreachable revisions; callers hold capture/worker leases.

        Current messages are the user's archive, even without a report. Never
        infer consent to erase that archive from deletion of a derived report.
        """
        counts = {}
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            orphan = 'SELECT dataset_id FROM datasets WHERE dataset_id NOT IN (SELECT dataset_id FROM dataset_pins)'
            counts['scopes'] = self.db.execute('DELETE FROM message_scopes WHERE dataset_id IN ('+orphan+')').rowcount
            counts['memberships'] = self.db.execute('DELETE FROM dataset_messages WHERE snapshot_id IN (SELECT snapshot_id FROM datasets WHERE dataset_id IN ('+orphan+'))').rowcount
            counts['datasets'] = self.db.execute('DELETE FROM datasets WHERE dataset_id NOT IN (SELECT dataset_id FROM dataset_pins)').rowcount
            obsolete = '''SELECT mvid FROM message_versions WHERE mvid NOT IN (SELECT current_mvid FROM messages)
                AND mvid NOT IN (SELECT mvid FROM dataset_messages) AND mvid NOT IN (SELECT mvid FROM scoped_messages)'''
            self.db.execute('DELETE FROM media_occurrences WHERE mvid IN ('+obsolete+')')
            counts['versions'] = self.db.execute('DELETE FROM message_versions WHERE mvid IN ('+obsolete+')').rowcount
            self.db.execute('''DELETE FROM raw_records WHERE raw_id NOT IN (SELECT raw_id FROM message_versions)
                AND raw_id NOT IN (SELECT raw_id FROM raw_observations)''')
            counts['blocks'] = self.db.execute('DELETE FROM raw_blocks WHERE block_id NOT IN (SELECT block_id FROM raw_records)').rowcount
            unused = self.db.execute('SELECT body_id,original_text FROM message_bodies WHERE body_id NOT IN (SELECT body_id FROM message_versions WHERE body_id IS NOT NULL)')
            for row in unused:
                self.db.execute("INSERT INTO body_fts(body_fts,rowid,original_text) VALUES('delete',?,?)",tuple(row))
            counts['bodies'] = self.db.execute('DELETE FROM message_bodies WHERE body_id NOT IN (SELECT body_id FROM message_versions WHERE body_id IS NOT NULL)').rowcount
            self.db.execute('DELETE FROM senders WHERE sender_id NOT IN (SELECT sender_id FROM message_versions WHERE sender_id IS NOT NULL)')
        return counts
