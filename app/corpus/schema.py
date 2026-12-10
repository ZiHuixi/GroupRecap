"""Single-database atomicity for raw pages, facts and capture checkpoints."""

from .codec import SCALARS

SCHEMA_VERSION = 1

NAME_KEYS = ('senderUid', 'senderUin')
NATIVE_NAME = "coalesce(nullif(json_extract(native_sender,'$.sendMemberName'),''),json_extract(native_sender,'$.sendNickName'),'')"


def alias_field(key):
    return f"CAST(json_extract(native_sender,'$.{key}') AS TEXT)"


DDL = '''
CREATE TABLE IF NOT EXISTS corpus_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS capture_tasks(id TEXT PRIMARY KEY, spec TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS segments(
    id INTEGER PRIMARY KEY, task_id TEXT NOT NULL REFERENCES capture_tasks(id),
    start INTEGER NOT NULL, end INTEGER NOT NULL, cursor INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending', error TEXT NOT NULL DEFAULT '', pages INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS capture_segments ON segments(task_id,status,start);
CREATE TABLE IF NOT EXISTS capture_checks(
    segment_id INTEGER PRIMARY KEY REFERENCES segments(id) ON DELETE CASCADE,
    edges INTEGER NOT NULL DEFAULT 0, reusable INTEGER NOT NULL DEFAULT 0,
    reused INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS capture_probes(
    task_id TEXT NOT NULL REFERENCES capture_tasks(id) ON DELETE CASCADE,
    before_seq INTEGER NOT NULL, after_seq INTEGER NOT NULL,
    PRIMARY KEY(task_id,before_seq,after_seq));
CREATE TABLE IF NOT EXISTS capture_shared_probes(
    task_id TEXT NOT NULL, before_seq INTEGER NOT NULL, after_seq INTEGER NOT NULL,
    PRIMARY KEY(task_id,before_seq,after_seq),
    FOREIGN KEY(task_id,before_seq,after_seq) REFERENCES capture_probes(task_id,before_seq,after_seq) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS capture_probe_attempts(
    attempt_id INTEGER PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES capture_tasks(id) ON DELETE CASCADE,
    before_seq INTEGER NOT NULL, after_seq INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS capture_probe_attempt_task ON capture_probe_attempts(task_id);
CREATE TABLE IF NOT EXISTS raw_blocks(
    block_id INTEGER PRIMARY KEY, payload BLOB NOT NULL, raw_bytes INTEGER NOT NULL, sha256 BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS raw_records(
    raw_id INTEGER PRIMARY KEY, block_id INTEGER NOT NULL REFERENCES raw_blocks,
    byte_offset INTEGER NOT NULL, byte_length INTEGER NOT NULL, sha256 BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS senders(
    sender_id INTEGER PRIMARY KEY, value TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS message_bodies(
    body_id INTEGER PRIMARY KEY, body_hash BLOB NOT NULL, original_text TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS body_hashes ON message_bodies(body_hash);
CREATE VIRTUAL TABLE IF NOT EXISTS body_fts USING fts5(
    original_text,content='message_bodies',content_rowid='body_id',tokenize='trigram case_sensitive 1');
CREATE TRIGGER IF NOT EXISTS body_insert AFTER INSERT ON message_bodies BEGIN
    INSERT INTO body_fts(rowid,original_text) VALUES(new.body_id,new.original_text);
END;
CREATE TABLE IF NOT EXISTS messages(
    mid INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, seq INTEGER NOT NULL, ts INTEGER NOT NULL,
    client_seq TEXT NOT NULL, native_sender TEXT NOT NULL, current_mvid INTEGER);
CREATE INDEX IF NOT EXISTS times ON messages(ts,seq,length(id),id);
CREATE INDEX IF NOT EXISTS seqs ON messages(seq);
CREATE INDEX IF NOT EXISTS client_seqs ON messages(client_seq);
CREATE TABLE IF NOT EXISTS projection_pending(mid INTEGER PRIMARY KEY REFERENCES messages);
CREATE TABLE IF NOT EXISTS projection_dependencies(
    kind TEXT NOT NULL, key TEXT NOT NULL, mid INTEGER NOT NULL REFERENCES messages,
    PRIMARY KEY(kind,key,mid)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS projection_dependencies_by_message ON projection_dependencies(mid);
CREATE TABLE IF NOT EXISTS projection_warnings(mid INTEGER PRIMARY KEY REFERENCES messages, counts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS projection_totals(kind TEXT PRIMARY KEY, count INTEGER NOT NULL) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS raw_observations(
    mid INTEGER PRIMARY KEY REFERENCES messages,raw_id INTEGER NOT NULL REFERENCES raw_records,
    raw_hash BLOB NOT NULL,media TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS message_versions(
    mvid INTEGER PRIMARY KEY, mid INTEGER NOT NULL REFERENCES messages,
    valid_from INTEGER NOT NULL, valid_to INTEGER, raw_id INTEGER NOT NULL REFERENCES raw_records,
    raw_hash BLOB NOT NULL, body_id INTEGER REFERENCES message_bodies,
    sender_id INTEGER REFERENCES senders, kind TEXT, detail TEXT, semantic_hash BLOB,
    forward_failures INTEGER NOT NULL DEFAULT -1,
    __SCALARS__);
CREATE UNIQUE INDEX IF NOT EXISTS one_current_version ON message_versions(mid) WHERE valid_to IS NULL;
CREATE INDEX IF NOT EXISTS pending_forward_versions ON message_versions(mid)
    WHERE valid_to IS NULL AND forward_failures<>0;
CREATE INDEX IF NOT EXISTS message_version_ids ON message_versions(mid,mvid);
CREATE INDEX IF NOT EXISTS version_bodies ON message_versions(body_id,mid,valid_from,valid_to);
CREATE INDEX IF NOT EXISTS version_senders ON message_versions(sender_id,mid,valid_from,valid_to);
CREATE TABLE IF NOT EXISTS media_occurrences(
    mvid INTEGER NOT NULL REFERENCES message_versions, element_no INTEGER NOT NULL,
    resource_key TEXT NOT NULL, kind TEXT NOT NULL, native TEXT NOT NULL,
    PRIMARY KEY(mvid,element_no));
CREATE INDEX IF NOT EXISTS media_keys ON media_occurrences(resource_key,mvid);
CREATE TABLE IF NOT EXISTS datasets(
    snapshot_id INTEGER PRIMARY KEY, dataset_id TEXT NOT NULL UNIQUE, revision INTEGER NOT NULL, start_ms INTEGER NOT NULL,
    end_ms INTEGER NOT NULL, created INTEGER NOT NULL, name TEXT NOT NULL, diagnostics TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS dataset_revisions ON datasets(revision,start_ms,end_ms,name,diagnostics);
CREATE TABLE IF NOT EXISTS dataset_messages(
    snapshot_id INTEGER NOT NULL REFERENCES datasets, ordinal INTEGER NOT NULL,
    mvid INTEGER NOT NULL REFERENCES message_versions,
    PRIMARY KEY(snapshot_id,ordinal)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS snapshot_versions ON dataset_messages(snapshot_id,mvid);
CREATE TABLE IF NOT EXISTS dataset_pins(
    owner TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id));
CREATE TABLE IF NOT EXISTS message_scopes(
    scope_id INTEGER PRIMARY KEY, signature TEXT UNIQUE, dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
    metadata TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS scoped_messages(
    scope_id INTEGER NOT NULL REFERENCES message_scopes ON DELETE CASCADE,
    ordinal INTEGER NOT NULL, source_ordinal INTEGER NOT NULL, mvid INTEGER NOT NULL REFERENCES message_versions,
    PRIMARY KEY(scope_id,ordinal)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS scoped_versions ON scoped_messages(scope_id,mvid);
'''.replace('__SCALARS__', ',\n    '.join(key+' '+kind for key,kind in SCALARS.items()))

DDL += ''.join(f"""
    CREATE INDEX IF NOT EXISTS names_by_{key} ON messages({alias_field(key)},ts,seq,length(id),id)
        WHERE {NATIVE_NAME}<>'';
""" for key in NAME_KEYS)
