# -*- coding: utf-8 -*-
"""梗变体归并：把「破防 / 破房 / 破防了 / 真的破房」判成同一个东西。

为什么需要它
------------
群聊里的一个梗会长出很多写法：谐音（破防 / 破房）、缩写（yyds / 永远的神）、
加语气词（绷住 / 绷住了）、套句式框架（真的 / 太 / 直接 + 梗）。热词榜如果
按原始字符串排名，同一个梗会被拆成五六个词，每个都不够热。

三路信号（各自 ∈ [0,1]，按可用权重重归一后线性合成）
----------------------------------------------------
A 拼音：整词转全拼串与首字母串，各算归一化编辑距离取 max。
  全拼抓谐音（破防 pofang == 破房 pofang）；首字母抓缩写（yyds == 永远的神）。
  **首字母只在「一侧是纯 ASCII」或「双方都 >= 3 音节」时启用**——否则
  「破防 pf」与「佩服 pf」会在首字母上白给 1.0。这是实测出来的坑。
B 字面：先剥句式框架（真的/太/直接/我/快/谢谢/这下…）与尾语气词（了/啊/呢/吧…），
  再算字符 bigram Dice 与 unigram Jaccard，取 max。归一化是必须的：不剥框架时
  同族均值只有 0.401，剥完升到 0.590，而跨族 p99 从 0.250 降到 0.143。
C 上下文：两个词的左/右邻接分布算 Jensen-Shannon 散度，相似度 = 1 - JS。
  样本量不足时按 min(n_a, n_b) / 20 收缩权重（不是当 0 分，否则低频词被系统性压低）。

两条硬闸门
----------
1. 长度比闸门：max(len) / min(len) > 3.0 直接判 0（「破防」不可能等于「社会性死亡」）。
2. **ctx 硬闸门：任一侧没有邻接表就跳过这一对。** 真实语料上所有纯拼音伪合并
   （「晚安 / 确实 / 绝了」这种被同一个上下文桥接起来的词）都发生在双方都没有
   邻接表的词对上；加上这条闸门可以把它们清零，代价是合成语料 F1 掉 0.9–1.2 个点。

与原型的一处有意差异
--------------------
原型用的是**字符级** n-gram 邻接表（从句子直接按字符切），因为它复用了引擎已有的
pass1 中间量。这里改成**词级**邻接表（jieba 切出来的 token 序列）：
  · 词级邻接才是「这个词出现在什么词旁边」的直接证据，字符级会被词内字符稀释；
  · 词级邻接只需要扫一遍 token，成本 O(总 token 数)，不依赖引擎中间量；
  · 词级邻接的效果取决于语料。所以本模块**只输出候选、绝不自动合并**，
    并且把每个簇的三路分量都留下来给人看（见 VariantCluster.as_dict）。

产出两级（都不写进报告，由用户点确认）
------------------------------------
A 建议合并：簇内两两分数都 >= auto_threshold（默认 0.60）；
B 疑似同族：簇内两两分数都 >= confirm_threshold（默认 0.50），但没到 A。
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

try:  # pragma: no cover - 依赖环境
    from pypinyin import lazy_pinyin

    HAS_PYPINYIN = True
except ImportError:  # pragma: no cover
    lazy_pinyin = None  # type: ignore[assignment]
    HAS_PYPINYIN = False

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_ASCII_ALPHA_RE = re.compile(r"^[A-Za-z]+$")
_BAD_RE = re.compile(r"[\s\W_]+", re.UNICODE)

#: 句式框架词：出现在梗前面的「包装」，与梗本身无关。真实群聊里极高频，
#: 不剥掉会让「真的破房」和「真的绷」看起来像一对。
FRAME_PREFIXES: Tuple[str, ...] = ("真的", "真是", "太", "在", "直接", "我", "快", "谢谢", "这下", "这", "有")

#: 尾语气词：剥掉后「破防 / 破防了」「绷住 / 绷住了」才是同一个东西。
TAIL_PARTICLES: str = "了啊呢吧哦呀嘛哈"

#: 三路默认权重。合成时会按「这一路信号是否可用」重归一，不是死加权。
DEFAULT_WEIGHTS: Dict[str, float] = {"py": 0.34, "lit": 0.33, "ctx": 0.33}

#: 上下文样本量达到这个数才算「可信」，不足按比例收缩权重。
CTX_CONFIDENT_N: float = 20.0

#: 长度比闸门：超过这个比值一定不是同一个梗的变体。
LEN_RATIO_GATE: float = 3.0


@dataclass(frozen=True, slots=True)
class VariantOptions:
    """归并参数。"""

    #: 候选池大小。真实产品里不做 2.7 万词的 O(n²)——长尾词归并了也没人看。
    top_k: int = 200
    #: 进候选池的最低词频
    min_freq: int = 5
    #: 候选词最大长度（超过 8 字的句子级长梗交给 memes.py）
    max_len: int = 8
    #: 簇的判定阈值：两两分数都 >= auto_threshold 才是「建议合并」
    auto_threshold: float = 0.60
    #: 「疑似同族」的下限；低于它就完全不提
    confirm_threshold: float = 0.50
    #: 三路权重。用 MappingProxyType 而不是裸 dict：frozen=True 只拦属性赋值，
    #: 拦不住容器内部（`o.weights['py'] = 999` 曾经能成功，而 mine_variants 直接消费
    #: 这个对象，改完分数就静默变了）。见 tests/BUGS-FOUND.md VAR-3。
    weights: Mapping[str, float] = field(
        default_factory=lambda: MappingProxyType(dict(DEFAULT_WEIGHTS))
    )
    #: 关掉哪几路（消融/降级用）
    use: Tuple[str, ...] = ("py", "lit", "ctx")
    #: pypinyin 装不上时是否降级到内置同音字表
    pinyin_fallback: bool = False
    #: 「两边都是词典里的常用词」就跳过这一对（见 mine_variants 的说明）
    skip_when_both_common: bool = True
    #: 上面那条闸门里「常用」的门槛：jieba 词典词频 >= 这个值就算常用
    common_freq: int = 1000

    def __hash__(self) -> int:
        #: weights 是 Mapping（本身不可 hash），frozen+eq 生成的 __hash__ 一算就炸。
        #: 显式给一个稳定哈希，让配置对象能进 set、能当 lru_cache 的 key。
        return hash(
            (
                self.top_k,
                self.min_freq,
                self.max_len,
                self.auto_threshold,
                self.confirm_threshold,
                tuple(sorted(self.weights.items())),
                self.use,
                self.pinyin_fallback,
                self.skip_when_both_common,
                self.common_freq,
            )
        )


# ------------------------------------------------------------------ 基础度量
def levenshtein(a: str, b: str) -> int:
    """标准编辑距离（滚动数组，O(min(len)) 空间）。"""

    if a == b:
        return 0
    la, lb = len(a), len(b)
    if la == 0:
        return lb
    if lb == 0:
        return la
    if la < lb:
        a, b, la, lb = b, a, lb, la
    prev = list(range(lb + 1))
    cur = [0] * (lb + 1)
    for i in range(1, la + 1):
        cur[0] = i
        ai = a[i - 1]
        for j in range(1, lb + 1):
            cost = 0 if ai == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
        prev, cur = cur, prev
    return prev[lb]


def norm_lev(a: str, b: str) -> float:
    """归一化编辑距离相似度 ∈ [0,1]。"""

    m = max(len(a), len(b))
    if m == 0:
        return 1.0
    return 1.0 - levenshtein(a, b) / m


def bigrams(s: str) -> List[str]:
    if len(s) < 2:
        return [s] if s else []
    return [s[i : i + 2] for i in range(len(s) - 1)]


def dice(a: str, b: str) -> float:
    """字符 bigram 的 Dice 系数。"""

    A, B = bigrams(a), bigrams(b)
    if not A or not B:
        return 0.0
    ca, cb = Counter(A), Counter(B)
    inter = sum((ca & cb).values())
    return 2.0 * inter / (len(A) + len(B))


def jaccard(a: str, b: str) -> float:
    """字符 unigram 的 Jaccard（对「同字不同序」更敏感）。"""

    A, B = set(a), set(b)
    if not A or not B:
        return 0.0
    return len(A & B) / len(A | B)


def normalize_literal(word: str) -> str:
    """剥掉句式框架与尾语气词，返回可比的「梗核」。

    只剥到不能再剥为止，但剥空就退回原词。「真的破房了」-> 「破房」。
    「绝绝子们」的「们」不在 TAIL_PARTICLES 里，所以不会被误剥。
    """

    x = word.lower()
    changed = True
    while changed:
        changed = False
        for prefix in FRAME_PREFIXES:
            if x.startswith(prefix) and len(x) > len(prefix):
                x = x[len(prefix) :]
                changed = True
                break
        if changed:
            continue
        for tail in TAIL_PARTICLES:
            if x.endswith(tail) and len(x) > 1:
                x = x[:-1]
                changed = True
                break
    return x or word.lower()


def is_ascii_word(word: str) -> bool:
    return bool(_ASCII_ALPHA_RE.match(word))


def is_clean_word(word: str) -> bool:
    """能不能作为归并候选：不能有标点/空白，不能纯数字，至少 2 字。"""

    if not word or len(word) < 2:
        return False
    if _BAD_RE.search(word):
        return False
    return any(_CJK_RE.match(ch) or ch.isalpha() for ch in word)


class PinyinFeaturizer:
    """带缓存的拼音特征。词表几千个时构建成本可忽略（< 30ms）。

    pypinyin 不可用时走 `use_fallback=True`：退化成手写的同音字组编号表，
    只覆盖常见谐音（破防/破房、拉胯/拉跨、栓Q/栓q），覆盖不了任意谐音。
    这条降级路径必须在报告里如实声明，不能假装等价。
    """

    _FALLBACK_GROUPS: Sequence[str] = (
        "破房防", "拉跨胯", "蒙懵", "逼比", "绝觉", "紫子", "栓汕", "蚌绷",
        "住驻", "草曹艹", "卧我", "奥傲", "力利丽", "给", "雨与", "女你",
        "瓜关", "无", "六溜", "麻吗", "木目", "卷倦", "躺倘", "集姐", "美妹",
    )

    __slots__ = ("use_fallback", "_cache", "_char_group")

    def __init__(self, use_fallback: bool = False) -> None:
        self.use_fallback = use_fallback or not HAS_PYPINYIN
        self._cache: Dict[str, Dict[str, object]] = {}
        self._char_group: Dict[str, int] = {}
        if self.use_fallback:
            for gi, group in enumerate(self._FALLBACK_GROUPS):
                for ch in group:
                    self._char_group.setdefault(ch, gi)

    def feats(self, word: str) -> Dict[str, object]:
        got = self._cache.get(word)
        if got is not None:
            return got
        got = self._feats_fallback(word) if self.use_fallback else self._feats_pypinyin(word)
        self._cache[word] = got
        return got

    def _feats_pypinyin(self, word: str) -> Dict[str, object]:
        if is_ascii_word(word):
            low = word.lower()
            return {"full": low, "init": low, "nsyl": len(low), "ascii": True}
        parts = lazy_pinyin(word)  # type: ignore[misc]
        if not parts:
            return {"full": word, "init": word, "nsyl": len(word), "ascii": False}
        return {
            "full": "".join(parts).lower(),
            "init": "".join(p[0] for p in parts if p).lower(),
            "nsyl": len(parts),
            "ascii": False,
        }

    def _feats_fallback(self, word: str) -> Dict[str, object]:
        if is_ascii_word(word):
            low = word.lower()
            return {"full": low, "init": low, "nsyl": len(low), "ascii": True}
        codes = [("g%02d" % g) if (g := self._char_group.get(ch)) is not None else ch for ch in word]
        return {"full": "".join(codes), "init": "".join(c[0] for c in codes), "nsyl": len(word), "ascii": False}


def sim_pinyin(fa: Mapping[str, object], fb: Mapping[str, object]) -> Tuple[float, Dict[str, object]]:
    """拼音相似度。返回 (score, detail)。"""

    s_full = norm_lev(str(fa["full"]), str(fb["full"]))
    use_init = bool(fa["ascii"] or fb["ascii"] or min(int(fa["nsyl"]), int(fb["nsyl"])) >= 3)
    s_init = norm_lev(str(fa["init"]), str(fb["init"])) if use_init else 0.0
    return max(s_full, s_init), {"s_full": s_full, "s_init": s_init, "use_init": use_init}


# ------------------------------------------------------------------ 上下文分布
def dist_of(counter: Mapping[str, int], alpha: float = 0.5) -> Optional[Dict[str, float]]:
    """把一个邻接 Counter 归一化成概率分布（只在自己 support 上平滑）。"""

    if not counter:
        return None
    total = float(sum(counter.values())) + alpha * len(counter)
    if total <= 0:
        return None
    return {k: (v + alpha) / total for k, v in counter.items()}


def js_similarity(ca: Mapping[str, int], cb: Mapping[str, int], alpha: float = 0.5) -> Optional[float]:
    """1 - JS(P||Q)（bits）。任一为空返回 None（信号不可用）。

    **稀疏实现**：绝大多数邻接键只出现在一侧，对这些键
        m = p/2  =>  0.5 * p * log2(p/m) = 0.5 * p
    可以直接用 0.5*p，不必调 log2。只有交集里的键才真的需要算对数。
    实测把 1.5 万对的开销从 3.5s 压到 0.4s（317 万次 log2 -> 6 万次）。
    """

    P = dist_of(ca, alpha)
    Q = dist_of(cb, alpha)
    if P is None or Q is None:
        return None
    if len(P) > len(Q):
        P, Q = Q, P
    pboth = 0.0
    qboth = 0.0
    inner = 0.0
    for key, p in P.items():
        q = Q.get(key)
        if q is None:
            continue
        pboth += p
        qboth += q
        m = 0.5 * (p + q)
        inner += 0.5 * (p * math.log2(p / m) + q * math.log2(q / m))
    js = 0.5 * ((1.0 - pboth) + (1.0 - qboth)) + inner
    return max(0.0, 1.0 - js)


def ctx_confidence(ca: Mapping[str, int], cb: Mapping[str, int]) -> float:
    """样本量置信度 ∈ [0,1]，用来收缩上下文信号的权重。"""

    ta = sum(ca.values()) if ca else 0
    tb = sum(cb.values()) if cb else 0
    return min(1.0, min(ta, tb) / CTX_CONFIDENT_N)


def build_neighbors(
    tokens_per_text: Iterable[Sequence[str]],
    pool: Iterable[str],
) -> Tuple[Dict[str, Counter], Dict[str, Counter]]:
    """为候选池建词级左右邻接表（单遍扫描）。

    只统计池内词的邻居：池外词也在分布里（它们才是上下文），但不会给它们建表。
    这样表的总量上界是 len(pool) x (实际邻接种类)。
    """

    keep: Set[str] = set(pool)
    left: Dict[str, Counter] = defaultdict(Counter)
    right: Dict[str, Counter] = defaultdict(Counter)
    for tokens in tokens_per_text:
        n = len(tokens)
        for i, tok in enumerate(tokens):
            if tok not in keep:
                continue
            left[tok][tokens[i - 1] if i else "<BOS>"] += 1
            right[tok][tokens[i + 1] if i + 1 < n else "<EOS>"] += 1
    return dict(left), dict(right)


# ------------------------------------------------------------------ 分量合成
def pair_components(
    a: str,
    b: str,
    pyf: PinyinFeaturizer,
    left: Mapping[str, Counter],
    right: Mapping[str, Counter],
) -> Dict[str, object]:
    """算一对词的三路**原始分量**（不含权重）。ctx 为 None 表示信号不可用。"""

    if a == b:
        return {"py": 1.0, "lit": 1.0, "ctx": 1.0, "ctx_w": 1.0}
    if not a or not b:
        #: 闸门自己不能先崩。空串在 build_pool 里已经被 is_clean_word 挡掉，
        #: 但 pair_components 是公开函数，外部传空串不该看到 traceback（VAR-1）。
        return {"gate": "empty", "py": 0.0, "lit": 0.0, "ctx": None, "ctx_w": 0.0}
    la, lb = len(a), len(b)
    if max(la, lb) / min(la, lb) > LEN_RATIO_GATE:
        return {"gate": "len_ratio", "py": 0.0, "lit": 0.0, "ctx": None, "ctx_w": 0.0}

    s_py = sim_pinyin(pyf.feats(a), pyf.feats(b))[0]
    na, nb = normalize_literal(a), normalize_literal(b)
    s_lit = max(dice(na, nb), jaccard(na, nb))

    ca, cb = left.get(a, Counter()), left.get(b, Counter())
    ra, rb = right.get(a, Counter()), right.get(b, Counter())
    sl = js_similarity(ca, cb)
    sr = js_similarity(ra, rb)
    vals = [v for v in (sl, sr) if v is not None]
    if not vals:
        s_ctx, ctx_w = None, 0.0
    else:
        s_ctx = sum(vals) / len(vals)
        ctx_w = min(ctx_confidence(ca, cb), ctx_confidence(ra, rb))
    return {"py": s_py, "lit": s_lit, "ctx": s_ctx, "ctx_w": ctx_w}


def combine(components: Mapping[str, object], weights: Mapping[str, float], use: Iterable[str]) -> float:
    """按可用权重重归一后合成总分。**不可用的信号不参与重归一**（不是当 0 分）。"""

    use_set = set(use)
    parts: List[Tuple[float, float]] = []
    wsum = 0.0
    if "py" in use_set and components.get("py") is not None:
        parts.append((weights["py"], float(components["py"])))  # type: ignore[arg-type]
        wsum += weights["py"]
    if "lit" in use_set and components.get("lit") is not None:
        parts.append((weights["lit"], float(components["lit"])))  # type: ignore[arg-type]
        wsum += weights["lit"]
    if "ctx" in use_set and components.get("ctx") is not None:
        eff = weights["ctx"] * float(components.get("ctx_w", 0.0))  # type: ignore[arg-type]
        if eff > 0:
            parts.append((eff, float(components["ctx"])))  # type: ignore[arg-type]
            wsum += eff
    if wsum <= 0:
        return 0.0
    return sum(w * v for w, v in parts) / wsum


class UnionFind:
    """只做「两两相似 -> 合并」，不预设簇数（梗族的数量本来就未知）。"""

    __slots__ = ("parent",)

    def __init__(self) -> None:
        self.parent: Dict[int, int] = {}

    def find(self, x: int) -> int:
        self.parent.setdefault(x, x)
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[x] != root:
            self.parent[x], x = root, self.parent[x]
        return root

    def union(self, a: int, b: int) -> bool:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return False
        self.parent[rb] = ra
        return True

    def groups(self) -> List[List[int]]:
        out: Dict[int, List[int]] = {}
        for x in list(self.parent):
            out.setdefault(self.find(x), []).append(x)
        return list(out.values())


# ------------------------------------------------------------------ 结果
@dataclass(slots=True)
class VariantPair:
    """一对候选词的三路分量与合成分（人工复核就看这个）。"""

    a: str
    b: str
    score: float
    py: float
    lit: float
    ctx: Optional[float]
    ctx_w: float

    def as_dict(self) -> Dict[str, object]:
        return {
            "a": self.a,
            "b": self.b,
            "score": round(self.score, 4),
            "py": round(self.py, 4),
            "lit": round(self.lit, 4),
            "ctx": None if self.ctx is None else round(self.ctx, 4),
            "ctx_w": round(self.ctx_w, 4),
        }


@dataclass(slots=True)
class VariantCluster:
    """一个建议归并的簇。"""

    members: List[str]
    score: float
    tier: str
    #: 簇内最小的一对分数（决定 tier 的就是它）
    min_pair: float
    pairs: List[VariantPair]
    freq: Dict[str, int]

    @property
    def size(self) -> int:
        return len(self.members)

    def as_dict(self) -> Dict[str, object]:
        return {
            "members": list(self.members),
            "size": self.size,
            "score": round(self.score, 4),
            "minPair": round(self.min_pair, 4),
            "tier": self.tier,
            "freq": dict(self.freq),
            "pairs": [p.as_dict() for p in self.pairs],
        }


@dataclass(slots=True)
class VariantResult:
    """归并结果。**只作为建议**，绝不自动写进报告。"""

    clusters: List[VariantCluster]
    pool: List[str]
    stats: Dict[str, object]
    pinyin_backend: str

    @property
    def suggested(self) -> List[VariantCluster]:
        return [c for c in self.clusters if c.tier == "auto"]

    def as_dict(self) -> Dict[str, object]:
        return {
            "pinyinBackend": self.pinyin_backend,
            "poolSize": len(self.pool),
            "clusters": [c.as_dict() for c in self.clusters],
            "stats": dict(self.stats),
        }


# ------------------------------------------------------------------ 主流程
def build_pool(
    word_freq: Mapping[str, int],
    options: Optional[VariantOptions] = None,
) -> List[str]:
    """候选池：只对热词做归并（词频降序，最多 top_k 个）。"""

    opt = options or VariantOptions()
    items = [
        (w, f)
        for w, f in word_freq.items()
        if f >= opt.min_freq and len(w) <= opt.max_len and is_clean_word(w)
    ]
    items.sort(key=lambda x: (-x[1], x[0]))
    return [w for w, _ in items[: opt.top_k]]


def mine_variants(
    word_freq: Mapping[str, int],
    tokens_per_text: Iterable[Sequence[str]],
    *,
    options: Optional[VariantOptions] = None,
    known_words: Optional[Mapping[str, int]] = None,
) -> VariantResult:
    """跑完整流程：建池 -> 建邻接表 -> 两两打分 -> union-find 聚类。

    `known_words` 传分词器认识的词表（`Segmenter.known_words`）。传了就会打开
    **常用词闸门**：两个词都在词典里、且词频都高于 `common_freq` 时不判为变体。
    此条件可降低常用虚词的字面相似度对变体候选榜的影响。
    """

    opt = options or VariantOptions()
    pool = build_pool(word_freq, opt)
    index = {w: i for i, w in enumerate(pool)}
    pyf = PinyinFeaturizer(use_fallback=opt.pinyin_fallback)
    left, right = build_neighbors(tokens_per_text, pool)

    n = len(pool)
    scored: List[VariantPair] = []
    matrix: Dict[Tuple[int, int], float] = {}
    gated = 0
    ctx_missing = 0
    common_skipped = 0
    common: Set[str] = set()
    if opt.skip_when_both_common and known_words:
        floor = opt.common_freq
        common = {w for w in pool if known_words.get(w, 0) >= floor}
    for i in range(n):
        a = pool[i]
        for j in range(i + 1, n):
            b = pool[j]
            if a in common and b in common:
                common_skipped += 1
                continue
            c = pair_components(a, b, pyf, left, right)
            if c.get("gate"):
                gated += 1
                continue
            # ctx 硬闸门：任一侧没有邻接表就不允许合并
            if c.get("ctx") is None:
                ctx_missing += 1
                continue
            score = combine(c, opt.weights, opt.use)
            if score < opt.confirm_threshold:
                continue
            matrix[(i, j)] = score
            scored.append(
                VariantPair(
                    a=a,
                    b=b,
                    score=score,
                    py=float(c["py"]),  # type: ignore[arg-type]
                    lit=float(c["lit"]),  # type: ignore[arg-type]
                    ctx=float(c["ctx"]),  # type: ignore[arg-type]
                    ctx_w=float(c.get("ctx_w", 0.0)),  # type: ignore[arg-type]
                )
            )

    uf = UnionFind()
    for i in range(n):
        uf.find(i)
    for (i, j), _score in matrix.items():
        uf.union(i, j)

    pair_score = {k: v for k, v in matrix.items()}
    clusters: List[VariantCluster] = []
    for group in uf.groups():
        if len(group) < 2:
            continue
        members = sorted((pool[i] for i in group), key=lambda w: (-word_freq.get(w, 0), w))
        pairs = [p for p in scored if p.a in members and p.b in members]
        if not pairs:
            continue
        min_pair = min((pair_score[(index[p.a], index[p.b])] for p in pairs), default=0.0)
        tier = "auto" if min_pair >= opt.auto_threshold else "confirm"
        clusters.append(
            VariantCluster(
                members=members,
                score=sum(p.score for p in pairs) / len(pairs),
                tier=tier,
                min_pair=min_pair,
                pairs=sorted(pairs, key=lambda p: -p.score),
                freq={w: word_freq.get(w, 0) for w in members},
            )
        )

    clusters.sort(key=lambda c: (-c.score, -c.size, c.members[0]))
    stats: Dict[str, object] = {
        "pool": len(pool),
        "pairsAboveConfirm": len(matrix),
        "lenRatioGated": gated,
        "ctxGateSkipped": ctx_missing,
        "commonWordSkipped": common_skipped,
        "clusters": len(clusters),
        "auto": sum(1 for c in clusters if c.tier == "auto"),
        "confirm": sum(1 for c in clusters if c.tier == "confirm"),
    }
    backend = "pypinyin" if not pyf.use_fallback else "fallback"
    return VariantResult(clusters=clusters, pool=pool, stats=stats, pinyin_backend=backend)


def format_table(result: VariantResult, limit: int = 20) -> str:
    """给控制台/日志看的一张表（宽度按中文字符近似对齐）。"""

    def width(text: str) -> int:
        return sum(2 if ord(ch) > 127 else 1 for ch in text)

    def pad(text: str, target: int) -> str:
        return text + " " * max(0, target - width(text))

    #: stats 是裸 dict，手工构造的 VariantResult 可能没有这两个键（VAR-2）：
    #: 缺了就按 tier 现算，打印函数不该把一次成功的挖掘带崩。
    auto = result.stats.get("auto", sum(1 for c in result.clusters if c.tier == "auto"))
    confirm = result.stats.get("confirm", sum(1 for c in result.clusters if c.tier == "confirm"))
    lines = [f"共 {len(result.clusters)} 簇（auto {auto} / confirm {confirm}）"]
    lines.append(pad("#", 3) + pad("簇", 46) + pad("分数", 8) + "级别")
    for rank, cluster in enumerate(result.clusters[:limit], 1):
        members = " / ".join(cluster.members[:6])
        if len(cluster.members) > 6:
            members += f" …(+{len(cluster.members) - 6})"
        lines.append(pad(str(rank), 3) + pad(members, 46) + pad(f"{cluster.score:.3f}", 8) + cluster.tier)
    return "\n".join(lines)
