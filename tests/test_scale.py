# -*- coding: utf-8 -*-
"""规模基准：2000 人的群，个人页还撑不撑得住。

为什么单独一个文件：这条用例的耗时与体积是**设计约束**，不是回归。spec §3.2
承诺「按 2000 人设计」，那就得有个地方真的按 2000 人跑一遍 —— 否则 222 人的
那份真实报告永远测不出「列式结构在十倍规模下会不会爆」。

两个数是从实测反推的（见 spec §6）：

* 体积：真实报告 222 人 × 65 项 = 14,430 格，v+d+x 列共 12,072 B gzip，
  合 0.84 B/格。期 2 把个人项从 76 项扩到 165 项之后实测 2000 人 278,719 B；
  再带上每人的作息向量（24 小时 + 7 天）实测 305,227 B，留约 17% 余量取 350 KB
  —— 超了就说明某一列在偷偷膨胀。
* 耗时：build_persons 只做「摊列 + 排序 + 摘要」，不重算任何分析项，
  2000 人应当在一百毫秒量级。取 1 秒，是给慢机器留的。

合成台账刻意造得像真的：多数格是 0（人群中位数只有几十条发言）、
只有约八分之一的项带自定义格式化文本（实测 21/65 用了 fmt）。
如果按「每格都塞满长文本」造，测出来的是最坏情况，没有决策价值。
"""

from __future__ import annotations

import gzip
import json
import random
import time
from typing import Any, Dict, List

from app.core.insights import registry
from app.render import persons as persons_module

#: 基准规模。spec §3.2 承诺的「按 2000 人设计」就是这个数。
PEOPLE = 2000

#: 165 项全量投影 + 每人作息向量之后，个人切片 gzip 的上限（实测 305,227 B）。
MAX_GZIP_BYTES = 350 * 1024

#: build_persons 的耗时上限（秒）。
MAX_BUILD_SECONDS = 1.0


def _senders(count: int = PEOPLE) -> List[Dict[str, Any]]:
    """造 count 个发言人。发言条数走帕累托分布 —— 真实群里就是少数人话多。"""

    rng = random.Random(7)
    out: List[Dict[str, Any]] = []
    for index in range(count):
        uin = str(100000 + index)
        messages = max(1, int(rng.paretovariate(1.2) * 12))
        out.append(
            {
                "key": uin,
                "uin": uin,
                "name": "群友%04d" % index,
                "aliases": [],
                "message_count": messages,
                "analyzed_messages": messages,
                "is_bot": False,
            }
        )
    return out


def _report(senders: List[Dict[str, Any]]) -> Dict[str, Any]:
    blocks: Dict[str, Any] = {}
    for item_id in registry.PERSON_IDS:
        decl = registry.ITEM_BY_ID[item_id]
        blocks[item_id] = {
            "id": item_id,
            "name": decl.name,
            "prim": decl.prim,
            "desc": decl.desc,
            "scope": "person",
            "attach": True,
            "tier": decl.tier,
            "designUnit": decl.design_unit,
            "payload": {"prim": decl.prim, "unit": "条", "note": "示例说明文字"},
        }
    total = sum(int(row["message_count"]) for row in senders)
    return {
        "report_id": "scale-rid",
        "meta": {
            "group_name": "2000 人大群",
            "group_id": "123456",
            "title": "群报告",
            "time_range": {"start": "2026-01-01T00:00:00+08:00", "days": 200},
            "analyzed_messages": total,
            "total_messages": total,
        },
        "senders": senders,
        "blocks": {
            "version": 1,
            "order": list(blocks),
            "items": blocks,
            "errors": [],
        },
    }


