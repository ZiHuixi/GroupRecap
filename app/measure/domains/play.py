# -*- coding: utf-8 -*-
"""O 可玩性（3 项）。"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

from ..context import (
    InsightContext,
    fmt_num,
    keyed_rows,
    median,
    person_payload,
    rank_payload,
    rank_rows,
    ratio,
    register_item,
    sample_min,
)

from ..projection import hand, own_messages

#: 「谁是卧底」：只比发言够多的人，且只看内容词。
UNDERCOVER_MIN_MESSAGES = 50

#: MBTI：长文阈值（§1.12.9 实测用的 30 字）。
MBTI_LONG_CHARS = 30

#: MBTI：任一维距中位不足中位的这个比例，标「边界型」。
MBTI_EDGE_RATIO = 0.10


def _word_profile(ctx: InsightContext, key: str) -> Dict[str, int]:
    """一个人用过的词频（从 tokens 里数，跳过单字与纯符号）。"""

    profile: Counter = Counter()
    tokens = ctx.tokens
    if not tokens:
        return {}
    for index, msg in enumerate(ctx.messages):
        if ctx.keys[index] != key:
            continue
        if index >= len(tokens):
            continue
        for token in tokens[index]:
            if len(token) >= 2:
                profile[token] += 1
    return dict(profile)


@register_item("play.undercover", layer="stats", attach=True)
def _undercover(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """用词最独特的人。"""

    ctx.declare_floor(ctx.param('threshold.play.undercover_min_messages'))
    if not ctx.tokens or not ctx.word_freq:
        return None
    total_freq = sum(ctx.word_freq.values()) or 1
    global_share = {word: value / total_freq for word, value in ctx.word_freq.items()}
    scored: Dict[str, float] = {}
    for key, bucket in ctx.per.items():
        if bucket.count < ctx.param('threshold.play.undercover_min_messages'):
            continue
        profile = _word_profile(ctx, key)
        total = sum(profile.values())
        if total < 20:
            continue
        #: KL 散度（个人词分布 → 全群词分布），越大越独特。
        divergence = 0.0
        for word, value in profile.items():
            share = value / total
            base = global_share.get(word, 1e-9)
            if base <= 0:
                base = 1e-9
            divergence += share * math.log(share / base)
        scored[key] = round(divergence, 4)
    if not scored:
        return None
    rows = rank_rows(
        ctx,
        scored,
        unit="",
        fmt=lambda value: "%.2f" % value,
        top=20,
        #: 门槛是「够 50 条 + 词样本 ≥ 20 个」，榜单看不出来但台账必须写清楚，
        #: 否则 50 条以下的人会被当成「独特度 0」而不是「数据不足」。
        min_n=ctx.param('threshold.play.undercover_min_messages'),
        n_of=lambda key: len(_word_profile(ctx, key)),
    )
    note = "用词分布与全群分布的 KL 散度；只算发言 ≥%d 条的人" % ctx.param('threshold.play.undercover_min_messages')
    return rank_payload(rows, unit="", note=note, total=len(scored))


@register_item("play.stickerCup", layer="stats")
def _sticker_cup(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """单张表情被用最多的排行。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_sticker_cup(ctx, key), unit="次")

    counts: Counter = Counter()
    senders: Dict[str, Counter] = defaultdict(Counter)
    for index, msg in enumerate(ctx.messages):
        key = ctx.keys[index]
        for resource in msg.resources:
            if resource.kind != "image" or resource.subtype != "sticker":
                continue
            token = resource.md5 or resource.url or resource.filename
            if not token:
                continue
            counts[token] += 1
            if key:
                senders[token][key] += 1
    if not counts:
        return None
    rows: List[Dict[str, Any]] = []
    for index, (token, value) in enumerate(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))):
        top_key = senders[token].most_common(1)[0][0] if senders.get(token) else ""
        rows.append(
            {
                "rank": index + 1,
                "key": token,
                "label": token[:12],
                "value": value,
                "display": "%d 次 · 用最多的是 %s" % (value, ctx.name_of(top_key)),
                "topSender": top_key,
                "topSenderName": ctx.name_of(top_key),
            }
        )
    note = "按贴纸 md5 去重：%d 种表情包、共 %d 次" % (len(counts), sum(counts.values()))
    return rank_payload(rows, unit="次", note=note, total=len(counts))


_MBTI_AXES = ("EI", "SN", "TF", "JP")

#: 每根轴的两个端点字母，以及各自的中文说法（中性描述，不是趣味名）。
_MBTI_LABELS = {
    "E": "爱主动 @ 和回复",
    "I": "更少主动找人",
    "S": "偏短句",
    "N": "偏长文",
    "T": "更偏纯文字",
    "F": "更爱用图与表情",
    "J": "几乎天天在",
    "P": "来得断断续续",
}


