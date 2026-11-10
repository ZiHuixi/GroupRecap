# -*- coding: utf-8 -*-
"""个人台账投影工具箱（期 2）。

群级分析项回答「这个群长什么样」，个人页要回答「这个人自己长什么样」。两者读的
是同一份 ``ctx``，差别只在「过滤到一个人」。89 个原群级项都要交一份「人 -> 值」
的全量表，逐项手写会把这套样板重复 89 遍，所以集中在这里：

* :func:`own_indices` / :func:`own_messages` —— 这个人的消息下标 / 消息（``ctx.by_key``，
  一次分析里只建一次，取数是 O(1) + O(他自己那几条)）。
* :func:`argmax` —— 向量取主峰，并列时取下标小的（与 ``max(range(n), key=lambda i: (v[i], -i))``
  同口径，全仓其它地方都这么写）。
* :func:`collect` / :func:`hand` —— 把「逐人算一个标量 + 一句标签 + 少量标识」
  的样板收成一次调用，产生的条目形状与 ``InsightContext.offer`` 完全一致。

口径（spec §4.4 / §5.5，期 2 定稿）：一格 = v（可排序标量）+ d（一句短文本，只在
默认 ``fmt_num`` 不够时写）+ x（至多几个短标识）。**向量绝不进 x** —— 2000 人 × 24 维
会把个人切片吹爆。
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

from ..ingest.models import NormalizedMessage
from .context import InsightContext


def own_indices(ctx: InsightContext, key: str) -> List[int]:
    """这个人的消息在 ``ctx.messages`` 里的下标（升序）。"""

    return ctx.by_key.get(key) or []


def own_messages(ctx: InsightContext, key: str) -> Iterator[NormalizedMessage]:
    """这个人的消息本体。**只含 kept（已过滤）消息**，与榜单同口径。"""

    messages = ctx.messages
    for index in own_indices(ctx, key):
        yield messages[index]


def text_index(ctx: InsightContext) -> Optional[List[int]]:
    """``ctx.texts`` 的第 i 条对应 ``ctx.messages`` 的哪个下标。

    流水线建 ``texts`` / ``tokens`` 时只收「有正文的消息」，于是这两列比
    ``ctx.messages`` **短**、并且**不同序**（中间跳过了纯图片 / 系统消息）。
    按下标直接取会串行，必须先过这张映射表。数量对不上时返回 ``None``
    （说明调用方喂的不是同一批消息），由调用方退回「不用 tokens」的口径。
    """

    cached = ctx._cache.get("projection.text_index")
    if cached is not None:
        return cached or None
    indices = [index for index, message in enumerate(ctx.messages) if message.text]
    texts = ctx.texts or []
    tokens = ctx.tokens or []
    if len(texts) != len(indices) or len(tokens) != len(indices):
        ctx._cache["projection.text_index"] = []
        return None
    ctx._cache["projection.text_index"] = indices
    return indices


def own_tokens(ctx: InsightContext, key: str) -> List[List[str]]:
    """这个人自己的分词结果（每条消息一个 token 列表）。"""

    indices = text_index(ctx)
    if indices is None:
        return []
    tokens = ctx.tokens or []
    owned = set(own_indices(ctx, key))
    return [tokens[position] for position, index in enumerate(indices) if index in owned]


def own_texts(ctx: InsightContext, key: str) -> List[str]:
    """这个人自己的正文（只含有正文的那些消息，与 :func:`own_tokens` 同序）。"""

    return [message.text for message in own_messages(ctx, key) if message.text]


def aligned_texts(ctx):
    """Yield message index and text without confusing text rows with messages."""
    if ctx.texts is None:
        return
    indices = [index for index, message in enumerate(ctx.messages) if message.text]
    if len(indices) != len(ctx.texts):
        raise ValueError("Text source does not match selected messages")
    for index, text in zip(indices, ctx.texts):
        if text != ctx.messages[index].text:
            raise ValueError("Text source order does not match selected messages")
        yield index, text


def aligned_tokens(ctx):
    """Yield message index, text and tokens with a verified shared alignment."""
    if ctx.tokens is None:
        return
    rows = list(aligned_texts(ctx))
    if len(rows) != len(ctx.tokens):
        raise ValueError("Token source does not match selected texts")
    for (index, text), tokens in zip(rows, ctx.tokens):
        yield index, text, tokens

def own_counter(ctx: InsightContext, key: str, fn: Callable[[NormalizedMessage], Any]) -> Counter:
    """把这个人自己的消息按 ``fn`` 归一遍类（返回 Counter，忽略 None）。"""

    counter: Counter = Counter()
    for msg in own_messages(ctx, key):
        label = fn(msg)
        if label is None or label == "":
            continue
        counter[label] += 1
    return counter


def argmax(values: Sequence[Any]) -> Tuple[int, Any]:
    """向量主峰：返回 (下标, 值)，并列取下标小的。空向量返回 (0, 0)。"""

    if not values:
        return 0, 0
    best = 0
    for index in range(1, len(values)):
        if values[index] > values[best]:
            best = index
    return best, values[best]


def best_of(counter: Counter) -> Tuple[str, int]:
    """Counter 里最常出现的那一个：并列时取名字小的（结果确定）。"""

    if not counter:
        return "", 0
    label, value = min(counter.items(), key=lambda kv: (-kv[1], str(kv[0])))
    return str(label), int(value)


#: ``collect`` 的返回：四个人 -> 值的字典。顺序即 ``ctx.offer`` 的入参顺序。
Collected = Tuple[Dict[str, Any], Dict[str, str], Dict[str, Any], Dict[str, int]]


def collect(
    ctx: InsightContext,
    compute: Callable[[str], Optional[Tuple[Any, Optional[str], Optional[Dict[str, Any]], Optional[int]]]],
) -> Collected:
    """对每个发言人跑一遍 ``compute``，把四列收成字典。

    ``compute(key)`` 返回 ``None``（这个人没数可算，缺席由 offer 补默认值）或一个四元组
    ``(value, label, extra, count)``；``label`` / ``extra`` / ``count`` 可以省成更短
    的元组，也可以给 ``None``。``count`` 只在有门槛（``min_n``）时才被用到，语义是
    「判门槛用的样本量」，不是「值」。
    """

    values: Dict[str, Any] = {}
    labels: Dict[str, str] = {}
    extras: Dict[str, Any] = {}
    counts: Dict[str, int] = {}
    for key in ctx.keys_of():
        got = compute(key)
        if got is None:
            continue
        value = got[0]
        label = got[1] if len(got) > 1 else None
        extra = got[2] if len(got) > 2 else None
        count = got[3] if len(got) > 3 else None
        values[key] = value
        if label:
            labels[key] = label
        if extra:
            extras[key] = extra
        if count is not None:
            counts[key] = int(count)
    return values, labels, extras, counts


def hand(
    ctx: InsightContext,
    compute: Callable[[str], Optional[Tuple[Any, Optional[str], Optional[Dict[str, Any]], Optional[int]]]],
    *,
    unit: str = "",
    fmt: Optional[Callable[[Any], str]] = None,
    min_n: int = 0,
    absent: Any = 0.0,
) -> None:
    """``collect`` + ``ctx.offer`` 的合体：域文件里最常用的一行。

    ``min_n > 0`` 时在这里先自己筛一遍：样本不够的人 value 置空，同时丢掉他那句
    标签与附加字段 —— 个人页上「数据不足」的格子不该还挂着「熬夜后 0.0 条」这种
    看着像结论的文案。``counts`` 没给的人按他自己的发言条数算样本量（与兜底口径
    一致），这样 ``n`` 列永远能和 ``v`` 的 null 对上（spec §3.2 不变量②）。
    """

    if not ctx.current_item:
        return
    values, labels, extras, counts = collect(ctx, compute)
    if min_n > 0:
        for key in list(values):
            count = counts.get(key)
            if count is None:
                count = ctx.count_of(key)
                counts[key] = count
            if count < min_n:
                values[key] = None
                labels.pop(key, None)
                extras.pop(key, None)
    ctx.offer(
        values,
        unit=unit,
        fmt=fmt,
        min_n=min_n,
        n_of=(lambda key: counts.get(key, 0)) if min_n > 0 else None,
        text_of=labels.get if labels else None,
        extra_of=extras.get if extras else None,
        absent=absent,
    )
