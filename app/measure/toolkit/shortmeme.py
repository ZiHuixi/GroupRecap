# -*- coding: utf-8 -*-
"""短梗通道与数字串通道。

这两个通道解决的是长梗挖掘（`app/measure/toolkit/memes.py`）结构上抓不到的两类东西：

1. **短梗**（少量连续 token 的固定搭配）。长梗榜默认 `min_len=5`，2–4 字的
   说法根本进不去；把 `min_len` 降到 3 又会让候选从两百多条暴涨到四千条，
   而且绝大多数是「来我这」「的头发」这种跨词碎片。
2. **纯数字**（666 / 325 / 799）。数字串在 jieba 里是**单 token**，而长梗的
   A2 阶段从 2 个 token 起才产出，所以它们只能靠「整条消息恰好等于它」进候选，
   再被 `len(set(text)) < 3` 那道闸门挡掉。

两个通道都只**产出候选**，不做「这是不是梗」的判定：
用户要的是在取舍页上自己勾（见 docs/UX-UPGRADE-PLAN.md §1.1）。

候选仅供 recap 挖掘与人工取舍，不代表自动判定“是梗”。短表达变体在候选挖掘阶段按消息并集合并：同一消息写出核心形式和轻后缀形式时只贡献一次，保留各字面变体的独立消息数用于解释。变体关系只覆盖少量语气词和笑声尾缀，不做任意相似串聚类。

跨度、频次、人数、框架占比与链接率均可配置。**「不在 jieba 词典」只标一列，不当硬闸门**；常见说法与群内黑话都可能值得进入候选。

两者都**不做「梗 / 不是梗」的二分类**，理由见 `memes.py` 顶部关于「梗根」的
负结果：任何基于「上下文多样性」的判据都会把高频虚词排在真梗前面。
"""

from __future__ import annotations
from itertools import repeat
from functools import lru_cache

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from typing import Dict, List, Mapping, Optional, Sequence

from app.measure.toolkit.segment import is_junk_token
from ..datasets.frozen import freeze_pairs,freeze_positions
from ...infra.performance import timed, span
from .meme_storage import SHORT_WORKSPACE, external_short_working_sets
from .short_storage import ShortDocuments, ShortPeople

#: 数字串：两位以上连续数字。单个数字（「1」「2」这种楼层号/序号）不要。
NUMERIC_RE = re.compile(r"[0-9]{2,}")

#: 只认含中文的短梗：纯英文串（`ok` / `wc`）与符号串交给别的通道。
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
LIGHT_SUFFIXES = (
    "了哈哈", "哈哈哈", "哈哈", "我了", "我啊", "我呀",
    "了呀", "了啊", "了呢", "了吧", "了哦", "了", "啊", "呀", "呢", "吧", "哦",
    "耶", "啦", "哈",
)


def _checked_rows(rows):
    from ..artifacts import CURRENT_BUILD
    build = CURRENT_BUILD.get()
    for index, row in enumerate(rows):
        if index % 256 == 0 and build and build[0].should_stop():
            raise InterruptedError()
        yield row


def _phase_rows(name, rows):
    """Include loop work in the phase while checking cancellation regularly."""
    with span('short', name):
        yield from _checked_rows(rows)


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
    #: 短文本在中文分词下可能切成多个 token（如「笑死我了」），保留足够跨度。
    max_span_tokens: int = 4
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
    variants: List[Dict[str, object]] = field(default_factory=list)
    boundary_completion: Optional[Dict[str, object]] = None

    def as_dict(self) -> Dict[str, object]:
        data = {
            "text": self.text,
            "occ": self.occ,
            "senders": self.senders,
            "frameShare": round(self.frame_share, 3),
            "frame": self.frame,
            "inDict": self.in_dict,
            "jiebaFreq": self.jieba_freq,
            "linkRatio": round(self.link_ratio, 3),
            "examples": list(self.examples),
            "variants": list(self.variants),
        }
        if self.boundary_completion:
            data["boundaryCompletion"] = dict(self.boundary_completion)
        return data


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
    _candidate_evidence: Dict = field(default_factory=dict, repr=False)
    _source_documents: Dict = field(default_factory=dict, repr=False)
    _options: Optional[ShortMemeOptions] = None
    _excluded_texts: tuple = ()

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
    *,
    positions: bool = False,
) -> List[tuple]:
    """按 token 边界列出这条消息里所有「在候选核里」的跨度。

    返回 (文本, 前一个 token, 后一个 token, span 长度)。框架取的是**相邻 token**
    而不是整条消息的前后缀：短梗的搭配性就体现在「前后总是那两个词」上，
    拿整句前后缀当框架会被句首句尾的噪声淹掉（试过，Top 全是虚词）。
    """

    return _scan_frames(tokens, max_span, wanted, positions=positions)


