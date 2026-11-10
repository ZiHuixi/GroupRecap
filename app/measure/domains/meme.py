# -*- coding: utf-8 -*-
"""梗文化（12 项）：梗榜 / 长梗 / 短梗 / 数字串 / 复读 / 接龙 / 判定统计。

数据源全部是流水线已经算好的结果对象，这一域**不重扫消息**：
  * ``ctx.memes``       —— ``MemeResult``（长梗通道，两阶段挖出来的候选）
  * ``ctx.short_memes`` —— ``ShortMemeResult``（2–4 字短梗通道）
  * ``ctx.numerics``    —— ``NumericResult``（666/233 这类数字串）
  * ``ctx.chains``      —— ``ChainResult``（接龙）
  * ``ctx.repeats``     —— ``RepeatResult``（复读三榜的原料）

「梗」这一侧的展示口径只放「梗」与「通用短语」两类（接龙在接龙榜、模板是机器人
话术、长尾分数低），与 ``app/render/report.py:_meme_payload`` 完全一致。
"""

from __future__ import annotations

from collections import Counter

from app.declare.analysis import fingerprint
from typing import Any, Dict, List, Optional, Tuple

from ..people import write_people, write_unavailable, write_projection

from ..context import (
    chain_events,
    InsightContext,
    register_item,
    repeat_events,
)

from ..projection import best_of, own_messages

#: 梗榜只展示这两类判定（与报告层 _meme_payload 同口径）。
SHOWN_VERDICTS = ("梗", "通用短语")
#: 长梗的最小字数（短于这个长度的归短梗通道）。
LONG_MIN_CHARS = 4


def _shown_memes(ctx: InsightContext) -> List[Any]:
    """梗榜候选：只留「梗」与「通用短语」。"""

    if ctx.memes is None:
        return []
    return [candidate for candidate in ctx.memes.candidates if candidate.verdict in SHOWN_VERDICTS]


def _candidate_data(candidate):
    data = {"text": candidate.text, "count": candidate.count, "senders": candidate.senders, "verdict": candidate.verdict}
    for field in ("span_hours", "days", "top_share", "self_ratio", "end_ratio", "cohesion", "fixedness", "bursts",
                  "burst_share", "burst_duration_h", "score", "source", "first_ts", "last_ts", "persona", "contained_in"):
        value = getattr(candidate, field, None)
        if value is not None:
            data[field] = value
    data["copypasta"] = bool(getattr(candidate, "is_copypasta", False))
    for field in ("left_slots", "right_slots"):
        data[field] = [{"word": word, "count": count} for word, count in getattr(candidate, field, ())]
    data["contains"] = list(getattr(candidate, "contains", ()))
    return data


def _candidate_facts(out, candidates):
    for candidate in candidates:
        out.group("main", candidate.text, v=candidate.count,
                  x={"label": candidate.text, **_candidate_data(candidate)})


@register_item("meme.hot", layer="stats", native=True)
def _hot(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_hot(ctx, pid), unit="次")
    shown = _shown_memes(ctx)
    _candidate_facts(out, shown)
    if shown:
        verdicts = ctx.memes.verdict_counts
        out.facts("main", total=len(shown), verdicts=[{"label": label, "count": count} for label, count in sorted(verdicts.items())],
                  note="共 %d 条候选，其中「梗」与「通用短语」%d 条" % (len(ctx.memes.candidates), len(shown)))


@register_item("meme.long", layer="stats", native=True)
def _long(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_long(ctx, pid), unit="次")
    threshold = ctx.param("threshold.meme.long_min_chars")
    shown = [candidate for candidate in _shown_memes(ctx) if len(candidate.text) >= threshold]
    _candidate_facts(out, shown)
    if shown:
        out.facts("main", note="≥%d 字的梗 %d 条（更短的在短梗通道里）" % (threshold, len(shown)), total=len(shown))


@register_item("meme.short", layer="stats", native=True)
def _short(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_short(ctx, pid), unit="次")
    items = ctx.short_memes.items if ctx.short_memes is not None else []
    for item in items:
        if item.text:
            out.group("main", item.text, v=item.occ, x={"label": item.text, "senders": item.senders, "inDict": item.in_dict})
    if items:
        out.facts("main", note="共 %d 条短梗候选，其中 %d 条在词典里（在不在词典只当特征，不当闸门）"
                  % (len(items), sum(bool(item.in_dict) for item in items)), total=len(items))


@register_item("meme.numeric", layer="stats", native=True)
def _numeric(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_numeric(ctx, pid), unit="次")
    items = ctx.numerics.items if ctx.numerics is not None else []
    for item in items:
        out.group("main", item.text, v=item.occ, x={"label": item.text, "senders": item.senders,
                  "bareRatio": round(item.bare_ratio, 3)})
    if items:
        out.facts("main", note="共 %d 个数字串（出现 ≥%d 次），裸发率越高越像梗"
                  % (len(items), int(ctx.numerics.stats.get("min_occ", 10))), total=len(items))


