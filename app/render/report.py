# -*- coding: utf-8 -*-
"""report.json 组装。

结构（前端只依赖这些键，其他都是可选的诊断信息）：

    {
      "meta":     {群名 / 群头像 / 标题 / 时间范围 / 消息数 / 过滤统计 / 身份归并 / 耗时 / 警告},
      "blocks":   {version, order, items, errors}   # 分析项（207 项），可选
      "topWords": [...],
      "topWordsNoRepeat": [...],      # 剔除复读后的另一套热词（可选）
      "hourDistribution": [24],
      "monthDistribution": [12],
      "weekdayDistribution": [7],
      "avatars":  {uin: "data:image/webp;base64,..."},
      "senders":  [{key, uin, name, title, aliases, message_count, is_bot}],
      "emoji":    {overview / byHour / cats / champion / ribbon / ...}   # 可选
    }

可选键（算出来了才写，没算就不出现，前端必须容忍缺键）：

* @@topWordsNoRepeat@@ —— 剔除复读后的另一套热词；
* @@emoji@@ —— 表情维度（契约见 docs/EMOJI-PAYLOAD.md，一条表情都没有时整个键不出现）。

三条约定：

1. **只依赖 dataclass 与标准库**。渲染层不 import flask / config，
   report.json 是纯数据，前端怎么画是前端的事。
2. **榜单只有一个来源**：@@blocks@@ 里的分析项。每一项带 prim（12 原语之一）
   与 payload，前端按 prim 决定用哪个原语渲染器 —— 不再有 entries / items 两套
   并存的旧榜结构（那套已随 leaderboards 一起下架）。
3. **隐私裁剪在数据层做**（见 ingest/privacy.py），所以这里出现的所有
   字段都会原样进入最终文件。新加字段时要想一下「它会不会泄露身份」。
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..core.extra import ExtraBoards
from ..core.segment import is_emoji_char
from ..core.stats import SenderStats
from ..core.words import WordEntry
from ..ingest.filters import FilterStats
from ..ingest.identity import IdentityIndex
from ..ingest.models import NormalizedMessage
from ..ingest.qce import QceExport

#: 报告里展示的时间范围用东八区
SHANGHAI = timezone(timedelta(hours=8))

#: emoji 里那些「不可见但合法」的修饰符：变体选择符与零宽连接符。
#: 判断一个词是不是 emoji 时要先剥掉它们，否则 😭️ 会被当成非 emoji。
_EMOJI_INVISIBLES = ("\ufe0f", "\ufe0e", "\u200d")


@dataclass(slots=True)
class TimingBreakdown:
    """耗时分解（秒）。"""

    load: float = 0.0
    identity: float = 0.0
    filter: float = 0.0
    segment: float = 0.0
    words: float = 0.0
    stats: float = 0.0
    emoji: float = 0.0
    memes: float = 0.0
    chains: float = 0.0
    insights: float = 0.0
    avatars: float = 0.0
    render: float = 0.0

    @property
    def total(self) -> float:
        return (
            self.load
            + self.identity
            + self.filter
            + self.segment
            + self.words
            + self.stats
            + self.emoji
            + self.memes
            + self.chains
            + self.insights
            + self.avatars
            + self.render
        )

    def as_dict(self) -> Dict[str, float]:
        data = {
            "load": round(self.load, 3),
            "identity": round(self.identity, 3),
            "filter": round(self.filter, 3),
            "segment": round(self.segment, 3),
            "words": round(self.words, 3),
            "stats": round(self.stats, 3),
            "emoji": round(self.emoji, 3),
            "memes": round(self.memes, 3),
            "chains": round(self.chains, 3),
            "insights": round(self.insights, 3),
            "avatars": round(self.avatars, 3),
            "render": round(self.render, 3),
        }
        data["total"] = round(self.total, 3)
        return data


def iso(ms: int) -> str:
    """毫秒时间戳 -> 东八区 ISO 字符串。"""

    return datetime.fromtimestamp(ms / 1000, SHANGHAI).isoformat(timespec="seconds")


def _time_range(messages: Sequence[NormalizedMessage]) -> Dict[str, Any]:
    if not messages:
        return {"start_ms": 0, "end_ms": 0, "start": "", "end": "", "days": 0}
    start = min(m.timestamp_ms for m in messages)
    end = max(m.timestamp_ms for m in messages)
    return {
        "start_ms": start,
        "end_ms": end,
        "start": iso(start),
        "end": iso(end),
        "days": round((end - start) / 86_400_000, 1),
    }


def is_emoji_word(word: str) -> bool:
    """整个词是不是由 emoji 组成（允许有变体选择符 / 零宽连接符）。

    不是「包含 emoji」：@@牛魔😭@@ 是真的词，不该被「表情也计入」开关过滤掉。
    """

    if not word:
        return False
    stripped = word
    for mark in _EMOJI_INVISIBLES:
        stripped = stripped.replace(mark, "")
    if not stripped:
        return False
    return all(is_emoji_char(ch) for ch in stripped)


# ------------------------------------------------------------------ 发言人

def _sender_payload(
    identity: IdentityIndex,
    sender_stats: SenderStats,
    bot_keys: Sequence[str],
) -> List[Dict[str, Any]]:
    bots = set(bot_keys)
    rows: List[Dict[str, Any]] = []
    for key, sender in identity.senders.items():
        bucket = sender_stats.sender_stats.get(key)
        rows.append(
            {
                "key": key,
                "uin": sender.uin,
                "name": sender.display_name,
                # 群头衔是人名前面的小标（「艾草机器人」），同一 uin 恒定
                "title": sender.title,
                "aliases": list(sender.aliases),
                "group_cards": list(sender.group_cards),
                "nicknames": list(sender.nicknames),
                "remarks": list(sender.remarks),
                "message_count": sender.message_count,
                "analyzed_messages": bucket.message_count if bucket else 0,
                "is_bot": key in bots,
            }
        )
    # 发言多的在前，同数量按 key 稳定排序
    rows.sort(key=lambda row: (-row["message_count"], identity.sort_key(row["key"])))
    return rows


def _word_payload(words: Sequence[WordEntry]) -> List[Dict[str, Any]]:
    return [
        {
            "rank": entry.rank,
            "word": entry.word,
            "freq": entry.freq,
            "length": entry.length,
            "isSingleChar": entry.is_single_char,
            # 前端「表情也计入」开关按这个字段过滤；后端判定比正则可靠
            "isEmoji": is_emoji_word(entry.word),
            "topSender": entry.top_sender,
            "topSenderName": entry.top_sender_name,
            "sample": entry.sample,
        }
        for entry in words
    ]


# ------------------------------------------------------------------ 主入口

def build_report(
    export: QceExport,
    identity: IdentityIndex,
    sender_stats: SenderStats,
    words: Sequence[WordEntry],
    stats: FilterStats,
    timings: TimingBreakdown,
    *,
    avatars: Optional[Dict[str, str]] = None,
    avatar_bytes: int = 0,
    avatar_source_bytes: int = 0,
    bot_keys: Sequence[str] = (),
    top_n: int = 10,
    extras: Optional[ExtraBoards] = None,
    months: Optional[Sequence[int]] = None,
    weekdays: Optional[Sequence[int]] = None,
    dedup_words: Optional[Sequence[WordEntry]] = None,
    title: str = "",
    warnings: Optional[Sequence[str]] = None,
    group_avatar: str = "",
    emoji: Optional[Dict[str, Any]] = None,
    blocks: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """组装最终 report.json。

    参数里只有前六个是必需的，其余都是「算出来了就传、没算就是空」：
    这样 Phase A（只要人名单与分布）与 Phase B（加梗与接龙）能用同一个函数，
    不用维护两份组装逻辑。

    @@emoji@@ 由 app/core/emoji.py 的 mine_emoji 产出（契约见
    docs/EMOJI-PAYLOAD.md）；传 None 表示这一轮没算或群里没有表情，
    此时顶层不写这个键 —— 前端与模板必须把「缺键」当成「块不可用」。

    @@blocks@@ 由 app/core/insights.py 的 build_insights(...).as_report() 产出，
    形状 ``{version, order, items, errors}``，一项一条（207 项）。同样只在非 None
    时写这个顶层键；项级取舍（app/render/blocks.py 的 apply）在 pipeline 里
    等 apply_privacy 跑完才套，理由同 plan。
    """

    started = time.perf_counter()
    analyzed = sender_stats.total_messages

    merged_detail = []
    for key in identity.merged_keys:
        sender = identity.senders.get(key)
        if sender is None:
            continue
        merged_detail.append(
            {
                "key": key,
                "uin": sender.uin,
                "name": sender.display_name,
                "aliases": list(sender.aliases),
                "group_cards": list(sender.group_cards),
            }
        )

    time_range = _time_range(export.messages)
    warning_list = [str(w) for w in (warnings or []) if str(w).strip()]
    if not title:
        fallback = export.chat_info.name or "本群"
        title = fallback + " · 年度报告"
    if not group_avatar:
        group_avatar = str((export.chat_info.raw or {}).get("avatar") or "")

    report: Dict[str, Any] = {
        "meta": {
            "group_name": export.chat_info.name,
            "group_id": export.chat_info.group_id,
            "group_avatar": group_avatar,
            "title": title,
            "exporter": export.meta.exporter,
            "qce_version": export.meta.qce_version,
            "source_file": export.source_path,
            "source_bytes": export.source_bytes,
            "streamed": export.streamed,
            "time_range": time_range,
            "days": time_range["days"],
            "total_messages": len(export.messages),
            "analyzed_messages": analyzed,
            "filter": stats.as_dict(),
            "identity": {
                "senders": len(identity.senders),
                # 原始 uin 维度（含 "0" 伪身份）的多名片列表 = 11
                "raw_multi_card_uins": list(identity.raw_multi_card_uins),
                "multi_card_count": len(identity.raw_multi_card_uins),
                # 回填后真实身份维度的多名片 = 10
                "merged_identities": merged_detail,
                "renamed_nicknames": list(identity.renamed_nicknames),
                "null_uin_messages": identity.null_uin_messages,
                "name_backfilled": identity.name_backfilled,
                "no_identity_messages": identity.no_identity_messages,
            },
            "bots": list(bot_keys),
            "timings": timings.as_dict(),
            "generated_at": datetime.now(SHANGHAI).isoformat(timespec="seconds"),
            "top_n": top_n,
            "warnings": warning_list,
        },
        "topWords": _word_payload(words),
        "hourDistribution": list(sender_stats.hour_distribution),
        "monthDistribution": list(months) if months is not None else [0] * 12,
        "weekdayDistribution": list(weekdays) if weekdays is not None else [0] * 7,
        "avatars": avatars or {},
        "senders": _sender_payload(identity, sender_stats, bot_keys),
    }

    # 剔除复读后的热词：算出来了才给，没算就不放这个键（前端会自己回退）
    if dedup_words:
        report["topWordsNoRepeat"] = _word_payload(dedup_words)
    if extras is not None and extras.resource_stats:
        report["meta"]["resourceStats"] = dict(extras.resource_stats)
    # 表情维度：契约要求「一条表情都没有时整个键不出现」，所以只在非 None 时写
    if emoji is not None:
        report["emoji"] = emoji
    # 分析项（207 项）：同样是「算出来了才给」，没算就不放这个键
    if blocks is not None:
        report["blocks"] = blocks

    timings.render = time.perf_counter() - started
    report["meta"]["timings"] = timings.as_dict()
    report["meta"]["avatar_bytes"] = avatar_bytes
    report["meta"]["avatar_source_bytes"] = avatar_source_bytes

    #: 取舍偏好（app/render/plans.py 的 plan）不在这里套 —— 它必须等
    #: apply_privacy 跑完才能套（匿名档的行主键是「群友 07」这种假名，
    #: 裁之前套上去行级/值级会静默失配）。套用点在 app/pipeline.py。
    return report
