# -*- coding: utf-8 -*-
"""秒 / 毫秒刻度：五个分析项曾把「秒」常量直接跟毫秒时间戳比。

ctx.ts 存的是**毫秒**。有五个分析项的窗口常量写的是秒（1800 / 60 / 30 / 12*3600），
却忘了乘 1000，于是实际判据缩小了 1000 倍：

* rec.imageBurst  「60 秒内连发 5 张」实际变成「60 毫秒内」—— 永远不成立；
* rel.ignored     「被 @ 后 30 分钟没说话」实际变成 30 毫秒 —— 几乎人人都算被无视；
* rel.intimate    「相邻 ≤30 秒」实际变成 ≤30 毫秒 —— 只能靠同一毫秒并发才凑得出；
* life.silence    「间隔 ≥12 小时」实际变成 ≥12 毫秒 —— 段数暴增；
* cross.deadAirBond 「冷场 30 分钟」实际变成 30 毫秒 —— 冷场率接近 100%。

这五个错误都不会抛异常、不会算错数，只会让输出看起来「就是这个样子」，所以既有的
测试全绿、真实报告里那几项长期为空或被严重夸大。下面的用例按**真实刻度**造数据：
修好的实现能算出来，退回旧实现的判据算不出来。

全部合成数据，不读 exports/ 下的真实导出。
"""

from __future__ import annotations

from typing import Any, Dict, List

from app.core.insights import base as insights_base
from tests._helpers import at_element, build, image_element, msg, text_element, user

MINUTE_MS = 60_000
SECOND_MS = 1000

ALICE = user("1001", "阿离")
BOB = user("1002", "老白")
CAROL = user("1003", "三七")
DAVE = user("1004", "四斤")


def _run(messages: List[Dict[str, Any]], ids: List[str]):
    kept, identity = build(messages)
    return insights_base.build_insights(kept, identity, only=ids)


def _payload(result, item_id: str):
    block = result.blocks.get(item_id)
    return None if block is None else block["payload"]


def _images(count: int, sender: Dict[str, Any], start_ts: int, step_ms: int, prefix: str = "a") -> List[Dict[str, Any]]:
    """同一个人隔 step_ms 连发 count 张图。"""

    rows: List[Dict[str, Any]] = []
    for index in range(count):
        md5 = ("%s%d" % (prefix, index)) * 32
        rows.append(
            msg(
                msg_id="%s-%03d" % (prefix, index),
                seq=index + 1,
                ts=start_ts + index * step_ms,
                sender=sender,
                elements=[image_element()],
            )
        )
    return rows


# --------------------------------------------------------------- rec.imageBurst


def test_六十秒内连发五张图算一次连发() -> None:
    """五张图都落在 60 秒窗口内 —— 按真实刻度必须算一次。"""

    start = 1_793_080_800_000
    messages = _images(5, ALICE, start, 10 * SECOND_MS)  # 0 / 10 / 20 / 30 / 40 秒
    payload = _payload(_run(messages, ["rec.imageBurst"]), "rec.imageBurst")
    assert payload is not None, "60 秒内连发 5 张没有产出 —— 窗口多半按毫秒算了"
    assert payload["rows"][0]["value"] >= 1


def test_间隔超过六十秒的图不算连发() -> None:
    """一张一张慢慢发（每张隔 61 秒）不该算连发。"""

    start = 1_793_080_800_000
    messages = _images(5, ALICE, start, 61 * SECOND_MS)
    assert _payload(_run(messages, ["rec.imageBurst"]), "rec.imageBurst") is None


# --------------------------------------------------------------- rel.ignored