@register_item("meme.repeat", layer="stats", native=True)
def _repeat(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_repeat(ctx, pid), unit="段")
    events = repeat_events(ctx)
    for index, event in enumerate(events):
        row_key = fingerprint([event.text, event.start_ts, event.first_index, index])
        members = list(getattr(event, "participant_keys", ()))
        out.group("main", row_key, v=event.count,
                  x={"label": event.text, "members": members, "senders": len(members) or event.sender_count,
                  "initiator": event.initiator_key, "ts": event.start_ts, "durationSeconds": event.duration_seconds})
    if events:
        out.facts("main", note="共 %d 段复读事件（窗口内相同文本连续出现达到所设门槛）" % len(events), total=len(events))


@register_item("meme.chain", layer="stats", native=True)
def _chain(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_chain(ctx, pid), unit="段")
    chains = chain_events(ctx)
    for index, chain in enumerate(chains):
        row_key = fingerprint([chain.text, chain.start_ts, chain.first_index, index])
        out.group("main", row_key, v=chain.count, x={"label": chain.text, "text": chain.text,
                  "senders": chain.sender_count, "durationSeconds": chain.duration_seconds,
                  "ts": chain.start_ts, "initiator": chain.initiator_key})
    if chains:
        out.facts("main", note="共 %d 段接龙" % len(chains), total=len(chains))


@register_item("meme.verdicts", layer="stats", native=True)
def _verdicts(ctx: InsightContext, out) -> None:
    write_projection(ctx, out, lambda pid: _own_verdicts(ctx, pid), unit="条")
    verdicts = ctx.memes.verdict_counts if ctx.memes is not None else {}
    for label, count in verdicts.items():
        out.group("main", label, v=count, x={"label": label})
    if verdicts:
        out.facts("main", note="共 %d 条候选参与判定" % sum(verdicts.values()))


_STAT_LABELS = {
    "messages": "输入消息数", "documents": "参与统计的消息数", "stageA1": "阶段 A1 候选",
    "stageA2": "阶段 A2 候选", "copypastaFamilies": "复制粘贴家族数", "candidates": "候选总数",
    "kept": "保留", "suppressed": "被子串抑制", "texts": "文本条数", "vocabulary": "候选词数",
    "scannedSpans": "扫描片段数", "passed": "通过筛选数", "inDict": "已在词典中的数量", "distinct": "不同数字串数",
}


def _statistics(out, stats):
    for key, value in stats.items():
        out.detail("main", key, v=int(value), x={"label": _STAT_LABELS.get(key, key), "ok": True})


@register_item("meme.stats", layer="stats", native=True)
def _stats(ctx: InsightContext, out) -> None:
    if ctx.memes is None:
        return
    _statistics(out, ctx.memes.stats or {})
    out.detail("main", "actualSuppressed", v=len(ctx.memes.suppressed), x={"label": "实际被抑制的候选", "ok": True})
    out.facts("main", note="两阶段挖梗：相同输入与参数的预处理结果可以复用",
              allCandidates=[_candidate_data(candidate) for candidate in ctx.memes.candidates],
              suppressedCandidates=[_candidate_data(candidate) for candidate in ctx.memes.suppressed])


@register_item("meme.shortStats", layer="stats", native=True)
def _short_stats(ctx: InsightContext, out) -> None:
    if ctx.short_memes is not None:
        _statistics(out, ctx.short_memes.stats or {})
        out.detail("main", "output", v=len(ctx.short_memes.items), x={"label": "输出条数", "ok": True})
        out.facts("main", note="短梗通道：复用现成词频，按 token 边界扫 1–3 连续 token")


@register_item("meme.numericStats", layer="stats", native=True)
def _numeric_stats(ctx: InsightContext, out) -> None:
    if ctx.numerics is not None:
        _statistics(out, ctx.numerics.stats or {})
        out.detail("main", "output", v=len(ctx.numerics.items), x={"label": "输出条数", "ok": True})
        out.facts("main", note="数字串清单不自动判定为梗，裸发率只是一列读数")


@register_item("meme.repeatFollowers", layer="stats", attach=True, native=True)
def _repeat_followers(ctx: InsightContext, out) -> None:
    """按被复读次数：谁的话最常被大家跟着复读。"""

    if ctx.repeats is None:
        write_unavailable(ctx, out)
        return
    followers = getattr(ctx.repeats, "followers", None) or {}
    if not followers:
        write_unavailable(ctx, out)
        return
    scored = {key: float(value) for key, value in followers.items()}
    write_people(ctx, out, scored, unit="次")
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    out.facts("main", note="共 %d 人被跟着复读过" % len(followers), total=len(followers))


@register_item("meme.repeatInitiators", layer="stats", attach=True, native=True)
def _repeat_initiators(ctx: InsightContext, out) -> None:
    """按首发次数：谁最爱起头带节奏。"""

    if ctx.repeats is None:
        write_unavailable(ctx, out)
        return
    initiators = getattr(ctx.repeats, "initiators", None) or {}
    if not initiators:
        write_unavailable(ctx, out)
        return
    scored = {key: float(value) for key, value in initiators.items()}
    write_people(ctx, out, scored, unit="次")
    positive_count = sum(1 for value in scored.values() if value is not None and value > 0)
    if not positive_count:
        return None
    out.facts("main", note="共 %d 人起过头" % len(initiators), total=len(initiators))


