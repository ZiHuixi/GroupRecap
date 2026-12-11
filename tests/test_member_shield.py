"""Tests for fine-grained per-member shielding (self-only vs self + interactions)."""
from __future__ import annotations

import json
import time
from dataclasses import replace

from fastapi.testclient import TestClient

from app import providers
from app.corpus.store import Corpus, corpus_id, corpus_path
from app.declare.privacy import schemas_for_analysis
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.filters import FilterRules, apply_filters
from app.ingest.identity import build_identity_index
from app.ingest.models import Interact, Mention, MessageKind, NormalizedMessage, ReplyRef, SenderRef
from app.ingest.privacy import PrivacyPolicy
from app.measure.analysis import AnalysisSession
from app.providers.napcat import NAPCAT_PROVIDER
from app.server import create_app
from tests._helpers import at_element, interact_element, msg, reply_element, text_element, user, write_export
from tests.fixture_messages import analyze_fixture, load_export
from tests.test_napcat import BASE, Fake, task


def _norm_msg(
    index: int,
    *,
    message_id: str,
    sender: SenderRef,
    text: str = "普通发言",
    mentions: tuple[Mention, ...] = (),
    reply_to: ReplyRef | None = None,
    interact: Interact | None = None,
    is_system: bool = False,
    ts_offset: int = 0,
) -> NormalizedMessage:
    return NormalizedMessage(
        index=index,
        message_id=message_id,
        seq=str(index + 1),
        timestamp_ms=1793080800000 + ts_offset * 1000,
        hour=12,
        kind=MessageKind.SYSTEM if is_system else MessageKind.TEXT,
        text=text,
        sender=sender,
        mentions=mentions,
        reply_to=reply_to,
        interact=interact,
        is_system=is_system,
    )


def _session_for(tmp_path, messages, settings):
    tmp_path.mkdir(parents=True, exist_ok=True)
    export = load_export(str(write_export(tmp_path, messages)))
    return AnalysisSession(export, build_identity_index(export.messages), "member-shield-test", input_settings=settings)


def test_apply_filters_distinguishes_self_only_and_interaction_exclusions():
    bot_sender = SenderRef(uin="90001", uid="u_bot", nickname="功能机器人")
    alice = SenderRef(uin="10001", uid="u_alice", nickname="Alice")
    bob = SenderRef(uin="10002", uid="u_bob", nickname="Bob")

    messages = [
        _norm_msg(0, message_id="m_bot_1", sender=bot_sender, text="签到成功", ts_offset=1),
        _norm_msg(
            1,
            message_id="m_at_uin",
            sender=alice,
            text="签到",
            mentions=(Mention(uin="90001", uid="u_bot", name="功能机器人", at_type=2),),
            ts_offset=2,
        ),
        _norm_msg(
            2,
            message_id="m_at_uid_only",
            sender=bob,
            text="抽卡",
            mentions=(Mention(uin=None, uid="u_bot", name="功能机器人", at_type=2),),
            ts_offset=3,
        ),
        _norm_msg(
            3,
            message_id="m_at_all",
            sender=alice,
            text="全体注意",
            mentions=(Mention(uin=None, uid="", name="全体成员", at_type=1),),
            ts_offset=4,
        ),
        _norm_msg(
            4,
            message_id="m_reply_uin",
            sender=bob,
            text="再来一次",
            reply_to=ReplyRef(message_id="other_id", sender_uin="90001", sender_name="功能机器人"),
            ts_offset=5,
        ),
        _norm_msg(
            5,
            message_id="m_reply_uid",
            sender=alice,
            text="好的",
            reply_to=ReplyRef(message_id="other_id_2", sender_uin=None, sender_uid="u_bot", sender_name="功能机器人"),
            ts_offset=6,
        ),
        _norm_msg(
            6,
            message_id="m_reply_msg_id_only",
            sender=alice,
            text="没显示发送者uin但引用了机器人消息",
            reply_to=ReplyRef(message_id="m_bot_1", sender_uin=None, sender_uid="", sender_name="功能机器人"),
            ts_offset=7,
        ),
        _norm_msg(7, message_id="m_normal", sender=alice, text="晚上好", ts_offset=8),
    ]
    identity = build_identity_index(messages)

    # 1. Self-only exclusion: drops bot's own message, keeps all @/reply messages from Alice & Bob.
    kept_self, stats_self = apply_filters(
        messages,
        identity,
        FilterRules(drop_bots=False, exclude_uins=frozenset({"90001"})),
    )
    assert [m.message_id for m in kept_self] == [
        "m_at_uin",
        "m_at_uid_only",
        "m_at_all",
        "m_reply_uin",
        "m_reply_uid",
        "m_reply_msg_id_only",
        "m_normal",
    ]
    assert stats_self.dropped_excluded == 1
    assert stats_self.dropped_excluded_interaction == 0
    assert "excludedInteraction" not in stats_self.as_dict()["dropped"]
    assert "dropped_excluded_interaction" not in stats_self.scope_metadata()

    # 2. Interaction exclusion: drops bot's own message + all @/reply targeting bot, keeps @全体成员 & normal chat.
    kept_all, stats_all = apply_filters(
        messages,
        identity,
        FilterRules(drop_bots=False, exclude_interaction_uins=frozenset({"90001"})),
    )
    assert [m.message_id for m in kept_all] == ["m_at_all", "m_normal"]
    assert stats_all.dropped_excluded == 1
    assert stats_all.dropped_excluded_interaction == 5
    assert stats_all.as_dict()["dropped"]["excludedInteraction"] == 5
    assert stats_all.scope_metadata()["dropped_excluded_interaction"] == 5


