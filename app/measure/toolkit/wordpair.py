# -*- coding: utf-8 -*-
"""拼词候选：找出「经常挨在一起、但分不清该不该算一个词」的相邻 token 对。

产品动机（用户第 7 条）：群里出现一个新组合时，算法只能给建议，最终由人拍板。
所以这一层不产出「合并结果」，只产出**带真实例句的候选清单**。

四个信号：
  freq(a+b)  整体出现次数            太罕见的没有决策价值
  PMI        log2(P(ab)/(P(a)P(b)))  两者结合得比偶然更紧
  H_left     左邻接熵                左边能接多少种不同的词
  H_right    右邻接熵
并且 a+b 不能已经在词典里（已有词没有「拼」的问题）。

词对挖掘使用以下两条规则
（见 tests/test_wordpair.py）：
  1. PMI 分母统一。原型用 p_ab=c/n_pair 但 p_a=tok_freq[a]/n_tok，混了两个分母，
     形成常数偏移 log2(n_tok/n_pair)=0.462 bit（排序不变，但阈值语义漂了）。
     这里统一切到「相邻对位置」口径：P(a) 是 a 出现在对左位的比例，P(b) 是右位的比例。
  2. 切句与分词解耦：tokenize() 只做切子句 + 调一个 cut 回调，不再自己 import jieba，
     这样词表、自定义词典、停用词与主流程完全一致。
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

PUNCT_CHARS = """，。！？、；：“”‘’（）《》【】…—～·「」『』,.!?;:'"()<>[]{}~-_=+*/|@#$%^& \t\n\r"""
PUNCT = frozenset(PUNCT_CHARS)
# 必须 re.escape：字符类里第一个 ] 会提前闭合，正则退化成永远匹配不上。
CLAUSE_SPLIT = re.compile("[" + re.escape(PUNCT_CHARS) + "]+")
CJK = re.compile(r"[\u4e00-\u9fff]")
TOKEN_OK = re.compile(r"^[\u4e00-\u9fffa-zA-Z0-9]+$")

# 单字虚词：出现在 a 或 b 上，几乎必然是语法搭配而不是一个词
FUNC_CHARS = "的了着过是在不都也还就我你他她它这那有和与或吗呢吧啊么把被给对从向于其为以之而且再才只更很太最没别要会能可想说去来到上下里们个些点怎什时候多少"
FUNC_TOKEN = frozenset(FUNC_CHARS)
# 多字虚词：单字表抓不到的语法搭配（「什么时候」「这么多」）
FUNC_MULTI = frozenset(
    "什么 怎么 这么 那么 时候 这个 那个 一个 一下 这样 那样 多少 几个 一些 有点 不是 没有 "
    "可以 因为 所以 但是 如果 就是 还是 只是 已经 应该 可能 东西 事情 问题".split()
)


@dataclass(frozen=True, slots=True)
class WordPairOptions:
    min_freq: int = 20
    min_pmi: float = 3.0
    min_entropy: float = 0.8
    max_token_len: int = 6
    n_examples: int = 3
    example_pool: int = 24
    top_n: int = 30
    # 实测分档：score>=4.5 时 19 条 0 假阳性，是最干净的截断点
    score_cutoff: float = 4.5


@dataclass(slots=True)
class WordPairCandidate:
    a: str
    b: str
    ab: str
    freq: int
    pmi: float
    h_left: float
    h_right: float
    len_a: int
    len_b: int
    both_multi: bool
    func_risk: bool
    examples: List[str]
    score: float
    left_positions: int = 0
    right_positions: int = 0

    def as_dict(self) -> Dict[str, object]:
        return {
            "a": self.a,
            "b": self.b,
            "ab": self.ab,
            "freq": self.freq,
            "pmi": round(self.pmi, 2),
            "h_left": round(self.h_left, 2),
            "h_right": round(self.h_right, 2),
            "len_a": self.len_a,
            "len_b": self.len_b,
            "both_multi": self.both_multi,
            "func_risk": self.func_risk,
            "examples": list(self.examples),
            "score": round(self.score, 3),
            "left_positions": self.left_positions,
            "right_positions": self.right_positions,
        }


