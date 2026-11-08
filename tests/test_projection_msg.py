"""期 2 投影：msg 域 1 项（每项都要有真实值，不能靠兜底的 0 蒙过去）。"""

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


def test_长度时段取他自己最长的那一段(base):
    entry = run(base, "msg.lengthHour")
    assert entry["minN"] == 0
    assert entry["v"]["10003"] == pytest.approx(30.0)
    assert entry["v"]["10001"] == pytest.approx(9.0)
    assert entry["d"]["10003"] == "18–22 点 · 30.0 字"
    assert entry["x"]["10003"] == {"bucket": "18–22 点", "total": 20}


def test_只发图的人也要有一段自己的标签(base):
    entry = run(base, "msg.lengthHour")
    # 贴图党 14 条正文都是空的，中位数是 0 字 —— 但「哪个时段最长」仍有答案。
    assert entry["v"]["10005"] == 0
    assert entry["d"]["10005"] == "13–17 点 · 0.0 字"
    assert entry["x"]["10005"]["total"] == 14


def test_稀疏数据上三个人都有格():
    kept, identity = _three_messages()
    entry = build_insights(kept, identity, only=["msg.lengthHour"]).ledger["msg.lengthHour"]
    assert set(entry["v"]) == {"10001", "10002", "10003"}
    assert set(entry["v"].values()) == {1.0}

