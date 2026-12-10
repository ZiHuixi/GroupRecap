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
    assert snapshot["measures"]["share.videoFeed"]["main"]["rows"]["科普君"]["v"] == 1
    assert snapshot["measures"]["share.videoFeed"]["personal"]["rows"]["uid:wx-a"]["x"]["live"] == 1
    assert snapshot["measures"]["share.article"]["main"]["rows"]["技术周刊"]["v"] == 1
    assert snapshot["measures"]["play.solitaire"]["main"]["rows"]["uid:wx-a"]["v"] == 1
    assert snapshot["measures"]["play.wallet"]["main"]["rows"]["uid:wx-a"]["x"]["redPackets"] == 1
    assert snapshot["measures"]["play.wallet"]["main"]["rows"]["uid:wx-b"]["x"]["transfers"] == 1
    assert snapshot["measures"]["media.call"]["main"]["rows"]["uid:wx-b"]["x"]["video"] == 1
    assert snapshot["measures"]["face.top"]["main"]["facts"]["collection"] == "wechat-faces"
    assert snapshot["measures"]["face.top"]["main"]["facts"]["faceLabel"] == "微信表情"

    # Public privacy projection must remain strictly schema-valid
    public = apply_analysis_privacy(snapshot, PrivacyPolicy.from_mode("public"), schemas_for_analysis(snapshot))
    validate_analysis(public)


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
