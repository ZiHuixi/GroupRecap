# -*- coding: utf-8 -*-
"""Identity-aligned personal observations collected without a ledger or payload."""

from __future__ import annotations

from collections import Counter
from typing import Any, Callable, Dict, Optional, Tuple

from .context import InsightContext


def best_of(counter: Counter) -> Tuple[str, int]:
    """Counter 里最常出现的那一个：并列时取名字小的（结果确定）。"""

    if not counter:
        return "", 0
    label, value = min(counter.items(), key=lambda kv: (-kv[1], str(kv[0])))
    return str(label), int(value)


#: ``collect`` 的返回：四个人 -> 值的字典。分别表示值、标签、详情、样本数。
Collected = Tuple[Dict[str, Any], Dict[str, str], Dict[str, Any], Dict[str, int]]


def collect(
    ctx: InsightContext,
    compute: Callable[
        [str], Optional[Tuple[Any, Optional[str], Optional[Dict[str, Any]], Optional[int]]]
    ],
) -> Collected:
    """对每个发言人跑一遍 ``compute``，把四列收成字典。

    ``compute(key)`` 返回 ``None``（这个人没数可算，缺席由输出层写入状态）或一个四元组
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