def test_被艾特后半小时才说话算被无视() -> None:
    """被人 @ 了，隔 40 分钟才露面 —— 一次被无视。"""

    base_ts = 1_793_080_800_000
    messages: List[Dict[str, Any]] = []
    #: 每个人都要凑够 sample_min（默认下限 5）条，否则 rel.ignored 直接把分母筛掉。
    for round_index in range(6):
        ts = base_ts + round_index * 3 * 60 * MINUTE_MS
        messages.append(
            msg(
                msg_id="ask-%d" % round_index,
                seq=round_index * 3 + 1,
                ts=ts,
                sender=ALICE,
                elements=[text_element("@三七 在吗"), at_element("1003", "三七")],
            )
        )
        messages.append(
            msg(
                msg_id="ans-%d" % round_index,
                seq=round_index * 3 + 2,
                ts=ts + 40 * MINUTE_MS,  # 40 分钟 > 30 分钟，该算被无视
                sender=CAROL,
                elements=[text_element("刚看到")],
            )
        )
        messages.append(
            msg(
                msg_id="pad-%d" % round_index,
                seq=round_index * 3 + 3,
                ts=ts + 41 * MINUTE_MS,
                sender=BOB,
                elements=[text_element("路过")],
            )
        )
    payload = _payload(_run(messages, ["rel.ignored"]), "rel.ignored")
    assert payload is not None
    rows = {row["name"]: row["value"] for row in payload["rows"]}
    assert "三七" in rows
    assert rows["三七"] == 1.0, "40 分钟才回应当算 100%% 被无视，实际 %r" % (rows["三七"],)


def test_被艾特后马上说话不算被无视() -> None:
    """隔 10 分钟就接话 —— 不算被无视。"""

    base_ts = 1_793_080_800_000
    messages: List[Dict[str, Any]] = []
    for round_index in range(6):
        ts = base_ts + round_index * 3 * 60 * MINUTE_MS
        messages.append(
            msg(
                msg_id="ask-%d" % round_index,
                seq=round_index * 3 + 1,
                ts=ts,
                sender=ALICE,
                elements=[text_element("@三七 在吗"), at_element("1003", "三七")],
            )
        )
        messages.append(
            msg(
                msg_id="ans-%d" % round_index,
                seq=round_index * 3 + 2,
                ts=ts + 10 * MINUTE_MS,  # 10 分钟 < 30 分钟，不算
                sender=CAROL,
                elements=[text_element("在")],
            )
        )
        messages.append(
            msg(
                msg_id="pad-%d" % round_index,
                seq=round_index * 3 + 3,
                ts=ts + 11 * MINUTE_MS,
                sender=BOB,
                elements=[text_element("哦")],
            )
        )
    payload = _payload(_run(messages, ["rel.ignored"]), "rel.ignored")
    assert payload is not None
    rows = {row["name"]: row["value"] for row in payload["rows"]}
    assert rows.get("三七", 0.0) == 0.0


# --------------------------------------------------------------- rel.intimate


def test_隔三十秒之内交替发言算亲密() -> None:
    """两人一来一回，每条隔 20 秒 —— 每次相邻都算亲密。"""

    base_ts = 1_793_080_800_000
    messages: List[Dict[str, Any]] = []
    for index in range(6):
        who = ALICE if index % 2 == 0 else BOB
        messages.append(
            msg(
                msg_id="m-%d" % index,
                seq=index + 1,
                ts=base_ts + index * 20 * SECOND_MS,
                sender=who,
                elements=[text_element("第 %d 句" % index)],
            )
        )
    payload = _payload(_run(messages, ["rel.intimate"]), "rel.intimate")
    assert payload is not None, "20 秒间隔的交替发言没有产出 —— 阈值多半按毫秒比了"
    assert payload["pairs"], "亲密配对是空的"
    assert payload["pairs"][0]["value"] >= 4


def test_隔一分钟才接话不算亲密() -> None:
    """每条隔 60 秒 > 30 秒 —— 不算。"""

    base_ts = 1_793_080_800_000
    messages = [
        msg(
            msg_id="m-%d" % index,
            seq=index + 1,
            ts=base_ts + index * 60 * SECOND_MS,
            sender=ALICE if index % 2 == 0 else BOB,
            elements=[text_element("第 %d 句" % index)],
        )
        for index in range(6)
    ]
    assert _payload(_run(messages, ["rel.intimate"]), "rel.intimate") is None


# --------------------------------------------------------------- life.silence


def test_隔两天没人说话算一次沉默() -> None:
    """群安静了两天再开口 —— 一段沉默。"""

    base_ts = 1_793_080_800_000
    day = 24 * 3600 * SECOND_MS
    messages = [
        msg(msg_id="before", seq=1, ts=base_ts, sender=ALICE, elements=[text_element("有人吗")]),
        msg(msg_id="after", seq=2, ts=base_ts + 2 * day, sender=BOB, elements=[text_element("来了")]),
    ]
    payload = _payload(_run(messages, ["life.silence"]), "life.silence")
    assert payload is not None
    #: 48 小时 = 2 天，record 的原始值是小时数。
    assert payload["value"] == 48.0, "两天应当是 48 小时，实际 %r" % (payload["value"],)


