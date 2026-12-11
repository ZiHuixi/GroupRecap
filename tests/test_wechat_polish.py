"""Targeted tests for WeChat text cleaning, group/member avatars, adaptive sticker defaults, and media maxTotal."""
from __future__ import annotations

from hashlib import md5
import io
import json
import sqlite3

from fastapi.testclient import TestClient
from PIL import Image

from app.compose.expand import expand
from app.corpus.identity import identity_index
from app.corpus.snapshot import open_export
from app.declare.analysis import fingerprint, validate_analysis
from app.deliver.analysis import render_analysis
from app.deliver.html import installed_manifest, template_dir
from app.ingest.analysis_privacy import PrivacyPolicy, apply_analysis_privacy
from app.declare.privacy import schemas_for_analysis
from app.server import create_app
from app.measure.analysis import AnalysisSession
from app.measure.toolkit.text_clean import build_text_cleaner
from app.media.plan import demand
from app.wechat.archive import acquire, archive_group_avatar, preview
from app.wechat.native import _avatar_urls, _head_images
from app.wechat.source import load


def _png_bytes(color=(30, 140, 80)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color).save(buf, format="PNG")
    return buf.getvalue()


def test_text_cleaner_strips_wechat_faces_mentions_chains_but_keeps_emails():
    cleaner = build_text_cleaner(inline_syntax=True, member_names=["王 小 明", "张三"])

    raw1 = "@王 小 明\u2005哈哈 [捂脸][旺柴] 联系 alice@example.com 吧"
    cleaned1 = cleaner(raw1)
    assert "王 小 明" not in cleaned1
    assert "捂脸" not in cleaned1
    assert "旺柴" not in cleaned1
    assert "哈哈" in cleaned1
    assert "alice@example.com" in cleaned1

    raw2 = "@张三 你好 [动画表情] @所有人 @改名后的群友 周末聚餐"
    cleaned2 = cleaner(raw2)
    assert "张三" not in cleaned2
    assert "动画表情" not in cleaned2
    assert "所有人" not in cleaned2
    assert "改名后的群友" not in cleaned2
    assert "周末聚餐" in cleaned2

    assert cleaner("#接龙\n1. 张三\n2. 李四") == ""
    assert "重要通知" in cleaner("[重要通知] 今天下午开会")

    # Plain (QQ) mode keeps ordinary text and only strips URLs
    qq_cleaner = build_text_cleaner(inline_syntax=False)
    assert "[捂脸]" in qq_cleaner("[捂脸] 看看 https://example.com/a")
    assert "https://example.com/a" not in qq_cleaner("[捂脸] 看看 https://example.com/a")


