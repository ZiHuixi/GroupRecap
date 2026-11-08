# -*- coding: utf-8 -*-
"""emote 八项的个人投影（期 2）。

群级项讲「全群哪个小时表情最多」「四类各占多少」，个人版一律换成「他自己那一份」。
每条都钉住某个人的具体数字 —— 兜底逻辑会给没交台账的个人项补一整列 0.0，
只断言「有键」等于什么都没测。
"""

from __future__ import annotations

from typing import Any, Dict, List

from app.core.emoji import mine_emoji
from app.core.insights import build_insights
from app.core.segment import SegmentOptions, Segmenter
from tests._helpers import build, emoji_burst_fixture, ledger_fixture

SEGMENTER = Segmenter(SegmentOptions(use_stopwords=False))
ITEMS = (
    "emote.mix",
    "emote.people",
    "emote.multi",
    "emote.byHour",
    "emote.byMonth",
    "emote.byWeek",
    "emote.heat",
    "emote.ribbon",
)


def run(messages: List[Dict[str, Any]], item_id: str) -> Dict[str, Any]:
    """跑一项，返回它那一格台账（emoji 数据要像流水线那样先算好）。"""

    kept, identity = build(messages)
    texts = [message.text for message in kept if message.text]
    tokens = [SEGMENTER.cut_filtered(text) for text in texts]
    result = build_insights(
        kept,
        identity,
        only=[item_id],
        texts=texts,
        tokens=tokens,
        emoji=mine_emoji(kept, identity),
    )
    return result.ledger[item_id]


def test_四类构成比取他自己用得最多的那一类() -> None:
    entry = run(ledger_fixture(), "emote.mix")

    assert entry["minN"] == 0
    #: 表情帝 6 次自带 + 6 次商城 = 12 次，两类并列时取「QQ 自带表情」（KIND_LABELS 顺序靠前）。
    assert entry["v"]["10004"] == 6
    assert entry["d"]["10004"] == "QQ 自带表情 6 次（共 12 次）"
    assert entry["x"]["10004"] == {"kind": "face", "total": 12, "kinds": 2}
    #: 贴图党只有表情包这一类，量就是全部。
    assert entry["v"]["10005"] == 12
    assert entry["x"]["10005"]["kinds"] == 1
    #: 一个表情都没发过的人：0，且不许留标签。
    assert entry["v"]["10001"] == 0
    assert "10001" not in entry.get("d", {})


def test_四类渗透率取他自己用过几类() -> None:
    entry = run(ledger_fixture(), "emote.people")

    assert entry["v"]["10004"] == 2
    assert entry["d"]["10004"] == "用过 2 类表情（QQ 自带表情、商城表情）"
    assert entry["v"]["10005"] == 1
    assert entry["v"]["10006"] == 1
    assert entry["v"]["10001"] == 0


def test_多表情消息只有真的塞了两个以上才算() -> None:
    entry = run(emoji_burst_fixture(), "emote.multi")

    #: 刷屏 4 条里 3 条带 ≥2 个 emoji（😂😂 / 😂🐱🌸 / 🐱🐱🐱），「哈哈哈」不算。
    assert entry["v"]["20009"] == 3
    assert entry["d"]["20009"] == "一条里 ≥2 个 emoji 的 3 条"
    assert entry["x"]["20009"] == {"messages": 3, "emoji": 8}
    #: 其他人一条多表情都没有：0 且不留标签。
    assert entry["v"]["10006"] == 0
    assert "10006" not in entry.get("d", {})


def test_表情分时取他自己最吵的那个小时() -> None:
    entry = run(ledger_fixture(), "emote.byHour")

    #: 表情帝与贴图党都集中在 14 点（夹具把两人的 12 条都排在同一个小时）。
    assert entry["v"]["10004"] == 12
    assert entry["d"]["10004"] == "14 点 · 12 次"
    assert entry["x"]["10004"] == {"hour": 14, "total": 12}
    assert entry["v"]["10001"] == 0


def test_表情分月取他自己最多的那个月() -> None:
    entry = run(ledger_fixture(), "emote.byMonth")

    assert entry["v"]["10005"] == 12
    assert entry["d"]["10005"] == "10 月 · 12 次"
    assert entry["x"]["10005"]["month"] == 10
    assert entry["v"]["10001"] == 0


def test_表情分星期取他自己最多的那一天() -> None:
    entry = run(ledger_fixture(), "emote.byWeek")

    #: 2026-10-27 是周二（weekday=1）。
    assert entry["v"]["10004"] == 12
    assert entry["d"]["10004"] == "周二 · 12 次"
    assert entry["x"]["10004"] == {"weekday": 1, "total": 12}


def test_表情热力取他自己最热的那一格() -> None:
    entry = run(ledger_fixture(), "emote.heat")

    assert entry["v"]["10005"] == 12
    assert entry["d"]["10005"] == "周二 14 点 · 12 次"
    assert entry["x"]["10005"] == {"weekday": 1, "hour": 14}
    assert entry["v"]["10002"] == 0


def test_表情逐日丝带取他自己最猛的那一天() -> None:
    entry = run(ledger_fixture(), "emote.ribbon")

    assert entry["v"]["10004"] == 12
    assert entry["d"]["10004"] == "2026-10-27 · 12 次"
    assert entry["x"]["10004"] == {"day": 20753, "days": 1}
    assert entry["v"]["10003"] == 0


def test_八项在极稀疏数据上也一格不空() -> None:
    kept, identity = build(ledger_fixture())
    result = build_insights(
        kept,
        identity,
        only=list(ITEMS),
        texts=[message.text for message in kept if message.text],
        emoji=mine_emoji(kept, identity),
    )
    everyone = {"10001", "10002", "10003", "10004", "10005", "10006"}
    #: 两项在夹具上算不出群级结果（一个月的表情、没有多表情消息），块不进 order，
    #: 但台账兜底仍要给它们留一格 —— 这正是 hand 写在早退之前的原因。
    for item_id in ITEMS:
        assert set(result.ledger[item_id]["v"]) == everyone

