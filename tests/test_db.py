# -*- coding: utf-8 -*-
"""app/infra/db.py 的单元测试（SQLite 持久化层）。

覆盖范围：
* 建库 / migrate 幂等 / 连接层 PRAGMA 与表结构；
* reports 表的 upsert 语义（插入、同 id 覆盖、created_ts 默认值）与列表排序、limit、删除；
* lexicon 表的唯一键（group_id, word, kind）与 upsert、kind/group 过滤、payload 反序列化；
* meta 表的设置读写（JSON 类型）、缺省值、脏数据容错；
* 模块级 init()/get() 的进程级单例。

约定：
* 每个用例都用 tmp_path 下的全新库文件，绝不复用 data/groupreport.db；
* 不 mock sqlite3，直接读写真实文件；
* 需要改动模块级 _DB 的用例一律用 monkeypatch，保证结束后自动还原。
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

import pytest

import app.infra.db as dbmod
import app.infra.paths as paths_mod
from app.infra.db import Database, get, init

#: reports 表的 12 个业务列（不含主键 id）
REPORT_COLUMNS = [
    "file_name",
    "group_name",
    "group_id",
    "title",
    "source_bytes",
    "total_messages",
    "analyzed_messages",
    "json_path",
    "json_bytes",
    "generated_at",
    "created_ts",
]


def _db(tmp_path: Path) -> Database:
    """新建一个已 migrate 的库。"""

    database = Database(tmp_path / "test.db")
    database.initialize()
    return database




# --------------------------------------------------------------- 建库与结构


def test_database_creates_parent_directory(tmp_path: Path) -> None:
    """构造 Database 时就创建多级父目录，不要求调用方先建好。"""

    target = tmp_path / "a" / "b" / "c" / "test.db"
    assert not target.parent.exists()

    database = Database(target)

    assert database.path == target
    assert target.parent.is_dir()
    assert not target.exists()  # 构造本身不建库文件，migrate 才建




def test_connect_applies_pragmas(tmp_path: Path) -> None:
    """每次连接都必须带上 WAL / NORMAL / 外键 / Row 工厂这几项设置。"""

    database = _db(tmp_path)

    with database.connect() as conn:
        assert conn.row_factory is sqlite3.Row
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert conn.execute("PRAGMA synchronous").fetchone()[0] == 1  # NORMAL
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 15000
        # 连接级设置不会因为多次 connect 而丢失
    with database.connect() as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"




# --------------------------------------------------------------- reports
















# --------------------------------------------------------------- lexicon


def test_add_lexicon_upserts_same_entry(tmp_path: Path) -> None:
    """同 (group_id, word, kind) 视为同一条：返回同一 id，weight/payload 被更新。"""

    database = _db(tmp_path)

    first = database.add_lexicon("词A")
    second = database.add_lexicon("词A", weight=42, payload={"v": 2})

    assert first == second
    rows = database.list_lexicon()
    assert len(rows) == 1
    assert rows[0]["id"] == first
    assert rows[0]["word"] == "词A"
    assert rows[0]["kind"] == "word"
    assert rows[0]["group_id"] == ""
    assert rows[0]["weight"] == 42
    assert rows[0]["payload"] == {"v": 2}


def test_add_lexicon_distinguishes_group_and_kind(tmp_path: Path) -> None:
    """group_id 或 kind 不同就是不同的词条，各自拿到新的 id。"""

    database = _db(tmp_path)

    global_word = database.add_lexicon("词A")
    group_word = database.add_lexicon("词A", group_id="g1")
    banned = database.add_lexicon("词B", kind="ban")

    assert len({global_word, group_word, banned}) == 3
    # list_lexicon() 的默认 group_id 是全局组，且不过滤 kind：全局的「词A」与「词B」都在
    assert [row["word"] for row in database.list_lexicon()] == ["词B", "词A"]
    assert [row["word"] for row in database.list_lexicon(kind="word")] == ["词A"]
    assert [row["word"] for row in database.list_lexicon(group_id="g1")] == ["词A"]
    assert [row["word"] for row in database.list_lexicon(kind="ban")] == ["词B"]


def test_lexicon_unique_constraint_rejects_raw_duplicate(tmp_path: Path) -> None:
    """唯一键在数据库层强制：绕过 upsert 直接 INSERT 同键必须抛 IntegrityError。"""

    database = _db(tmp_path)
    database.add_lexicon("词A", group_id="g1", kind="word")

    with pytest.raises(sqlite3.IntegrityError):
        with database.connect() as conn:
            conn.execute(
                "INSERT INTO lexicon(group_id, word, kind, weight, payload, created_ts) "
                "VALUES('g1', '词A', 'word', 1, '{}', 0)"
            )


def test_list_lexicon_decodes_payload_and_sorts(tmp_path: Path) -> None:
    """payload 从 TEXT 反序列化成 dict；同一秒内按 id 倒序，保证结果稳定。"""

    database = _db(tmp_path)
    first = database.add_lexicon("早", payload={"a": [1, 2]})
    second = database.add_lexicon("晚", payload={"b": None})
    third = database.add_lexicon("更晚")

    rows = database.list_lexicon()
    assert [row["word"] for row in rows] == ["更晚", "晚", "早"]
    assert [row["id"] for row in rows] == [third, second, first]
    assert rows[1]["payload"] == {"b": None}
    assert rows[2]["payload"] == {"a": [1, 2]}
    assert rows[0]["payload"] == {}  # 未给 payload 存的是 '{}'


def test_list_lexicon_tolerates_broken_payload(tmp_path: Path) -> None:
    """payload 列被写坏时降级成空 dict，不让整个列表崩掉。"""

    database = _db(tmp_path)
    entry_id = database.add_lexicon("坏词")
    with database.connect() as conn:
        conn.execute("UPDATE lexicon SET payload='not json' WHERE id=?", (entry_id,))

    rows = database.list_lexicon()
    assert len(rows) == 1
    assert rows[0]["payload"] == {}


def test_words_of_filters_by_kind(tmp_path: Path) -> None:
    """words_of 只返回指定 kind 的词，按 id 升序。"""

    database = _db(tmp_path)
    database.add_lexicon("词一")
    database.add_lexicon("词二")
    database.add_lexicon("合并", kind="merge")
    database.add_lexicon("禁词", kind="ban")

    assert database.words_of() == ["词一", "词二"]
    assert database.words_of(kind="ban") == ["禁词"]
    assert database.words_of(kind="merge") == ["合并"]
    assert database.words_of(kind="split") == []
    assert database.words_of(group_id="不存在的群") == []


def test_remove_lexicon_returns_true_then_false(tmp_path: Path) -> None:
    """删除词条返回 bool；再删同一个 id 返回 False。"""

    database = _db(tmp_path)
    entry_id = database.add_lexicon("待删")

    assert database.remove_lexicon(entry_id) is True
    assert database.list_lexicon() == []
    assert database.remove_lexicon(entry_id) is False


# --------------------------------------------------------------- meta / settings


@pytest.mark.parametrize(
    "value",
    [
        "dark",
        42,
        3.5,
        True,
        None,
        [1, 2, 3],
        {"theme": "dark", "nested": {"on": True}},
    ],
)
def test_settings_roundtrip_json_types(tmp_path: Path, value) -> None:
    """设置值以 JSON 存进 meta，读回来类型完全一致。"""

    database = _db(tmp_path)

    database.set_setting("k", value)

    assert database.get_setting("k") == value
    assert type(database.get_setting("k")) is type(value)


def test_settings_overwrite_and_defaults(tmp_path: Path) -> None:
    """同 key 覆盖写；缺 key 返回 default。"""

    database = _db(tmp_path)

    database.set_setting("theme", "dark")
    database.set_setting("theme", "light")

    assert database.get_setting("theme") == "light"
    assert database.get_setting("missing") is None
    assert database.get_setting("missing", "dflt") == "dflt"
    assert database.get_setting("missing", {"a": 1}) == {"a": 1}




def test_get_setting_falls_back_on_broken_json(tmp_path: Path) -> None:
    """meta.value 不是合法 JSON 时，get_setting 返回 default，all_settings 保留原始字符串。"""

    database = _db(tmp_path)
    with database.connect() as conn:
        conn.execute("INSERT INTO meta(key, value) VALUES('broken', '{oops')")

    assert database.get_setting("broken", "fallback") == "fallback"
    assert database.all_settings()["broken"] == "{oops"


# --------------------------------------------------------------- 模块级单例


def test_init_and_get_return_same_instance(tmp_path: Path, monkeypatch) -> None:
    """init() 建库并 migrate；get() 复用同一个实例，不再重新打开。"""

    monkeypatch.setattr(dbmod, "_DB", None)
    target = tmp_path / "singleton.db"

    created = init(target)
    assert created.path == target
    assert target.exists()
    assert dbmod._DB is created

    assert get() is created
    assert get() is created
    # 库已经能用
    created.set_setting("k", "v")
    assert get().get_setting("k") == "v"


def test_get_auto_inits_from_paths(tmp_path: Path, monkeypatch) -> None:
    """_DB 为空时 get() 会按 paths.get().db 自动建库并 migrate。"""

    monkeypatch.setattr(dbmod, "_DB", None)

    class FakePaths:
        db = tmp_path / "auto" / "groupreport.db"

    monkeypatch.setattr(paths_mod, "get", lambda: FakePaths())

    database = get()

    assert database.path == FakePaths.db
    assert FakePaths.db.exists()
    assert database.all_settings() == {}
    assert dbmod._DB is database


# --------------------------------------------------------------- 并发


def test_concurrent_add_lexicon_keeps_single_row(tmp_path: Path) -> None:
    """两个线程同时写同一个词：不抛异常，最终只有一行（WAL + busy_timeout 的保证）。"""

    database = _db(tmp_path)
    errors: list = []
    barrier = threading.Barrier(2)

    def worker() -> None:
        try:
            barrier.wait(timeout=10)
            for index in range(5):
                database.add_lexicon("并发词", weight=100 + index)
        except BaseException as exc:  # noqa: BLE001  测试里要把异常带出来
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert errors == []
    assert not any(thread.is_alive() for thread in threads)
    rows = database.list_lexicon()
    assert len(rows) == 1
    assert rows[0]["word"] == "并发词"
    assert 100 <= rows[0]["weight"] <= 104
    assert database.words_of() == ["并发词"]

def test_initialize_is_idempotent_and_only_creates_active_tables(tmp_path):
    database = _db(tmp_path)
    database.set_setting("theme", "standard")
    database.initialize()
    assert database.get_setting("theme") == "standard"
    with database.connect() as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert tables - {"sqlite_sequence"} == {
        "meta", "lexicon", "analysis_configs", "analysis_summaries", "analysis_review_headers",
        "analysis_exports", "analysis_inputs", "ai_requests", "ai_jobs", "ai_job_units",
        "ai_image_cache", "ai_manual_packages",
    }


def test_database_does_not_open_a_newer_format(tmp_path):
    path = tmp_path / 'newer.db'
    with sqlite3.connect(path) as conn:
        conn.execute('PRAGMA user_version=999')
    with pytest.raises(ValueError, match='999'):
        Database(path).initialize()
    with sqlite3.connect(path) as conn:
        assert conn.execute('PRAGMA user_version').fetchone()[0] == 999
        assert conn.execute('SELECT count(*) FROM sqlite_master').fetchone()[0] == 0
