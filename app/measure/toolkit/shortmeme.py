# -*- coding: utf-8 -*-
"""短梗通道与数字串通道。

这两个通道解决的是长梗挖掘（`app/measure/toolkit/memes.py`）结构上抓不到的两类东西：

1. **短梗**（2–3 个 token 的固定搭配）。长梗榜默认 `min_len=5`，2–4 字的
   说法根本进不去；把 `min_len` 降到 3 又会让候选从两百多条暴涨到四千条，
   而且绝大多数是「来我这」「的头发」这种跨词碎片。
2. **纯数字**（666 / 325 / 799）。数字串在 jieba 里是**单 token**，而长梗的
   A2 阶段从 2 个 token 起才产出，所以它们只能靠「整条消息恰好等于它」进候选，
   再被 `len(set(text)) < 3` 那道闸门挡掉。

两个通道都只**产出候选**，不做「这是不是梗」的判定：
用户要的是在取舍页上自己勾（见 docs/UX-UPGRADE-PLAN.md §1.1）。

短梗候选按频率、人数、用法一致性和链接占比筛选。数字串另行计算裸发率。

两者都**不做「梗 / 不是梗」的二分类**，理由见 `memes.py` 顶部关于「梗根」的
负结果：任何基于「上下文多样性」的判据都会把高频虚词排在真梗前面。
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Mapping, Optional, Sequence

from app.measure.toolkit.segment import is_junk_token

#: 数字串：两位以上连续数字。单个数字（「1」「2」这种楼层号/序号）不要。
NUMERIC_RE = re.compile(r"[0-9]{2,}")

#: 只认含中文的短梗：纯英文串（`ok` / `wc`）与符号串交给别的通道。
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


@dataclass(frozen=True, slots=True)
class ShortMemeOptions:
    """短梗通道阈值，可按群聊语料调整。"""

    #: 基础 token 连续跨度的最低消息数（不依赖词频挖掘结果）
    min_freq: int = 12
    #: 至少出现这么多次才当候选
    min_occ: int = 12
    #: 至少这么多人用过
    min_senders: int = 3
    #: 主框架占比下限：用法必须相对固定，否则就是「上下文多」的常用词
    min_frame_share: float = 0.5
    #: 出现在带链接消息里的比例上限（剔掉 URL 碎片）
    max_link_ratio: float = 0.2
    #: 一个跨度最多拼几个 token
    max_span_tokens: int = 3
    #: 输出条数（0 = 不限制）
    top_n: int = 300


@dataclass(frozen=True, slots=True)
class NumericOptions:
    """数字串通道阈值。"""

    #: 至少出现这么多次才进清单（再低的都是价格/日期/URL 参数碎片）
    min_occ: int = 10
    #: 裸发率下限。0 = 全给（107 条），0.10 = 6 条
    min_bare_ratio: float = 0.0
    #: 输出条数（0 = 不限制）
    top_n: int = 200


@dataclass(slots=True)
class ShortMeme:
    """一条短梗候选。"""

    text: str
    occ: int
    senders: int
    #: 出现最多的那个框架的次数 / occ
    frame_share: float
    #: 出现最多的框架，形如 "前一个 token◇后一个 token"（空串表示句首/句尾）
    frame: str
    #: 在不在 jieba 的 49.8 万词里。只是**一列**，不是闸门
    in_dict: bool
    jieba_freq: int
    link_ratio: float
    examples: List[str] = field(default_factory=list)

    def as_dict(self) -> Dict[str, object]:
        return {
            "text": self.text,
            "occ": self.occ,
            "senders": self.senders,
            "frameShare": round(self.frame_share, 3),
            "frame": self.frame,
            "inDict": self.in_dict,
            "jiebaFreq": self.jieba_freq,
            "linkRatio": round(self.link_ratio, 3),
            "examples": list(self.examples),
        }


@dataclass(slots=True)
class NumericString:
    """一个数字串候选。"""

    text: str
    occ: int
    senders: int
    #: 整条消息只有这个数字（不含别的字）的次数
    bare: int
    bare_ratio: float
    examples: List[str] = field(default_factory=list)

    def as_dict(self) -> Dict[str, object]:
        return {
            "text": self.text,
            "occ": self.occ,
            "senders": self.senders,
            "bare": self.bare,
            "bareRatio": round(self.bare_ratio, 3),
            "examples": list(self.examples),
        }


@dataclass(slots=True)
class ShortMemeResult:
    items: List[ShortMeme] = field(default_factory=list)
    stats: Dict[str, int] = field(default_factory=dict)
    candidate_usage: Dict[str, Dict[str, int]] = field(default_factory=dict)
    temporal_evidence: Dict[str, Dict[str, object]] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, object]:
        return {"items": [i.as_dict() for i in self.items], "stats": dict(self.stats)}


@dataclass(slots=True)
class NumericResult:
    items: List[NumericString] = field(default_factory=list)
    stats: Dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, object]:
        return {"items": [i.as_dict() for i in self.items], "stats": dict(self.stats)}


def _candidate_frames(
    tokens: Sequence[str],
    max_span: int,
    wanted: Mapping[str, int],
) -> List[tuple]:
    """按 token 边界列出这条消息里所有「在候选核里」的跨度。

    返回 (文本, 前一个 token, 后一个 token, span 长度)。框架取的是**相邻 token**
    而不是整条消息的前后缀：短梗的搭配性就体现在「前后总是那两个词」上，
    拿整句前后缀当框架会被句首句尾的噪声淹掉（试过，Top 全是虚词）。
    """

    out: List[tuple] = []
    size = len(tokens)
    for start in range(size):
        for span in range(1, max_span + 1):
            end = start + span
            if end > size:
                break
            if is_junk_token(tokens[end - 1]):
                break
            text = "".join(tokens[start:end])
            if text not in wanted:
                continue
            left = "" if start == 0 else tokens[start - 1]
            right = "" if end >= size else tokens[end]
            out.append((text, left, right, span))
    return out


def mine_short_memes(
    texts: Sequence[str],
    tokens_per_text: Sequence[Sequence[str]],
    sender_keys: Sequence[str],
    has_link: Sequence[bool],
    *,
    timestamps_per_text: Optional[Sequence[int]] = None,
    word_freq: Optional[Mapping[str, int]] = None,
    known_words: Optional[Mapping[str, int]] = None,
    options: Optional[ShortMemeOptions] = None,
) -> ShortMemeResult:
    """Find short candidates from baseline spans, independently of word mining.

    Without an explicit candidate kernel, count each span once per message.
    The optional kernel is a low-level caller-supplied restriction, never the
    report's final word frequency. No WordMiner dependency is required.

    texts / tokens_per_text / sender_keys / has_link 必须等长且一一对应
    （都是「有正文的保留消息」，调用方在 pipeline 里一次建好）。

    扫描上限由 max_span_tokens 限定；先按消息计数建立候选核，再累计框架。
    tokens 应保留标点和空白间隔屏障，不能传入已删除停用词后的序列来拼跨度。
    """

    opts = options or ShortMemeOptions()
    known = known_words if known_words is not None else {}
    if not (len(texts) == len(tokens_per_text) == len(sender_keys) == len(has_link)):
        raise ValueError(
            "texts / tokens / sender_keys / has_link 必须等长：%d / %d / %d / %d"
            % (len(texts), len(tokens_per_text), len(sender_keys), len(has_link))
        )
    if timestamps_per_text is not None and len(timestamps_per_text) != len(texts):
        raise ValueError("timestamps_per_text must align with texts")

    wanted: Dict[str, int] = {
        word: freq
        for word, freq in (word_freq or {}).items()
        if freq >= opts.min_freq and not is_junk_token(word)
    }
    if word_freq is None:
        spans = Counter()
        for tokens in tokens_per_text:
            seen = set()
            for start in range(len(tokens)):
                for width in range(1, min(opts.max_span_tokens, len(tokens) - start) + 1):
                    if is_junk_token(tokens[start + width - 1]):
                        break
                    phrase = "".join(tokens[start:start + width])
                    if phrase and not is_junk_token(phrase):
                        seen.add(phrase)
            spans.update(seen)
        wanted = {text: count for text, count in spans.items() if count >= opts.min_freq}

    occ: Counter = Counter()
    senders: Dict[str, set] = defaultdict(set)
    sender_counts: Dict[str, Counter] = defaultdict(Counter)
    frames: Dict[str, Counter] = defaultdict(Counter)
    links: Counter = Counter()
    samples: Dict[str, List[str]] = defaultdict(list)

    for index, tokens in enumerate(tokens_per_text):
        key = sender_keys[index]
        link = bool(has_link[index])
        text = texts[index]
        seen = set()
        for span_text, left, right, _span in _candidate_frames(tokens, opts.max_span_tokens, wanted):
            if span_text in seen:
                continue
            seen.add(span_text)
            occ[span_text] += 1
            senders[span_text].add(key)
            sender_counts[span_text][key] += 1
            frames[span_text][(left, right)] += 1
            if link:
                links[span_text] += 1
            bucket = samples[span_text]
            if len(bucket) < 2:
                bucket.append(text[:80])

    items: List[ShortMeme] = []
    scanned = 0
    for text, count in occ.items():
        scanned += 1
        if count < opts.min_occ:
            continue
        people = len(senders[text])
        if people < opts.min_senders:
            continue
        if not CJK_RE.search(text):
            continue
        frame, frame_hits = frames[text].most_common(1)[0]
        share = frame_hits / count
        if share < opts.min_frame_share:
            continue
        link_ratio = links[text] / count
        if link_ratio >= opts.max_link_ratio:
            continue
        items.append(
            ShortMeme(
                text=text,
                occ=count,
                senders=people,
                frame_share=share,
                frame="%s◇%s" % (frame[0], frame[1]),
                in_dict=text in known,
                jieba_freq=int(known.get(text, 0)),
                link_ratio=link_ratio,
                examples=list(samples[text]),
            )
        )

    items.sort(key=lambda item: (-item.occ, -item.frame_share, item.text))
    total = len(items)
    if opts.top_n > 0:
        items = items[: opts.top_n]
    usage: Dict[str, Dict[str, int]] = {}
    temporal: Dict[str, Dict[str, object]] = {}
    kept = {item.text for item in items}
    if timestamps_per_text is not None and kept:
        observations: Dict[str, List[tuple]] = defaultdict(list)
        wanted_kept = {text: 1 for text in kept}
        for index, tokens in enumerate(tokens_per_text):
            matched = set()
            for phrase, _left, _right, _span in _candidate_frames(tokens, opts.max_span_tokens, wanted_kept):
                if phrase in kept and phrase not in matched:
                    matched.add(phrase)
                    observations[phrase].append((sender_keys[index], timestamps_per_text[index]))
        for phrase in kept:
            rows = observations.get(phrase, ())
            sender_count = Counter(sender for sender, _ts in rows)
            usage[phrase] = dict(sender_count)
            stamps = sorted(ts for _sender, ts in rows)
            bursts = 1 + sum(b - a > 6 * 3_600_000 for a, b in zip(stamps, stamps[1:])) if stamps else 0
            burst_sizes = [1] if stamps else []
            for a, b in zip(stamps, stamps[1:]):
                if b - a > 6 * 3_600_000:
                    burst_sizes.append(1)
                else:
                    burst_sizes[-1] += 1
            days = len({(ts + 8 * 3_600_000) // 86_400_000 for ts in stamps})
            total_hits = len(rows)
            top_share = max(sender_count.values()) / total_hits if total_hits else 1.0
            burst_share = max(burst_sizes) / total_hits if total_hits else 1.0
            verdict = "梗" if (len(sender_count) >= 4 and days >= 3 and bursts >= 3
                               and top_share <= 0.5 and burst_share <= 0.6) else "通用短语"
            temporal[phrase] = dict(verdict=verdict, days=days,
                                    top_share=round(top_share, 3),
                                    burst_share=round(burst_share, 3),
                                    reuse_episodes=bursts)
    return ShortMemeResult(
        items=items,
        stats={
            "texts": len(texts),
            "vocabulary": len(wanted),
            "scannedSpans": scanned,
            "passed": total,
            "kept": len(items),
            "inDict": sum(1 for item in items if item.in_dict),
        },
        candidate_usage=usage or {text: dict(sender_counts[text]) for text in kept},
        temporal_evidence=temporal,
    )


def mine_numeric_strings(
    texts: Sequence[str],
    sender_keys: Sequence[str],
    *,
    options: Optional[NumericOptions] = None,
) -> NumericResult:
    """数字串通道：把 2 位以上、出现够多次的数字串全列出来，不做判定。

    「裸发率」表示由该数字单独构成的消息所占比例，供手工判断候选。
    """

    opts = options or NumericOptions()
    if len(texts) != len(sender_keys):
        raise ValueError("texts 与 sender_keys 必须等长：%d != %d" % (len(texts), len(sender_keys)))

    occ: Counter = Counter()
    bare: Counter = Counter()
    senders: Dict[str, set] = defaultdict(set)
    samples: Dict[str, List[str]] = defaultdict(list)

    for index, text in enumerate(texts):
        numbers = set(NUMERIC_RE.findall(text))
        if not numbers:
            continue
        key = sender_keys[index]
        stripped = text.strip()
        for number in numbers:
            occ[number] += 1
            senders[number].add(key)
            if stripped == number:
                bare[number] += 1
            bucket = samples[number]
            if len(bucket) < 2:
                bucket.append(stripped[:80])

    items: List[NumericString] = []
    for number, count in occ.items():
        if count < opts.min_occ:
            continue
        ratio = bare[number] / count
        if ratio < opts.min_bare_ratio:
            continue
        items.append(
            NumericString(
                text=number,
                occ=count,
                senders=len(senders[number]),
                bare=bare[number],
                bare_ratio=ratio,
                examples=list(samples[number]),
            )
        )

    items.sort(key=lambda item: (-item.bare_ratio, -item.occ, item.text))
    total = len(items)
    if opts.top_n > 0:
        items = items[: opts.top_n]
    return NumericResult(
        items=items,
        stats={
            "texts": len(texts),
            "distinct": len(occ),
            "passed": total,
            "kept": len(items),
        },
    )
