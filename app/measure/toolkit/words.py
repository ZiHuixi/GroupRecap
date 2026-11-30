# -*- coding: utf-8 -*-
"""新词发现（PMI + 邻接熵）与词组二次合并。

从 _archive/old-trees/work/new/analyzer.py 的 _discover_new_words / _merge_word_pairs /
_reprocess_word_frequency 移植，保留全部质量闸门：

* _is_plausible_word 的语言学先验（首尾虚词、重复片段、已知词拼接）
* PMI 的 1-gram 概率必须来自**字符级频次**（不能用分词结果）
* 合并的左半边必须 >= 2 字，右半边单字只允许句末语气词

Reprocessing uses one literal matcher for the discovered vocabulary and
reuses the result of merging identical short token rows. Each occurrence
still contributes its own sender counts and original sample text.
"""

from __future__ import annotations

import math
import re
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import repeat
from typing import Counter as CounterType
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from app.measure.toolkit.segment import Segmenter, is_junk_token, split_sentences
from .matching import PhraseMatcher
from .word_keys import fold_counts, word_key, word_labels

#: n-gram 上限。PMI 对 5 字以上几乎不可能通过，而每提高一档 n 的代价线性增长。
MAX_NGRAM = 5

#: 不能出现在词首的单字：虚词、代词、连词、量词
WORD_LEAD_STOP = frozenset(
    "的了着过吗呢吧啊呀哦嗯哈嘛呗啦哇诶欸"
    "我你他她它咱您"
    "是不没很就都也还又才只把被给让和与或但而所以因为如果"
    "这那哪谁什么怎样么"
    "个些点种样"
)
#: 不能出现在词尾的单字：代词。刻意**不**含「了/吧/吗」这类句末语气词——
#: 「破防了」「裂开吧」是真黑话，把语气词也拉黑会连真词一起杀掉。
WORD_TAIL_STOP = frozenset("我你他她它咱您这那哪谁什么")
#: 合并阶段的额外首字限制：方位/时态单字开头的合并词几乎都是切分残留。
WORD_LEAD_STOP_MERGE = WORD_LEAD_STOP | frozenset("中下里前后时内外的地得着过开起住掉")
#: 新词中间不应出现的标点/空白（切句已经处理大部分，这里兜底）
WORD_BAD_CHARS = re.compile(r"[\s\W_]")
#: 句末语气词：唯一允许作为合并右半边的单字。
SENTENCE_FINAL_PARTICLES = frozenset("了吧吗呢啊呀哦哈嘛呗啦哇咯噢")
GRAMMATICAL_SUFFIXES = SENTENCE_FINAL_PARTICLES | frozenset("的得着过")
#: 纯数字/符号（只在合并阶段用来跳过 token，判词用 is_junk_token）
DIGIT_SYMBOL_PATTERN = re.compile(r"^[\d\W]+$")


@dataclass(frozen=True, slots=True)
class WordMiningOptions:
    """新词发现参数（默认值与原 config.py 一致）。"""

    pmi_threshold: float = 2.0
    entropy_threshold: float = 0.5
    new_word_min_freq: int = 20
    merge_min_freq: int = 30
    merge_min_prob: float = 0.3
    merge_max_len: int = 6
    max_ngram: int = MAX_NGRAM
    #: 是否启用词组二次合并
    enable_merge: bool = True
    #: 最终 topWords 长度
    top_n: int = 200
    #: 词长闸门
    min_word_len: int = 1
    max_word_len: int = 10
    #: 最低词频
    min_freq: int = 1
    #: 单字词的「独立性」闸门：单独成句/句首句尾占比，以及绝对次数。
    #: 没有这道闸门，「的」「不」「都」会霸榜——它们不是这个群的语言特征。
    single_min_solo_ratio: float = 0.01
    single_min_solo_count: int = 5


def calculate_entropy(neighbor_freq: Mapping[str, int]) -> float:
    """邻接熵。"""

    total = sum(neighbor_freq.values())
    if total <= 0:
        return 0.0
    entropy = 0.0
    for freq in neighbor_freq.values():
        if freq <= 0:
            continue
        p = freq / total
        entropy -= p * math.log2(p)
    return entropy


def is_plausible_word(word: str, freq_dict: Optional[Mapping[str, int]] = None, *,
                      max_length: int = MAX_NGRAM) -> bool:
    """新词合法性剪枝：首尾虚词、长度、字符类型、已知词的纯拼接。

    邻接熵 + PMI 只保证「这个串内部结合紧、外部能自由替换」，
    并不保证它是一个「词」。这一层用语言学先验把明显的垃圾挡掉。
    """

    if not word or len(word) < 2 or len(word) > max_length:
        return False
    if WORD_BAD_CHARS.search(word):
        return False
    if word[0] in WORD_LEAD_STOP or word[-1] in WORD_TAIL_STOP:
        return False
    # 由重复片段构成（"上号上号"、"yydsyyds"）是复制粘贴痕迹，不是新词。
    # 只在长度 >= 4 时判，否则会误杀「绝绝」这种叠字黑话。
    half = len(word) // 2
    if len(word) >= 4 and len(word) % 2 == 0 and word[:half] == word[half:]:
        return False
    # 子串剪枝：左右两半都是 jieba 已认识的**多字**词，大概率是两条独立
    # 成分被邻接熵拼在一起（「住了」+「摸鱼中」）。要求两侧都 >= 2 字，
    # 否则单字必然在词典里，会把「蚌埠住」这类真词误杀。
    if freq_dict:
        for i in range(2, len(word) - 1):
            left, right = word[:i], word[i:]
            if freq_dict.get(left) and freq_dict.get(right):
                return False
    return True


