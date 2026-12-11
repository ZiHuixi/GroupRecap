"""Tests for multi-source provider registry, semantic capability scheduling, channel media planning and compose fallbacks."""
from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import providers
from app.compose.expand import expand
from app.deliver import raster_avatars, shared_assets
from app.deliver.html import template_root
from app.ingest.elements import summarize_elements
from app.ingest.identity import build_identity_index
from app.ingest.models import (
    ChatInfo,
    ExportMeta,
    MessageKind,
    NormalizedMessage,
    ReplyRef,
    Resource,
    SenderRef,
    hour_from_ms,
)
from app.measure.analysis import AnalysisSession
from app.media.plan import demand
from app.providers import capabilities as cap
from app.providers.spec import (
    AvatarPolicy,
    IdentityPolicy,
    MediaChannel,
    MediaConnectionState,
    PrivacyLabels,
    ProviderSpec,
)
from app.server import create_app


@dataclass
class _StubExport:
    chat_info: ChatInfo
    meta: ExportMeta
    messages: tuple[NormalizedMessage, ...]


def _msg(index, *, msg_id, ts_ms, uid, uin=None, text="hello", kind=MessageKind.TEXT, **extra):
    sender = SenderRef(uin=uin, uid=uid, name=f"user-{uid}", nickname=f"user-{uid}")
    return NormalizedMessage(
        index=index,
        message_id=msg_id,
        seq=str(index + 1),
        timestamp_ms=ts_ms,
        hour=hour_from_ms(ts_ms),
        kind=kind,
        text=text,
        sender=sender,
        **extra,
    )


def test_capabilities_are_purely_semantic():
    forbidden = ("qq.", "wechat.", "napcat.", "telegram.", "discord.")
    for name in cap.KNOWN_CAPABILITIES:
        assert not name.startswith(forbidden), f"Capability should be semantic, not vendor-prefixed: {name}"
        assert "." in name


def test_qq_audio_duration_populates_resource_duration():
    summary = summarize_elements([{"type": "audio", "data": {"filename": "a.amr", "size": 1024, "duration": 17}}])
    assert summary.has_audio is True
    assert len(summary.resources) == 1
    assert summary.resources[0].duration == 17


def test_wechat_analysis_skips_unsupported_capabilities_and_counts_self_reply():
    base = 1765000000000
    messages = (
        _msg(0, msg_id="s:100", ts_ms=base, uid="wx-alice", text="第一条消息"),
        _msg(
            1,
            msg_id="s:101",
            ts_ms=base + 60_000,
            uid="wx-alice",
            text="自己回复自己",
            reply_to=ReplyRef(message_id="s:100", sender_uid="wx-alice"),
        ),
        _msg(
            2,
            msg_id="s:102",
            ts_ms=base + 120_000,
            uid="wx-bob",
            text="",
            kind=MessageKind.AUDIO,
            has_audio=True,
            resources=(Resource(kind="audio", duration=9),),
        ),
    )
    export = _StubExport(
        chat_info=ChatInfo(name="微信测试群", group_id="room@chatroom"),
        meta=ExportMeta(exporter="GroupRecap / 微信", raw={"provider": "wechat"}),
        messages=messages,
    )
    identity = build_identity_index(messages)
    session = AnalysisSession(export, identity, "test-wx-fp")
    snapshot = session.run(
        "analysis-wx",
        item_ids=("face.top", "market.count", "person.rename", "rel.selfReply", "media.voice", "media.voiceLength"),
    )

    assert snapshot["provenance"]["provider"] == "wechat"
    assert snapshot["provenance"]["providerName"] == "微信"
    assert cap.EMOTE_BUILTIN_FACE in snapshot["provenance"]["capabilities"]
    assert cap.EMOTE_MARKET_FACE not in snapshot["provenance"]["capabilities"]

    for skipped_id in ("market.count", "person.rename"):
        assert snapshot["results"][skipped_id]["status"] == "skipped"
        assert snapshot["results"][skipped_id]["reasonCode"] == "unsupported_capability"
        assert skipped_id not in snapshot["measures"]
    assert snapshot["results"]["face.top"]["status"] == "ok"

    # Self-reply works without uin
    self_rows = snapshot["measures"]["rel.selfReply"]["main"]["rows"]
    assert self_rows["uid:wx-alice"]["v"] == 1

    # Voice length works cleanly
    assert snapshot["results"]["media.voiceLength"]["status"] == "ok"
    assert snapshot["measures"]["media.voiceLength"]["main"]["rows"]["uid:wx-bob"]["v"] == 9