def _scan_frames(tokens, max_span, wanted, *, positions=False, prefixes=None, junk=is_junk_token):
    """Walk each token span once, stopping as soon as no candidate can extend it."""
    out = []
    size = len(tokens)
    barriers = [junk(token) for token in tokens]
    for start in range(size):
        text = ""
        for end in range(start + 1, min(size, start + max_span) + 1):
            if barriers[end - 1]:
                break
            text += tokens[end - 1]
            if prefixes is not None and text not in prefixes:
                break
            if len(text) < 2 or text not in wanted:
                continue
            left = "" if start == 0 else tokens[start - 1]
            right = "" if end >= size else tokens[end]
            row = (text, left, right, end - start)
            out.append((*row, start, end) if positions else row)
    return out


class _FrameMatcher:
    """A phase-local candidate index with bounded reusable token classifications."""
    def __init__(self, wanted, max_span):
        self.wanted, self.max_span = wanted, max_span
        self.prefixes = {text[:end] for text in wanted for end in range(1, len(text) + 1)}
        self.junk = lru_cache(maxsize=16384)(is_junk_token)

    def __call__(self, tokens, *, positions=False):
        return _scan_frames(tokens, self.max_span, self.wanted, positions=positions,
                            prefixes=self.prefixes, junk=self.junk)


def _reuse_token_rows(project):
    """Reuse immutable phase results without retaining long messages."""
    cached = lru_cache(maxsize=32768)(project)

    def rows(tokens):
        if len(tokens) <= 16 and sum(map(len, tokens)) <= 256:
            return cached(tuple(tokens))
        return project(tokens)

    return rows


def _family_core(text: str) -> Optional[str]:
    """Strip one known light suffix while preserving a multi-character core."""
    for suffix in LIGHT_SUFFIXES:
        if text.endswith(suffix) and len(text) - len(suffix) >= 2:
            return text[:-len(suffix)]
    # In hyperbolic expressions such as "笑死我", the first-person object is
    # optional; keep this narrow to avoid merging arbitrary "X我" phrases.
    if text.endswith("我") and text[:-1].endswith("死") and len(text) >= 3:
        return text[:-1]
    return None


@lru_cache(maxsize=2)
def _neighbor_patterns(limit):
    chars = r"[\u4e00-\u9fffA-Za-z0-9_]{1,%d}" % limit
    return re.compile(chars + '$'), re.compile(chars)


def _neighbor_chars(tokens, start, end, limit=4, *, junk=is_junk_token):
    """Bounded literal neighbors, without crossing punctuation or removed gaps."""
    left, right = "", ""
    for index in range(start - 1, -1, -1):
        token = tokens[index]
        if junk(token):
            break
        left = token + left
        if len(left) >= limit:
            break
    for index in range(end, len(tokens)):
        token = tokens[index]
        if junk(token):
            break
        right += token
        if len(right) >= limit:
            break
    left_pattern, right_pattern = _neighbor_patterns(limit)
    left_match = left_pattern.search(left)
    right_match = right_pattern.match(right)
    return (left_match.group() if left_match else "",
            right_match.group() if right_match else "")


def _boundary_rows(tokens, matcher, variant_owner):
    contexts = defaultdict(list)
    accepted = defaultdict(list)
    for variant, _l, _r, _width, start, end in sorted(
            matcher(tokens, positions=True), key=lambda row: -row[3]):
        phrase = variant_owner[variant]
        if any(low <= start and end <= high for low, high in accepted[phrase]):
            continue
        accepted[phrase].append((start, end))
        # One extra character distinguishes complete edges from truncation.
        left, right = _neighbor_chars(tokens, start, end, limit=5, junk=matcher.junk)
        contexts[phrase].append((left[::-1], right))
    result = []
    for phrase, rows in contexts.items():
        # A bare use in the same message prevents extending that boundary.
        common = []
        for side in (0, 1):
            shortest = min((row[side] for row in rows), key=len)
            size = 0
            for offset, char in enumerate(shortest):
                if any(row[side][offset] != char for row in rows):
                    break
                size += 1
            common.append(shortest[:size])
        result.append((phrase, tuple(rows), tuple(common)))
    return tuple(result)