@dataclass(slots=True)
class WordPairResult:
    candidates: List[WordPairCandidate] = field(default_factory=list)
    grammar: List[WordPairCandidate] = field(default_factory=list)
    near_miss: List[WordPairCandidate] = field(default_factory=list)
    stats: Dict[str, int] = field(default_factory=dict)
    cutoff: float = 4.5

    @property
    def suggested(self) -> List[WordPairCandidate]:
        """达到干净截断点的建议：前端默认只展示这一批。"""
        return [c for c in self.candidates if c.score >= self.cutoff]

    def as_dict(self) -> Dict[str, object]:
        return {
            "stats": dict(self.stats),
            "cutoff": self.cutoff,
            "candidates": [c.as_dict() for c in self.candidates],
            "suggested": [c.as_dict() for c in self.suggested],
            "grammar": [c.as_dict() for c in self.grammar],
            #: near_miss 是唯一能解释「为什么这个词没被建议」的数据，
            #: 少它的话 rows/strict 只会说「有 3 条被淘汰」，说不出是哪 3 条。
            "near_miss": [c.as_dict() for c in self.near_miss],
        }


def is_punct(token: str) -> bool:
    #: 原写法 `all(ch in PUNCT for ch in token)` 每个字符都过一次生成器帧。
    #: 单字走快路径，多字采用集合包含，空串仍返回 True。
    if not token:
        return True
    if len(token) == 1:
        return token in PUNCT
    return set(token) <= PUNCT


def tokenize(
    text: str,
    cut,
    max_token_len: int = 6,
    *,
    cache: Optional[Dict[str, List[List[str]]]] = None,
) -> List[List[str]]:
    """按标点切子句，子句内分词。返回「子句 -> token 列表」。

    标点必须当边界：删掉标点会让本来不相邻的 token 变成相邻对
    （「喵...不过」产出假候选「喵不过」，实测 113 次、PMI 6.76，能混进 top 30）。

    `cache` 是**子句 -> 该子句切出的若干 token 段**的复用表（一个子句可能因为
    中间夹了超长 token 而被切成多段，所以缓存值本身是 list of list）。
    只在一次挖掘内共享，由 mine_word_pairs 建。群聊复读极多：这条语料
    71,659 个子句里只有 54,893 个不同，省掉 23% 的分词调用。命中时返回的是
    缓存里**同一批 list 对象**，调用方只读不改；不传 cache 时行为与从前完全一致。    """
    out: List[List[str]] = []
    for clause in CLAUSE_SPLIT.split(text):
        clause = clause.strip()
        if not clause:
            continue
        if cache is not None:
            cached = cache.get(clause)
            if cached is not None:
                out.extend(cached)
                continue
        segments: List[List[str]] = []
        toks: List[str] = []
        for token in cut(clause):
            token = token.strip()
            if not token or is_punct(token):
                continue
            if len(token) > max_token_len:
                #: 超长 token 必须当**子句边界**，不能简单丢掉：丢掉和「删掉标点」
                #: 效果一样，会让两侧本来不相邻的 token 贴在一起产出假候选
                #: （实测 '终末|超长超长超长啥|地上' 在 max_token_len=6 时产出
                #: 假候选「终末地上」，=20 时没有）。见 tests/BUGS-FOUND.md WP-3。
                if toks:
                    segments.append(toks)
                toks = []
                continue
            toks.append(token)
        if toks:
            segments.append(toks)
        if cache is not None:
            cache[clause] = segments
        if segments:
            out.extend(segments)
    return out


def entropy(counter: Mapping[str, int]) -> float:
    total = sum(counter.values())
    if total <= 1:
        return 0.0
    acc = 0.0
    for value in counter.values():
        p = value / total
        acc -= p * math.log2(p)
    return acc


def pick_examples(cands: Sequence[str], ab: str, width: int = 14, limit: int = 3) -> List[str]:
    """把候选所在的原句裁成上下文摘录（前后各 width 字）。

    只给候选本身看不到搭配；甩整条消息又读不出语境（群友常一次发几百字）。
    """
    scored: List[Tuple[int, int, str]] = []
    seen = set()
    for raw in cands:
        flat = " ".join(raw.split())
        if not flat:
            continue
        pos = flat.find(ab)
        if pos < 0:
            continue
        lo = max(0, pos - width)
        hi = min(len(flat), pos + len(ab) + width)
        snip = ("…" if lo > 0 else "") + flat[lo:hi] + ("…" if hi < len(flat) else "")
        if snip in seen:
            continue
        seen.add(snip)
        quality = 0
        if "\n" not in raw:
            quality += 3
        if len(flat) <= 80:
            quality += 2
        if len(snip) <= 60:
            quality += 1
        scored.append((quality, len(flat), snip))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [snip for _, _, snip in scored[:limit]]


