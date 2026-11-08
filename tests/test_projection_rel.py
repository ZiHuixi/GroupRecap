"""期 2 投影：rel 域 3 项（每项都要有真实值，不能靠兜底的 0 蒙过去）。"""

from __future__ import annotations

import pytest

from app.core.insights import build_insights
from app.core.repeat import detect_repeats
from tests._helpers import build, ledger_fixture, social_fixture
from tests.test_ledger import _three_messages

IDS = ("rel.closest", "rel.intimate", "rel.interact")


@pytest.fixture(scope="module")
def plain():
    return build(ledger_fixture())


@pytest.fixture(scope="module")
def social():
    kept, identity = build(social_fixture())
    repeats = detect_repeats(kept, key_of=identity.key_of, name_of=identity.name_of)
    return kept, identity, repeats


def run(base, item_id, repeats=None):
    result = build_insights(base[0], base[1], only=[item_id], repeats=repeats)
    assert item_id in result.ledger, "%s 没进台账" % item_id
    return result.ledger[item_id]


def test_最黏的一对取他自己最强的那一段(plain):
    entry = run(plain, "rel.closest")
    assert entry["minN"] == 0
    # 话痨 @ 了夜猫 10 次 —— 双向合计后是这两个人最强的一段。
    assert entry["v"]["10001"] == 10
    assert entry["v"]["10003"] == 10
    assert entry["d"]["10001"] == "和 话痨 共 10 次"
    assert entry["x"]["10001"] == {"partner": "10003", "partnerName": "话痨", "total": 10}
    # 没跟任何人打过交道的人写 0，不是 null。
    assert entry["v"]["10004"] == 0
    assert "10004" not in entry["d"]


def test_回复边也算进最黏的一对(social):
    entry = run(social, "rel.closest", social[2])
    # 10001 与 10002 多出来三条回复，合并计权后从 1 涨到 4。
    assert entry["v"]["10002"] == 4
    assert entry["d"]["10002"] == "和 夜猫 共 4 次"


def test_亲密配对按交替发言算(plain):
    entry = run(plain, "rel.intimate")
    # 表情帝与贴图党各 12 条，一条接一条地刷，间隔 60 秒 -> 12 次交替。
    assert entry["v"]["10004"] == 12
    assert entry["v"]["10005"] == 12
    assert entry["d"]["10004"] == "和 贴图党 交替 12 次"
    assert entry["x"]["10004"] == {"partner": "10005", "partnerName": "贴图党", "total": 12}
    # 夜猫夜里刷屏时没人接话，交替次数是 0。
    assert entry["v"]["10001"] == 0


def test_互动动作算成他与对方的一段关系(plain):
    entry = run(plain, "rel.interact")
    # ledger_fixture 没有互动动作 -> 全员 0，且一个 d 都不许残留。
    assert set(entry["v"].values()) == {0.0}
    assert "d" not in entry


def test_互动动作有样本时双向合并(social):
    entry = run(social, "rel.interact", social[2])
    # 话痨拍了 / 踢了夜猫各一次，夜猫戳了话痨一次 -> 3 次，双向合计。
    assert entry["v"]["10001"] == 3
    assert entry["v"]["10003"] == 3
    assert entry["d"]["10001"] == "和 话痨 互动 3 次"
    assert entry["x"]["10003"] == {"partner": "10001", "partnerName": "夜猫", "total": 3}


def test_稀疏数据上三个人都有格():
    kept, identity = _three_messages()
    result = build_insights(kept, identity, only=list(IDS))
    for item_id in IDS:
        entry = result.ledger[item_id]
        assert set(entry["v"]) == {"10001", "10002", "10003"}, item_id
    # 三条消息前后脚发出、三人轮着说 —— 亲密配对算得出来，关系强度却没有。
    assert result.ledger["rel.intimate"]["v"]["10001"] == 1
    assert result.ledger["rel.closest"]["v"]["10001"] == 0
    assert result.ledger["rel.interact"]["v"]["10001"] == 0
