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
from itertools import count as count_from_zero, repeat
from functools import lru_cache

import re
from collections import Counter, defaultdict, OrderedDict
from array import array
from dataclasses import dataclass, field, replace
from typing import Dict, List, Mapping, Optional, Sequence

from app.measure.toolkit.segment import is_junk_token
from ...infra.performance import timed, span
from ..artifacts import aligned_columns
from .meme_storage import SHORT_WORKSPACE, external_short_working_sets
from .short_storage import ShortDocuments, ShortEvidence, ShortFamilyFrames, ShortSupport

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
        text = tokens[start]
        if barriers[start] or (prefixes is not None and text not in prefixes):
            continue
        left = "" if start == 0 else tokens[start - 1]
        end, limit = start + 1, min(size, start + max_span)
        while end <= limit:
            if len(text) >= 2 and text in wanted:
                right = "" if end == size else tokens[end]
                row = (text, left, right, end - start)
                out.append((*row, start, end) if positions else row)
            if end == limit or barriers[end]:
                break
            text += tokens[end]
            if prefixes is not None and text not in prefixes:
                break
            end += 1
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


def _count_document_spans(tokens_per_text, maximum):
    junk = lru_cache(maxsize=16384)(is_junk_token)
    spans, pending = Counter(), OrderedDict()

    def add(tokens, weight):
        seen = set()
        barriers = [junk(token) for token in tokens]
        size = len(tokens)
        for start in range(size):
            phrase = ""
            for end in range(start, min(size, start + maximum)):
                if barriers[end]:
                    break
                phrase += tokens[end]
                seen.add(phrase)
        for phrase in seen:
            spans[phrase] += weight

    from ..artifacts import ColumnSequence
    from ..datasets.lexical_rows import LexicalRows
    if (isinstance(tokens_per_text, ColumnSequence) and tokens_per_text.column == 6
            and isinstance(tokens_per_text.rows, LexicalRows)):
        for _, tokens, weight in _phase_rows('candidate_spans', tokens_per_text.rows.token_weights('bounded')):
            add(tokens, weight)
        return spans

    for tokens in _phase_rows('candidate_spans', tokens_per_text):
        if len(tokens) > 16 or sum(map(len, tokens)) > 256:
            add(tokens, 1)
            continue
        tokens = tuple(tokens)
        pending[tokens] = pending.get(tokens, 0) + 1
        pending.move_to_end(tokens)
        if len(pending) > 32768:
            key, count = pending.popitem(last=False)
            add(key, count)
    for tokens, count in _checked_rows(pending.items()):
        add(tokens, count)
    return spans


def _frame_observations(inputs, documents, grouped):
    """Keep complete support positions while grouping repeated token rows."""
    pending, charge = {}, 0
    for index, (tokens, (sender, linked, text, stamp, position)) in enumerate(_checked_rows(inputs)):
        documents.append(index, sender, linked, text, stamp, position)
        if not grouped or len(tokens) > 16 or sum(map(len, tokens)) > 256:
            # Earlier first occurrences must reach Counter before this row.
            for key, (indices, senders, links, samples) in _checked_rows(pending.items()):
                yield key, indices, senders, links[0], samples
            pending.clear()
            charge = 0
            yield tokens, (index,), {sender}, int(bool(linked)), [(index, text[:80])]
            continue
        tokens = tuple(tokens)
        entry = pending.get(tokens)
        if entry is None:
            entry = pending[tokens] = (array('q'), set(), [0], [])
            charge += 896 + sum(128 + 4 * len(token) for token in tokens)
        indices, senders, links, samples = entry
        indices.append(index)
        charge += 16
        if sender not in senders:
            senders.add(sender)
            charge += 128 + (4 * len(sender) if isinstance(sender, str) else 0)
        links[0] += bool(linked)
        if len(samples) < 2:
            samples.append((index, text[:80]))
            charge += 512
        if charge >= 64 * 1024**2:
            for key, (indices, senders, links, samples) in _checked_rows(pending.items()):
                yield key, indices, senders, links[0], samples
            pending.clear()
            charge = 0
    for key, (indices, senders, links, samples) in _checked_rows(pending.items()):
        yield key, indices, senders, links[0], samples
    documents.flush()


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


