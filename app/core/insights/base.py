# -*- coding: utf-8 -*-
"""分析项（insight）基础设施：12 原语、上下文、注册表。

术语（docs/UX-UPGRADE-PLAN.md §1.12）：

* 对用户叫「分析项」，代码叫 insight，模块在 ``app/core/insights/``。
* 报告里的容器键仍叫 ``blocks``（结构名不改，改了要动模板契约）。
* 每个分析项 = 一张声明式卡片，六个必填字段：id / prim / scope / attach /
  layer / cost；另有两个优先级字段 tier / order。

12 原语：rank / pairs / dist / person / stat / record / series / compare /
meta / graph / cloud / calendar。**原语既决定怎么算，也决定怎么画**；
模板只认原语、不认 id。

一条铁律：**一个分析项失败绝不能拖垮整份报告**。``build_insights`` 逐项
try/except，坏项记进 ``errors`` 并跳过，其余照常产出。
"""

from __future__ import annotations

import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from ...ingest.models import NormalizedMessage, SHANGHAI_OFFSET_SECONDS
from . import registry, units

#: 12 原语。顺序只用于文档与校验，不决定产出顺序。
PRIMITIVES: Tuple[str, ...] = (
    "rank",
    "pairs",
    "dist",
    "person",
    "stat",
    "record",
    "series",
    "compare",
    "meta",
    "graph",
    "cloud",
    "calendar",
)

#: 合法的层（与 app/core/params.py 的 LAYERS 对齐）。
LAYERS: Tuple[str, ...] = (
    "l1",
    "mining",
    "finalize",
    "stats",
    "emoji",
    "memes1",
    "memes2",
    "chains",
    "wordpairs",
    "avatars",
    "render",
)

#: 档位（必 / 荐 / 选 / 降）。
TIERS: Tuple[str, ...] = ("一档", "二档", "三档")


@dataclass(frozen=True, slots=True)
class InsightSpec:
    """一个分析项的声明（六必填 + 两优先级）。"""

    id: str
    name: str
    prim: str
    desc: str
    scope: str = "group"
    attach: bool = False
    layer: str = "stats"
    tier: str = "二档"
    order: int = 0
    cost: str = "<10ms"
    design_unit: str = ""
    #: 这一项读了哪些**可能变**的数据源（ctx 字段名）。重跑时只有来源被重算过的项
    #: 才真跑，其余从上一轮的块原样搬过来 —— 见 build_insights 的 changed / reuse。
    sources: Tuple[str, ...] = ()

    def as_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "prim": self.prim,
            "desc": self.desc,
            "scope": self.scope,
            "attach": self.attach,
            "layer": self.layer,
            "tier": self.tier,
            "order": self.order,
            "cost": self.cost,
            "designUnit": self.design_unit,
            #: 只给测试与自检用：界面上不需要知道某项读了哪些数据源。
            "sources": list(self.sources),
        }


#: id -> (spec, 计算函数)。注册表在 import 期填满。
REGISTRY: Dict[str, Tuple[InsightSpec, Callable[["InsightContext"], Optional[Dict[str, Any]]]]] = {}


def register_item(
    insight_id: str,
    *,
    scope: Optional[str] = None,
    attach: Optional[bool] = None,
    layer: str = "stats",
) -> Callable[[Callable[["InsightContext"], Optional[Dict[str, Any]]]], Callable[["InsightContext"], Optional[Dict[str, Any]]]]:
    """把一个计算函数登记成分析项。

    名称 / 原语 / 一句话 / 档位 / 序号 / 成本 / 设计单元都从 :mod:`registry` 的 ITEMS 取，
    不在算法文件里重复写一遍 —— 两处写就会漂。清单里没有的 id、重复的 id、
    原语或层不认识，一律在这里抛 ``ValueError``：命名空间冲突必须在 import
    期炸出来，而不是等出报告时静默少一项。

    `scope` / `attach` 不传就取声明表里的值（`ItemDecl.scope` / `ItemDecl.attach`）——
    个人页按 scope 判断「这一项有没有每人一条」，两处各写一份必然漂。
    """

    decl = registry.ITEM_BY_ID.get(insight_id)
    if decl is None:
        raise ValueError("分析项 %r 不在清单里（见 app/core/insights/registry.py）" % insight_id)
    if insight_id in REGISTRY:
        raise ValueError("分析项 id 重复：%s" % insight_id)
    name, prim, desc, tier, order, cost = decl.name, decl.prim, decl.desc, decl.tier, decl.order, decl.cost
    if prim not in PRIMITIVES:
        raise ValueError("未知原语 %r，只认 %s" % (prim, "/".join(PRIMITIVES)))
    if layer not in LAYERS:
        raise ValueError("未知层 %r，只认 %s" % (layer, "/".join(LAYERS)))
    if scope is None:
        scope = decl.scope
    if attach is None:
        attach = decl.attach
    if scope not in ("group", "person", "both"):
        raise ValueError("未知 scope %r，只认 group/person/both" % scope)
    #: 设计单元与条目在同一行声明（不是从 prim 推的：同一个 rank 有 7 种形态）。
    #: 表里没有这一项就当场炸 —— 新增分析项必须同时登记「它属于哪个设计单元」。
    design_unit = decl.design_unit
    if design_unit not in units.UNIT_BY_ID:
        raise ValueError("未知设计单元 %r" % design_unit)

    spec = InsightSpec(
        id=insight_id,
        name=name,
        prim=prim,
        desc=desc,
        scope=scope,
        attach=attach,
        layer=layer,
        tier=tier,
        order=order,
        cost=cost,
        design_unit=design_unit,
        sources=decl.sources,
    )

    def wrap(fn):
        REGISTRY[insight_id] = (spec, fn)
        return fn

    return wrap


def spec_of(insight_id: str) -> InsightSpec:
    return REGISTRY[insight_id][0]


def all_specs() -> List[InsightSpec]:
    """按 order 升序返回全部声明（order 相同按 id）。"""

    return [item[0] for item in sorted(REGISTRY.values(), key=lambda kv: (kv[0].order, kv[0].id))]


# ---------------------------------------------------------------- 数值格式


def fmt_num(value: Any, unit: str = "", digits: int = 1) -> str:
    """数字 -> 展示串。整数不带小数点，小数留 ``digits`` 位。"""

    if value is None:
        return "-"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, int):
        return "%s%s" % (format(value, ","), unit)
    if isinstance(value, float):
        if value == int(value) and abs(value) < 1e15:
            return "%s%s" % (format(int(value), ","), unit)
        return "%.*f%s" % (digits, value, unit)
    return "%s%s" % (value, unit)


def human_bytes(value: float) -> str:
    """字节 -> 人读文本（MB / KB / B）。与 app/core/extra.py 的 _size_text 同口径。"""

    if value >= 1024.0 * 1024.0:
        return "%.1f MB" % (value / (1024.0 * 1024.0))
    if value >= 1024.0:
        return "%.1f KB" % (value / 1024.0)
    return "%d B" % int(value)

