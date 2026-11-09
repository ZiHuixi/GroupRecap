# -*- coding: utf-8 -*-
"""SQLite：报告索引 + 用户词典 + 手动合并。

只有三类数据需要落库（用户第 6 条「可以用 SQLite」）：

1. reports   —— 已生成报告的清单，用来在首页列出「历史报告」。
2. lexicon   —— 用户自己加的词（自定义词典）与手动合并规则。
3. meta      —— schema 版本与全局设置（AI 开关、默认主题等）。

其他一切（report.json、原图、日志）都是文件。数据库只是索引和少量结构化
设置，不用它存大块数据，所以不需要 ORM。

连接策略：每次操作开一个连接（SQLite 打开很快，WAL 下并发读不互斥），
避免跨线程共享连接引发的 "SQLite objects created in a thread can only be
used in that same thread"。
"""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence

SCHEMA_VERSION = 3

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reports (
    id               TEXT PRIMARY KEY,
    file_name        TEXT NOT NULL DEFAULT '',
    group_name       TEXT NOT NULL DEFAULT '',
    group_id         TEXT NOT NULL DEFAULT '',
    title            TEXT NOT NULL DEFAULT '',
    source_bytes     INTEGER NOT NULL DEFAULT 0,
    total_messages   INTEGER NOT NULL DEFAULT 0,
    analyzed_messages INTEGER NOT NULL DEFAULT 0,
    json_path        TEXT NOT NULL DEFAULT '',
    json_bytes       INTEGER NOT NULL DEFAULT 0,
    generated_at     TEXT NOT NULL DEFAULT '',
    created_ts       INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_reports_created ON reports(created_ts DESC);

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
"""


class Database:
    """一个数据目录对应一个库。"""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------ 连接
    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=15.0, isolation_level=None)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA foreign_keys=ON")
            yield conn
        finally:
            conn.close()

    def migrate(self) -> int:
        with self.connect() as conn:
            conn.executescript(_SCHEMA)
            row = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
            current = int(row["value"]) if row else 0
            if current < SCHEMA_VERSION:
                conn.execute(
                    "INSERT INTO meta(key, value) VALUES('schema_version', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (str(SCHEMA_VERSION),),
                )
            return SCHEMA_VERSION

    # ------------------------------------------------------------ reports
    def upsert_report(self, report: Dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO reports(id, file_name, group_name, group_id, title, source_bytes,
                                    total_messages, analyzed_messages, json_path, json_bytes,
                                    generated_at, created_ts)
                VALUES(:id, :file_name, :group_name, :group_id, :title, :source_bytes,
                       :total_messages, :analyzed_messages, :json_path, :json_bytes,
                       :generated_at, :created_ts)
                ON CONFLICT(id) DO UPDATE SET
                    file_name=excluded.file_name, group_name=excluded.group_name,
                    group_id=excluded.group_id, title=excluded.title,
                    source_bytes=excluded.source_bytes, total_messages=excluded.total_messages,
                    analyzed_messages=excluded.analyzed_messages, json_path=excluded.json_path,
                    json_bytes=excluded.json_bytes, generated_at=excluded.generated_at,
                    created_ts=excluded.created_ts
                """,
                {
                    "id": report["id"],
                    "file_name": report.get("file_name", ""),
                    "group_name": report.get("group_name", ""),
                    "group_id": report.get("group_id", ""),
                    "title": report.get("title", ""),
                    "source_bytes": int(report.get("source_bytes") or 0),
                    "total_messages": int(report.get("total_messages") or 0),
                    "analyzed_messages": int(report.get("analyzed_messages") or 0),
                    "json_path": report.get("json_path", ""),
                    "json_bytes": int(report.get("json_bytes") or 0),
                    "generated_at": report.get("generated_at", ""),
                    "created_ts": int(report.get("created_ts") or time.time()),
                },
            )

    def list_reports(self, limit: int = 200) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM reports ORDER BY created_ts DESC LIMIT ?", (int(limit),)
            ).fetchall()
        return [dict(row) for row in rows]

    def get_report(self, report_id: str) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
        return dict(row) if row else None

    def delete_report(self, report_id: str) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM reports WHERE id=?", (report_id,))
        return cur.rowcount > 0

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

    def save_analysis_export(self, record: Dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute("INSERT INTO analysis_exports(export_id, analysis_id, value) VALUES(?, ?, ?)",
                         (record["exportId"], record["analysisId"], json.dumps(record, ensure_ascii=False, allow_nan=False)))

    def list_analysis_exports(self, analysis_id: str) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT value FROM analysis_exports WHERE analysis_id=? ORDER BY rowid DESC", (analysis_id,)).fetchall()
        return [json.loads(row["value"]) for row in rows]

    def reserve_analysis_input(self, analysis_id: str, upload_id: str) -> None:
        with self.connect() as conn:
            conn.execute("INSERT INTO analysis_inputs(analysis_id, upload_id) VALUES(?, ?) ON CONFLICT(analysis_id) DO NOTHING",
                         (analysis_id, upload_id))

    def release_analysis_input(self, analysis_id: str) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM analysis_inputs WHERE analysis_id=?", (analysis_id,))

    def analysis_input_references(self, upload_id: str) -> int:
        with self.connect() as conn:
            return conn.execute("SELECT COUNT(*) FROM analysis_inputs WHERE upload_id=?", (upload_id,)).fetchone()[0]

    def delete_analysis_exports(self, analysis_id: str) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM analysis_exports WHERE analysis_id=?", (analysis_id,))


_DB: Optional[Database] = None


def init(path: Path) -> Database:
    global _DB
    _DB = Database(path)
    _DB.migrate()
    return _DB


def get() -> Database:
    """取得进程级单例；未初始化时按当前 data 目录自动创建。"""

    global _DB
    if _DB is None:
        from . import paths as paths_mod

        _DB = Database(paths_mod.get().db)
        _DB.migrate()
    return _DB
