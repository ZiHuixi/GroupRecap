# -*- coding: utf-8 -*-
"""表情三域（face / market / pack）的 18 项分析项 + 数据层明细字段。

守护的是这一批首跑真实数据时暴露的四个口径 bug：

* pack.density 把 sample_min（30 上下）当 rank_rows 的 min_value，而密度是 0~1 的
  小数 —— 所有人都被筛掉，整项空产出；
* pack.reuse 用「上一个上界」递推分档，第 2 档也被算成「只发过 1 次」（实测前两档
  同为 1,606 张）；
* pack.spread 把 0.02 小时显示成「0.0 小时」；
* pack.space 只报去重体积，丢了「发送总体积」这个口径（同一张发 10 次算 10 份）。

外加数据层：NormalizedMessage.faces / .market_faces 必须带名字、id 与包号 ——
只有 face_count 的话「最常用的是哪个表情」根本算不出来。

全部合成数据，不读 exports/ 下的真实导出。
"""

from __future__ import annotations

from typing import Any, Dict, List

import pytest

from app.core.insights import base as insights_base
from app.ingest.models import Face, MarketFace
from app.ingest.qce import normalize_message
from tests._helpers import TS_2026_10_27_0600Z, build, face_element, msg, text_element, user

#: 四个固定 md5（去重口径要能数清楚）。
A, B, C, D = "a" * 32, "b" * 32, "c" * 32, "d" * 32

MINUTE_MS = 60_000

#: 这一批新增的 18 项。
NEW_ITEMS = [
    "face.count", "face.top", "face.mood", "face.diversity",
    "market.count", "market.top", "market.package",
    "pack.count", "pack.inventory", "pack.people", "pack.top",
    "pack.reuse", "pack.solo", "pack.spread", "pack.density",
    "pack.favorite", "pack.timeline", "pack.space",
]


# --------------------------------------------------------------- 元素构造器


def sticker_element(md5: str, size: int = 4096) -> Dict[str, Any]:
    """一张表情包（image + subType=sticker，md5 是它的身份）。"""

    return {
        "type": "image",
        "data": {
            "filename": "s.gif",
            "size": size,
            "width": 200,
            "height": 200,
            "md5": md5,
            "url": "",
            "subType": "sticker",
        },
    }


def market_element(name: str, package_id: int, emoji_id: str = "e1") -> Dict[str, Any]:
    """一个商城表情（market_face，出处只能按 emojiPackageId 分组）。"""

    return {
        "type": "market_face",
        "data": {
            "name": name,
            "tabName": "",
            "key": "k",
            "emojiId": emoji_id,
            "emojiPackageId": package_id,
            "url": "https://gxh.vip.qq.com/x.gif",
        },
    }


def _run(messages: List[Dict[str, Any]], ids: List[str]):
    """把原始消息跑成分析项结果（不过滤，直接进 InsightContext）。"""

    kept, identity = build(messages)
    return insights_base.build_insights(kept, identity, only=ids)


def _payload(result, item_id: str) -> Dict[str, Any]:
    block = result.blocks.get(item_id)
    assert block is not None, "%s 没有产出" % item_id
    return block["payload"]


# --------------------------------------------------------------- 数据层明细


def test_face_明细带名字与_id_而不只是计数() -> None:
    """face_count 只是个数字；「最常用的是哪个」必须靠 Face 明细。"""

    raw = msg(
        msg_id="f1",
        seq=1,
        ts=TS_2026_10_27_0600Z,
        sender=user("10001", "甲"),
        elements=[face_element("1", "[微笑]"), face_element("2", "/流泪")],
    )
    message = normalize_message(raw, 0)
    assert message.face_count == 2
    assert [face.name for face in message.faces] == ["[微笑]", "/流泪"]
    assert [face.face_id for face in message.faces] == ["1", "2"]
    assert isinstance(message.faces[0], Face)


def test_market_face_明细带包号_出处才有得分组() -> None:
    """tabName 实测全空，出处只能按 emojiPackageId 分；所以包号必须留住。"""

    raw = msg(
        msg_id="f2",
        seq=2,
        ts=TS_2026_10_27_0600Z,
        sender=user("10001", "甲"),
        elements=[market_element("[聪明]", 100), market_element("[趴]", 200)],
    )
    message = normalize_message(raw, 0)
    assert message.market_face_count == 2
    assert [face.name for face in message.market_faces] == ["[聪明]", "[趴]"]
    assert [face.package_id for face in message.market_faces] == [100, 200]
    assert isinstance(message.market_faces[0], MarketFace)


