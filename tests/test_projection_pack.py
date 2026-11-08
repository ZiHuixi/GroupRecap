# -*- coding: utf-8 -*-
"""表情包四项（pack.top / reuse / spread / timeline）的个人投影。

口径：这类「群形状」项的个人版一律取「他自己那一份」的一个可排序标量进 v，
一句短文案进 d，少量标识符进 x —— 向量绝不进 x（2000 人的切片撑不住）。
"""

from __future__ import annotations

import pytest

from app.core.insights.base import build_insights
from tests._helpers import build, ledger_fixture, pack_fixture
from tests.test_ledger import _three_messages

ITEMS = ("pack.top", "pack.reuse", "pack.spread", "pack.timeline")


@pytest.fixture(scope="module")
def base():
    return build(ledger_fixture())


@pytest.fixture(scope="module")
def packed():
    return build(pack_fixture())


def run(base, item_id, **kwargs):
    kept, identity = base
    result = build_insights(kept, identity, texts=[], tokens=[], only=[item_id], **kwargs)
    return result.ledger[item_id]


def test_最热表情包取他自己最常用的那一张(base):
    entry = run(base, "pack.top")
    assert entry["minN"] == 0
    # 只有 10005 发过表情包；其余人没发过就是 0，绝不写 null。
    assert entry["v"]["10005"] == 12
    assert entry["v"]["10001"] == 0
    assert entry["d"]["10005"] == "d41d8cd9 · 12 次"
    assert entry["x"]["10005"] == {"md5": "d41d8cd9", "distinct": 1, "total": 12}
    # 没发过的人不挂 x（稀疏），但一定有 v。
    assert "10001" not in (entry.get("x") or {})
    assert set(entry["v"]) == {"10001", "10002", "10003", "10004", "10005", "10006"}


def test_复用率按他自己的张数算(base):
    entry = run(base, "pack.reuse")
    assert entry["minN"] == 0
    # 同一张发 12 次 = 12 次里 11 次落在「不止一张」上 → (12-1)/12。
    assert entry["v"]["10005"] == pytest.approx(0.9167, abs=1e-3)
    assert entry["d"]["10005"] == "1 张里 1 张复用（92%）"
    assert entry["v"]["10002"] == 0


def test_传播只看他自己带起来的那一张(packed):
    entry = run(packed, "pack.spread")
    assert entry["v"]["10005"] == 1
    assert entry["d"]["10005"] == "带动 1 张被跟用 · 中位 0 分钟"
    assert entry["x"]["10005"]["partner"] == "10006"
    # 跟用的人自己不算「带动别人」。
    assert entry["v"]["10006"] == 0


def test_月趋势取他自己发得最多的那个月(packed):
    entry = run(packed, "pack.timeline")
    assert entry["v"]["10005"] == 12
    assert entry["d"]["10005"] == "2026-10 · 12 次（新增 1 张）"
    assert entry["x"]["10005"]["months"] == 2


def test_四项在极稀疏数据上也一格不空():
    kept, identity = _three_messages()
    result = build_insights(kept, identity, texts=[], tokens=[], only=list(ITEMS))
    for item_id in ITEMS:
        entry = result.ledger[item_id]
        # 一项都没发过也必须给全员一格 0.0 —— 绝对量项零 null。
        assert set(entry["v"]) == {"10001", "10002", "10003"}
        assert all(value == 0 for value in entry["v"].values())
