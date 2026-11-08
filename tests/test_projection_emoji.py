# -*- coding: utf-8 -*-
"""期 2 投影：emoji / 自带表情 / 商城表情 三域九项。

三域的形状一样：群级问「哪个字形用得最多」，个人版问「**他**最常用的是哪一个」。
这里断言的不只是「有值」，而是「这个字形 / 这一类 / 这个包号」，顺带钉住
多样性用的是熵而不是种类数（种类数相同、分布不同的人必须算出不同的值）。
"""

from __future__ import annotations

from typing import Any, Dict

import pytest

from app.core.insights import build_insights
from tests._helpers import build, ledger_fixture


@pytest.fixture(scope="module")
def base() -> Dict[str, Any]:
    kept, identity = build(ledger_fixture())
    return {"kept": kept, "identity": identity}


def run(base: Dict[str, Any], item_id: str) -> Dict[str, Any]:
    result = build_insights(base["kept"], base["identity"], only=[item_id])
    assert item_id in result.ledger, item_id
    return result.ledger[item_id]


# ------------------------------------------------------------- Unicode emoji


def test_最常用_emoji_取他自己用得最多的字形(base: Dict[str, Any]) -> None:
    """复读机前 6 条轮流挂 😂/🐱/🌸，😂 4 次、🐱 1 次、🌸 1 次 —— 取最多的 😂。"""

    entry = run(base, "emoji.top")
    assert entry["minN"] == 0
    assert entry["v"]["10006"] == 4
    assert entry["x"]["10006"]["glyph"] == "😂"
    assert entry["x"]["10006"]["distinct"] == 3
    assert entry["x"]["10006"]["total"] == 6
    # 没用过 emoji 的人写 0 而不是 null：这是绝对量项（spec §3.2 不变量②）。
    for key in ("10001", "10002", "10003", "10004", "10005"):
        assert entry["v"][key] == 0, key


def test_emoji_情绪取他自己最多的那一类(base: Dict[str, Any]) -> None:
    """😂 归「笑」，🐱 归「兽」，🌸 归「物」。"""

    entry = run(base, "emoji.mood")
    assert entry["v"]["10006"] == 4
    assert entry["x"]["10006"]["cat"] == "笑"
    assert entry["x"]["10006"]["total"] == 6
    assert entry["d"]["10006"] == "笑"


def test_emoji_多样性用熵而不是种类数(base: Dict[str, Any]) -> None:
    """三种字形、分布 4/1/1 → 熵 = 1.252 比特（不是 3）。"""

    entry = run(base, "emoji.diversity")
    assert entry["v"]["10006"] == pytest.approx(1.252, abs=1e-3)
    assert entry["x"]["10006"]["distinct"] == 3
    assert entry["v"]["10001"] == 0


# --------------------------------------------------------------- QQ 自带表情


def test_最常用自带表情取他自己用得最多的那个(base: Dict[str, Any]) -> None:
    """表情帝 6 条自带表情：[微笑] 4 次、[大哭] 2 次。"""

    entry = run(base, "face.top")
    assert entry["v"]["10004"] == 4
    assert entry["x"]["10004"]["label"] == "微笑"
    assert entry["x"]["10004"]["distinct"] == 2
    assert entry["d"]["10004"] == "/微笑"
    for key in ("10001", "10002", "10003", "10005", "10006"):
        assert entry["v"][key] == 0, key


def test_自带表情情绪取他自己最多的那一类(base: Dict[str, Any]) -> None:
    """[微笑] 与 [大哭] 都归「笑」以外的类要分开算：微笑→笑，大哭→哭。"""

    entry = run(base, "face.mood")
    assert entry["v"]["10004"] == 4
    assert entry["x"]["10004"]["mood"] == "笑"
    assert entry["x"]["10004"]["total"] == 6


def test_自带表情多样性用熵(base: Dict[str, Any]) -> None:
    """4/2 分布 → 熵 0.918 比特。"""

    entry = run(base, "face.diversity")
    assert entry["v"]["10004"] == pytest.approx(0.918, abs=1e-3)
    assert entry["x"]["10004"]["distinct"] == 2


# ----------------------------------------------------------------- 商城表情


def test_最常用商城表情取他自己用得最多的那个(base: Dict[str, Any]) -> None:
    """[聪明] 4 次、[无语] 2 次。"""

    entry = run(base, "market.top")
    assert entry["v"]["10004"] == 4
    assert entry["x"]["10004"]["label"] == "聪明"
    assert entry["x"]["10004"]["distinct"] == 2
    assert entry["d"]["10004"] == "[聪明]"


def test_商城表情出处取他自己用得最多的那个包(base: Dict[str, Any]) -> None:
    """236627 用 4 次、236628 用 2 次 —— 个人版落到「他最常用的包号」。"""

    entry = run(base, "market.package")
    assert entry["v"]["10004"] == 4
    assert entry["x"]["10004"]["package"] == 236627
    assert entry["x"]["10004"]["packages"] == 2
    assert entry["x"]["10004"]["total"] == 6
    assert entry["d"]["10004"] == "表情包 236627 · 4 次"


def test_三个表情域在极稀疏数据上也一格不空() -> None:
    """三条纯文本消息：所有值都是 0，但每个人每项都必须有格。"""

    from tests.test_ledger import _three_messages

    kept, identity = _three_messages()
    result = build_insights(kept, identity)
    people = {"10001", "10002", "10003"}
    items = (
        "emoji.top", "emoji.mood", "emoji.diversity",
        "face.top", "face.mood", "face.diversity",
        "market.top", "market.package",
    )
    for item_id in items:
        entry = result.ledger[item_id]
        assert set(entry["v"]) == people, item_id
        assert all(entry["v"][key] == 0 for key in people), item_id