@timed('short', 'boundaries')
def _complete_boundaries(items, tokens_per_text, opts, known, *, sender_keys=None, has_link=None):
    """Close strongly dependent fragment boundaries using observed characters.

    A 90% dependency completes the whole expression. A majority dependency
    with enough independent messages also proposes its completed branch;
    positional recounting then preserves any eligible unextended remainder.
    This is a general boundary test, independent of known expressions.
    Families preserve optional endings while completing a shared outer edge.
    Completion is bounded to four characters and a 12-character result.
    """
    eligible = {item.text: item for item in items
                if item.occ >= max(6, opts.min_occ)
                and len(item.text) < 12}
    variant_owner = {variant['text']: item.text for item in eligible.values()
                     for variant in item.variants}
    neighbors = defaultdict(Counter)
    message_contexts = defaultdict(Counter)
    context_senders = defaultdict(lambda: defaultdict(set))
    context_links = defaultdict(Counter)
    keys = sender_keys if sender_keys is not None else repeat(None)
    flags = has_link if has_link is not None else repeat(None)
    matcher = _FrameMatcher(variant_owner, opts.max_span_tokens)
    boundary_rows = _reuse_token_rows(lambda tokens: _boundary_rows(tokens, matcher, variant_owner))
    for tokens, sender, linked in _checked_rows(zip(tokens_per_text, keys, flags)):
        for phrase, rows, common in boundary_rows(tokens):
            message_contexts[phrase][rows] += 1
            neighbors[phrase][common] += 1
            if sender_keys is not None:
                context_senders[phrase][common].add(sender)
            if has_link is not None:
                context_links[phrase][common] += bool(linked)
    del boundary_rows
    completions = {}
    rejected = set()
    branches = []
    for phrase, item in eligible.items():
        rows = neighbors[phrase]
        choices = []
        branch_choices = []
        for side in (0, 1):
            prefixes = Counter()
            for context, n in rows.items():
                for size in range(1, min(len(context[side]), 12 - len(phrase), 4) + 1):
                    prefixes[context[side][:size]] += n
            viable = [text for text, n in prefixes.items()
                      if n >= opts.min_occ and n / item.occ >= 0.9]
            choices.append(max(viable, key=lambda text: (len(text), prefixes[text], text),
                               default=""))
            branch_choices.append(max(
                (text for text, n in prefixes.items()
                 if n >= opts.min_occ and n / item.occ >= .5),
                key=lambda text: (prefixes[text], len(text), text), default=""))
        left_rev, right = choices
        is_branch = not (left_rev or right)
        if is_branch:
            # One major branch per candidate bounds the extra work and avoids
            # turning arbitrary variable contexts into a second n-gram miner.
            side = max(range(2), key=lambda side: sum(
                n for ctx, n in rows.items()
                if branch_choices[side] and ctx[side].startswith(branch_choices[side])))
            choices = ["", ""]
            choices[side] = branch_choices[side]
            left_rev, right = choices
        if not (left_rev or right):
            continue
        if len(left_rev) + len(right) > min(4, 12 - len(phrase)):
            # Prefer the stronger side when the combined extension exceeds bounds.
            left_share = sum(n for ctx, n in rows.items() if ctx[0].startswith(left_rev))
            right_share = sum(n for ctx, n in rows.items() if ctx[1].startswith(right))
            if right_share >= left_share:
                left_rev = ""
            else:
                right = ""
        support = sum(n for ctx, n in rows.items()
                      if ctx[0].startswith(left_rev) and ctx[1].startswith(right))
        if support < opts.min_occ or support / item.occ < (.5 if is_branch else .9):
            continue
        admitted_contexts = [ctx for ctx in rows
                             if ctx[0].startswith(left_rev) and ctx[1].startswith(right)]
        if is_branch:
            if (sender_keys is not None and len(set().union(*(
                    context_senders[phrase][ctx] for ctx in admitted_contexts))) < opts.min_senders):
                continue
            if (has_link is not None and sum(context_links[phrase][ctx] for ctx in admitted_contexts)
                    / support >= opts.max_link_ratio):
                continue
        # A completed form is still a fragment when at least half of its
        # admitted supporting messages require the same next literal character.
        # Count each character once per message over all of its occurrences;
        # punctuation and natural edges are not a shared empty-character vote.
        residuals = [Counter(), Counter()]
        for contexts, n in message_contexts[phrase].items():
            if not all(before.startswith(left_rev) and after.startswith(right)
                       for before, after in contexts):
                continue
            for side, extension in enumerate((left_rev, right)):
                chars = {context[side][len(extension):len(extension) + 1] for context in contexts}
                residuals[side].update({char: n for char in chars if char})
        if any(max(counts.values(), default=0) / support >= .5 for counts in residuals):
            if not is_branch:
                rejected.add(id(item))
            continue
        left = left_rev[::-1]
        completed = left + phrase + right
        if is_branch:
            item = replace(item, examples=list(item.examples), variants=list(item.variants))
            branches.append(item)
        item.boundary_completion = dict(source=phrase, left=left, right=right,
                                        share=round(support / item.occ, 3))
        item.text = completed
        item.in_dict = completed in known
        item.jieba_freq = int(known.get(completed, 0))
        original_variants = item.variants
        item.variants = [{"text": left + variant['text'] + right, "count": variant['count']}
                         for variant in original_variants]
        for variant in original_variants:
            completions.setdefault(variant['text'], []).append(
                (left + variant['text'] + right, left, right))
    # Falling back to the original dependent fragment would undo the boundary
    # check; preserve neither that fragment nor an artificially truncated form.
    items[:] = [item for item in items if id(item) not in rejected]
    items.extend(branches)
    return completions


