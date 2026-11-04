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

from typing import Any, Dict, List, Optional

from .base import (
    chain_events,
    dist_payload,
    InsightContext,
    iso,
    meta_payload,
    rank_payload,
    rank_rows,
    register_item,
    repeat_events,
    stat_payload,
)

#: 梗榜只展示这两类判定（与报告层 _meme_payload 同口径）。
SHOWN_VERDICTS = ("梗", "通用短语")
#: 长梗的最小字数（短于这个长度的归短梗通道）。
LONG_MIN_CHARS = 4


def _shown_memes(ctx: InsightContext) -> List[Any]:
    """梗榜候选：只留「梗」与「通用短语」。"""

    if ctx.memes is None:
        return []
    return [candidate for candidate in ctx.memes.candidates if candidate.verdict in SHOWN_VERDICTS]


def _text_rows(items: List[Dict[str, Any]], *, key: str = "text") -> List[Dict[str, Any]]:
    """把「文本 + 次数」的候选摊成 rank 行。"""

    rows: List[Dict[str, Any]] = []
    for index, item in enumerate(items):
        text = str(item.get(key, ""))
        if not text:
            continue
        value = int(item.get("count", item.get("occ", 0)) or 0)
        senders = int(item.get("senders", 0) or 0)
        rows.append(
            {
                "rank": index + 1,
                "key": text,
                "label": text,
                "value": value,
                "display": "%d 次 · %d 人用过" % (value, senders),
                "senders": senders,
            }
        )
    return rows


