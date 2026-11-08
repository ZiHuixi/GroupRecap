# -*- coding: utf-8 -*-
"""期 2 的 life 十项个人投影：每项都要能把「群的生命周期」翻成「他自己的轨迹」。"""

import pytest

from app.core.insights.base import build_insights
from app.core.segment import Segmenter, SegmentOptions
from tests._helpers import TS_2026_10_27_0600Z, build, ledger_fixture, msg, text_element, user
from tests.test_ledger import _three_messages

SEGMENTER = Segmenter(SegmentOptions(use_stopwords=False))
DAY = 86_400_000

ITEMS = (
    "life.curve",
    "life.activePeople",
    "life.concentration",
    "life.silence",
    "life.revival",
    "life.span",
    "life.halfLife",
    "life.monthlyPeople",
    "life.cohort",
    "life.phase",
)


def _ledger(kept, identity, item_id: str):
    texts = [message.text for message in kept if message.text]
    tokens = [SEGMENTER.cut_filtered(text) for text in texts]
    result = build_insights(kept, identity, texts=texts, tokens=tokens, only=[item_id])
    return result.ledger[item_id]


@pytest.fixture(scope="module")
def base():
    return build(ledger_fixture())


def test_活跃曲线取他自己最吵的那一天(base) -> None:
    entry = _ledger(base[0], base[1], "life.curve")
    assert entry["minN"] == 0
    assert entry["v"]["10005"] == 14
    assert entry["v"]["10002"] == 3
    assert entry["d"]["10002"] == "2026-10-24 · 3 条"
    assert entry["x"]["10001"] == {"day": 20753, "days": 3}


def test_活跃天数数的是他自己点亮了多少天(base) -> None:
    entry = _ledger(base[0], base[1], "life.activePeople")
    assert entry["v"]["10002"] == 4
    assert entry["v"]["10004"] == 1
    assert entry["d"]["10002"] == "开口 4 天（数据共 34 天）"
    assert entry["x"]["10003"] == {"days": 2, "span": 34}


def test_参与集中度是他在自己开口的日子里的份额(base) -> None:
    entry = _ledger(base[0], base[1], "life.concentration")
    assert entry["v"]["10003"] == pytest.approx(0.5877)
    assert entry["v"]["10004"] == pytest.approx(0.2105)
    assert entry["d"]["10003"] == "他开口的日子平均占 58.8%"


def test_沉默期取他自己相邻两条的最大间隔(base) -> None:
    entry = _ledger(base[0], base[1], "life.silence")
    assert entry["v"]["10003"] == pytest.approx(725.85)
    assert entry["d"]["10003"] == "30.2 天"
    assert entry["d"]["10004"] == "0.0 小时"
    assert entry["x"]["10003"] == {"gaps": 19, "hours": 725.85}


def test_复活事件数的是他救活过几次沉默(base) -> None:
    entry = _ledger(base[0], base[1], "life.revival")
    assert entry["v"]["10001"] == 3
    assert entry["v"]["10003"] == 1
    assert entry["d"]["10001"] == "救活 3 次沉默，最长 17.5 小时"
    assert "10002" in entry["v"]
    assert "10002" not in (entry.get("d") or {})


def test_活跃跨度是末次减首次(base) -> None:
    entry = _ledger(base[0], base[1], "life.span")
    assert entry["v"]["10003"] == 31
    assert entry["v"]["10001"] == 3
    assert entry["d"]["10003"] == "2026-10-27 → 2026-11-26 · 31 天"
    assert entry["x"]["10004"] == {"first": 20753, "last": 20753}


def test_半衰期是距数据末尾多久没说话(base) -> None:
    entry = _ledger(base[0], base[1], "life.halfLife")
    assert entry["v"]["10003"] == 0
    assert entry["v"]["10001"] == 30
    assert entry["d"]["10001"] == "最后一次 2026-10-27，距今 30 天"
    assert entry["x"]["10003"] == {"last": 20783, "end": 20783}


def test_月度活跃数的是他自己跨了几个月(base) -> None:
    entry = _ledger(base[0], base[1], "life.monthlyPeople")
    assert entry["v"]["10003"] == 2
    assert entry["v"]["10005"] == 1
    assert entry["d"]["10003"] == "跨 2 个月"


def test_同批对比是与同期的人均条数比(base) -> None:
    entry = _ledger(base[0], base[1], "life.cohort")
    assert entry["v"]["10003"] == 25.0
    assert entry["v"]["10004"] == -25.0
    assert entry["d"]["10003"] == "他 20 条 / 同批人均 16 条"
    assert entry["x"]["10001"]["people"] == 2


def test_生命阶段取他自己相邻月变化最大的那一次() -> None:
    base_ts = TS_2026_10_27_0600Z
    messages = [
        msg(msg_id="p1", seq="0", ts=base_ts, sender=user("30001", "起伏"), elements=[text_element("十月一句")]),
    ]
    for index in range(10):
        messages.append(
            msg(
                msg_id="p%d" % (index + 2),
                seq=str(index + 1),
                ts=base_ts + 30 * DAY + index * 60_000,
                sender=user("30001", "起伏"),
                elements=[text_element("十一月第 %d 句很长很长的正文" % index)],
            )
        )
    kept, identity = build(messages)
    entry = _ledger(kept, identity, "life.phase")
    assert entry["v"]["30001"] == 900.0
    assert entry["d"]["30001"] == "10 月 → 11 月 变化 +900%"
    assert entry["x"]["30001"] == {"from": 10, "to": 11, "months": 2}


def test_十项在极稀疏数据上也一格不空() -> None:
    kept, identity = _three_messages()
    for item_id in ITEMS:
        entry = _ledger(kept, identity, item_id)
        assert set(entry["v"]) == {"10001", "10002", "10003"}, item_id
        assert all(value is not None for value in entry["v"].values()), item_id
        assert entry["minN"] == 0, item_id


def test_一个人的沉默期与复活事件在没有第二个人时也不写假标签() -> None:
    kept, identity = _three_messages()
    silence = _ledger(kept, identity, "life.silence")
    revival = _ledger(kept, identity, "life.revival")
    for entry in (silence, revival):
        assert all(value == 0 for value in entry["v"].values())
        assert not entry.get("d")
        assert not entry.get("x")
