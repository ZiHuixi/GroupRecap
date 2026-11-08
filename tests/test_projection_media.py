# -*- coding: utf-8 -*-
"""media 六项的个人投影（期 2）。

群级项回答「全群最热的那张图 / 最大的一笔体积」，个人版一律换成「他自己那一张」，
所以这里每条都钉住某个人的具体数字，而不是「有没有格子」—— 兜底逻辑会给没交台账
的个人项补一整列 0.0，只断言「有键」等于什么都没测。
"""

from __future__ import annotations

from typing import Any, Dict, List

import pytest

from app.core.insights import build_insights
from app.core.segment import SegmentOptions, Segmenter
from tests._helpers import build, ledger_fixture, media_fixture

SEGMENTER = Segmenter(SegmentOptions(use_stopwords=False))


def run(messages: List[Dict[str, Any]], item_id: str) -> Dict[str, Any]:
    """跑一项，返回它那一格台账。"""

    kept, identity = build(messages)
    texts = [message.text for message in kept if message.text]
    tokens = [SEGMENTER.cut_filtered(text) for text in texts]
    result = build_insights(kept, identity, only=[item_id], texts=texts, tokens=tokens)
    return result.ledger[item_id]


def test_最热图片取他自己反复发的那一张() -> None:
    entry = run(ledger_fixture(), "media.hotImage")

    #: 贴图党一个人发了 14 张同一 md5 的图，别人一张没发 —— 绝对量项，缺席就是 0。
    assert entry["minN"] == 0
    assert entry["v"]["10005"] == 14
    assert entry["d"]["10005"] == "图 d41d8cd9… · 14 次"
    assert entry["x"]["10005"]["distinct"] == 1
    for key in ("10001", "10002", "10003", "10004", "10006"):
        assert entry["v"][key] == 0
        assert key not in entry.get("d", {})


def test_最热图片按次数取最大_不是按种类() -> None:
    entry = run(media_fixture(), "media.hotImage")

    #: 加料后贴图党有 3 种 md5、共 15 张，但最常用的那一种仍是 15 次那张。
    assert entry["v"]["10005"] == 15
    assert entry["x"]["10005"] == {"md5": "d41d8cd9", "distinct": 3}
    #: 早起只发过 1 张图，也要有自己的那一格（绝对量项不设门槛）。
    assert entry["v"]["10002"] == 1
    assert entry["d"]["10002"] == "图 big-png… · 1 次"


def test_卡片来源取他自己发得最多的那个_App() -> None:
    entry = run(ledger_fixture(), "media.cards")

    assert entry["v"]["10002"] == 4
    assert entry["d"]["10002"] == "GitHub 4 条卡片"
    assert entry["x"]["10002"] == {"app": "GitHub", "total": 4}
    #: 一条卡片都没发过的人：0 分、且不许留标签。
    assert entry["v"]["10001"] == 0
    assert "10001" not in entry.get("d", {})


def test_链接域名取他自己发得最多的那个域名() -> None:
    entry = run(ledger_fixture(), "media.links")

    assert entry["v"]["10002"] == 4
    assert entry["d"]["10002"] == "github.com 4 条链接"
    assert entry["x"]["10002"] == {"domain": "github.com", "hosts": 1, "total": 4}
    assert entry["v"]["10005"] == 0


def test_最大的图取他自己那张_不是全群那张() -> None:
    entry = run(ledger_fixture(), "media.biggest")

    #: 夹具里全是同一张 1234 字节的 a.jpg —— 只有发过图的人有值。
    assert entry["v"]["10005"] == 1234
    assert entry["d"]["10005"] == "a.jpg · 1.2 KB"
    assert entry["v"]["10001"] == 0
    assert "10001" not in entry.get("d", {})


def test_最大的图在加料后按字节比而不是按张数() -> None:
    entry = run(media_fixture(), "media.biggest")

    #: 3 MB 的巨图是两个人各自的最大一张；贴图党虽然发了 18 个资源，
    #: 但最大值仍是那张 3 MB（不是「发得多就大」）。
    assert entry["v"]["10005"] == 3_145_728
    assert entry["v"]["10002"] == 3_145_728
    assert entry["d"]["10005"] == "巨图.png · 3.0 MB"


def test_月上传体积取他自己最重的那一个月() -> None:
    entry = run(media_fixture(), "media.spaceTrend")

    assert entry["v"]["10005"] == pytest.approx(11.52)
    assert entry["d"]["10005"] == "10 月 · 11.5 MB"
    assert entry["x"]["10005"]["month"] == 10
    assert entry["v"]["10002"] == pytest.approx(3.0)
    #: 一个资源都没有的人：0，且不给月份标签（他没上传过，谈不上「哪个月最多」）。
    assert entry["v"]["10006"] == 0
    assert "10006" not in entry.get("d", {})


def test_文件类型谱取他自己最多的那一类() -> None:
    entry = run(media_fixture(), "media.fileTypes")

    assert entry["v"]["10005"] == 17
    assert entry["d"]["10005"] == "图片 17 个"
    #: 四种扩展名（jpg/png/gif/zip）里图片占 17 个，zip 只有一个。
    assert entry["x"]["10005"] == {"group": "图片", "exts": 4, "total": 18}
    assert entry["v"]["10002"] == 1


def test_六项在极稀疏数据上也一格不空() -> None:
    kept, identity = build(ledger_fixture())
    result = build_insights(
        kept,
        identity,
        only=[
            "media.hotImage",
            "media.cards",
            "media.links",
            "media.biggest",
            "media.spaceTrend",
            "media.fileTypes",
        ],
        texts=[message.text for message in kept if message.text],
    )
    everyone = {"10001", "10002", "10003", "10004", "10005", "10006"}
    for item_id in result.order:
        assert set(result.ledger[item_id]["v"]) == everyone