def test_表情不打断正文_文字表情文字仍是一段() -> None:
    """face / market_face 是内联元素：两支都 continue 而不 flush，否则会被拆成两段。"""

    raw = msg(
        msg_id="f3",
        seq=3,
        ts=TS_2026_10_27_0600Z,
        sender=user("10001", "甲"),
        elements=[text_element("前"), face_element("1", "[微笑]"), text_element("后")],
    )
    message = normalize_message(raw, 0)
    assert message.text == "前后"
    assert message.face_count == 1


def _rich_messages() -> List[Dict[str, Any]]:
    """跨两个月、三个人、四类表情都有的最小数据（18 项全部能产出）。

    人数与发言量刻意卡在 sample_min 之上：3 人 24 条 → 人均 8 条 → 门槛 5 条，
    三个人都过线，pack.density 才有人可排。
    """

    base = TS_2026_10_27_0600Z
    hour = 3_600_000
    second_month = base + 40 * 24 * hour
    return [
        # ---- 第一个月
        msg(msg_id="r1", seq=1, ts=base, sender=user("10001", "甲"),
            elements=[text_element("哈"), face_element("1", "[微笑]"), face_element("1", "/微笑")]),
        msg(msg_id="r2", seq=2, ts=base + hour, sender=user("10001", "甲"),
            elements=[market_element("[聪明]", 100)]),
        msg(msg_id="r3", seq=3, ts=base + 2 * hour, sender=user("10001", "甲"),
            elements=[sticker_element(A)]),
        msg(msg_id="r4", seq=4, ts=base + 3 * hour, sender=user("10001", "甲"),
            elements=[sticker_element(A)]),
        msg(msg_id="r5", seq=5, ts=base + 4 * hour, sender=user("10001", "甲"),
            elements=[sticker_element(A)]),
        msg(msg_id="r6", seq=6, ts=base + 5 * hour, sender=user("10001", "甲"),
            elements=[text_element("嗯")]),
        msg(msg_id="r7", seq=7, ts=base + 6 * hour, sender=user("10001", "甲"),
            elements=[text_element("行")]),
        msg(msg_id="r8", seq=8, ts=base + 7 * hour, sender=user("10001", "甲"),
            elements=[text_element("好")]),
        msg(msg_id="r9", seq=9, ts=base + 8 * hour, sender=user("10002", "乙"),
            elements=[face_element("2", "[流泪]")]),
        msg(msg_id="r10", seq=10, ts=base + 9 * hour, sender=user("10002", "乙"),
            elements=[market_element("[聪明]", 100)]),
        msg(msg_id="r11", seq=11, ts=base + 10 * hour, sender=user("10002", "乙"),
            elements=[sticker_element(A)]),
        msg(msg_id="r12", seq=12, ts=base + 11 * hour, sender=user("10002", "乙"),
            elements=[sticker_element(B)]),
        msg(msg_id="r13", seq=13, ts=base + 12 * hour, sender=user("10002", "乙"),
            elements=[sticker_element(B)]),
        msg(msg_id="r14", seq=14, ts=base + 13 * hour, sender=user("10002", "乙"),
            elements=[text_element("对")]),
        msg(msg_id="r15", seq=15, ts=base + 14 * hour, sender=user("10002", "乙"),
            elements=[text_element("是")]),
        msg(msg_id="r16", seq=16, ts=base + 15 * hour, sender=user("10002", "乙"),
            elements=[text_element("啊")]),
        msg(msg_id="r17", seq=17, ts=base + 16 * hour, sender=user("10003", "丙"),
            elements=[face_element("3", "[赞]")]),
        msg(msg_id="r18", seq=18, ts=base + 17 * hour, sender=user("10003", "丙"),
            elements=[market_element("[趴]", 200)]),
        msg(msg_id="r19", seq=19, ts=base + 18 * hour, sender=user("10003", "丙"),
            elements=[sticker_element(C)]),
        msg(msg_id="r20", seq=20, ts=base + 19 * hour, sender=user("10003", "丙"),
            elements=[text_element("哦")]),
        msg(msg_id="r21", seq=21, ts=base + 20 * hour, sender=user("10003", "丙"),
            elements=[text_element("呃")]),
        # ---- 第二个月（pack.timeline 要两个月才出）
        msg(msg_id="r22", seq=22, ts=second_month, sender=user("10001", "甲"),
            elements=[sticker_element(A)]),
        msg(msg_id="r23", seq=23, ts=second_month + hour, sender=user("10001", "甲"),
            elements=[text_element("又")]),
        msg(msg_id="r24", seq=24, ts=second_month + 2 * hour, sender=user("10002", "乙"),
            elements=[sticker_element(B)]),
        msg(msg_id="r25", seq=25, ts=second_month + 3 * hour, sender=user("10002", "乙"),
            elements=[text_element("再")]),
        msg(msg_id="r26", seq=26, ts=second_month + 4 * hour, sender=user("10003", "丙"),
            elements=[text_element("没")]),
        msg(msg_id="r27", seq=27, ts=second_month + 5 * hour, sender=user("10003", "丙"),
            elements=[text_element("有")]),
    ]


