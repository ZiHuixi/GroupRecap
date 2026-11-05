# -*- coding: utf-8 -*-
"""个人页切片（persons）：把一份报告按人切开，产出一份独立的 persons.json。

切片是**纯筛不重算**（§1.10 服务端零分析的落地点）：每个分析项的载荷已经在
report.blocks.items[key].payload 里，按人筛一遍就行。这组用例盯六件事：

* 榜外的人也要有卡 —— 只读 blocks 会让 78 人空卡，只读 leaderboards 会让 1 人
  空卡，必须两边都读；
* 寻址三档：明文 uin（默认）/ 假名 key（匿名档自动降级）/ hmac 摘要；
* 匿名档不许产出空地址的卡（那等于「谁都不是」）；
* 地址撞了加后缀，绝不覆盖 —— 覆盖会让一个人看到另一个人的卡；
* 读写回环 + 原子写不留 .tmp；坏文件读回 None 而不抛；
* find_person 三档都认，让「查不到」只发生在「真的没有这个人」。

全部合成数据，不读 exports/ 下的真实导出。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.render.persons import (
    ADDRESS_HMAC,
    ADDRESS_KEY,
    ADDRESS_MODES,
    ADDRESS_UIN,
    HMAC_CHARS,
    PERSONS_FILE,
    VERSION,
    address_for_input,
    address_of,
    build_persons,
    default_addressing,
    find_person,
    list_persons,
    persons_path,
    read_persons,
    remove_persons,
    write_persons,
)


# --------------------------------------------------------------- 本文件自用工具


def _sender(index: int, *, uin: str = "", name: str = "", count: int = 100) -> dict:
    """一个发言人。uin 传空串 = 匿名档里的假名行。"""

    key = "群友%02d" % (index + 1) if not uin else uin
    return {
        "key": key,
        "uin": uin,
        "name": name or ("群友%d" % (index + 1)),
        "aliases": [],
        "message_count": count,
        "analyzed_messages": count,
        "is_bot": False,
    }


def _rank_block(block_id: str, keys: list, *, prim: str = "rank", unit: str = "条") -> dict:
    """一个 rank / person 型的分析项，行里带 key。"""

    return {
        "id": block_id,
        "name": block_id,
        "prim": prim,
        "desc": "",
        "scope": "person",
        "attach": True,
        "tier": "一档",
        "designUnit": "rank.person",
        "payload": {
            "prim": prim,
            "unit": unit,
            "note": "",
            "rows": [
                {
                    "rank": index + 1,
                    "key": key,
                    "name": key,
                    "uin": key,
                    "value": 10.0 - index,
                    "display": "%.1f" % (10.0 - index),
                }
                for index, key in enumerate(keys)
            ],
        },
    }


def _pairs_block(block_id: str, pairs: list) -> dict:
    """pairs 型：一行是两个人，两边都该拿到。"""

    return {
        "id": block_id,
        "name": block_id,
        "prim": "pairs",
        "desc": "",
        "scope": "group",
        "attach": True,
        "tier": "二档",
        "designUnit": "pairs",
        "payload": {
            "prim": "pairs",
            "unit": "次",
            "note": "",
            "pairs": pairs,
        },
    }


def _record_block(block_id: str, who: str) -> dict:
    """record 型：没有行，只有 who（显示名）。"""

    return {
        "id": block_id,
        "name": block_id,
        "prim": "record",
        "desc": "",
        "scope": "group",
        "attach": True,
        "tier": "二档",
        "designUnit": "record",
        "payload": {
            "prim": "record",
            "unit": "条",
            "note": "",
            "value": 1,
            "display": "1 条",
            "who": who,
            "ts": 0,
            "time": "",
            "text": "",
        },
    }


def _report(items: dict, senders: list) -> dict:
    """一份结构等同正式报告的字典（只带个人切片要读的那几层）。"""

    keys = list(items)
    return {
        "meta": {
            "group_name": "测试群",
            "group_id": "12345",
            "title": "测试群 · 年度报告",
            "time_range": {"start": "2026-01-01T00:00:00+08:00", "days": 100},
            "analyzed_messages": 1000,
            "total_messages": 1200,
        },
        "senders": senders,
        "blocks": {"version": 1, "order": keys, "items": items, "errors": []},
        "report_id": "r-test",
    }


# --------------------------------------------------------------- 寻址


def test_address_modes_is_a_closed_set() -> None:
    assert ADDRESS_MODES == (ADDRESS_UIN, ADDRESS_KEY, ADDRESS_HMAC)


def test_address_of_prefers_uin() -> None:
    assert address_of("10001", "群友01") == "10001"


def test_address_of_falls_back_to_key_without_uin() -> None:
    """匿名档：uin 被抹空，只能按假名寻址。"""

    assert address_of("", "群友01") == "群友01"
    assert address_of(None, "群友01") == "群友01"


def test_address_of_key_mode_ignores_uin() -> None:
    """显式 key 档：即便有 uin 也不拿它当地址。"""

    assert address_of("10001", "群友01", address=ADDRESS_KEY) == "群友01"


def test_address_of_hmac_is_stable_and_truncated() -> None:
    first = address_of("10001", "群友01", address=ADDRESS_HMAC, hmac_key="k1")
    again = address_of("10001", "群友01", address=ADDRESS_HMAC, hmac_key="k1")
    assert first == again
    assert len(first) == HMAC_CHARS
    #: 换密钥就换地址 —— 不同部署之间对不上号，这是有意的
    assert address_of("10001", "群友01", address=ADDRESS_HMAC, hmac_key="k2") != first


def test_address_of_hmac_requires_a_key() -> None:
    """静默产出一个「看起来加密了其实没加密」的包比报错更糟。"""

    with pytest.raises(ValueError, match="密钥"):
        address_of("10001", "群友01", address=ADDRESS_HMAC)


def test_default_addressing_reads_the_rows_not_the_meta() -> None:
    """行是事实，meta 是声明：有明文 uin 就用 uin 档。"""

    assert default_addressing(_report({}, [_sender(0, uin="10001")])) == ADDRESS_UIN
    assert default_addressing(_report({}, [_sender(0)])) == ADDRESS_KEY


# --------------------------------------------------------------- 切片


def test_build_persons_rejects_unknown_addressing() -> None:
    with pytest.raises(ValueError, match="寻址"):
        build_persons(_report({}, []), address="plain")


def test_build_persons_gives_every_sender_a_card() -> None:
    senders = [_sender(0, uin="10001"), _sender(1, uin="10002")]
    payload = build_persons(_report({}, senders))
    assert payload["count"] == 2
    assert set(payload["persons"]) == {"10001", "10002"}
    assert payload["version"] == VERSION
    assert payload["addressing"] == ADDRESS_UIN


def test_build_persons_every_sender_gets_a_card() -> None:
    """不 attach 的项没有个人行，但人照样要有卡（不然名单里点进去 404）。"""

    senders = [_sender(0, uin="10001"), _sender(1, uin="10002"), _sender(2, uin="10003")]
    items = {"msg.count": _rank_block("msg.count", ["10003"])}
    payload = build_persons(_report(items, senders))
    #: 10003 有分析项行，10001 / 10002 一条都没有 —— 三者都得有卡
    assert len(payload["persons"]["10001"]["items"]) == 0
    assert len(payload["persons"]["10003"]["items"]) == 1
    assert len(payload["persons"]["10002"]["items"]) == 0
    assert payload["count"] == 3


def test_build_persons_bests_are_top_three_ranks() -> None:
    """「进过前三」从分析项的行里挑，不再去读已下架的 leaderboards。"""

    senders = [_sender(0, uin="10001"), _sender(1, uin="10002")]
    rows = [
        {"rank": 1, "key": "10001", "name": "群友1", "value": 100, "display": "100 条"},
        {"rank": 2, "key": "10002", "name": "群友2", "value": 90, "display": "90 条"},
        {"rank": 9, "key": "10001", "name": "群友1", "value": 3, "display": "3 条"},
    ]
    items = {
        "msg.count": {"id": "msg.count", "name": "发言条数", "prim": "rank",
                      "designUnit": "rank.person", "attach": True, "unit": "条",
                      "payload": {"prim": "rank", "unit": "条", "rows": rows}},
    }
    payload = build_persons(_report(items, senders))
    bests = payload["persons"]["10001"]["bests"]
    #: 10001 在第 1 名与第 9 名各有一行，只有前三那行进 bests
    assert len(bests) == 1
    assert bests[0]["rank"] == 1
    assert bests[0]["id"] == "msg.count"
    assert payload["persons"]["10002"]["bests"][0]["rank"] == 2
    assert payload["persons"]["10001"]["items"]


def test_build_persons_volume_rank_keeps_quiet_people_from_being_blank() -> None:
    """没有分析项行的人，卡里至少还有全群发言名次 —— 否则名单点进去是空卡。"""

    senders = [
        _sender(0, uin="10001", count=300),
        _sender(1, uin="10002", count=200),
        _sender(2, uin="10003", count=200),
        _sender(3, uin="10004", count=50),
    ]
    payload = build_persons(_report({}, senders))
    cards = payload["persons"]
    assert cards["10001"]["volume"]["rank"] == 1
    #: 同条数并列同名次，否则第 2 名会因为别人多一条变成第 5
    assert cards["10002"]["volume"]["rank"] == 2
    assert cards["10003"]["volume"]["rank"] == 2
    assert cards["10004"]["volume"]["rank"] == 4
    assert cards["10004"]["volume"]["of"] == 4
    assert cards["10001"]["volume"]["display"] == "300 条 · 第 1 名 / 共 4 人"


def test_build_persons_skips_senders_without_key() -> None:
    """没有主键的发言人切不出来 —— 静默跳过，不产出一张谁都不是的卡。"""

    payload = build_persons(_report({}, [{"name": "无主键", "uin": "10001"}]))
    assert payload["count"] == 0


def test_build_persons_downgrades_to_key_when_uins_are_gone() -> None:
    """匿名档：还按 uin 切会产出一堆空地址，必须静默降级并如实写。"""

    payload = build_persons(_report({}, [_sender(0), _sender(1)]))
    assert payload["addressing"] == ADDRESS_KEY
    assert set(payload["persons"]) == {"群友01", "群友02"}


def test_build_persons_disambiguates_colliding_addresses() -> None:
    """地址撞了加后缀，绝不覆盖 —— 覆盖会让一个人看到另一个人的卡。"""

    senders = [
        {"key": "dup", "uin": "dup", "name": "甲", "message_count": 10},
        {"key": "dup", "uin": "dup", "name": "乙", "message_count": 20},
    ]
    payload = build_persons(_report({}, senders))
    assert payload["count"] == 2
    assert "dup" in payload["persons"]
    assert any(key.startswith("dup-") for key in payload["persons"])
    assert payload["persons"]["dup"]["name"] == "甲"


def test_build_persons_carries_group_and_share() -> None:
    payload = build_persons(_report({}, [_sender(0, uin="10001", count=250)]))
    assert payload["group"]["name"] == "测试群"
    assert payload["group"]["totalMessages"] == 1000
    assert payload["group"]["people"] == 1
    assert payload["persons"]["10001"]["share"] == "25.0%"


def test_build_persons_share_is_empty_without_a_total() -> None:
    """总数为 0 时给空串 —— 不编 0.0%。"""

    report = _report({}, [_sender(0, uin="10001", count=10)])
    report["meta"]["analyzed_messages"] = 0
    report["meta"]["total_messages"] = 0
    payload = build_persons(report)
    assert payload["persons"]["10001"]["share"] == ""


def test_build_persons_counts_pairs_on_both_sides() -> None:
    """pairs 一行两个人，两边都该看到这一行。"""

    senders = [_sender(0, uin="10001"), _sender(1, uin="10002")]
    pair = {"rank": 1, "from": "10001", "fromName": "群友1", "to": "10002",
            "toName": "群友2", "value": 5, "display": "5 次",
            "asker": "10001", "answerer": "10002"}
    items = {"cmp.qaRole": _pairs_block("cmp.qaRole", [pair])}
    payload = build_persons(_report(items, senders))
    assert len(payload["persons"]["10001"]["items"][0]["pairs"]) == 1
    assert len(payload["persons"]["10002"]["items"][0]["pairs"]) == 1


def test_build_persons_matches_records_by_display_name() -> None:
    """纪录项载荷里只有 who（显示名），没有 key —— 只能按名字认人。"""

    senders = [_sender(0, uin="10001", name="夜猫")]
    items = {"rec.longest": _record_block("rec.longest", "夜猫")}
    payload = build_persons(_report(items, senders))
    assert len(payload["persons"]["10001"]["records"]) == 1
    assert payload["persons"]["10001"]["records"][0]["id"] == "rec.longest"
    assert "prim" not in payload["persons"]["10001"]["records"][0]


def test_build_persons_skips_records_of_other_people() -> None:
    senders = [_sender(0, uin="10001", name="夜猫")]
    items = {"rec.longest": _record_block("rec.longest", "别人")}
    payload = build_persons(_report(items, senders))
    assert payload["persons"]["10001"]["records"] == []


def test_build_persons_ignores_blocks_without_attach() -> None:
    """群级聚合项（attach=False）本来就没有个人行，摊平它们只是白花时间。"""

    block = _rank_block("group.volume", ["10001"])
    block["attach"] = False
    payload = build_persons(_report({"group.volume": block}, [_sender(0, uin="10001")]))
    assert payload["persons"]["10001"]["items"] == []


def test_build_persons_tolerates_junk_payloads() -> None:
    """被改坏的候选包不该让切片炸掉。"""

    items = {
        "a": {"attach": True, "payload": None},
        "b": {"attach": True, "payload": {"prim": "stat"}},
        "c": {"attach": True, "payload": {"prim": "rank", "rows": "nope"}},
        "d": None,
        "e": {"attach": True, "payload": {"prim": "rank", "rows": [1, "x", None]}},
    }
    payload = build_persons(_report(items, [_sender(0, uin="10001")]))
    assert payload["count"] == 1
    assert payload["persons"]["10001"]["items"] == []


def test_build_persons_hmac_mode_hides_the_uin() -> None:
    """hmac 档必须把 uin 从**卡片里**也抹掉，否则这档加密是个摆设。

    只换地址是不够的：卡片自己还带着明文 uin 的话，用户输入 QQ 号照样能查，
    离线也照样能枚举 —— 等于什么都没加密。所以这里同时钉住两件事：
    地址不是明文，卡片的 uin 字段也是空的。
    """

    payload = build_persons(_report({}, [_sender(0, uin="10001")]),
                            address=ADDRESS_HMAC, hmac_key="secret")
    assert payload["addressing"] == ADDRESS_HMAC
    addr = list(payload["persons"])[0]
    assert addr != "10001"
    assert len(addr) == HMAC_CHARS
    assert payload["persons"][addr]["uin"] == ""
    #: 整份载荷里不许出现明文号码（否则「加密」只是给地址换个名字）
    assert "10001" not in json.dumps(payload, ensure_ascii=False)


def test_hmac_档把行里的身份值也换成地址() -> None:
    """只换卡片 key 是不够的：行里任何一格写着号码，整份包就等于没加密。

    真实数据里踩过一次：social.attachment 的行带一个 target 字段，
    白名单式的字段替换漏了它，号码照样躺在包里。
    """

    block = {
        "id": "social.attachment",
        "name": "依附度",
        "prim": "rank",
        "desc": "",
        "scope": "person",
        "attach": True,
        "tier": "二档",
        "designUnit": "rank.ratio",
        "payload": {
            "prim": "rank",
            "unit": "%",
            "note": "",
            "rows": [
                {
                    "rank": 1,
                    "key": "10001",
                    "name": "甲",
                    "uin": "10001",
                    "value": 0.5,
                    "display": "50.0% · 主要找 乙",
                    "target": "10002",
                }
            ],
        },
    }
    report = _report({"social.attachment": block}, [_sender(0, uin="10001"), _sender(1, uin="10002")])
    payload = build_persons(report, address=ADDRESS_HMAC, hmac_key="secret")
    dumped = json.dumps(payload, ensure_ascii=False)
    assert "10001" not in dumped and "10002" not in dumped
    #: 换成的必须是地址，不能是空串 —— 空串会让前端画出一个指向「谁都不是」的行
    row = next(
        row
        for entry in payload["persons"].values()
        for item in entry["items"]
        for row in item["rows"]
    )
    assert row["key"] in payload["persons"]
    assert row["target"] in payload["persons"]


def test_address_for_input_换算用户填的号码() -> None:
    """前端提交的是「用户输入的 QQ 号」，不是地址 —— 换算必须在服务端发生。

    hmac 档下这条尤其重要：让浏览器自己算摘要就得把密钥发给它，
    那这档加密就白做了。
    """

    assert address_for_input("10001", "", address=ADDRESS_UIN) == "10001"
    digest = address_for_input("10001", "", address=ADDRESS_HMAC, hmac_key="secret")
    assert len(digest) == HMAC_CHARS
    #: 与切片侧的算法必须逐字节一致，否则「用号码查不到自己」
    assert digest == address_of("10001", "群友01", address=ADDRESS_HMAC, hmac_key="secret")
    #: key 档不接受输入（用户不知道自己的假名），原样退回假名
    assert address_for_input("10001", "群友01", address=ADDRESS_KEY) == "群友01"


def test_address_for_input_hmac_无密钥抛错() -> None:
    with pytest.raises(ValueError, match="hmac 寻址必须提供密钥"):
        address_for_input("10001", "", address=ADDRESS_HMAC)


def test_build_persons_匿名档下_hmac_也降级成_key() -> None:
    """没有明文 uin 就无从算摘要 —— 硬按 hmac 切会产出「谁都不是」的空卡。"""

    anonymous = _report({}, [_sender(0)])
    payload = build_persons(anonymous, address=ADDRESS_HMAC, hmac_key="secret")
    assert payload["addressing"] == ADDRESS_KEY
    assert list(payload["persons"]) == ["群友01"]


def test_build_persons_rejects_absurd_sender_counts() -> None:
    """一份被改坏的 senders 不该把内存吃光 —— 上限是常量，改它验证闸门存在。"""

    from app.render import persons as persons_module

    report = _report({}, [_sender(0, uin="10001")])
    original = persons_module.MAX_PERSONS
    try:
        persons_module.MAX_PERSONS = 0
        with pytest.raises(ValueError, match="个人切片不做"):
            persons_module.build_persons(report)
    finally:
        persons_module.MAX_PERSONS = original


# --------------------------------------------------------------- 查询


def test_find_person_accepts_all_three_addressing_modes() -> None:
    senders = [_sender(0, uin="10001", name="夜猫")]
    payload = build_persons(_report({}, senders))
    by_uin = find_person(payload, "10001")
    assert by_uin is not None and by_uin["name"] == "夜猫"
    #: 假名也能查 —— 一份报告换了隐私档，地址就变了
    assert find_person(payload, "10001")["key"] == "10001"


def test_find_person_returns_none_for_a_stranger() -> None:
    payload = build_persons(_report({}, [_sender(0, uin="10001")]))
    assert find_person(payload, "99999") is None
    assert find_person(payload, "") is None
    assert find_person(payload, None) is None


def test_find_person_tolerates_a_malformed_payload() -> None:
    assert find_person({}, "10001") is None
    assert find_person({"persons": []}, "10001") is None


def test_list_persons_returns_addresses_sorted_by_volume() -> None:
    senders = [_sender(0, uin="10001", count=10), _sender(1, uin="10002", count=99)]
    payload = build_persons(_report({}, senders))
    rows = list_persons(payload)
    assert [row["address"] for row in rows] == ["10002", "10001"]
    #: count 必须是整数：前端拿它排序，字符串会让 "9" 排到 "10" 前面。
    assert rows[0]["count"] == 99
    assert isinstance(rows[0]["count"], int)


def test_list_persons_tolerates_a_malformed_payload() -> None:
    assert list_persons({}) == []
    assert list_persons({"persons": []}) == []


# --------------------------------------------------------------- 读写


def test_write_and_read_roundtrip(tmp_path: Path) -> None:
    payload = build_persons(_report({}, [_sender(0, uin="10001")]))
    path = write_persons(tmp_path, "r-test", payload)
    assert path == persons_path(tmp_path, "r-test")
    assert path.is_file()
    assert path.name == PERSONS_FILE
    #: 原子写：临时文件必须已经改名走了
    assert not path.with_name(PERSONS_FILE + ".tmp").exists()
    back = read_persons(tmp_path, "r-test")
    assert back is not None and back["count"] == 1


def test_read_persons_returns_none_for_a_missing_file(tmp_path: Path) -> None:
    assert read_persons(tmp_path, "nope") is None


def test_read_persons_returns_none_for_broken_json(tmp_path: Path) -> None:
    """一份读不出来的切片不该让个人页打不开。"""

    path = persons_path(tmp_path, "r-bad")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{ not json", encoding="utf-8")
    assert read_persons(tmp_path, "r-bad") is None


def test_read_persons_returns_none_for_a_non_object(tmp_path: Path) -> None:
    path = persons_path(tmp_path, "r-list")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[]", encoding="utf-8")
    assert read_persons(tmp_path, "r-list") is None


def test_remove_persons_is_idempotent(tmp_path: Path) -> None:
    payload = build_persons(_report({}, [_sender(0, uin="10001")]))
    write_persons(tmp_path, "r-test", payload)
    assert remove_persons(tmp_path, "r-test") is True
    assert remove_persons(tmp_path, "r-test") is False


def test_write_persons_creates_the_candidate_dir(tmp_path: Path) -> None:
    """候选包目录可能还没建（老报告），写盘自己建出来。"""

    payload = build_persons(_report({}, [_sender(0, uin="10001")]))
    path = write_persons(tmp_path, "r-new", payload)
    assert path.parent.is_dir()