@register_item("play.mbti", layer="stats", attach=True)
def _mbti(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """群内 MBTI：四轴二分出 16 型。"""

    floor = max(5, sample_min(ctx))
    ctx.declare_floor(floor)
    active_days = len(ctx.day_totals) or 1
    rows: List[Dict[str, Any]] = []
    raw: Dict[str, Dict[str, float]] = {}
    long_counts: Counter = Counter()
    for index, msg in enumerate(ctx.messages):
        key = ctx.keys[index]
        if key and msg.char_count >= ctx.param('threshold.play.mbti_long_chars'):
            long_counts[key] += 1
    for key, bucket in ctx.per.items():
        if bucket.count < floor:
            continue
        raw[key] = {
            "EI": ratio(bucket.at_sent + bucket.replies_sent, bucket.count),
            "SN": ratio(long_counts.get(key, 0), bucket.count),
            "TF": ratio(
                bucket.images + bucket.stickers + bucket.faces + bucket.market_faces,
                bucket.count,
            ),
            "JP": ratio(len(ctx.day_by_key.get(key) or ()), active_days),
        }
    if len(raw) < 4:
        return None
    #: 中位切点：高于中位取前一个字母，否则取后一个。
    cutoffs = {axis: median([values[axis] for values in raw.values()]) for axis in _MBTI_AXES}
    pairs: Dict[str, List[str]] = {axis: ("E", "I") if axis == "EI" else ("S", "N") if axis == "SN" else ("T", "F") if axis == "TF" else ("J", "P") for axis in _MBTI_AXES}
    types: Counter = Counter()
    mbti_detail: Dict[str, Dict[str, Any]] = {}
    for key, values in raw.items():
        letters: List[str] = []
        edges = 0
        for axis in _MBTI_AXES:
            high, low = pairs[axis]
            cutoff = cutoffs[axis]
            letters.append(high if values[axis] >= cutoff else low)
            if cutoff > 0 and abs(values[axis] - cutoff) < cutoff * ctx.param('threshold.play.mbti_edge_ratio'):
                edges += 1
        type_name = "".join(letters)
        types[type_name] += 1
        #: 类型是字符串、不可比，所以 sort="none"；台账只留 x 里的类型与四轴。
        mbti_detail[key] = {
            "type": type_name,
            "edge": edges > 0,
            "axes": {axis: round(values[axis], 4) for axis in _MBTI_AXES},
        }
        rows.append(
            {
                "key": key,
                "name": ctx.name_of(key),
                "uin": ctx.uin_of(key),
                "value": type_name,
                "display": type_name,
                "type": type_name,
                "messageCount": ctx.count_of(key),
                "edge": edges > 0,
                "axes": {axis: round(values[axis], 4) for axis in _MBTI_AXES},
            }
        )
    ctx.offer(
        {row["key"]: row["type"] for row in rows},
        unit="",
        min_n=floor,
        extra_of=lambda key: mbti_detail.get(key),
    )
    rows.sort(key=lambda row: (-row["messageCount"], row["type"], ctx.sort_key(row["key"])))
    rows = rows
    for index, row in enumerate(rows):
        row["rank"] = index + 1
    not_determined = sum(1 for _key, bucket in ctx.per.items() if bucket.count < floor)
    edge_people = sum(1 for row in rows if row["edge"])
    note = "四轴（主动率 / 长文率 / 视觉率 / 出勤率）各按中位切一刀；发言 <%d 条的人写「未定」；任一维距中位 <%d%% 标边界型（%d 人）" % (
        floor,
        int(ctx.param('threshold.play.mbti_edge_ratio') * 100),
        edge_people,
    )
    payload = person_payload(rows, note=note)
    payload["types"] = [
        {"label": name, "value": value, "display": "%d 人" % value}
        for name, value in sorted(types.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    payload["undetermined"] = not_determined
    payload["cutoffs"] = {axis: round(value, 4) for axis, value in cutoffs.items()}
    return payload


# ---------------------------------------------------------------- 个人投影
# 这一域只有一项是 rank（键不是人：贴纸 md5）。个人版就是「他自己最常用哪一张」，
# 与 pack.favorite 同构 —— 全群那张榜仍然留在 group_items 里。


def _own_sticker_cup(ctx: InsightContext, key: str):
    """他自己最常用的那一张贴纸。"""

    counts: Counter = Counter()
    for message in own_messages(ctx, key):
        for resource in message.resources:
            if resource.kind != "image" or resource.subtype != "sticker":
                continue
            token = resource.md5 or resource.url or resource.filename
            if token:
                counts[token] += 1
    if not counts:
        return 0.0, "", None, 0
    token, value = counts.most_common(1)[0]
    label = "%s · %d 次" % (token[:12], value)
    return float(value), label, {"token": token[:16], "distinct": len(counts), "total": int(sum(counts.values()))}, value