def test_wechat_analysis_excludes_faces_and_mentions_from_words_and_adapts_sticker_defaults(tmp_path):
    group_id = "polish@chatroom"
    table = "Msg_" + md5(group_id.encode()).hexdigest()
    shard = tmp_path / "message_0.db"
    db = sqlite3.connect(shard)
    db.execute("CREATE TABLE Name2Id(user_name TEXT PRIMARY KEY, is_session INTEGER)")
    db.executemany("INSERT INTO Name2Id(rowid, user_name, is_session) VALUES(?,?,0)", [(1, "wx_a"), (2, "wx_b")])
    db.execute(
        f'CREATE TABLE "{table}"(local_id INTEGER, server_id INTEGER, local_type INTEGER, sort_seq INTEGER, '
        "real_sender_id INTEGER, create_time INTEGER, message_content TEXT, compress_content BLOB, source TEXT)"
    )
    t0 = 1767225600
    rows = []
    for i in range(1, 7):
        rows.append((
            i, 100 + i, 1, i, 1, t0 + i * 60,
            "wx_a:\n@特别昵称乙\u2005[捂脸][旺柴] 今晚一起吃火锅呀",
            None,
            "<msgsource><atuserlist>wx_b</atuserlist></msgsource>",
        ))
    for i in range(7, 19):
        md5_hex = f"{i:032x}"
        rows.append((
            i, 100 + i, 47, i, 2, t0 + i * 60,
            f'wx_b:\n<msg><emoji md5="{md5_hex}" len="12000" cdnurl="https://vweixinf.tc.qq.com/110/20401/stodownload?m={md5_hex}"/></msg>',
            None,
            None,
        ))
    db.executemany(f'INSERT INTO "{table}" VALUES(?,?,?,?,?,?,?,?,?)', rows)
    db.commit()
    db.close()

    avatar_dir = tmp_path / "avatars"
    avatar_dir.mkdir()
    (avatar_dir / "group.png").write_bytes(_png_bytes((20, 120, 70)))
    (avatar_dir / "member_a.png").write_bytes(_png_bytes((60, 80, 200)))

    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "format": "grouprecap-wechat-sqlite-v1",
                "archiveKey": "polish-wx",
                "wechatVersion": "4.2.0.53",
                "observedAt": "2026-12-10T12:00:00+08:00",
                "groups": [
                    {
                        "id": group_id,
                        "name": "测试微信群",
                        "members": {
                            "wx_a": {"groupNickname": {"value": "特别昵称甲", "source": "群成员资料"}},
                            "wx_b": {"groupNickname": {"value": "特别昵称乙", "source": "群成员资料"}},
                        },
                        "groupAvatar": {"source": "微信头像缓存", "path": "avatars/group.png"},
                        "avatars": {
                            "wx_a": {"source": "微信头像缓存", "path": "avatars/member_a.png"},
                        },
                    }
                ],
                "shards": [{"id": "message-0", "path": "message_0.db"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    snap = load(manifest_path)
    grp = snap.group(group_id)
    cov = preview(snap, grp, t0 - 60, t0 + 3600)
    data_root = tmp_path / "data"
    corpora_root = data_root / "napcat"
    archived = acquire(corpora_root, snap, grp, t0 - 60, t0 + 3600, cov)
    export = open_export(corpora_root, archived["dataset"])
    session = AnalysisSession(export, identity_index(export), fingerprint(archived["dataset"]))
    analysis = session.run("polish-wx-analysis")

    assert analysis["addressing"] == "uid"

    # 1. Word cloud must NOT contain face names or mentioned usernames
    words = set(analysis["measures"]["word.cloud"]["main"]["rows"])
    assert "捂脸" not in words
    assert "旺柴" not in words
    assert "特别昵称乙" not in words
    assert any("火锅" in w for w in words)

    # 2. Sticker default visibleCount adapts to minimum full-screen batch on WeChat
    std_layout = expand(installed_manifest(template_dir("standard")), analysis, scope="group")
    std_stickers = next(s for s in std_layout["scenes"] if s["id"].endswith("stickers"))
    assert std_stickers["modules"][0]["options"]["visibleCount"] == 8

    pop_layout = expand(installed_manifest(template_dir("emoji-pop")), analysis, scope="group")
    pop_stickers = next(s for s in pop_layout["scenes"] if s["id"] == "stickers")
    assert pop_stickers["modules"][0]["options"]["visibleCount"] == 9

    # 3. Group avatar is archived and readable from corpus
    group_webp = archive_group_avatar(export.messages.path, archived["dataset"]["datasetId"])
    assert group_webp and group_webp[:4] == b"RIFF" and group_webp[8:12] == b"WEBP"

    # 4. Group avatar API + privacy stripping + HTML icon embedding
    app = create_app(str(data_root))
    with TestClient(app) as client:
        res = client.get(
            f"/api/wechat/archives/{archived['dataset']['corpusId']}/{archived['dataset']['datasetId']}/group-avatar"
        )
        assert res.status_code == 200
        assert res.headers["content-type"].startswith("image/webp")

    # 5. HTML render embeds group avatar when provided and hides it when avatar is hidden
    html_with_icon = render_analysis(analysis, std_layout, avatars={"__group__": "data:image/webp;base64,UklGRg=="})
    assert 'rel="icon" href="data:image/webp;base64,UklGRg=="' in html_with_icon

    analysis_with_ref = json.loads(json.dumps(analysis))
    analysis_with_ref["group"]["avatarRef"] = "a" * 64
    validate_analysis(analysis_with_ref)
    redacted = apply_analysis_privacy(
        analysis_with_ref,
        PrivacyPolicy.from_mode("public"),
        schemas_for_analysis(analysis_with_ref),
    )
    assert "avatarRef" not in redacted["group"]
    validate_analysis(redacted)


def test_head_images_and_contact_avatar_url_extraction(tmp_path):
    account = tmp_path / "wxid_demo"
    head_dir = account / "db_storage" / "head_image"
    head_dir.mkdir(parents=True)
    head_db = head_dir / "head_image.db"
    db = sqlite3.connect(head_db)
    db.execute("CREATE TABLE head_image(username TEXT PRIMARY KEY, image_buffer BLOB)")
    db.execute("INSERT INTO head_image VALUES(?, ?)", ("demo@chatroom", _png_bytes((10, 20, 30))))
    db.execute("INSERT INTO head_image VALUES(?, ?)", ("wx_a", _png_bytes((40, 50, 60))))
    db.commit()
    db.close()

    out = tmp_path / "live"
    found = _head_images(account, out, {}, {"demo@chatroom", "wx_a"}, stopped=lambda: False, progress=lambda _: None)
    assert set(found) == {"demo@chatroom", "wx_a"}

    contact_db = tmp_path / "contact.db"
    cdb = sqlite3.connect(contact_db)
    cdb.execute("CREATE TABLE contact(username TEXT, small_head_url TEXT, big_head_url TEXT)")
    cdb.execute("INSERT INTO contact VALUES(?, ?, ?)", ("wx_b", "http://wx.qlogo.cn/mmhead/ver_1/abc/132", ""))
    cdb.execute("INSERT INTO contact VALUES(?, ?, ?)", ("wx_bad", "https://evil.example.com/a.jpg", ""))
    cdb.commit()
    cdb.close()

    urls = _avatar_urls(contact_db, {"wx_b", "wx_bad"})
    assert urls == {"wx_b": "https://wx.qlogo.cn/mmhead/ver_1/abc/132"}


def test_group_cards_are_isolated_per_room_and_skip_protobuf_varints(tmp_path):
    from app.wechat.native import _groups

    def _pb_str(field_no: int, text: str) -> bytes:
        raw = text.encode("utf-8")
        return bytes([(field_no << 3) | 2, len(raw)]) + raw

    def _pb_varint(field_no: int, value: int) -> bytes:
        return bytes([(field_no << 3) | 0, value])

    def _pb_msg(field_no: int, payload: bytes) -> bytes:
        return bytes([(field_no << 3) | 2, len(payload)]) + payload

    # Room A: wx_a has NO group card (empty field 2), wx_b has state varint BEFORE field 2!
    room_a_blob = (
        _pb_msg(1, _pb_str(1, "wx_a") + _pb_varint(3, 1))
        + _pb_msg(1, _pb_str(1, "wx_b") + _pb_varint(3, 2) + _pb_str(2, "乙的A群昵称"))
    )
    # Room B: wx_a has a group card ONLY in Room B (must NOT leak into Room A!)
    room_b_blob = _pb_msg(1, _pb_str(1, "wx_a") + _pb_str(2, "甲的B群昵称"))

    session_db = tmp_path / "session.db"
    sdb = sqlite3.connect(session_db)
    sdb.execute("CREATE TABLE SessionTable(username TEXT, sort_timestamp INTEGER)")
    sdb.executemany("INSERT INTO SessionTable VALUES(?, ?)", [("roomA@chatroom", 200), ("roomB@chatroom", 100)])
    sdb.commit()
    sdb.close()

    contact_db = tmp_path / "contact.db"
    cdb = sqlite3.connect(contact_db)
    cdb.execute("CREATE TABLE chat_room(id INTEGER PRIMARY KEY, username TEXT, ext_buffer BLOB)")
    cdb.execute("CREATE TABLE contact(id INTEGER PRIMARY KEY, username TEXT, nick_name TEXT, remark TEXT)")
    cdb.execute("CREATE TABLE chatroom_member(room_id INTEGER, member_id INTEGER)")
    cdb.executemany("INSERT INTO chat_room VALUES(?, ?, ?)", [(1, "roomA@chatroom", room_a_blob), (2, "roomB@chatroom", room_b_blob)])
    cdb.executemany(
        "INSERT INTO contact VALUES(?, ?, ?, ?)",
        [
            (10, "wx_a", "甲微信名", "私人备注甲"),
            (11, "wx_b", "乙微信名", "私人备注乙"),
            (12, "roomA@chatroom", "A群", ""),
            (13, "roomB@chatroom", "B群", ""),
        ],
    )
    cdb.executemany("INSERT INTO chatroom_member VALUES(?, ?)", [(1, 10), (1, 11), (2, 10)])
    cdb.commit()
    cdb.close()

    groups = _groups(session_db, contact_db)
    by_id = {g["id"]: g for g in groups}
    # In Room A: wx_a must ONLY have wechatNickname (no Room B leak, no remark); wx_b gets its Room A groupNickname!
    assert "groupNickname" not in by_id["roomA@chatroom"]["members"]["wx_a"]
    assert by_id["roomA@chatroom"]["members"]["wx_a"]["wechatNickname"]["value"] == "甲微信名"
    assert by_id["roomA@chatroom"]["members"]["wx_b"]["groupNickname"]["value"] == "乙的A群昵称"
    # In Room B: wx_a has its Room B groupNickname
    assert by_id["roomB@chatroom"]["members"]["wx_a"]["groupNickname"]["value"] == "甲的B群昵称"


def test_media_plan_custom_max_total_caps_selected_images():
    analysis = {
        "roster": [{"pid": "p1", "messages": 100}, {"pid": "p2", "messages": 80}],
        "measures": {
            "pack.top": {
                "personal": {
                    "rows": {
                        "p1": {"x": {"top": [{"md5": f"{i:032x}"} for i in range(1, 8)]}},
                        "p2": {"x": {"top": [{"md5": f"{i:032x}"} for i in range(20, 28)]}},
                    }
                }
            }
        },
    }
    group_layout = {
        "scenes": [{
            "modules": [{
                "source": "pack.top::main",
                "payload": {"rows": [{"md5": f"{i:032x}", "value": 10} for i in range(1, 10)]},
                "options": {"visibleCount": 8},
                "reportImages": [{"limitOption": "visibleCount", "primary": True}],
            }]
        }]
    }
    personal_layout = {
        "personalImageLimit": 10,
        "scenes": [{"modules": [{"source": "pack.top::personal"}]}],
    }

    capped = demand(
        analysis, group_layout, personal_layout,
        options={"groupImages": True, "personalTop": 3, "memberScope": "all", "memberValue": 1, "edge": 256, "maxTotal": 5},
    )
    assert len(capped["selected"]) == 5
    # Group images are prioritized first
    assert capped["selected"] == [f"{i:032x}" for i in range(1, 6)]


def test_delete_wechat_archive_reclaims_unreferenced_corpus_and_respects_pins(tmp_path):
    from app.corpus.store import Corpus, corpus_path

    group_id = "delete-test@chatroom"
    table = "Msg_" + md5(group_id.encode()).hexdigest()
    shard = tmp_path / "message_0.db"
    db = sqlite3.connect(shard)
    db.execute("CREATE TABLE Name2Id(user_name TEXT PRIMARY KEY, is_session INTEGER)")
    db.execute("INSERT INTO Name2Id(rowid, user_name, is_session) VALUES(1, 'wx_a', 0)")
    db.execute(
        f'CREATE TABLE "{table}"(local_id INTEGER, server_id INTEGER, local_type INTEGER, sort_seq INTEGER, '
        "real_sender_id INTEGER, create_time INTEGER, message_content TEXT, compress_content BLOB, source TEXT)"
    )
    t0 = 1767225600
    db.executemany(
        f'INSERT INTO "{table}" VALUES(?,?,?,?,?,?,?,?,?)',
        [
            (1, 101, 1, 1, 1, t0 + 60, "wx_a:\n第一天消息", None, None),
            (2, 102, 1, 2, 1, t0 + 90000, "wx_a:\n第二天消息", None, None),
        ],
    )
    db.commit()
    db.close()

    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "format": "grouprecap-wechat-sqlite-v1",
                "archiveKey": "delete-wx",
                "wechatVersion": "4.2.0.53",
                "observedAt": "2026-12-10T12:00:00+08:00",
                "groups": [{"id": group_id, "name": "可删除微信群", "members": {}}],
                "shards": [{"id": "message-0", "path": "message_0.db"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    snap = load(manifest_path)
    grp = snap.group(group_id)
    data_root = tmp_path / "data"
    corpora_root = data_root / "napcat"

    cov1 = preview(snap, grp, t0, t0 + 3600)
    arch1 = acquire(corpora_root, snap, grp, t0, t0 + 3600, cov1)
    cov2 = preview(snap, grp, t0, t0 + 100000)
    arch2 = acquire(corpora_root, snap, grp, t0, t0 + 100000, cov2)

    corpus_id = arch1["dataset"]["corpusId"]
    ds1 = arch1["dataset"]["datasetId"]
    ds2 = arch2["dataset"]["datasetId"]
    assert corpus_id == arch2["dataset"]["corpusId"] and ds1 != ds2
    corpus_file = corpus_path(corpora_root, corpus_id)
    assert corpus_file.is_file()

    app = create_app(str(data_root))
    with TestClient(app) as client:
        assert client.delete("/api/wechat/archives/bad/id").status_code == 400
        assert client.delete(f"/api/wechat/archives/{'0' * 32}/{'1' * 32}").status_code == 404

        app.state.wechat.running = True
        try:
            assert client.delete(f"/api/wechat/archives/{corpus_id}/{ds1}").status_code == 409
        finally:
            app.state.wechat.running = False

        # Deleting one of two publications keeps the shared corpus intact.
        res1 = client.delete(f"/api/wechat/archives/{corpus_id}/{ds1}")
        assert res1.status_code == 200
        assert res1.json() == {
            "corpusId": corpus_id,
            "datasetId": ds1,
            "removed": True,
            "archiveRemoved": False,
            "reclaimedBytes": 0,
        }
        remaining = [row["dataset"]["datasetId"] for row in client.get("/api/wechat/archives").json()["archives"]]
        assert remaining == [ds2]
        assert corpus_file.is_file()

        # Deleting an already-deleted publication returns 404.
        assert client.delete(f"/api/wechat/archives/{corpus_id}/{ds1}").status_code == 404

        # Pin ds2 from a report; deleting the chat record keeps the corpus alive for the report.
        with Corpus(corpus_file) as store:
            store.pin("report-pin-1", store.dataset(ds2))
        res2 = client.delete(f"/api/wechat/archives/{corpus_id}/{ds2}")
        assert res2.status_code == 200
        assert res2.json()["removed"] is True
        assert res2.json()["archiveRemoved"] is False
        assert client.get("/api/wechat/archives").json()["archives"] == []
        assert corpus_file.is_file()

        # Once the report pin is also removed, the corpus becomes reclaimable; re-acquiring and deleting
        # the sole publication reclaims the entire corpus directory immediately.
        with Corpus(corpus_file) as store:
            store.unpin("report-pin-1")
        unreferenced = client.get("/api/napcat/corpora/unreferenced").json()
        assert [row["corpusId"] for row in unreferenced] == [corpus_id]

        arch3 = acquire(corpora_root, snap, grp, t0, t0 + 3600, cov1)
        ds3 = arch3["dataset"]["datasetId"]
        res3 = client.delete(f"/api/wechat/archives/{corpus_id}/{ds3}")
        assert res3.status_code == 200
        body3 = res3.json()
        assert body3["removed"] is True
        assert body3["archiveRemoved"] is True
        assert body3["reclaimedBytes"] > 0
        assert not corpus_file.parent.exists()
        assert client.get("/api/wechat/archives").json()["archives"] == []
