# -*- coding: utf-8 -*-
"""期 2 的最后十五项个人投影：rec 4 / cmp 5 / play 1 / struct 2 / hist 3。

这批的共同点是「群级纪录 / 榜单 / 分布」要翻成「他自己那一条」：纪录项答「是不是他、
他自己的最好成绩」，榜单项答「他最爱用哪一个」，分布项答「他自己的主峰」。
门槛项（cmp.monthOverMonth / cmp.halfYear / struct.zipf）还要钉住「写 null 的同时 n 如实记录」。
"""

import pytest

from app.core.insights.base import build_insights
from app.core.repeat import detect_repeats
from app.core.segment import Segmenter, SegmentOptions
from tests._helpers import build, ledger_fixture, system_fixture
from tests.test_ledger import _three_messages

SEGMENTER = Segmenter(SegmentOptions(use_stopwords=False))

ITEMS = (
    "rec.longest",
    "rec.busiestMinute",
    "rec.sameSecond",
    "rec.topText",
    "cmp.oneDayKing",
    "cmp.monthlyChampion",
    "cmp.monthOverMonth",
    "cmp.halfYear",
    "cmp.weekly",
    "play.stickerCup",
    "struct.zipf",
    "struct.repeatPower",
    "hist.necro",
    "hist.types",
    "hist.system",
)


def _texts(kept):
    texts = [message.text for message in kept if message.text]
    return texts, [SEGMENTER.cut_filtered(text) for text in texts]


def _ledger(kept, identity, item_id: str):
    texts, tokens = _texts(kept)
    repeats = detect_repeats(kept, key_of=identity.key_of, name_of=identity.name_of)
    result = build_insights(
        kept, identity, texts=texts, tokens=tokens, repeats=repeats, only=[item_id]
    )
    return result.ledger[item_id]


@pytest.fixture(scope="module")
def base():
    return build(ledger_fixture())


@pytest.fixture(scope="module")
def system():
    return build(system_fixture())


def test_最长一条取他自己最长的正文(base) -> None:
    entry = _ledger(base[0], base[1], "rec.longest")
    assert entry["minN"] == 0
    assert entry["v"]["10003"] == 30
    assert entry["v"]["10001"] == 10
    assert entry["v"]["10005"] == 0, "不发正文的人写 0，不是 null"
    assert entry["d"]["10001"] == "10 字 · 10-25 00:32"
    assert entry["x"]["10002"] == {"chars": 16, "ts": 1792796460000}
    assert "10005" not in entry.get("d", {}), "没发过正文的人不该挂一句 0 字的文案"


def test_最热闹一分钟数的是他自己那条(base) -> None:
    entry = _ledger(base[0], base[1], "rec.busiestMinute")
    assert entry["v"]["10006"] == 3
    assert entry["v"]["10005"] == 2
    assert entry["d"]["10006"] == "10-27 14:00 · 3 条"
    assert entry["x"]["10001"] == {"minute": 29880990, "total": 14}


def test_一秒多人按他自己那一秒数(system) -> None:
    entry = _ledger(system[0], system[1], "rec.sameSecond")
    assert entry["v"]["10001"] == 2
    assert entry["v"]["10003"] == 2
    assert entry["v"]["10002"] == 0
    assert entry["d"]["10001"] == "10-27 14:05 · 2 人同秒"
    assert entry["x"]["10001"] == {"second": 1793081100, "people": 2}
    assert "10002" not in entry.get("x", {}), "没赶上同秒的人不写 x"


def test_最高频文本数的是他自己发过几次(base) -> None:
    entry = _ledger(base[0], base[1], "rec.topText")
    assert entry["v"]["10004"] == 6
    assert entry["v"]["10006"] == 4
    assert entry["v"]["10001"] == 0
    assert entry["d"]["10004"] == "哈 · 6 次"
    assert entry["x"]["10004"] == {"text": "哈", "matching": 2, "group": 4}


def test_一日之王取他自己最忙的那一天(base) -> None:
    entry = _ledger(base[0], base[1], "cmp.oneDayKing")
    assert entry["v"]["10005"] == 14
    assert entry["v"]["10002"] == 3
    assert entry["d"]["10002"] == "2026-10-24 · 3 条"
    assert entry["x"]["10001"] == {"day": 20753, "days": 3}


def test_月度冠军数的是他拿过几次月冠(base) -> None:
    entry = _ledger(base[0], base[1], "cmp.monthlyChampion")
    assert entry["v"]["10003"] == 1
    assert entry["v"]["10005"] == 1
    assert entry["v"]["10001"] == 0
    assert entry["d"]["10005"] == "拿过 1 次月冠，最好 14 条（10 月）"
    assert entry["x"]["10005"] == {"wins": 1, "month": 10, "value": 14}


def test_环比看他自己相邻两个月的条数(base) -> None:
    entry = _ledger(base[0], base[1], "cmp.monthOverMonth")
    assert entry["minN"] == 20
    assert set(entry["v"]) == set(entry["n"])
    #: 10003 两个月各 10 条，都没到 CHANGE_MIN_MONTH=20 —— 一对合格的月份都不比较，
    #: 所以全员 null，而 n 如实写 0（不是「跨了几个月」那个 2）。
    assert all(value is None for value in entry["v"].values())
    assert entry["n"]["10003"] == 0
    assert entry["n"]["10001"] == 0
    assert "d" not in entry and "x" not in entry