def _score(freq: int, pmi: float, h_left: float, h_right: float) -> float:
    weight = math.log2(1 + freq)
    strength = min(1.0, max(0.0, pmi) / 12.0)
    freedom = min(1.0, min(h_left, h_right) / 3.0)
    return round(weight * (0.4 + 0.6 * strength) * (0.4 + 0.6 * freedom), 3)


def mine_word_pairs(
    texts: Sequence[str],
    cut,
    *,
    options: Optional[WordPairOptions] = None,
    known_words: Optional[Iterable[str]] = None,
    retain_all: bool = False,
) -> WordPairResult:
    """扫描语料，产出拼词候选。cut 是把字符串切成 token 的可调用对象。"""

    opt = options or WordPairOptions()
    known = set(known_words or ())

    #: 全部用**普通 dict**而不是 Counter / defaultdict(Counter)：真实语料有
    #: 13.3 万个不同的相邻对，defaultdict(Counter) 会给每一个新建一次 Counter
    #: 实例，光 Counter.__init__ 就吃掉 0.21s（占整段 3.6s 的 6%）。语义完全一致：
    #: 下面取值一律走 .get(k, 0) / .get(k, {})，与 Counter.__missing__ 返回 0、
    #: defaultdict 自动建空 Counter 等价。
    pair_freq: Dict[Tuple[str, str], int] = {}
    left_ctx: Dict[Tuple[str, str], Dict[str, int]] = {}
    right_ctx: Dict[Tuple[str, str], Dict[str, int]] = {}
    examples: Dict[Tuple[str, str], List[str]] = {}
    left_positions: Dict[str, int] = {}
    right_positions: Dict[str, int] = {}
    n_tok = 0
    n_pair = 0

    #: TOKEN_OK 是正则匹配，每个 token 最多被判两次（一次当左件、一次当右件）。
    #: 32 万个不同 token 会打 73 万次 match、0.60s；按 token 缓存后只剩查表。
    ok_cache: Dict[str, bool] = {}
    #: 子句级分词缓存，见 tokenize 的 cache 参数（23% 的子句是重复的）。
    clause_cache: Dict[str, List[List[str]]] = {}

    for text in texts:
        for toks in tokenize(text, cut, opt.max_token_len, cache=clause_cache):
            n_tok += len(toks)
            ok_a: Optional[bool] = None
            for i in range(len(toks) - 1):
                a, b = toks[i], toks[i + 1]
                if ok_a is None:
                    ok_a = ok_cache.get(a)
                    if ok_a is None:
                        ok_a = ok_cache[a] = bool(TOKEN_OK.match(a))
                ok_b = ok_cache.get(b)
                if ok_b is None:
                    ok_b = ok_cache[b] = bool(TOKEN_OK.match(b))
                if not (ok_a and ok_b):
                    ok_a = None
                    continue
                #: 下一轮 pair 的左件就是本轮的右件，ok 标志直接带过去，
                #: 每对相邻 token 的查表从 2 次降到 1 次（实测少 0.3s）。
                ok_a = ok_b
                key = (a, b)
                pair_freq[key] = pair_freq.get(key, 0) + 1
                left_positions[a] = left_positions.get(a, 0) + 1
                right_positions[b] = right_positions.get(b, 0) + 1
                n_pair += 1
                if i > 0:
                    ctx = left_ctx.get(key)
                    if ctx is None:
                        ctx = left_ctx[key] = {}
                    prev_token = toks[i - 1]
                    ctx[prev_token] = ctx.get(prev_token, 0) + 1
                if i + 2 < len(toks):
                    ctx = right_ctx.get(key)
                    if ctx is None:
                        ctx = right_ctx[key] = {}
                    next_token = toks[i + 2]
                    ctx[next_token] = ctx.get(next_token, 0) + 1
                bucket = examples.get(key)
                if bucket is None:
                    bucket = examples[key] = []
                if len(bucket) < opt.example_pool:
                    bucket.append(text)

    raw_hits = [key for key, count in pair_freq.items() if count >= opt.min_freq]
    in_dict = [key for key in raw_hits if (key[0] + key[1]) in known]

    rows: List[WordPairCandidate] = []
    for (a, b), count in pair_freq.items():
        if count < opt.min_freq:
            continue
        ab = a + b
        if ab in known:
            continue
        if not CJK.search(ab):
            continue
        n_left = left_positions.get(a, 0)
        n_right = right_positions.get(b, 0)
        if n_left <= 0 or n_right <= 0 or n_pair <= 0:
            continue
        p_ab = count / n_pair
        p_a = n_left / n_pair
        p_b = n_right / n_pair
        pmi = math.log2(p_ab / (p_a * p_b))
        #: 没有左/右邻居时是空 dict，entropy 对空计数返回 0.0，
        #: 与从前 defaultdict 自动建空 Counter 的结果一致。
        hl = entropy(left_ctx.get((a, b), {}))
        hr = entropy(right_ctx.get((a, b), {}))
        rows.append(
            WordPairCandidate(
                a=a,
                b=b,
                ab=ab,
                freq=count,
                pmi=pmi,
                h_left=hl,
                h_right=hr,
                len_a=len(a),
                len_b=len(b),
                both_multi=len(a) >= 2 and len(b) >= 2,
                func_risk=(a in FUNC_TOKEN or b in FUNC_TOKEN or a in FUNC_MULTI or b in FUNC_MULTI),
                examples=pick_examples(examples.get((a, b), ()), ab, limit=opt.n_examples),
                score=_score(count, pmi, hl, hr),
                left_positions=n_left,
                right_positions=n_right,
            )
        )

    strict = [r for r in rows if r.pmi >= opt.min_pmi and min(r.h_left, r.h_right) >= opt.min_entropy]
    strict.sort(key=lambda r: -r.score)
    clean = [r for r in strict if not r.func_risk]
    grammar = [r for r in strict if r.func_risk]
    #: 差集按**对象身份**做：WordPairCandidate 未 frozen、eq 默认 True，
    #: 用 `r not in strict` 是逐字段相等比较，既可能误吞字段全等的不同行，
    #: 又是 O(rows × strict)（实测 rows/严格闸门全过时 4800 行要 3.29s）。见 WP-2。
    strict_ids = {id(r) for r in strict}
    near = [r for r in rows if id(r) not in strict_ids]
    near.sort(key=lambda r: -r.score)

    #: 先截断再统计：stats["suggested"] 与 candidates 指的是同一批数据，
    #: 在截断前统计会让「建议 N 条」和列表长度对不上（见 WP-1）。见 WP-1。
    top_clean = clean if retain_all else clean[: opt.top_n]
    top_grammar = grammar if retain_all else grammar[: opt.top_n]

    stats = {
        "corpus": len(texts),
        "tokens": n_tok,
        "pairs": n_pair,
        "distinctPairs": len(pair_freq),
        "rawHits": len(raw_hits),
        "inDict": len(in_dict),
        "rows": len(rows),
        "strict": len(strict),
        #: clean / grammar 是**截断前**的全量计数（有意如此，便于看清闸门效果）
        "clean": len(clean),
        "grammar": len(grammar),
        #: suggested 与 candidates 同源，必须算在截断**之后**
        "suggested": sum(1 for r in top_clean if r.score >= opt.score_cutoff),
    }
    return WordPairResult(
        candidates=top_clean,
        grammar=top_grammar,
        near_miss=near if retain_all else near[: opt.top_n],
        stats=stats,
        cutoff=opt.score_cutoff,
    )


def probe(word: str, candidates: Sequence[WordPairCandidate]) -> Optional[WordPairCandidate]:
    """反查：用户手动输入一个词，看它是不是某个候选（或包含关系）。

    这是补召回的**唯一**手段：统计筛选必然漏掉低频组合，让用户能主动搜。
    """
    target = word.strip()
    if not target:
        return None
    for cand in candidates:
        if cand.ab == target:
            return cand
    for cand in candidates:
        if target in cand.ab or cand.ab in target:
            return cand
    return None


def format_table(candidates: Sequence[WordPairCandidate], limit: int = 30) -> str:
    """给 CLI / 日志用的对齐全表。"""
    head = f"{'#':>3} {'a':<8} {'b':<8} {'a+b':<14} {'次':>4} {'PMI':>6} {'Hleft':>6} {'Hright':>6} {'score':>6}"
    lines = [head]
    for i, r in enumerate(candidates[:limit], 1):
        lines.append(
            f"{i:3d} {r.a:<8} {r.b:<8} {r.ab:<14} {r.freq:4d} {r.pmi:6.2f} "
            f"{r.h_left:6.2f} {r.h_right:6.2f} {r.score:6.1f}"
        )
    return "\n".join(lines)