def test_session_pipeline_privacy_and_recipe_for_interaction_shield(tmp_path):
    bot = user("90001", "骰子")
    alice = user("10001", "Alice")
    bob = user("10002", "Bob")

    messages = [
        msg(msg_id="m0", seq=1, ts=1793080801000, sender=bot, elements=[text_element("骰子结果 100")]),
        msg(
            msg_id="m1",
            seq=2,
            ts=1793080802000,
            sender=alice,
            elements=[at_element("90001", "骰子"), text_element("今日运势占卜")],
        ),
        msg(
            msg_id="m2",
            seq=3,
            ts=1793080803000,
            sender=bob,
            elements=[reply_element("m0", "90001", "骰子"), text_element("我也要")],
        ),
        msg(
            msg_id="m3",
            seq=4,
            ts=1793080804000,
            sender={"uin": "", "uid": "", "nick": "系统消息"},
            elements=[interact_element("拍了拍", "10001", "Alice", "90001", "骰子")],
            system=True,
        ),
        msg(msg_id="m4", seq=5, ts=1793080805000, sender=alice, elements=[text_element("今天天气不错")]),
        msg(msg_id="m5", seq=6, ts=1793080806000, sender=bob, elements=[text_element("确实不错")]),
    ]

    self_session = _session_for(
        tmp_path / "self",
        messages,
        {"filters": {"drop_bots": False, "exclude_uins": ["90001"]}},
    )
    self_snap = self_session.run("self-only")
    assert self_snap["group"]["analyzedMessages"] == 4
    assert "90001" not in {r["pid"] for r in self_snap["roster"]}
    assert "90001" not in self_snap["measures"]["social.atRecv"]["main"]["rows"]
    assert self_snap["measures"]["msg.count"]["main"]["rows"]["10001"]["v"] == 2
    assert any("运势" in w or "占卜" in w for w in self_snap["measures"]["word.cloud"]["main"]["rows"])

    all_session = _session_for(
        tmp_path / "all",
        messages,
        {"filters": {"drop_bots": False, "exclude_interaction_uins": ["90001"]}},
    )
    all_snap = all_session.run("all-interact")
    assert all_snap["group"]["analyzedMessages"] == 2
    assert "90001" not in {r["pid"] for r in all_snap["roster"]}
    assert not any("运势" in w or "占卜" in w for w in all_snap["measures"]["word.cloud"]["main"]["rows"])

    # Recipe displays "互动屏蔽" row.
    labels = [row["cell"]["x"]["label"] for row in all_snap["measures"]["group.filter"]["main"]["detail"]]
    assert "互动屏蔽" in labels

    # Privacy redacts exclude_interaction_uins alongside exclude_uins.
    redacted = apply_analysis_privacy(
        all_snap,
        PrivacyPolicy.custom(["uin", "nickname"], mode="share"),
        schemas_for_analysis(all_snap),
    )
    assert redacted["provenance"]["inputSettingsRedacted"]
    assert redacted["provenance"]["inputSettings"]["filters"]["exclude_interaction_uins"] == [""]