# ---------------------------------------------------------------- 个人投影
# 梗候选对象（MemeCandidate / ShortMeme / NumericString / RepeatEvent / Chain）
# 都不带「按发送人的计数」，所以个人版一律回到 ctx.messages 正文里数：
# 「这些候选里，他自己最常用的是哪一条」。段/链两类例外 —— 它们自带发起人。


def _shown_texts(ctx: InsightContext) -> List[str]:
    """完整候选集；个人最常用值不受群级展示条数影响。"""

    return [str(candidate.text) for candidate in _shown_memes(ctx) if candidate.text]


def _count_hits(texts: List[str], own: List[str]) -> Counter:
    """候选文本在「他发过的正文」里各出现几次。"""

    counts: Counter = Counter()
    for text in texts:
        for message in own:
            if text and text in message:
                counts[text] += 1
    return counts


def _own_best_text(
    ctx: InsightContext, key: str, texts: List[str]
) -> Tuple[float, str, Optional[Dict[str, Any]], int]:
    """他自己最常用的那一条候选：v=次数，d=文本，x=标识符。"""

    own = [message.text for message in own_messages(ctx, key) if message.text]
    counts = _count_hits(texts, own)
    if not counts:
        return 0.0, "", None, 0
    text, value = best_of(counts)
    return float(value), text, {"text": text, "candidates": len(texts)}, value


def _own_hot(ctx: InsightContext, key: str):
    """梗榜个人版：候选梗里他自己说得最多的那一条。"""

    return _own_best_text(ctx, key, _shown_texts(ctx))


def _own_long(ctx: InsightContext, key: str):
    """长梗榜个人版：至少 4 字的候选梗里他自己说得最多的那一条。"""

    texts = [text for text in _shown_texts(ctx) if len(text) >= ctx.param('threshold.meme.long_min_chars')]
    return _own_best_text(ctx, key, texts)


def _own_short(ctx: InsightContext, key: str):
    """短梗通道个人版：短梗候选里他自己用得最多的那一条。"""

    if ctx.short_memes is None:
        return 0.0, "", None, 0
    texts = [str(item.text) for item in ctx.short_memes.items if item.text]
    return _own_best_text(ctx, key, texts)


def _own_numeric(ctx: InsightContext, key: str):
    """数字串个人版：数字串候选里他自己发得最多的那一个。"""

    if ctx.numerics is None:
        return 0.0, "", None, 0
    texts = [str(item.text) for item in ctx.numerics.items if item.text]
    return _own_best_text(ctx, key, texts)


def _own_repeat(ctx: InsightContext, key: str):
    """复读榜个人版：他自己起头、被别人跟着复读的段数。"""

    if ctx.repeats is None:
        return 0.0, "", None, 0
    initiators = getattr(ctx.repeats, "initiators", None) or {}
    followed = getattr(ctx.repeats, "followers", None) or {}
    value = int(initiators.get(key, 0) or 0)
    followed_times = int(followed.get(key, 0) or 0)
    if not value and not followed_times:
        return 0.0, "", None, 0
    #: v 是「他起头的段数」；没起头就是 0，这时不要再挂一句「被跟着复读 N 次」
    #: 的文案 —— 0 分格配一句像结论的话，读起来像算错了。
    label = ""
    if value > 0:
        label = "起头被复读 %d 段；自己被跟着复读 %d 次" % (value, followed_times)
    return (
        float(value),
        label,
        {"segments": value, "followed": followed_times},
        value or followed_times,
    )


def _own_chain(ctx: InsightContext, key: str):
    """接龙榜个人版：他自己起头的接龙段数。"""

    chains = chain_events(ctx)
    if not chains:
        return 0.0, "", None, 0
    mine = [chain for chain in chains if getattr(chain, "initiator_key", "") == key]
    if not mine:
        return 0.0, "", None, 0
    best = max(int(getattr(chain, "count", 0) or 0) for chain in mine)
    return (
        float(len(mine)),
        "起头 %d 段接龙，最长 %d 条" % (len(mine), best),
        {"segments": len(mine), "best": best},
        len(mine),
    )


def _own_verdicts(ctx: InsightContext, key: str):
    """五类判定个人版：他自己的话命中哪一类判定最多。"""

    if ctx.memes is None:
        return 0.0, "", None, 0
    own = [message.text for message in own_messages(ctx, key) if message.text]
    if not own:
        return 0.0, "", None, 0
    hits: Counter = Counter()
    for candidate in ctx.memes.candidates:
        text = str(candidate.text or "")
        if not text or not candidate.verdict:
            continue
        for message in own:
            if text in message:
                hits[str(candidate.verdict)] += 1
                break
    if not hits:
        return 0.0, "", None, 0
    verdict, value = best_of(hits)
    return (
        float(value),
        "「%s」%d 条" % (verdict, value),
        {"verdict": verdict, "verdicts": len(hits), "total": sum(hits.values())},
        sum(hits.values()),
    )
