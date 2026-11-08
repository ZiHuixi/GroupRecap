"""期 2 投影：word 域 2 项（每项都要有真实值，不能靠兜底的 0 蒙过去）。"""

from __future__ import annotations

import pytest

from app.core.insights import build_insights
from tests._helpers import build, ledger_fixture
from tests.test_ledger import _three_messages

PAIR_ROWS = [
    {"a": "确实", "b": "是这样", "ab": "确实是这样", "freq": 12, "pmi": 6.1, "score": 5.2},
    {"a": "还没", "b": "睡", "ab": "还没睡", "freq": 9, "pmi": 4.4, "score": 4.9},
    {"a": "早上", "b": "好", "ab": "早上好", "freq": 7, "pmi": 3.3, "score": 4.1},
]


@pytest.fixture(scope="module")
def base():
    return build(ledger_fixture())


def run(base, item_id, **kwargs):
    result = build_insights(base[0], base[1], only=[item_id], **kwargs)
    assert item_id in result.ledger, "%s 没进台账" % item_id
    return result.ledger[item_id]


def test_表情位置取他自己最常摆的位置(base):
    entry = run(base, "word.emojiPos")
    assert entry["minN"] == 0
    # 只有复读机带 emoji（「确实 😂」），位置是句中。
    assert entry["v"]["10006"] == 6
    assert entry["d"]["10006"] == "句中 · 6 条"
    assert entry["x"]["10006"] == {"pos": "句中", "total": 6, "kinds": 1}
    # 不带表情的人写 0，不是 null。
    assert entry["v"]["10001"] == 0
    assert "10001" not in entry["d"]


def test_拼词建议按他自己的话数命中(base):
    entry = run(base, "word.pairs", word_pairs=PAIR_ROWS)
    assert entry["minN"] == 0
    # 「还没睡，第 0 条」命中「还没睡」，「早上好，第 i 条」命中「早上好」。
    assert entry["v"]["10001"] == 1
    assert entry["v"]["10002"] == 1
    assert entry["d"]["10001"] == "推动 1 条拼词，最常用「还没睡」"
    assert entry["x"]["10002"] == {"pairs": 1, "best": "早上好"}
    # 没命中任何建议的人写 0。
    assert entry["v"]["10003"] == 0


def test_没有拼词建议时全员是零(base):
    entry = run(base, "word.pairs")
    assert set(entry["v"].values()) == {0.0}
    assert "d" not in entry


def test_稀疏数据上三个人都有格():
    kept, identity = _three_messages()
    result = build_insights(kept, identity, only=["word.emojiPos", "word.pairs"], word_pairs=PAIR_ROWS)
    for item_id in ("word.emojiPos", "word.pairs"):
        entry = result.ledger[item_id]
        assert set(entry["v"]) == {"10001", "10002", "10003"}, item_id
        assert set(entry["v"].values()) == {0.0}, item_id