def _neighbor_reader(tokens, limit, junk):
    """Read bounded literal context once per edge on this token row."""
    left_pattern, right_pattern = _neighbor_patterns(limit)
    left_cache, right_cache = {}, {}

    def neighbors(start, end):
        if start not in left_cache:
            left = ""
            for index in range(start - 1, -1, -1):
                token = tokens[index]
                if junk(token):
                    break
                left = token + left
                if len(left) >= limit:
                    break
            match = left_pattern.search(left)
            left_cache[start] = match.group() if match else ""
        if end not in right_cache:
            right = ""
            for index in range(end, len(tokens)):
                token = tokens[index]
                if junk(token):
                    break
                right += token
                if len(right) >= limit:
                    break
            match = right_pattern.match(right)
            right_cache[end] = match.group() if match else ""
        return left_cache[start], right_cache[end]

    return neighbors


def _boundary_rows(tokens, matcher, variant_owner):
    contexts = defaultdict(list)
    accepted = defaultdict(list)
    neighbors = _neighbor_reader(tokens, 5, matcher.junk)
    for variant, _l, _r, _width, start, end in sorted(
            matcher(tokens, positions=True), key=lambda row: -row[3]):
        phrase = variant_owner[variant]
        if any(low <= start and end <= high for low, high in accepted[phrase]):
            continue
        accepted[phrase].append((start, end))
        # One extra character distinguishes complete edges from truncation.
        left, right = neighbors(start, end)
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


def _boundary_observations(rows, minimum):
    """Aggregate repeat token rows before counting candidate boundary contexts."""
    pending, charge = {}, 0
    for tokens, sender, linked in rows:
        if len(tokens) > 16 or sum(map(len, tokens)) > 256:
            yield tokens, 1, int(bool(linked)), {sender} if minimum else ()
            continue
        tokens = tuple(tokens)
        entry = pending.get(tokens)
        if entry is None:
            entry = pending[tokens] = [0, 0, set()]
            charge += 768 + sum(128 + 4 * len(token) for token in tokens)
        entry[0] += 1
        entry[1] += bool(linked)
        if len(entry[2]) < minimum and sender not in entry[2]:
            entry[2].add(sender)
            charge += 128 + (4 * len(sender) if isinstance(sender, str) else 0)
        if charge >= 48 * 1024**2:
            for key, value in _checked_rows(pending.items()):
                yield key, *value
            pending.clear()
            charge = 0
    for key, value in _checked_rows(pending.items()):
        yield key, *value


@timed('short', 'boundaries')
def _complete_boundaries(items, tokens_per_text, opts, known, *, sender_keys=None, has_link=None, documents=None):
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
    if not variant_owner:
        return {}
    neighbors = defaultdict(Counter)
    message_contexts = defaultdict(Counter)
    context_senders = defaultdict(lambda: defaultdict(set))
    context_links = defaultdict(Counter)
    keys = sender_keys if sender_keys is not None else repeat(None)
    flags = has_link if has_link is not None else repeat(None)
    matcher = _FrameMatcher(variant_owner, opts.max_span_tokens)
    boundary_rows = _reuse_token_rows(lambda tokens: _boundary_rows(tokens, matcher, variant_owner))
    minimum = opts.min_senders if sender_keys is not None else 0
    if documents is not None and documents.lexical is not None:
        observations = ((tokens, weight, linked, people) for _, _, tokens, weight, linked, _, _, people in
                        documents.weighted_bodies(with_people=bool(minimum)))
    else:
        inputs = aligned_columns(tokens_per_text, keys, flags)
        observations = _boundary_observations(_checked_rows(inputs), minimum)
    for tokens, weight, linked, senders in _checked_rows(observations):
        for phrase, rows, common in boundary_rows(tokens):
            message_contexts[phrase][rows] += weight
            neighbors[phrase][common] += weight
            if minimum:
                # Only a distinct-sender threshold is consumed below. Once
                # a context reaches it, the exact union also passes it.
                bucket = context_senders[phrase][common]
                if len(bucket) < minimum:
                    bucket.update(senders)
            if has_link is not None:
                context_links[phrase][common] += linked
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
    neighbors = _neighbor_reader(tokens, 4, matcher.junk if matcher is not None else is_junk_token)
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
            before, after = neighbors(start, end)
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


def _source_boundaries(text, tokens):
    """Map the matcher's virtual gap offsets back to the original text."""
    boundaries, virtual, cursor = {}, 0, 0
    for token in tokens:
        if not token:
            virtual += 1
            continue
        low = text.find(token, cursor)
        if low < 0:
            return {}
        boundaries.update((virtual + offset, low + offset) for offset in range(len(token) + 1))
        cursor = low + len(token)
        virtual += len(token)
    return boundaries


