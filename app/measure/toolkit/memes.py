# -*- coding: utf-8 -*-
"""长梗挖掘：从一堆消息里找出「群里反复出现、跨时间复用」的固定说法。

和热词榜（core/words.py）的分工：
  * 热词榜找的是**词**（1 到 5 个字），按频次排；
  * 这里找的是**整句或短语**（5 到 60 字），按「像一个固定说法」的程度排。

判定不是靠关键词表，而是三层信号：
  1. 广度 W：出现次数 n 与去重人数 U 都要高（单人刷屏不算梗）
  2. 持久度 P：时间跨度与出现天数（接龙只活几小时，梗能活几个月）
  3. 固定度 F：候选是否撑满整条消息 / 是否总在句尾（凝固度） / 是否只是自由组合
再叠加 11 条规则（R1 到 R11）给出五类判定：梗 / 接龙 / 通用短语 / 模板 / 长尾。

实测（单个 8.1 万条真实群聊）：
  * 46.6 万个候选经子串抑制后保留 203 条；
  * 其中判为「梗」12 条、接龙 64 条、通用短语 55 条、模板 72 条；
  * top40 人工标注宽松准确率 92.5%，严格 82.5%（详见 docs/proto/MEME.md）。

一个必须知道的边界：这个算法找得到「梗」，但分不清「梗」和「客套话」。
「这是好事啊」「原来是这样吗」会被判成梗，因为它们在结构上和梗没有区别。
所以产品上只能做成「候选列表 + 人工确认」，不能直接宣布「本群年度十大梗」。
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter, OrderedDict, defaultdict
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple
from ...infra.performance import timed, span
from ..artifacts import _row_charge
from ..context import local_day

from .text_clean import URL_RE, strip_urls
from .meme_families import MAX_BODY_LEN, build_families, union_records, family_occurrences
from .matching import PhraseMatcher
from .meme_storage import (phrase_working_set, support_rows, document_rows,
                           seal_long_positions, source_documents, WorkingPositions)

# ------------------------------------------------------------------ 正则与常量

#: 长串 ASCII（下载链接、哈希）连字都算不上，直接空白化。
ASCII_RUN_RE = re.compile(r"[A-Za-z0-9_\-./:?=&%#+~]{12,}")
#: emoji 区间（聚类时全部剥掉，避免「同一个梗配不同表情」被拆成多簇）。
EMOJI_RE = re.compile(
    "["
    "\U0001f000-\U0001faff"
    "\U0001f1e6-\U0001f1ff"
    "\u2600-\u27bf"
    "\u2b00-\u2bff"
    "\ufe00-\ufe0f"
    "\u200d"
    "\u20e3"
    "]+"
)
KEEP_RE = re.compile(r"[^\u4e00-\u9fff\u3400-\u4dbfA-Za-z0-9]+")
CJK_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")
#: 句尾语气词。「群主什么时候cos蒂蒂」和「…蒂蒂啊」应该并成一簇。
TAIL_PARTICLES = "啊呀吧呢哦噢喔嘛咯啦哈诶欸哎嘿呗呐捏哒滴嘞喔唷"
#: 游戏邀请串 / 报错文案：人数、跨度、完整度全达标，但显然不是群梗。
GAME_INVITE_RE = re.compile(r"邀请你加入.{0,12}(绝境|险境|模拟)|返回错误代码")


def clean_text(text: str) -> str:
    """剥 URL 与长 ASCII 串，为归一化做准备（不改动中文正文）。"""
    text = strip_urls(text)
    return ASCII_RUN_RE.sub(" ", text) if len(text) >= 12 else text


def normalize_text(text: str) -> str:
    """聚类键：NFKC → 去 emoji → 只留中日韩/字母/数字 → 小写 → 去尾部语气词。

    目的是把同一条梗的不同写法并成一簇：
        「群主什么时候cos蒂蒂」/「…蒂蒂？」/「…蒂蒂啊」 → 同一个键
    注意「去尾部语气词」有 len(s) > 5 的保护：太短的串不掉字，
    否则「好耶」会被削成「好」，和别的短句撞车。
    """
    if not text:
        return ""
    s = unicodedata.normalize("NFKC", text)
    s = EMOJI_RE.sub("", s)
    s = KEEP_RE.sub("", s).lower()
    while len(s) > 5 and s[-1] in TAIL_PARTICLES:
        s = s[:-1]
    return s


def normalization_map(text):
    """Mirror long-expression normalization while retaining original offsets.

    Canonical combining sequences are normalized together. Compatibility
    expansions (e.g. full-width letters or ligatures) retain their source span;
    punctuation removed between matched characters stays inside the highlight.
    """
    removed = [False] * len(text)
    for regex in (URL_RE, ASCII_RUN_RE):
        # clean_text strips URLs before looking for long ASCII sequences.
        cleaned = ''.join(' ' if removed[i] else char for i, char in enumerate(text))
        for match in regex.finditer(cleaned):
            removed[match.start():match.end()] = [True] * (match.end() - match.start())
    chars, spans = [], []
    start = 0
    while start < len(text):
        end = start + 1
        while end < len(text) and unicodedata.combining(text[end]):
            end += 1
        chunk = ''.join(' ' if removed[i] else text[i] for i in range(start, end))
        normalized = KEEP_RE.sub('', EMOJI_RE.sub('', unicodedata.normalize('NFKC', chunk))).lower()
        chars.extend(normalized)
        spans.extend([(start, end)] * len(normalized))
        start = end
    while len(chars) > 5 and chars[-1] in TAIL_PARTICLES:
        chars.pop()
        spans.pop()
    return ''.join(chars), spans



def cjk_count(text: str) -> int:
    return len(CJK_RE.findall(text))


def cjk_ratio_ok(text: str, minimum: float) -> bool:
    return bool(text) and cjk_count(text) / len(text) >= minimum


# ------------------------------------------------------------------ 配置


@dataclass(frozen=True, slots=True)
class MemeOptions:
    """阈值全部来自单群真实数据调参，换群可能需要重扫（见 MEME.md 5.2）。"""

    #: 至少出现这么多次才进候选
    min_count: int = 6
    #: 短语发现的长度区间；重复整句可保留至 doc_cap，避免截成碎片。
    min_len: int = 5
    max_len: int = 60
    #: A2 阶段最多拼 8 个 token
    max_tokens: int = 8
    #: 候选里中文字符占比下限（挡住纯英文/纯符号串）
    min_cjk_ratio: float = 0.5
    #: 单条消息超过这个长度就不进文档集（长文里挖出来的都是碎片）
    doc_cap: int = 300

    #: 固定度阈值：低于此值判「通用短语」
    fixedness_min: float = 0.57
    #: 凝固度软闸门：低于 cohesion_min 直接归零，到 cohesion_full 不再惩罚
    cohesion_min: float = 4.0
    cohesion_full: float = 12.0

    #: 判「梗」要求的最低凝固度（R10/R11 用）
    meme_cohesion_min: float = 8.0
    #: 判「梗」要求的最少使用人数。3 个人用过说明不了「全群都在用」：
    #: 实测把这条从 3 提到 4 只掉一条误判（「发现生活中的」6 次 / 3 人），
    #: 12 条真梗一条不少。
    meme_min_senders: int = 4
    #: 判「接龙」的时间簇阈值
    burst_gap_h: float = 6.0
    burst_share_max: float = 0.70
    burst_dur_max_h: float = 2.0
    burst_nb_max: int = 2
    meme_burst_share_max: float = 0.60
    meme_burst_nb_max: int = 3

    #: 人格扮演模板（几十个真人各写一段、全部以「喵」收尾）的判定阈值
    persona_min_clusters: int = 5
    persona_min_senders: int = 30
    persona_min_len: int = 12
    persona_penalty: float = 0.25

    #: copypasta 家族：长句之间共享 12-gram 即同族
    copy_len: int = 20
    copy_overlap: int = 12

    #: 只挖「纯文本」消息：带图 / 卡片 / 合并转发 / 视频 / 文件 / 红包 / 语音的都不进语料。
    #: 这些消息的正文往往是卡片标题或占位符，挖出来的全是「邀请你加入卫戍协议」这类模板。
    pure_text_only: bool = True

    #: 输出条数
    top_n: int = 40
    #: 每条候选最多保留几种槽位填词
    slots_top: int = 8


# ------------------------------------------------------------------ 数据结构


@dataclass(slots=True)
class MemeCandidate:
    text: str
    count: int
    senders: int
    span_hours: float
    days: int
    top_share: float
    self_ratio: float
    end_ratio: float
    cohesion: float
    fixedness: float
    bursts: int
    burst_share: float
    burst_duration_h: float
    score: float
    verdict: str
    source: str
    first_ts: int
    last_ts: int
    first_text: str = ""
    last_text: str = ""
    persona: Optional[str] = None
    is_copypasta: bool = False
    left_slots: List[Tuple[str, int]] = field(default_factory=list)
    right_slots: List[Tuple[str, int]] = field(default_factory=list)
    contained_in: Optional[str] = None
    contains: List[Dict[str, object]] = field(default_factory=list)
    occurrences: int = 0
    reuse_episodes: int = 0
    variants: List[Dict[str, object]] = field(default_factory=list)
    template: Optional[str] = None

    @property
    def slot_profile(self) -> str:
        """一句话描述这条候选的「框架性」：整句固定，还是带可变槽位。"""
        left = len(self.left_slots)
        right = len(self.right_slots)
        if left <= 1 and right <= 1:
            return "整句固定"
        if left >= 3 and right <= 1:
            return "前置槽位"
        if right >= 3 and left <= 1:
            return "后置槽位"
        return "两端可变"

    def as_dict(self) -> Dict[str, object]:
        """给前端 meme 榜用的紧凑结构。"""
        return {
            "text": self.text,
            "count": self.count,
            "senders": self.senders,
            "span_h": round(self.span_hours, 1),
            "days": self.days,
            "score": round(self.score, 1),
            "verdict": self.verdict,
            "first": self.first_text,
            "last": self.last_text,
            "slots": {
                "left": [w for w, _ in self.left_slots],
                "right": [w for w, _ in self.right_slots],
            },
        }

    def as_detail_dict(self) -> Dict[str, object]:
        """带全部判据的详情结构（调试面板与导出用）。"""
        payload = self.as_dict()
        payload.update(
            {
                "source": self.source,
                "top_share": round(self.top_share, 3),
                "self_ratio": round(self.self_ratio, 3),
                "end_ratio": round(self.end_ratio, 3),
                "cohesion": round(self.cohesion, 2),
                "fixedness": round(self.fixedness, 3),
                "bursts": self.bursts,
                "burst_share": round(self.burst_share, 3),
                "burst_duration_h": round(self.burst_duration_h, 2),
                "persona": self.persona,
                "copypasta": self.is_copypasta,
                "slot_profile": self.slot_profile,
                "first_ts": self.first_ts,
                "last_ts": self.last_ts,
                "contained_in": self.contained_in,
                "contains": self.contains,
                "occurrences": self.occurrences,
                "reuse_episodes": self.reuse_episodes,
                "variants": self.variants,
                "template": self.template,
            }
        )
        return payload


@dataclass(slots=True)
class MemeResult:
    candidates: List[MemeCandidate] = field(default_factory=list)
    suppressed: List[MemeCandidate] = field(default_factory=list)
    stats: Dict[str, object] = field(default_factory=dict)
    persona_tails: Dict[str, Dict[str, int]] = field(default_factory=dict)
    candidate_usage: Dict[str, Dict[str, int]] = field(default_factory=dict)
    family_documents: Dict[str, List[Dict[str, object]]] = field(default_factory=dict)
    family_options: Optional["MemeOptions"] = None
    family_records: List[Dict[str, object]] = field(default_factory=list)
    _candidate_evidence: Dict = field(default_factory=dict, repr=False)
    _source_documents: Dict = field(default_factory=dict, repr=False)
    _excluded_texts: tuple = ()

    @property
    def verdict_counts(self) -> Dict[str, int]:
        return dict(Counter(c.verdict for c in self.candidates))

    def top(self, n: int = 40) -> List[MemeCandidate]:
        return self.candidates[:n]

    def by_verdict(self, verdict: str) -> List[MemeCandidate]:
        return [c for c in self.candidates if c.verdict == verdict]

    def as_dict(self) -> Dict[str, object]:
        return {
            "candidates": [c.as_dict() for c in self.candidates],
            "stats": dict(self.stats),
            "verdictCounts": self.verdict_counts,
        }


# ------------------------------------------------------------------ 文档集


@dataclass(slots=True)
class _Doc:
    """一条进语料的消息（已归一化）。"""

    norm: str
    sender: str
    ts: int
    source_index: Optional[int] = None


def stage_row_charge(row):
    doc, tokens = row
    charge = _row_charge((doc.norm, doc.sender, doc.ts, doc.source_index, tokens))
    return charge + 128 if charge is not None else None


def _is_pure_text(msg: object) -> bool:
    """纯文本消息：带图 / 表情包 / 卡片 / 合并转发 / 视频 / 文件 / 红包 / 语音的一律不算。

    QQ 的表情（face）与 @ 不算「非文本」：它们不改变正文，实测 553 条带 face 的
    消息正文都是正常聊天。但**表情包**（market_face）算：它的正文就是 "[[吐了]]"
    这种占位符，进语料只会污染候选。
    """
    if getattr(msg, "image_count", 0):
        return False
    if getattr(msg, "sticker_count", 0):
        return False
    if getattr(msg, "forward_count", 0):
        return False
    if getattr(msg, "card_title", None):
        return False
    if getattr(msg, "has_video", False) or getattr(msg, "has_audio", False):
        return False
    if getattr(msg, "has_file", False) or getattr(msg, "has_wallet", False):
        return False
    return True


def build_documents(
    messages: Sequence,
    *,
    key_of: Callable[[object], str],
    options: Optional[MemeOptions] = None,
) -> List[_Doc]:
    """把消息过滤成「能进梗挖掘」的文档集。

    三道门槛：正文非空、长度在 [min_len, doc_cap]、归一化后仍有内容。
    注意 doc_cap 挡的是长文：一条 400 字的聊天记录里能挖出来的全是碎片。
    """
    opt = options or MemeOptions()
    docs: List[_Doc] = []
    for source_index, msg in enumerate(messages):
        text = msg.text or ""
        if not text:
            continue
        if opt.pure_text_only and not _is_pure_text(msg):
            continue
        norm = normalize_text(clean_text(text))
        if len(norm) < opt.min_len or len(norm) > opt.doc_cap:
            continue
        docs.append(_Doc(norm=norm, sender=key_of(msg.sender), ts=msg.timestamp_ms,
                         source_index=source_index))
    return docs


# ------------------------------------------------------------------ 阶段 1 缓存

#: 阶段 1 缓存能覆盖的最小长度 = 取舍页滑块的下端点（4~10，见 docs/UX-UPGRADE-PLAN.md
#: §1.1）。为什么不一路压到 2：实测 min_len=2 的文档集比 4 多 7 千篇、光多切这些
#: 就要多花 1.2 秒，而滑块根本调不到 3 以下（3 字档抽样几乎全是跨词碎片）。
#: 真传了更小的 min_len 会直接报错，而不是悄悄少文档。
STAGE1_MIN_LEN = 4


@dataclass(slots=True)
class MemeStage1:
    """阶段 1 的昂贵产物：文档集 + 每篇 token。可跨多次参数重跑复用。

    为什么只缓存这一层：四版实现实测，缓存「中间候选」都会改变结果（A1 的排除集、
    `_collect` 的文档集、子串抑制的邻居全都随参数变），只有「最宽文档集 + 每篇 token」
    这一层能让重跑与全新计算逐条一致（8 组参数全部等价，见 docs/UX-UPGRADE-PLAN.md §1.1）。
    代价是阶段 1 之后每次都要重跑 A1/A2/收集/打分/子串抑制，省下来的是 1.6 秒分词与归一化。
    """

    docs: List[_Doc] = field(default_factory=list)
    tokens: List[List[str]] = field(default_factory=list)
    messages: int = 0
    pure_text_only: bool = True
    pair_factory: object = None
    bounds: Optional[Tuple[int, int]] = None

    def narrow(self, opt: MemeOptions) -> Tuple[List[_Doc], List[List[str]]]:
        """按当前 min_len / doc_cap 取子集（tokens 与 docs 一一对应）。"""

        if opt.pure_text_only != self.pure_text_only:
            raise ValueError(
                "MemeStage1 是按 pure_text_only=%r 建的，不能按 %r 重跑：语料口径不同，"
                "重跑出来的结果与全新计算没有可比性" % (self.pure_text_only, opt.pure_text_only)
            )
        if opt.min_len < STAGE1_MIN_LEN:
            raise ValueError(
                "MemeStage1 只缓存 len >= %d 的文档，min_len=%d 需要重新建阶段 1"
                % (STAGE1_MIN_LEN, opt.min_len)
            )
        if self.bounds is not None:
            if self.bounds != (opt.min_len, opt.doc_cap):
                raise ValueError('This document stage was built for different length bounds')
            return self.docs, self.tokens
        from ..artifacts import ColumnSequence, SelectedRows, aligned_columns
        from ..progress import report
        report('长梗：筛选文档范围')
        if (isinstance(self.docs, ColumnSequence) and isinstance(self.tokens, ColumnSequence)
                and self.docs.rows is self.tokens.rows):
            from array import array
            positions = array('q', (index for index, doc in enumerate(self.docs)
                                   if opt.min_len <= len(doc.norm) <= opt.doc_cap))
            rows = self.docs.rows if len(positions) == len(self.docs) else SelectedRows(self.docs.rows, positions)
            return ColumnSequence(rows, self.docs.column), ColumnSequence(rows, self.tokens.column)
        def selected():
            return ((doc,token) for doc,token in aligned_columns(self.docs,self.tokens)
                    if opt.min_len <= len(doc.norm) <= opt.doc_cap)
        if self.pair_factory:
            return self.pair_factory('meme-narrow',selected())
        pairs = list(selected())
        return [doc for doc,token in pairs],[token for doc,token in pairs]


@timed('long', 'stage1')
def build_stage1(
    messages: Sequence,
    *,
    key_of: Callable[[object], str],
    cut: Callable[[str], Sequence[str]],
    options: Optional[MemeOptions] = None,
    pair_factory=None,
    strip_input_urls=False,
    narrow=False,
) -> MemeStage1:
    """Normalize and tokenize documents; seal only the requested range for a single run."""

    opt = options or MemeOptions()
    message_count = 0
    if narrow and opt.min_len < STAGE1_MIN_LEN:
        raise ValueError(f'MemeStage1 requires min_len >= {STAGE1_MIN_LEN}')
    min_len, max_len = (opt.min_len, opt.doc_cap) if narrow else (STAGE1_MIN_LEN, None)

    def analyze(text):
        # The report previously consumed clean_corpus, which strips URLs once
        # before the miner applies its own cleaning rules.
        norm = normalize_text(clean_text(strip_urls(text) if strip_input_urls else text))
        if len(norm) < min_len or (max_len is not None and len(norm) > max_len):
            return None
        return norm, tuple(cut(norm))

    cache, charge, budget = OrderedDict(), 0, 48 * 1024**2
    hits, misses = 0, 0

    def body(text):
        nonlocal charge, hits, misses
        if len(text) > 128:
            misses += 1
            return analyze(text)
        entry = cache.get(text)
        if entry is not None:
            hits += 1
            cache.move_to_end(text)
            return entry[0]
        misses += 1
        content = analyze(text)
        size = 256 + 4 * len(text)
        if content is not None:
            norm, tokens = content
            size += 128 + 4 * len(norm) + sum(88 + 4 * len(token) for token in tokens)
        if size <= budget:
            while charge + size > budget:
                _, (_, removed) = cache.popitem(last=False)
                charge -= removed
            cache[text] = content, size
            charge += size
        return content
    from ..progress import report
    report('长梗：构建规范化文档与分词索引')
    def pairs():
        nonlocal message_count
        for source_index,msg in enumerate(messages):
            message_count += 1
            text = msg.text
            if not text or (opt.pure_text_only and not _is_pure_text(msg)):
                continue
            content = body(text)
            if content is None:
                continue
            norm, tokens = content
            yield _Doc(norm=norm,sender=key_of(msg.sender),ts=msg.timestamp_ms,source_index=source_index),tokens
    with span('long', 'stage1.rows') as stats:
        try:
            if pair_factory:
                docs,tokens = pair_factory('meme-stage1',pairs())
            else:
                rows = list(pairs())
                docs,tokens = [doc for doc,token in rows],[token for doc,token in rows]
        finally:
            stats.update(cacheEntries=len(cache), cacheChargeBytes=charge, cacheHits=hits, cacheMisses=misses)
            cache.clear()
    return MemeStage1(docs=docs, tokens=tokens, messages=message_count,
                      pure_text_only=opt.pure_text_only, pair_factory=pair_factory,
                      bounds=(min_len, max_len) if narrow else None)


# ------------------------------------------------------------------ 阶段 A1


@timed('long', 'whole_messages')
def _stage_a1(docs: Sequence[_Doc], opt: MemeOptions):
    """整句聚类：归一化后完全相同、且出现次数达标的整条消息。

    这一层抓的是「一字不差的复读」——群梗里最硬的那一类（「我去不早说」）。
    """
    counts: Counter[str] = Counter()
    senders: dict[str, str | set[str]] = {}
    from .long_stage import LongDocuments
    if isinstance(docs, LongDocuments):
        counts.update(dict(docs.frequencies()))
        for body, sender in docs.persona_senders(opt.persona_min_len):
            senders.setdefault(body, set()).add(sender)
    else:
        for doc in docs:
            text = doc.norm
            counts[text] += 1
            if len(text) < opt.persona_min_len:
                continue
            previous = senders.setdefault(text, doc.sender)
            if isinstance(previous, set):
                previous.add(doc.sender)
            elif previous != doc.sender:
                senders[text] = {previous, doc.sender}
    qualified = {text: count for text, count in counts.items() if count >= opt.min_count}
    return qualified, _persona_tails(qualified, senders, opt), counts


def _persona_tails(
    a1: Dict[str, int], by_body: dict[str, str | set[str]], opt: MemeOptions
) -> Dict[str, Dict[str, int]]:
    """找出「群体说话风格」的句尾字（实测只有「喵」达标：20 簇 / 57 人）。

    群里有种猫娘口癖体：几十个真人各写一段几十字的长句，内容各不相同，
    但全部以「喵」收尾。它们既不是同一个梗（文本不重叠），也不是接龙
    （分几个月反复出现），会靠 self_ratio=1.0 和几千小时的跨度骗过所有单条判据。
    所以判据放在「句尾字」这一维：同一个句尾字出现在 >=5 个互不相同的长句簇里、
    覆盖 >=30 人 —— 这是群体说话风格，不是某一个梗。
    """
    tails: Dict[str, Dict[str, object]] = defaultdict(
        lambda: {"clusters": 0, "senders": set(), "messages": 0}
    )
    for key, count in a1.items():
        if len(key) < opt.persona_min_len:
            continue
        entry = tails[key[-1]]
        entry["clusters"] += 1
        senders = by_body[key]
        if isinstance(senders, set):
            entry["senders"].update(senders)
        else:
            entry["senders"].add(senders)
        entry["messages"] += count
    out: Dict[str, Dict[str, int]] = {}
    for char, entry in tails.items():
        senders = entry["senders"]
        if (
            entry["clusters"] >= opt.persona_min_clusters
            and len(senders) >= opt.persona_min_senders
        ):
            out[char] = {
                "clusters": int(entry["clusters"]),
                "senders": len(senders),
                "messages": int(entry["messages"]),
            }
    return out


def _copypasta_families(
    a1: Dict[str, int], opt: MemeOptions
) -> Dict[str, List[str]]:
    """长句之间共享 12-gram 即算同一 copypasta 家族（同一个人格模板的不同改写）。"""
    keys = [k for k in a1 if len(k) >= opt.copy_len]
    postings: Dict[str, List[str]] = defaultdict(list)
    for key in keys:
        for i in range(len(key) - opt.copy_overlap + 1):
            postings[key[i : i + opt.copy_overlap]].append(key)
    neighbors: Dict[str, set] = defaultdict(set)
    pair_budget = 100_000
    for members in postings.values():
        members = sorted(set(members))
        if len(members) > 80:
            continue
        for i, key in enumerate(members):
            for other in members[i + 1 :]:
                neighbors[key].add(other)
                neighbors[other].add(key)
                pair_budget -= 1
                if pair_budget <= 0:
                    break
            if pair_budget <= 0:
                break
        if pair_budget <= 0:
            break
    return {key: sorted(mates) for key, mates in neighbors.items() if len(mates) >= 3}


# ------------------------------------------------------------------ 阶段 A2


@timed('long', 'candidate_spans')
def _stage_a2(
    docs: Sequence[_Doc],
    exclude: Sequence[str],
    cut: Callable[[str], Sequence[str]],
    opt: MemeOptions,
    tokenized: Optional[Sequence[Tuple[List[str], _Doc]]] = None,
    token_doc_freq=None,
) -> Dict[str, int]:
    """词边界子串：只在 jieba 词边界上拼相邻 token（2 到 8 个），不切穿词。

    为什么不做字符级 n-gram：实测会切出「主什么时候」「到大家在讨论」这类碎片，
    而且它们靠人数就能刷进 top40。词边界是硬约束。

    实现上逐层扩展：第 k 层的 (k-1)-gram 必须先在上一层的命中集里，才允许扩展成
    k-gram。这样每个 token 序列只从「有希望的种子」长出来，不用枚举全部组合。
    """
    if tokenized is None:
        tokenized = [(list(cut(doc.norm)), doc) for doc in docs]
    # Exact-message docs remain available to A2. Candidate support is derived
    # from unique matching messages in _collect, never summed across A1 and A2.
    from .meme_storage import weighted_tokens
    with weighted_tokens(tokenized) as rows:
        return _weighted_a2(rows, opt, token_doc_freq=token_doc_freq)


def _weighted_a2(rows, opt, *, token_doc_freq=None):
    previous: Optional[Dict[Tuple[str, ...], int]] = None
    levels: Dict[int, Dict[Tuple[str, ...], int]] = {}
    if opt.max_tokens < 1 and token_doc_freq is not None:
        for tokens, weight in rows():
            token_doc_freq.update(dict.fromkeys(set(tokens), weight))
    for k in range(1, opt.max_tokens + 1):
        from ..progress import report
        report(f'长梗：候选扩展第 {k}/{opt.max_tokens} 轮')
        counts: Counter = Counter()
        if k == 1:
            for tokens, weight in rows():
                for token in set(tokens):
                    counts[(token,)] += weight
            if token_doc_freq is not None:
                token_doc_freq.update({gram[0]: count for gram, count in counts.items()})
        else:
            assert previous is not None
            for tokens, weight in rows():
                length = len(tokens)
                if length < k:
                    continue
                seen = set()
                for i in range(length - k + 1):
                    if tuple(tokens[i : i + k - 1]) in previous:
                        seen.add(tuple(tokens[i : i + k]))
                for gram in seen:
                    counts[gram] += weight
        level = {gram: c for gram, c in counts.items() if c >= opt.min_count}
        levels[k] = level
        previous = level
        if not level:
            break
    out: Dict[str, int] = {}
    for k in range(2, opt.max_tokens + 1):
        for gram, count in levels.get(k, {}).items():
            text = "".join(gram)
            if opt.min_len <= len(text) <= opt.max_len and cjk_ratio_ok(text, opt.min_cjk_ratio):
                out[text] = max(out.get(text, 0), count)
    return out


# ------------------------------------------------------------------ 统计


@timed('long', 'collect')
def _collect(docs: Sequence[_Doc], candidates: Sequence[str], *, defer_senders=False) -> Dict[str, Dict[str, object]]:
    """二次扫描：为每个候选收集出现次数、发送者、时间戳与「覆盖率」。

    cover 记的是 (候选长度 / 消息长度, 候选是否收到句尾)：
      * self_ratio 高说明候选自己就撑起一条消息（真梗的典型形态）
      * end_ratio 高说明候选总在句尾收束（「恩情还不完」这类）
    """
    from ..artifacts import CURRENT_BUILD
    if CURRENT_BUILD.get():
        from .meme_storage import collect
        return collect(docs, candidates, defer_senders=defer_senders)
    by_length: Dict[int, set] = defaultdict(set)
    for candidate in candidates:
        by_length[len(candidate)].add(candidate)
    lengths = sorted(by_length)
    stats: Dict[str, Dict[str, object]] = {
        candidate: {"n": 0, "occurrences": 0, "senders": set(), "sender_counts": Counter(), "ts": [], "cover": [], "docHits": 0,
                    "positions": defaultdict(list)}
        for candidate in candidates
    }
    for doc_index, doc in enumerate(docs):
        text = doc.norm
        total = len(text)
        hit_here = set()
        for n in lengths:
            if n > total:
                break
            bucket = by_length[n]
            for i in range(total - n + 1):
                gram = text[i : i + n]
                if gram in bucket:
                    entry = stats[gram]
                    entry["positions"][doc_index].append((i, i + n))
                    entry["occurrences"] += 1
                    if gram not in hit_here:
                        entry["n"] += 1
                        entry["senders"].add(doc.sender)
                        entry["sender_counts"][doc.sender] += 1
                        entry["ts"].append(doc.ts)
                        entry["cover"].append((n / total, text.endswith(gram)))
                    hit_here.add(gram)
        for gram in hit_here:
            stats[gram]["docHits"] += 1
    return stats


def _support_from_positions(docs, text, positions):
    """Recompute every statistic from surviving message/position evidence."""
    sender_counts,stamps,covers,occurrences = Counter(),[],[],0
    # Indexed documents can live on disk. Reading each document four separate
    # times amplified sparse-candidate scans into repeated whole page reads.
    for index,spans,sender,ts,length in support_rows(docs, positions):
        sender_counts[sender] += 1
        stamps.append(ts)
        covers.append((len(text)/length,any(end==length for _start,end in spans)))
        occurrences += len(spans)
    return dict(n=len(positions),occurrences=occurrences,senders=set(sender_counts),
        sender_counts=sender_counts,ts=stamps,docHits=len(positions),cover=covers,positions=positions)


def _expression_ownership(docs, collected, opt, family_documents, family_candidates):
    from ..artifacts import CURRENT_BUILD
    with span('long', 'ownership') as timing:
        if CURRENT_BUILD.get():
            from .meme_storage import Owners,collection_database
            with collection_database() as db:
                return _expression_ownership_impl(
                    docs, collected, opt, family_documents, family_candidates, Owners(db), timing)
        return _expression_ownership_impl(
            docs, collected, opt, family_documents, family_candidates, defaultdict(list), timing)


_MAX_PENDING_ABSORBED_PAIRS = 16_384


class _ResidualSpans:
    """Keep only changed rows; replay a large residual instead of retaining it."""
    limit = 8 * 1024**2

    def __init__(self):
        self.changed = {}
        self.charge = 0

    def record(self, index, spans):
        if self.changed is not None:
            self.charge += 128 + 128 * len(spans)
            if self.charge > self.limit:
                self.changed = None
            else:
                self.changed[index] = spans

    def remaining(self, items, ownership_rows):
        if self.changed is None:
            for index, spans, _, owners in ownership_rows():
                independent = [span for span in spans if not owners.covers(*span)] if owners else spans
                if independent:
                    yield index, independent
        else:
            for index, spans in items():
                if remaining := self.changed.get(index, spans):
                    yield index, remaining


def _expression_ownership_impl(docs, collected, opt, family_documents, family_candidates, owners, timing):
    """Let complete expressions own only the occurrences they actually cover.

    Longest supported expressions are admitted first. One containing owner
    removes only its covered positions. Several different expressions may
    share a reusable trunk: when none owns at least 90% of its messages, that
    trunk keeps its full support. Such different levels may overlap; internal
    fragments still belong to their single dominant trunk. The same message
    may also contain both an owned and an independent occurrence. Rejected
    expressions cannot swallow another candidate.
    """
    from ..datasets.frozen import freeze, freeze_positions
    from ..progress import report
    from .meme_ownership import EMPTY_COVERAGE, OwnerCoverage
    from .meme_storage import EvidenceFacts, EvidenceSummary, WorkingPositions, working_support

    # A global admission decision preserves equal ownership states. Verify
    # that family seeds do not distinguish messages of the same body first.
    grouped = bool(collected) and isinstance(next(iter(collected.values()))['positions'], WorkingPositions)
    owner_matcher = PhraseMatcher(collected) if grouped else None
    possible_owners = {}

    def seeds():
        for family in family_documents:
            if family['id'] not in family_candidates:
                continue
            for records in family['_memberEvidence'].values():
                for record in records:
                    for start, end in record['spans']:
                        yield record['message'], start, end, family['id']

    with span('long', 'ownership.initialize') as initialization:
        if grouped and family_candidates:
            grouped = owners.group_family_seeds(seeds(), owner_matcher, possible_owners)
            if not grouped:
                owner_matcher = None
        initialization.update(familyCandidates=len(family_candidates), groupedByBody=grouped)
    timing.update(candidates=len(collected), familyCandidates=len(family_candidates), groupedByBody=grouped,
                  positionGroupsScanned=0, candidatesBypassed=0, singleOwnerCandidates=0,
                  ownerBodyPairs=0, retainedCandidates=0)
    facts = EvidenceFacts(docs, body_db=next(iter(collected.values()))['positions'].db if grouped else None)

    def own(index, spans):
        if hasattr(owners, 'add'):
            owners.add(index, spans)
        else:
            owners[index].extend(spans)

    if not grouped:
        for message, start, end, owner in seeds():
            own(message, [(start, end, owner)])
    retained, absorbed = {}, defaultdict(list)
    for ordinal, text in enumerate(sorted(collected, key=lambda value: (-len(value), value))):
        if ordinal % 128 == 0:
            report(f'长梗：判定表达归属 {ordinal:,}/{len(collected):,}')
            if hasattr(owners, 'db'):
                from ..artifacts import CURRENT_BUILD
                if CURRENT_BUILD.get()[0].should_stop():
                    raise InterruptedError()
            if ordinal and ordinal % 1024 == 0:
                with span('long', 'ownership.progress') as progress:
                    progress.update(timing, processedCandidates=ordinal)
        original_entry = collected[text]
        original = original_entry['positions']
        def items():
            return ((index, spans) for index, spans, _ in original.bodies()) if grouped else original.items()

        may_have_owners = owner_matcher is None or text in possible_owners
        single_owner = possible_owners.pop(text, None)

        def ownership_rows():
            if single_owner is not None:
                return original.bodies_shared_with(single_owner)
            if grouped:
                return owners.weighted_rows(original.bodies())
            if hasattr(owners, 'weighted_rows'):
                return owners.weighted_rows((index, spans, 1) for index, spans in original.items())
            return ((index, spans, 1, OwnerCoverage(existing) if (existing := owners.get(index)) else EMPTY_COVERAGE)
                    for index, spans in original.items())

        residual = _ResidualSpans()
        covered, pending = defaultdict(EvidenceSummary), defaultdict(dict)
        independent_count, pending_pairs = len(original), 0

        def flush():
            timing['ownerBodyPairs'] += pending_pairs
            for owner, counts in pending.items():
                facts.accumulate(covered[owner], counts.items())
            pending.clear()

        if not may_have_owners:
            timing['candidatesBypassed'] += 1
        else:
            if single_owner is not None:
                timing['singleOwnerCandidates'] += 1
            checked = 0
            for checked, (index, spans, weight, existing) in enumerate(ownership_rows(), 1):
                if checked % 100000 == 0:
                    timing['positionGroupsScanned'] += 100000
                    report(f'长梗：归属候选 {ordinal+1:,}/{len(collected):,}，已检查 {checked:,} 条证据')
                if not existing:
                    continue
                independent = []
                for start, end in spans:
                    covering = existing.matching(start, end)
                    if covering:
                        for owner in covering:
                            counts = pending[owner]
                            prior = counts.get(index, 0)
                            if not prior:
                                pending_pairs += 1
                            counts[index] = prior + 1
                    else:
                        independent.append((start, end))
                if not independent:
                    independent_count -= weight
                if len(independent) != len(spans):
                    residual.record(index, independent)
                # Flush between documents so each owner counts a document once,
                # even when multiple occurrences are covered by that owner.
                if pending_pairs >= _MAX_PENDING_ABSORBED_PAIRS:
                    flush()
                    pending_pairs = 0
            timing['positionGroupsScanned'] += checked % 100000
            flush()
        dominant = max((row.count for row in covered.values()), default=0)
        shared_trunk = len(covered) > 1 and dominant < .9 * len(original)
        if (len(original) if shared_trunk else independent_count) >= opt.min_count:
            if shared_trunk or not covered:
                support = dict(original_entry)
                admitted = items()
            elif grouped:
                import pickle
                number = -1 - original.candidate  # A separate view of residual body positions.
                original.db.executemany('INSERT INTO hits VALUES(?,?,?,?)',
                    ((number, body, pickle.dumps(spans, protocol=5), len(spans))
                     for body, spans in residual.remaining(items, ownership_rows)))
                support = working_support(original.db, number, text, original.document_count,
                                          defer_senders='sender_counts' not in original_entry)
                admitted = ((index, spans) for index, spans, _ in support['positions'].bodies())
            else:
                positions = freeze_positions(residual.remaining(items, ownership_rows))
                support = _support_from_positions(docs, text, positions)
                admitted = positions.items()
            support["shared_trunk"] = shared_trunk
            from ..artifacts import CURRENT_BUILD
            retained[text] = freeze(support) if CURRENT_BUILD.get() else support
            timing['retainedCandidates'] += 1
            children = owner_matcher.matches(text) - {text} if owner_matcher is not None else None
            if children is None or children:
                for index, spans in admitted:
                    own(index,((start, end, text) for start, end in spans))
            if children:
                for child in children:
                    possible_owners[child] = None if child in possible_owners else support['positions']
        for owner, summary in covered.items():
            absorbed[owner].append(summary.as_dict(text))
    return retained, absorbed


@timed('long', 'shared_expressions')
def _shared_expression_groups(docs, original, retained, absorbed, *, min_overlap=4):
    """Fold attested expansions into an already established shared expression.

    Only a trunk discovered from several non-dominant owners can collect
    expansions. Every observed occurrence of an expansion must contain an
    actual retained trunk position in the same message. A coincidental trunk
    elsewhere in that message is insufficient. Counts remain the trunk's
    existing message union; complete observed bodies are bounded examples,
    never additional support or an alternative search that broadens it.
    """
    from .meme_ownership import SpanEnvelope
    from .meme_storage import EvidenceFacts, WorkingPositions

    seeds = [text for text, entry in retained.items() if entry.get("shared_trunk")]
    if not seeds:
        return {}
    # A residual made from individually seeded family evidence may differ
    # inside a body. In that case every comparison must use message ordinals.
    grouped = (isinstance(original[seeds[0]]["positions"], WorkingPositions)
               and all(isinstance(entry["positions"], WorkingPositions) for entry in retained.values()))
    db = original[seeds[0]]["positions"].db if grouped else None
    facts = EvidenceFacts(docs, body_db=db)

    def items(entry):
        positions = entry['positions']
        return ((body, spans) for body, spans, _weight in positions.bodies()) if grouped else positions.items()

    def offsets_of(core, text):
        offsets, start = [], 0
        while (start := text.find(core, start)) >= 0:
            offsets.append(start)
            start += 1
        return offsets

    def explains(core, core_positions, text):
        offsets = offsets_of(core, text)
        return bool(offsets) and all(
            any((left + offset, left + offset + len(core)) in core_positions.get(index, ())
                for offset in offsets)
            for index, spans in items(original[text]) for left, _right in spans)

    expansions = defaultdict(list)
    matcher = PhraseMatcher(seeds)
    for text in original:
        for core in matcher.matches(text):
            if text != core:
                expansions[core].append(text)

    def closed(core):
        # A shared trunk cannot itself be an internal truncation with an
        # always-present longer literal. Use original, unpartitioned evidence
        # here, so independent shorter uses cannot be erased by partial owners.
        for text in expansions[core]:
            entry = original[text]
            if entry["n"] != original[core]["n"]:
                continue
            offsets = offsets_of(core, text)
            # Original evidence streams in document or body order. Compare
            # one pair of matching keys instead of materializing the projection.
            expansion = iter(items(entry))
            current = next(expansion, None)
            for index, spans in items(original[core]):
                while current is not None and current[0] < index:
                    current = next(expansion, None)
                if current is None or current[0] != index:
                    break
                projected = {left + offset for left, _ in current[1] for offset in offsets}
                if any(start not in projected or end - start != len(core) for start, end in spans):
                    break
            else:
                return False
        return True

    groups = {}
    # A folded truncation must be a literal substring of a verified expansion:
    # every one of its spans has to fit inside that expansion's span. Use this
    # necessary condition before opening disk evidence for unrelated phrases.
    truncations = PhraseMatcher(retained)
    retained_order = {text:index for index,text in enumerate(retained)}
    trunks = sorted((text for text in seeds if closed(text)),
                    key=lambda text: (-retained[text]["n"], len(text), text))
    from ..progress import report
    for ordinal, core in enumerate(trunks, 1):
        report(f'长梗：整理共享表达 {ordinal:,}/{len(trunks):,}')
        if core not in retained:
            continue
        core_positions = {index: set(spans) for index, spans in items(retained[core])}
        merged = []
        for text in expansions[core]:
            # An expansion cannot be explained by fewer documents than it hits.
            if text not in retained or original[text]['n'] > retained[core]['n']:
                continue
            if not explains(core, core_positions, text):
                continue
            merged.append(text)
        if not merged:
            continue
        # A window may start before the core and stop inside it. Fold such
        # truncations only through already verified expansions, never through
        # mere message co-occurrence or a short shared word elsewhere.
        verified_spans = defaultdict(list)
        for text in merged:
            offsets = offsets_of(core, text)
            core_length = len(core)
            for index, spans in items(original[text]):
                cores = core_positions.get(index, ())
                for left, right in spans:
                    for offset in offsets:
                        start = left + offset
                        end = start + core_length
                        if end <= right and (start, end) in cores:
                            verified_spans[index].append((left, right, start, end))
        possible = set().union(*(truncations.matches(text) for text in merged))
        for text in sorted(possible,key=retained_order.__getitem__):
            if text not in retained:
                continue
            if text == core or text in merged:
                continue
            if not all(any(low <= left and right <= high
                           and min(right, core_end) - max(left, core_start) >= min_overlap
                           for low, high, core_start, core_end in verified_spans.get(index, ()))
                       for index, spans in items(original[text])
                       for left, right in spans):
                continue
            merged.append(text)
        # Transfer the folded owners' evidence as a flat union, counting
        # actual positions once when several expansion windows overlap.
        evidence_names = {row["text"] for row in absorbed[core]}
        evidence_names.update(merged)
        evidence_names.update(row["text"] for text in merged for row in absorbed[text])
        evidence_names.discard(core)
        contexts = defaultdict(set)
        for index, spans in core_positions.items():
            contexts[index].update(spans)
        for text in merged:
            for index, spans in items(original[text]):
                contexts[index].update(spans)
        for index, intervals in contexts.items():
            contexts[index] = SpanEnvelope(intervals)
        flat = []
        for text in sorted(evidence_names, key=lambda value: (-len(value), value)):
            if text not in original:
                continue
            def occurrence_counts():
                for index, spans in items(original[text]):
                    if intervals := contexts.get(index):
                        count = sum(intervals.covers(start, end) for start, end in spans)
                        if count:
                            yield index, count

            summary = facts.summarize(text, occurrence_counts())
            if summary['n']:
                flat.append(summary)
        absorbed[core] = flat
        for text in merged:
            del retained[text]
        if grouped:
            from .meme_storage import checked
            positions = retained[core]['positions']
            counts = checked(db.execute('''SELECT b.body,b.weight FROM hits h JOIN bodies b ON b.id=h.body
                                          WHERE h.candidate=? ORDER BY b.weight DESC,b.body LIMIT 24''',
                                        (positions.candidate,)))
        else:
            bodies = Counter(norm for _index, _spans, norm, _source in document_rows(docs, core_positions))
            counts = sorted(bodies.items(), key=lambda row: (-row[1], row[0]))[:24]
        groups[core] = [dict(text=text, count=count) for text, count in counts]
    return groups


def _cohesion(
    candidate: str,
    doc_hits: int,
    total_docs: int,
    token_doc_freq: Dict[str, int],
    cut: Callable[[str], Sequence[str]],
    opt: MemeOptions,
) -> float:
    """凝固度 = log2( P(整串) / prod P(token_i) )，用 doc-freq 近似概率。

    这是把「梗」和「通用短语」分开的关键信号：
      「我都不知道」5.26 /「你怎么知道」4.37 —— 自由组合，低凝固
      「账号余额不足」20.9 /「群主什么时候cos蒂蒂」27.3 —— 固定搭配
    若整串本身就是一个词（切出来只有 1 个 token），凝固度无意义，返回 cohesion_full。
    """
    tokens = list(cut(candidate))
    if len(tokens) < 2:
        return opt.cohesion_full
    if doc_hits <= 0 or total_docs <= 0:
        return 0.0
    p = doc_hits / total_docs
    q = 1.0
    for token in tokens:
        q *= token_doc_freq.get(token, 0) / total_docs
    if q <= 0:
        return opt.cohesion_full
    return math.log2(p / q)


def _fixedness(self_ratio: float, end_ratio: float, cohesion: float, opt: MemeOptions) -> float:
    """「这是一个固定说法，而不是自由组合的通用短语」的判别式。

    max(self_ratio, end_ratio)
        self_ratio = 候选长度 / 所在消息长度（它是不是自己就撑起一条消息）
        end_ratio  = 候选出现在消息末尾的比例（中文里固定说法常在句尾收束）
        取 max 而不是乘：两种「固定」形态各走一路 —— 「我去不早说」self=end=1.0（独立成句），
        「恩情还不完」self=0.48 但 end=1.0（总在句尾）。
    × cohesion_gate
        凝固度软闸门，把「我都不知道」(coh 5.3)、「怎么都这么」(2.9) 这类自由组合压下去。
        但不用硬阈值：coh 在 4 到 12 之间线性过渡，避免误杀「给我整一个」(6.6) 这种
        jieba 切得碎、实际是固定说法的候选。
    """
    if cohesion < opt.cohesion_min:
        return 0.0
    #: cohesion_full == cohesion_min 是合法配置（「只要硬阈值，不要线性过渡」），
    #: 此时分母为 0。退化成阶跃：过了 min 就直接给满。
    span = opt.cohesion_full - opt.cohesion_min
    if span <= 0:
        gate = 1.0
    else:
        gate = min(1.0, (cohesion - opt.cohesion_min) / span)
    return max(self_ratio, end_ratio) * (0.5 + 0.5 * gate)


def _score(count: int, senders: int, span_hours: float, days: int, fixedness: float) -> float:
    """MemeScore = 广度 W × 持久度 P × 固定度 F。

    W = log2(1+n) · log2(1+U)
        次数与人数是**并列必要条件**。单人刷 100 次 W=log2(101)·1≈6.7；
        20 人各说 3 次（n=60,U=20）W≈5.9·4.4≈26。log 压头部。
    P = 1 + log2(1+span_h)/4 + log2(1+D)/4
        「梗 vs 接龙」的唯一硬区分。接龙 0.2h/1 天 => P≈1.05；
        跨月梗 6000h/20 天 => P≈1+3.1+1.1=5.2，差 5 倍。
        各 1/4 个数量级，让 P 只在同 W 量级内起决定作用 —— 否则 5 次但横跨一年的口水话
        会压过 40 次但只活三天的真梗。
    F = fixedness²
        固定度惩罚。模板碎片（「看到大家在」）self_ratio≈0.15 → F≈0.2，
        真梗（「我去不早说」）F=1.0。平方是为了把「半固定」压到中间偏低。
    """
    width = math.log2(1 + count) * math.log2(1 + senders)
    persistence = 1.0 + math.log2(1 + span_hours) / 4.0 + math.log2(1 + days) / 4.0
    return width * persistence * fixedness * fixedness


def _classify(row: Dict[str, object], opt: MemeOptions) -> str:
    """五选一，顺序固定（顺序本身就是规则优先级）。"""
    n = row["n"]
    senders = row["senders"]
    span_h = row["span_h"]
    days = row["days"]
    share = row["top_share"]
    if row["self_ratio"] < 0.30:
        return "模板"
    if row["game_invite"]:
        return "模板"
    if row["fixedness"] < opt.fixedness_min:
        return "通用短语"
    if senders <= 2 and share >= 0.6:
        return "模板"
    if (
        row["burst_share"] >= opt.burst_share_max
        and row["burst_dur_h"] <= opt.burst_dur_max_h
        and n >= 6
    ):
        return "接龙"
    if row["bursts"] <= opt.burst_nb_max and n >= 8:
        return "接龙"
    if (
        row["bursts"] <= opt.meme_burst_nb_max
        and row["burst_share"] >= opt.meme_burst_share_max
        and n >= 6
    ):
        return "接龙"
    if span_h >= 72 and days >= 3 and senders >= opt.meme_min_senders:
        return "梗" if row["cohesion"] >= opt.meme_cohesion_min else "通用短语"
    if span_h <= 24 and senders >= 4:
        return "接龙"
    if senders >= opt.meme_min_senders and days >= 2:
        return "梗" if row["cohesion"] >= opt.meme_cohesion_min else "通用短语"
    return "长尾"


# ------------------------------------------------------------------ 槽位


_SLOT_WINDOW = 6


def _slots(
    candidate: str,
    docs: Sequence[_Doc],
    opt: MemeOptions,
    char_docs: Optional[Dict[str, Sequence[int]]] = None,
) -> Tuple[List[Tuple[str, int]], List[Tuple[str, int]]]:
    """收集候选左右两侧的「槽位填词」，用来区分整句梗与框架梗。

    例：「怎么这么坏」的真实用法是「这青岛怎么这么坏」「你妹的怎么这么坏」——
    左槽位有 20 种不同填词，它其实是一个**框架**，不是固定整句。
    这类候选在 UI 上要展示成「____怎么这么坏」，而不是只显示这几个字。
    """
    left: Counter = Counter()
    right: Counter = Counter()
    if char_docs is None:
        indices: Sequence[int] = range(len(docs))
    else:
        #: 候选出现的文档必定包含候选里的每一个字，所以随便挑一个字的倒排桶
        #: 都是合法超集；挑最短的那个桶，扫的文档数能少两个数量级。
        #: char_docs 按文档下标升序构建，遍历顺序与全量扫描逐项一致，
        #: Counter 的插入顺序（进而 most_common 的平票顺序）也就不变。
        best: Optional[Sequence[int]] = None
        for char in set(candidate):
            bucket = char_docs.get(char)
            if bucket is None:
                return [], []
            if best is None or len(bucket) < len(best):
                best = bucket
        indices = best if best is not None else range(len(docs))
    for index in indices:
        text = docs[index].norm
        start = 0
        while True:
            index = text.find(candidate, start)
            if index < 0:
                break
            start = index + 1
            if index > 0:
                left[text[max(0, index - _SLOT_WINDOW) : index]] += 1
            tail_start = index + len(candidate)
            if tail_start < len(text):
                right[text[tail_start : tail_start + _SLOT_WINDOW]] += 1
    return left.most_common(opt.slots_top), right.most_common(opt.slots_top)


# ------------------------------------------------------------------ 主流程


def mine_memes(
    messages: Sequence,
    *,
    key_of: Callable[[object], str],
    cut: Callable[[str], Sequence[str]],
    options: Optional[MemeOptions] = None,
    format_ts: Optional[Callable[[int], str]] = None,
) -> MemeResult:
    """主入口：消息序列 → 长梗候选列表（已按分数降序、已做子串抑制）。

    messages  需要 .text / .timestamp_ms / .sender，且已按时间升序、已过滤 bot 与系统消息。
    key_of    把 sender 映射成稳定身份 key（同一人多个群名片要归并成一个人）。
    cut       分词函数（主流程注入，保证与热词榜用同一份词典）。
    format_ts 时间戳 → 展示字符串，缺省用 +8 本地时间的 MM-DD HH:MM。

    只有一次分析（取舍页还没建起来的路径）走这里。要在同一份语料上反复换参数，
    先用 build_stage1 建一次缓存，再对每套参数调 mine_memes_cached —— 两条路
    最终都落到同一个 `_run_stage2`，所以结果逐条一致。
    """
    opt = options or MemeOptions()
    docs = build_documents(messages, key_of=key_of, options=opt)
    tokens = [list(cut(doc.norm)) for doc in docs]
    return _run_stage2(docs, tokens, opt, cut=cut, format_ts=format_ts, message_count=len(messages))


def mine_memes_cached(
    stage1: "MemeStage1",
    *,
    cut: Callable[[str], Sequence[str]],
    options: Optional[MemeOptions] = None,
    format_ts: Optional[Callable[[int], str]] = None,
    retain_all: bool = False,
) -> MemeResult:
    """用阶段 1 缓存重跑：同一份语料、换一组参数，省下重建文档与分词（35–50%）。

    与 `mine_memes` 的唯一差别是文档集与 token 从缓存里取（按当前 min_len / doc_cap
    取子集），后面的 A1 / A2 / 收集 / 打分 / 子串抑制**完全照跑**——不缓存中间候选，
    这是四版实现里唯一能保证「重跑结果 == 全新计算」的口径。
    """
    opt = options or MemeOptions()
    docs, tokens = stage1.narrow(opt)
    return _run_stage2(
        docs,
        tokens,
        opt,
        cut=cut,
        format_ts=format_ts,
        message_count=stage1.messages,
        retain_all=retain_all,
    )


class _TokenDocs:
    def __init__(self,tokens,docs):
        self.tokens,self.docs = tokens,docs
    def __len__(self):
        return len(self.docs)
    def __iter__(self):
        from ..artifacts import aligned_columns
        return aligned_columns(self.tokens,self.docs)
    def __getitem__(self,index):
        return self.tokens[index],self.docs[index]


@phrase_working_set
def _run_stage2(
    docs: List["_Doc"],
    tokenized_all: List[List[str]],
    opt: MemeOptions,
    *,
    cut: Callable[[str], Sequence[str]],
    format_ts: Optional[Callable[[int], str]],
    message_count: int,
    retain_all: bool = False,
) -> MemeResult:
    """阶段 2：拿着（文档集, 每篇 token）把候选重算一遍。

    `mine_memes` 与 `mine_memes_cached` 都走这里，参数相同则结果逐条相同。
    """
    fmt = format_ts or _default_format_ts
    tokenized_all = _TokenDocs(tokenized_all,docs)
    from ..progress import report
    report('长梗：统计整句复读')
    a1, persona, body_counts = _stage_a1(docs, opt)
    families = _copypasta_families(a1, opt)
    report('长梗：识别表达家族')
    with span('long', 'families'):
        family_documents = build_families(docs, counts=body_counts)
    del body_counts
    family_candidates = {family["id"]: candidate for family in family_documents
                         if (candidate := _family_candidate(family, opt, fmt)) is not None}
    token_doc_freq: Counter = Counter()
    a2 = _stage_a2(docs, list(a1), cut, opt, tokenized_all, token_doc_freq=token_doc_freq)

    candidates: Dict[str, int] = {}
    for text in sorted(set(a1) | set(a2)):
        count = max(a1.get(text, 0), a2.get(text, 0))
        if count < opt.min_count or not cjk_ratio_ok(text, opt.min_cjk_ratio):
            continue
        if len(set(text)) <= 2:
            continue
        # Exact repeated messages are complete observations even when longer
        # than the A2 phrase window. Never turn a long repeated sentence into
        # an arbitrary max_tokens/max_len fragment.
        limit = min(opt.doc_cap, 300) if text in a1 else opt.max_len
        if not (opt.min_len <= len(text) <= limit):
            continue
        candidates[text] = count

    report('长梗：收集候选原文证据')
    original = _collect(docs, list(candidates), defer_senders=True)
    report('长梗：判定表达归属')
    collected, absorbed = _expression_ownership(
        docs, original, opt, family_documents, family_candidates)
    report('长梗：整理共享表达与派生证据')
    shared_groups = _shared_expression_groups(
        docs, original, collected, absorbed, min_overlap=max(4, opt.min_len))
    # Ownership and shared-trunk checks need positions and message counts.
    # Build per-sender distributions only after absorbed fragments are gone.
    from ..datasets.frozen import freeze
    from .meme_storage import working_sender_support
    with span('long', 'retained_sender_support') as measurement:
        measurement['retained'] = len(collected)
        for text, entry in collected.items():
            if 'sender_counts' not in entry:
                collected[text] = freeze({**entry, **working_sender_support(entry['positions'])})
    report('长梗：汇总评分与上下文')
    total_docs = len(docs)
    rows: List[MemeCandidate] = []
    for text, entry in collected.items():
        count = int(entry["n"])
        if count < opt.min_count:
            continue
        senders = len(entry["senders"])
        with span('long', 'candidate_projections'):
            stamps, self_ratio, end_ratio, left_slots, right_slots = _scoring_evidence(docs, entry, text, opt)
        if not stamps:
            continue
        span_hours = (stamps[-1] - stamps[0]) / 3_600_000.0
        days = len({local_day(ts) for ts in stamps})
        top_share = max(entry["sender_counts"].values()) / count
        doc_hits = int(entry["docHits"])
        cohesion = _cohesion(text, doc_hits, total_docs, token_doc_freq, cut, opt)
        fixedness = _fixedness(self_ratio, end_ratio, cohesion, opt)

        bursts = _bursts(stamps, opt.burst_gap_h)
        biggest = max(bursts, key=len)
        burst_share = len(biggest) / count
        burst_duration_h = (biggest[-1] - biggest[0]) / 3_600_000.0

        # 只有一两种字符的候选没有信息量（「哈哈哈哈」「？？？？」）
        if len(set(text)) <= 2:
            continue

        row = {
            "n": count,
            "senders": senders,
            "span_h": span_hours,
            "days": days,
            "top_share": top_share,
            "self_ratio": self_ratio,
            "end_ratio": end_ratio,
            "cohesion": cohesion,
            "fixedness": fixedness,
            "bursts": len(bursts),
            "burst_share": burst_share,
            "burst_dur_h": burst_duration_h,
            "game_invite": bool(GAME_INVITE_RE.search(text)),
        }
        verdict = _classify(row, opt)
        score = _score(count, senders, span_hours, days, fixedness)
        persona_char = text[-1] if text and text[-1] in persona else None
        if persona_char:
            # 人格扮演模板：即使 self_ratio=1.0、跨度几千小时，也不是「梗」
            verdict = "模板"
            score *= opt.persona_penalty

        rows.append(
            MemeCandidate(
                text=text,
                count=count,
                senders=senders,
                span_hours=span_hours,
                days=days,
                top_share=top_share,
                self_ratio=self_ratio,
                end_ratio=end_ratio,
                cohesion=cohesion,
                fixedness=fixedness,
                bursts=len(bursts),
                burst_share=burst_share,
                burst_duration_h=burst_duration_h,
                score=score,
                verdict=verdict,
                source="shared" if text in shared_groups else "A1" if text in a1 else "A2",
                first_ts=stamps[0],
                last_ts=stamps[-1],
                first_text=fmt(stamps[0]),
                last_text=fmt(stamps[-1]),
                persona=persona_char,
                is_copypasta=text in families,
                left_slots=[(w, c) for w, c in left_slots],
                right_slots=[(w, c) for w, c in right_slots],
                occurrences=int(entry["occurrences"]),
                reuse_episodes=len(bursts),
                contains=absorbed[text],
                variants=shared_groups.get(text, []),
            )
        )

    for family in family_documents:
        candidate = family_candidates.get(family["id"])
        if candidate is not None:
            candidate.contains = absorbed[family["id"]]
            family["_absorbedTexts"] = [fragment["text"] for fragment in candidate.contains]
            family["candidateText"] = candidate.text
            rows.append(candidate)

    # Ownership has already separated complete and independent evidence.
    # Score ordering must never suppress a genuine independent use merely
    # because another retained expression contains the same literal string.
    rows.sort(key=lambda r: (-r.score, -len(r.text), r.text))
    kept: List[MemeCandidate] = rows
    suppressed: List[MemeCandidate] = []

    stats: Dict[str, object] = {
        "messages": message_count,
        "documents": len(docs),
        "stageA1": len(a1),
        "stageA2": len(a2),
        "copypastaFamilies": len(families),
        "candidates": len(candidates),
        "kept": len(kept),
        "suppressed": len(suppressed),
        "ownedFragments": len(candidates) - len(collected),
        "familyCount": len(family_documents),
        **family_documents.diagnostics,
        "families": [{k: v for k, v in row.items() if not k.startswith("_")}
                     for row in family_documents],
    }
    with span('long', 'seal_positions'):
        candidate_evidence = seal_long_positions(docs, collected)
    with span('long', 'seal_documents'):
        source_docs = source_documents(docs)
    return MemeResult(
        candidates=kept if retain_all else kept[: opt.top_n * 5],
        suppressed=suppressed if retain_all else suppressed[:80],
        stats=stats,
        persona_tails=persona,
        candidate_usage={**{text: dict(entry["sender_counts"]) for text, entry in collected.items()},
                         **{family["candidateText"]: dict(Counter(record["sender"]
                              for record in union_records(family)))
                            for family in family_documents if "candidateText" in family}},
        family_documents=family_documents,
        family_options=opt,
        family_records=family_documents,
        _candidate_evidence=candidate_evidence,
        _source_documents=source_docs,
    )


def _scoring_evidence(docs, entry, text, opt):
    positions = entry['positions']
    left, right = Counter(), Counter()

    def add_slots(norm, spans, weight):
        for start, end in spans:
            if start:
                left[norm[max(0, start - _SLOT_WINDOW):start]] += weight
            if end < len(norm):
                right[norm[end:end + _SLOT_WINDOW]] += weight

    if isinstance(positions, WorkingPositions):
        coverage, ending = {}, 0
        for body, norm, spans, weight in positions.scoring_bodies():
            coverage[body] = len(text) / len(norm)
            if any(end == len(norm) for _, end in spans):
                ending += weight
            add_slots(norm, spans, weight)
        if all(ratio == 1.0 for ratio in coverage.values()):
            stamps = [ts for ts, _ in positions.scoring_rows(by_body=True) if isinstance(ts, int)]
            coverage_ratio = 1.0
        else:
            stamps = []

            def ordered_coverage():
                # Preserve the reference sum's floating-point addition order.
                for ts, body in positions.scoring_rows():
                    if isinstance(ts, int):
                        stamps.append(ts)
                    yield coverage[body]

            coverage_ratio = sum(ordered_coverage()) / len(positions)
        ending_ratio = ending / len(positions)
    else:
        stamps = [ts for ts in entry['ts'] if isinstance(ts, int)]
        covers = entry['cover']
        coverage_ratio = sum(c[0] for c in covers) / len(covers)
        ending_ratio = sum(1 for c in covers if c[1]) / len(covers)
        for _, spans, norm, _ in document_rows(docs, positions):
            add_slots(norm, spans, 1)
    stamps.sort()
    return stamps, coverage_ratio, ending_ratio, left.most_common(opt.slots_top), right.most_common(opt.slots_top)


def _family_candidate(family, opt, fmt=None):
    """Promote observed whole variants using their union of message evidence."""
    if family["count"] < opt.min_count:
        return None
    members = family["members"]
    # A validated long-copy family describes complete observed bodies, just
    # like A1. The phrase-discovery window must not truncate those bodies.
    limit = min(opt.doc_cap, MAX_BODY_LEN) if all(len(member["text"]) > 60 for member in members) else opt.max_len
    if any(not opt.min_len <= len(member["text"]) <= limit for member in members):
        return None
    if any(not cjk_ratio_ok(member["text"], opt.min_cjk_ratio) for member in members):
        return None
    representative = min(members, key=lambda member: (-member["count"], member["text"]))["text"]
    records = union_records(family)
    stamps = sorted(record["ts"] for record in records)
    counts = Counter(record["sender"] for record in records)
    bursts = _bursts(stamps, opt.burst_gap_h)
    biggest = max(bursts, key=len)
    n = len(records)
    span = (stamps[-1] - stamps[0]) / 3_600_000
    days = len({local_day(ts) for ts in stamps})
    row = dict(n=n, senders=len(counts), span_h=span, days=days,
               top_share=max(counts.values()) / n, self_ratio=1., end_ratio=1.,
               cohesion=0., fixedness=1., bursts=len(bursts),
               burst_share=len(biggest) / n, burst_dur_h=(biggest[-1] - biggest[0]) / 3_600_000,
               game_invite=any(GAME_INVITE_RE.search(member["text"]) for member in members))
    fmt = fmt or _default_format_ts
    return MemeCandidate(text=representative, count=n, senders=len(counts), span_hours=span,
        days=days, top_share=row["top_share"], self_ratio=1., end_ratio=1.,
        cohesion=row["cohesion"], fixedness=1., bursts=len(bursts), burst_share=row["burst_share"],
        burst_duration_h=row["burst_dur_h"], score=_score(n, len(counts), span, days, 1.),
        # Literal template evidence cannot establish lexical cohesion or turn
        # a common sentence frame into a confirmed meme.
        verdict="模板", source="family", first_ts=stamps[0], last_ts=stamps[-1],
        first_text=fmt(stamps[0]), last_text=fmt(stamps[-1]), occurrences=family_occurrences(family),
        reuse_episodes=len(bursts), variants=[dict(member) for member in members], template=family["template"])


def _bursts(stamps: Sequence[int], gap_hours: float) -> List[List[int]]:
    """按「间隔超过 gap_hours 就是另一次会话」把时间戳切成簇。"""
    gap_ms = gap_hours * 3_600_000.0
    bursts: List[List[int]] = [[stamps[0]]]
    for stamp in stamps[1:]:
        if stamp - bursts[-1][-1] > gap_ms:
            bursts.append([stamp])
        else:
            bursts[-1].append(stamp)
    return bursts


def _default_format_ts(timestamp_ms: int) -> str:
    """毫秒时间戳 → 东八区 MM-DD HH:MM（与报告其它部分同一时区）。"""
    import datetime as _dt

    tz = _dt.timezone(_dt.timedelta(hours=8))
    return _dt.datetime.fromtimestamp(timestamp_ms / 1000.0, tz).strftime("%m-%d %H:%M")


def format_table(candidates: Sequence[MemeCandidate], limit: int = 40) -> str:
    header = "%3s %-24s %4s %3s %8s %3s %7s %s" % (
        "#",
        "文本",
        "次",
        "人",
        "跨度h",
        "天",
        "score",
        "判定",
    )
    lines = [header]
    for i, row in enumerate(candidates[:limit], 1):
        text = row.text if len(row.text) <= 22 else row.text[:21] + "…"
        lines.append(
            "%3d %-24s %4d %3d %8.1f %3d %7.1f %s"
            % (i, text, row.count, row.senders, row.span_hours, row.days, row.score, row.verdict)
        )
    return "\n".join(lines)