def test_半年对比看他自己前后半段(base) -> None:
    entry = _ledger(base[0], base[1], "cmp.halfYear")
    assert entry["minN"] == 20
    assert set(entry["v"]) == set(entry["n"])
    #: 门槛筛的是**分母**（前半段条数）：10003 前半段 10 条 < 20，写 null；n 也如实是 10。
    assert entry["v"]["10003"] is None
    assert entry["n"]["10003"] == 10
    assert entry["v"]["10001"] is None
    assert entry["n"]["10001"] == 14
    assert set(entry["v"]) == set(entry["n"])
    assert "d" not in entry and "x" not in entry, "不到门槛的人不该留下像结论的文案"


def test_周榜取他自己最忙的那一周(base) -> None:
    entry = _ledger(base[0], base[1], "cmp.weekly")
    assert entry["v"]["10005"] == 14
    assert entry["v"]["10003"] == 10
    assert entry["d"]["10003"] == "第 1 周 · 10 条"
    assert entry["x"]["10003"] == {"week": 1, "weeks": 2, "total": 20}


def test_表情包大赛取他自己最爱用的那张(base) -> None:
    entry = _ledger(base[0], base[1], "play.stickerCup")
    assert entry["v"]["10005"] == 12
    assert entry["v"]["10001"] == 0
    assert entry["d"]["10005"] == "d41d8cd98f00 · 12 次"
    assert entry["x"]["10005"] == {"token": "d41d8cd98f00b204", "distinct": 1, "total": 12}


def test_词频_zipf_按他自己的词表拟合(base) -> None:
    entry = _ledger(base[0], base[1], "struct.zipf")
    assert entry["minN"] == 8
    assert set(entry["v"]) == set(entry["n"])
    assert entry["v"]["10003"] == pytest.approx(-1.447, abs=1e-3)
    assert entry["v"]["10002"] is None
    assert entry["n"]["10002"] == 5
    assert entry["n"]["10005"] == 0
    assert entry["d"]["10003"] == "斜率 -1.45 · 20 个词"
    assert entry["x"]["10003"] == {"words": 20, "distinct": 20}


def test_复读幂律取他自己参与过的最长一段(base) -> None:
    entry = _ledger(base[0], base[1], "struct.repeatPower")
    assert entry["v"]["10006"] == 4
    assert entry["v"]["10001"] == 0
    assert entry["d"]["10006"] == "最长一段 4 条 · 参与 1 段"
    assert entry["x"]["10006"] == {"segments": 1, "longest": 4}


def test_化石级消息数的是他自己被挖坟的记录(base) -> None:
    entry = _ledger(base[0], base[1], "hist.necro")
    assert entry["v"]["10001"] == pytest.approx(0.27, abs=0.01)
    assert entry["v"]["10002"] == pytest.approx(0.29, abs=0.01)
    assert entry["v"]["10003"] == 0
    assert entry["d"]["10001"] == "早起 隔了 0.3 天才回他"
    assert entry["x"]["10001"] == {"ref": 17, "times": 1}


def test_消息类型演化取他自己最常发的类型(base) -> None:
    entry = _ledger(base[0], base[1], "hist.types")
    assert entry["v"]["10005"] == 12
    assert entry["v"]["10001"] == 14
    assert entry["d"]["10005"] == "贴纸 · 12 条"
    assert entry["x"]["10005"] == {"kind": "sticker", "kinds": 2, "total": 14}


def test_系统消息史数的是他自己触发过几次(system) -> None:
    entry = _ledger(system[0], system[1], "hist.system")
    assert entry["v"]["10001"] == 1
    assert entry["v"]["10003"] == 1
    assert entry["v"]["10002"] == 0
    assert entry["d"]["10001"] == "「撤回」1 次"
    assert entry["d"]["10003"] == "「加群」1 次"
    assert entry["x"]["10003"] == {"event": "加群", "total": 2}


def test_十五项在极稀疏数据上也一格不空() -> None:
    kept, identity = _three_messages()
    texts, tokens = _texts(kept)
    repeats = detect_repeats(kept, key_of=identity.key_of, name_of=identity.name_of)
    result = build_insights(
        kept, identity, texts=texts, tokens=tokens, repeats=repeats, only=list(ITEMS)
    )
    people = {"10001", "10002", "10003"}
    for item_id in ITEMS:
        entry = result.ledger[item_id]
        assert set(entry["v"]) == people, item_id
        assert set(entry.get("n") or ()) <= people, item_id
    #: 三条消息的极端稀疏下，绝对量项仍然要给数字（不能拿 null 冒充「算过」）。
    assert result.ledger["rec.longest"]["v"] == {"10001": 1, "10002": 1, "10003": 1}
    assert result.ledger["cmp.weekly"]["v"] == {"10001": 1, "10002": 1, "10003": 1}
    assert result.ledger["cmp.oneDayKing"]["v"] == {"10001": 1, "10002": 1, "10003": 1}
    #: 门槛项在三条消息下必须全员 null，同时 n 如实记录样本量。
    assert all(value is None for value in result.ledger["struct.zipf"]["v"].values())
    assert set(result.ledger["struct.zipf"]["n"]) == people