@dataclass(slots=True)
class WordMiningResult:
    """新词发现结果。"""

    discovered: Set[str]
    merged: Dict[str, Tuple[str, str, int, float]]
    #: 合并后的词频
    word_freq: CounterType[str]
    #: 每个词贡献最多的发言人
    word_contributors: Dict[str, CounterType[str]]
    #: 每个词的例句
    word_samples: Dict[str, List[str]]
    #: 实际使用的交替正则命中的消息数（用于核对 15.5x 那个优化）
    regex_hits: int = 0
    scanned_messages: int = 0
    #: 单字独立性统计（finalize 用）
    single_char_stats: Dict[str, Tuple[int, float, float]] = field(default_factory=dict)
    #: 自动发现的可核对证据；documentFreq 按消息计，不把单条刷屏当多条支持。
    discovery_evidence: Dict[str, Dict[str, float | int]] = field(default_factory=dict)
    #: 进入最终 token 词频的自动候选及次数；未应用的新词不强行切开原 token。
    applied_terms: Dict[str, int] = field(default_factory=dict)
    unapplied_discovered: Set[str] = field(default_factory=set)
    word_forms: Dict[str, CounterType[str]] = field(default_factory=dict)
    word_labels: Dict[str, str] = field(default_factory=dict)
    replay_priorities: Dict[str, float] = field(default_factory=dict)

    def applied_count(self, original: str) -> int:
        """Count the observed candidate spelling, retaining legacy result support."""
        key = word_key(original)
        forms = self.word_forms.get(key)
        return forms.get(original, 0) if forms is not None else self.word_freq.get(key, 0)


def _text_weights(texts):
    from ..artifacts import ColumnSequence
    from ..datasets.lexical_rows import LexicalRows

    if isinstance(texts, ColumnSequence) and isinstance(texts.rows, LexicalRows) and texts.column == 0:
        return texts.rows.body_weights()
    return Counter(texts).items()


def _split_all(texts: Sequence[str]) -> List[str]:
    """先把所有文本切成句子，两个 pass 共用（切句本身不便宜）。"""

    sentences: List[str] = []
    extend = sentences.extend
    for text in texts:
        extend(split_sentences(text))
    return sentences


def _ngram_frequencies(
    sentences: Sequence[str] | Mapping[str, int], max_ngram: int
) -> Tuple[CounterType[str], CounterType[str]]:
    """按唯一句子加权计频；非重复句保持 Counter.update 的批量快路径。"""

    ngram_freq: CounterType[str] = Counter()
    char_freq: CounterType[str] = Counter()
    weighted = sentences if isinstance(sentences, Mapping) else Counter(sentences)
    single_sentences = [sentence for sentence, weight in weighted.items() if weight == 1]
    repeated_sentences = [(sentence, weight) for sentence, weight in weighted.items() if weight != 1]
    char_freq.update(char for sentence in single_sentences for char in sentence)
    for sentence, weight in repeated_sentences:
        for char, count in Counter(sentence).items():
            char_freq[char] += count * weight

    for n in range(2, max_ngram + 1):
        long_sentences = [sentence for sentence in single_sentences if len(sentence) >= n]
        ngram_freq.update(sentence[i:i + n] for sentence in long_sentences
                          for i in range(len(sentence) - n + 1))
        for sentence, weight in repeated_sentences:
            if len(sentence) < n:
                continue
            counts = Counter(sentence[i : i + n] for i in range(len(sentence) - n + 1))
            for gram, count in counts.items():
                ngram_freq[gram] += count * weight
    return ngram_freq, char_freq


def _cuts_latin_word(text: str, offset: int) -> bool:
    """Chinese characters and punctuation can border an ASCII word or identifier."""
    if not 0 < offset < len(text):
        return False
    left, right = text[offset - 1], text[offset]
    return left.isascii() and right.isascii() and left.isalnum() and right.isalnum()


