# -*- coding: utf-8 -*-
"""D 语言文本（9 项）。"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..people import write_people, write_unavailable

from ..context import (
    InsightContext,
    abbrevs,
    cjk_count,
    cloud_payload,
    dist_payload,
    emoji_position,
    fmt_num,
    is_punct_only,
    kaomoji_of,
    pairs_payload,
    person_payload,
    ratio,
    register_item,
    sample_min,
)

from ..projection import hand, own_messages

#: 实词密度：分词后非标点 token 数 ÷ 汉字数；低于这个字数不判（一条「哈哈哈」
#: 的分词结果没有统计意义）。
DENSITY_MIN_CHARS = 500

#: 一条消息里同一个词出现几次算「复读」（§1.12 第 040 项：≥3 次）。
REPEAT_IN_MSG_MIN = 3

#: 颜文字最多这么长（超过多半是把整段话包在括号里）。
KAOMOJI_MAX_CHARS = 12

#: 17 种标点（§1.12 第 043 项 word.punctPersona 的向量维度）。
_PUNCT_FEATURES = (
    "，", "。", "！", "？", "、", "；", "：", "…", "～", "—",
    "“", "”", "（", "）", "【", "】", "·",
)


def _word_rows(words: Sequence[Tuple[str, int]], top: int = 100) -> List[Dict[str, Any]]:
    """「(词, 次数)」列表 -> 词云行（保持 base.cloud_payload 的字段）。"""

    rows: List[Dict[str, Any]] = []
    for index, (word, value) in enumerate(words[:top]):
        rows.append(
            {
                "rank": index + 1,
                "word": word,
                "label": word,
                "value": int(value),
                "display": fmt_num(int(value), " 次"),
            }
        )
    return rows


@register_item("word.cloud", layer="mining", native=True, context="sources")
def _cloud(ctx, out) -> None:
    """Quality-filtered word facts shared by clouds and word details."""
    from dataclasses import replace
    from ..options import options_for
    from ..toolkit.words import WordMiningOptions, finalize_word_frequency

    data = ctx.source("word_freq")
    keep = ctx.param("topWords.keep")
    options = replace(options_for("words", WordMiningOptions, ctx.params), top_n=keep + 1)
    for output_id, mining in (("main", data.raw), ("dedup", data.dedup)):
        if mining is None:
            continue
        entries = finalize_word_frequency(mining, options)
        out.facts(output_id, truncated=len(entries) > keep,
                  totalOccurrences=sum(mining.word_freq.values()))
        for entry in entries[:keep]:
            extras = {"sample": entry.sample}
            if entry.top_sender:
                extras["topSenderPid"] = entry.top_sender
            out.group(output_id, entry.word, v=entry.freq, x=extras)


@register_item("word.density", layer="mining", attach=True, native=True)
def _density(ctx: InsightContext, out) -> None:
    """实词密度：非标点 token 数 ÷ 汉字数。"""

    if not ctx.tokens:
        write_unavailable(ctx, out)
        return
    scored: Dict[str, Any] = {}
    cjk: Counter = Counter()
    tokens: Counter = Counter()
    for index, items in enumerate(ctx.tokens):
        key = ctx.keys[index]
        if not key:
            continue
        text = ctx.texts[index] if ctx.texts else ""
        cjk[key] += cjk_count(text)
        tokens[key] += sum(1 for item in items if item and not is_punct_only(item))
    for key, chars in cjk.items():
        if chars < ctx.param('threshold.word.density_min_chars'):
            continue
        scored[key] = ratio(tokens.get(key, 0), chars)
    write_people(ctx, out, scored, unit="", fmt=lambda v: "%.3f 词/字" % v)
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    overall = ratio(sum(tokens.values()), sum(cjk.values()) or 1)
    note = (
        "非标点分词数 ÷ 汉字数（越高说明越少用虚词、越像「实词堆」）；全群 %.3f；只算 ≥%d 字的人"
        % (overall, ctx.param('threshold.word.density_min_chars'))
    )
    out.facts("main", note=note, total=positive_count)


@register_item("word.repeatInMsg", layer="mining", attach=True, native=True)
def _repeat_in_msg(ctx: InsightContext, out) -> None:
    """同一条消息里同一个词说了几遍。"""

    if not ctx.tokens:
        write_unavailable(ctx, out)
        return
    hits: Counter = Counter()
    total_hits = 0
    for index, items in enumerate(ctx.tokens):
        key = ctx.keys[index]
        if not key:
            continue
        counts = Counter(item for item in items if item and not is_punct_only(item))
        if not counts:
            continue
        if max(counts.values()) >= ctx.param('threshold.word.repeat_in_msg_min'):
            hits[key] += 1
            total_hits += 1
    write_people(ctx, out, dict(hits), unit="条")
    positive_count = sum(1 for value in hits.values() if value is not None and value > 0)
    if not positive_count:
        return None
    note = "一条消息里同一个词出现 ≥%d 次的条数；全群共 %d 条" % (ctx.param('threshold.word.repeat_in_msg_min'), total_hits)
    out.facts("main", note=note, total=total_hits)


@register_item("word.punctOnly", layer="mining", attach=True, native=True)
def _punct_only(ctx: InsightContext, out) -> None:
    """只发「？？？」「……」的消息有多少条。"""

    if not ctx.texts:
        write_unavailable(ctx, out)
        return
    hits: Counter = Counter()
    total_hits = 0
    for index, text in enumerate(ctx.texts):
        key = ctx.keys[index]
        if not key or not text:
            continue
        if is_punct_only(text):
            hits[key] += 1
            total_hits += 1
    floor = sample_min(ctx)
    ctx.declare_floor(floor)
    scored = {key: value for key, value in hits.items() if ctx.count_of(key) >= floor}
    write_people(ctx, out, scored, unit="条", min_n=floor)
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    note = "整条消息去掉标点后什么都不剩；全群共 %d 条、占 %.1f%%" % (
        total_hits,
        ratio(total_hits, ctx.total) * 100.0,
    )
    out.facts("main", note=note, total=total_hits)


@register_item("word.abbrev", layer="mining")
def _abbrev(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """yyds / awsl / xswl 这类字母词。"""

    if not ctx.texts:
        return None
    counts: Counter = Counter()
    for text in ctx.texts:
        for word in abbrevs(text or ""):
            counts[word] += 1
    if not counts:
        return None
    items = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    note = "全大写或 ≤5 字母的字母词：%d 种、共 %d 次" % (len(counts), sum(counts.values()))
    return cloud_payload(_word_rows(items, top=80), note=note)


@register_item("word.kaomoji", layer="mining")
def _kaomoji(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """(╯°□°)╯ 这类颜文字谁在用。"""

    if not ctx.texts:
        return None
    counts: Counter = Counter()
    for text in ctx.texts:
        face = kaomoji_of(text or "")
        if face:
            counts[face] += 1
    if not counts:
        return None
    items = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    note = "括号里 1–%d 个字符、不含汉字与字母数字的片段：%d 种、共 %d 次" % (
        ctx.param('threshold.word.kaomoji_max_chars'),
        len(counts),
        sum(counts.values()),
    )
    return cloud_payload(_word_rows(items, top=60), note=note)


@register_item("word.emojiPos", layer="mining")
def _emoji_pos(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """表情放句首/句中/句尾的偏好。"""

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_emoji_pos(ctx, key), unit="条")


    if not ctx.texts:
        return None
    counts: Counter = Counter()
    for text in ctx.texts:
        pos = emoji_position(text or "")
        if pos:
            counts[pos] += 1
    if not counts:
        return None
    total = sum(counts.values())
    bins = []
    for label in ("单独", "句尾", "句中"):
        value = counts.get(label, 0)
        bins.append(
            {
                "label": label,
                "value": value,
                "display": "%s 条 · %.1f%%" % (fmt_num(value), ratio(value, total) * 100.0),
            }
        )
    note = "带表情的消息里：整条几乎只有表情算「单独」，落在最后 6 个字符内算「句尾」，其余「句中」"
    return dist_payload(bins, unit="条", note=note)


@register_item("word.habit", layer="mining", attach=True)
def _habit(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """每个人自己最常用的那几个词。"""

    if not ctx.tokens or not ctx.word_freq:
        return None
    freq = ctx.word_freq
    total_freq = sum(freq.values()) or 1
    person_freq: Dict[str, Counter] = defaultdict(Counter)
    for index, items in enumerate(ctx.tokens):
        key = ctx.keys[index]
        if not key:
            continue
        person_freq[key].update(item for item in items if item and not is_punct_only(item))
    floor = sample_min(ctx)
    ctx.declare_floor(floor)
    rows: List[Dict[str, Any]] = []
    scored: Dict[str, Any] = {}
    habits: Dict[str, List[str]] = {}
    for key, counts in person_freq.items():
        if ctx.count_of(key) < floor:
            continue
        ranked = []
        for word, count in counts.items():
            if count < 3 or word not in freq:
                continue
            #: 个人偏好 = 个人词频 × 这个词在全群的稀有度倒数（越独有分越高）
            ranked.append((count * count / (freq[word] / total_freq), word, count))
        if not ranked:
            continue
        ranked.sort(key=lambda item: (-item[0], item[1]))
        habits[key] = [item[1] for item in ranked[:3]]
        scored[key] = ranked[0][0]
    #: 台账：口头禅是文本不是量（sort="none"），v 恒 null；
    #: 三个词进 x，展示串进 d；发言不够 floor 的人靠 min_n 写「数据不足」。
    ctx.offer(
        scored,
        unit="",
        min_n=floor,
        text_of=lambda key: "、".join(habits[key]) if key in habits else None,
        extra_of=lambda key: {"words": habits[key]} if key in habits else None,
    )
    ordered = sorted(scored.items(), key=lambda kv: (-kv[1], ctx.sort_key(kv[0])))
    for index, (key, _value) in enumerate(ordered):
        words = habits.get(key) or []
        rows.append(
            {
                "rank": index + 1,
                "key": key,
                "name": ctx.name_of(key),
                "uin": ctx.uin_of(key),
                "value": len(words),
                "display": "、".join(words),
                "words": words,
            }
        )
    if not rows:
        return None
    note = "个人词频 × 该词在全群的稀有度，取前 3；只算发言 ≥%d 条的人" % floor
    return person_payload(rows, note=note)


def _kmeans(points: List[List[float]], k: int, rounds: int = 12) -> List[int]:
    """零依赖的 k-means（固定初始化，够用就行）。"""

    if not points:
        return []
    if len(points) <= k:
        return list(range(len(points)))
    #: 固定种子：按第一个维度的分位取初始中心，结果可复现。
    ordered = sorted(range(len(points)), key=lambda i: points[i][0])
    centers = [list(points[ordered[(len(points) * (j + 1)) // (k + 1)]]) for j in range(k)]
    labels = [0] * len(points)
    for _round in range(rounds):
        moved = False
        for index, point in enumerate(points):
            best = 0
            best_distance = None
            for pos, center in enumerate(centers):
                distance = sum((a - b) * (a - b) for a, b in zip(point, center))
                if best_distance is None or distance < best_distance:
                    best_distance = distance
                    best = pos
            if labels[index] != best:
                labels[index] = best
                moved = True
        for pos in range(k):
            members = [points[i] for i in range(len(points)) if labels[i] == pos]
            if not members:
                continue
            centers[pos] = [sum(values) / len(members) for values in zip(*members)]
        if not moved:
            break
    return labels


@register_item("word.punctPersona", layer="mining")
def _punct_persona(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """用不用句号、几个感叹号，分成几种人。"""

    if not ctx.texts:
        return None
    floor = sample_min(ctx)
    ctx.declare_floor(floor)
    keys: List[str] = []
    vectors: List[List[float]] = []
    by_key: Dict[str, Counter] = {}
    chars_by_key: Counter = Counter()
    for index, text in enumerate(ctx.texts):
        key = ctx.keys[index]
        if not key:
            continue
        bucket = by_key.get(key)
        if bucket is None:
            bucket = by_key[key] = Counter()
        chars_by_key[key] += len(text or "")
        for char in text or "":
            if char in _PUNCT_FEATURES:
                bucket[char] += 1
    for key, counts in by_key.items():
        if ctx.count_of(key) < floor:
            continue
        chars = chars_by_key[key]
        if chars < 100:
            continue
        keys.append(key)
        vectors.append([counts.get(char, 0) * 1000.0 / chars for char in _PUNCT_FEATURES])
    if len(keys) < 4:
        return None
    labels = _kmeans(vectors, 2)
    groups: Dict[int, List[int]] = defaultdict(list)
    for index, label in enumerate(labels):
        groups[label].append(index)
    names: Dict[int, str] = {}
    for label, members in groups.items():
        mean = [
            sum(vectors[i][dim] for i in members) / len(members) for dim in range(len(_PUNCT_FEATURES))
        ]
        loud = mean[_PUNCT_FEATURES.index("！")] + mean[_PUNCT_FEATURES.index("？")]
        calm = mean[_PUNCT_FEATURES.index("，")] + mean[_PUNCT_FEATURES.index("。")]
        names[label] = "感叹型" if loud >= calm else "平稳型"
    rows: List[Dict[str, Any]] = []
    for index, key in enumerate(keys):
        label = labels[index]
        rows.append(
            {
                "rank": index + 1,
                "key": key,
                "name": ctx.name_of(key),
                "uin": ctx.uin_of(key),
                "value": round(sum(vectors[index]), 3),
                "display": names.get(label, "?"),
                "label": names.get(label, "?"),
            }
        )
    #: 台账：人格是类别不是量（sort="none"），v 恒 null；
    #: 标签进 d 与 x；发言不够 floor 的人靠 min_n 写「数据不足」。
    persona: Dict[str, str] = {keys[index]: names.get(labels[index], "?") for index in range(len(keys))}
    ctx.offer(
        {},
        unit="",
        min_n=floor,
        text_of=lambda key: persona.get(key),
        extra_of=lambda key: {"label": persona[key]} if key in persona else None,
    )
    rows.sort(key=lambda row: (-row["value"], ctx.sort_key(row["key"])))
    for index, row in enumerate(rows):
        row["rank"] = index + 1
    counts = Counter(names.get(label, "?") for label in labels)
    note = "17 种标点的每千字密度向量做 k-means（k=2）：%s；只算发言 ≥%d 条的人" % (
        " / ".join("%s %d 人" % (name, value) for name, value in counts.most_common()),
        floor,
    )
    return person_payload(rows, note=note)


@register_item("word.pairs", layer="wordpairs")
def _pairs(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """拼词建议：哪两个词老挨在一起。

    数据源 ``ctx.word_pairs`` 是流水线里 ``mine_word_pairs`` 产出的行（每行
    ``{a, b, ab, freq, pmi, h_left, h_right, len_a, len_b, both_multi,
    ``func_risk, examples, score}``），这里只做「行 → pairs 原语」的转换。
    """

    #: 台账先交：本项算不出群级结果时也必须留下全员那一格（详见 projection.hand）。
    hand(ctx, lambda key: _own_pairs(ctx, key), unit="条")


    rows = list(ctx.word_pairs or [])
    if not rows:
        return None
    pairs: List[Dict[str, Any]] = []
    for row in rows:
        left = str(row.get("a", ""))
        right = str(row.get("b", ""))
        joined = str(row.get("ab", "")) or (left + right)
        freq = int(row.get("freq", 0) or 0)
        pmi = float(row.get("pmi", 0.0) or 0.0)
        pairs.append(
            {
                "a": left,
                "b": right,
                "ab": joined,
                "value": freq,
                "display": "%d 次 · PMI %.2f · 合并后「%s」" % (freq, pmi, joined),
                "score": float(row.get("score", 0.0) or 0.0),
            }
        )
    if not pairs:
        return None
    return pairs_payload(
        pairs,
        unit="次",
        note="按 PMI + 左右熵筛出的拼词建议；合并后词表里就会多出这个词",
    )


def _own_emoji_pos(ctx: InsightContext, key: str) -> Optional[Tuple[Any, Optional[str], Optional[Dict[str, Any]], Optional[int]]]:
    """个人版：他自己带表情的消息里，表情最常摆在哪（单独 / 句尾 / 句中）。"""

    counts: Counter = Counter()
    for message in own_messages(ctx, key):
        pos = emoji_position(message.text or "")
        if pos:
            counts[pos] += 1
    if not counts:
        return (0, "", None, 0)
    pos, value = min(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    total = sum(counts.values())
    label = "%s · %d 条" % (pos, value)
    extra = {"pos": pos, "total": total, "kinds": len(counts)}
    return (value, label, extra, total)


def _own_pairs(ctx: InsightContext, key: str) -> Optional[Tuple[Any, Optional[str], Optional[Dict[str, Any]], Optional[int]]]:
    """个人版：群里的拼词建议，有几条是从他自己的话里数出来的。"""

    rows = list(ctx.word_pairs or [])
    if not rows:
        return (0, "", None, 0)
    #: 只能用 ``message.text``：``ctx.texts`` 是全群「有正文的消息」那一列，
    #: 与 ``ctx.messages`` **不同序也不同长**，按下标取值会串行。
    texts = [message.text for message in own_messages(ctx, key) if message.text]
    if not texts:
        return (0, "", None, 0)
    hits = 0
    best = ""
    best_hits = 0
    for row in rows:
        joined = str(row.get("ab", "")) or (str(row.get("a", "")) + str(row.get("b", "")))
        if not joined:
            continue
        seen = sum(1 for text in texts if joined in (text or ""))
        if not seen:
            continue
        hits += 1
        if seen > best_hits:
            best_hits = seen
            best = joined
    if not hits:
        return (0, "", None, 0)
    label = "推动 %d 条拼词" % hits
    if best:
        label += "，最常用「%s」" % best
    extra = {"pairs": hits, "best": best}
    return (hits, label, extra, None)
