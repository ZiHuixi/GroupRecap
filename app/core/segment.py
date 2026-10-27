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
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Iterable, List, Mapping, Optional, Sequence, Set, Union

#: 句读切分（新词发现的「句子」粒度）。
SENTENCE_SPLIT_RE = re.compile(r"[，。！？、；：""''（）\s\n\r,\.!?\(\)]")
#: 链接
URL_RE = re.compile(r"https?://\S+|www\.\S+")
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
    if "http" in text or "www." in text:
        text = URL_RE.sub(" ", text)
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


class Segmenter:
    """jieba 封装。

    实例持有分词器，不写任何模块级可变状态；同一进程里创建多个
    Segmenter 互不影响（jieba 自己的全局词典只读）。
    """

    __slots__ = ("_jieba", "_backend", "_options", "_stopwords", "_tokenizer")

    def __init__(self, options: Optional[SegmentOptions] = None, stopwords: Optional[Set[str]] = None) -> None:
        self._options = options or SegmentOptions()
        try:
            import jieba_fast as _jieba  # type: ignore

            self._backend = "jieba_fast"
        except ImportError:  # pragma: no cover - 环境相关
            import jieba as _jieba  # type: ignore

            self._backend = "jieba"
        self._jieba = _jieba
        self._stopwords = stopwords if stopwords is not None else set()

        # 自定义词典必须落在**私有** Tokenizer 上：模块级的 jieba.dt 是进程
        # 共享的，往里加词等于给同一进程里后续所有报告偷偷改词典。
        # 没有自定义词典时走模块级共享实例（省掉约 0.5s 的词典加载）。
        self._tokenizer = None
        if self._options.user_dict_paths or self._options.extra_words:
            tokenizer = self._jieba.Tokenizer()
            tokenizer.initialize()
            for path in self._options.user_dict_paths:
                tokenizer.load_userdict(path)
            for word in self._options.extra_words:
                tokenizer.add_word(word)
            self._tokenizer = tokenizer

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
        self._jieba.initialize()
        return self._jieba.dt.FREQ

    def cut(self, text: str) -> List[str]:
        """切词，返回去空白后的 token 列表（未去停用词）。

        用 lcut 而不是 cut：cut 返回生成器，逐 token 的 Python 层迭代 +
        strip 调用在 5 万条消息上是 0.7s 的纯开销（实测 2.29s -> 1.55s）。
        这里改成 lcut + 一个列表推导，白名单式地只挡空白和超长 token。
        """

        if not text:
            return []
        tokenizer = self._tokenizer
        if tokenizer is None:
            tokens = self._jieba.lcut(text, HMM=self._options.use_hmm)
        else:
            tokens = tokenizer.lcut(text, HMM=self._options.use_hmm)
        limit = self._options.max_token_length
        if limit <= 0:
            return [t for t in tokens if t and not t.isspace()]
        return [t for t in tokens if t and not t.isspace() and len(t) <= limit]

    def cut_clean(self, text: str) -> List[str]:
        """清洗 + 切词。"""

        return self.cut(clean_text(text))

    def cut_filtered(self, text: str) -> List[str]:
        """切词 + 去停用词，一次成表（分析主路径用这个）。"""

        tokens = self.cut(text)
        if not self._options.use_stopwords or not self._stopwords:
            return tokens
        stop = self._stopwords
        return [t for t in tokens if t not in stop]

    def filter_stopwords(self, tokens: Iterable[str]) -> List[str]:
        if not self._options.use_stopwords or not self._stopwords:
            return list(tokens)
        stop = self._stopwords
        return [t for t in tokens if t not in stop]


#: 随包分发的默认停用词表（百度停用词 1395 条，已去重去注释）。
DEFAULT_STOPWORDS_PATH = Path(__file__).resolve().parent / "resources" / "baidu_stopwords.txt"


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
