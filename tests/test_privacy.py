# -*- coding: utf-8 -*-
"""隐私裁剪测试。

守两条：
  1. **默认口径必须是 private**（什么都不隐藏）。曾经反了：默认 share
     把本地报告的 uin 全换成「群友 07」，用户第一眼以为程序坏了。
  2. 隐藏 uin 必须是**换键**而不是删字段——同一个人在不同榜单里要变成
     同一个假名，否则报告是碎的。
"""

from __future__ import annotations

from app.ingest.privacy import (
    ANON_PREFIX,
    MODE_FIELDS,
    PrivacyPolicy,
    apply_privacy,
    assert_clean,
    build_alias_map,
)


def _report() -> dict:
    """一份最小但结构完整的 report（够 apply_privacy 走完所有分支）。"""

    return {
        "meta": {
            "group_name": "骐德岛白开水品鉴中心",
            "group_id": "926399373",
            "time_range": {"start": "2026-01-01T00:00:00+08:00", "end": "2026-12-31T23:59:59+08:00", "start_ms": 1, "end_ms": 2},
            "generated_at": "2026-10-27T21:30:00+08:00",
            "bots": ["2854196310"],
            "bots_detail": [{"key": "2854196310", "uin": "2854196310", "name": "Q群管家"}],
        },
        "senders": [
            {"key": "3131352968", "uin": "3131352968", "name": "晦夕", "aliases": ["晦夕", "凶狠晦夕"], "group_cards": ["凶狠晦夕"], "nicknames": ["晦夕"], "remarks": []},
            {"key": "10002", "uin": "10002", "name": "乙", "aliases": ["乙"], "group_cards": [], "nicknames": [], "remarks": []},
        ],
        "blocks": {
            "order": ["media.biggest", "media.fileSize", "msg.count"],
            "items": {
                "media.biggest": {
                    "payload": {
                        "prim": "record",
                        "value": 12288,
                        "display": "12.0 KB",
                        "who": "晦夕",
                        "ts": 1,
                        "text": "",
                        "filename": "体检报告.pdf",
                        "unit": "MB",
                        "note": "",
                    }
                },
                "media.fileSize": {
                    "payload": {
                        "prim": "rank",
                        "rows": [
                            {"rank": 1, "key": "3131352968", "uin": "3131352968", "name": "晦夕", "value": 2048, "display": "2.0 KB", "filename": "体检报告.pdf"},
                            {"rank": 2, "key": "10002", "uin": "10002", "name": "乙", "value": 1024, "display": "1.0 KB", "filename": "报名表.docx"},
                        ],
                        "unit": "B",
                        "note": "",
                    }
                },
                "msg.count": {
                    "payload": {
                        "prim": "rank",
                        "rows": [
                            {"rank": 1, "key": "3131352968", "uin": "3131352968", "name": "晦夕", "value": 100, "display": "100"},
                        ],
                        "unit": "条",
                        "note": "",
                    }
                },
            },
        },
        "avatars": {"3131352968": "data:image/png;base64,AAA", "10002": "data:image/png;base64,BBB"},
    }


# ------------------------------------------------------------ 模式与默认值


def test_default_mode_is_private() -> None:
    """默认什么都不隐藏：本地自己看的报告不该被动手脚。"""

    policy = PrivacyPolicy()
    assert policy.mode == "private"
    assert policy.hide == frozenset()
    assert MODE_FIELDS["private"] == frozenset()


def test_private_mode_keeps_everything() -> None:
    report = _report()
    out, stats = apply_privacy(report, PrivacyPolicy.from_mode("private"), avatar_by_uin=report["avatars"])
    assert out["meta"]["group_name"] == "骐德岛白开水品鉴中心"
    assert out["meta"]["group_id"] == "926399373"
    assert out["senders"][0]["uin"] == "3131352968"
    assert out["avatars"] == report["avatars"]
    assert stats.anonymized_senders == 0


def test_share_mode_hides_group_id_and_uins_but_keeps_group_name() -> None:
    policy = PrivacyPolicy.from_mode("share")
    out, stats = apply_privacy(_report(), policy)

    assert out["meta"]["group_name"] == "骐德岛白开水品鉴中心", "share 不该隐藏群名"
    assert out["meta"]["group_id"] == ""
    assert all(row["uin"] == "" for row in out["senders"])
    assert stats.anonymized_senders == 2


def test_public_mode_hides_group_name_time_and_avatars() -> None:
    policy = PrivacyPolicy.from_mode("public")
    out, stats = apply_privacy(_report(), policy)

    assert out["meta"]["group_name"] == ""
    assert out["meta"]["group_id"] == ""
    assert out["avatars"] == {}
    assert stats.stripped_avatars == 2
    # 精确时间必须粗化到「日」
    assert "T" not in out["meta"]["generated_at"]
    assert "start_ms" not in out["meta"]["time_range"]