def _expression_frames(tokens, opts, owners, completions, wanted=None, matcher=None):
    """Keep original token anchors while allowing a completed edge inside a token."""
    if wanted is None:
        wanted = dict.fromkeys(owners, 1)
        wanted.update(dict.fromkeys(completions, 1))
    offsets = [0]
    for token in tokens:
        offsets.append(offsets[-1] + max(1, len(token)))
    out = []
    matches = (matcher(tokens, positions=True) if matcher is not None else
               _candidate_frames(tokens, opts.max_span_tokens, wanted, positions=True))
    for phrase, left, right, _width, start, end in matches:
        low, high = offsets[start], offsets[end]
        if phrase in owners:
            out.append((phrase, left, right, high - low, low, high))
        proposals = completions.get(phrase, ())
        if proposals and isinstance(proposals[0], str):
            proposals = (proposals,)  # Compatibility for direct low-level callers.
        for completed, prefix, suffix in proposals:
            if completed not in owners:
                continue
            completed_low, completed_high = low, high
            completed_left, completed_right = left, right
            before, after = _neighbor_chars(tokens, start, end,
                                           junk=matcher.junk if matcher is not None else is_junk_token)
            if not before.endswith(prefix) or not after.startswith(suffix):
                continue
            completed_low -= len(prefix)
            completed_high += len(suffix)
            remaining = len(prefix)
            token_index = start - 1
            while remaining and token_index >= 0:
                token = tokens[token_index]
                if remaining < len(token):
                    completed_left = token[:-remaining]
                    break
                remaining -= len(token)
                token_index -= 1
                completed_left = tokens[token_index] if token_index >= 0 else ""
            remaining = len(suffix)
            token_index = end
            while remaining and token_index < len(tokens):
                token = tokens[token_index]
                if remaining < len(token):
                    completed_right = token[remaining:]
                    break
                remaining -= len(token)
                token_index += 1
                completed_right = tokens[token_index] if token_index < len(tokens) else ""
            out.append((completed, completed_left, completed_right,
                        completed_high - completed_low, completed_low, completed_high))
    return out


def _independent_rows(tokens, opts, owners, completions, wanted, matcher, max_width):
    matches = _expression_frames(tokens, opts, owners, completions, wanted, matcher)
    surviving = defaultdict(list)
    covering = defaultdict(list)
    for row in sorted(matches, key=lambda row: -row[3]):
        phrase, _left, _right, _span, start, end = row
        owner = owners[phrase]
        if any(other != owner and end <= high
               for low in range(max(0, end - max_width), start + 1)
               for high, other in covering.get(low, ())):
            continue
        surviving[owner].append(row)
        covering[start].append((end, owner))
    return tuple((owner, tuple(rows), frozenset(row[0] for row in rows),
                  max(rows, key=lambda row: (row[3], len(row[0]), row[0]))[1:3])
                 for owner, rows in surviving.items())


