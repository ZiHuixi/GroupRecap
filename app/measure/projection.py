# -*- coding: utf-8 -*-
"""Identity-aligned personal observations collected without a ledger or payload."""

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