@timed('short', 'independent_support')
def _independent_support(items, tokens_per_text, sender_keys, has_link, texts, opts,
                         completions=None, evidence=None, documents=None):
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
    grouped = documents is not None and documents.lexical is not None
    support = ShortSupport(workspace, grouped=grouped)
    counts = defaultdict(Counter)
    frames = defaultdict(Counter)
    links, examples = Counter(), defaultdict(list)
    matcher = _FrameMatcher(wanted, opts.max_span_tokens)
    independent_rows = _reuse_token_rows(lambda tokens: _independent_rows(
        tokens, opts, owners, completions, wanted, matcher, max_width))
    cached_boundaries = lru_cache(maxsize=8192)(_source_boundaries)
    if grouped:
        observations = ((body, tokens, text, None, weight, linked, first, second)
                        for body, text, tokens, weight, linked, first, second, _ in documents.weighted_bodies())
    else:
        observations = ((index, tokens, text, sender, 1, int(bool(linked)), index, None)
                        for index, (tokens, text, sender, linked) in enumerate(
                            aligned_columns(tokens_per_text, texts, sender_keys, has_link)))
    for index, tokens, text, sender, weight, linked, first, second in _checked_rows(observations):
        boundaries = None
        for owner, rows, spellings, frame in independent_rows(tokens):
            support.add(owner, index, sender, weight)
            links[owner] += linked
            bucket = examples[owner]
            if len(bucket) < 2 or first < bucket[-1][0]:
                observed = [(first, text[:80])]
                if second is not None:
                    observed.append((second, text[:80]))
                bucket[:] = sorted((*bucket, *observed))[:2]
            for spelling in spellings:
                counts[owner][spelling] += weight
            frames[owner][frame] += weight
            if evidence is not None:
                # Map the virtual token offsets onto the actual cleaned body.
                if boundaries is None:
                    boundaries = (cached_boundaries(text, tuple(tokens)) if len(text) <= 96 and len(tokens) <= 12
                                  else _source_boundaries(text, tokens))
                admitted = []
                for phrase, left, right, _width, low, high in rows:
                    start, end = boundaries.get(low), boundaries.get(high)
                    if start is not None and end is not None and text[start:end] == phrase:
                        admitted.append((phrase, start, end, left, right))
                if admitted:
                    evidence.add(owner, index, admitted)
    del independent_rows
    cached_boundaries.cache_clear()
    support.flush()

    kept = []
    for item in items:
        count = support.counts[item.text]
        if count < opts.min_occ:
            continue
        person_count = support.people_count(item.text)
        if person_count < opts.min_senders:
            continue
        frame, hits = frames[item.text].most_common(1)[0]
        share = hits / count
        link_ratio = links[item.text] / count
        if ((share < opts.min_frame_share and not item.boundary_completion)
                or link_ratio >= opts.max_link_ratio):
            continue
        item.occ = count
        item.senders = person_count
        item.frame_share = share
        item.frame = "%s◇%s" % frame
        item.link_ratio = link_ratio
        item.examples = list(dict.fromkeys(example for _, example in examples[item.text]))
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
        spans = _count_document_spans(tokens_per_text, opts.max_span_tokens)
        family_pairs = {
            (core, text) for text, count in spans.items()
            if count >= 2 and (core := _family_core(text)) in spans and spans[core] >= 2
        }
        family_members = {text for pair in family_pairs for text in pair}
        wanted = {text: count for text, count in spans.items()
                  if count >= opts.min_freq or text in family_members}
        del spans, family_pairs, family_members

    vocabulary = len(wanted)
    family_related = {member for text in wanted if (core := _family_core(text)) in wanted
                      for member in (text, core)}

    occ: Counter = Counter()
    senders: Dict[str, set] = defaultdict(set)
    frames: Dict[str, Counter] = defaultdict(Counter)
    links: Counter = Counter()
    samples = defaultdict(list)
    workspace = SHORT_WORKSPACE.get()
    from ..datasets.lexical_rows import LexicalRows
    lexical = getattr(texts, 'rows', None)
    if not (workspace and isinstance(lexical, LexicalRows) and lexical.token_path
            and all(getattr(column, 'rows', None) is lexical and column.column == index
                    for column, index in ((texts, 0), (sender_keys, 1), (has_link, 2),
                                          (timestamps_per_text, 3), (source_indices, 4),
                                          (tokens_per_text, 6)))):
        lexical = None
    documents = ShortDocuments(workspace, texts, sender_keys, has_link, timestamps_per_text, lexical)
    message_frames = ShortFamilyFrames(workspace, lexical=lexical is not None)

    stamps = timestamps_per_text if timestamps_per_text is not None else repeat(0)
    source_index = source_indices.__getitem__ if source_indices is not None else int
    matcher = _FrameMatcher(wanted, opts.max_span_tokens)

    @_reuse_token_rows
    def first_frames(tokens, matcher=matcher, message_frames=message_frames, family_related=family_related):
        seen = set()
        rows = []
        for text, left, right, width in matcher(tokens):
            if text in seen:
                continue
            seen.add(text)
            family = message_frames.project(text, left, right, width) if text in family_related else None
            rows.append((text, (left, right), family))
        return rows

    ordinals = source_indices if source_indices is not None else count_from_zero()
    if lexical is not None:
        def frame_bodies():
            for body, text, tokens, count, linked, first, second, people in documents.weighted_bodies(with_people=True):
                examples = [(first, text[:80])]
                if second is not None:
                    examples.append((second, text[:80]))
                yield tokens, body, count, people, linked, examples
        observations = frame_bodies()
    else:
        frames_input = ((tokens, metadata) for tokens, *metadata in aligned_columns(
            tokens_per_text, sender_keys, has_link, texts, stamps, ordinals))
        observations = ((tokens, indices, len(indices), people, linked, examples)
                        for tokens, indices, people, linked, examples
                        in _frame_observations(frames_input, documents, bool(workspace)))
    for tokens, indices, count, people, linked_count, examples in _phase_rows('frames', observations):
        family_frames = []
        for span_text, frame, family in first_frames(tokens):
            occ[span_text] += count
            senders[span_text].update(people)
            frames[span_text][frame] += count
            if family is not None:
                family_frames.append(family)
            if linked_count:
                links[span_text] += linked_count
            bucket = samples[span_text]
            if len(bucket) < 2 or examples[0][0] < bucket[-1][0]:
                bucket[:] = sorted((*bucket, *examples))[:2]
        if lexical is not None:
            message_frames.append_body(indices, count, linked_count, family_frames)
        else:
            message_frames.append_group(indices, family_frames, linked_count)
    message_frames.finish()
    del first_frames, matcher, wanted, family_related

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
        if is_family:
            group_senders = set().union(*(senders[text] for text in variants))
            people = len(group_senders)
            if people < opts.min_senders:
                continue
            weighted = message_frames.family_counts(variants, occ) if workspace else None
            if weighted is not None:
                count, group_frames, group_links = weighted
                if count < opts.min_occ:
                    continue
                maximum = max(group_frames.values())
                if maximum / count < opts.min_frame_share or group_links / count >= opts.max_link_ratio:
                    continue
                leaders = {frame for frame, hits in group_frames.items() if hits == maximum}
                best_frame = next(iter(leaders)) if len(leaders) == 1 else None
            else:
                group_links = 0
            matched_indices = set().union(*(message_frames.indices(text) for text in variants))
            count = len(matched_indices)
            if count < opts.min_occ:
                continue
            group_examples = []
            for (_index, _sender, linked, body, _stamp), observed in documents.family_rows(
                    message_frames, variants, matched_indices):
                # Use the original position traversal for the few examples and
                # for fixed-frame ties. Equal-count modes keep the first frame.
                if weighted is None or best_frame is None:
                    chosen = max(observed, key=lambda text: (observed[text][2], occ[text], text))
                    left, right, _span = observed[chosen]
                    frame = (left, right)
                    if weighted is None:
                        group_frames[frame] += 1
                        group_links += bool(linked)
                    elif frame in leaders:
                        best_frame = frame
                if len(group_examples) < 2 and body[:80] not in group_examples:
                    group_examples.append(body[:80])
                if weighted is not None and best_frame is not None and len(group_examples) == 2:
                    break
            if weighted is not None:
                group_frames = Counter({best_frame: maximum})
        else:
            text = next(iter(variants))
            count = occ[text]
            people = len(senders[text])
            group_frames = frames[text]
            group_links = links[text]
            group_examples = [sample for _, sample in samples[text]]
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
                                       sender_keys=sender_keys, has_link=has_link, documents=documents)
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
    admitted_evidence = ShortEvidence(workspace, grouped=lexical is not None)
    items, independent_support = _independent_support(
        list(unique_items.values()), tokens_per_text, sender_keys, has_link, texts, opts,
        completions, admitted_evidence, documents)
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
                    in documents.rows(independent_support.indices(phrase), bodies=False)]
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
    candidate_evidence, source_documents = admitted_evidence.seal(kept, documents, source_index)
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
            sender for _index,sender,_link,_body,_stamp in documents.rows(independent_support.indices(item.text), bodies=False))) for item in items},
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