@timed('short', 'independent_support')
def _independent_support(items, tokens_per_text, sender_keys, has_link, texts, opts,
                         completions=None, evidence=None):
    """Recount shortlisted expressions after removing covered internal spans.

    Coverage is positional, not merely a substring relation: a separate use of
    the fragment in the same message still counts. Family spellings share one
    owner, so their overlapping spans continue to contribute once per message.
    Only admitted expressions can cover fragments; arbitrary longer n-grams
    cannot erase a short expression's evidence.
    """
    owners = {v["text"]: item.text for item in items for v in item.variants}
    completions = completions or {}
    wanted = dict.fromkeys(owners, 1)
    wanted.update(dict.fromkeys(completions, 1))
    max_width = max((len(phrase) for phrase in owners), default=1)
    workspace = SHORT_WORKSPACE.get()
    support = workspace.table(vectors=True) if workspace else defaultdict(list)
    counts = defaultdict(Counter)
    frames = defaultdict(Counter)
    people, links, examples = ShortPeople(workspace), Counter(), defaultdict(list)
    matcher = _FrameMatcher(wanted, opts.max_span_tokens)
    independent_rows = _reuse_token_rows(lambda tokens: _independent_rows(
        tokens, opts, owners, completions, wanted, matcher, max_width))
    for index, (tokens, text, sender, linked) in enumerate(_checked_rows(
            zip(tokens_per_text, texts, sender_keys, has_link))):
        boundaries = None
        for owner, rows, spellings, frame in independent_rows(tokens):
            support[owner].append(index)
            people.add(owner, sender)
            links[owner] += bool(linked)
            if len(examples[owner]) < 2:
                examples[owner].append(text[:80])
            counts[owner].update(spellings)
            frames[owner][frame] += 1
            if evidence is not None:
                # Frame offsets use a virtual one-character gap barrier. Map
                # tokens back to actual source offsets before exporting them.
                if boundaries is None:
                    boundaries, virtual, cursor = {}, 0, 0
                    for token in tokens:
                        if not token:
                            virtual += 1
                            continue
                        low = text.find(token, cursor)
                        if low < 0:
                            boundaries.clear()
                            break
                        boundaries.update((virtual + offset, low + offset)
                                          for offset in range(len(token) + 1))
                        cursor = low + len(token)
                        virtual += len(token)
                admitted = []
                for phrase, left, right, _width, low, high in rows:
                    start, end = boundaries.get(low), boundaries.get(high)
                    if start is not None and end is not None and text[start:end] == phrase:
                        admitted.append(dict(text=phrase, span=(start, end), left=left, right=right))
                if admitted:
                    evidence.setdefault(owner, {})[index] = admitted
    del independent_rows

    kept = []
    for item in items:
        indices = support[item.text]
        person_count = people.count(item.text)
        if len(indices) < opts.min_occ or person_count < opts.min_senders:
            continue
        frame, hits = frames[item.text].most_common(1)[0]
        share = hits / len(indices)
        link_ratio = links[item.text] / len(indices)
        if ((share < opts.min_frame_share and not item.boundary_completion)
                or link_ratio >= opts.max_link_ratio):
            continue
        item.occ = len(indices)
        item.senders = person_count
        item.frame_share = share
        item.frame = "%s◇%s" % frame
        item.link_ratio = link_ratio
        item.examples = list(dict.fromkeys(examples[item.text]))
        item.variants = [{"text": text, "count": n} for text, n in sorted(
            counts[item.text].items(), key=lambda row: (-row[1], row[0]))]
        kept.append(item)
    return kept, support