# --------------------------------------------------------------- 注册与块形状


def test_十八项都注册了_且块里带设计单元() -> None:
    """这一批 18 项必须真在 REGISTRY 里，且块结构与其他项一致。"""

    for item_id in NEW_ITEMS:
        assert item_id in insights_base.REGISTRY, item_id
        spec = insights_base.REGISTRY[item_id][0]
        assert spec.design_unit in ("rank.person", "rank.text", "rank.ratio", "dist",
                                    "stat", "pairs", "person", "series", "meta"), item_id


def test_十八项在一份够用的数据上全部产出() -> None:
    """一份跨两个月、三个人、含四类表情的数据，18 项应当全部有产出且 0 错误。

    数据量刻意压到刚好越过各条门槛（pack.density 的发言下限、pack.timeline 的
    两个月、market.package 的两个包、pack.favorite 的三次），再少一项就会空产出。
    """

    result = _run(_rich_messages(), NEW_ITEMS)
    assert result.errors == {}
    missing = [item_id for item_id in NEW_ITEMS if item_id not in result.blocks]
    assert missing == []
    for item_id in NEW_ITEMS:
        block = result.blocks[item_id]
        assert block["designUnit"], item_id
        assert block["payload"]["prim"] == insights_base.REGISTRY[item_id][0].prim, item_id


# --------------------------------------------------------------- face


def test_face_top_把斜杠与方括号两种写法归成一个() -> None:
    """导出里 /微笑 与 [微笑] 混用；不归一化同一个表情会被拆成两条。"""

    base = TS_2026_10_27_0600Z
    messages = [
        msg(msg_id="t1", seq=1, ts=base, sender=user("10001", "甲"),
            elements=[face_element("1", "[微笑]"), face_element("1", "/微笑")]),
        msg(msg_id="t2", seq=2, ts=base + MINUTE_MS, sender=user("10002", "乙"),
            elements=[face_element("2", "[流泪]")]),
    ]
    payload = _payload(_run(messages, ["face.top"]), "face.top")
    labels = {row["label"]: row["value"] for row in payload["rows"]}
    assert labels["/微笑"] == 2
    assert labels["/流泪"] == 1
    assert len(labels) == 2


def test_face_mood_按名字关键词归类_归不进的进其他() -> None:
    """哭/笑/怒/惊/爱 是主五类，赞/惨兜动作类；都不沾的进「其他」。"""

    base = TS_2026_10_27_0600Z
    messages = [
        msg(msg_id="m1", seq=1, ts=base, sender=user("10001", "甲"),
            elements=[face_element("1", "[微笑]"), face_element("2", "[流泪]"),
                      face_element("3", "[赞]"), face_element("4", "[发呆]")]),
    ]
    payload = _payload(_run(messages, ["face.mood"]), "face.mood")
    bins = {point["x"]: point["value"] for point in payload["bins"]}
    assert bins["笑"] == 1
    assert bins["哭"] == 1
    assert bins["赞"] == 1
    assert bins["惊"] == 1  # 发呆 落在惊的「呆」关键词上
    assert bins.get("其他", 0) == 0


# --------------------------------------------------------------- market


