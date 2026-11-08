# -*- coding: utf-8 -*-
"""梗文化七项（hot / long / short / numeric / repeat / chain / verdicts）的个人投影。

梗候选对象本身不带「按发送人的计数」，所以个人版一律回到消息正文里数：
「这些候选里，他自己最常用的是哪一条」。复读与接龙例外 —— 它们自带发起人 key。
"""

from __future__ import annotations

from collections import Counter

import pytest

from app.core.chains import detect_chains
from app.core.insights.base import build_insights
from app.core.memes import mine_memes
from app.core.repeat import detect_repeats
from app.core.segment import Segmenter, SegmentOptions
from app.core.shortmeme import mine_numeric_strings, mine_short_memes
from tests._helpers import build, ledger_fixture, meme_fixture
from tests.test_ledger import _three_messages

ITEMS = (
    "meme.hot",
    "meme.long",
    "meme.short",
    "meme.numeric",
    "meme.repeat",
    "meme.chain",
    "meme.verdicts",
)


def _mined(messages):
    kept, identity = build(messages)
    texts = [message.text for message in kept if message.text]
    segmenter = Segmenter(SegmentOptions(use_stopwords=False))
    tokens = [segmenter.cut_filtered(text) for text in texts]
    keys = [identity.key_of(message.sender) for message in kept if message.text]
    links = [message.has_link for message in kept if message.text]
    freq: Counter = Counter()
    for row in tokens:
        for token in row:
            freq[token] += 1
    return {
        "kept": kept,
        "identity": identity,
        "texts": texts,
        "tokens": tokens,
        "memes": mine_memes(kept, key_of=identity.key_of, cut=segmenter.cut_filtered),
        "short_memes": mine_short_memes(texts, tokens, keys, links, word_freq=freq),
        "numerics": mine_numeric_strings(texts, keys),
        "repeats": detect_repeats(kept, key_of=identity.key_of, name_of=identity.name_of),
        "chains": detect_chains(kept, key_of=identity.key_of, name_of=identity.name_of),
    }


@pytest.fixture(scope="module")
def plain():
    return _mined(ledger_fixture())


@pytest.fixture(scope="module")
def mimes():
    return _mined(meme_fixture())


def run(fixture, item_id):
    result = build_insights(
        fixture["kept"],
        fixture["identity"],
        texts=fixture["texts"],
        tokens=fixture["tokens"],
        only=[item_id],
        memes=fixture["memes"],
        short_memes=fixture["short_memes"],
        numerics=fixture["numerics"],
        repeats=fixture["repeats"],
        chains=fixture["chains"],
    )
    return result.ledger[item_id]


def test_梗榜取他自己说得最多的那条候选(plain):
    entry = run(plain, "meme.hot")
    assert entry["minN"] == 0
    # 候选梗全是从 10003 的长正文里挖出来的，他自己每条都命中。
    assert entry["v"]["10003"] == 20
    assert entry["d"]["10003"] == "这是一段刻意写得很长的正文内容"
    assert entry["x"]["10003"]["candidates"] >= 1
    # 别人一句都没说过 → 0，绝不写 null。
    assert entry["v"]["10001"] == 0
    assert "10001" not in (entry.get("x") or {})


def test_长梗榜只数四个字以上的候选(plain):
    entry = run(plain, "meme.long")
    assert entry["v"]["10003"] == 20
    assert len(entry["d"]["10003"]) >= 4


def test_短梗通道取他自己用得最多的那条(mimes):
    entry = run(mimes, "meme.short")
    # 五个人各发 6 条「好家伙」，它同时是唯一的短梗候选。
    assert entry["v"]["10001"] == 6
    assert entry["v"]["10005"] == 6
    assert entry["d"]["10001"] == "好家伙"
    # 没发过这条的人就是 0。
    assert entry["v"]["10006"] == 0


def test_数字串取他自己发得最多的那个(mimes):
    entry = run(mimes, "meme.numeric")
    assert entry["v"]["10001"] == 6
    assert entry["v"]["10003"] == 6
    assert entry["d"]["10001"] == "233"
    assert entry["v"]["10004"] == 0


def test_复读榜按他自己起头的段数算(mimes):
    entry = run(mimes, "meme.repeat")
    assert entry["v"]["10001"] == 3
    assert entry["d"]["10001"] == "起头被复读 3 段；自己被跟着复读 10 次"
    # 起了 0 段的人不挂文案（0 分格配一句像结论的话容易被误读）。
    assert entry["v"]["10002"] == 0
    assert "10002" not in (entry.get("d") or {})
    # 但 n/x 仍然照实记他被跟着复读了多少次。
    assert entry["x"]["10002"]["followed"] == 13


def test_接龙榜按他自己起头的段数算(mimes):
    entry = run(mimes, "meme.chain")
    assert entry["v"]["10001"] == 1
    assert entry["d"]["10001"] == "起头 1 段接龙，最长 30 条"
    assert entry["v"]["10002"] == 0


def test_五类判定按他自己的话命中的那一类(plain):
    entry = run(plain, "meme.verdicts")
    assert entry["v"]["10003"] == 1
    assert entry["d"]["10003"] == "「通用短语」1 条"
    assert entry["x"]["10003"]["verdict"] == "通用短语"
    assert entry["v"]["10001"] == 0


def test_七项在极稀疏数据上也一格不空():
    kept, identity = _three_messages()
    result = build_insights(kept, identity, only=list(ITEMS))
    for item_id in ITEMS:
        entry = result.ledger[item_id]
        assert set(entry["v"]) == {"10001", "10002", "10003"}
        assert all(value == 0 for value in entry["v"].values())