def pct(value: float, digits: int = 1) -> str:
    """0.123 -> "12.3%"。"""

    return "%.*f%%" % (digits, value * 100.0)


def ratio(num: float, den: float) -> float:
    return float(num) / float(den) if den else 0.0


def median(values: Sequence[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return float(ordered[mid])
    return (float(ordered[mid - 1]) + float(ordered[mid])) / 2.0


def quantile(values: Sequence[float], q: float) -> float:
    """线性插值分位数（q 取 0..1）。空序列返回 0。"""

    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    pos = max(0.0, min(1.0, q)) * (len(ordered) - 1)
    low = int(pos)
    high = min(low + 1, len(ordered) - 1)
    frac = pos - low
    return float(ordered[low]) * (1.0 - frac) + float(ordered[high]) * frac


def entropy(counts: Iterable[float]) -> float:
    """香农熵（bit）。空 / 全零返回 0。"""

    import math

    total = float(sum(counts))
    if total <= 0:
        return 0.0
    acc = 0.0
    for value in counts:
        if value <= 0:
            continue
        p = value / total
        acc -= p * math.log2(p)
    return acc


def js_divergence(left: Sequence[float], right: Sequence[float]) -> float:
    """两个分布（等长、各自归一化后）的 JS 散度，底 2。"""

    import math

    ls = float(sum(left))
    rs = float(sum(right))
    if ls <= 0 or rs <= 0:
        return 0.0
    acc = 0.0
    for a, b in zip(left, right):
        p = a / ls
        q = b / rs
        m = (p + q) / 2.0
        if p > 0:
            acc += 0.5 * p * math.log2(p / m)
        if q > 0:
            acc += 0.5 * q * math.log2(q / m)
    return acc


def cosine(left: Sequence[float], right: Sequence[float]) -> float:
    import math

    dot = sum(a * b for a, b in zip(left, right))
    la = math.sqrt(sum(a * a for a in left))
    lb = math.sqrt(sum(b * b for b in right))
    if la <= 0 or lb <= 0:
        return 0.0
    return dot / (la * lb)


def gini(values: Sequence[float]) -> float:
    """基尼系数：2·Σ(i+1)·x / (n·S) − (n+1)/n（升序）。"""

    ordered = sorted(float(v) for v in values if v > 0)
    n = len(ordered)
    total = sum(ordered)
    if n == 0 or total <= 0:
        return 0.0
    acc = 0.0
    for index, value in enumerate(ordered):
        acc += (index + 1) * value
    return 2.0 * acc / (n * total) - (n + 1.0) / n


def local_day(timestamp_ms: int) -> int:
    """毫秒 -> 东八区日序号（自 1970-01-01）。"""

    return (timestamp_ms + SHANGHAI_OFFSET_SECONDS * 1000) // 86_400_000

def day_start_ms(day: int) -> int:
    """东八区日序号 -> 那天 00:00 的毫秒时间戳。

    直接把 ``day * 86_400_000`` 当毫秒用是错的：日序号本身已经含了东八区偏移，
    再乘回去会落在当天 08:00，卡片上就会显示一个谁都没发过消息的时刻。
    """

    return day * 86_400_000 - SHANGHAI_OFFSET_SECONDS * 1000


def day_label(day: int) -> str:
    """日序号 -> "MM-DD"（不构造 datetime）。"""

    month = _month_of_day(day)
    return "%02d-%02d" % (month, day - _day_of_month_start(day) + 1)


def date_label(day: int) -> str:
    """日序号 -> "YYYY-MM-DD"。"""

    z = day + 719_468
    era = (z if z >= 0 else z - 146_096) // 146_097
    doe = z - era * 146_097
    yoe = (doe - doe // 1460 + doe // 36_524 - doe // 146_096) // 365
    year = yoe + era * 400
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    day_of_month = doy - (153 * mp + 2) // 5 + 1
    month = mp + 3 if mp < 10 else mp - 9
    if month <= 2:
        year += 1
    return "%04d-%02d-%02d" % (year, month, day_of_month)


def _month_of_day(day: int) -> int:
    z = day + 719_468
    era = (z if z >= 0 else z - 146_096) // 146_097
    doe = z - era * 146_097
    yoe = (doe - doe // 1460 + doe // 36_524 - doe // 146_096) // 365
    y = yoe + era * 400
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    return mp + 3 if mp < 10 else mp - 9


def _day_of_month_start(day: int) -> int:
    """该日所在月的 1 号对应日序号。"""

    return day - (_day_of_month(day) - 1)


def _day_of_month(day: int) -> int:
    z = day + 719_468
    era = (z if z >= 0 else z - 146_096) // 146_097
    doe = z - era * 146_097
    yoe = (doe - doe // 1460 + doe // 36_524 - doe // 146_096) // 365
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    return doy - (153 * mp + 2) // 5 + 1


def hour_text(timestamp_ms: int) -> str:
    """毫秒 -> "MM-DD HH:MM"（东八区）。"""

    seconds = timestamp_ms // 1000 + SHANGHAI_OFFSET_SECONDS
    day = seconds // 86_400
    rest = seconds % 86_400
    return "%s %02d:%02d" % (day_label(day), rest // 3600, (rest % 3600) // 60)


def iso(timestamp_ms: int) -> str:
    """毫秒 -> "YYYY-MM-DD HH:MM:SS"。"""

    seconds = timestamp_ms // 1000 + SHANGHAI_OFFSET_SECONDS
    day = seconds // 86_400
    rest = seconds % 86_400
    return "%s %02d:%02d:%02d" % (date_label(day), rest // 3600, (rest % 3600) // 60, rest % 60)


def weekday_of(day: int) -> int:
    """日序号 -> 星期（0=周一，与 stats.py 的 (day+3)%7 一致）。"""

    return (day + 3) % 7


# ---------------------------------------------------------------- payload


def rank_payload(
    rows: Sequence[Mapping[str, Any]],
    *,
    unit: str = "条",
    note: str = "",
    total: Optional[int] = None,
) -> Dict[str, Any]:
    return {"prim": "rank", "rows": [dict(row) for row in rows], "unit": unit, "note": note, "total": total}


def stat_payload(
    value: Any,
    display: str,
    *,
    unit: str = "",
    note: str = "",
    detail: Optional[Sequence[Mapping[str, Any]]] = None,
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {"prim": "stat", "value": value, "display": display, "unit": unit, "note": note}
    if detail:
        payload["detail"] = [dict(row) for row in detail]
    return payload


def dist_payload(
    bins: Sequence[Mapping[str, Any]],
    *,
    unit: str = "条",
    note: str = "",
) -> Dict[str, Any]:
    return {"prim": "dist", "bins": [dict(item) for item in bins], "unit": unit, "note": note}


def series_payload(
    points: Sequence[Mapping[str, Any]],
    *,
    unit: str = "条",
    note: str = "",
    axis: str = "x",
) -> Dict[str, Any]:
    return {"prim": "series", "points": [dict(item) for item in points], "unit": unit, "note": note, "axis": axis}


def pairs_payload(
    pairs: Sequence[Mapping[str, Any]],
    *,
    unit: str = "次",
    note: str = "",
) -> Dict[str, Any]:
    return {"prim": "pairs", "pairs": [dict(item) for item in pairs], "unit": unit, "note": note}


def record_payload(
    value: Any,
    display: str,
    *,
    who: str = "",
    ts: int = 0,
    text: str = "",
    filename: str = "",
    unit: str = "",
    note: str = "",
) -> Dict[str, Any]:
    #: filename 单独占一个键（不塞进 text / display）：隐私裁剪按**键名**找它，
    #: 混在自由文本里就找不到了。text 留给「一条消息的内容」这类真正需要原文的项。
    return {
        "prim": "record",
        "value": value,
        "display": display,
        "who": who,
        "ts": ts,
        "time": hour_text(ts) if ts else "",
        "text": text,
        "filename": filename,
        "unit": unit,
        "note": note,
    }


def compare_payload(
    left: Mapping[str, Any],
    right: Mapping[str, Any],
    *,
    unit: str = "条",
    note: str = "",
    delta: str = "",
) -> Dict[str, Any]:
    return {
        "prim": "compare",
        "left": dict(left),
        "right": dict(right),
        "unit": unit,
        "note": note,
        "delta": delta,
    }


def meta_payload(
    checks: Sequence[Mapping[str, Any]],
    *,
    note: str = "",
) -> Dict[str, Any]:
    return {"prim": "meta", "checks": [dict(item) for item in checks], "note": note}


def person_payload(
    rows: Sequence[Mapping[str, Any]],
    *,
    note: str = "",
) -> Dict[str, Any]:
    return {"prim": "person", "rows": [dict(row) for row in rows], "note": note}


def graph_payload(
    nodes: Sequence[Mapping[str, Any]],
    edges: Sequence[Mapping[str, Any]],
    *,
    note: str = "",
) -> Dict[str, Any]:
    return {
        "prim": "graph",
        "nodes": [dict(item) for item in nodes],
        "edges": [dict(item) for item in edges],
        "note": note,
    }


def cloud_payload(
    words: Sequence[Mapping[str, Any]],
    *,
    note: str = "",
) -> Dict[str, Any]:
    return {"prim": "cloud", "words": [dict(item) for item in words], "note": note}


def calendar_payload(
    cells: Sequence[Mapping[str, Any]],
    *,
    unit: str = "条",
    note: str = "",
) -> Dict[str, Any]:
    return {"prim": "calendar", "cells": [dict(item) for item in cells], "unit": unit, "note": note}


# ---------------------------------------------------------------- 行构造


def person_row(ctx: "InsightContext", key: str, value: Any, display: str, **extra: Any) -> Dict[str, Any]:
    """一个「人物 + 数值」的行（rank / pairs 都用它）。"""

    sender = ctx.identity.get(key)
    row = {
        "key": key,
        "name": ctx.name_of(key),
        "uin": sender.uin if sender else "",
        "value": value,
        "display": display,
    }
    if extra:
        row.update(extra)
    return row


def rank_rows(
    ctx: "InsightContext",
    scored: Mapping[str, Any],
    *,
    unit: str = "条",
    top: int = 20,
    fmt: Optional[Callable[[Any], str]] = None,
    min_value: float = 0.0,
    min_n: int = 0,
    n_of: Optional[Callable[[str], int]] = None,
    **extra: Any,
) -> List[Dict[str, Any]]:
    """把 ``{key: 数值}`` 变成带名次的行。同分按 ``identity.sort_key``。

    ``min_n`` 是这一项的**可判定门槛**（样本量）。不传就是 0 —— 缺席者按 0 计。
    传了就交给台账：n 不到门槛的人个人页显示「数据不足」，而不是给一个假值。
    """

    items = [(key, value) for key, value in scored.items() if value is not None and value > min_value]
    items.sort(key=lambda kv: (-float(kv[1]), ctx.identity.sort_key(kv[0])))
    rows: List[Dict[str, Any]] = []
    for index, (key, value) in enumerate(items[:top]):
        display = fmt(value) if fmt else fmt_num(value, unit)
        rows.append(person_row(ctx, key, value, display, rank=index + 1, **extra))
    #: 顺手把整张表交给台账 —— 榜单只留前 top 名，个人页要每一个人，
    #: 而 scored 本来就是全量（除非调用方自己先筛过）。current_item 不是
    #: 个人向的项时 offer 是空操作，所以不用在这里判断 scope。
    #: 先交的为准：门槛项若已自己 offer 过一份更准的（带 n 列），这里不再覆盖。
    if ctx.current_item and not ctx.ledger_has(ctx.current_item):
        ctx.offer(scored, unit=unit, fmt=fmt, min_n=min_n, n_of=n_of)
    return rows


def keyed_rows(
    ctx: "InsightContext",
    scored: Mapping[str, Any],
    *,
    unit: str = "次",
    top: int = 20,
    fmt: Optional[Callable[[Any], str]] = None,
    min_value: float = 0.0,
    label_of: Optional[Callable[[str], str]] = None,
    **extra: Any,
) -> List[Dict[str, Any]]:
    """非人物的键（文本 / 域名 / 文件名 / 词）排行。"""

    items = [(key, value) for key, value in scored.items() if value is not None and value > min_value]
    items.sort(key=lambda kv: (-float(kv[1]), str(kv[0])))
    rows: List[Dict[str, Any]] = []
    for index, (key, value) in enumerate(items[:top]):
        label = label_of(key) if label_of else str(key)
        display = fmt(value) if fmt else fmt_num(value, unit)
        row = {"key": str(key), "label": label, "value": value, "display": display, "rank": index + 1}
        row.update(extra)
        rows.append(row)
    return rows


# ---------------------------------------------------------------- 上下文


@dataclass(slots=True)
class _Bucket:
    """一个人的聚合（一次扫描填满，所有分析项共用）。"""

    count: int = 0
    chars: int = 0
    text_msgs: int = 0
    images: int = 0
    stickers: int = 0
    faces: int = 0
    market_faces: int = 0
    links: int = 0
    nights: int = 0
    mornings: int = 0
    weekends: int = 0
    replies_sent: int = 0
    replied: int = 0
    at_sent: int = 0
    at_received: int = 0
    forwards: int = 0
    first_ts: int = 0
    last_ts: int = 0
    first_index: int = 0
    last_index: int = 0


class InsightContext:
    """一次分析的全部输入 + 共享聚合。

    设计原则：**聚合只算一遍**。207 个分析项如果各自扫一遍 7 万条消息，
    光 Python 层循环就要 20 秒以上；这里把「人人都有份」的聚合一次性算好，
    各分析项只做「按人取数 + 排序 + 格式化」。
    """

    __slots__ = (
        "messages",
        "all_messages",
        "known_words",
        "identity",
        "texts",
        "tokens",
        "word_freq",
        "emoji",
        "chains",
        "repeats",
        "extras",
        "start_ms",
        "end_ms",
        "keys",
        "ts",
        "hours",
        "days",
        "chars",
        "n",
        "total",
        "start_day",
        "end_day",
        "day_count",
        "day_totals",
        "day_people",
        "per",
        "day_by_key",
        "day_count_by_key",
        "hour_by_key",
        "weekday_by_key",
        "month_by_key",
        "week_hour",
        "by_key",
        "reply_edges",
        "at_edges",
        "replied",
        "at_received",
        "msg_by_id",
        "minute_counts",
        "second_people",
        "ms_counts",
        "pair_edges",
        "day_key_counts",
        "bot_keys",
        "bot_senders",
        "export",
        "filter_stats",
        "memes",
        "short_memes",
        "numerics",
        "word_pairs",
        "scoped",
        "hidden_keys",
        "current_item",
        "_ledger",
        "_floors",
        "_cache",
    )

    def __init__(
        self,
        messages: Sequence[NormalizedMessage],
        identity: Any,
        *,
        texts: Optional[Sequence[str]] = None,
        tokens: Optional[Sequence[Sequence[str]]] = None,
        word_freq: Optional[Mapping[str, int]] = None,
        emoji: Optional[Mapping[str, Any]] = None,
        chains: Any = None,
        repeats: Any = None,
        extras: Any = None,
        all_messages: Optional[Sequence[NormalizedMessage]] = None,
        known_words: Optional[Any] = None,
        start_ms: int = 0,
        end_ms: int = 0,
        bot_keys: Sequence[str] = (),
        bot_senders: Sequence[Any] = (),
        export: Any = None,
        filter_stats: Any = None,
        memes: Any = None,
        short_memes: Any = None,
        numerics: Any = None,
        word_pairs: Any = None,
        scoped: Optional[Sequence[NormalizedMessage]] = None,
        hidden_keys: Sequence[str] = (),
    ) -> None:
        self.messages = messages
        #: 全量消息（含 system）。互动动作 / 撤回 / 系统事件 / 序号缺口都在里面，
        #: 而 messages 是过滤后的 kept，那些一条都没有。
        self.all_messages = all_messages if all_messages is not None else messages
        #: 分词器词典（topic.proper 要用它判「词典里没有的词」）。
        self.known_words = known_words
        self.identity = identity
        self.texts = texts
        self.tokens = tokens
        self.word_freq = word_freq
        self.emoji = emoji
        self.chains = chains
        self.repeats = repeats
        self.extras = extras
        #: 被过滤规则判定为机器人的 key（`FilterStats.bots`）。机器人已被过滤出 kept，
        #: 所以「机器人 vs 人类」只能靠这份名单，`identity.senders[*].is_bot` 恒为 False。
        self.bot_keys = frozenset(bot_keys)
        #: 机器人的完整记录（`FilterStats.bots` 的 `BotCandidate`，带 `message_count`）。
        #: 它们不在 `ctx.per` 里，所以条数只能从这份名单读。
        self.bot_senders = tuple(bot_senders)
        #: 原始导出（chat_info / meta / statistics / 源文件大小）。群级元信息项要用
        #: 群名、群号、导出时间这些「消息以外」的事实。
        self.export = export
        #: 过滤统计（FilterStats）。群级元信息项要报「剔了多少、为什么剔」。
        self.filter_stats = filter_stats
        #: 梗三个来源。它们都是流水线里已经算过的对象，这里只读不重算。
        self.memes = memes
        self.short_memes = short_memes
        self.numerics = numerics
        #: 拼词建议（`mine_word_pairs` 的行）。word.pairs 直接用。
        self.word_pairs = word_pairs
        #: 时间窗内、但**尚未**按过滤规则裁过的全量消息（app/pipeline.py 的 scoped）。
        #: 撤回提示 / 互动动作 / 系统事件都是 system 消息，kept 里一条都没有，
        #: 但它们必须与正文吃同一个时间窗与剔除名单 —— 扫 all_messages 会让窗口外
        #: 的人照样上榜（旧「手滑榜」修过一次的 bug）。
        self.scoped = list(scoped) if scoped is not None else list(self.all_messages)
        #: 已被剔除的人（机器人 + exclude_uins），吃全量消息的项要按它过滤。
        self.hidden_keys = frozenset(str(k) for k in hidden_keys if k)
        #: 域内记忆：一次扫描能被同一域多项复用的中间结果（例如 pack 的
        #: 「每条表情包资源 + 发送人 + 时间」）。只在**一个 ctx 的生命周期**内有效，
        #: 用完即弃；键名带域名前缀避免撞车。不用 @lru_cache，因为 ctx 每轮都是新对象。
        #: 当前正在跑的分析项 id（``build_insights`` 每项开头写入）。
        #: ``offer`` 靠它知道这一批数该记到哪一项名下；空串 = 不在任何项里，
        #: 此时 offer 是空操作（非个人项的 rank_rows 也会调到它）。
        self.current_item: str = ""
        #: 台账：``{item_id: {"v": {key: value}, "n": {...}, "d": {...}, "x": {...}}}``。
        #: 值一律「按人全量」，榜单的 top 截断与 floor 筛人都不影响它 —— 这正是
        #: 个人页「一格不空」的数据来源。
        self._ledger: Dict[str, Dict[str, Any]] = {}
        self._floors: Dict[str, int] = {}
        self._cache: Dict[str, Any] = {}
        self.n = len(messages)

        key_of = identity.key_of
        keys: List[str] = [""] * self.n
        ts: List[int] = [0] * self.n
        hours: List[int] = [0] * self.n
        days: List[int] = [0] * self.n
        chars: List[int] = [0] * self.n
        per: Dict[str, _Bucket] = {}
        day_totals: Counter = Counter()
        day_people: Dict[int, set] = defaultdict(set)
        day_by_key: Dict[str, Counter] = defaultdict(Counter)
        #: 反向索引：`{天: {key: 当天条数}}`。`day_by_key` 是按人索引的，
        #: 按天聚合（life.concentration 这类）必须用这份，否则永远是空的。
        day_key_counts: Dict[int, Counter] = defaultdict(Counter)
        hour_by_key: Dict[str, List[int]] = {}
        #: 每人 7 维星期向量（0=周一）。与 hour_by_key 同一个循环里数出来，
        #: 「周三活跃 / 周末沉默」这类个人形状才有地方落。
        weekday_by_key: Dict[str, List[int]] = {}
        #: 每人 12 维月份向量（0=一月）。
        month_by_key: Dict[str, List[int]] = {}
        #: 每人 7×24 二维格子（星期 × 小时），个人活跃日历的数据源。
        week_hour: Dict[str, List[List[int]]] = {}
        #: 每人自己的消息下标（升序）。个人版投影一律按它扫「他自己的那几条」，
        #: 既不用为每个人重扫全表，也不会把别人的消息混进来。
        by_key: Dict[str, List[int]] = defaultdict(list)
        day_count_by_key: Dict[str, Counter] = defaultdict(Counter)

        for index, msg in enumerate(messages):
            key = key_of(msg.sender)
            keys[index] = key
            timestamp = msg.timestamp_ms
            ts[index] = timestamp
            hour = msg.hour
            hours[index] = hour
            day = local_day(timestamp)
            days[index] = day
            weekday = weekday_of(day)
            char_count = msg.char_count
            chars[index] = char_count
            day_totals[day] += 1
            if key:
                day_people[day].add(key)
                bucket = per.get(key)
                if bucket is None:
                    bucket = per[key] = _Bucket(first_ts=timestamp, first_index=index)
                    hour_by_key[key] = [0] * 24
                    weekday_by_key[key] = [0] * 7
                    month_by_key[key] = [0] * 12
                    week_hour[key] = [[0] * 24 for _ in range(7)]
                bucket.count += 1
                bucket.chars += char_count
                if char_count:
                    bucket.text_msgs += 1
                bucket.images += msg.image_count
                bucket.stickers += msg.sticker_count
                bucket.faces += msg.face_count
                bucket.market_faces += msg.market_face_count
                bucket.forwards += msg.forward_count
                if msg.has_link:
                    bucket.links += 1
                if hour < 6:
                    bucket.nights += 1
                elif hour < 9:
                    bucket.mornings += 1
                if weekday >= 5:
                    bucket.weekends += 1
                if msg.reply_to is not None:
                    bucket.replies_sent += 1
                bucket.at_sent += sum(1 for item in msg.mentions if item.at_type != 1)
                bucket.last_ts = timestamp
                bucket.last_index = index
                hour_by_key[key][hour] += 1
                weekday_by_key[key][weekday] += 1
                month_by_key[key][_month_of_day(day) - 1] += 1
                week_hour[key][weekday][hour] += 1
                day_by_key[key][day] += 1
                day_count_by_key[key][day] += 1
                day_key_counts[day][key] += 1
                by_key[key].append(index)

        self.keys = keys
        self.ts = ts
        self.hours = hours
        self.days = days
        self.chars = chars
        self.per = per
        self.day_totals = day_totals
        self.day_people = day_people
        self.day_by_key = day_by_key
        self.day_count_by_key = day_count_by_key
        self.day_key_counts = day_key_counts
        self.hour_by_key = hour_by_key
        self.weekday_by_key = weekday_by_key
        self.month_by_key = month_by_key
        self.week_hour = week_hour
        self.by_key = dict(by_key)

        self.total = sum(bucket.count for bucket in per.values())
        self.start_day = min(days) if days else 0
        self.end_day = max(days) if days else 0
        self.day_count = (self.end_day - self.start_day + 1) if days else 0
        self.start_ms = start_ms or (min(ts) if ts else 0)
        self.end_ms = end_ms or (max(ts) if ts else 0)

        # 引用 / @ 边：需要 message_id -> index 才能解析回复目标。
        msg_by_id: Dict[str, int] = {}
        for index, msg in enumerate(messages):
            if msg.message_id:
                msg_by_id.setdefault(msg.message_id, index)
        self.msg_by_id = msg_by_id

        reply_edges: Counter = Counter()
        at_edges: Counter = Counter()
        replied: Counter = Counter()
        at_received: Counter = Counter()
        for index, msg in enumerate(messages):
            source = keys[index]
            reply = msg.reply_to
            if reply is not None:
                target = ""
                if reply.sender_uin:
                    target = identity.key_of_uin(reply.sender_uin) or ""
                if not target and reply.message_id:
                    ref_index = msg_by_id.get(reply.message_id)
                    if ref_index is not None:
                        target = keys[ref_index]
                if target:
                    replied[target] += 1
                    if source and source != target:
                        reply_edges[(source, target)] += 1
            for mention in msg.mentions:
                if mention.at_type == 1:
                    continue
                target = identity.key_of_mention(mention) or ""
                if not target:
                    continue
                at_received[target] += 1
                if source and source != target:
                    at_edges[(source, target)] += 1

        self.reply_edges = reply_edges
        self.at_edges = at_edges
        self.replied = replied
        self.at_received = at_received

        pair_edges: Counter = Counter(reply_edges)
        pair_edges.update(at_edges)
        self.pair_edges = pair_edges

        for key, bucket in per.items():
            bucket.replied = replied.get(key, 0)
            bucket.at_received = at_received.get(key, 0)

        # 分钟 / 秒 / 毫秒分桶（黄金 15 分钟、最热闹一分钟、一秒多人、同毫秒连发）
        minute_counts: Counter = Counter()
        second_people: Dict[int, set] = defaultdict(set)
        ms_counts: Counter = Counter()
        for index, timestamp in enumerate(ts):
            minute = timestamp // 60_000
            minute_counts[minute] += 1
            second_people[timestamp // 1000].add(keys[index])
            ms_counts[timestamp] += 1
        self.minute_counts = minute_counts
        self.second_people = second_people
        self.ms_counts = ms_counts

    # -------------------------------------------------------- 小工具

    def name_of(self, key: str) -> str:
        return self.identity.name_of(key) if key else ""

    def uin_of(self, key: str) -> str:
        sender = self.identity.get(key)
        return sender.uin if sender else ""

    def keys_of(self) -> List[str]:
        return list(self.per.keys())

    def count_of(self, key: str) -> int:
        bucket = self.per.get(key)
        return bucket.count if bucket else 0

    def sort_key(self, key: str) -> str:
        return self.identity.sort_key(key)

    def day_span(self, key: str) -> int:
        days = self.day_by_key.get(key)
        if not days:
            return 0
        return max(days) - min(days) + 1

    def active_days(self, key: str) -> int:
        return len(self.day_by_key.get(key, ()))

    def hour_vector(self, key: str) -> List[int]:
        return self.hour_by_key.get(key) or [0] * 24

    def weekday_vector(self, key: str) -> List[int]:
        return self.weekday_by_key.get(key) or [0] * 7

    def month_vector(self, key: str) -> List[int]:
        return self.month_by_key.get(key) or [0] * 12

    def week_hour_grid(self, key: str) -> List[List[int]]:
        return self.week_hour.get(key) or [[0] * 24 for _ in range(7)]

    def indices_of(self, key: str) -> List[int]:
        """这个人的消息在 ``ctx.messages`` 里的下标（升序）。"""

        return self.by_key.get(key) or []

    def minute_counts_of(self, key: str) -> Counter:
        """这个人自己的分钟桶（``分钟序号 -> 条数``）。"""

        return Counter(self.ts[index] // 60_000 for index in self.indices_of(key))

    def day_of(self, index: int) -> int:
        """消息下标 -> 东八区日序号。"""

        return self.days[index]

    # -------------------------------------------------------------- 台账

    def offer(
        self,
        scored: Mapping[str, Any],
        *,
        unit: str = "",
        fmt: Optional[Callable[[Any], str]] = None,
        min_n: int = 0,
        n_of: Optional[Callable[[str], int]] = None,
        extra_of: Optional[Callable[[str], Optional[Mapping[str, Any]]]] = None,
        roster: Optional[Iterable[str]] = None,
        text_of: Optional[Callable[[str], Optional[str]]] = None,
        absent: Any = 0.0,
    ) -> None:
        """交出一项的「人 -> 值」全量表（个人页台账的唯一入口）。

        榜单只 care 前 N 名，个人页 care 每一个人 —— 同一份计算，两个出口。
        分析项算完之后把整张表交出来（**不重算**，直接搬现成的 scored），
        补齐缺席者、按 min_n 置空、算好差量显示文本，交给台账层落盘。

        min_n > 0 表示相对量项：n_of(key)（缺省取发言条数）不到门槛的人
        不给值（None，前端显示「数据不足」）；n 一律记下来，这样前端能解释
        「为什么是数据不足」。绝对量项 min_n == 0，缺席者补 0 ——
        「没发过 = 0」是事实，不是缺失。

        d 是省体积的差量列：只在 fmt 拼出的文本与默认 fmt_num 不同时存。
        x 装一格塞不下的东西（最长连发、最爱那张、前 3 个口头禅）。
        """

        item_id = self.current_item
        if not item_id:
            #: 群级项的 rank_rows 也会走到这里 —— 台账只收个人项。
            return
        keys = list(roster) if roster is not None else self.keys_of()
        #: 不排名的项（类型串）没有数值维度，格子一律写 null，内容全走 d / x。
        decl = registry.ITEM_BY_ID.get(item_id)
        unranked = decl is not None and decl.sort == "none"
        values: Dict[str, Any] = {}
        counts: Dict[str, int] = {}
        displays: Dict[str, str] = {}
        extras: Dict[str, Dict[str, Any]] = {}
        for key in keys:
            value = scored.get(key)
            count = 0
            if min_n > 0:
                count = int(n_of(key)) if n_of is not None else self.count_of(key)
                if count < min_n:
                    value = None
                elif value is None:
                    value = absent
            elif value is None:
                value = absent
            if unranked:
                value = None
            values[key] = value
            if min_n > 0:
                counts[key] = count
            text: Optional[str] = None
            if text_of is not None:
                text = text_of(key)
            elif fmt is not None and value is not None:
                candidate = fmt(value)
                if candidate != fmt_num(value, unit):
                    text = candidate
            if text:
                displays[key] = text
            if extra_of is not None:
                extra = extra_of(key)
                if extra:
                    extras[key] = dict(extra)
        entry: Dict[str, Any] = {"v": values, "minN": int(min_n)}
        if counts:
            entry["n"] = counts
        if displays:
            entry["d"] = displays
        if extras:
            entry["x"] = extras
        self._ledger[item_id] = entry

    def ledger_has(self, item_id: str) -> bool:
        """这一项是否已经交过台账。先交的为准 —— 门槛项自己那份比默认版更准。"""

        return item_id in self._ledger

    def declare_floor(self, min_n: int) -> None:
        """声明「这一项要多少样本才判定」。

        相对量项（比率、中位数）在样本太少时算出来的数没有意义，个人页要写
        「数据不足」而不是给个 0 分。声明在这里，build_insights 的兜底记账就能
        知道：这一项空着不是没数据，而是不够样本。
        """

        if self.current_item:
            self._floors[self.current_item] = int(min_n)

    def build_ledger(self) -> Dict[str, Dict[str, Any]]:
        """台账成品：{item_id: {v, n?, d?, x?}}，键序 = 清单顺序。"""

        order = registry.ORDER
        return {
            item_id: self._ledger[item_id]
            for item_id in sorted(self._ledger, key=lambda name: order.get(name, 0))
        }

    def pair_rows(self, edges: Mapping[Tuple[str, str], int], *, top: int = 10, unit: str = "次") -> List[Dict[str, Any]]:
        """``{(a,b): n}`` -> 带名字的配对行（双向合计）。"""

        merged: Counter = Counter()
        for (left, right), value in edges.items():
            if left == right:
                continue
            merged[(left, right) if left < right else (right, left)] += value
        rows: List[Dict[str, Any]] = []
        ordered = sorted(merged.items(), key=lambda kv: (-kv[1], kv[0]))
        for index, ((left, right), value) in enumerate(ordered[:top]):
            rows.append(
                {
                    "rank": index + 1,
                    "a": left,
                    "a_name": self.name_of(left),
                    "b": right,
                    "b_name": self.name_of(right),
                    "value": value,
                    "display": fmt_num(value, unit),
                }
            )
        return rows

    def directed_rows(
        self,
        edges: Mapping[Tuple[str, str], int],
        *,
        top: int = 10,
        unit: str = "次",
    ) -> List[Dict[str, Any]]:
        """``{(a,b): n}`` -> 有向配对行（不合并）。"""

        ordered = sorted(edges.items(), key=lambda kv: (-kv[1], kv[0]))
        rows: List[Dict[str, Any]] = []
        for index, ((left, right), value) in enumerate(ordered[:top]):
            rows.append(
                {
                    "rank": index + 1,
                    "a": left,
                    "a_name": self.name_of(left),
                    "b": right,
                    "b_name": self.name_of(right),
                    "value": value,
                    "display": fmt_num(value, unit),
                }
            )
        return rows


# ---------------------------------------------------------------- 文本工具

#: 中文标点（用于「纯标点消息」与「标点密度」）。
_PUNCT_CHARS = frozenset("，。！？、；：…·—～「」『』（）()《》〈〉【】[]{}“”‘’\"'.,!?;:~-<>/\\|@#$%^&*+=_")

#: 句尾语气词（§1.12 msg.particle 的 12 个字）。
_PARTICLES = ("呢", "吧", "啊", "哦", "嘛", "呗", "哈", "呀", "啦", "咯", "嗷", "诶")

#: 表示「提问」的句首词 / 句尾词（§1.12 第 127 项：只数问号会漏 80.7%）。
_Q_HEAD = ("有没有", "有无", "谁", "哪", "怎么", "为什么", "多少", "是不是", "能不能", "可不可以", "请问", "求问", "求推荐", "有人", "求个", "哪家", "值不值", "哪个好", "怎么选")
_Q_TAIL = ("吗", "么", "呢", "不", "没", "什么", "咋", "如何", "怎么办", "好不好", "行不行", "对不对", "有没有")

#: 求助 / 求推荐的正则（§1.12 第 073 项 topic.ask 的口径）。
_ASK_RE = re.compile(r"有没有|推荐|哪个好|怎么选|求个|哪家|值不值|求问|有无|求推荐|怎么弄|咋整")

#: 缩写 / 字母词（§1.12 第 036 项）：2 个以上字母，全大写或不超过 5 个字母。
_ABBREV_RE = re.compile(r"[A-Za-z]{2,}")
_ABBREV_SKIP = frozenset({"http", "https", "www", "qq", "bilibili", "com", "cn", "org", "net", "html", "jpg", "png", "gif", "mp4"})

#: 颜文字（§1.12 第 044 项）：括号里 1–12 个字符，且不含汉字与字母数字。
_KAOMOJI_RE = re.compile(r"[(（\[【]([^一-鿿A-Za-z0-9]{1,12})[)）\]】]")

#: 域名（§1.12 第 062 项）：URL 只在 content.text 里，但 kept 的 text 已被剥掉，
#: 所以这里从「卡片链接」与「转发预览」这类仍在的资源里找；找不到就空。
_DOMAIN_RE = re.compile(r"https?://([^/\s:?#]+)", re.IGNORECASE)


def is_cjk_char(char: str) -> bool:
    """是不是汉字（基本区 + 扩展 A）。"""

    code = ord(char)
    return 0x4E00 <= code <= 0x9FFF or 0x3400 <= code <= 0x4DBF


def cjk_count(text: str) -> int:
    return sum(1 for char in text if is_cjk_char(char))


def punct_count(text: str) -> int:
    return sum(1 for char in text if char in _PUNCT_CHARS)


def has_punct(text: str) -> bool:
    return any(char in _PUNCT_CHARS for char in text)


def is_punct_only(text: str) -> bool:
    """去掉空白与标点后什么都不剩 —— 「纯标点消息」。"""

    stripped = text.strip()
    if not stripped:
        return False
    return all((char in _PUNCT_CHARS) or char.isspace() for char in stripped)


def is_question(text: str) -> bool:
    """是不是提问：问号 ∪ 句首疑问词 ∪ 句尾疑问词（§1.12 第 127 项口径）。"""

    body = text.strip()
    if not body:
        return False
    if "？" in body or "?" in body:
        return True
    if body.startswith(_Q_HEAD):
        return True
    tail = body.rstrip("。！？!?…～~ ")
    for word in _Q_TAIL:
        if tail.endswith(word):
            return True
    return False


def is_ask(text: str) -> bool:
    return bool(_ASK_RE.search(text))


def kaomoji_of(text: str) -> str:
    match = _KAOMOJI_RE.search(text)
    if not match:
        return ""
    body = match.group(1)
    if any(is_cjk_char(char) or char.isalnum() for char in body):
        return ""
    return match.group(0)


def abbrevs(text: str) -> List[str]:
    found: List[str] = []
    for match in _ABBREV_RE.finditer(text):
        word = match.group(0)
        lowered = word.lower()
        if lowered in _ABBREV_SKIP:
            continue
        if word.isupper() or len(word) <= 5:
            found.append(word)
    return found


def domain_of(url: str) -> str:
    match = _DOMAIN_RE.match(url or "")
    if not match:
        return ""
    host = match.group(1).lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def emoji_position(text: str) -> str:
    """表情在消息里的位置三态：单独 / 句尾 / 句中（§1.12 第 037 项）。"""

    from ..emoji import clusters

    items = clusters(text)
    if not items:
        return ""
    total = sum(len(cluster) for cluster, _norm in items)
    rest = text.strip()
    if not rest:
        return ""
    if len(items) == 1 and total >= len(rest) - 2:
        return "单独"
    if len(rest) >= 6 and rest[-6:].strip() and any(cluster in rest[-6:] for cluster, _norm in items):
        return "句尾"
    return "句中"


# ---------------------------------------------------------------- 阈值

#: 阈值自适应的通用规则（§1.12.2 第 1 条）：按群规模算「够样本」的下限。
#: 默认 = 人均发言条数的 10%，下限 5、上限 200。
SAMPLE_FACTOR = 0.10
SAMPLE_MIN = 5
SAMPLE_MAX = 200


def sample_min(ctx: "InsightContext", factor: float = SAMPLE_FACTOR) -> int:
    """「发言够多才算」的条数下限（按群规模自适应）。"""

    people = len(ctx.per) or 1
    average = ctx.total / people
    return max(SAMPLE_MIN, min(SAMPLE_MAX, int(round(average * factor))))


def repeat_events(ctx: "InsightContext") -> List[Any]:
    """复读事件列表。

    ``ctx.repeats`` 有两种形态：pipeline 传的是 ``RepeatResult``（要三榜聚合时用），
    而报告层只传 ``repeats.events`` 这个 list。三个复读相关的分析项都只读事件本身，
    所以这里统一抹平——只认 ``.events`` 会让 list 形态静默返回空，那正是之前三项不出产出的原因。
    """

    repeats = ctx.repeats
    if repeats is None:
        return []
    events = getattr(repeats, "events", None)
    if events is None and isinstance(repeats, (list, tuple)):
        events = repeats
    return list(events or ())


def chain_events(ctx: "InsightContext") -> List[Any]:
    """接龙事件列表。

    ``ctx.chains`` 也有两种形态：pipeline 传的是 **``detect_chains(...).chains``
    这个 list**，而 ``ChainResult`` 整份对象是另一条路径（``app/pipeline.py`` 第 9
    段就是取 `.chains` 再传下来的）。只认 ``.chains`` 会让 list 形态静默返回空 ——
    这正是 ``meme.chain`` 在真实数据上不出产出的原因，与 repeat_events 同一个坑。
    """

    chains = ctx.chains
    if chains is None:
        return []
    events = getattr(chains, "chains", None)
    if events is None and isinstance(chains, (list, tuple)):
        events = chains
    return list(events or ())


def top_people(ctx: "InsightContext", *, limit: int = 0, min_count: int = 0) -> List[str]:
    """按发言条数降序的人（可只取前 limit 个、可要求至少 min_count 条）。"""

    items = [(key, bucket.count) for key, bucket in ctx.per.items() if bucket.count >= min_count]
    items.sort(key=lambda kv: (-kv[1], ctx.sort_key(kv[0])))
    keys = [key for key, _value in items]
    return keys[:limit] if limit else keys


# ---------------------------------------------------------------- 入口


@dataclass(slots=True)
class InsightsResult:
    """``build_insights`` 的产出。"""

    blocks: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    order: List[str] = field(default_factory=list)
    timings: Dict[str, float] = field(default_factory=dict)
    errors: Dict[str, str] = field(default_factory=dict)
    seconds: float = 0.0
    #: 项级复用的条数（从上一轮原样搬过来、没有重算的项）。
    reused: int = 0
    #: 个人页台账：{item_id: {v, n?, d?, x?}}，由各项 ctx.offer 交出来的全量表。
    #: 键序 = 清单顺序；只收 scope 是个人向的项。
    ledger: Dict[str, Any] = field(default_factory=dict)
    #: 每人的作息向量：{主键: {'hour': [24 个整数], 'week': [7 个整数]}}。个人页的
    #: 热力图与活跃日历要它。它**不进台账**：台账的键必须 ⊆ PERSON_IDS、值必须是
    #: 可排序的标量，而这是一个向量。单独随 result 走，落盘在
    #: candidate_dir/shape.json（见 app/render/ledger.py）。
    shape: Dict[str, Dict[str, List[int]]] = field(default_factory=dict)

    def as_report(self) -> Dict[str, Any]:
        """报告里的 ``blocks`` 载荷（键序 = 产出顺序）。"""

        return {
            "version": 1,
            "order": list(self.order),
            "items": {key: self.blocks[key] for key in self.order},
            "errors": dict(self.errors),
        }


def build_insights(
    messages: Sequence[NormalizedMessage],
    identity: Any,
    *,
    texts: Optional[Sequence[str]] = None,
    tokens: Optional[Sequence[Sequence[str]]] = None,
    word_freq: Optional[Mapping[str, int]] = None,
    emoji: Optional[Mapping[str, Any]] = None,
    chains: Any = None,
    repeats: Any = None,
    extras: Any = None,
    all_messages: Optional[Sequence[NormalizedMessage]] = None,
    known_words: Optional[Any] = None,
    start_ms: int = 0,
    end_ms: int = 0,
    bot_keys: Sequence[str] = (),
    bot_senders: Sequence[Any] = (),
    export: Any = None,
    filter_stats: Any = None,
    memes: Any = None,
    short_memes: Any = None,
    numerics: Any = None,
    word_pairs: Any = None,
    scoped: Optional[Sequence[NormalizedMessage]] = None,
    hidden_keys: Sequence[str] = (),
    only: Optional[Iterable[str]] = None,
    changed: Optional[Iterable[str]] = None,
    reuse: Optional[Mapping[str, Mapping[str, Any]]] = None,
    reuse_ledger: Optional[Mapping[str, Mapping[str, Any]]] = None,
) -> InsightsResult:
    """跑全部已注册的分析项。

    ``only`` 只跑指定 id（调试 / 单测用）。单项失败只记 ``errors``，不抛。

    ``changed`` 与 ``reuse`` 一起做**项级复用**：``changed`` 是这一轮重算过的数据源
    名（ctx 字段名，如 ``"emoji"`` / ``"memes"``），``reuse`` 是上一轮的 blocks。
    某项若声明过 ``sources`` 且与 changed 没有交集，就把旧块原样搬过来、跳过执行。
    ``changed=None`` 表示不做项级复用（全量跑）。``changed=空集`` 表示什么都没变，
    此时所有声明过 sources 的项都会复用 —— 这两者的区别很重要，别写成同一个默认值。

    ``reuse_ledger`` 是上一轮台账（``result.ledger``）：块被复用时要连台账一起搬，
    否则复用跑出来的个人页会凭空缺项。
    """

    started = time.perf_counter()
    ctx = InsightContext(
        messages,
        identity,
        texts=texts,
        tokens=tokens,
        word_freq=word_freq,
        emoji=emoji,
        chains=chains,
        repeats=repeats,
        extras=extras,
        all_messages=all_messages,
        known_words=known_words,
        start_ms=start_ms,
        end_ms=end_ms,
        bot_keys=bot_keys,
        bot_senders=bot_senders,
        export=export,
        filter_stats=filter_stats,
        memes=memes,
        short_memes=short_memes,
        numerics=numerics,
        word_pairs=word_pairs,
        scoped=scoped,
        hidden_keys=hidden_keys,
    )

    wanted = set(only) if only is not None else None
    result = InsightsResult()
    changed_set = set(str(key) for key in changed) if changed is not None else set()
    reuse_map: Mapping[str, Mapping[str, Any]] = reuse or {}
    for insight_id in sorted(REGISTRY, key=lambda key: (REGISTRY[key][0].order, key)):
        if wanted is not None and insight_id not in wanted:
            continue
        spec, fn = REGISTRY[insight_id]
        #: 项级复用：这一项读的来源都没重算，就搬上一轮那一块，连函数都不必调。
        #: 只认「声明过 sources」的项 —— 没声明的（空元组）只读消息本身，同样可以搬。
        if changed is not None and reuse_map.get(insight_id) is not None:
            if not (set(spec.sources) & changed_set):
                result.blocks[insight_id] = dict(reuse_map[insight_id])
                result.order.append(insight_id)
                result.reused += 1
                if reuse_ledger and reuse_ledger.get(insight_id) is not None:
                    #: 台账跟着块一起搬 —— 只搬块会让个人页凭空缺项。
                    ctx._ledger[insight_id] = dict(reuse_ledger[insight_id])
                continue
        #: 个人向的项才收台账 —— 群级项的 rank_rows 不必多绕一圈。
        ctx.current_item = insight_id if spec.scope in ("person", "both") else ""
        tick = time.perf_counter()
        try:
            payload = fn(ctx)
        except Exception as error:  # noqa: BLE001 - 单项失败绝不能拖垮整份报告
            result.errors[insight_id] = "%s: %s" % (type(error).__name__, error)
            continue
        if not payload:
            continue
        result.timings[insight_id] = round(time.perf_counter() - tick, 4)
        block = {
            "id": spec.id,
            "name": spec.name,
            "prim": spec.prim,
            "desc": spec.desc,
            "scope": spec.scope,
            "attach": spec.attach,
            "tier": spec.tier,
            #: 设计单元随块走 —— 模板/引擎不必再去查一张表就能知道这一项该怎么画。
            "designUnit": spec.design_unit,
            "payload": payload,
        }
        result.blocks[insight_id] = block
        result.order.append(insight_id)

    ctx.current_item = ""
    #: 兜底：个人项就算一条行都没产（数据太薄 / 函数提前 return），
    #: 台账也得有它 —— 否则个人页那一格会凭空消失，而不是显示「0」或「数据不足」。
    for insight_id in sorted(REGISTRY, key=lambda key: (REGISTRY[key][0].order, key)):
        spec = REGISTRY[insight_id][0]
        if spec.scope not in ("person", "both") or ctx._ledger.get(insight_id) is not None:
            continue
        if wanted is not None and insight_id not in wanted:
            continue
        floor = ctx._floors.get(insight_id, 0)
        blank = None if registry.ITEM_BY_ID[insight_id].sort == "none" else 0.0
        if floor:
            #: 声明过门槛的项：空着是「不够样本」，不是「0 分」。
            ctx._ledger[insight_id] = {
                "v": {key: None for key in ctx.keys_of()},
                "n": {key: ctx.count_of(key) for key in ctx.keys_of()},
                "minN": floor,
            }
            continue
        ctx._ledger[insight_id] = {"v": {key: blank for key in ctx.keys_of()}, "minN": 0}
    result.ledger = ctx.build_ledger()
    #: 每人的作息向量。它**独立于台账**：台账回答「这一项他是什么值」，这里回答
    #: 「他一天、一周怎么过」。items 里的 time.hour 只给主峰一个值，热力图要 24 个 ——
    #: 只能从 ctx 直接带出来。实测 2000 人 gzip：24 小时 +19.6 KB，再加 7 天 +12.2 KB。
    result.shape = {
        key: {"hour": list(ctx.hour_vector(key)), "week": list(ctx.weekday_vector(key))}
        for key in ctx.keys_of()
    }

    result.seconds = round(time.perf_counter() - started, 3)
    return result