def test_market_package_按包号分组_不编造包名() -> None:
    """tabName 全空，所以出处只能说「表情包 100」这种包号，不能瞎起名字。"""

    base = TS_2026_10_27_0600Z
    messages = [
        msg(msg_id="p1", seq=1, ts=base, sender=user("10001", "甲"),
            elements=[market_element("[聪明]", 100), market_element("[聪明]", 100)]),
        msg(msg_id="p2", seq=2, ts=base + MINUTE_MS, sender=user("10002", "乙"),
            elements=[market_element("[趴]", 200)]),
    ]
    payload = _payload(_run(messages, ["market.package"]), "market.package")
    bins = {point["x"]: point["value"] for point in payload["bins"]}
    assert bins["表情包 100"] == 2
    assert bins["表情包 200"] == 1
    for label in bins:
        assert label.startswith("表情包 ")


# --------------------------------------------------------------- pack（四个 bug）


def _density_messages() -> List[Dict[str, Any]]:
    """三个人各 60 条消息，表情包条数分别是 5 / 30 / 1（密度 8.3% / 50% / 1.7%）。"""

    base = TS_2026_10_27_0600Z
    rows: List[Dict[str, Any]] = []
    seq = 0
    for uin, name, stickers in (("10001", "甲", 5), ("10002", "乙", 30), ("10003", "丙", 1)):
        for index in range(60):
            seq += 1
            if index < stickers:
                elements = [sticker_element(A)]
            else:
                elements = [text_element("说句话")]
            rows.append(
                msg(msg_id="d%d" % seq, seq=seq, ts=base + seq * MINUTE_MS,
                    sender=user(uin, name), elements=elements)
            )
    return rows


def test_pack_density_密度不被发言门槛筛掉() -> None:
    """密度是 0~1 的小数，门槛必须按「发言条数」筛人，不能当 min_value 传。

    首跑真实数据时整项空产出，就是因为 sample_min（30 上下）把所有人筛掉了。
    """

    result = _run(_density_messages(), ["pack.density"])
    payload = _payload(result, "pack.density")
    rows = {row["name"]: row["display"] for row in payload["rows"]}
    assert len(rows) == 3
    assert rows["乙"] == "50.0%"
    assert rows["甲"] == "8.3%"
    assert rows["丙"] == "1.7%"


def _reuse_messages() -> List[Dict[str, Any]]:
    """四张表情包，发送次数 1 / 3 / 8 / 25 —— 正好一档一张。"""

    base = TS_2026_10_27_0600Z
    rows: List[Dict[str, Any]] = []
    seq = 0
    for md5, count in ((A, 1), (B, 3), (C, 8), (D, 25)):
        for _ in range(count):
            seq += 1
            rows.append(
                msg(msg_id="r%d" % seq, seq=seq, ts=base + seq * MINUTE_MS,
                    sender=user("10001", "甲"), elements=[sticker_element(md5)])
            )
    return rows


def test_pack_reuse_四个档各数各的_不重复计数() -> None:
    """分档必须用显式谓词；用「上一个上界」递推会把第 2 档也算成只发过 1 次。"""

    payload = _payload(_run(_reuse_messages(), ["pack.reuse"]), "pack.reuse")
    bins = {point["x"]: point["value"] for point in payload["bins"]}
    assert bins["只发过 1 次"] == 1
    assert bins["2–5 次"] == 1
    assert bins["6–20 次"] == 1
    assert bins["21 次以上"] == 1
    assert sum(bins.values()) == 4


def test_pack_spread_不到一小时说分钟_不说_0点0小时() -> None:
    """0.02 小时显示成「0.0 小时」等于什么都没说。"""

    base = TS_2026_10_27_0600Z
    messages = [
        msg(msg_id="s1", seq=1, ts=base, sender=user("10001", "甲"),
            elements=[sticker_element(A)]),
        msg(msg_id="s2", seq=2, ts=base + MINUTE_MS, sender=user("10002", "乙"),
            elements=[sticker_element(A)]),
    ]
    payload = _payload(_run(messages, ["pack.spread"]), "pack.spread")
    text = payload["note"] + "".join(pair["display"] for pair in payload["pairs"])
    assert "分钟" in text
    assert "0.0 小时" not in text
    pair = payload["pairs"][0]
    assert pair["a"] == "甲" and pair["b"] == "乙"
    assert pair["hours"] == pytest.approx(0.02, abs=0.01)


