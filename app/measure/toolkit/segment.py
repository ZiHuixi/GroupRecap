# -*- coding: utf-8 -*-
"""分词封装。

* 优先 jieba_fast（实测快 3x 左右），缺失时回退 jieba。
* **零全局状态**：只要带了自定义词典（user_dict_paths / extra_words），就新建一个
  私有的 jieba.Tokenizer 来承载，绝不调用模块级 jieba.add_word / load_userdict。
  模块级那套是**进程全局**的：A 报告加的词会留在进程里污染 B 报告的分词
  （实测 add_word 之后，另一个 Segmenter 也能切出那个词）。
* 预处理（清洗）也在这里，因为「什么算可分词文本」和分词器强相关：
  占位符/链接/方括号表情都必须在切词之前剥掉。

清洗规则来自原实现 utils.clean_text，但**不再**用 content.text：
原型直接从 text 元素取正文，方括号里的 [图片:xxx] 本来就不存在。
保留方括号剥离是给「表情名」用的（[微笑]）。
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple, Union

from .text_clean import strip_urls
from .word_keys import word_key

#: 句读切分（新词发现的「句子」粒度）。
SENTENCE_SPLIT_RE = re.compile(r"[，。！？、；：""''（）\s\n\r,\.!?\(\)]")
#: 空白
WS_RE = re.compile(r"\s+")
#: 方括号内容（表情名 / 占位符）
BRACKET_RE = re.compile(r"\[[^\[\]]*\]")

#: 判断一个 token 是否为「有意义的词」：必须含中文或英文字母。
#: 注意不能直接用 ^[\d\W]+$ —— Python 的 \W 在 Unicode 下不匹配中文，
#: 中文会被当成「词字符」，导致纯符号判断漏掉「〇」「①」这类。
_MEANINGFUL_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbfa-zA-Z]")

_EMOJI_RANGES = (
    (0x1F600, 0x1F64F),
    (0x1F300, 0x1F5FF),
    (0x1F680, 0x1F6FF),
    (0x1F1E0, 0x1F1FF),
    (0x2702, 0x27B0),
    (0x1F900, 0x1F9FF),
    (0x1FA00, 0x1FA6F),
    (0x1FA70, 0x1FAFF),
    (0x2600, 0x26FF),
    (0x2300, 0x23FF),
)


def is_emoji_char(char: str) -> bool:
    """单个字符是否是 emoji。"""

    if len(char) != 1:
        return False
    code = ord(char)
    return any(start <= code <= end for start, end in _EMOJI_RANGES)


def is_junk_token(token: str) -> bool:
    """垃圾词判据：不含任何中文/英文字母，且不是 emoji。

    这就是验收 2 用的判据（替代不可直接使用的 ^[\d\W]+$）：
    \W 在 Unicode 模式下把汉字当词字符，所以纯数字/纯符号必须自己判。
    """

    if not token:
        return True
    if _MEANINGFUL_RE.search(token):
        return False
    # 纯 emoji 不算垃圾（表情帝要看），但纯数字/标点/数学符号算
    return not any(is_emoji_char(ch) for ch in token)


def clean_text(text: str) -> str:
    """去链接、剥方括号表情、压空白。"""

    if not text:
        return ""
    if "[" in text:
        text = BRACKET_RE.sub(" ", text)
    text = strip_urls(text)
    if "\n" in text or "\t" in text:
        text = WS_RE.sub(" ", text)
    return text.strip()


def split_sentences(text: str) -> List[str]:
    """按句读切句，丢掉长度 < 2 的碎片。"""

    return [part for part in SENTENCE_SPLIT_RE.split(text) if len(part) >= 2]


@dataclass(frozen=True, slots=True)
class SegmentOptions:
    """分词参数。"""

    use_stopwords: bool = True
    #: 自定义词典路径列表（jieba 格式，每行 词 [词频 [词性]]）
    user_dict_paths: Sequence[str] = ()
    #: 额外的内存词典
    extra_words: Sequence[str] = ()
    #: 是否做 HMM 新词发现（jieba 的 HMM）
    use_hmm: bool = True
    #: 最长词长限制，超长 token 会被丢弃（实测有 200+ 字的粘连带）
    max_token_length: int = 20


#: 词典初始化的互斥锁。见 Segmenter.__init__ 里的说明。
_INIT_LOCK = threading.Lock()
#: 预热是否已经做过（只是给日志/测试用，不影响正确性）。
_WARMED = False


def _load_jieba() -> Tuple[object, str]:
    """导入分词库：优先 jieba_fast（实测快 3 倍），缺失时回退 jieba。

    为什么要自己写这段 import：jieba_fast 的 `_compat.py` 为了拿 dict.txt 做了
    一次 `import pkg_resources`，而 pkg_resources 首次 import 时会扫遍所有已安装
    发行版的元数据 —— 实测 1,740 次 isdir + 870 次读 metadata，**1.3s**，比 jieba
    自己的词典加载还慢。jieba_fast 只用到它的 `resource_stream()` 一个函数。

    这里在 import 期间临时塞一个只实现 `resource_stream` 的桩，import 完立刻还原
    `sys.modules`（不把桩留给后面的代码）。桩里的路径解析与 jieba_fast 的
    ImportError 兜底分支完全一致，实测 dict.txt 正常读到、FREQ 498,113 条、
    分词结果逐 token 相同，import 从 1.32s 降到 0.05s。

    pkg_resources 已经被别的库导入过时直接走普通 import：那时钱已经花掉了，
    再插桩没有收益，反而多一次 sys.modules 改写。任何一步出意外也走普通 import ——
    这段只是省时间，绝不能因为它失败而让分词不可用。
    """

    import sys

    #: 已经导入过就只是一次 dict 查找，不必再走下面的 find_spec。
    cached = sys.modules.get("jieba_fast")
    if cached is not None:
        return cached, "jieba_fast"

    if "pkg_resources" not in sys.modules:
        try:
            import importlib.util
            import os
            import types

            spec = importlib.util.find_spec("jieba_fast")
            if spec is not None and spec.origin:
                package_dir = os.path.dirname(spec.origin)

                def _resource_stream(package: str, resource: str):
                    return open(os.path.join(package_dir, resource), "rb")

                shim = types.ModuleType("pkg_resources")
                shim.resource_stream = _resource_stream  # type: ignore[attr-defined]
                sys.modules["pkg_resources"] = shim
                try:
                    import jieba_fast as _jieba_fast  # type: ignore

                    return _jieba_fast, "jieba_fast"
                finally:
                    sys.modules.pop("pkg_resources", None)
        except Exception:  # pragma: no cover - 省时间失败不影响可用性
            sys.modules.pop("pkg_resources", None)

    try:
        import jieba_fast as _jieba_fast  # type: ignore

        return _jieba_fast, "jieba_fast"
    except ImportError:  # pragma: no cover - 环境相关
        import jieba as _jieba  # type: ignore

        return _jieba, "jieba"


class Segmenter:
    """jieba 封装。

    实例持有分词器，不写任何模块级可变状态；同一进程里创建多个
    Segmenter 互不影响（jieba 自己的全局词典只读）。
    """

    __slots__ = (
        "_jieba",
        "_backend",
        "_options",
        "_stopwords",
        "_excluded",
        "_forced_words",
        "_forced_split",
        "_preferred_words",
        "_force_pattern",
        "_tokenizer",
        "_cache",
        "_cache_chars",
    )

    #: 整段文本 -> token 元组的复用表上限（条数）。
    #:
    #: 为什么要缓存：一次分析里同一批文本会被切三遍 —— 热词（cut_filtered
    #: 全量）、拼词（wordpair.tokenize 按子句）、长梗（memes 的 doc.norm）。
    #: 实测三段合计 156,339 次 cut，只有 69,617 个不同的字符串（55.5% 重复），
    #: 因为群聊复读极多、子句又常与整条消息重合。
    #:
    #: 为什么必须有界：缓存是**实例**上的，一份 8 万条导出的不同文本约 7 万个，
    #: 但极端语料（刷屏、机器翻译）可能几十万个不同串。无界缓存 = 内存泄漏。
    CACHE_MAX_ENTRIES = 80_000
    #: 缓存值总字符上限，防止「每条都是长文」的语料把内存吃光。
    CACHE_MAX_CHARS = 4_000_000
    #: 超过这个长度的文本不进缓存：长文极少重复，缓存它只占内存不省时间。
    CACHE_MAX_TEXT = 512

    def __init__(self, options: Optional[SegmentOptions] = None, stopwords: Optional[Set[str]] = None, *, excluded_words=(), joined_words=(), split_words=None, preferred_words=()) -> None:
        self._options = options or SegmentOptions()
        self._jieba, self._backend = _load_jieba()
        self._stopwords = frozenset(word_key(word) for word in (stopwords or ()))
        self._excluded = frozenset(word_key(word) for word in excluded_words)
        self._forced_words = frozenset(word_key(word) for word in joined_words)
        self._forced_split = {word_key(word): parts for word, parts in (split_words or {}).items()}
        self._preferred_words = tuple(preferred_words)
        forced = sorted(self._forced_words | self._forced_split.keys(), key=lambda word: (-len(word), word))
        self._force_pattern = re.compile("|".join(
            (r"(?<![A-Za-z0-9_])" if word[0].isascii() and (word[0].isalnum() or word[0] == "_") else "")
            + re.escape(word)
            + (r"(?![A-Za-z0-9_])" if word[-1].isascii() and (word[-1].isalnum() or word[-1] == "_") else "")
            for word in forced
        ), flags=re.IGNORECASE | re.ASCII) if forced else None

        # 自定义词典必须落在**私有** Tokenizer 上：模块级的 jieba.dt 是进程
        # 共享的，往里加词等于给同一进程里后续所有报告偷偷改词典。
        # 没有自定义词典时走模块级共享实例（省掉约 0.5s 的词典加载）。
        self._tokenizer = None
        #: 词典加载是进程级一次性开销（实测 0.5s，冷启动还要读 9 MB 的
        #: dict.txt）。用一把模块级锁串起来：启动期的预热线程与第一次分析
        #: 可能同时走到这里，两个线程一起建词典会抢同一份 jieba.cache 文件。
        #: 初始化完成之后这把锁就只剩一次无竞争的 acquire，代价可以忽略。
        with _INIT_LOCK:
            # Both jieba backends otherwise use the OS temp folder. Configure
            # shared and private tokenizers before either can initialize.
            from ...infra.paths import get as data_paths
            cache_dir = data_paths().cache / "jieba"
            cache_dir.mkdir(parents=True, exist_ok=True)
            self._jieba.dt.tmp_dir = str(cache_dir)
            self._jieba.setLogLevel(30)  # dictionary internals are not task progress
            if self._options.user_dict_paths or self._options.extra_words or self._forced_words:
                tokenizer = self._jieba.Tokenizer()
                tokenizer.tmp_dir = str(cache_dir)
                tokenizer.initialize()
                for path in self._options.user_dict_paths:
                    tokenizer.load_userdict(path)
                for word in self._options.extra_words:
                    tokenizer.add_word(word)
                for word in self._forced_words:
                    tokenizer.add_word(word)
                self._tokenizer = tokenizer
            else:
                #: 走模块级共享实例也要在这里显式初始化：不预热的话这 0.5s
                #: 会落在「点开始分析」之后，而不是用户挑文件的那几秒里。
                self._jieba.initialize()

        #: 惰性建：不做分词的分析（比如只读 meta）不必付这份内存。
        self._cache: Optional[Dict[str, Tuple[str, ...]]] = None
        self._cache_chars = 0

    @property
    def excluded_words(self):
        return self._excluded

    @property
    def preferred_words(self):
        return self._preferred_words

    def excludes(self, word: str) -> bool:
        """Whether a final lexical candidate was removed by this report review."""
        return word_key(word) in self._excluded

    @property
    def backend(self) -> str:
        return self._backend

    @property
    def known_words(self) -> Mapping[str, int]:
        """分词器认识的词表（只读）。

        jieba 的 FREQ 是惰性加载的：不先 initialize() 的话 len()==0，
        拼词候选的「a+b 已在词典里就跳过」这道过滤会完全失效（实测
        inDict 从 97 掉到 0，候选从 681 涨到 778）。
        """
        tokenizer = self._tokenizer
        if tokenizer is not None:
            return tokenizer.FREQ
        with _INIT_LOCK:
            self._jieba.initialize()
        return self._jieba.dt.FREQ

    def cut(self, text: str) -> List[str]:
        """切词，返回去空白后的 token 列表（未去停用词）。

        用 lcut 而不是 cut：cut 返回生成器，逐 token 的 Python 层迭代 +
        strip 调用在 5 万条消息上是 0.7s 的纯开销（实测 2.29s -> 1.55s）。
        这里改成 lcut + 一个列表推导，白名单式地只挡空白和超长 token。

        结果按整段文本缓存在**实例**上（见 CACHE_MAX_ENTRIES 的说明）。
        返回的是新 list，调用方随便改；缓存里存的是 tuple，不会被改到。
        """

        text = strip_urls(text)
        if not text.strip():
            return []
        cache = self._cache
        if cache is not None:
            cached = cache.get(text)
            if cached is not None:
                return list(cached)
        tokens = [token for token in self._cut_with_rules(text) if not self.excludes(token)]
        if len(text) <= self.CACHE_MAX_TEXT:
            self._remember(text, tokens)
        return tokens

    def _cut_with_rules(self, text: str) -> List[str]:
        if self._force_pattern is None:
            return self._cut_uncached(text)
        tokens = []
        cursor = 0
        for match in self._force_pattern.finditer(text):
            if match.start() > cursor:
                tokens.extend(self._cut_uncached(text[cursor:match.start()]))
            word = match.group()
            if word_key(word) in self._forced_words:
                tokens.append(word)
            else:
                offset = 0
                for part in self._forced_split[word_key(word)]:
                    tokens.append(word[offset:offset + len(part)])
                    offset += len(part)
            cursor = match.end()
        if cursor < len(text):
            tokens.extend(self._cut_uncached(text[cursor:]))
        return tokens

    def _cut_uncached(self, text: str) -> List[str]:
        tokenizer = self._tokenizer
        if tokenizer is None:
            tokens = self._jieba.lcut(text, HMM=self._options.use_hmm)
        else:
            tokens = tokenizer.lcut(text, HMM=self._options.use_hmm)
        limit = self._options.max_token_length
        if limit <= 0:
            return [t for t in tokens if t and not t.isspace()]
        return [t for t in tokens if t and not t.isspace() and len(t) <= limit]

    def _remember(self, text: str, tokens: List[str]) -> None:
        """把一次切词结果放进缓存；到上限就整体清空而不是逐条淘汰。

        逐条 LRU 需要 OrderedDict + move_to_end，每次命中都多一次方法调用；
        而这里的访问是「同一批文本连切三遍」的块状模式，不是长尾分布 ——
        实测 5 万 / 2 万 / 4 万条的分档命中率只有 14%/16%/21%，而 8 万条
        （装得下全部）是 55.5%。既然收益全在「装得下」，就按装得下设计：
        超限清空，语义简单、没有淘汰开销。
        """

        cost = len(text)
        if cost > self.CACHE_MAX_TEXT:
            return
        cache = self._cache
        if cache is None:
            cache = self._cache = {}
        elif len(cache) >= self.CACHE_MAX_ENTRIES or self._cache_chars + cost > self.CACHE_MAX_CHARS:
            cache.clear()
            self._cache_chars = 0
        cache[text] = tuple(tokens)
        self._cache_chars += cost

    def clear_cache(self) -> None:
        """丢掉切词缓存。分析结束或换语料时调用，把内存还给系统。"""

        if self._cache is not None:
            self._cache.clear()
        self._cache_chars = 0

    def cut_clean(self, text: str) -> List[str]:
        """清洗 + 切词。"""

        return self.cut(clean_text(text))

    def cut_filtered(self, text: str) -> List[str]:
        """切词 + 去停用词，一次成表（分析主路径用这个）。"""

        tokens = self.cut(text)
        if not self._options.use_stopwords or not self._stopwords:
            return tokens
        stop = self._stopwords
        return [t for t in tokens if word_key(t) not in stop]

    def filter_stopwords(self, tokens: Iterable[str]) -> List[str]:
        if not self._options.use_stopwords or not self._stopwords:
            return list(tokens)
        stop = self._stopwords
        return [t for t in tokens if word_key(t) not in stop]


#: 随包分发的默认停用词表（百度停用词 1395 条，已去重去注释）。
DEFAULT_STOPWORDS_PATH = Path(__file__).resolve().parent / "resources" / "baidu_stopwords.txt"


def warm_up(stopwords: Optional[Set[str]] = None) -> float:
    """预热分词器：把词典加载与一次切词的开销挪到服务启动期。

    启动时预热可缩短首次分析的分词等待时间。

    返回预热耗时（秒），调用方可以拿去打日志。任何异常都吞掉：预热只是提速，
    真失败了第一次分析自己会再加载一遍，不该让服务起不来。
    """

    global _WARMED
    start = time.perf_counter()
    try:
        segmenter = Segmenter(SegmentOptions(use_stopwords=bool(stopwords)), stopwords)
        #: 真切一句：只 initialize() 不切词的话，jieba 的 DAG 缓存与 finalseg
        #: 的 HMM 模型仍然是冷的（实测差 0.2s）。
        segmenter.cut("预热")
        segmenter.clear_cache()
        _WARMED = True
    except Exception:  # pragma: no cover - 环境相关
        import logging

        logging.getLogger("groupreport").warning("分词器预热失败，第一次分析会稍慢", exc_info=True)
    return time.perf_counter() - start


@lru_cache(maxsize=4)
def load_stopwords(path: Union[str, "Path"] = DEFAULT_STOPWORDS_PATH) -> frozenset:
    """读取停用词文件（lru_cache 只缓存纯函数结果，不算可变全局状态）。

    默认读随包分发的 `resources/baidu_stopwords.txt`；传别的路径就读那个文件。
    文件不存在时返回空集而不是抛错——停用词是「少一层过滤」，不该让整次分析失败。
    """

    words: Set[str] = set()
    try:
        handle = open(path, "r", encoding="utf-8-sig")
    except OSError:
        return frozenset()
    with handle:
        for line in handle:
            word = line.strip()
            if word and not word.startswith("#"):
                words.add(word)
    return frozenset(words)
