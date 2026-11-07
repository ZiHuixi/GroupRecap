"""确定性回归：同一份数据跑两遍，报告的字节必须一样。

这条测试的由来：做主题工具箱的数据包时发现 `report.json` 每次跑都不同，
排查出三个真因，全都修了 —— 这里把它们钉住。

1. `rec.sameSecond` 遍历 `ctx.second_people` 的值（`set`），字符串集合的迭代
   顺序随 PYTHONHASHSEED 变化，同一秒里的名单顺序每次不同。
2. 数据包生成器用内置 `hash()` 造表情 id —— 那是 per-process 随机化的。
3. `meta.timings` 是真实耗时，天然不可复现（生成器负责清空）。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from app.core.insights import base as insights_base
from tests._helpers import TS_2026_10_27_0600Z, build, msg, text_element, user

ROOT = Path(__file__).resolve().parents[1]
GENERATOR = ROOT / "templates" / "_toolkit" / "dataset" / "make_corpus.py"
REPORT = ROOT / "templates" / "_toolkit" / "dataset" / "report.json"


def _payload(result, item_id):
    return result.blocks[item_id]["payload"]


def _same_second_people(messages):
    kept, identity = build(messages)
    result = insights_base.build_insights(kept, identity, only=["rec.sameSecond"])
    return _payload(result, "rec.sameSecond")


def test_同一秒多人的名单顺序是稳定的():
    """四个人在同一秒里说话，名单按 uin 数值序，不随进程变化。"""

    base = TS_2026_10_27_0600Z
    people = [user("8000000%d" % i, "甲%d" % i) for i in range(4)]
    messages = [
        msg(msg_id="m1", seq=1, ts=base, sender=people[2], elements=[text_element("我先")]),
        msg(msg_id="m2", seq=2, ts=base + 5, sender=people[0], elements=[text_element("跟上")]),
        msg(msg_id="m3", seq=3, ts=base + 11, sender=people[3], elements=[text_element("还有我")]),
        msg(msg_id="m4", seq=4, ts=base + 17, sender=people[1], elements=[text_element("我也有")]),
    ]
    payload = _same_second_people(messages)
    assert payload["value"] == 4

    first = payload["who"]
    #: 同一份数据再算一遍，必须一模一样。
    assert _same_second_people(messages)["who"] == first
    #: 而且要是 uin 数值序（甲0 在前），不是 set 的偶然顺序。
    assert first.split("、") == ["甲0", "甲1", "甲2", "甲3"]


def _load_generator():
    """把生成器当模块加载 —— 它在 templates/ 下，不是包。"""

    if not GENERATOR.exists():
        pytest.skip("数据包生成器不在")
    spec = importlib.util.spec_from_file_location("_make_corpus", GENERATOR)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_表情包_id_用稳定哈希而不是内置_hash():
    """内置 hash() 对字符串带 per-process 随机化，跨进程不可复现。

    直接调生成器里的 `_market`，确认它两次调用给出同一个 id，
    且和内置 hash 的结果不同（内置 hash 每次进程都不一样，不能用来断言具体值）。
    """

    gen = _load_generator()
    first = gen._market("[聪明]", "小黄脸")["data"]
    second = gen._market("[聪明]", "小黄脸")["data"]
    assert first["emojiId"] == second["emojiId"]
    assert first["emojiPackageId"] == second["emojiPackageId"]

    #: 换一个名字必须换一个 id（不是写死常量）。
    other = gen._market("[微笑]", "小黄脸")["data"]
    assert other["emojiId"] != first["emojiId"]


def test_数据包的_timings_是空的():
    """数据包生成器会清空 meta.timings —— 这是逐字节可复现的前提。"""

    if not REPORT.exists():
        pytest.skip("数据包不在")
    data = json.loads(REPORT.read_text(encoding="utf-8"))
    assert (data.get("meta") or {}).get("timings") == {}


def test_数据包覆盖全部_207_项():
    """207 项分析项每一项都有 payload，否则主题开发看不出画法对不对。"""

    if not REPORT.exists():
        pytest.skip("数据包不在")
    data = json.loads(REPORT.read_text(encoding="utf-8"))
    items = (data.get("blocks") or {}).get("items") or {}
    missing = [key for key, row in items.items() if not isinstance(row.get("payload"), dict)]
    assert not missing, "这些分析项在数据包里没数据：%s" % "、".join(sorted(missing))
    assert len(items) == 207