def test_pack_space_同时报发送体积与去重体积() -> None:
    """同一张发 3 次算 3 份（发送体积），去重体积是另一个口径，两个都要报。"""

    base = TS_2026_10_27_0600Z
    messages = []
    seq = 0
    for md5, size, count in ((A, 4096, 3), (B, 8192, 1)):
        for _ in range(count):
            seq += 1
            messages.append(
                msg(msg_id="v%d" % seq, seq=seq, ts=base + seq * MINUTE_MS,
                    sender=user("10001", "甲"), elements=[sticker_element(md5, size)])
            )
    payload = _payload(_run(messages, ["pack.space"]), "pack.space")
    checks = {row["label"]: row["value"] for row in payload["detail"]}
    assert checks["发送总体积"] == 4096 * 3 + 8192
    assert checks["去重总体积"] == 4096 + 8192
    assert checks["去重张数"] == 2
    assert payload["value"] == checks["发送总体积"]


# --------------------------------------------------------------- pack（其余）


def test_pack_inventory_去重按_md5_不是按文件名() -> None:
    """同一张图在不同消息里 filename 可能不同，身份只有 md5。"""

    base = TS_2026_10_27_0600Z
    messages = [
        msg(msg_id="i1", seq=1, ts=base, sender=user("10001", "甲"), elements=[sticker_element(A)]),
        msg(msg_id="i2", seq=2, ts=base + MINUTE_MS, sender=user("10002", "乙"), elements=[sticker_element(A)]),
        msg(msg_id="i3", seq=3, ts=base + 2 * MINUTE_MS, sender=user("10002", "乙"), elements=[sticker_element(B)]),
    ]
    payload = _payload(_run(messages, ["pack.inventory"]), "pack.inventory")
    checks = {row["label"]: row["value"] for row in payload["detail"]}
    assert checks["发送次数"] == 3
    assert checks["不同图片"] == 2
    assert checks["用过的人"] == 2


def test_pack_solo_只算一个人用过的那些() -> None:
    """A 两个人用过、B 只有乙用过 → 独占只有乙那一张。"""

    base = TS_2026_10_27_0600Z
    messages = [
        msg(msg_id="z1", seq=1, ts=base, sender=user("10001", "甲"), elements=[sticker_element(A)]),
        msg(msg_id="z2", seq=2, ts=base + MINUTE_MS, sender=user("10002", "乙"), elements=[sticker_element(A)]),
        msg(msg_id="z3", seq=3, ts=base + 2 * MINUTE_MS, sender=user("10002", "乙"), elements=[sticker_element(B)]),
    ]
    payload = _payload(_run(messages, ["pack.solo"]), "pack.solo")
    rows = {row["name"]: row["value"] for row in payload["rows"]}
    assert rows == {"乙": 1}
    assert "1 张（50.0%）" in payload["note"]


def test_pack_timeline_按月分桶_至少两个月才出() -> None:
    """一个月的数据画不出趋势，如实返回 None 而不是硬画一条线。"""

    base = TS_2026_10_27_0600Z
    one_month = [
        msg(msg_id="o1", seq=1, ts=base, sender=user("10001", "甲"), elements=[sticker_element(A)]),
        msg(msg_id="o2", seq=2, ts=base + 60 * MINUTE_MS, sender=user("10001", "甲"), elements=[sticker_element(B)]),
    ]
    assert _run(one_month, ["pack.timeline"]).blocks.get("pack.timeline") is None

    two_months = one_month + [
        msg(msg_id="o3", seq=3, ts=base + 40 * 24 * 3_600_000, sender=user("10001", "甲"),
            elements=[sticker_element(C)]),
    ]
    payload = _payload(_run(two_months, ["pack.timeline"]), "pack.timeline")
    labels = [point["x"] for point in payload["points"]]
    assert len(labels) == 2
    assert labels[0].startswith("2026-")