class WordMiner:
    """一次新词发现流程。所有状态都在实例上，可并发跑多份。"""

    __slots__ = ("options", "_segmenter", "_discovery_evidence", "_allow_latin_fragments")

    def __init__(self, options: Optional[WordMiningOptions] = None, segmenter: Optional[Segmenter] = None,
                 *, allow_latin_fragments: bool = False) -> None:
        self.options = options or WordMiningOptions()
        self._segmenter = segmenter
        self._discovery_evidence = {}
        self._allow_latin_fragments = allow_latin_fragments

    def discover(
        self,
        texts: Sequence[str],
        tokens_per_text: Sequence[Sequence[str]],
        *,
        freq_dict: Optional[Mapping[str, int]] = None,
        senders_per_text: Optional[Sequence[str]] = None,
        blocked_words: Iterable[str] = (),
        protected_words: Iterable[str] = (),
        protected_token_spans: Optional[Sequence[Iterable[int]]] = None,
    ) -> WordMiningResult:
        """跑完整流程：发现新词 -> 合并词组 -> 重算词频。

        `texts` 与 `tokens_per_text` 必须等长且一一对应（后者是前者的分词结果）；
        `senders_per_text` 若给了也必须等长。不等长会直接 ValueError，而不是
        在循环里抛 IndexError —— 那会让调用方以为是自己数据坏了一部分。
        """

        if len(texts) != len(tokens_per_text):
            raise ValueError(
                "texts 与 tokens_per_text 必须等长：%d != %d" % (len(texts), len(tokens_per_text))
            )
        if senders_per_text is not None and len(senders_per_text) != len(texts):
            raise ValueError(
                "senders_per_text 必须与 texts 等长：%d != %d" % (len(senders_per_text), len(texts))
            )
        if protected_token_spans is not None and len(protected_token_spans) != len(texts):
            raise ValueError("protected_token_spans 必须与 texts 等长")

        # freq_dict 是「已知词表」，用来做子串剪枝：左右两半都是已知多字词
        # 的候选直接丢（「住了」+「摸鱼中」被熵粘起来的那种）。
        # 调用方忘了传就等于把这道闸门整个关掉 —— 既然构造时给了 segmenter，
        # 就拿它的词典补上，别让网关的强度取决于调用姿势。
        if freq_dict is None and self._segmenter is not None:
            freq_dict = self._segmenter.known_words

        blocked_words = frozenset(blocked_words)
        protected_words = frozenset(protected_words)
        self._discovery_evidence = {}
        blocked_keys = {word_key(word) for word in blocked_words}
        discovered = {word for word in self._discover_new_words(texts, freq_dict)
                      if word_key(word) not in blocked_keys}
        # 过滤后的 token 不一定相邻：空白、停用词、被排除词均是不可跨越的边界。
        if self.options.enable_merge:
            from ..artifacts import aligned_columns
            from ..datasets.lexical_rows import LexicalRows
            token_rows = getattr(tokens_per_text, 'rows', None)
            if (isinstance(token_rows, LexicalRows) and getattr(texts, 'rows', None) is token_rows
                    and texts.column == 0 and tokens_per_text.column == 5):
                bounded_tokens = ((_bounded_tokens(text, words), weight)
                                  for text, words, weight in token_rows.token_weights('filtered'))
            else:
                bounded_tokens = ((_bounded_tokens(text, words), 1)
                                  for text, words in aligned_columns(texts, tokens_per_text))
            merged = self._merge_word_pairs(bounded_tokens, weighted=True)
        else:
            merged = {}
        merged = {word: evidence for word, evidence in merged.items() if word_key(word) not in blocked_keys}
        result = self._reprocess(texts, tokens_per_text, discovered, merged, senders_per_text,
                                 blocked_words=blocked_words, protected_words=protected_words,
                                 protected_token_spans=protected_token_spans,
                                 term_support={
                                     **{word: evidence["freq"]
                                        for word, evidence in self._discovery_evidence.items()},
                                     **{word: evidence[2] for word, evidence in merged.items()},
                                 })
        result.single_char_stats = analyze_single_chars(texts)
        result.discovery_evidence = {word: self._discovery_evidence[word]
                                     for word in sorted(discovered) if word in self._discovery_evidence}
        result.applied_terms = {word: count for word in sorted(discovered | set(merged))
                                if (count := result.applied_count(word)) > 0}
        result.unapplied_discovered = discovered - result.applied_terms.keys()
        return result

    # ---------------------------------------------------------------- discover

    def _discover_new_words(
        self,
        texts: Sequence[str],
        freq_dict: Optional[Mapping[str, int]],
    ) -> Set[str]:
        """三阶段：计频 -> PMI 剪枝 -> 只给 PMI 通过的候选建邻接表算熵。

        原实现是「先给全部高频候选建邻接表，再算 PMI 和熵」。实测真实数据：
        freq>=20 的候选 6463 个，PMI 能砍到 2758 个（0.08s），而建邻接表是
        按句子全量扫描的——先算 PMI 再建表能少 57% 的字典插入。
        PMI 只依赖 ngram/char 频次，与邻接无关，所以这个顺序调换是安全的。
        """

        self._discovery_evidence = {}
        # 重复整条消息与共享子句只计算一次，然后以真实消息次数加权。
        documents = [(tuple(split_sentences(text)), weight) for text, weight in _text_weights(texts)]
        sentences: CounterType[str] = Counter()
        for parts, weight in documents:
            for sentence in parts:
                sentences[sentence] += weight
        ngram_freq, char_freq = _ngram_frequencies(sentences, self.options.max_ngram)
        min_freq = self.options.new_word_min_freq
        recovery_min_freq = max(3, (min_freq + 1) // 2)

        # PMI 的 1-gram 概率必须来自「字符级频次」，不能用分词结果：
        # jieba 认识「蚌埠」「绝绝」这类词时会整体切成一个 token，导致单字
        # freq 为 0；原实现更糟——只查 2..5 字表，1-gram 一律取 0，于是
        # len==2 / len==3 的候选在数学上恒被拒绝。
        total_chars = sum(char_freq.values()) or 1
        entropy_threshold = self.options.entropy_threshold
        pmi_threshold = self.options.pmi_threshold
        candidates: Set[str] = set()
        candidate_pmi: Dict[str, float] = {}

        for word, freq in ngram_freq.items():
            recovering = freq < min_freq
            if recovering and (freq < recovery_min_freq or len(word) < 4 or not freq_dict
                               or self._segmenter is None):
                continue
            if not is_plausible_word(word, max_length=self.options.max_ngram):
                continue
            if freq_dict and self._segmenter is not None:
                parts = self._segmenter.cut(word)
                if (len(parts) > 1 and all(len(part) >= 2 and freq_dict.get(part)
                                           for part in parts)):
                    continue
                if recovering and not (
                    all('\u4e00' <= char <= '\u9fff' for char in word)
                    and len(parts) > 1
                    and any(len(part) >= 2 and not freq_dict.get(part)
                            and 5 * freq >= 4 * ngram_freq[part] for part in parts)
                    and any(ngram_freq[word[start:start + 2]] >= min_freq
                            for start in range(len(word) - 1))
                ):
                    continue
            min_pmi = float("inf")
            for i in range(1, len(word)):
                left, right = word[:i], word[i:]
                left_freq = char_freq[left] if len(left) == 1 else ngram_freq.get(left, 0)
                right_freq = char_freq[right] if len(right) == 1 else ngram_freq.get(right, 0)
                if left_freq <= 0 or right_freq <= 0:
                    min_pmi = 0.0
                    break
                min_pmi = min(min_pmi, math.log2((freq * total_chars) / (left_freq * right_freq)))
            if min_pmi == float("inf") or min_pmi < pmi_threshold:
                continue
            candidates.add(word)
            candidate_pmi[word] = min_pmi

        if not candidates:
            return set()

        left_neighbors: Dict[str, CounterType[str]] = defaultdict(Counter)
        right_neighbors: Dict[str, CounterType[str]] = defaultdict(Counter)

        sentence_candidates: Dict[str, Set[str]] = {}
        for sentence, weight in sentences.items():
            length = len(sentence)
            seen: Set[str] = set()
            interior = (set() if self._allow_latin_fragments else
                        {offset for offset in range(1, length) if _cuts_latin_word(sentence, offset)})
            for n in range(2, min(self.options.max_ngram, length) + 1):
                for i in range(length - n + 1):
                    gram = sentence[i : i + n]
                    if gram not in candidates or i in interior or i + n in interior:
                        continue
                    seen.add(gram)
                    left_neighbors[gram][sentence[i - 1] if i else "<BOS>"] += weight
                    right_neighbors[gram][sentence[i + n] if i + n < length else "<EOS>"] += weight
            if seen:
                sentence_candidates[sentence] = seen

        document_freq: CounterType[str] = Counter()
        for parts, weight in documents:
            seen = set()
            for part in parts:
                seen.update(sentence_candidates.get(part, ()))
            for word in seen:
                document_freq[word] += weight

        discovered: Set[str] = set()
        # freq=1 是调用方明确允许的一次性候选；更高词频至少需要两条消息支持。
        min_documents = min(2, max(1, min_freq))
        for word in candidates:
            # Raw substrings provide the PMI denominators. Only occurrences
            # at valid word boundaries contribute to the candidate itself.
            frequency = sum(left_neighbors[word].values())
            if not frequency:
                continue
            min_pmi = candidate_pmi[word] + math.log2(frequency / ngram_freq[word])
            if min_pmi < pmi_threshold:
                continue
            left_entropy = calculate_entropy(left_neighbors[word])
            right_entropy = calculate_entropy(right_neighbors[word])
            if document_freq[word] < min_documents or min(left_entropy, right_entropy) < entropy_threshold:
                continue
            if frequency < min_freq and (
                frequency != ngram_freq[word]
                or document_freq[word] < recovery_min_freq
                or min(left_entropy, right_entropy) < max(1, entropy_threshold)
            ):
                continue
            discovered.add(word)
            self._discovery_evidence[word] = {
                "freq": frequency, "documentFreq": document_freq[word],
                "minPMI": min_pmi, "leftEntropy": left_entropy,
                "rightEntropy": right_entropy,
                # 边界标记参与熵，但 accessor variety 只统计真实相邻字符种类。
                "leftAccessorVariety": len(left_neighbors[word].keys() - {"<BOS>"}),
                "rightAccessorVariety": len(right_neighbors[word].keys() - {"<EOS>"}),
            }

        # A lower-frequency name must explain a recurring interior fragment.
        # Admitting it requires strong cohesion and diverse contexts above.
        for word in tuple(discovered):
            if ngram_freq[word] >= min_freq:
                continue
            if word[-1] in GRAMMATICAL_SUFFIXES or not any(
                fragment in discovered and ngram_freq[fragment] >= min_freq
                for fragment in (word[start:start + 2] for start in range(len(word) - 1))
            ):
                discovered.remove(word)
                del self._discovery_evidence[word]
        return discovered

    # ------------------------------------------------------------------ merge

    def _merge_word_pairs(
        self,
        tokens_per_text: Iterable[Sequence[str]],
        *, weighted=False,
    ) -> Dict[str, Tuple[str, str, int, float]]:
        """词组合并：复用 pass1 缓存的 token，合并在单条消息内进行。"""

        bigram_counter: CounterType[Tuple[str, str]] = Counter()
        word_right_counter: CounterType[str] = Counter()
        pair_documents: CounterType[Tuple[str, str]] = Counter()
        max_len = self.options.merge_max_len
        min_freq = self.options.merge_min_freq
        min_prob = self.options.merge_min_prob

        @lru_cache(maxsize=32768)
        def eligible(word):
            return bool(word) and DIGIT_SYMBOL_PATTERN.match(word) is None

        rows = tokens_per_text if weighted else ((words, 1) for words in tokens_per_text)
        for words, weight in rows:
            valid = [eligible(word) for word in words]
            seen = set()
            for i in range(len(words) - 1):
                if not valid[i] or not valid[i + 1]:
                    continue
                w1, w2 = words[i], words[i + 1]
                # The denominator includes every eligible adjacency, even
                # when its pair can never pass the merge rules.
                word_right_counter[w1] += weight
                if (len(w1) < 2 or w1[0] in WORD_LEAD_STOP_MERGE or len(w1) + len(w2) > max_len
                        or (len(w2) < 2 and w2 not in SENTENCE_FINAL_PARTICLES)):
                    continue
                pair = (w1, w2)
                bigram_counter[pair] += weight
                seen.add(pair)
            pair_documents.update(dict.fromkeys(seen, weight))

        merged: Dict[str, Tuple[str, str, int, float]] = {}

        for (w1, w2), count in bigram_counter.items():
            if count < min_freq or pair_documents[(w1, w2)] < min(2, max(1, min_freq)):
                continue
            total_right = word_right_counter[w1]
            if total_right <= 0:
                continue
            prob = count / total_right
            if prob < min_prob:
                continue
            candidate = w1 + w2
            if not is_plausible_word(candidate, max_length=max_len):
                continue
            merged[candidate] = (w1, w2, count, prob)

        return merged

    # -------------------------------------------------------------- reprocess

    def _reprocess(
        self,
        texts: Sequence[str],
        tokens_per_text: Sequence[Sequence[str]],
        discovered: Set[str],
        merged: Dict[str, Tuple[str, str, int, float]],
        senders_per_text: Optional[Sequence[str]] = None,
        *,
        blocked_words: Iterable[str] = (),
        protected_words: Iterable[str] = (),
        protected_token_spans: Optional[Sequence[Iterable[int]]] = None,
        term_support: Optional[Mapping[str, int]] = None,
    ) -> WordMiningResult:
        """把新词合并回词频表。

        原实现是 jieba.add_word() 之后整篇重新 cut。两个问题：
        1. add_word 写的是进程级全局词典，A 用户发现的词会污染 B 用户的分词；
        2. 整篇重切等于把 pass1 的分词成本再付一次。
        在原文上选择互不重叠的词，再把这些词替换进基础分词。
        """

        word_freq: CounterType[str] = Counter()
        word_samples: Dict[str, List[str]] = defaultdict(list)
        word_contributors: Dict[str, CounterType[str]] = defaultdict(Counter)
        word_forms: Dict[str, CounterType[str]] = defaultdict(Counter)

        new_terms = set(discovered) | set(merged)
        max_len = max((len(w) for w in new_terms), default=0)
        term_matcher = PhraseMatcher(new_terms) if new_terms and self._segmenter is None else None
        support = term_support or {}
        priorities = _term_priorities(new_terms, support, self._discovery_evidence)
        matches_term = term_matcher.contains if term_matcher else None
        term_prefixes = frozenset(word[:end] for word in new_terms for end in range(1, len(word) + 1))
        dominated_terms = {
            term for term in new_terms
            if any(term[start:end] in new_terms
                   and support.get(term[start:end], 0) > support.get(term, 0)
                   for start in range(len(term)) for end in range(start + 1, len(term) + 1)
                   if end - start < len(term))
        }
        blocked_pattern = re.compile(_alternation(blocked_words).pattern, re.IGNORECASE | re.ASCII) if blocked_words else None
        protected_words = frozenset(word_key(word) for word in protected_words)
        hits = 0

        def merge_token_pairs(text, words, protected):
            if not matches_term(text):
                return False, words
            return True, _greedy_merge(words, new_terms, max_len,
                                       blocked_pattern=blocked_pattern,
                                       protected_words=protected_words,
                                       protected_token_indices=protected,
                                       token_spans=_align_token_spans(text, words),
                                       term_prefixes=term_prefixes,
                                       term_support=support,
                                       dominated_terms=dominated_terms)

        reprocess = (final_word_assigner(priorities, blocked_words, protected_words,
                                         allow_latin_fragments=self._allow_latin_fragments)
                     if self._segmenter is not None else merge_token_pairs)
        cached = lru_cache(maxsize=16384)(reprocess)
        senders = senders_per_text if senders_per_text is not None else repeat("")
        from ..artifacts import aligned_columns
        from ..datasets.lexical_rows import LexicalRows
        lexical = getattr(texts, 'rows', None)
        weighted = (isinstance(lexical, LexicalRows) and protected_token_spans is None
                    and all(getattr(column, 'rows', None) is lexical and column.column == index
                            for column, index in ((texts, 0), (tokens_per_text, 5), (senders, 1))))

        def finalized(text, words, protected=()):
            matched, final_words = False, words
            if new_terms:
                if not protected and len(text) <= 128 and len(words) <= 24:
                    matched, final_words = cached(text, tuple(words), ())
                else:
                    matched, final_words = reprocess(text, words, protected)
            return matched, tuple((word_key(word), word) for raw in final_words if (word := raw.strip()))

        if weighted:
            # All occurrences of a frozen body share the same final word list.
            # The first 30 occurrences of every body suffice for every word's
            # first 30 samples, taken in the original cross-body message order.
            fast = lru_cache(maxsize=16384)(finalized)

            def body_words(text, words):
                return fast(text, words) if len(text) <= 128 and len(words) <= 24 else finalized(text, words)

            for sender_key, words, weight, text in lexical.person_token_weights(include_text='cleaned'):
                matched, final_words = body_words(text, words)
                hits += matched * weight
                for key, word in final_words:
                    word_freq[key] += weight
                    word_forms[key][word] += weight
                    if sender_key:
                        word_contributors[key][sender_key] += weight
            for text, words in lexical.text_sample_rows(30):
                _, final_words = body_words(text, words)
                for key, _ in final_words:
                    if len(word_samples[key]) < 30:
                        word_samples[key].append(text)
        else:
            protection = protected_token_spans if protected_token_spans is not None else repeat(())
            for (text, words, sender_key), protected in zip(aligned_columns(texts, tokens_per_text, senders), protection):
                matched, final_words = finalized(text, words, protected)
                hits += matched
                for key, word in final_words:
                    word_freq[key] += 1
                    word_forms[key][word] += 1
                    if sender_key:
                        word_contributors[key][sender_key] += 1
                    if len(word_samples[key]) < 30:
                        word_samples[key].append(text)

        return WordMiningResult(
            discovered=discovered,
            merged=merged,
            word_freq=word_freq,
            word_contributors=word_contributors,
            word_samples=word_samples,
            regex_hits=hits,
            scanned_messages=len(texts),
            replay_priorities=priorities,
            word_forms=dict(word_forms),
            word_labels=word_labels(word_forms, getattr(self._segmenter, 'preferred_words', ())),
        )


def _term_priorities(new_terms, support, evidence):
    # Length and cohesion keep frequent fragments from eclipsing better
    # supported full forms. Frequency still regularizes weak extensions.
    priorities = {
        word: math.log2(max(1, support.get(word, 0))) + len(word)
              + evidence.get(word, {}).get('minPMI', 0) / 2
        for word in new_terms
    }
    for word in sorted(new_terms, key=len):
        if word[-1] in GRAMMATICAL_SUFFIXES and word[:-1] in new_terms:
            priorities[word] = min(priorities[word], priorities[word[:-1]] - 1)
    return priorities


def _final_word_spans(priorities, blocked_words, protected_words, *, allow_latin_fragments=False):
    priorities = dict(priorities)
    matcher = PhraseMatcher(priorities)
    blocked = re.compile(_alternation(blocked_words).pattern, re.IGNORECASE | re.ASCII) if blocked_words else None
    protected = frozenset(map(word_key, protected_words))

    def resolve(text, words, protected_indices):
        if priorities and matcher.contains(text):
            return True, _discovered_positions(text, words, matcher, blocked, protected, protected_indices, priorities,
                                               allow_latin_fragments=allow_latin_fragments)
        return False, None

    return resolve


def final_word_assigner(priorities, blocked_words, protected_words, *, allow_latin_fragments=False):
    """Produce the final token sequence using the same spans as the audit."""
    spans = _final_word_spans(priorities, blocked_words, protected_words, allow_latin_fragments=allow_latin_fragments)

    def assign(text, words, protected_indices):
        matched, positions = spans(text, words, protected_indices)
        return matched, words if positions is None else tuple(positions[start] for start in sorted(positions))

    return assign


def counted_word_resolver(mining, blocked_words, protected_words, *, allow_latin_fragments=False):
    """Replay final word assignments using the same corpus vocabulary as counting."""
    spans = _final_word_spans(mining.replay_priorities, blocked_words, protected_words,
                             allow_latin_fragments=allow_latin_fragments)

    def resolve(text, words, protected_indices, base_words):
        _, positions = spans(text, words, protected_indices)
        if positions is not None:
            return sorted(positions.items())
        # Anchor retained tokens against the full base sequence so a stopword
        # that contains the queried spelling cannot steal its highlight.
        retained = set(words)
        return [(span[0], word) for word, span in zip(base_words, _align_token_spans(text, base_words))
                if span is not None and word in retained]

    return resolve


def _discovered_positions(text, words, matcher, blocked_pattern, protected_words,
                          protected_indices, priorities, *, allow_latin_fragments=False):
    """Apply discovered terms even when the base tokenizer cuts through a token."""

    token_spans = _align_token_spans(text, words)
    if any(span is None for span in token_spans):
        return None

    starts = [span[0] for span in token_spans]
    ends = [span[1] for span in token_spans]
    protected = set(protected_indices)
    if protected_words:
        protected.update(index for index, word in enumerate(words) if word_key(word) in protected_words)
    candidates = sorted(matcher.spans(text),
                        key=lambda hit: (-priorities[hit[0]], -(hit[2] - hit[1]), hit[1], hit[0]))
    occupied = bytearray(len(text))
    replacements = {}
    for word, start, end in candidates:
        if not allow_latin_fragments and (_cuts_latin_word(text, start) or _cuts_latin_word(text, end)):
            continue
        if any(occupied[start:end]):
            continue
        if blocked_pattern and blocked_pattern.search(word):
            continue
        first, stop = bisect_right(ends, start), bisect_left(starts, end)
        if first >= stop or any(index in protected for index in range(first, stop)):
            continue
        # Priority order is independent of text order. Either side of an
        # accepted span can still contain another independent occurrence.
        occupied[start:end] = b'\x01' * (end - start)
        replacements[start] = word

    if not replacements:
        return None

    for start, end in token_spans:
        while start < end:
            if occupied[start]:
                start += 1
                continue
            stop = occupied.find(b'\x01', start, end)
            if stop == -1:
                stop = end
            replacements[start] = text[start:stop]
            start = stop
    return replacements


def _alternation(terms: Iterable[str]) -> re.Pattern:
    """把词表编译成单条交替正则（长词优先）。"""

    ordered = sorted((t for t in terms if t), key=len, reverse=True)
    if not ordered:
        return re.compile(r"(?!)")  # 永不匹配
    return re.compile("|".join(re.escape(t) for t in ordered))


def _align_token_spans(text: str, words: Sequence[str]) -> List[Optional[Tuple[int, int]]]:
    """把保留下来的 token 按原顺序定位；未知 token 不猜位置，也不跨越它合并。

    过滤前的原始偏移不在当前接口内：同形 token 若也出现在先前被删掉的大词里，
    只能定位到最早匹配，可能漏掉真实的后续合并。保守保留原 token，不补造计数；
    完全消除此歧义需要分词阶段提供字符偏移。
    """

    spans: List[Optional[Tuple[int, int]]] = []
    cursor = 0
    for word in words:
        start = text.find(word, cursor) if word else -1
        if start < 0:
            spans.append(None)
        else:
            cursor = start + len(word)
            spans.append((start, cursor))
    return spans


def _bounded_tokens(text: str, words: Sequence[str]) -> List[str]:
    """只给计邻接用的序列插入空边界，不改变人工拆词使用的原 token 下标。"""

    bounded: List[str] = []
    previous_end = None
    for word, span in zip(words, _align_token_spans(text, words)):
        if span is None or previous_end is not None and span[0] != previous_end:
            bounded.append("")
        bounded.append(word if span is not None else "")
        previous_end = span[1] if span is not None else None
    return bounded


def _greedy_merge(words: Sequence[str], new_terms: Set[str], max_len: int, *,
                  blocked_pattern=None, protected_words=frozenset(), protected_token_indices=(),
                  token_spans: Optional[Sequence[Optional[Tuple[int, int]]]] = None,
                  term_prefixes: Optional[Set[str]] = None,
                  term_support: Optional[Mapping[str, int]] = None,
                  dominated_terms: Optional[Set[str]] = None) -> List[str]:
    """在 token 序列上做贪心最长匹配合并。"""

    merged: List[str] = []
    i = 0
    total = len(words)
    protected_token_indices = frozenset(protected_token_indices)
    protected_words = frozenset(word_key(word) for word in protected_words)
    term_support = term_support or {}
    if dominated_terms is None:
        dominated_terms = set()
    if term_prefixes is None:
        term_prefixes = frozenset(word[:end] for word in new_terms for end in range(1, len(word) + 1))
    # 每个起点能连续使用多少个 token，只算一次。逐候选切片检查会把热路径变成 O(n*k²)。
    run_lengths = None
    if token_spans is not None:
        run_lengths = [0] * total
        for index in range(total - 1, -1, -1):
            span = token_spans[index]
            if span is not None:
                run_lengths[index] = 1
                if index + 1 < total and token_spans[index + 1] is not None and span[1] == token_spans[index + 1][0]:
                    run_lengths[index] += run_lengths[index + 1]
    while i < total:
        if word_key(words[i]) in protected_words or i in protected_token_indices:
            merged.append(words[i])
            i += 1
            continue
        limit = min(max_len, total - i)
        if run_lengths is not None:
            limit = min(limit, run_lengths[i])
        candidate = ""
        best, best_size = None, 0
        for offset in range(limit):
            index = i + offset
            if offset and (word_key(words[index]) in protected_words or index in protected_token_indices):
                break
            candidate += words[index]
            if len(candidate) > max_len or candidate not in term_prefixes:
                break
            if candidate in new_terms and candidate not in dominated_terms:
                if blocked_pattern is None or blocked_pattern.search(candidate) is None:
                    current_support = term_support.get(candidate, 0)
                    best_support = term_support.get(best, 0) if best is not None else -1
                    if current_support > best_support or current_support == best_support and offset + 1 > best_size:
                        best, best_size = candidate, offset + 1
        if best is not None:
            merged.append(best)
            i += best_size
        else:
            merged.append(words[i])
            i += 1
    return merged

# --------------------------------------------------------------- 单字独立性

#: 算作「有效字符」的字符（中文 + 英文字母）。数字和标点不参与独立性统计。
_VALID_CHAR_PATTERN = re.compile(r"[\u4e00-\u9fffa-zA-Z]")
#: `_VALID_CHAR_PATTERN` 的补集。用它做一次 search 就能判定「整条消息是否
#: 全是有效字符」，比逐字符 match 少掉 N 次 Python 函数调用（判定语义等价）。
_INVALID_CHAR_PATTERN = re.compile(r"[^\u4e00-\u9fffa-zA-Z]")
#: 算作「断句边界」的标点
_SINGLE_CHAR_PUNCT = frozenset("，。！？；：、""''（）【】《》,.!?;:()[]<>~～…—-+*/\\|@#$%^&*_= \t\n\r")


def analyze_single_chars(texts: Sequence[str]) -> Dict[str, Tuple[int, float, float]]:
    """单字独立性：单独成句 + 位于句首句尾的比例。

    为什么需要这道闸门：中文里「的」「不」「都」「还」这类高频虚词如果
    只看词频会霸占 topWords 前 20，但它们不是**这个群**的语言特征。
    原实现用「独立性」筛：一个真正常用的单字（"喵"、"草"、"6"）会经常
    单独成句或出现在句子首尾，而纯语法虚词几乎总是嵌在句中。

    返回 {char: (total, independent, ratio)}，ASCII 字母使用统一小写键。
    """

    total_count: CounterType[str] = Counter()
    solo_count: CounterType[str] = Counter()
    boundary_count: CounterType[str] = Counter()
    match = _VALID_CHAR_PATTERN.match
    invalid_search = _INVALID_CHAR_PATTERN.search
    punctuation = _SINGLE_CHAR_PUNCT

    for text, weight in _text_weights(texts):
        length = len(text)
        # 快路径：整条消息都是有效字符（绝大多数情况），不用建 positions 列表。
        # 判定改用「无效字符」正则的一次 search：与 all(map(match, text)) 等价，
        # 但没有逐字符的 Python 调用开销。
        if invalid_search(text) is None:
            positions = range(length)
            single = length == 1
        else:
            positions = [i for i, ch in enumerate(text) if match(ch)]
            if not positions:
                continue
            single = len(positions) == 1
        for i in positions:
            total_count[text[i]] += weight
        if single:
            solo_count[text[positions[0]]] += weight
        for i in positions:
            left_ok = i == 0 or text[i - 1] in punctuation or text[i - 1].isspace()
            right_ok = i == length - 1 or text[i + 1] in punctuation or text[i + 1].isspace()
            if left_ok and right_ok:
                boundary_count[text[i]] += weight

    total_count = fold_counts(total_count)
    solo_count = fold_counts(solo_count)
    boundary_count = fold_counts(boundary_count)
    result: Dict[str, Tuple[int, float, float]] = {}
    for char, total in total_count.items():
        independent = solo_count[char] + boundary_count[char] * 0.5
        result[char] = (total, independent, independent / total if total > 0 else 0.0)
    return result


@dataclass(frozen=True, slots=True)
class WordEntry:
    """topWords 的一行。"""

    rank: int
    word: str
    freq: int
    length: int
    is_single_char: bool
    top_sender: str
    top_sender_name: str
    sample: str


def finalize_word_frequency(
    result: WordMiningResult,
    options: Optional[WordMiningOptions] = None,
    *,
    identity=None,
    sample_count: int = 3,
) -> List[WordEntry]:
    """闸门 + 排序，产出 topWords。

    闸门（与原实现一致）：
    * 词长 1..10
    * 词频 >= 1
    * 垃圾词（不含中文/英文字母且非 emoji）直接丢 —— 这是验收 2 的判据
    * 单字必须过独立性闸门（ratio >= 0.01 且 independent >= 5）
    """

    opts = options or WordMiningOptions()
    min_len, max_len = opts.min_word_len, opts.max_word_len
    min_freq = opts.min_freq
    min_ratio = opts.single_min_solo_ratio
    min_solo = opts.single_min_solo_count
    single_stats = result.single_char_stats

    candidates: List[Tuple[str, int]] = []
    for word, freq in result.word_freq.items():
        if freq < min_freq:
            continue
        length = len(word)
        if length < min_len or length > max_len:
            continue
        if is_junk_token(word):
            continue
        if length == 1:
            stats = single_stats.get(word)
            if not stats:
                continue
            _total, independent, ratio = stats
            if ratio < min_ratio or independent < min_solo:
                continue
        candidates.append((word, freq))

    # 同频按词长降序再按字典序，保证可复现
    candidates.sort(key=lambda item: (-item[1], -len(item[0]), item[0]))

    entries: List[WordEntry] = []
    for rank, (word, freq) in enumerate(candidates[: opts.top_n], start=1):
        contributors = result.word_contributors.get(word) or Counter()
        top_key = ""
        if contributors:
            top_key = max(contributors, key=contributors.get)
        top_name = ""
        if identity is not None and top_key:
            top_name = identity.name_of(top_key)
        samples = result.word_samples.get(word) or []
        sample = samples[0] if samples else ""
        entries.append(
            WordEntry(
                rank=rank,
                word=result.word_labels.get(word, word),
                freq=freq,
                length=len(word),
                is_single_char=len(word) == 1,
                top_sender=top_key,
                top_sender_name=top_name,
                sample=sample[:80],
            )
        )
    return entries
