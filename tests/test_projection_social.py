"""期 2 投影：social 域 4 项（每项都要有真实值，不能靠兜底的 0 蒙过去）。"""

from __future__ import annotations

import pytest

from app.core.insights import build_insights
from app.core.repeat import detect_repeats
from tests._helpers import build, ledger_fixture, social_fixture
from tests.test_ledger import _three_messages


@pytest.fixture(scope="module")
def plain():
    """``ledger_fixture``：没有任何「有来有回」的关系，也没有互动动作。"""

    return build(ledger_fixture())


@pytest.fixture(scope="module")
def social():
    """``social_fixture``：补了双向往来、互动动作与一段四人复读。"""

    kept, identity = build(social_fixture())
    repeats = detect_repeats(kept, key_of=identity.key_of, name_of=identity.name_of)
    return kept, identity, repeats


def run(base, item_id, repeats=None):
    kept, identity = base[0], base[1]
    result = build_insights(kept, identity, only=[item_id], repeats=repeats)
    assert item_id in result.ledger, "%s 没进台账" % item_id
    return result.ledger[item_id]


def test_对等度取他最好的一段双向往来(social):
    entry = run(social, "social.balance", social[2])
    assert entry["minN"] == 0
    # 10001 回 10002 三条、10002 回 10001 一条 -> 1/3，总量 4。
    assert entry["v"]["10001"] == pytest.approx(0.3333)
    assert entry["v"]["10002"] == pytest.approx(0.3333)
    assert entry["d"]["10001"] == "和 早起 对等 33%（3 ↔ 1）"
    assert entry["x"]["10001"] == {"partner": "10002", "partnerName": "早起", "total": 4}


def test_没有双向往来的人对等度是零而不是_null(plain):
    entry = run(plain, "social.balance")
    # 绝对量（比率型但分母为 0 时照样有定义）：全员 0，一个 null 都不许有。
    assert set(entry["v"].values()) == {0.0}
    assert entry["d"]["10003"] == "对等 0%"


def test_单箭头取他发出的最重一条(plain):
    entry = run(plain, "social.arrow")
    assert entry["v"]["10003"] == 10
    assert entry["v"]["10002"] == 1
    assert entry["d"]["10003"] == "对 夜猫 单向 10 次"
    assert entry["x"]["10003"] == {"target": "10001", "targetName": "夜猫"}
    # 对方回过话的人不该被算成单箭头。
    assert entry["v"]["10001"] == 0
    assert "10001" not in entry["d"]


def test_对等之后单箭头就消失了(social):
    entry = run(social, "social.arrow", social[2])
    # 10001 与 10002 已经双向，那三条不再算单箭头。
    assert entry["v"]["10001"] == 0
    assert entry["v"]["10002"] == 0
    assert entry["v"]["10003"] == 10


def test_复读派系数他参与过几段(social):
    entry = run(social, "social.repeatFaction", social[2])
    # 一段四人复读（表情帝 / 贴图党 / 复读机）+ 复读机自己那 4 条「确实」。
    assert entry["v"]["10004"] == 1
    assert entry["v"]["10005"] == 1
    assert entry["v"]["10006"] == 2
    assert entry["d"]["10004"] == "参与复读 1 段，最常和 贴图党"
    assert entry["x"]["10006"] == {"events": 2}
    # 没参与的人写 0，不是 null。
    assert entry["v"]["10001"] == 0


def test_没有复读时全员是零(plain):
    entry = run(plain, "social.repeatFaction")
    assert set(entry["v"].values()) == {0.0}
    assert "d" not in entry


def test_互动动词取他自己最常用的那个(social):
    entry = run(social, "social.interactVerbs", social[2])
    assert entry["v"]["10001"] == 1
    assert entry["v"]["10003"] == 1
    assert entry["d"]["10001"] == "戳了戳 1 次"
    assert entry["d"]["10003"] == "拍了拍 1 次"
    assert entry["x"]["10003"] == {"verb": "拍了拍", "verbs": 2, "total": 2}
    assert entry["v"]["10004"] == 0


def test_稀疏数据上四个人都有格():
    kept, identity = _three_messages()
    result = build_insights(
        kept,
        identity,
        only=["social.balance", "social.arrow", "social.repeatFaction", "social.interactVerbs"],
    )
    for item_id in ("social.balance", "social.arrow", "social.repeatFaction", "social.interactVerbs"):
        entry = result.ledger[item_id]
        assert set(entry["v"]) == {"10001", "10002", "10003"}, item_id
        assert set(entry["v"].values()) == {0.0}, item_id