def test_qq_voice_length_unavailable_when_all_audio_durations_zero():
    base = 1765000000000
    messages = (
        _msg(
            0,
            msg_id="m1",
            ts_ms=base,
            uid="u1",
            uin="10001",
            text="",
            kind=MessageKind.AUDIO,
            has_audio=True,
            resources=(Resource(kind="audio", duration=0),),
        ),
    )
    export = _StubExport(
        chat_info=ChatInfo(name="QQ群", group_id="12345"),
        meta=ExportMeta(exporter="GroupRecap / NapCat", raw={"provider": "napcat"}),
        messages=messages,
    )
    identity = build_identity_index(messages)
    session = AnalysisSession(export, identity, "test-qq-fp")
    snapshot = session.run("analysis-qq", item_ids=("media.voice", "media.voiceLength"))

    assert snapshot["measures"]["media.voice"]["main"]["rows"]["10001"]["v"] == 1
    # Zero-second audio must not produce a fake 0s ranking in media.voiceLength
    assert snapshot["measures"]["media.voiceLength"]["main"]["rows"]["10001"].get("state") == "not_applicable"


def test_raster_avatars_keeps_local_wechat_avatars_when_uin_hidden():
    analysis = {
        "addressing": "uin",
        "privacy": {"mode": "share", "hide": ["uin"]},
        "roster": [
            {"pid": "uid:wx-1", "avatarRef": "a" * 64},
            {"pid": "10001", "avatarUrl": "https://q1.qlogo.cn/g?b=qq&nk=10001&s=100"},
        ],
    }
    manifest = {"rasterAvatars": [{"scope": "person"}], "personalPlan": [{"id": "p"}]}
    avatars = {"uid:wx-1": "data:image/webp;base64,UklGRg==", "10001": "https://q1.qlogo.cn/g?b=qq&nk=10001&s=100"}
    selected = raster_avatars.prepare(analysis, {"scope": "person"}, manifest, avatars)
    assert "uid:wx-1" in selected
    assert "10001" not in selected

    analysis_hide_avatar = {**analysis, "privacy": {"mode": "public", "hide": ["avatar"]}}
    assert raster_avatars.prepare(analysis_hide_avatar, {"scope": "person"}, manifest, avatars) == {}


def test_media_plan_hybrid_local_and_cdn_channels():
    md5_g = "1" * 32
    md5_p = "2" * 32
    analysis = {
        "roster": [{"pid": "p1", "messages": 100}],
        "results": {"pack.top": {"status": "ok"}},
        "measures": {
            "pack.top": {
                "personal": {
                    "rows": {
                        "p1": {
                            "v": 5,
                            "x": {"top": [{"md5": md5_p, "count": 5}]},
                        }
                    }
                }
            }
        },
    }
    group_layout = {
        "scenes": [
            {
                "modules": [
                    {
                        "source": "pack.top::main",
                        "options": {"visibleCount": 5},
                        "payload": {"rows": [{"key": md5_g, "value": 10}]},
                    }
                ]
            }
        ]
    }
    personal_layout = {"scenes": [{"modules": [{"source": "pack.top::personal"}]}], "personalImageLimit": 2}

    # Hybrid: group image is LOCAL, personal sticker is VENDOR_CDN
    channels = {md5_g: MediaChannel.LOCAL, md5_p: MediaChannel.VENDOR_CDN}
    result = demand(analysis, group_layout, personal_layout, channels=channels)
    tier1 = next(p for p in result["presets"] if p["tier"] == 1)
    tier2 = next(p for p in result["presets"] if p["tier"] == 2)
    assert tier1["cdnCount"] == 0
    assert "risk" not in tier1
    assert tier2["cdnCount"] == 1
    assert tier2["riskLevel"] == "strong"


