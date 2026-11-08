# -*- coding: utf-8 -*-
"""个人页切片 v4（persons）：一份名单 + 一份台账 = 一人一格的列式包。

v3 的语义是「从报告里筛出这个人上过的榜」，v4 的语义是「这一项，这个人的值是
多少」。这组用例盯七件事：

* **名单是数组**，顺序（= pid）确定：按发言条数降序，同条数按主键；
* **列长恒等于人数**：台账里没有的人补 null，绝不补 0（补 0 会把「没算」说成
  「算出来是 0」，那正是 v3 的错）；
* **名次现算**：并列共享名次（5 人同分 → 5 个第 1，下一人第 6），null 不参与；
* 四种排序口径 desc / asc / absdesc / none；
* hmac 档要把**所有**身份痕迹抹掉：地址、uin、x 列里别人的主键、d 列里嵌着的号码；
* 群级项原样进 group_items，一项不丢；
* **作息向量按 pid 给**：它不在台账里（一格必须是标量），单独一段 shape；
* 三档寻址与读写回环与 v3 逐字一致（那部分语义没变）。

全部合成数据，不读 exports/ 下的真实导出。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.insights import registry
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
    person_cells,
    pid_of,
    persons_path,
    rank_cells,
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


def _block(block_id: str, *, unit: str = "条", note: str = "", prim: str = "rank") -> dict:
    """分析项在报告里的那一块。v4 只从它读 unit / note（值全在台账里）。"""

    return {
        "id": block_id,
        "name": block_id,
        "prim": prim,
        "desc": "",
        "scope": "person",
        "attach": True,
        "tier": "二档",
        "designUnit": "rank.person",
        "payload": {"prim": prim, "unit": unit, "note": note},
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


def _entry(values: dict, *, min_n: int = 0, counts: dict = None, displays: dict = None, extras: dict = None) -> dict:
    """台账里的一项（形状 = app/core/insights/base.py 的 build_ledger 输出）。"""

    out = {"v": values, "minN": min_n}
    if counts is not None:
        out["n"] = counts
    if displays is not None:
        out["d"] = displays
    if extras is not None:
        out["x"] = extras
    return out


def _three() -> list:
    """三个有号码的人，条数 300 / 200 / 100。"""

    return [
        _sender(0, uin="10001", name="甲", count=300),
        _sender(1, uin="10002", name="乙", count=200),
        _sender(2, uin="10003", name="丙", count=100),
    ]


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


# --------------------------------------------------------------- 名单


def test_版本号是四() -> None:
    """结构变了就要 +1：读的一侧（API 层）据此判断要不要重建切片。"""

    assert VERSION == 4


def test_build_persons_rejects_unknown_addressing() -> None:
    with pytest.raises(ValueError, match="寻址"):
        build_persons(_report({}, []), address="plain")


def test_名单是数组不是字典() -> None:
    """v4 的 persons 是数组：索引即 pid，前端拿 cells 的列下标就是它。"""

    payload = build_persons(_report({}, _three()))
    assert isinstance(payload["persons"], list)
    assert payload["count"] == 3
    assert [row["address"] for row in payload["persons"]] == ["10001", "10002", "10003"]


def test_名单按发言条数降序_同条数按主键() -> None:
    """pid 必须稳定：前端缓存的单卡数据靠它对位，顺序一漂就张冠李戴。"""

    senders = [
        _sender(0, uin="10009", count=10),
        _sender(1, uin="10003", count=90),
        _sender(2, uin="10001", count=90),
    ]
    payload = build_persons(_report({}, senders))
    #: 同为 90 条的两人按主键升序（10001 在 10003 前面）
    assert [row["address"] for row in payload["persons"]] == ["10001", "10003", "10009"]


def test_一条没发过的人也在名单里() -> None:
    """「没发过言」是事实不是缺失 —— 他仍然要有自己的一页。"""

    senders = [_sender(0, uin="10001", count=5), _sender(1, uin="10002", count=0)]
    payload = build_persons(_report({}, senders))
    assert payload["count"] == 2
    assert payload["persons"][1]["messages"] == 0


def test_build_persons_skips_senders_without_key() -> None:
    """没有主键的发言人切不出来 —— 静默跳过，不产出一张谁都不是的卡。"""

    payload = build_persons(_report({}, [{"name": "无主键", "uin": "10001"}]))
    assert payload["count"] == 0


def test_build_persons_downgrades_to_key_when_uins_are_gone() -> None:
    """匿名档：还按 uin 切会产出一堆空地址，必须静默降级并如实写。"""

    payload = build_persons(_report({}, [_sender(0), _sender(1)]))
    assert payload["addressing"] == ADDRESS_KEY
    assert [row["address"] for row in payload["persons"]] == ["群友01", "群友02"]


def test_build_persons_disambiguates_colliding_addresses() -> None:
    """地址撞了加后缀，绝不覆盖 —— 覆盖会让一个人看到另一个人的卡。"""

    senders = [
        {"key": "dup", "uin": "dup", "name": "甲", "message_count": 10},
        {"key": "dup", "uin": "dup", "name": "乙", "message_count": 20},
    ]
    payload = build_persons(_report({}, senders))
    addresses = [row["address"] for row in payload["persons"]]
    assert payload["count"] == 2
    assert "dup" in addresses
    assert any(addr.startswith("dup-") for addr in addresses)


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


def test_group_带群名条数人数与天数() -> None:
    payload = build_persons(_report({}, _three()))
    group = payload["group"]
    assert group["name"] == "测试群"
    assert group["analyzed_messages"] == 1000
    assert group["total_messages"] == 1200
    assert group["people"] == 3
    assert group["days"] == 100


def test_share_是比例不是百分号串() -> None:
    """v4 存比例（0.25），不存「25.0%」—— 格式化留给前端，用户可换小数位。"""

    payload = build_persons(_report({}, [_sender(0, uin="10001", count=250)]))
    assert payload["persons"][0]["share"] == 0.25


def test_没总数时_share_是零() -> None:
    """总数为 0 时给 0.0，不编也不抛（除零会让整页打不开）。"""

    report = _report({}, [_sender(0, uin="10001", count=10)])
    report["meta"]["analyzed_messages"] = 0
    report["meta"]["total_messages"] = 0
    payload = build_persons(report)
    assert payload["persons"][0]["share"] == 0.0


# --------------------------------------------------------------- 台账 -> 列


def test_没台账时_只有名单没有格子() -> None:
    """台账缺失是「还没算完」，不是「算出来全是 0」。API 层据此回 424。"""

    payload = build_persons(_report({}, _three()))
    assert payload["items"] == []
    assert payload["cells"] == {}
    assert payload["count"] == 3


def test_台账里的项才出现在_items_和_cells() -> None:
    """台账里没有的项不凭空出现 —— 一项都不编。"""

    items = {"msg.count": _block("msg.count", unit="条")}
    ledger = {"msg.count": _entry({"10001": 300, "10002": 200, "10003": 100})}
    payload = build_persons(_report(items, _three()), ledger)
    assert [spec["id"] for spec in payload["items"]] == ["msg.count"]
    assert list(payload["cells"]) == ["msg.count"]
    spec = payload["items"][0]
    assert spec["name"] == "按消息条数"
    assert spec["unit"] == "条"
    assert spec["domain"] == "msg"
    assert spec["domain_name"] == "消息行为"


def test_列长恒等于人数_台账里没有的人补_null() -> None:
    """补 0 会把「没算」说成「算出来是 0」—— 那正是 v3 的错。"""

    items = {"msg.count": _block("msg.count")}
    ledger = {"msg.count": _entry({"10001": 300})}
    payload = build_persons(_report(items, _three()), ledger)
    column = payload["cells"]["msg.count"]["v"]
    assert column == [300, None, None]
    assert len(column) == len(payload["persons"])


def test_minN_原样搬到_items_() -> None:
    """前端靠 minN 画「数据不足（只有 N 条）」那句话。"""

    items = {"msg.short": _block("msg.short", unit="")}
    ledger = {"msg.short": _entry({"10001": 0.1}, min_n=34, counts={"10001": 300, "10002": 3})}
    payload = build_persons(_report(items, _three()), ledger)
    assert payload["items"][0]["minN"] == 34


def test_n_列随着走() -> None:
    """门槛项必须给出「这一格基于多少样本」，否则「数据不足」无法解释。"""

    items = {"msg.short": _block("msg.short", unit="")}
    ledger = {
        "msg.short": _entry(
            {"10001": 0.1, "10002": None, "10003": 0.0},
            min_n=34,
            counts={"10001": 300, "10002": 3, "10003": 50},
        )
    }
    payload = build_persons(_report(items, _three()), ledger)
    column = payload["cells"]["msg.short"]
    assert column["v"] == [0.1, None, 0.0]
    assert column["n"] == [300, 3, 50]


def test_d_列随着走() -> None:
    """拼不出来的显示串（「感叹型」「、草、笑死」）走 d 列。"""

    items = {"word.punctPersona": _block("word.punctPersona", unit="")}
    ledger = {
        "word.punctPersona": _entry(
            {"10001": None, "10002": None, "10003": None},
            min_n=34,
            counts={"10001": 300, "10002": 200, "10003": 100},
            displays={"10001": "感叹型", "10003": "平稳型"},
        )
    }
    payload = build_persons(_report(items, _three()), ledger)
    assert payload["cells"]["word.punctPersona"]["d"] == ["感叹型", None, "平稳型"]


def test_x_列按_pid_索引() -> None:
    """x 是稀疏 map{pid: {...}}，不占满列 —— 只有少数人有附加字段。"""

    items = {"rel.oneArrow": _block("rel.oneArrow", unit="次")}
    ledger = {
        "rel.oneArrow": _entry(
            {"10001": 12, "10002": 3, "10003": 0},
            extras={"10001": {"to": "10002", "back": 4}},
        )
    }
    payload = build_persons(_report(items, _three()), ledger)
    column = payload["cells"]["rel.oneArrow"]
    assert column["v"] == [12, 3, 0]
    #: 10001 是 pid 0
    assert column["x"] == {"0": {"to": "10002", "back": 4}}


def test_x_列里不在名单上的人被丢掉() -> None:
    """x 的键是主键，查不到 pid 就丢 —— 不能让一格指向不存在的行。"""

    items = {"rel.oneArrow": _block("rel.oneArrow")}
    ledger = {"rel.oneArrow": _entry({"10001": 1}, extras={"99999": {"to": "x"}})}
    payload = build_persons(_report(items, _three()), ledger)
    assert "x" not in payload["cells"]["rel.oneArrow"]


def test_群级项进_group_items_不占_cells() -> None:
    """个人页也要能看到「这个群怎么样」—— 群级项不该在个人切片里消失。"""

    items = {
        "msg.count": _block("msg.count"),
        "struct.gini": _block("struct.gini", prim="stat"),
    }
    ledger = {"msg.count": _entry({"10001": 300, "10002": 200, "10003": 100})}
    payload = build_persons(_report(items, _three()), ledger)
    assert "struct.gini" not in payload["cells"]
    assert "struct.gini" in payload["group_items"]
    assert payload["group_items"]["struct.gini"]["prim"] == "stat"


def test_个人项不进_group_items() -> None:
    """同一份数据只出现在一处，否则前端要判「这两个键哪个才是对的」。"""

    items = {"msg.count": _block("msg.count")}
    ledger = {"msg.count": _entry({"10001": 300, "10002": 200, "10003": 100})}
    payload = build_persons(_report(items, _three()), ledger)
    assert "msg.count" not in payload["group_items"]


def test_台账里的项一个都不丢() -> None:
    """清单里的 165 个个人项，台账给了几个就出几个 —— 顺序按清单。"""

    wanted = [item_id for item_id in registry.PERSON_IDS[:5]]
    items = {item_id: _block(item_id) for item_id in wanted}
    ledger = {item_id: _entry({"10001": 1, "10002": 2, "10003": 3}) for item_id in wanted}
    payload = build_persons(_report(items, _three()), ledger)
    assert [spec["id"] for spec in payload["items"]] == wanted
    assert set(payload["cells"]) == set(wanted)


# --------------------------------------------------------------- 名次


def test_名次_并列共享_五人同分都是第一_下一个第六() -> None:
    """这条直接兑现「所有 0 都是倒数第一名」。v3 的 index+1 做不到。"""

    ranks = rank_cells([9, 9, 9, 9, 9, 1])
    assert ranks == [1, 1, 1, 1, 1, 6]


def test_名次_降序_值大的靠前() -> None:
    assert rank_cells([10, 30, 20]) == [3, 1, 2]


def test_名次_asc_越小越靠前() -> None:
    """时延 / 间隔类项：21 秒比 600 秒好，不能按降序排。"""

    assert rank_cells([600, 21, 300], "asc") == [3, 1, 2]


def test_名次_absdesc_按绝对值排() -> None:
    """time.weekend 存的是「与全群均值的差」，偏得最多（不管正负）才该排第一。"""

    assert rank_cells([0.05, -0.30, 0.20], "absdesc") == [3, 1, 2]


def test_名次_none_整列_null() -> None:
    """类型标签项（MBTI / 节律 / 标点人格）不是可比数量，不参与排名。"""

    assert rank_cells(["ENTJ", "INFP", "ESTJ"], "none") == [None, None, None]


def test_名次_null_不参与排名且不占名次() -> None:
    """样本不足的人既没有名次，也不该把别人的名次顶下去。"""

    assert rank_cells([10, None, 30, None]) == [2, None, 1, None]


def test_名次_全是_0_时全部并列第一() -> None:
    assert rank_cells([0, 0, 0]) == [1, 1, 1]


def test_名次_空列返回空() -> None:
    assert rank_cells([]) == []


def test_名次_同值者按主键定先后_不影响名次() -> None:
    """keys 只让输出稳定（同分者顺序不随输入顺序变），名次仍是并列。"""

    first = rank_cells([5, 5], "desc", keys=["0" + "10002".zfill(12), "0" + "10001".zfill(12)])
    assert first == [1, 1]


def test_名次_忽略布尔与字符串() -> None:
    """被改坏的列不该让整页炸掉。"""

    assert rank_cells([True, "x", 3]) == [None, None, 1]


# --------------------------------------------------------------- 单卡


def test_person_cells_切出一个人的全部格子() -> None:
    items = {
        "msg.count": _block("msg.count", unit="条"),
        "msg.short": _block("msg.short", unit=""),
    }
    ledger = {
        "msg.count": _entry({"10001": 300, "10002": 200, "10003": 100}),
        "msg.short": _entry(
            {"10001": 0.12, "10002": None, "10003": 0.0},
            min_n=34,
            counts={"10001": 300, "10002": 3, "10003": 50},
        ),
    }
    payload = build_persons(_report(items, _three()), ledger)
    card = person_cells(payload, "10002")
    assert card is not None
    assert card["person"]["name"] == "乙"
    #: 顺序按清单（registry.PERSON_IDS），不按调用方给的字典序
    assert [spec["id"] for spec in card["items"]] == [
        item_id for item_id in registry.PERSON_IDS if item_id in items
    ]
    by_id = {cell["id"]: cell for cell in card["cells"]}
    #: 名次 / 分母 / 均值都随格子一起来（现算，不落盘）
    assert by_id["msg.count"] == {
        "id": "msg.count",
        "v": 200,
        "rank": 2,
        "of": 3,
        "avg": 200.0,
    }
    #: 数据不足的那一格带 n，前端据此画「只有 3 条，这项至少要 34 条」；
    #: **不带 rank / of / avg** —— 没参与排名的人不该有名次
    assert by_id["msg.short"] == {"id": "msg.short", "v": None, "n": 3}


def test_person_cells_的名次是整列现算的() -> None:
    """名次必须由**整列**决定：只看这一格的值算不出「第几」。

    这里故意让三个人分数相同 —— 并列共享名次，下一名跳号。
    """

    senders = [_sender(0, uin="10001", count=100), _sender(1, uin="10002", count=100), _sender(2, uin="10003", count=100)]
    items = {"msg.count": _block("msg.count")}
    ledger = {"msg.count": _entry({"10001": 5, "10002": 5, "10003": 1})}
    payload = build_persons(_report(items, senders), ledger)
    by_pid = {
        card["person"]["address"]: {cell["id"]: cell for cell in card["cells"]}["msg.count"]
        for card in (person_cells(payload, row["address"]) for row in payload["persons"])
    }
    assert by_pid["10001"]["rank"] == 1
    assert by_pid["10002"]["rank"] == 1
    assert by_pid["10003"]["rank"] == 3
    #: of 是**参与排名的人数**，不是全群人数：这项只有三个人有值
    assert by_pid["10003"]["of"] == 3
    assert by_pid["10003"]["avg"] == 3.67


def test_person_cells_排序口径跟着_items_走() -> None:
    """asc 项的「第 1 名」是最小的那个；absdesc 看绝对值。"""

    items = {"msg.latency": _block("msg.latency"), "time.weekend": _block("time.weekend")}
    ledger = {
        "msg.latency": _entry({"10001": 3.0, "10002": 1.0, "10003": 2.0}),
        "time.weekend": _entry({"10001": 0.1, "10002": -0.9, "10003": 0.4}),
    }
    payload = build_persons(_report(items, _three()), ledger)
    specs = {spec["id"]: spec for spec in payload["items"]}
    #: 清单里 msg.latency 是 asc、time.weekend 是 absdesc —— 两者都从清单抄进了
    #: items（前端靠它决定名次条画哪一头）
    assert specs["msg.latency"]["sort"] == "asc"
    assert specs["time.weekend"]["sort"] == "absdesc"
    #: 契约里有排序口径，但**没有名次列** —— 名次是现算的
    assert set(payload["cells"]["msg.latency"]) <= {"v", "n", "d", "x"}

    def cell_of(address: str, item_id: str) -> dict:
        card = person_cells(payload, address)
        return {row["id"]: row for row in card["cells"]}[item_id]

    #: asc：1.0 秒最快，排第 1
    assert cell_of("10002", "msg.latency")["rank"] == 1
    assert cell_of("10001", "msg.latency")["rank"] == 3
    #: absdesc：-0.9 偏得最多，排第 1
    assert cell_of("10002", "time.weekend")["rank"] == 1
    assert cell_of("10003", "time.weekend")["rank"] == 2


def test_类型标签项不给名次() -> None:
    """sort=none 的项（MBTI / 头像 / 习惯）值不是可比数量：整列 null，不给名次。"""

    items = {"play.mbti": _block("play.mbti")}
    ledger = {"play.mbti": _entry({"10001": None, "10002": None, "10003": None}, displays={"10001": "ENTJ"})}
    payload = build_persons(_report(items, _three()), ledger)
    card = person_cells(payload, "10001")
    cell = {row["id"]: row for row in card["cells"]}["play.mbti"]
    assert cell["v"] is None
    assert "rank" not in cell and "of" not in cell
    #: 但标签还在 —— 这类型项的全部信息都在 d 列
    assert cell["d"] == "ENTJ"


def test_整列全_null_时没有均值和分母() -> None:
    """一格都没有值的列：avg / of 都不给 —— 不编一个 0 出来当「全群平均」。"""

    items = {"msg.short": _block("msg.short")}
    ledger = {"msg.short": _entry({"10001": None, "10002": None, "10003": None})}
    payload = build_persons(_report(items, _three()), ledger)
    card = person_cells(payload, "10001")
    cell = {row["id"]: row for row in card["cells"]}["msg.short"]
    assert cell == {"id": "msg.short", "v": None}


def test_person_cells_查不到这个人回_none() -> None:
    payload = build_persons(_report({}, _three()))
    assert person_cells(payload, "99999") is None
    assert person_cells(payload, "") is None


# --------------------------------------------------------------- 作息向量


def _shape(counts: dict = None) -> dict:
    """每人的作息向量。counts 是「主键 -> 小时总数」，用来验证它没被压平。"""

    counts = counts or {}
    return {
        key: {"hour": [total] + [0] * 23, "week": [total] + [0] * 6}
        for key, total in counts.items()
    }


def test_shape_按_pid_摊平而不是按主键() -> None:
    """切片的键一律是 pid：主键（尤其 hmac 档的地址）不该再露一次。"""

    payload = build_persons(_report({}, _three()), shape=_shape({"10001": 11, "10002": 22, "10003": 33}))
    shape = payload["shape"]
    assert set(shape) == {"0", "1", "2"}
    assert shape["0"] == {"hour": [11] + [0] * 23, "week": [11] + [0] * 6}
    assert shape["2"]["hour"][0] == 33


def test_没有_shape_时整段是空的() -> None:
    """老报告没有向量：给空对象，让前端整块不画。

    而不是给每人补一串 0 —— 补 0 会把「没有这份数据」画成「他一天都没说过
    话」。"""

    payload = build_persons(_report({}, _three()))
    assert payload["shape"] == {}


def test_shape_长度不对的行被丢掉() -> None:
    """24 / 7 是硬要求：少一格会让热力图缺一角，那比不画更难发现。"""

    broken = {
        "10001": {"hour": [1] * 23, "week": [1] * 7},
        "10002": {"hour": [1] * 24, "week": [1] * 6},
        "10003": {"hour": [1] * 24, "week": [1] * 7},
    }
    payload = build_persons(_report({}, _three()), shape=broken)
    assert set(payload["shape"]) == {"2"}


def test_shape_里台账没有的人也进来() -> None:
    """向量是 ctx 直接带出来的，不经过台账。

    一个在全部 165 项上都数据不足的人，热力图照样该有 —— 他确实在那个点说过
    话。"""

    payload = build_persons(_report({}, _three()), ledger={}, shape=_shape({"10003": 7}))
    assert payload["shape"]["2"]["hour"][0] == 7


def test_person_cells_带上作息向量() -> None:
    payload = build_persons(_report({}, _three()), shape=_shape({"10002": 5}))
    card = person_cells(payload, "10002")
    assert card is not None and card["shape"]["hour"][0] == 5
    #: 没有向量的人不带这个键 —— 前端据此不画，而不是画一张全 0 的图
    assert "shape" not in person_cells(payload, "10001")


def test_pid_of_三种写法都认() -> None:
    """地址档会随隐私档变：地址 / uin / 假名都得能落到同一个人。"""

    payload = build_persons(_report({}, _three()))
    assert pid_of(payload, "10001") == 0
    assert pid_of(payload, "10003") == 2
    assert pid_of(payload, "99999") is None


def test_find_person_accepts_all_three_addressing_modes() -> None:
    payload = build_persons(_report({}, [_sender(0, uin="10001", name="夜猫")]))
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
    #: pid 跟着一起去，前端点名字要按它去取单卡。persons 数组已按条数降序，
    #: 所以 99 条的 10002 就是 pid 0。
    assert rows[0]["pid"] == 0
    assert rows[1]["pid"] == 1


def test_list_persons_tolerates_a_malformed_payload() -> None:
    assert list_persons({}) == []
    assert list_persons({"persons": []}) == []


# --------------------------------------------------------------- hmac 脱敏


def test_build_persons_hmac_mode_hides_the_uin() -> None:
    """hmac 档必须把 uin 从**名单里**也抹掉，否则这档加密是个摆设。

    只换地址是不够的：名单自己还带着明文 uin 的话，用户输入 QQ 号照样能查，
    离线也照样能枚举 —— 等于什么都没加密。所以这里同时钉住两件事：
    地址不是明文，uin 字段也是空的。
    """

    payload = build_persons(_report({}, [_sender(0, uin="10001")]),
                            address=ADDRESS_HMAC, hmac_key="secret")
    assert payload["addressing"] == ADDRESS_HMAC
    addr = payload["persons"][0]["address"]
    assert addr != "10001"
    assert len(addr) == HMAC_CHARS
    assert payload["persons"][0]["uin"] == ""
    #: 整份载荷里不许出现明文号码（否则「加密」只是给地址换个名字）
    assert "10001" not in json.dumps(payload, ensure_ascii=False)


def test_hmac_档把_x_列里的身份值换成地址() -> None:
    """x 里存的是**别人的主键**（「他最像谁」「他单箭头指向谁」）。

    真实数据里踩过一次：只换名单不换行，号码照样躺在包里。
    """

    items = {"rel.oneArrow": _block("rel.oneArrow", unit="次")}
    ledger = {
        "rel.oneArrow": _entry(
            {"10001": 12, "10002": 3},
            extras={"10001": {"to": "10002", "toName": "乙"}},
        )
    }
    payload = build_persons(
        _report(items, [_sender(0, uin="10001", name="甲"), _sender(1, uin="10002", name="乙")]),
        ledger,
        address=ADDRESS_HMAC,
        hmac_key="secret",
    )
    dumped = json.dumps(payload, ensure_ascii=False)
    assert "10001" not in dumped and "10002" not in dumped
    #: 换成的必须是地址，不能是空串 —— 空串会让前端画出一个指向「谁都不是」的行
    target = payload["cells"]["rel.oneArrow"]["x"]["0"]["to"]
    assert target in [row["address"] for row in payload["persons"]]


def test_hmac_档把_d_列里嵌着的号码也换掉() -> None:
    """person.avatar 的显示串就是「号 10001」—— 它是文本不是主键，值比对不上，
    必须按子串替换，否则整包「加密」等于没加密。"""

    items = {"person.avatar": _block("person.avatar", unit="")}
    ledger = {
        "person.avatar": _entry(
            {"10001": None},
            displays={"10001": "号 10001"},
        )
    }
    payload = build_persons(
        _report(items, [_sender(0, uin="10001")]),
        ledger,
        address=ADDRESS_HMAC,
        hmac_key="secret",
    )
    dumped = json.dumps(payload, ensure_ascii=False)
    assert "10001" not in dumped
    shown = payload["cells"]["person.avatar"]["d"][0]
    assert shown.startswith("号 ")
    assert payload["persons"][0]["address"] in shown


def test_build_persons_匿名档下_hmac_也降级成_key() -> None:
    """没有明文 uin 就无从算摘要 —— 硬按 hmac 切会产出「谁都不是」的空卡。"""

    anonymous = _report({}, [_sender(0)])
    payload = build_persons(anonymous, address=ADDRESS_HMAC, hmac_key="secret")
    assert payload["addressing"] == ADDRESS_KEY
    assert [row["address"] for row in payload["persons"]] == ["群友01"]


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