def test_custom_policy_only_hides_what_is_listed() -> None:
    policy = PrivacyPolicy.custom({"filename"})
    assert policy.hides("filename") is True
    assert policy.hides("uin") is False
    out, stats = apply_privacy(_report(), policy)
    assert out["senders"][0]["uin"] == "3131352968"
    items = out["blocks"]["items"]
    assert items["media.biggest"]["payload"]["filename"] == ""
    assert items["media.fileSize"]["payload"]["rows"][0]["filename"] == ""
    # 两张不同文件名的行都抹了：biggest 一条 + fileSize 两行
    assert stats.stripped_filenames == 3


# ------------------------------------------------------------ 换键语义


def test_hidden_uin_is_swapped_not_deleted_and_names_are_consistent() -> None:
    """同一个人在同一条榜单上必须拿到同一个假名。"""

    policy = PrivacyPolicy.from_mode("share")
    out, _stats = apply_privacy(_report(), policy)

    by_key = {row["key"]: row for row in out["senders"]}
    assert set(by_key) == {ANON_PREFIX + "01", ANON_PREFIX + "02"}
    # 发言最多那条榜的第一行，名字必须与 senders 里那个人的假名一致
    top = out["blocks"]["items"]["msg.count"]["payload"]["rows"][0]
    assert top["name"] in by_key
    assert top["name"].startswith(ANON_PREFIX)
    assert top["uin"] == "", "原始 QQ 号必须清空"
    #: key 是身份键，脱敏后是假名：前端拿它做列表 :key 与头像聚合，
    #: 清空会让一屏几行撞成同一个空 key。它不是「QQ 号」，留着不算泄漏。
    assert top["key"] == top["name"], "身份键应当与假名一致"


def test_alias_map_is_ordered_by_message_count_desc() -> None:
    """假名按发言量降序分配：1 号永远是话最多的那个人。"""

    senders = [
        {"key": "a", "uin": "a", "message_count": 10},
        {"key": "b", "uin": "b", "message_count": 99},
        {"key": "c", "uin": "c", "message_count": 50},
    ]
    alias = build_alias_map(senders)
    assert alias["b"] == ANON_PREFIX + "01"
    assert alias["c"] == ANON_PREFIX + "02"
    assert alias["a"] == ANON_PREFIX + "03"
    assert ANON_PREFIX == "群友", "假名是「群友01」，中间没有空格"


def test_block_payloads_are_anonymized_too() -> None:
    """分析项载荷里的 uin 与显示名同样要换：这是后加的顶层键，最容易漏。"""

    out, stats = apply_privacy(_report(), PrivacyPolicy.from_mode("share"))

    for key in ("media.fileSize", "msg.count"):
        for row in out["blocks"]["items"][key]["payload"]["rows"]:
            assert row["uin"] == "", "%s 的 uin 没清" % key
            assert row["name"].startswith(ANON_PREFIX), "%s 的 name 没换" % key
    # biggest 的 who 也要换
    assert out["blocks"]["items"]["media.biggest"]["payload"]["who"].startswith(ANON_PREFIX)
    assert stats.anonymized_blocks > 0


def test_avatars_are_rekeyed_to_pseudonyms() -> None:
    report = _report()
    out, _ = apply_privacy(report, PrivacyPolicy.from_mode("share"), avatar_by_uin=report["avatars"])
    assert len(out["avatars"]) == 2
    assert all(key.startswith(ANON_PREFIX) for key in out["avatars"])
    # data URI 本身不该被改写
    assert set(out["avatars"].values()) == set(report["avatars"].values())


def test_apply_privacy_does_not_mutate_input() -> None:
    report = _report()
    before = repr(report)
    apply_privacy(report, PrivacyPolicy.from_mode("public"))
    assert repr(report) == before, "apply_privacy 必须深拷贝，不能改入参"


# ------------------------------------------------------------ 自检


def test_assert_clean_passes_after_apply_and_fails_before() -> None:
    policy = PrivacyPolicy.from_mode("share")
    raw = _report()
    assert assert_clean(raw, policy), "未裁剪的报告必须被 assert_clean 抓到"

    clean, _ = apply_privacy(raw, policy)
    assert assert_clean(clean, policy) == []


def test_assert_clean_flags_leaked_avatar_in_public_mode() -> None:
    policy = PrivacyPolicy.from_mode("public")
    raw = _report()
    problems = assert_clean(raw, policy)
    assert any("avatars" in p for p in problems)
    assert any("group_name" in p for p in problems)