def test_text_review_member_shield_and_privacy_api(tmp_path):
    bot = user("90001", "群管机器人")
    alice = user("10001", "张三")
    bob = user("10002", "李四")

    raw_messages = [
        *[
            msg(
                msg_id=f"bot-{i}",
                seq=i + 1,
                ts=1793080800000 + i * 1000,
                sender=bot,
                elements=[text_element(f"欢迎新人积极水群 #{i}")],
            )
            for i in range(6)
        ],
        msg(
            msg_id="alice-at-bot",
            seq=10,
            ts=1793080810000,
            sender=alice,
            elements=[at_element("90001", "群管机器人"), text_element("签到指令")],
        ),
        msg(
            msg_id="bob-reply-bot",
            seq=11,
            ts=1793080811000,
            sender=bob,
            elements=[reply_element("bot-0", "90001", "群管机器人"), text_element("抽奖指令")],
        ),
        msg(
            msg_id="alice-normal",
            seq=12,
            ts=1793080812000,
            sender=alice,
            elements=[text_element("正常聊天开心果")],
        ),
        msg(
            msg_id="bob-normal",
            seq=13,
            ts=1793080813000,
            sender=bob,
            elements=[text_element("正常聊天开心果")],
        ),
    ]

    source = tmp_path / "source"
    source.mkdir()
    raw = write_export(source, raw_messages).read_bytes()
    with TestClient(create_app(str(tmp_path / "data"))) as client:
        first = analyze_fixture(client, raw).json()
        aid = first["analysisId"]

        # 1. GET /members lists bot as isBot=True and all speakers sorted by message count.
        members_resp = client.get(f"/api/analysis/{aid}/members")
        assert members_resp.status_code == 200, members_resp.text
        members_payload = members_resp.json()
        assert members_payload["excludeUins"] == []
        assert members_payload["excludeInteractionUins"] == []
        by_pid = {row["pid"]: row for row in members_payload["members"]}
        assert by_pid["90001"]["isBot"] is True
        assert by_pid["90001"]["messages"] == 6
        assert by_pid["10001"]["isBot"] is False

        # 2. Context examples include senderKey, and text-review includes excludedMemberCount.
        tr = client.get(f"/api/analysis/{aid}/text-review").json()
        assert tr["excludedMemberCount"] == 0
        ctx = client.get(f"/api/analysis/{aid}/text-review/context", params={"word": "签到"}).json()
        assert ctx["examples"] and ctx["examples"][0]["senderKey"] == "10001"

        # 3. POST /text-review with exclude_interaction_uins shields bot + @/reply interactions.
        shielded = client.post(
            f"/api/analysis/{aid}/text-review",
            json={
                "token": tr["token"],
                "filters": {"exclude_uins": [], "exclude_interaction_uins": ["90001"]},
            },
        )
        assert shielded.status_code == 200, shielded.text
        next_id = shielded.json()["analysisId"]
        next_snap = client.get(f"/api/analysis/{next_id}").json()
        assert next_snap["group"]["analyzedMessages"] == 2
        assert client.get(f"/api/analysis/{next_id}/text-review").json()["excludedMemberCount"] == 1
        assert client.get(f"/api/analysis/{next_id}/members").json()["excludeInteractionUins"] == ["90001"]

        # 4. Switch from exclude_interaction_uins to exclude_uins (self-only) and verify mutual exclusivity.
        tr2 = client.get(f"/api/analysis/{next_id}/text-review").json()
        switched = client.post(
            f"/api/analysis/{next_id}/text-review",
            json={
                "token": tr2["token"],
                "filters": {"exclude_uins": ["90001"], "exclude_interaction_uins": []},
            },
        )
        assert switched.status_code == 200, switched.text
        sw_id = switched.json()["analysisId"]
        sw_snap = client.get(f"/api/analysis/{sw_id}").json()
        assert sw_snap["group"]["analyzedMessages"] == 4

        # 5. Privacy-redacted report does not leak raw UIN or nickname in /members or context senderKey.
        hidden_resp = analyze_fixture(
            client,
            raw,
            data={"privacy": json.dumps({"mode": "share", "hide": ["uin", "nickname"]})},
        )
        assert hidden_resp.status_code == 200, hidden_resp.text
        hidden = hidden_resp.json()
        hid = hidden["analysisId"]
        hm = client.get(f"/api/analysis/{hid}/members").json()
        assert hm["privacyRedacted"] is True
        assert all(row["address"].startswith("群友") and row["name"].startswith("群友") for row in hm["members"])
        assert "90001" not in json.dumps(hm)
        hctx = client.get(f"/api/analysis/{hid}/text-review/context", params={"word": "开心果"}).json()
        assert hctx["examples"] and hctx["examples"][0]["senderKey"].startswith("群友")


