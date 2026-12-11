"""End-to-end tests for semantic share & activity items (WeChat active, QQ skipped, privacy safe)."""
from __future__ import annotations

from dataclasses import dataclass

from app.declare.analysis import validate_analysis
from app.declare.privacy import schemas_for_analysis
from app.ingest.analysis_privacy import PrivacyPolicy, apply_analysis_privacy
from app.ingest.identity import build_identity_index
from app.ingest.models import ChatInfo, ExportMeta, MessageKind, NormalizedMessage, SenderRef, hour_from_ms
from app.measure.analysis import AnalysisSession
from app.wechat.faces import extract_faces


@dataclass
class _StubExport:
    chat_info: ChatInfo
    meta: ExportMeta
    messages: tuple[NormalizedMessage, ...]


def _msg(index, *, uid, uin=None, ts_ms, kind=MessageKind.CARD, text="", source_details=None, **extra):
    sender = SenderRef(uin=uin, uid=uid, name=f"member-{uid}", nickname=f"member-{uid}")
    return NormalizedMessage(
        index=index,
        message_id=f"s:{index + 1}",
        seq=str(index + 1),
        timestamp_ms=ts_ms,
        hour=hour_from_ms(ts_ms),
        kind=kind,
        text=text,
        sender=sender,
        source_details=source_details or {},
        **extra,
    )


NEW_ITEMS = (
    "share.miniApp",
    "share.videoFeed",
    "share.article",
    "play.solitaire",
    "play.wallet",
    "media.call",
    "face.top",
    "face.count",
)


def test_share_and_activity_items_compute_on_wechat_and_survive_privacy():
    base = 1765000000000
    faces = extract_faces("哈哈哈[捂脸][旺柴]")
    messages = (
        _msg(0, uid="wx-a", ts_ms=base, kind=MessageKind.TEXT, text="哈哈哈[捂脸][旺柴]", faces=faces, face_count=len(faces)),
        _msg(1, uid="wx-a", ts_ms=base + 10_000, source_details={"mini_app": {"name": "美团外卖", "appId": "wx1", "title": "拼单"}}),
        _msg(2, uid="wx-b", ts_ms=base + 20_000, source_details={"mini_app": {"name": "美团外卖", "appId": "wx1", "title": "奶茶"}}),
        _msg(3, uid="wx-a", ts_ms=base + 30_000, source_details={"video_feed": {"author": "科普君", "live": True, "title": "直播中"}}),
        _msg(4, uid="wx-b", ts_ms=base + 40_000, source_details={"article": {"source": "技术周刊", "title": "架构演进"}}),
        _msg(5, uid="wx-a", ts_ms=base + 50_000, source_details={"solitaire": {"title": "#接龙"}}),
        _msg(6, uid="wx-a", ts_ms=base + 60_000, kind=MessageKind.WALLET, has_wallet=True, source_details={"wallet": {"kind": "red_packet"}}),
        _msg(7, uid="wx-b", ts_ms=base + 70_000, kind=MessageKind.WALLET, has_wallet=True, source_details={"wallet": {"kind": "transfer"}}),
        _msg(8, uid="wx-b", ts_ms=base + 80_000, kind=MessageKind.EMPTY, source_details={"call": {"mode": "video"}}),
    )
    export = _StubExport(
        chat_info=ChatInfo(name="微信测试群", group_id="room@chatroom"),
        meta=ExportMeta(exporter="GroupRecap / 微信", raw={"provider": "wechat"}),
        messages=messages,
    )
    session = AnalysisSession(export, build_identity_index(messages), "fp-wx-share")
    snapshot = session.run("wx-share-1", item_ids=NEW_ITEMS)

    for item_id in NEW_ITEMS:
        assert snapshot["results"][item_id]["status"] == "ok", item_id

    assert snapshot["measures"]["share.miniApp"]["main"]["rows"]["美团外卖"]["v"] == 2
    assert snapshot["measures"]["share.miniApp"]["main"]["rows"]["美团外卖"]["x"]["people"] == 2
    assert snapshot["measures"]["share.miniApp"]["main"]["rows"]["美团外卖"]["x"]["samples"] == ["拼单", "奶茶"]
    assert snapshot["measures"]["share.videoFeed"]["main"]["rows"]["科普君"]["v"] == 1
    assert snapshot["measures"]["share.videoFeed"]["main"]["rows"]["科普君"]["x"]["live"] == 1
    assert snapshot["measures"]["share.videoFeed"]["main"]["rows"]["科普君"]["x"]["samples"] == ["直播中"]
    assert snapshot["measures"]["share.videoFeed"]["personal"]["rows"]["uid:wx-a"]["x"]["live"] == 1
    assert snapshot["measures"]["share.article"]["main"]["rows"]["技术周刊"]["v"] == 1
    assert snapshot["measures"]["share.article"]["main"]["rows"]["技术周刊"]["x"]["samples"] == ["架构演进"]
    assert snapshot["measures"]["play.solitaire"]["main"]["rows"]["uid:wx-a"]["v"] == 1
    assert snapshot["measures"]["play.solitaire"]["main"]["facts"]["samples"] == ["#接龙"]
    assert snapshot["measures"]["play.wallet"]["main"]["rows"]["uid:wx-a"]["x"]["redPackets"] == 1
    assert snapshot["measures"]["play.wallet"]["main"]["rows"]["uid:wx-b"]["x"]["transfers"] == 1
    assert snapshot["measures"]["media.call"]["main"]["rows"]["uid:wx-b"]["x"]["video"] == 1
    assert snapshot["measures"]["face.top"]["main"]["facts"]["collection"] == "wechat-faces"
    assert snapshot["measures"]["face.top"]["main"]["facts"]["faceLabel"] == "微信表情"

    # Public privacy projection must strip excerpt samples and remain strictly schema-valid
    public = apply_analysis_privacy(snapshot, PrivacyPolicy.from_mode("public"), schemas_for_analysis(snapshot))
    validate_analysis(public)
    assert "samples" not in public["measures"]["share.miniApp"]["main"]["rows"]["美团外卖"]["x"]
    assert "samples" not in public["measures"]["play.solitaire"]["main"]["facts"]