@external_short_working_sets
def mine_short_memes(
    texts: Sequence[str],
    tokens_per_text: Sequence[Sequence[str]],
    sender_keys: Sequence[str],
    has_link: Sequence[bool],
    *,
    timestamps_per_text: Optional[Sequence[int]] = None,
    source_indices: Optional[Sequence[int]] = None,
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
    source_indices 将文本序号映射到包含无正文消息的保留序号，供证据查询使用。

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
    if source_indices is not None and len(source_indices) != len(texts):
        raise ValueError("source_indices must align with texts")

    wanted: Dict[str, int] = {
        word: freq
        for word, freq in (word_freq or {}).items()
        if freq >= opts.min_freq and len(word) >= 2 and not is_junk_token(word)
    }
    if word_freq is None:
        spans = Counter()
        junk = lru_cache(maxsize=16384)(is_junk_token)
        for tokens in _phase_rows('candidate_spans', tokens_per_text):
            seen = set()
            barriers = [junk(token) for token in tokens]
            for start in range(len(tokens)):
                phrase = ""
                for width in range(1, min(opts.max_span_tokens, len(tokens) - start) + 1):
                    if barriers[start + width - 1]:
                        break
                    phrase += tokens[start + width - 1]
                    # Every admitted token already contains a meaningful
                    # character or emoji; concatenation cannot become junk.
                    seen.add(phrase)
            spans.update(seen)
        family_pairs = {
            (core, text) for text, count in spans.items()
            if count >= 2 and (core := _family_core(text)) in spans and spans[core] >= 2
        }
        family_members = {text for pair in family_pairs for text in pair}
        wanted = {text: count for text, count in spans.items()
                  if count >= opts.min_freq or text in family_members}
        del spans, family_pairs, family_members, junk

    vocabulary = len(wanted)
    possible_cores = {_family_core(text) for text in wanted}
    family_related = {text for text in wanted
                      if _family_core(text) is not None or text in possible_cores}
    del possible_cores

    occ: Counter = Counter()
    senders: Dict[str, set] = defaultdict(set)
    frames: Dict[str, Counter] = defaultdict(Counter)
    links: Counter = Counter()
    samples: Dict[str, List[str]] = defaultdict(list)
    workspace = SHORT_WORKSPACE.get()
    documents = ShortDocuments(workspace, texts, sender_keys, has_link, timestamps_per_text)
    message_frames = workspace.table() if workspace else defaultdict(dict)

    stamps = timestamps_per_text if timestamps_per_text is not None else repeat(0)
    matcher = _FrameMatcher(wanted, opts.max_span_tokens)
    for index, (tokens,key,linked,text,stamp) in enumerate(_phase_rows('frames', zip(tokens_per_text,sender_keys,has_link,texts,stamps))):
        documents.append(index, key, linked, text, stamp)
        link = bool(linked)
        seen = set()
        for span_text, left, right, width in matcher(tokens):
            if span_text in seen:
                continue
            seen.add(span_text)
            occ[span_text] += 1
            senders[span_text].add(key)
            frames[span_text][(left, right)] += 1
            if span_text in family_related:
                message_frames[span_text][index] = (left, right, width)
            if link:
                links[span_text] += 1
            bucket = samples[span_text]
            if len(bucket) < 2:
                bucket.append(text[:80])
    del matcher, wanted, family_related

    # Aggregate light suffix variants from per-message evidence before applying
    # frequency, sender, and frame gates. Each message contributes at most once
    # to a family even if it contains several of its spellings.
    parent = {text: text for text in occ}

    def find(text):
        while parent[text] != text:
            parent[text] = parent[parent[text]]
            text = parent[text]
        return text

    for text in occ:
        core = _family_core(text)
        if core is not None and core in occ:
            parent[find(text)] = find(core)
    grouped: Dict[str, set] = defaultdict(set)
    for text in occ:
        grouped[find(text)].add(text)

    items: List[ShortMeme] = []
    scanned = len(grouped)
    for group_key, variants in _phase_rows('families', grouped.items()):
        if not CJK_RE.search(group_key):
            continue
        group_frames = Counter()
        is_family = len(variants) > 1
        matched_indices = (set().union(*(message_frames[text].keys() for text in variants))
                           if is_family else set())
        if is_family:
            count = len(matched_indices)
            group_senders = set().union(*(senders[text] for text in variants))
            people = len(group_senders)
            # These exact union gates do not need frames, bodies or timestamps.
            # Rare suffix families otherwise reread all support only to fail
            # the same thresholds immediately afterwards.
            if count < opts.min_occ or people < opts.min_senders:
                continue
            group_links = 0
            group_examples = []
            for (index,sender,linked,body,_stamp), observed in documents.family_rows(message_frames, variants, matched_indices):
                # Prefer the widest observed spelling so an optional suffix is
                # not mistaken for a changing right-hand frame.
                chosen = max(observed, key=lambda text: (
                    observed[text][2], occ[text], text))
                left, right, _span = observed[chosen]
                group_frames[(left, right)] += 1
                group_links += bool(linked)
                if len(group_examples) < 2 and body[:80] not in group_examples:
                    group_examples.append(body[:80])
        else:
            text = next(iter(variants))
            count = occ[text]
            people = len(senders[text])
            group_frames = frames[text]
            group_links = links[text]
            group_examples = samples[text]
        if count < opts.min_occ or people < opts.min_senders:
            continue
        frame, frame_hits = group_frames.most_common(1)[0]
        share = frame_hits / count
        if share < opts.min_frame_share:
            continue
        link_ratio = group_links / count
        if link_ratio >= opts.max_link_ratio:
            continue
        variant_counts = sorted(((text, occ[text]) for text in variants),
                                key=lambda row: (-row[1], row[0]))
        representative = variant_counts[0][0]
        items.append(ShortMeme(
            text=representative,
            occ=count,
            senders=people,
            frame_share=share,
            frame="%s◇%s" % (frame[0], frame[1]),
            in_dict=representative in known,
            jieba_freq=int(known.get(representative, 0)),
            link_ratio=link_ratio,
            examples=group_examples,
            variants=[{"text": text, "count": n} for text, n in variant_counts],
        ))

    # The following passes use admitted candidates only. Release the much
    # larger discovery vocabulary and its frames before allocating contexts.
    del senders, frames, links, samples, grouped, message_frames
    completions = (_complete_boundaries(items, tokens_per_text, opts, known,
                                       sender_keys=sender_keys, has_link=has_link)
                   if word_freq is None else {})
    # Multiple initial fragments can converge on the same completed expression.
    unique_items = {}
    family_terms = {}
    for item in sorted(items, key=lambda item: (bool(item.boundary_completion), -len(item.variants), -item.occ)):
        if len(item.variants) > 1:
            for variant in item.variants:
                family_terms.setdefault(variant['text'], item.text)
    for item in sorted(items, key=lambda item: (-len(item.variants), -item.occ, item.text)):
        if item.text in family_terms and family_terms[item.text] != item.text:
            continue
        unique_items.setdefault(item.text, item)
    admitted_evidence = workspace.table() if workspace else {}
    items, independent_support = _independent_support(
        list(unique_items.values()), tokens_per_text, sender_keys, has_link, texts, opts,
        completions, admitted_evidence)
    items.sort(key=lambda item: (-item.occ, -item.frame_share, item.text))
    total = len(items)
    if opts.top_n > 0:
        items = items[: opts.top_n]
    usage: Dict[str, Dict[str, int]] = {}
    temporal: Dict[str, Dict[str, object]] = {}
    kept = {item.text for item in items}
    if timestamps_per_text is not None and kept:
        for phrase in _phase_rows('temporal', kept):
            rows = [(sender, stamp) for _index,sender,_link,_body,stamp
                    in documents.rows(independent_support[phrase], bodies=False)]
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
    if workspace:
        workspace.db.execute('CREATE TEMP TABLE kept_owners(owner TEXT PRIMARY KEY)')
        workspace.db.executemany('INSERT INTO kept_owners VALUES(?)',((name,) for name in kept))
        document_indices = (row[0] for row in workspace.db.execute('''SELECT DISTINCT n.key FROM nested n
            JOIN kept_owners k ON k.owner=n.owner WHERE n.space=? ORDER BY n.key''',(admitted_evidence.space,)))
    else:
        document_indices = {index for name in kept for index in admitted_evidence.get(name, ())}
    source_index = source_indices.__getitem__ if source_indices is not None else int
    with span('short', 'seal_positions'):
        candidate_evidence = freeze_pairs(
            (name, freeze_positions((source_index(index), rows) for index, rows in positions.items()))
            for name, positions in admitted_evidence.items() if name in kept)
    with span('short', 'seal_documents'):
        source_documents = freeze_pairs(
            (source, dict(message=source, body=body, sender=sender, ts=stamp, link=bool(linked)))
            for index, sender, linked, body, stamp in documents.rows(document_indices)
            for source in (source_index(index),))
    return ShortMemeResult(
        items=items,
        stats={
            "texts": len(texts),
            "vocabulary": vocabulary,
            "scannedSpans": scanned,
            "passed": total,
            "kept": len(items),
            "inDict": sum(1 for item in items if item.in_dict),
        },
        candidate_usage=usage or {item.text: dict(Counter(
            sender for _index,sender,_link,_body,_stamp in documents.rows(independent_support[item.text], bodies=False))) for item in items},
        temporal_evidence=temporal,
        _candidate_evidence=candidate_evidence,
        _source_documents=source_documents,
        _options=opts,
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
