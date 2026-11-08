# -*- coding: utf-8 -*-
"""topic 五项的个人投影（期 2）。

这组用例盯的是「个人格到底有没有真的按这个人算」，不是「有没有格子」——
兜底逻辑会给每个没交台账的个人项补一整列 0.0，所以只断言「有键」等于什么都没测。
每一项至少钉一个只有这个人身上才成立的值。

注意 ``ctx.texts`` / ``ctx.tokens`` 与 ``ctx.messages`` **不同序也不同长**（流水线只收
有正文的消息），所以这里必须像流水线那样把两列一起造好再传进去，
否则 ``projection.text_index`` 会判定「不可用」，五项全部退化成 0。
"""

from __future__ import annotations

from typing import Any, Dict, List

import pytest

from app.core.insights import build_insights
from app.core.segment import SegmentOptions, Segmenter
from tests._helpers import TS_2026_10_27_0600Z, build, ledger_fixture, msg, text_element, user

SEGMENTER = Segmenter(SegmentOptions(use_stopwords=False))


def run(messages: List[Dict[str, Any]], item_id: str) -> Dict[str, Any]:
    """跑一项，返回它那一格台账。"""

    kept, identity = build(messages)
    texts = [message.text for message in kept if message.text]
    tokens = [SEGMENTER.cut_filtered(text) for text in texts]
    result = build_insights(kept, identity, only=[item_id], texts=texts, tokens=tokens)
    return result.ledger[item_id]


def sentiment_messages() -> List[Dict[str, Any]]:
    """两个人：一个说满 6 句正向，一个只说 3 句负向（够不着门槛）。"""

    base = TS_2026_10_27_0600Z
    messages: List[Dict[str, Any]] = []
    for index in range(6):
        messages.append(
            msg(
                msg_id="P%02d" % index,
                seq=index + 1,
                ts=base + index * 60_000,
                sender=user("20001", "乐观"),
                elements=[text_element("今天很开心")],
            )
        )
    for index in range(3):
        messages.append(
            msg(
                msg_id="N%02d" % index,
                seq=100 + index,
                ts=base + 10 * 60_000 + index * 60_000,
                sender=user("20002", "悲观"),
                elements=[text_element("有点难过")],
            )
        )
    return messages


def test_话题突增取他自己最猛的那一次() -> None:
    entry = run(ledger_fixture(), "topic.surge")

    #: 10003 的「这是」与 10006 的「确实」各自刷了 10 条，另外四个人没有够 3 次的词。
    assert entry["v"]["10003"] == 10
    assert entry["v"]["10006"] == 10
    assert entry["v"]["10001"] == 0
    assert entry["v"]["10005"] == 0
    assert "这是" in entry["d"]["10003"]
    assert entry["x"]["10003"]["word"] == "这是"
    assert entry["x"]["10003"]["z"] == pytest.approx(3.81, abs=0.01)
    #: 单独一个人刷同一句话时标准差是 0，z 记 0 而不是炸掉（10006 只有一天）。
    assert entry["x"]["10006"]["z"] == 0


def test_词共现取他自己同一条里一起出现最多的那一对() -> None:
    entry = run(ledger_fixture(), "topic.cooccur")

    #: 10003 的 20 条长正文每条都含同样两个词，于是同条共现 20 次；
    #: 10005 只发图、没有正文，是 0。
    assert entry["v"]["10003"] == 20
    assert entry["v"]["10001"] == 12
    assert entry["v"]["10005"] == 0
    assert entry["x"]["10003"]["left"] and entry["x"]["10003"]["right"]
    assert entry["x"]["10003"]["pairs"] > 0
    assert "同条" in entry["d"]["10003"]


def test_话题迁移只看他自己相邻两个月的词() -> None:
    entry = run(ledger_fixture(), "topic.migration")

    assert entry["minN"] == 2
    #: 只有 10003 跨了两个月（10 月一半、11 月一半），留存 50%；
    #: 其余人一个月都没跨过 —— 值写 null、n 写 0、标签不许残留。
    assert entry["v"]["10003"] == pytest.approx(0.5)
    assert entry["n"]["10003"] == 2
    for key in ("10001", "10002", "10006"):
        assert entry["v"][key] is None
        #: 这几个人都有正文、但只在一个月里有词：n 记 1 而不是 0（「有词但只跨了
        #: 一个月」与「一句正文都没有」是两件事，个人页要能分辨）。
        assert entry["n"][key] == 1
    #: 10004 只会「哈」「嘿」这种单字，词表只收两个字以上的词 —— 一个月都没凑出来，
    #: 与「一句正文都没有」一样落在没样本。10005 更彻底：只发图、一条正文都没有。
    for key in ("10004", "10005"):
        assert entry["v"][key] is None
        assert entry["n"][key] == 0
    #: 被门槛挡掉的人不许留下看着像结论的标签 / 标识（hand 会一并清掉）。
    for key in ("10001", "10002", "10004", "10005", "10006"):
        assert key not in entry.get("d", {})
        assert key not in entry.get("x", {})
    assert set(entry["n"]) == set(entry["v"])


def test_情绪占比按他自己的词算_命中太少写_null() -> None:
    entry = run(sentiment_messages(), "topic.sentiment")

    assert entry["minN"] == 5
    #: 乐观说了 6 句正向，正词占比 100%；悲观只有 3 次命中，够不着 5 的门槛。
    assert entry["v"]["20001"] == pytest.approx(1.0)
    assert entry["n"]["20001"] == 6
    assert entry["x"]["20001"]["positive"] == 6
    assert entry["v"]["20002"] is None
    assert entry["n"]["20002"] == 3
    assert "20002" not in entry.get("d", {})


def test_链接类型取他自己发得最多的那一类() -> None:
    entry = run(ledger_fixture(), "topic.linkType")

    #: 10002 的卡片都是 github，四张全是「代码仓库」。
    assert entry["v"]["10002"] == 4
    assert entry["d"]["10002"] == "代码仓库 4 条（共 4 条链接）"
    assert entry["x"]["10002"]["type"] == "代码仓库"
    assert entry["v"]["10001"] == 0


def test_五项在极稀疏数据上也一格不空() -> None:
    base = TS_2026_10_27_0600Z
    tiny = [
        msg(msg_id="a1", seq=1, ts=base, sender=user("10001", "甲"), elements=[text_element("早")]),
        msg(msg_id="b1", seq=2, ts=base, sender=user("10002", "乙"), elements=[text_element("中")]),
        msg(msg_id="c1", seq=3, ts=base, sender=user("10003", "丙"), elements=[text_element("晚")]),
    ]
    who = {"10001", "10002", "10003"}
    for item_id in ("topic.surge", "topic.cooccur", "topic.migration", "topic.sentiment", "topic.linkType"):
        entry = run(tiny, item_id)
        assert set(entry["v"]) == who, item_id