@register_item("meme.hot", layer="stats")
def _hot(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """梗榜：全群公认的梗，按出现次数排。"""

    shown = _shown_memes(ctx)
    if not shown:
        return None
    rows = _text_rows([candidate.as_dict() for candidate in shown[:30]])
    if not rows:
        return None
    verdicts = ctx.memes.verdict_counts if ctx.memes is not None else {}
    return rank_payload(
        rows,
        unit="次",
        note="共 %d 条候选，其中「梗」与「通用短语」%d 条（判定分布：%s）"
        % (len(ctx.memes.candidates) if ctx.memes is not None else 0, len(shown), "、".join("%s %d" % (k, v) for k, v in sorted(verdicts.items(), key=lambda kv: -kv[1]))),
        total=len(shown),
    )


@register_item("meme.long", layer="stats")
def _long(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """长梗榜：多字短语型的长梗（≥4 字）。"""

    shown = [candidate for candidate in _shown_memes(ctx) if len(candidate.text) >= LONG_MIN_CHARS]
    if not shown:
        return None
    rows = _text_rows([candidate.as_dict() for candidate in shown[:30]])
    if not rows:
        return None
    return rank_payload(rows, unit="次", note="≥%d 字的梗 %d 条（更短的在短梗通道里）" % (LONG_MIN_CHARS, len(shown)), total=len(shown))


@register_item("meme.short", layer="stats")
def _short(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """短梗通道：2–4 字、词典里没有但用法固定的词。"""

    if ctx.short_memes is None or not ctx.short_memes.items:
        return None
    items = [item.as_dict() for item in ctx.short_memes.items[:30]]
    rows = _text_rows(items)
    if not rows:
        return None
    in_dict = sum(1 for item in ctx.short_memes.items if item.in_dict)
    return rank_payload(
        rows,
        unit="次",
        note="共 %d 条短梗候选，其中 %d 条在词典里（在不在词典只当特征，不当闸门）" % (len(ctx.short_memes.items), in_dict),
        total=len(ctx.short_memes.items),
    )


@register_item("meme.numeric", layer="stats")
def _numeric(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """纯数字串：666/233/799 这类数字梗。"""

    if ctx.numerics is None or not ctx.numerics.items:
        return None
    rows: List[Dict[str, Any]] = []
    for index, item in enumerate(ctx.numerics.items[:30]):
        rows.append(
            {
                "rank": index + 1,
                "key": item.text,
                "label": item.text,
                "value": item.occ,
                "display": "%d 次 · %d 人 · 裸发 %.1f%%" % (item.occ, item.senders, item.bare_ratio * 100.0),
                "bareRatio": round(item.bare_ratio, 3),
            }
        )
    if not rows:
        return None
    return rank_payload(
        rows,
        unit="次",
        note="共 %d 个数字串（出现 ≥%d 次），裸发率越高越像梗" % (len(ctx.numerics.items), int(ctx.numerics.stats.get("min_occ", 10))),
        total=len(ctx.numerics.items),
    )


@register_item("meme.repeat", layer="stats")
def _repeat(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """复读榜：被复读最多的那句话。"""

    events = repeat_events(ctx)
    if not events:
        return None
    rows: List[Dict[str, Any]] = []
    for index, event in enumerate(events[:30]):
        rows.append(
            {
                "rank": index + 1,
                "key": str(getattr(event, "text", "")),
                "label": str(getattr(event, "text", "")),
                "value": int(getattr(event, "count", 0) or 0),
                "display": "%d 条 · %d 人 · 起头的是 %s"
                % (
                    int(getattr(event, "count", 0) or 0),
                    len(getattr(event, "participants", ()) or ()),
                    getattr(event, "initiator", "") or "（未知）",
                ),
                "start": iso(int(getattr(event, "start_ts", 0) or 0)) if getattr(event, "start_ts", 0) else "",
            }
        )
    if not rows:
        return None
    return rank_payload(rows, unit="条", note="共 %d 段复读事件（窗口内同一句被 ≥3 个人接着发）" % len(events), total=len(events))


@register_item("meme.chain", layer="stats")
def _chain(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """接龙榜：接龙事件最多的是哪一段。"""

    chains = chain_events(ctx)
    if not chains:
        return None
    rows: List[Dict[str, Any]] = []
    for index, chain in enumerate(chains[:30]):
        rows.append(
            {
                "rank": index + 1,
                "key": str(getattr(chain, "text", "")),
                "label": str(getattr(chain, "text", "")),
                "value": int(getattr(chain, "count", 0) or 0),
                "display": "%d 条 · %d 人 · 持续 %.0f 分钟"
                % (
                    int(getattr(chain, "count", 0) or 0),
                    int(getattr(chain, "sender_count", 0) or len(getattr(chain, "participants", ()) or ())),
                    float(getattr(chain, "duration_seconds", 0.0) or 0.0) / 60.0,
                ),
                "start": iso(int(getattr(chain, "start_ts", 0) or 0)) if getattr(chain, "start_ts", 0) else "",
            }
        )
    if not rows:
        return None
    return rank_payload(rows, unit="条", note="共 %d 段接龙（同一句被连续接下去 ≥5 条）" % len(chains), total=len(chains))


@register_item("meme.verdicts", layer="stats")
def _verdicts(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """五类判定：候选词被判定为梗/接龙/模板/通用短语/长尾。"""

    if ctx.memes is None:
        return None
    verdicts = ctx.memes.verdict_counts
    if not verdicts:
        return None
    total = sum(verdicts.values())
    points = [
        {
            "x": name,
            "value": int(value),
            "display": "%d 条 · %.1f%%" % (int(value), (int(value) / max(total, 1)) * 100.0),
        }
        for name, value in sorted(verdicts.items(), key=lambda kv: -kv[1])
    ]
    return dist_payload(points, unit="条", note="共 %d 条候选参与判定" % total)


@register_item("meme.stats", layer="stats")
def _stats(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """梗统计：候选数、保留数、抑制数。"""

    if ctx.memes is None:
        return None
    stats = dict(ctx.memes.stats or {})
    checks: List[Dict[str, Any]] = []
    labels = (
        ("documents", "参与统计的消息数"),
        ("stageA1", "阶段 A1 候选"),
        ("stageA2", "阶段 A2 候选"),
        ("candidates", "候选总数"),
        ("kept", "保留"),
        ("suppressed", "被子串抑制"),
    )
    for key, label in labels:
        if key not in stats:
            continue
        checks.append({"label": label, "value": int(stats[key]), "display": "%d 条" % int(stats[key]), "ok": True})
    checks.append({"label": "实际被抑制的候选", "value": len(ctx.memes.suppressed), "display": "%d 条" % len(ctx.memes.suppressed), "ok": True})
    return meta_payload(checks, note="两阶段挖梗：阶段 1 只跑一次（最宽文档集），阶段 2 按参数重跑")


@register_item("meme.shortStats", layer="stats")
def _short_stats(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """短梗统计明细。"""

    if ctx.short_memes is None:
        return None
    stats = dict(ctx.short_memes.stats or {})
    if not stats:
        return None
    checks = [{"label": key, "value": int(value), "display": "%d" % int(value), "ok": True} for key, value in stats.items()]
    checks.append({"label": "输出条数", "value": len(ctx.short_memes.items), "display": "%d 条" % len(ctx.short_memes.items), "ok": True})
    return meta_payload(checks, note="短梗通道：复用现成词频，按 token 边界扫 1–3 连续 token")


@register_item("meme.numericStats", layer="stats")
def _numeric_stats(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """数字串统计明细。"""

    if ctx.numerics is None:
        return None
    stats = dict(ctx.numerics.stats or {})
    if not stats:
        return None
    checks = [{"label": key, "value": int(value), "display": "%d" % int(value), "ok": True} for key, value in stats.items()]
    checks.append({"label": "输出条数", "value": len(ctx.numerics.items), "display": "%d 条" % len(ctx.numerics.items), "ok": True})
    return meta_payload(checks, note="数字串清单不自动判定为梗，裸发率只是一列读数")


@register_item("meme.repeatFollowers", layer="stats", attach=True)
def _repeat_followers(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """按被复读次数：谁的话最常被大家跟着复读。"""

    if ctx.repeats is None:
        return None
    followers = getattr(ctx.repeats, "followers", None) or {}
    if not followers:
        return None
    scored = {key: float(value) for key, value in followers.items()}
    rows = rank_rows(ctx, scored, unit="次", top=30)
    if not rows:
        return None
    return rank_payload(rows, unit="次", note="共 %d 人被跟着复读过" % len(followers), total=len(followers))


@register_item("meme.repeatInitiators", layer="stats", attach=True)
def _repeat_initiators(ctx: InsightContext) -> Optional[Dict[str, Any]]:
    """按首发次数：谁最爱起头带节奏。"""

    if ctx.repeats is None:
        return None
    initiators = getattr(ctx.repeats, "initiators", None) or {}
    if not initiators:
        return None
    scored = {key: float(value) for key, value in initiators.items()}
    rows = rank_rows(ctx, scored, unit="次", top=30)
    if not rows:
        return None
    return rank_payload(rows, unit="次", note="共 %d 人起过头" % len(initiators), total=len(initiators))
