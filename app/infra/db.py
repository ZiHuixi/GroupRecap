# -*- coding: utf-8 -*-
"""SQLite stores local settings, lexicon, private configuration and export/input references.

Analysis facts and editable plans have their own files. The database never
duplicates a report index or migrates obsolete schemas. Connections are scoped
to one operation and use WAL for concurrent local requests.
"""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence


_SCHEMA = """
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

    def initialize(self) -> None:
        with self.connect() as conn:
            conn.executescript(_SCHEMA)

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