def test_share_and_activity_items_are_skipped_on_qq():
    base = 1765000000000
    messages = (
        _msg(0, uid="u1", uin="10001", ts_ms=base, kind=MessageKind.TEXT, text="普通消息"),
    )
    export = _StubExport(
        chat_info=ChatInfo(name="QQ群", group_id="12345"),
        meta=ExportMeta(exporter="GroupRecap / NapCat", raw={"provider": "napcat"}),
        messages=messages,
    )
    session = AnalysisSession(export, build_identity_index(messages), "fp-qq-share")
    snapshot = session.run("qq-share-1", item_ids=NEW_ITEMS[:6])

    for item_id in NEW_ITEMS[:6]:
        assert snapshot["results"][item_id]["status"] == "skipped"
        assert snapshot["results"][item_id]["reasonCode"] == "unsupported_capability"
        assert item_id not in snapshot["measures"]


def test_wechat_v4_full_e2e_archive_themes_and_offline_site(tmp_path):
    """End-to-end check: WeChat SQLite snapshot -> acquire (v4) -> AnalysisSession -> both themes -> offline ZIP."""
    from hashlib import md5
    import json
    import sqlite3

    from app.compose.expand import expand
    from app.corpus.identity import identity_index
    from app.corpus.snapshot import open_export
    from app.declare.analysis import fingerprint
    from app.deliver.analysis import render_analysis
    from app.deliver.html import installed_manifest, template_dir
    from app.deliver.site import build_site
    from app.wechat.archive import acquire, preview
    from app.wechat.source import load

    group_id = "e2e@chatroom"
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
    rows = [
        (1, 101, 1, 1, 1, t0, "wx_a:\n新年快乐 [捂脸][旺柴] https://example.com", None, None),
        (2, 102, 49, 2, 1, t0 + 10, 'wx_a:\n<msg><appmsg><type>57</type><title>自顶一下</title><refermsg><svrid>101</svrid><chatusr>wx_a</chatusr><displayname>甲</displayname><content>新年快乐</content></refermsg></appmsg></msg>', None, None),
        (3, 103, 34, 3, 2, t0 + 20, 'wx_b:\n<msg><voicemsg voicelength="8500"/></msg>', None, None),
        (4, 104, 49, 4, 1, t0 + 30, 'wx_a:\n<msg><appmsg><type>33</type><title>拼单</title><sourcedisplayname>美团外卖</sourcedisplayname><weappinfo><appid>wx1</appid></weappinfo></appmsg></msg>', None, None),
        (5, 105, 49, 5, 2, t0 + 40, 'wx_b:\n<msg><appmsg><type>51</type><finderFeed><nickname>科普君</nickname><desc>每日科普</desc></finderFeed></appmsg></msg>', None, None),
        (6, 106, 49, 6, 1, t0 + 50, 'wx_a:\n<msg><appmsg><type>5</type><title>架构长文</title><url>https://mp.weixin.qq.com/s/1</url><sourcedisplayname>技术周刊</sourcedisplayname></appmsg></msg>', None, None),
        (7, 107, 49, 7, 1, t0 + 60, 'wx_a:\n<msg><appmsg><type>53</type><title>#接龙\n1. 甲</title></appmsg></msg>', None, None),
        (8, 108, 49, 8, 2, t0 + 70, 'wx_b:\n<msg><appmsg><type>2001</type><title>恭喜发财</title></appmsg></msg>', None, None),
        (9, 109, 50, 9, 2, t0 + 80, "wx_b:\n视频通话", None, None),
        (10, 110, 10002, 10, 1, t0 + 90, '<sysmsg type="pat"><pat><fromusername>wx_a</fromusername><pattedusername>wx_b</pattedusername><template>"${wx_a}" 拍了拍 "${wx_b}" 的小脑袋</template></pat></sysmsg>', None, None),
        (11, 111, 10002, 11, 2, t0 + 100, '<sysmsg type="revokemsg"><revokemsg><replacemsg>乙撤回了一条消息</replacemsg></revokemsg></sysmsg>', None, None),
    ]
    db.executemany(f'INSERT INTO "{table}" VALUES(?,?,?,?,?,?,?,?,?)', rows)
    db.commit()
    db.close()

    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "format": "grouprecap-wechat-sqlite-v1",
                "archiveKey": "e2e-wx-account",
                "wechatVersion": "4.2.0.53",
                "observedAt": "2026-12-10T12:00:00+08:00",
                "groups": [
                    {
                        "id": group_id,
                        "name": "微信端到端群",
                        "members": {
                            "wx_a": {"groupNickname": {"value": "甲", "source": "群成员资料"}},
                            "wx_b": {"groupNickname": {"value": "乙", "source": "群成员资料"}},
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
    cov = preview(snap, grp, t0 - 60, t0 + 600)
    data_root = tmp_path / "data"
    archived = acquire(data_root, snap, grp, t0 - 60, t0 + 600, cov)
    export = open_export(data_root, archived["dataset"])
    session = AnalysisSession(export, identity_index(export), fingerprint(archived["dataset"]))
    analysis = session.run("e2e-wx-analysis")

    assert analysis["provenance"]["provider"] == "wechat"
    assert analysis["results"]["market.count"]["status"] == "skipped"
    assert analysis["results"]["person.rename"]["status"] == "skipped"
    for ok_id in ("face.top", "media.voice", "media.voiceLength", "media.call",
                  "share.miniApp", "share.videoFeed", "share.article",
                  "play.solitaire", "play.wallet", "rel.interact", "rel.selfReply", "msg.recall"):
        assert analysis["results"][ok_id]["status"] == "ok", ok_id

    assert analysis["measures"]["social.interactVerbs"]["main"]["facts"]["tailExamples"] == [
        {"text": "的小脑袋", "count": 1}
    ]

    for theme_id in ("standard", "emoji-pop"):
        theme_manifest = installed_manifest(template_dir(theme_id))
        group_layout = expand(theme_manifest, analysis, scope="group")
        scene_ids = {scene["id"] for scene in group_layout["scenes"]}
        if theme_id == "standard":
            assert "recap-people/names" not in scene_ids
            assert {
                "recap-stories/voice",
                "recap-stories/shares",
                "recap-stories/videofeed",
                "recap-stories/wallet",
                "recap-stories/gatherings",
            } <= scene_ids
            actions_scene = next(s for s in group_layout["scenes"] if s["id"] == "recap-people/actions")
            assert "拍一拍" in actions_scene["modules"][0]["options"]["title"]
        else:
            assert "names" not in scene_ids
            assert {"voice", "shares", "videofeed", "wallet", "gatherings"} <= scene_ids
            actions_scene = next(s for s in group_layout["scenes"] if s["id"] == "actions")
            assert actions_scene["modules"][0]["options"]["title"] == "群里的拍一拍"

        preview_html = render_analysis(analysis, group_layout, preview=True)
        assert "/api/templates/shared-assets/wechat-faces/" in preview_html
        assert "/api/templates/shared-assets/qq-faces/" not in preview_html
        assert '"capabilities":' in preview_html

        html_doc = render_analysis(analysis, group_layout)
        assert "data:image/webp;base64," in html_doc
        site_files, site_budget = build_site(html_doc)
        assert site_budget["fileCount"] > 0
        assert site_budget["deployedBytes"] < site_budget["totalLimit"]
        assert any(name.endswith(".html") for name in site_files)
        assert any(name.endswith(".webp") for name in site_files)