def test_隔十分钟就有人说话不算沉默() -> None:
    """十分钟的间隔远小于 12 小时 —— 不该出现沉默段。"""

    base_ts = 1_793_080_800_000
    messages = [
        msg(msg_id="a", seq=1, ts=base_ts, sender=ALICE, elements=[text_element("嗯")]),
        msg(msg_id="b", seq=2, ts=base_ts + 10 * MINUTE_MS, sender=BOB, elements=[text_element("嗯嗯")]),
    ]
    assert _payload(_run(messages, ["life.silence"]), "life.silence") is None


# --------------------------------------------------------------- cross.deadAirBond


def test_冷场按半小时算而不是三十毫秒() -> None:
    """连着几段半小时没人接话，冷场率高的人应当被分进「爱冷场」那一侧。"""

    base_ts = 1_793_080_800_000
    messages: List[Dict[str, Any]] = []
    seq = 0
    #: 老白和三七说话之后都隔 40 分钟才有人接（40 > 30，算冷场）。
    for round_index in range(6):
        ts = base_ts + round_index * 3 * 3600 * SECOND_MS
        for position, (who, gap_minutes) in enumerate(
            ((BOB, 40), (CAROL, 40), (ALICE, 1), (DAVE, 1))
        ):
            seq += 1
            messages.append(
                msg(
                    msg_id="m-%d-%d" % (round_index, position),
                    seq=seq,
                    ts=ts + position * 60 * MINUTE_MS,
                    sender=who,
                    elements=[text_element("说话")],
                )
            )
            ts = ts + gap_minutes * MINUTE_MS
    payload = _payload(_run(messages, ["cross.deadAirBond"]), "cross.deadAirBond")
    assert payload is not None
    left = payload["left"]
    right = payload["right"]
    assert left["value"] + right["value"] > 0
    high = max(left["value"], right["value"])
    low = min(left["value"], right["value"])
    assert high > low, "冷场率没有区分度：%r vs %r" % (left["value"], right["value"])


# --------------------------------------------------------------- 统一守则


def test_没有任何一项把秒当毫秒比() -> None:
    """静态扫一遍：ctx.ts 参与的比较里，秒级常量必须乘 1000。

    这一条挡的是「同类错误再写一次」。规则很窄，只认下面这种形状：
    表达式里出现带 SECONDS 的常量名、但同一行没有 1000 或 _MS。
    """

    import re
    from pathlib import Path

    root = Path(insights_base.__file__).resolve().parent
    offenders: List[str] = []
    pattern = re.compile(r"ctx\.ts\[[^\]]*\]")
    for path in sorted(root.glob("*.py")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            stripped = line.strip()
            if stripped.startswith("#") or not pattern.search(line):
                continue
            if "SECONDS" not in line:
                continue
            if "1000" in line or "_MS" in line:
                continue
            if "/" in line:
                continue
            offenders.append("%s:%d %s" % (path.name, number, stripped))
    assert not offenders, "这些地方秒级常量没换算成毫秒：\n" + "\n".join(offenders)


def test_没有把毫秒差按秒的单位相除() -> None:
    """静态扫一遍：毫秒差除以 3600 / 60 / 86400 会放大 1000 倍。

    这一条抓的是反方向的同一个错：毫秒差除 3600 得到的是「千小时」。
    正确写法是除 3_600_000 / 60_000 / 86_400_000。
    """

    import re
    from pathlib import Path

    root = Path(insights_base.__file__).resolve().parent
    offenders: List[str] = []
    #: 右边是秒级除数、左边是 ctx.ts 的差值。
    pattern = re.compile(r"ctx\.ts\[[^\]]*\]\s*-\s*[^/]+/\s*(3600|60|86_400)\.0?\b")
    for path in sorted(root.glob("*.py")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if line.strip().startswith("#"):
                continue
            if pattern.search(line):
                offenders.append("%s:%d %s" % (path.name, number, line.strip()))
    assert not offenders, "这些地方毫秒差按秒的单位相除：\n" + "\n".join(offenders)