def test_compose_when_predicate_and_fallback_sources():
    base = 1765000000000
    messages = (
        _msg(
            0,
            msg_id="s:1",
            ts_ms=base,
            uid="wx-1",
            text="",
            kind=MessageKind.AUDIO,
            has_audio=True,
            resources=(Resource(kind="audio", duration=12),),
        ),
    )
    export = _StubExport(
        chat_info=ChatInfo(name="群", group_id="g@chatroom"),
        meta=ExportMeta(exporter="GroupRecap / 微信", raw={"provider": "wechat"}),
        messages=messages,
    )
    session = AnalysisSession(export, build_identity_index(messages), "fp-compose")
    analysis = session.run("a1", item_ids=("face.top", "market.count", "media.voice"))

    manifest = {
        "id": "demo",
        "version": "1.0.0",
        "name": "Demo",
        "modules": {
            "card": {
                "name": "Card",
                "scope": "group",
                "renderer": "card",
                "accepts": ["face.top::main", "media.voice::main", "market.count::main"],
            }
        },
        "defaultPlan": [
            {
                "id": "market-only",
                "module": "card",
                "source": "market.count::main",
                "when": {"allCapabilities": [cap.EMOTE_MARKET_FACE]},
            },
            {
                "id": "market-or-voice",
                "module": "card",
                "source": "market.count::main",
                "fallbackSources": ["media.voice::main"],
            },
        ],
    }
    expanded = expand(manifest, analysis)
    scene_ids = [s["id"] for s in expanded["scenes"]]
    assert "market-only" not in scene_ids
    assert "market-or-voice" in scene_ids
    assert expanded["scenes"][0]["modules"][0]["source"] == "media.voice::main"


def test_shared_assets_missing_collection_degrades_gracefully():
    assert shared_assets.catalog(template_root(), "wechat-faces-missing") == {}


def test_third_provider_registration_and_api(tmp_path):
    class _MockMedia:
        def connection_state(self, app_state, export):
            return MediaConnectionState(False, "ready", "本地导入包已就绪")

        def classify_keys(self, export, keys):
            return {k: MediaChannel.LOCAL for k in keys}

        def fetch(self, paths, snapshot, selected, export, job):
            return {"ready": 0, "total": 0, "onlineSkipped": 0}

    mock_spec = ProviderSpec(
        id="mock_telegram",
        display_name="Telegram",
        exporter_name="GroupRecap / Telegram",
        acquire_route="/telegram",
        acquire_label="从 Telegram 导入",
        face_collection="tg-faces",
        face_label="Telegram 表情",
        identity=IdentityPolicy(has_name_history=False, separate_unknown_senders=True),
        privacy_labels=PrivacyLabels("成员 ID", "隐藏成员 ID", "群组 ID", "隐藏群组 ID"),
        avatar=AvatarPolicy(exposes_account=False, publish=lambda *_a: None),
        static_capabilities=frozenset({cap.EMOTE_STICKER, cap.MEDIA_VOICE_DURATION, cap.SHARE_LOCATION}),
        parser_factory=lambda corpus, deps: SimpleNamespace(),
        media=_MockMedia(),
        list_archives=lambda _req: [],
    )
    providers.register(mock_spec)
    try:
        app = create_app(data_dir=str(tmp_path))
        with TestClient(app) as client:
            resp = client.get("/api/providers")
            assert resp.status_code == 200
            by_id = {p["id"]: p for p in resp.json()["providers"]}
            assert {"napcat", "wechat", "mock_telegram"} <= set(by_id)
            assert by_id["napcat"]["acquireRoute"] == "/qq"
            assert by_id["wechat"]["acquireRoute"] == "/wechat"
            qq_state = providers.get("napcat").media.connection_state(
                app.state,
                SimpleNamespace(meta=SimpleNamespace(raw={"account": "10001"})),
            )
            assert qq_state.setup_route == "/qq"

            archives_resp = client.get("/api/archives")
            assert archives_resp.status_code == 200
            assert "archives" in archives_resp.json()
    finally:
        providers.unregister("mock_telegram")
