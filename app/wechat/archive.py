"""Idempotent raw receipts and publication into the shared revisioned corpus."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

import zstandard

from ..corpus.codec import dumps
from ..corpus.identity import identity_index
from ..corpus.schema import alias_field
from ..corpus.snapshot import open_export
from ..corpus.store import Corpus, corpus_id, corpus_path
from ..declare.analysis import fingerprint
from ..measure.analysis import AnalysisSession
from ..napcat.locking import Lease
from .attachments import verify
from .projection import describe, integer, server_key
from .source import MAX_TIME, SnapshotError, records, stable_member

class ArchiveReconcileError(RuntimeError):
    def __init__(self, message, *, evidence=None):
        super().__init__(message)
        self.evidence = dict(evidence) if evidence else {}

PROVIDER = 'wechat'
#: Bumped when a projection change alters stored facts. Revision 2 reads a
#: sticker's `len` as its size; revision 3 stops counting shared contacts,
#: locations, transfers and red packets as unknown types or cards; revision 4
#: extracts links, card URLs, built-in faces, pats, recalls, joins, quote
#: targets and structured share/activity evidence into `source_details`;
#: revision 5 isolates per-room nickname observations, clears stale cross-group
#: nickname entries, and uses stable `uid` addressing.
PROJECTION_REVISION = 5
BATCH_ROWS = 256
BATCH_BYTES = 4 * 1024 * 1024
DDL = '''
CREATE TABLE IF NOT EXISTS wechat_rows(
    row_key BLOB PRIMARY KEY, message_id TEXT NOT NULL, disposition TEXT NOT NULL,
    data BLOB NOT NULL
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS wechat_row_message ON wechat_rows(message_id);
CREATE TABLE IF NOT EXISTS wechat_messages(
    message_id TEXT PRIMARY KEY, fingerprint BLOB NOT NULL, row_key BLOB NOT NULL REFERENCES wechat_rows(row_key)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS wechat_names(
    uid TEXT NOT NULL, field TEXT NOT NULL, observed INTEGER NOT NULL, evidence TEXT NOT NULL, value TEXT NOT NULL,
    PRIMARY KEY(uid,field,observed,evidence,value)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS wechat_publications(
    dataset_id TEXT PRIMARY KEY REFERENCES datasets(dataset_id) ON DELETE CASCADE, summary TEXT NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS wechat_attachments(
    row_key BLOB NOT NULL REFERENCES wechat_rows(row_key), role TEXT NOT NULL, status TEXT NOT NULL,
    digest TEXT NOT NULL, size INTEGER NOT NULL,
    PRIMARY KEY(row_key,role,status,digest)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS wechat_avatars(
    uid TEXT NOT NULL, observed INTEGER NOT NULL, evidence TEXT NOT NULL, digest TEXT NOT NULL,
    status TEXT NOT NULL, PRIMARY KEY(uid,observed,evidence,digest,status)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS wechat_dataset_avatars(
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id) ON DELETE CASCADE,
    uid TEXT NOT NULL, digest TEXT NOT NULL, PRIMARY KEY(dataset_id,uid)
) WITHOUT ROWID;
'''


def _hash(value):
    return sha256(dumps(value).encode('utf-8')).digest()


@dataclass(frozen=True)
class Record:
    message_id: str
    stamp: int | None
    row_key: bytes
    fingerprint: bytes
    raw: bytes
    uid: str
    seq: int

    @classmethod
    def read(cls, value, group, version):
        row = value['columns']
        server_id = server_key(row['server_id'])
        ident = server_id or f"l:{value['shard']}/{value['rowid']}"
        stamp = integer(row['create_time'])
        stamp = stamp if 0 < stamp <= MAX_TIME and type(row['create_time']) is int else None
        uid = stable_member(group.id, value['sender']) if value['sender'] else ''
        fingerprint = _hash([row['create_time'], row['sort_seq'], row['local_type'], value['sender'],
                             row['message_content'], row.get('compress_content'), row.get('source')])
        raw = dumps(dict(value, wechatVersion=version)).encode('utf-8')
        return cls(ident, stamp, sha256(raw).digest(), fingerprint, raw, uid, integer(row['sort_seq']))


def _coverage():
    return Counter(readableShards=0, absentShards=0, read=0, unplaced=0, stableIds=0)


def _attachment_facts(raw, group):
    _, _, detail, facts, _ = describe(raw, group.id)
    if 'media' in detail:
        return detail['media']['kind'], facts['resources'][0].md5
    return None


def _verify_attachments(group, matches, *, store=None, stopped):
    counts = Counter()
    for ident, role, path, stamp in group.attachments:
        if stopped():
            raise InterruptedError
        matched = matches.get(ident)
        if not matched or not matched[1]:
            counts['unbound'] += 1
            continue
        row_key, (kind, md5) = matched
        target = store.path.parent / 'wechat-media' if store else None
        status, digest, size = verify(path, stamp, kind, role, md5, destination=target, stopped=stopped)
        counts[status] += 1
        if store:
            with store.db:
                store.db.execute('INSERT OR IGNORE INTO wechat_attachments VALUES(?,?,?,?,?)',
                                 (row_key, role, status, digest, size))
    return dict(counts)


GROUP_AVATAR_UID = '__group__'


def _verify_avatars(group, observed_at, *, store=None, stopped):
    counts = Counter()
    target = store.path.parent / 'wechat-media' if store else None
    entries = list(group.avatars)
    if group.group_avatar is not None:
        g_source, g_path, g_stamp = group.group_avatar
        entries.append((GROUP_AVATAR_UID, g_source, g_path, g_stamp))
    for member, source, path, stamp in entries:
        if stopped():
            raise InterruptedError
        status, digest, _ = verify(path, stamp, 'avatar', 'original', destination=target, stopped=stopped)
        counts[status] += 1
        if store:
            uid = GROUP_AVATAR_UID if member == GROUP_AVATAR_UID else stable_member(group.id, member)
            with store.db:
                added = store.db.execute('INSERT OR IGNORE INTO wechat_avatars VALUES(?,?,?,?,?)',
                                         (uid, observed_at, source, digest, status)).rowcount
                if added and status == 'original':
                    store._advance()
    return dict(counts)


def preview(snapshot, group, start, end, *, stopped=lambda: False):
    counts = _coverage()
    diagnostics = Counter()
    first = last = None
    digest = sha256()
    expected_media = {ident for ident, *_ in group.attachments}
    media = {}
    for raw in records(snapshot, group, start, end, counts):
        if stopped():
            raise InterruptedError
        row = Record.read(raw, group, snapshot.version)
        digest.update(row.row_key)
        counts['read'] += 1
        counts['stableIds'] += row.message_id.startswith('s:')
        if row.stamp is None:
            counts['unplaced'] += 1
        else:
            first = min(first, row.stamp) if first is not None else row.stamp
            last = max(last, row.stamp) if last is not None else row.stamp
        diagnostics.update(describe(raw, group.id)[-1])
        if row.message_id in expected_media and row.message_id not in media and row.stamp is not None:
            media[row.message_id] = (row.row_key, _attachment_facts(raw, group))
    if not counts['readableShards']:
        raise SnapshotError(
            '已列出的分片中没有该群的消息表',
            evidence={'subReason': 'no_readable_shards', 'failureStage': 'preview',
                      'shardCount': len(snapshot.shards), 'absentShardCount': counts['absentShards']},
        )
    # Preview knows reference fields, but only projection can verify their targets.
    diagnostics['quotes'] = diagnostics.pop('quotes.unresolved', 0)
    return dict(counts, first=first, last=last, diagnostics=dict(diagnostics), receipt=digest.hexdigest(),
                attachments=_verify_attachments(group, media, stopped=stopped),
                avatars=_verify_avatars(group, snapshot.observed_at, stopped=stopped), wechatVersion=snapshot.version)


def _archive_key(snapshot):
    return PROVIDER + ':' + sha256(snapshot.account.encode()).hexdigest()


def _initialize(store):
    store.db.executescript(DDL)
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        current = store.db.execute("SELECT value FROM corpus_meta WHERE key='wechat_projection'").fetchone()
        if current is None or current[0] != str(PROJECTION_REVISION):
            store.db.execute('INSERT OR IGNORE INTO projection_pending SELECT mid FROM messages')
            store.db.execute("INSERT OR REPLACE INTO corpus_meta VALUES('wechat_projection',?)",
                             (str(PROJECTION_REVISION),))


def _observe_names(store, snapshot, group):
    by_uid = {}
    for member, field, value, evidence in group.profiles:
        uid = stable_member(group.id, member)
        by_uid.setdefault(uid, {})[field] = (value, evidence)
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        for uid, fields in by_uid.items():
            changed = False
            for field in ('groupNickname', 'wechatNickname'):
                if field in fields:
                    value, evidence = fields[field]
                    prev = store.db.execute(
                        'SELECT value FROM wechat_names WHERE uid=? AND field=? ORDER BY observed DESC,evidence DESC,value DESC LIMIT 1',
                        (uid, field),
                    ).fetchone()
                    if prev is None or prev[0] != value:
                        changed = True
                    # Replace stale observations (e.g. previous cross-group card pollution) with this clean observation.
                    store.db.execute('DELETE FROM wechat_names WHERE uid=? AND field=? AND observed<?',
                                     (uid, field, snapshot.observed_at))
                    store.db.execute('INSERT OR IGNORE INTO wechat_names VALUES(?,?,?,?,?)',
                                     (uid, field, snapshot.observed_at, evidence, value))
                else:
                    # Member no longer has a groupNickname in this room: clear stale value so fallback to wechatNickname works.
                    removed = store.db.execute('DELETE FROM wechat_names WHERE uid=? AND field=?', (uid, field)).rowcount
                    if removed:
                        changed = True
            if 'contactRemark' in fields:
                value, evidence = fields['contactRemark']
                store.db.execute('INSERT OR IGNORE INTO wechat_names VALUES(?,?,?,?,?)',
                                 (uid, 'contactRemark', snapshot.observed_at, evidence, value))
            if changed:
                store.db.execute(f'''INSERT OR IGNORE INTO projection_pending SELECT mid FROM messages
                    WHERE {alias_field('senderUid')}=?''', (uid,))


def _commit(store, batch, counts):
    compressor = zstandard.ZstdCompressor(level=3)

    def raws():
        for row in batch:
            previous = store.db.execute('SELECT fingerprint FROM wechat_messages WHERE message_id=?',
                                        (row.message_id,)).fetchone()
            if row.stamp is None:
                label = 'unplaced'
            elif previous is None:
                label = 'added'
            elif previous[0] == row.fingerprint:
                label = 'duplicates'
            else:
                label = 'conflicts'
            counts[label] += 1
            if not store.db.execute('SELECT 1 FROM wechat_rows WHERE row_key=?', (row.row_key,)).fetchone():
                store.db.execute('INSERT INTO wechat_rows VALUES(?,?,?,?)',
                                 (row.row_key, row.message_id, label, compressor.compress(row.raw)))
            if label == 'added':
                store.db.execute('INSERT INTO wechat_messages VALUES(?,?,?)',
                                 (row.message_id, row.fingerprint, row.row_key))
            if label in ('added', 'duplicates'):
                store.db.execute('INSERT OR IGNORE INTO wechat_run_matches VALUES(?)', (row.message_id,))
            if label == 'added':
                yield {'msgId': row.message_id, 'msgSeq': row.seq, 'msgTime': row.stamp,
                       'senderUid': row.uid, 'wechatRow': row.row_key.hex()}
            if row.message_id.startswith('s:'):
                counts['stableIdReceipts'] += 1

    # The iterator executes inside Corpus.ingest's BEGIN IMMEDIATE. An interrupted
    # transaction rolls back both its receipt and its normalized-message input.
    store.ingest(raws(), forward_failures=0)


def read_raw(corpus, key):
    value = corpus.db.execute('SELECT data FROM wechat_rows WHERE row_key=?', (bytes.fromhex(key),)).fetchone()[0]
    data = zstandard.ZstdDecompressor().decompress(value)
    if sha256(data).hexdigest() != key:
        raise ValueError('微信归档记录校验失败')
    return json.loads(data)


def _dataset_totals(store, dataset):
    return dict(store.db.execute('''SELECT v.kind,count(*) FROM datasets s JOIN dataset_messages d
        ON d.snapshot_id=s.snapshot_id JOIN message_versions v ON v.mvid=d.mvid
        WHERE s.dataset_id=? GROUP BY v.kind''', (dataset.dataset_id,)))


def _scope_evidence(store, dataset):
    return store.db.execute('''SELECT
        count(*) FILTER(WHERE v.is_system=0 AND COALESCE(json_extract(sender.value,'$.uid'),'')=''),
        count(*) FILTER(WHERE hit.mvid IS NOT NULL),
        count(*) FILTER(WHERE json_type(v.detail,'$.source_details.quote')='object' AND hit.mvid IS NULL)
        FROM datasets s JOIN dataset_messages d ON d.snapshot_id=s.snapshot_id
        JOIN message_versions v ON v.mvid=d.mvid JOIN senders sender ON sender.sender_id=v.sender_id
        LEFT JOIN messages target ON target.id=json_extract(v.detail,'$.source_details.quote.target')
        LEFT JOIN dataset_messages hit ON hit.snapshot_id=s.snapshot_id AND hit.mvid=target.current_mvid
        WHERE s.dataset_id=?''', (dataset.dataset_id,)).fetchone()


def acquire(root, snapshot, group, start, end, expected, *, stopped=lambda: False, progress=lambda *_: None):
    account = _archive_key(snapshot)
    path = corpus_path(root, corpus_id(account, group.id))
    counts = Counter(added=0, duplicates=0, conflicts=0, unplaced=0, stableIdReceipts=0)
    if stopped():
        raise InterruptedError
    path.parent.mkdir(parents=True, exist_ok=True)
    lease = Lease(path.parent / 'wechat.lock')
    if not lease.acquire():
        raise SnapshotError('该群归档正在写入，请稍后重试',
                            evidence={'subReason': 'archive_busy', 'failureStage': 'archive_write'})
    try:
        media_folder = path.parent / 'wechat-media'
        for scratch in media_folder.glob('pending-*.tmp'):
            scratch.unlink(missing_ok=True)
        coverage, digest = _coverage(), sha256()
        snapshot.check()
        with Corpus(path, account=account, group=group.id, name=group.name, provider=PROVIDER) as store:
            _initialize(store)
            store.db.execute('PRAGMA temp_store=FILE')
            store.db.execute('CREATE TEMP TABLE wechat_run_matches(message_id TEXT PRIMARY KEY) WITHOUT ROWID')
            batch, size = [], 0
            for raw in records(snapshot, group, start, end, coverage):
                if stopped():
                    raise InterruptedError
                row = Record.read(raw, group, snapshot.version)
                digest.update(row.row_key)
                if batch and (len(batch) >= BATCH_ROWS or size + len(row.raw) > BATCH_BYTES):
                    _commit(store, batch, counts)
                    progress('archive', coverage['read'])
                    batch, size = [], 0
                batch.append(row)
                size += len(row.raw)
                coverage['read'] += 1
            if digest.hexdigest() != expected['receipt'] or coverage['read'] != expected['read']:
                raise SnapshotError('分片记录与预览不一致，请重新读取并预览', reason='changed',
                                    evidence={'subReason': 'snapshot_changed', 'failureStage': 'reconcile'})
            if stopped():
                raise InterruptedError
            if batch:
                _commit(store, batch, counts)
            if coverage['read'] != sum(counts[key] for key in ('added', 'duplicates', 'conflicts', 'unplaced')):
                raise ArchiveReconcileError(
                    '微信来源对账失败',
                    evidence={'subReason': 'reconciliation_failed', 'failureStage': 'reconcile'},
                )
            media = {}
            for ident in {ident for ident, *_ in group.attachments}:
                indexed = store.db.execute('''SELECT c.row_key FROM wechat_run_matches r
                    JOIN wechat_messages c USING(message_id) WHERE r.message_id=?''', (ident,)).fetchone()
                if indexed:
                    key = indexed[0]
                    media[ident] = (key, _attachment_facts(read_raw(store, key.hex()), group))
            attachment_counts = _verify_attachments(group, media, store=store, stopped=stopped)
            avatar_counts = _verify_avatars(group, snapshot.observed_at, store=store, stopped=stopped)
            _observe_names(store, snapshot, group)
            progress('project', 0)
            store.project(should_stop=stopped, progress=lambda count: progress('project', count))
            if stopped():
                raise InterruptedError
            progress('freeze', coverage['read'])
            dataset = store.freeze(start * 1000, end * 1000 + 999, group.name)
            messages = _dataset_totals(store, dataset)
            matched = store.db.execute('SELECT count(*) FROM wechat_run_matches').fetchone()[0]
            if matched > sum(messages.values()):
                raise ArchiveReconcileError(
                    '微信归档范围对账失败',
                    evidence={'subReason': 'reconciliation_failed', 'failureStage': 'reconcile'},
                )
            unknown, quote_hits, quote_gaps = _scope_evidence(store, dataset)
            export = open_export(root, dataset.as_dict())
            session = AnalysisSession(export, identity_index(export), fingerprint(dataset.as_dict()))
            filtered = session.preprocessing.messages({}, {})
            exclusion = filtered.stats.as_dict()
            result = dict(counts, read=coverage['read'], archived=sum(messages.values()),
                          matchedInRange=matched, priorOnly=sum(messages.values()) - matched,
                          archivedSystem=messages.get('system', 0), analyzed=exclusion['kept'],
                          excluded=exclusion['droppedTotal'], exclusions=exclusion['dropped'],
                          excludedUnknownSender=unknown, quotesResolvedInRange=quote_hits,
                          quotesOutsideOrMissing=quote_gaps,
                          diagnostics=expected['diagnostics'], attachments=attachment_counts, avatars=avatar_counts,
                          dataset=dataset.as_dict(), groupName=group.name,
                          wechatVersion=snapshot.version)
            with store.db:
                store.db.execute('''INSERT OR IGNORE INTO wechat_dataset_avatars
                    SELECT ?, uid, digest FROM (SELECT uid,digest,
                    row_number() OVER (PARTITION BY uid ORDER BY observed DESC,evidence DESC,digest DESC) rank
                    FROM wechat_avatars WHERE status='original') WHERE rank=1''', (dataset.dataset_id,))
                store.db.execute('INSERT OR REPLACE INTO wechat_publications VALUES(?,?)',
                                 (dataset.dataset_id, dumps(result)))
                store.db.execute('INSERT OR IGNORE INTO dataset_pins(owner,dataset_id) VALUES(?,?)',
                                 ('wechat-' + dataset.dataset_id, dataset.dataset_id))
            return result
    finally:
        lease.release()


def _encode_archived_avatar(corpus_path, digest):
    from ..deliver.assets import AVATAR_MAX_BYTES, _encode_image
    from ..media.local import read_image

    try:
        data = read_image(corpus_path.parent / 'wechat-media' / (digest + '.bin'))
        if sha256(data).hexdigest() == digest and (encoded := _encode_image(data)):
            if len(encoded[0]) <= AVATAR_MAX_BYTES:
                return encoded[0]
    except (OSError, ValueError):
        return None
    return None


def report_avatars(export, wanted):
    """Yield only member avatars bound to this frozen dataset and its visible members."""
    reference = export.meta.raw['dataset']
    path = export.messages.path
    with Corpus(path, readonly=True) as store:
        for uid, digest in store.db.execute('SELECT uid,digest FROM wechat_dataset_avatars WHERE dataset_id=?',
                                           (reference['datasetId'],)):
            if uid == GROUP_AVATAR_UID:
                continue
            pid = 'uid:' + uid
            if pid not in wanted:
                continue
            if encoded := _encode_archived_avatar(path, digest):
                yield pid, encoded


def report_group_avatar(export):
    """Return encoded WebP group avatar bound to this frozen dataset, if available."""
    reference = export.meta.raw['dataset']
    return archive_group_avatar(export.messages.path, reference['datasetId'])


def archive_group_avatar(corpus_path, dataset_id=None):
    """Return encoded WebP group avatar for a corpus/dataset, if archived."""
    path = Path(corpus_path)
    with Corpus(path, readonly=True) as store:
        row = None
        if dataset_id:
            row = store.db.execute(
                'SELECT digest FROM wechat_dataset_avatars WHERE dataset_id=? AND uid=?',
                (dataset_id, GROUP_AVATAR_UID),
            ).fetchone()
        if row is None:
            row = store.db.execute(
                "SELECT digest FROM wechat_avatars WHERE uid=? AND status='original' ORDER BY observed DESC LIMIT 1",
                (GROUP_AVATAR_UID,),
            ).fetchone()
        if row is None:
            return None
        return _encode_archived_avatar(path, row[0])
