"""期 2 投影：cross 域 10 项（每项都要有真实值，不能靠兜底的 0 蒙过去）。

断言里的数字是 ``tests._helpers.ledger_fixture()`` 当前输出的实测值 —— 改夹具
就会红，这正是它存在的意义。
"""

from __future__ import annotations

import pytest

from app.core.insights import build_insights
from tests._helpers import build, ledger_fixture
from tests.test_ledger import _three_messages


@pytest.fixture(scope="module")
def base():
    return build(ledger_fixture())


def run(base, item_id):
    kept, identity = base
    result = build_insights(kept, identity, only=[item_id])
    assert item_id in result.ledger, "%s 没进台账" % item_id
    return result.ledger[item_id]


def test_卡片人群取他自己发过多少条卡片(base):
    entry = run(base, "cross.cardCrowd")
    assert entry["minN"] == 0
    assert entry["v"]["10002"] == 4
    assert entry["v"]["10001"] == 0
    assert entry["d"]["10002"] == "发过 4 条卡片"
    assert entry["x"]["10002"] == {"total": 12}


def test_回复关系取他自己回过别人几次(base):
    entry = run(base, "cross.replyBond")
    assert entry["v"]["10002"] == 1
    assert entry["v"]["10003"] == 1
    assert entry["v"]["10001"] == 0
    assert entry["d"]["10002"] == "回别人 1 次"


def test_长度人群取他自己的平均字数(base):
    entry = run(base, "cross.lengthCrowd")
    assert entry["minN"] == 5
    assert entry["n"]["10003"] == 20
    assert entry["v"]["10003"] == pytest.approx(29.5)
    assert entry["v"]["10005"] == 0
    assert entry["v"]["10001"] == pytest.approx(8.643, abs=1e-3)


def test_头衔行为取他自己相对全群平均字数的偏离(base):
    entry = run(base, "cross.titleBehavior")
    assert entry["v"]["10003"] == pytest.approx(2.5066, abs=1e-3)
    assert entry["v"]["10005"] == pytest.approx(-1.0)
    assert "全群 8.4" in entry["d"]["10003"]


def test_机器人类取他占人类发言的份额(base):
    entry = run(base, "cross.botHuman")
    assert entry["v"]["10003"] == pytest.approx(23.81, abs=1e-2)
    assert entry["v"]["10002"] == pytest.approx(14.286, abs=1e-2)
    assert "占人类发言" in entry["d"]["10003"]


def test_冷场关系按他自己发言后的冷场比例算(base):
    entry = run(base, "cross.deadAirBond")
    assert entry["v"]["10002"] == pytest.approx(33.333, abs=1e-2)
    assert entry["v"]["10003"] == 0
    assert entry["d"]["10001"] == "冷场 4/14 次"
    assert entry["x"]["10001"] == {"chance": 14}


def test_时段人群取他自己最集中的那个时段(base):
    entry = run(base, "cross.timeCrowd")
    assert entry["v"]["10001"] == 12
    assert entry["d"]["10001"] == "凌晨 0–5"
    assert entry["d"]["10002"] == "早上 6–8"
    assert entry["x"]["10003"]["total"] == 20


def test_表情时段取他自己表情最多的那个时段(base):
    entry = run(base, "cross.emojiHour")
    assert entry["v"]["10004"] == 1
    assert entry["v"]["10001"] == 0
    assert entry["d"]["10004"] == "下午 14–17 · 1.00 个/条"


def test_图片时段取他自己图片最多的那个时段(base):
    entry = run(base, "cross.imageHour")
    assert entry["v"]["10005"] == pytest.approx(0.143, abs=1e-3)
    assert entry["v"]["10004"] == 0
    assert "张/条" in entry["d"]["10005"]


def test_类型时段取他自己最多的那个消息类型(base):
    entry = run(base, "cross.typeHour")
    assert entry["v"]["10005"] == pytest.approx(85.714, abs=1e-2)
    assert entry["x"]["10005"]["top"] == "sticker"
    assert entry["x"]["10001"]["top"] == "text"


def test_cross_十项在极稀疏数据上也一格不空():
    kept, identity = _three_messages()
    ids = [
        "cross.cardCrowd",
        "cross.replyBond",
        "cross.lengthCrowd",
        "cross.titleBehavior",
        "cross.botHuman",
        "cross.deadAirBond",
        "cross.timeCrowd",
        "cross.emojiHour",
        "cross.imageHour",
        "cross.typeHour",
    ]
    result = build_insights(kept, identity)
    people = {"10001", "10002", "10003"}
    for item_id in ids:
        entry = result.ledger[item_id]
        assert set(entry["v"]) == people, item_id
    # 只有「零门槛的绝对量项」必须是数字；带门槛的相对量项相反，一律 null。
    for item_id in ("cross.cardCrowd", "cross.replyBond"):
        assert set(result.ledger[item_id]["v"].values()) == {0}, item_id
    # 时段人群是绝对量：每人一条消息，主峰段就是他唯一的那个时段，值是 1 条。
    assert set(result.ledger["cross.timeCrowd"]["v"].values()) == {1}
    for item_id in (
        "cross.lengthCrowd",
        "cross.titleBehavior",
        "cross.botHuman",
        "cross.deadAirBond",
        "cross.emojiHour",
        "cross.imageHour",
        "cross.typeHour",
    ):
        entry = result.ledger[item_id]
        assert set(entry["v"].values()) == {None}, item_id
        assert set(entry["n"]) == people, item_id
        # 被门槛挡掉的人不能还挂着 d / x —— 否则卡片上会出现「平均 0.0 字」这种假结论。
        assert not entry.get("d"), item_id
        assert not entry.get("x"), item_id

