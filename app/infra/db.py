# -*- coding: utf-8 -*-
"""SQLite stores local settings, private configuration and report metadata.

Analysis facts and editable plans have their own files. The report list uses a
small index written at publication, without reading older snapshots. Connections
are scoped to one operation and use WAL for concurrent local requests.
"""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence


DATABASE_FORMAT = 1

STORAGE_RECORDS = {
    'aiImageCache': 'ai_image_cache',
    'aiUsage': 'ai_requests',
}


_SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_manual_packages (id TEXT PRIMARY KEY, report_id TEXT NOT NULL, template TEXT NOT NULL, value TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS ai_jobs (id TEXT PRIMARY KEY, report_id TEXT NOT NULL, template TEXT NOT NULL, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ai_job_units (job_id TEXT NOT NULL, id INTEGER NOT NULL, value TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued', kind TEXT NOT NULL DEFAULT 'copy', revision INTEGER NOT NULL DEFAULT 0,
    slots INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(job_id,id));
CREATE TABLE IF NOT EXISTS ai_image_cache (id TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS lexicon (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id   TEXT NOT NULL DEFAULT '',
    word       TEXT NOT NULL,
    kind       TEXT NOT NULL DEFAULT 'word',   -- word | merge | split | ban
    weight     INTEGER NOT NULL DEFAULT 1000,
    payload    TEXT NOT NULL DEFAULT '{}',
    created_ts INTEGER NOT NULL DEFAULT 0,
    UNIQUE(group_id, word, kind)
);
CREATE INDEX IF NOT EXISTS idx_lexicon_group ON lexicon(group_id, kind);

-- Private operational values omitted from shareable snapshots, never facts.
CREATE TABLE IF NOT EXISTS analysis_configs (
    analysis_id TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS analysis_summaries (
    analysis_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, value TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_analysis_summaries_order ON analysis_summaries(created_at DESC, analysis_id DESC);
CREATE TABLE IF NOT EXISTS analysis_review_headers (
    analysis_id TEXT PRIMARY KEY, revision TEXT NOT NULL, value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS analysis_exports (
    export_id TEXT PRIMARY KEY,
    analysis_id TEXT NOT NULL,
    value TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_analysis_exports ON analysis_exports(analysis_id);
CREATE TABLE IF NOT EXISTS analysis_inputs (
    analysis_id TEXT PRIMARY KEY,
    upload_id TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_analysis_inputs ON analysis_inputs(upload_id);
CREATE TABLE IF NOT EXISTS ai_requests (
    request_id TEXT PRIMARY KEY,
    analysis_id TEXT NOT NULL,
    value TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ai_requests_analysis ON ai_requests(analysis_id);
CREATE INDEX IF NOT EXISTS idx_ai_requests_job ON ai_requests(json_extract(value,'$.jobId'));
"""


class Database:
    """一个数据目录对应一个库。"""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------ 连接
    @contextmanager
    def connect(self, *, configure=True) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=15.0, isolation_level=None)
        try:
            conn.row_factory = sqlite3.Row
            if configure:
                self._configure(conn)
            yield conn
        finally:
            conn.close()

    @staticmethod
    def _configure(conn):
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")

    def storage_usage(self):
        with self.connect() as conn:
            return {
                'freeBytes': conn.execute('PRAGMA freelist_count').fetchone()[0]
                * conn.execute('PRAGMA page_size').fetchone()[0],
                'records': {key: conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
                            for key, table in STORAGE_RECORDS.items()},
            }

    def maintain_storage(self, action):
        with self.connect() as conn:
            if action in STORAGE_RECORDS:
                table = STORAGE_RECORDS[action]
                return conn.execute(f'DELETE FROM {table}').rowcount
            if action != 'compact':
                raise ValueError('未知的数据库维护操作')
            conn.execute('VACUUM')
            busy, _, _ = conn.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()
            if busy:
                raise sqlite3.OperationalError('database checkpoint busy')
            return 0

    @staticmethod
    def _check_format(conn):
        version = conn.execute('PRAGMA user_version').fetchone()[0]
        if not 0 <= version <= DATABASE_FORMAT:
            raise ValueError(f'本地设置和报告索引需要更新版本的 GroupRecap（格式 {version}）')

    def initialize(self) -> None:
        with self.connect(configure=False) as conn:
            self._check_format(conn)
            self._configure(conn)
            conn.execute('BEGIN IMMEDIATE')
            self._check_format(conn)
            statement = ''
            for line in _SCHEMA.splitlines(keepends=True):
                statement += line
                if sqlite3.complete_statement(statement):
                    conn.execute(statement)
                    statement = ''
            # Extend the operational queue created by early development builds.
            columns = {r['name'] for r in conn.execute('PRAGMA table_info(ai_job_units)')}
            for name, declaration in (('status', "TEXT NOT NULL DEFAULT 'queued'"), ('kind', "TEXT NOT NULL DEFAULT 'copy'"),
                                      ('revision', 'INTEGER NOT NULL DEFAULT 0'), ('slots', 'INTEGER NOT NULL DEFAULT 0')):
                if name not in columns:
                    conn.execute('ALTER TABLE ai_job_units ADD COLUMN '+name+' '+declaration)
            if not {'status', 'kind', 'revision', 'slots'} <= columns:
                conn.execute("UPDATE ai_job_units SET status=json_extract(value,'$.status'), kind=json_extract(value,'$.kind'), "
                             "revision=COALESCE(json_extract(value,'$.revision'),0), slots=COALESCE(json_array_length(value,'$.tasks'),0)")
            conn.execute('CREATE INDEX IF NOT EXISTS idx_ai_units_progress ON ai_job_units(job_id,kind,status,revision)')
            conn.execute(f'PRAGMA user_version={DATABASE_FORMAT}')
            conn.commit()

    def save_ai_manual(self, value):
        with self.connect() as conn:
            conn.execute('INSERT INTO ai_manual_packages VALUES(?,?,?,?)',
                         (value['id'], value['report_id'], value['template'], json.dumps(value, ensure_ascii=False)))

    def get_ai_manual(self, package_id):
        with self.connect() as conn:
            row = conn.execute('SELECT value FROM ai_manual_packages WHERE id=?', (package_id,)).fetchone()
        return json.loads(row['value']) if row else None

    def latest_ai_manual(self, report_id, template, mode='batch', scope='group', member=''):
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM ai_manual_packages WHERE report_id=? AND template=? AND json_extract(value,'$.mode')=? "
                               "AND (?='batch' OR (json_extract(value,'$.scope')=? AND json_extract(value,'$.member')=?)) ORDER BY rowid DESC LIMIT 1",
                               (report_id, template, mode, mode, scope, member)).fetchone()
        return json.loads(row['value']) if row else None

    def save_ai_job(self, value, *, units=()):
        with self.connect() as conn, conn:
            if units:
                conn.execute('BEGIN IMMEDIATE')
            conn.execute("INSERT INTO ai_jobs VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET value=excluded.value",
                         (value['id'], value['report_id'], value['template'], json.dumps(value, ensure_ascii=False)))
            for unit in units:
                self._write_ai_unit(conn, value['id'], unit)

    def get_ai_job(self, job_id):
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM ai_jobs WHERE id=?", (job_id,)).fetchone()
        return json.loads(row['value']) if row else None

    def list_ai_jobs(self):
        with self.connect() as conn:
            rows = conn.execute("SELECT value FROM ai_jobs ORDER BY rowid DESC").fetchall()
        return [json.loads(r['value']) for r in rows]

    @staticmethod
    def _ai_unit_values(job_id, unit):
        return (job_id, unit['id'], json.dumps(unit, ensure_ascii=False), unit['status'], unit['kind'], unit.get('revision', 0), len(unit.get('tasks', [])))

    def create_ai_job(self, value, units):
        with self.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            try:
                conn.execute('INSERT INTO ai_jobs VALUES(?,?,?,?)',
                             (value['id'], value['report_id'], value['template'], json.dumps(value, ensure_ascii=False)))
                conn.executemany('INSERT INTO ai_job_units(job_id,id,value,status,kind,revision,slots) VALUES(?,?,?,?,?,?,?)',
                                 [self._ai_unit_values(value['id'], unit) for unit in units])
                conn.execute('COMMIT')
            except Exception:
                conn.execute('ROLLBACK')
                raise

    def save_ai_unit(self, job_id, unit):
        with self.connect() as conn:
            self._write_ai_unit(conn, job_id, unit)

    def _write_ai_unit(self, conn, job_id, unit):
        conn.execute("INSERT INTO ai_job_units(job_id,id,value,status,kind,revision,slots) VALUES(?,?,?,?,?,?,?) "
                     "ON CONFLICT(job_id,id) DO UPDATE SET value=excluded.value,status=excluded.status,kind=excluded.kind,revision=excluded.revision,slots=excluded.slots",
                     self._ai_unit_values(job_id, unit))

    def ai_units(self, job_id, *, kind=None):
        query = 'SELECT value FROM ai_job_units WHERE job_id=?'
        if kind is not None:
            query += ' AND kind=?'
        with self.connect() as conn:
            rows = conn.execute(query + ' ORDER BY id', (job_id,) if kind is None else (job_id, kind)).fetchall()
        return [json.loads(r['value']) for r in rows]

    def ai_unit_summaries(self, job_id):
        with self.connect() as conn:
            rows = conn.execute('SELECT id,kind,status,revision,slots FROM ai_job_units WHERE job_id=? ORDER BY id', (job_id,)).fetchall()
        return [dict(r) for r in rows]

    def ai_finished_units(self, job_id, after):
        with self.connect() as conn:
            rows = conn.execute("SELECT value FROM ai_job_units WHERE job_id=? AND kind='copy' AND status='success' AND revision>? ORDER BY id",
                                (job_id, after)).fetchall()
        return [json.loads(r['value']) for r in rows]

    def get_ai_image(self, cache_id):
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM ai_image_cache WHERE id=?", (cache_id,)).fetchone()
        return json.loads(row['value']) if row else None

    def get_ai_images(self, cache_ids):
        with self.connect() as conn:
            rows = conn.execute('SELECT id,value FROM ai_image_cache WHERE id IN (SELECT value FROM json_each(?))',
                                (json.dumps(list(cache_ids)),)).fetchall()
        return {r['id']: json.loads(r['value']) for r in rows}

    def save_ai_image(self, cache_id, value):
        with self.connect() as conn:
            conn.execute("INSERT INTO ai_image_cache VALUES(?,?) ON CONFLICT(id) DO UPDATE SET value=excluded.value",
                         (cache_id, json.dumps(value, ensure_ascii=False)))

    # ------------------------------------------------------------ lexicon
    def add_lexicon(
        self,
        word: str,
        *,
        group_id: str = "",
        kind: str = "word",
        weight: int = 1000,
        payload: Optional[Dict[str, Any]] = None,
    ) -> int:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO lexicon(group_id, word, kind, weight, payload, created_ts)
                VALUES(?, ?, ?, ?, ?, ?)
                ON CONFLICT(group_id, word, kind) DO UPDATE SET
                    weight=excluded.weight, payload=excluded.payload
                """,
                (
                    group_id,
                    word,
                    kind,
                    int(weight),
                    json.dumps(payload or {}, ensure_ascii=False),
                    int(time.time()),
                ),
            )
            row = conn.execute(
                "SELECT id FROM lexicon WHERE group_id=? AND word=? AND kind=?",
                (group_id, word, kind),
            ).fetchone()
        return int(row["id"])

    def list_lexicon(self, group_id: str = "", kind: Optional[str] = None) -> List[Dict[str, Any]]:
        sql = "SELECT * FROM lexicon WHERE group_id=?"
        args: List[Any] = [group_id]
        if kind:
            sql += " AND kind=?"
            args.append(kind)
        sql += " ORDER BY created_ts DESC, id DESC"
        with self.connect() as conn:
            rows = conn.execute(sql, args).fetchall()
        out: List[Dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            try:
                item["payload"] = json.loads(item.get("payload") or "{}")
            except json.JSONDecodeError:
                item["payload"] = {}
            out.append(item)
        return out

    def remove_lexicon(self, entry_id: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM lexicon WHERE id=?", (int(entry_id),))
        return cur.rowcount > 0

    def words_of(self, group_id: str = "", kind: str = "word") -> List[str]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT word FROM lexicon WHERE group_id=? AND kind=? ORDER BY id",
                (group_id, kind),
            ).fetchall()
        return [row["word"] for row in rows]

    # ------------------------------------------------------------ meta
    def set_setting(self, key: str, value: Any) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO meta(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value, ensure_ascii=False)),
            )

    def get_setting(self, key: str, default: Any = None) -> Any:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        if not row:
            return default
        try:
            return json.loads(row["value"])
        except json.JSONDecodeError:
            return default

    def all_settings(self) -> Dict[str, Any]:
        with self.connect() as conn:
            rows = conn.execute("SELECT key, value FROM meta").fetchall()
        out: Dict[str, Any] = {}
        for row in rows:
            try:
                out[row["key"]] = json.loads(row["value"])
            except json.JSONDecodeError:
                out[row["key"]] = row["value"]
        return out

    def save_ai_request(self, record: Dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute("INSERT INTO ai_requests(request_id, analysis_id, value) VALUES(?, ?, ?) "
                         "ON CONFLICT(request_id) DO UPDATE SET value=excluded.value",
                         (record["id"], record["analysisId"], json.dumps(record, ensure_ascii=False, allow_nan=False)))

    def list_ai_requests(self, analysis_id=None, limit=200) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT value FROM ai_requests " + ("WHERE analysis_id=? " if analysis_id else "") +
                                "ORDER BY rowid DESC LIMIT ?", ((analysis_id, limit) if analysis_id else (limit,))).fetchall()
        return [json.loads(row["value"]) for row in rows]

    def ai_usage_page(self, analysis_id, limit, offset):
        where = " WHERE analysis_id=?" if analysis_id else ""
        params = (analysis_id,) if analysis_id else ()
        with self.connect() as conn:
            conn.execute("BEGIN")
            totals = conn.execute("""
                SELECT COALESCE(json_extract(value, '$.pricing.currency'), 'USD') AS currency,
                       count(*) AS requests, count(*) - count(charge) AS incomplete,
                       COALESCE(sum(charge), 0) AS cost, COALESCE(sum(baseline), 0) AS baseline,
                       COALESCE(sum(input), 0) AS input, COALESCE(sum(output), 0) AS output,
                       COALESCE(sum(cacheRead), 0) AS cacheRead, COALESCE(sum(cacheWrite), 0) AS cacheWrite,
                       count(*) - count(input) AS missingUsage,
                       count(*) - count(cacheRead) AS missingCacheRead,
                       count(*) - count(cacheWrite) AS missingCacheWrite
                FROM (
                    SELECT value, json_extract(value, '$.cost.total') AS charge,
                           json_extract(value, '$.cost.baseline') AS baseline,
                           json_extract(value, '$.usage.input') AS input,
                           json_extract(value, '$.usage.output') AS output,
                           json_extract(value, '$.usage.cacheRead') AS cacheRead,
                           json_extract(value, '$.usage.cacheWrite') AS cacheWrite
                    FROM ai_requests""" + where + ") GROUP BY currency", params).fetchall()
            rows = conn.execute("SELECT value FROM ai_requests" + where +
                                " ORDER BY rowid DESC LIMIT ? OFFSET ?", (*params, limit, offset)).fetchall()
        return [json.loads(row["value"]) for row in rows], [dict(row) for row in totals]
    def list_ai_job_requests(self, job_id):
        with self.connect() as conn:
            rows = conn.execute("SELECT value FROM ai_requests WHERE json_extract(value,'$.jobId')=? ORDER BY rowid", (job_id,)).fetchall()
        return [json.loads(row['value']) for row in rows]

    def ai_job_request_durations(self, job_id):
        with self.connect() as conn:
            rows = conn.execute("""
                SELECT json_extract(value,'$.unitId'), json_extract(value,'$.durationSeconds')
                FROM ai_requests WHERE json_extract(value,'$.jobId')=?
                AND json_extract(value,'$.status') IN ('success','partial_output')
                ORDER BY rowid
            """, (job_id,)).fetchall()
        return {unit_id: seconds for unit_id, seconds in rows}

    def save_analysis_config(self, analysis_id: str, value: Dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute("INSERT INTO analysis_configs(analysis_id, value) VALUES(?, ?)",
                         (analysis_id, json.dumps(value, ensure_ascii=False, allow_nan=False)))

    def get_analysis_config(self, analysis_id: str) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM analysis_configs WHERE analysis_id=?", (analysis_id,)).fetchone()
        return json.loads(row["value"]) if row else None

    def delete_analysis_config(self, analysis_id: str) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM analysis_configs WHERE analysis_id=?", (analysis_id,))
            conn.execute("DELETE FROM analysis_review_headers WHERE analysis_id=?", (analysis_id,))

    def save_analysis_summary(self, analysis):
        from .report_versions import analysis_versions
        from .. import providers

        value = {key: analysis[key] for key in ('group', 'privacy', 'addressing')}
        prov = (analysis.get('provenance') or {}).get('provider')
        if not prov:
            gid = str((analysis.get('group') or {}).get('id') or '')
            prov = 'wechat' if gid.endswith('@chatroom') or analysis.get('addressing') == 'uid' else 'napcat'
        spec = providers.get(prov)
        value['provider'] = spec.id
        value['providerName'] = spec.display_name
        value["versions"] = analysis_versions(analysis)
        with self.connect() as conn:
            conn.execute('INSERT INTO analysis_summaries (analysis_id, created_at, value) VALUES (?, ?, ?)',
                         (analysis['analysisId'], analysis['createdAt'],
                          json.dumps(value, ensure_ascii=False, allow_nan=False)))

    def get_report_versions(self, analysis_id):
        with self.connect() as conn:
            row = conn.execute("SELECT json_extract(value, '$.versions') FROM analysis_summaries WHERE analysis_id=?",
                               (analysis_id,)).fetchone()
        return json.loads(row[0]) if row and row[0] else {}

    def save_plan_versions(self, analysis_id, versions):
        with self.connect() as conn:
            conn.execute("""UPDATE analysis_summaries SET value=json_set(
                value, '$.versions', json_patch(COALESCE(json_extract(value, '$.versions'), '{}'), json(?)))
                WHERE analysis_id=?""", (json.dumps({"plan": versions}), analysis_id))

    @contextmanager
    def analysis_summaries(self):
        with self.connect() as conn:
            yield conn.execute('SELECT analysis_id, created_at, value FROM analysis_summaries '
                               'ORDER BY created_at DESC, analysis_id DESC')

    def has_analysis_summary(self, analysis_id):
        with self.connect() as conn:
            return conn.execute('SELECT 1 FROM analysis_summaries WHERE analysis_id=?', (analysis_id,)).fetchone() is not None

    def delete_analysis_summary(self, analysis_id):
        with self.connect() as conn:
            conn.execute('DELETE FROM analysis_summaries WHERE analysis_id=?', (analysis_id,))

    def save_review_header(self, analysis_id, revision, value):
        with self.connect() as conn:
            conn.execute('INSERT OR REPLACE INTO analysis_review_headers VALUES(?,?,?)',
                (analysis_id,json.dumps(revision),json.dumps(value,ensure_ascii=False,allow_nan=False)))

    def get_review_header(self, analysis_id, revision):
        with self.connect() as conn:
            row = conn.execute('SELECT revision,value FROM analysis_review_headers WHERE analysis_id=?',(analysis_id,)).fetchone()
        return json.loads(row['value']) if row and json.loads(row['revision'])==list(revision) else None

    def save_analysis_export(self, record: Dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute("INSERT INTO analysis_exports(export_id, analysis_id, value) VALUES(?, ?, ?)",
                         (record["exportId"], record["analysisId"], json.dumps(record, ensure_ascii=False, allow_nan=False)))

    def list_analysis_exports(self, analysis_id: str | None = None) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            if analysis_id is None:
                rows = conn.execute("SELECT value FROM analysis_exports ORDER BY rowid DESC").fetchall()
            else:
                rows = conn.execute("SELECT value FROM analysis_exports WHERE analysis_id=? ORDER BY rowid DESC", (analysis_id,)).fetchall()
        return [json.loads(row["value"]) for row in rows]

    def reserve_analysis_input(self, analysis_id: str, upload_id: str) -> None:
        with self.connect() as conn:
            conn.execute("INSERT INTO analysis_inputs(analysis_id, upload_id) VALUES(?, ?) ON CONFLICT(analysis_id) DO NOTHING",
                         (analysis_id, upload_id))

    def release_analysis_input(self, analysis_id: str) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM analysis_inputs WHERE analysis_id=?", (analysis_id,))

    def analysis_input_references(self, upload_id: str, *, excluding: str = '') -> int:
        with self.connect() as conn:
            return conn.execute('SELECT COUNT(*) FROM analysis_inputs WHERE upload_id=? AND analysis_id<>?',
                                (upload_id, excluding)).fetchone()[0]

    def analysis_input(self, analysis_id):
        with self.connect() as conn:
            row = conn.execute('SELECT upload_id FROM analysis_inputs WHERE analysis_id=?', (analysis_id,)).fetchone()
        return row[0] if row else None

    def delete_report_metadata(self, analysis_id):
        with self.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            try:
                conn.execute('DELETE FROM ai_job_units WHERE job_id IN (SELECT id FROM ai_jobs WHERE report_id=?)',
                             (analysis_id,))
                for table in ('ai_jobs', 'ai_manual_packages'):
                    conn.execute(f'DELETE FROM {table} WHERE report_id=?', (analysis_id,))
                for table in ('analysis_review_headers', 'analysis_configs', 'analysis_exports',
                              'analysis_summaries', 'analysis_inputs'):
                    conn.execute(f'DELETE FROM {table} WHERE analysis_id=?', (analysis_id,))
                conn.execute('COMMIT')
            except Exception:
                conn.execute('ROLLBACK')
                raise

    def delete_analysis_exports(self, analysis_id: str) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM analysis_exports WHERE analysis_id=?", (analysis_id,))

    def delete_export_records(self, export_ids) -> None:
        with self.connect() as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            conn.executemany('DELETE FROM analysis_exports WHERE export_id=?', ((key,) for key in export_ids))


_DB: Optional[Database] = None


def init(path: Path) -> Database:
    global _DB
    _DB = Database(path)
    _DB.initialize()
    return _DB


def get() -> Database:
    """取得进程级单例；未初始化时按当前 data 目录自动创建。"""

    global _DB
    if _DB is None:
        from . import paths as paths_mod

        _DB = Database(paths_mod.get().db)
        _DB.initialize()
    return _DB