def test_pack_favorite_只给反复用过的那张() -> None:
    """至少 FAVORITE_MIN（3）次才算「最爱」，只发过一次的人不上榜。"""

    base = TS_2026_10_27_0600Z
    messages = []
    seq = 0
    for _ in range(4):
        seq += 1
        messages.append(
            msg(msg_id="f%d" % seq, seq=seq, ts=base + seq * MINUTE_MS,
                sender=user("10001", "甲"), elements=[sticker_element(A)])
        )
    seq += 1
    messages.append(
        msg(msg_id="f9", seq=seq, ts=base + seq * MINUTE_MS,
            sender=user("10002", "乙"), elements=[sticker_element(B)])
    )
    payload = _payload(_run(messages, ["pack.favorite"]), "pack.favorite")
    rows = {row["name"]: row["value"] for row in payload["rows"]}
    assert rows == {"甲": 4}


def test_pack_top_按_md5_前八位当标签() -> None:
    """导出里没有表情包文件名，所以标签只能是 md5 前缀（不编造名字）。"""

    base = TS_2026_10_27_0600Z
    messages = [
        msg(msg_id="k1", seq=1, ts=base, sender=user("10001", "甲"), elements=[sticker_element(A)]),
        msg(msg_id="k2", seq=2, ts=base + MINUTE_MS, sender=user("10002", "乙"), elements=[sticker_element(A)]),
        msg(msg_id="k3", seq=3, ts=base + 2 * MINUTE_MS, sender=user("10002", "乙"), elements=[sticker_element(B)]),
    ]
    payload = _payload(_run(messages, ["pack.top"]), "pack.top")
    rows = {row["label"]: row["value"] for row in payload["rows"]}
    assert rows[A[:8]] == 2
    assert rows[B[:8]] == 1
    assert all(len(label) == 8 for label in rows)


def test_pack_people_数的是库存张数_不是发送次数() -> None:
    """甲发了 3 次但只有 1 张，乙发 1 次有 2 张 —— 库存榜乙在前。"""

    base = TS_2026_10_27_0600Z
    messages = []
    seq = 0
    for _ in range(3):
        seq += 1
        messages.append(msg(msg_id="q%d" % seq, seq=seq, ts=base + seq * MINUTE_MS,
                            sender=user("10001", "甲"), elements=[sticker_element(A)]))
    for md5 in (B, C):
        seq += 1
        messages.append(msg(msg_id="q%d" % seq, seq=seq, ts=base + seq * MINUTE_MS,
                            sender=user("10002", "乙"), elements=[sticker_element(md5)]))
    payload = _payload(_run(messages, ["pack.people"]), "pack.people")
    rows = {row["name"]: row["value"] for row in payload["rows"]}
    assert rows["乙"] == 2
    assert rows["甲"] == 1
    assert payload["rows"][0]["name"] == "乙"


def test_pack_count_按发送次数排序() -> None:
    base = TS_2026_10_27_0600Z
    messages = []
    seq = 0
    for _ in range(3):
        seq += 1
        messages.append(msg(msg_id="c%d" % seq, seq=seq, ts=base + seq * MINUTE_MS,
                            sender=user("10001", "甲"), elements=[sticker_element(A)]))
    seq += 1
    messages.append(msg(msg_id="c9", seq=seq, ts=base + seq * MINUTE_MS,
                        sender=user("10002", "乙"), elements=[sticker_element(B)]))
    payload = _payload(_run(messages, ["pack.count"]), "pack.count")
    rows = {row["name"]: row["value"] for row in payload["rows"]}
    assert rows["甲"] == 3
    assert rows["乙"] == 1
    assert payload["rows"][0]["name"] == "甲"


def test_face_count_与_market_count_分域计数() -> None:
    """face_count 只数 QQ 自带表情，market_face_count 只数商城的 —— 不混算。"""

    base = TS_2026_10_27_0600Z
    messages = [
        msg(msg_id="x1", seq=1, ts=base, sender=user("10001", "甲"),
            elements=[face_element("1", "[微笑]"), market_element("[聪明]", 100)]),
        msg(msg_id="x2", seq=2, ts=base + MINUTE_MS, sender=user("10002", "乙"),
            elements=[face_element("2", "[流泪]")]),
    ]
    face_payload = _payload(_run(messages, ["face.count"]), "face.count")
    market_payload = _payload(_run(messages, ["market.count"]), "market.count")
    assert face_payload["rows"][0]["value"] == 1
    assert "全群 2 次 QQ 自带表情" in face_payload["note"]
    assert "全群 1 次商城表情" in market_payload["note"]