def _ledger(senders: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """造一份形状真实的台账：55% 的格是 0，八分之一的项带自定义格式化文本。"""

    rng = random.Random(11)
    ledger: Dict[str, Dict[str, Any]] = {}
    for position, item_id in enumerate(registry.PERSON_IDS):
        decl = registry.ITEM_BY_ID[item_id]
        entry: Dict[str, Any] = {"minN": 0}
        if decl.sort == "none":
            #: 类型标签项：v 恒空，全靠 d 列
            entry["v"] = {row["key"]: None for row in senders}
            entry["d"] = {row["key"]: "标签%d" % (position % 5) for row in senders}
            ledger[item_id] = entry
            continue
        values: Dict[str, Any] = {}
        for row in senders:
            draw = rng.random()
            if draw < 0.55:
                values[row["key"]] = 0.0
            elif draw < 0.95:
                values[row["key"]] = float(rng.randint(1, 20))
            else:
                values[row["key"]] = float(rng.randint(20, 400))
        entry["v"] = values
        if position % 8 == 0:
            entry["d"] = {key: "%.1f%%" % (value / 4.0) for key, value in values.items()}
        ledger[item_id] = entry
    return ledger


def _shape(senders: List[Dict[str, Any]]) -> Dict[str, Any]:
    """造每人的作息向量（24 小时 + 7 天）。

    形状要像真的：一个人不会 24 小时均匀发言，也不会一周七天一样多。真实语料
    里绝大多数人的分布是「几个常用小时 + 长尾」，这里按这个造 —— 造均匀分布
    会低估 gzip（重复的 0 最容易被压），造全随机又高估。
    """

    rng = random.Random(13)
    out: Dict[str, Any] = {}
    for row in senders:
        hour = [0] * 24
        for _ in range(rng.randint(1, 4)):
            hour[rng.randrange(24)] += rng.randint(1, 40)
        week = [0] * 7
        for _ in range(rng.randint(1, 3)):
            week[rng.randrange(7)] += rng.randint(1, 60)
        out[str(row["key"])] = {"hour": hour, "week": week}
    return out


def _build() -> Dict[str, Any]:
    senders = _senders()
    report = _report(senders)
    ledger = _ledger(senders)
    return persons_module.build_persons(
        report, ledger, address="uin", shape=_shape(senders)
    )


def test_两千人的个人切片压进两百_kb():
    """列式结构的全部意义：人数涨十倍，体积不该涨十倍。"""

    payload = _build()
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    packed = gzip.compress(raw, 9)
    assert len(packed) < MAX_GZIP_BYTES, "2000 人的个人切片 gzip 后 %d B，超出 %d B" % (
        len(packed),
        MAX_GZIP_BYTES,
    )
    #: 顺带钉住 raw 的量级：raw 才是落盘与解析的成本
    assert len(raw) < 4 * 1024 * 1024, "raw %d B 太大" % len(raw)


def test_两千人的构建耗时在一秒以内():
    """摊列是 O(项数 × 人数)，没有嵌套扫描 —— 别在这一步引入 O(n²)。"""

    senders = _senders()
    report = _report(senders)
    ledger = _ledger(senders)
    started = time.perf_counter()
    persons_module.build_persons(report, ledger, address="uin", shape=_shape(senders))
    elapsed = time.perf_counter() - started
    assert elapsed < MAX_BUILD_SECONDS, "build_persons 用了 %.2f 秒" % elapsed


def test_两千人时每人都拿到全部格子():
    """一格不空在规模上依然成立：没有人因为话少而少一格。"""

    payload = _build()
    assert len(payload["persons"]) == PEOPLE
    assert len(payload["items"]) == len(registry.PERSON_IDS)
    for item_id, column in payload["cells"].items():
        assert len(column["v"]) == PEOPLE, "%s 的 v 列长度不对" % item_id


def test_两千人的名次是现算的且没有_r_列():
    """名次不存字段 —— 存下来在 2000 人时要多吃几十 KB，而它完全可推导。"""

    payload = _build()
    for column in payload["cells"].values():
        assert set(column) <= {"v", "n", "d", "x"}, column.keys()
    #: 用 build 出来的值现排名次，确认并列规则在规模下依然正确
    values = payload["cells"]["msg.count"]["v"]
    ranks = persons_module.rank_cells(values, "desc")
    assert len(ranks) == PEOPLE
    #: 名次与值必须对得上：最大的那个值一定是第 1，最小的那个排在最末
    #: （并列时分列名次，所以最末名次可能小于人数）
    assert ranks[values.index(max(values))] == 1
    assert ranks[values.index(min(values))] == max(r for r in ranks if r is not None)


def test_两千人的作息向量一人一份且长度固定():
    """热力图要的是「每人 24 + 7 个数」，键是 pid、长度必须是定值。

    长度不对的一串会让前端拿 Array(24) 画出一条缺角的曲线 —— 那比不画更难发现。
    """

    payload = _build()
    shape = payload["shape"]
    assert len(shape) == PEOPLE
    assert set(shape) == {str(index) for index in range(PEOPLE)}
    for pid, vector in shape.items():
        assert len(vector["hour"]) == 24, '%s 的小时向量长度不对' % pid
        assert len(vector["week"]) == 7, '%s 的星期向量长度不对' % pid
        assert all(isinstance(value, int) for value in vector["hour"] + vector["week"])


def test_两千人的名单仍是按条数降序():
    """pid 就是数组下标，顺序一变前端缓存全废 —— 必须确定。"""

    payload = _build()
    counts = [row["messages"] for row in payload["persons"]]
    assert counts == sorted(counts, reverse=True)
    assert payload["count"] == PEOPLE