def test_task_and_archive_member_endpoints(tmp_path, monkeypatch):
    root = tmp_path / "data"
    raw_msgs = [
        *[
            {
                "msgId": f"10000000000000000{i}",
                "msgSeq": str(i + 1),
                "msgTime": str(BASE + i),
                "peerUid": "456",
                "chatType": 2,
                "senderUin": "90001",
                "senderUid": "u_90001",
                "sendNickName": "机器人",
                "elements": [{"elementType": 1, "textElement": {"content": "欢迎加入本群"}}],
            }
            for i in range(5)
        ],
        {
            "msgId": "100000000000000010",
            "msgSeq": "10",
            "msgTime": str(BASE + 10),
            "peerUid": "456",
            "chatType": 2,
            "senderUin": "10001",
            "senderUid": "u_10001",
            "sendNickName": "Alice",
            "elements": [
                {"elementType": 1, "textElement": {"atType": 2, "atUid": "90001", "atNtUid": "u_90001", "content": "@机器人"}},
                {"elementType": 1, "textElement": {"content": "签到"}},
            ],
        },
        {
            "msgId": "100000000000000011",
            "msgSeq": "11",
            "msgTime": str(BASE + 11),
            "peerUid": "456",
            "chatType": 2,
            "senderUin": "10001",
            "senderUid": "u_10001",
            "sendNickName": "Alice",
            "elements": [{"elementType": 1, "textElement": {"content": "早安"}}],
        },
    ]

    h = task(root / "napcat", Fake(raw_msgs))
    state = h.run()
    assert state["status"] == "complete"
    ident = h.job_id
    dataset = state["dataset"]
    h.close()

    with TestClient(create_app(str(root))) as client:
        res = client.get(f"/api/napcat/tasks/{ident}/members")
        assert res.status_code == 200, res.text
        rows = {row["pid"]: row for row in res.json()["members"]}
        assert rows["90001"]["isBot"] is True
        assert rows["90001"]["messages"] == 5
        assert rows["10001"]["messages"] == 2

        # Narrowed time window excludes bot messages.
        res_narrow = client.get(
            f"/api/napcat/tasks/{ident}/members",
            params={"startMs": (BASE + 10) * 1000, "endMs": (BASE + 12) * 1000},
        )
        assert res_narrow.status_code == 200
        assert [row["pid"] for row in res_narrow.json()["members"]] == ["10001"]

        # End-to-end NapCat task analysis with exclude_interaction_uins.
        launched_task = client.post(
            f"/api/napcat/tasks/{ident}/analyze",
            json={"inputSettings": {"filters": {"exclude_interaction_uins": ["90001"]}}},
        )
        assert launched_task.status_code == 200, launched_task.text
        task_aid = launched_task.json()["analysisId"]
        deadline = time.monotonic() + 30
        status = {}
        while time.monotonic() < deadline:
            status = client.get(f"/api/analysis/{task_aid}/status").json()
            if status.get("done"):
                break
            time.sleep(0.02)
        assert status.get("done") and not status.get("error"), status
        report = client.get(f"/api/analysis/{task_aid}").json()
        assert report["group"]["analyzedMessages"] == 1

        # Archive member listing + analyze submission passes inputSettings.
        archive_cid = corpus_id("123", "789")
        archive_cpath = corpus_path(root / "napcat", archive_cid)
        archive_provider = "test_archive_members"
        providers.register(
            replace(
                NAPCAT_PROVIDER,
                id=archive_provider,
                list_archives=lambda _: [
                    {"provider": archive_provider, "dataset": archive_dataset, "archived": len(raw_msgs)}
                ],
            )
        )
        submitted = []
        monkeypatch.setattr(client.app.state.analysis_supervisor, "submit", submitted.append)
        try:
            with Corpus(archive_cpath, account="123", group="789", provider=archive_provider) as corpus:
                corpus.ingest(raw_msgs)
                corpus.project()
                archive_dataset = corpus.freeze(BASE * 1000, (BASE + 20) * 1000, "归档测试群").as_dict()
            arch_members = client.get(f"/api/archives/{archive_cid}/{archive_dataset['datasetId']}/members")
            assert arch_members.status_code == 200, arch_members.text
            assert {row["pid"] for row in arch_members.json()["members"]} == {"90001", "10001"}

            launched = client.post(
                f"/api/archives/{archive_cid}/{archive_dataset['datasetId']}/analyze",
                json={"inputSettings": {"filters": {"exclude_interaction_uins": ["90001"]}}},
            )
            assert launched.status_code == 202, launched.text
            assert submitted and submitted[0]["settings"]["filters"]["exclude_interaction_uins"] == ["90001"]
        finally:
            providers.unregister(archive_provider)
