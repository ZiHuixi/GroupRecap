# -*- coding: utf-8 -*-
"""分析流水线：一份 QCE 导出 -> 一份 report.json。

这个模块刻意**不 import FastAPI**，也不持有全局状态：输入路径与选项，输出
报告字典，进度通过回调往外抛。这样它同时服务三条路径——

* HTTP 上传（app/api/jobs.py 在后台线程里调它）
* 命令行（tools/bench.py 直接调它做基准）
* 测试（tests/ 里用真实导出或夹具调它，不用起服务）

分十三段计时，每段的秒数都写进 report.json 的 meta.timings。
"""

from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple, Union

from .core import params as param_registry
from .core.chains import ChainOptions, CollapseOptions, collapse_repeats, detect_chains
from .core.emoji import mine_emoji
from .core.extra import (
    ExtraBoards,
    build_repeat_boards,
    compute_interact_boards,
    compute_recall_board,
    compute_resource_boards,
)
from .core.memes import MemeOptions, MemeStage1, build_stage1, mine_memes_cached
from .core.repeat import RepeatOptions, detect_repeats
from .core.segment import SegmentOptions, Segmenter, load_stopwords
from .core.shortmeme import (
    NumericOptions,
    NumericResult,
    ShortMemeOptions,
    ShortMemeResult,
    mine_numeric_strings,
    mine_short_memes,
)
from .core.wordpair import WordPairOptions, mine_word_pairs
from .core.stats import calendar_distribution, compute_leaderboards
from .core.words import WordMiner, WordMiningOptions, finalize_word_frequency
from .core.insights import build_insights as build_insights_report
from .ingest.filters import FilterRules, apply_filters, detect_bots
from .ingest.identity import build_identity_index
from .ingest.privacy import PrivacyPolicy, apply_privacy
from .ingest.qce import load_export
from .render.avatars import load_avatars
from .render.plans import apply_plan
from .render.report import TimingBreakdown, build_report

#: 十四段的顺序与「预估占比」。占比只用来把进度条做得像回事：
#: 真实耗时与语料相关（词多则 words 段长），这里取的是 8 万条语料的实测比例。
STAGES: Tuple[Tuple[str, str, float], ...] = (
    ("load", "读取导出文件", 0.09),
    ("identity", "合并同一人的多个群名片", 0.01),
    ("filter", "剔除系统消息与机器人", 0.015),
    ("segment", "分词", 0.12),
    ("words", "发现新词与热词", 0.30),
    ("stats", "计算 13 个常规榜", 0.005),
    ("emoji", "扫表情维度", 0.01),
    ("memes", "挖长梗与短梗", 0.175),
    ("chains", "找接龙与复读", 0.025),
    ("insights", "计算分析项", 0.22),
    ("avatars", "处理头像", 0.015),
    ("render", "组装报告", 0.005),
    ("privacy", "隐私裁剪", 0.005),
    ("save", "写入报告文件", 0.005),
)

#: 进度回调的签名：stage key / 中文说明 / 0~1 的总进度
ProgressFn = Callable[[str, str, float], None]

#: 「还要不要继续跑」的探针。返回 True 表示用户已经点了取消。
StopFn = Callable[[], bool]


class AnalysisCancelled(Exception):
    """用户主动取消（不是失败）。只在段边界抛出，见 _Progress.__call__。"""


class _Progress:
    """把「第几段、段内进度」换算成 0~1 的总进度，顺便当取消点的哨兵。

    取消只在**段边界**生效：每段的实现是纯函数、内部没有埋检查点，硬要中断
    只能靠线程 kill（Python 里不可控，且会把写了一半的 json 留在磁盘上）。
    14 段的实测耗时里最长一段（words）约 8 秒、insights 约 6 秒，所以点了
    取消到真的停下来最多等一段——这个延迟换来的是「报告要么完整、要么不存在」，
    比「取消后留下半份文件」更值得。
    """

    __slots__ = ("_fn", "_done", "_marks", "_should_stop")

    def __init__(self, fn: Optional[ProgressFn], should_stop: Optional[StopFn] = None) -> None:
        self._fn = fn
        self._done = 0.0
        self._should_stop = should_stop
        self._marks: Dict[str, Tuple[float, float, str]] = {}
        cursor = 0.0
        for key, label, weight in STAGES:
            self._marks[key] = (cursor, weight, label)
            cursor += weight

    def __call__(self, stage: str, ratio: float = 1.0, message: str = "") -> None:
        #: 放在最前面：即使调用方没给 progress 回调，取消也必须生效
        if self._should_stop is not None and self._should_stop():
            raise AnalysisCancelled("用户已取消")
        if self._fn is None:
            return
        start, weight, label = self._marks.get(stage, (self._done, 0.0, stage))
        ratio = min(1.0, max(0.0, ratio))
        self._done = min(1.0, start + weight * ratio)
        self._fn(stage, message or label, self._done)


@dataclass(frozen=True, slots=True)
class AnalyzeOptions:
    """一次分析的全部开关。默认值 = 「用户什么都不改」时的行为。"""

    #: 分词是否过滤停用词
    use_stopwords: bool = True
    #: 过滤开关（与 ingest/filters.py 的 FilterRules 一一对应）
    drop_bots: bool = True
    drop_system: bool = True
    drop_cards: bool = False
    drop_pure_image: bool = False
    drop_forward: bool = False
    drop_sticker: bool = False
    #: 手动剔除 / 只保留 的成员 uin（用户在界面上勾的）
    exclude_uins: Tuple[str, ...] = ()
    only_uins: Tuple[str, ...] = ()
    #: 时间范围（毫秒时间戳，0 表示不限）。用户导出时已经限定过区间，
    #: 这里是给「同一份导出里只看某几个月」准备的第二道闸门。
    start_ms: int = 0
    end_ms: int = 0
    #: 榜单条数 / 热词条数（报告里实际展示的）
    top_n: int = 10
    top_words: int = 200
    #: 候选包的榜单宽度上限。报告仍按 top_n 截断，只有 candidates/ 下那份按这个
    #: 口径建榜 —— 用户在取舍页把榜长从 10 拉到 200 时不用重新分析。
    #: 建榜成本：top_n 10 → 200 实测多 0.16 秒（8 万条语料），可以忽略。
    candidate_top_n: int = 200
    #: 是否产出候选包（candidates/<report_id>/candidates.json + avatars/*.webp）。
    #: 关掉就回到 v2 的行为：一次分析只有一份 report.json。
    with_candidates: bool = True
    #: 拼词建议（成本约 0.8 秒，默认开）
    with_wordpairs: bool = True
    #: 长梗与接龙（关掉能省 1~2 秒，用于快速预览）
    with_memes: bool = True
    with_chains: bool = True
    #: 梗的三个可调参数（取舍页的三根滑块）。默认值 = 中间档 min_len=4 / min_count=5，
    #: 实测真实 7.4 万条语料 924 条候选（其中 2~4 字 589 条）、约 3.1 秒。
    #: 调这些参数不需要重跑整条流水线：同一个 MemeStage1 上换参数重跑即可
    #: （见 memes.py 的阶段 1 缓存，省 35~50%），所以取舍页可以拖动滑块实时看结果。
    meme_min_len: int = 4
    meme_min_count: int = 5
    meme_min_cjk_ratio: float = 0.5
    #: 短梗通道（复用现成的全量词表，抓「不在 jieba 词典但用法固定」的 2~4 字词）。
    #: 只产候选、不做「是不是梗」的判定：实测 209 条、增量 0.83 秒。
    with_short_memes: bool = True
    #: 数字串清单（「666」「325」这类）。纯数字永远过不了梗的字符闸门
    #: （memes.py 的 len(set(text)) <= 2），所以单开一条通道把清单摆出来让人勾。
    #: 增量 0.06 秒；裸发率阈值默认 0.10 时出 6 条，调到 0 就出全 107 条。
    with_numeric: bool = True
    numeric_min_bare_ratio: float = 0.10
    #: 复读三榜（事件 / 复读者 / 首发者）。实测扫描全量 7.4 万条约 0.22 秒，
    #: 比接龙还便宜，所以不跟 with_chains 绑在一起：接龙要 5 人以上才算事件，
    #: 复读两个人就算一次，两者判据不同，用户可能只想要其中一个。
    with_repeats: bool = True
    #: 表情维度（字形 / 时段 / 情绪分类 / 传染链 / 年度表情 / 个人画像）。
    #: 实测 7.4 万条语料约 0.8 秒（单遍扫描 + 冠军第二遍），关掉就没有 emoji 键。
    with_emoji: bool = True
    #: 头像：不给 zip 时按导出文件同级的 avatars 目录自动找
    with_avatars: bool = True
    avatars_path: str = ""
    #: 头像从哪儿来。auto = 有 zip 就用 zip、没有就走腾讯接口；
    #: zip = 只用 zip（用户明确提供了头像包）；api = 只用接口（不读 zip）；
    #: none = 一个都不取（隐私档 private 的默认，别把 uin 悄悄发给腾讯）。
    #: 之所以把 auto 留成默认：老用户的 avatars 目录里还躺着 zip，行为不变。
    avatar_source: str = "auto"
    #: 走接口时的档位（100 / 140 / 640）。140 实测平均 6,780 B，够看清脸。
    avatar_api_size: int = 140
    #: 「剔除复读内容」：接龙链只留第一条，另一套热词写进 topWordsNoRepeat
    collapse_repeats: bool = False
    #: 隐私口径：private / share / public
    privacy_mode: str = "private"
    #: 报告标题（空 = 群名 + " · 年度报告"）
    title: str = ""
    #: 强制 ijson 流式解析（大文件默认就会走流式）
    force_stream: bool = False
    #: 用户词典：分词时额外认识的词
    extra_words: Tuple[str, ...] = ()
    #: 参数注册表里非 analyze 组的覆写（((组, 字段, 值), ...)）。
    #: 不给 108 个参数各长一个字段：frozen+slots 的 AnalyzeOptions 会被 jobs 当
    #: 不可变快照传进线程，还要能 hash 与比较；一层元组比一百个字段更省心，
    #: 而「哪个参数归哪一层」的知识只住在 core/params.py 一个地方。
    overrides: Tuple[Tuple[str, str, object], ...] = ()


@dataclass(slots=True)
class AnalysisResult:
    """流水线的返回值。report 就是最终写进磁盘的那份 JSON。"""

    report: Dict[str, object]
    report_id: str
    json_path: Path
    json_bytes: int
    seconds: float
    timings: Dict[str, float]
    #: 拼词建议（「两个 token 老挨在一起，是不是该合成一个词」）
    word_pairs: List[Dict[str, object]] = field(default_factory=list)
    #: 短梗候选（复用热词的全量词表，只标「不在 jieba 词典」这一列，不判定是不是梗）
    short_memes: ShortMemeResult = field(default_factory=lambda: ShortMemeResult([], {}))
    #: 数字串清单（666 / 325 这类；纯数字过不了梗的字符闸门，单开一条通道）
    numerics: NumericResult = field(default_factory=lambda: NumericResult([], {}))
    #: 阶段 1 缓存（文档集 + 每篇 token）。取舍页换参数重跑时传回 mine_memes_cached，
    #: 省掉 1.6 秒的分词与归一化；不含任何中间候选，所以结果与全新计算逐条一致。
    meme_stage1: Optional[MemeStage1] = None
    #: 候选包（宽口径 report：榜单 200 行、热词 freq>=5 全量、接龙/复读不截断）。
    #: 头像已换成文件名，字节在 candidate_avatars 里，落盘由 render/candidates.py 做。
    candidates: Optional[Dict[str, object]] = None
    #: 候选包头像：文件名 -> webp 原始字节（文件名是 a0001.webp 这种，不带 uin，
    #: 免得隐私模式下从文件名反推身份）。
    candidate_avatars: Dict[str, bytes] = field(default_factory=dict)
    #: 这一轮**真重算**了哪几层（app/core/params.py 的 LAYER_KEYS）。全新分析是
    #: 十层全在；换了「梗最小长度」再跑就只剩 memes2 与 render —— 界面据此写
    #: 「这次重跑了 2 层，用了 2.4 秒」。
    layers: List[str] = field(default_factory=list)
    #: 表情维度那一整块（契约见 docs/EMOJI-PAYLOAD.md）。None = 没算，或群里一条表情
    #: 都没有 —— 两种情况都不该写进报告顶层，前端与模板按「块不可用」处理。
    emoji: Optional[Dict[str, object]] = None
    #: 这一轮分析项里有多少条是**从上一轮原样搬过来**的（没重算）。0 = 全量跑过。
    #: 界面据此写「189 项里复用了 165 项」，也是 tests/test_reanalyze.py 的观测点。
    insight_reused: int = 0


@dataclass(slots=True)
class RunCache:
    """重新分析用的中间结果缓存（进程里只留当前正在调参数的那一份）。

    为什么要有它：调一根「梗最小长度」的滑块，理想代价是重跑 memes2 一层
    （1.5~2.3 秒），而不是整条流水线（10 秒）。可 L1（读取 + 归并 + 过滤 +
    分词）与 L2（新词发现）占了三分之二的时间，而它们与梗的参数无关。

    **它只缓存「与后续参数无关的中间产物」**，不缓存任何候选或榜单成品 ——
    所以拿它重跑出来的报告与全新跑一遍逐字节相同（tests/test_reanalyze.py
    拿 12 组参数变动逐一比过）。

    怎么用：调用方用 ``params.layers_for(changed_keys)`` 算出要重跑哪几层，
    调 ``prepare(layers)`` 把其余层标成可复用，再
    ``run_analysis(..., cache=cache)``。流水线只读 ``ready``，它不判断
    「参数变了没有」—— 那是注册表的活。

    内存实测（8.1 万条导出）：kept 16.9 MB + texts 5.5 MB + tokens 31.0 MB +
    keys 0.4 MB ≈ 54 MB。换报告或删报告要 release()。
    """

    report_id: str = ""
    #: 可以直接复用的层（app/core/params.py 的 LAYER_KEYS 子集）
    ready: Set[str] = field(default_factory=set)

    # ---- l1：读取 + 归并 + 过滤 + 分词
    export: Any = None
    identity: Any = None
    rules: Any = None
    bots: Any = ()
    scoped: List[Any] = field(default_factory=list)
    kept: List[Any] = field(default_factory=list)
    filter_stats: Any = None
    segmenter: Any = None
    texts: List[str] = field(default_factory=list)
    sender_keys: List[str] = field(default_factory=list)
    has_link: List[bool] = field(default_factory=list)
    tokens: List[Any] = field(default_factory=list)

    # ---- mining：新词发现（含「折叠复读」那一路的第二遍发现）
    mining: Any = None
    d_mining: Any = None
    collapsed: int = 0

    # ---- finalize：热词汇总（只依赖 mining，改榜长 / 热词条数只需重跑这一层）
    word_entries: List[Any] = field(default_factory=list)
    dedup_entries: List[Any] = field(default_factory=list)
    candidate_words: List[Any] = field(default_factory=list)

    # ---- wordpairs：拼词建议（唯一真正慢的一步，实测 4.1s，所以单独一层）
    pair_rows: List[Dict[str, object]] = field(default_factory=list)
    wordpairs_done: bool = False

    # ---- stats：常规榜 + 互动榜
    boards: Any = None
    months: Any = None
    weekdays: Any = None
    interact: Any = None

    # ---- emoji：表情维度（只依赖 l1 的 kept + identity）
    emoji: Optional[Dict[str, object]] = None
    #: 与 avatar_done 同理：群里一条表情都没有时产物是 None，但「算过了」这个结论
    #: 本身可复用，不能用「有没有产物」反推「跑过没跑过」。
    emoji_done: bool = False

    # ---- memes1 / memes2：梗的两阶段
    stage1: Any = None
    memes: Any = None
    short_memes: Any = None
    numerics: Any = None

    # ---- chains：接龙与复读
    chains: Any = None
    repeats: Any = None

    # ---- insights：189 个分析项（只依赖 l1 的 kept + identity + texts/tokens）
    blocks: Any = None
    #: 与 emoji_done 同理：分析项一条都产不出时产物是空的，但「算过了」可复用。
    insights_done: bool = False
    #: 上一轮算分析项时，哪些数据源是**新算的**（ctx 字段名，如 "emoji" / "memes"）。
    #: 项级复用靠它：这一轮重算的数据源若与某项声明的 sources 没有交集，那一项就
    #: 原样搬过来（见 base.build_insights 的 changed / reuse 参数）。
    insights_changed: Set[str] = field(default_factory=set)

    # ---- avatars
    avatar_data: Dict[str, str] = field(default_factory=dict)
    avatar_bytes: int = 0
    avatar_source: int = 0
    avatar_files: Dict[str, str] = field(default_factory=dict)
    avatar_payloads: Dict[str, bytes] = field(default_factory=dict)
    #: 这一层「看过一遍了」—— 没有头像包时 avatar_files 是空的，但结论（没有头像）
    #: 本身是可复用的，不能用「有没有产物」反推「跑过没跑过」。
    avatar_done: bool = False

    def prepare(self, layers: Optional[Sequence[str]] = None) -> "RunCache":
        """标记哪几层要重跑（其余可复用）。layers 为空 = 全部重跑。"""

        if not layers:
            self.ready.clear()
            return self
        wanted = set(str(key) for key in layers)
        self.ready = set(param_registry.LAYER_KEYS) - wanted
        return self

    def release(self) -> None:
        """把大块引用还掉。分词器里的切词缓存占得最多，先清它。"""

        segmenter = self.segmenter
        if segmenter is not None:
            try:
                segmenter.clear_cache()
            except Exception:  # noqa: BLE001 - 释放失败不该影响调用方
                pass
        self.ready.clear()
        self.export = None
        self.identity = None
        self.rules = None
        self.bots = ()
        self.scoped = []
        self.kept = []
        self.filter_stats = None
        self.segmenter = None
        self.texts = []
        self.sender_keys = []
        self.has_link = []
        self.tokens = []
        self.mining = None
        self.d_mining = None
        self.collapsed = 0
        self.word_entries = []
        self.dedup_entries = []
        self.candidate_words = []
        self.pair_rows = []
        self.wordpairs_done = False
        self.boards = None
        self.months = None
        self.weekdays = None
        self.interact = None
        self.emoji = None
        self.emoji_done = False
        self.stage1 = None
        self.memes = None
        self.short_memes = None
        self.numerics = None
        self.chains = None
        self.repeats = None
        self.blocks = None
        self.insights_done = False
        self.insights_changed = set()
        self.avatar_data = {}
        self.avatar_bytes = 0
        self.avatar_source = 0
        self.avatar_files = {}
        self.avatar_payloads = {}
        self.avatar_done = False


# ------------------------------------------------------------------ 小工具


def find_avatar_zip(export_path: Union[str, Path]) -> Optional[Path]:
    """在导出文件同级的 avatars/ 里找同群的头像包。

    QCE 的命名分别是 group_<群名>_<群号>_<ts>.json 与
    group_avatars_<群名>_<群号>_<ts>.zip，只能按 <群名>_<群号> 匹配。
    接受 str：`run_analysis` 的公开签名就是字符串路径，别让调用方踩类型不一致。
    """

    export_path = Path(export_path)
    parts = export_path.stem.split("_")
    if len(parts) < 3:
        return None
    prefix = "_".join(parts[1:3])
    folder = export_path.parent / "avatars"
    if not folder.is_dir():
        return None
    for candidate in sorted(folder.glob("*.zip")):
        if prefix in candidate.stem:
            return candidate
    return None


def new_report_id() -> str:
    """报告 id：时间前缀 + 随机后缀。可排序，又能并行生成。"""

    return time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]


def _in_range(messages: Sequence, start_ms: int, end_ms: int) -> List:
    if not start_ms and not end_ms:
        return list(messages)
    lo = start_ms or 0
    hi = end_ms or (1 << 62)
    return [m for m in messages if lo <= m.timestamp_ms <= hi]


# ------------------------------------------------------------------ 主流程


#: 层的依赖关系（谁的前置没算，它就不能复用）。顺序与 params.LAYER_KEYS 一致，
#: 是拓扑序 —— 所以下面那个 for 循环剥一次就够了。
_LAYER_DEPS: Dict[str, Tuple[str, ...]] = {
    "l1": (),
    "mining": ("l1",),
    "finalize": ("mining",),
    "stats": ("l1",),
    "emoji": ("l1",),
    "memes1": ("l1",),
    "memes2": ("memes1",),
    "chains": ("l1",),
    #: 分析项读的是**已经算好的中间产物**（emoji / memes / chains / word_pairs /
    #: extras），但这些依赖**不进层依赖表**：整层重算会让「改一个表情参数」从
    #: 0.3 秒变成重算全部分析项。层依赖这里只留 l1（最粗的那道闸门），真正的
    #: 取舍交给项级复用 —— 每项在 registry 里声明自己读哪些来源（ItemDecl.sources），
    #: 只有「来源被重算过」的那几项才真跑，其余从上一轮 blocks 原样搬过来。
    "insights": ("l1",),
    "wordpairs": ("l1",),
    "avatars": ("l1",),
    "render": (),
}

#: 这一层「算过」的判据。缓存可能不完整（上一轮换过报告、跑到一半被取消），
#: 而半份缓存拼出来的报告会与全新跑不一样 —— 宁可多跑一层也不能静默用旧数据。
_LAYER_READY: Dict[str, Any] = {
    "l1": lambda c: bool(c.kept),
    "mining": lambda c: c.mining is not None,
    "finalize": lambda c: bool(c.word_entries),
    "stats": lambda c: c.boards is not None,
    "emoji": lambda c: c.emoji_done,
    "memes1": lambda c: c.stage1 is not None,
    "memes2": lambda c: c.memes is not None,
    "chains": lambda c: c.repeats is not None,
    "insights": lambda c: c.insights_done,
    "wordpairs": lambda c: c.wordpairs_done,
    "avatars": lambda c: c.avatar_done,
    "render": lambda c: True,
}


def _usable_layers(cache: Optional[RunCache], reused: Set[str]) -> Set[str]:
    """把 cache.ready 里其实没法复用的层剔掉（前置层没算、或产物是空的）。"""

    if cache is None or not reused:
        return set()
    usable = set(reused)
    for key in param_registry.LAYER_KEYS:
        if key not in usable:
            continue
        if any(dep not in usable for dep in _LAYER_DEPS.get(key, ())):
            usable.discard(key)
            continue
        check = _LAYER_READY.get(key)
        if check is not None and not check(cache):
            usable.discard(key)
    return usable


def _reusable_blocks(cache: Optional[RunCache]) -> Optional[Dict[str, Any]]:
    """上一轮的分析项块（id -> 块），供项级复用。没有就返回 None。

    ``cache.blocks`` 存的是 as_report() 的整份结构（version / order / items / errors），
    而 build_insights 的 ``reuse`` 要的是里面 items 那一层。
    """

    if cache is None or not cache.insights_done or not isinstance(cache.blocks, dict):
        return None
    items = cache.blocks.get("items")
    return items if isinstance(items, dict) else None


def _insights_changed(
    cache: Optional[RunCache],
    reused: Set[str],
    *,
    emoji_payload: Any,
    memes: Any,
    short_memes: Any,
    numerics: Any,
    chains: Any,
    repeats: Any,
    word_pairs: Any,
    extras: Any,
) -> Set[str]:
    """算出「这一轮有哪些数据源是重算的」，供项级复用用。

    判据是**层是否被重跑**，而不是「产物是不是同一个对象」：层没被重跑时它的
    产物就是从 cache 里取出来的旧对象，重跑过的才是新对象。两者对不上会很危险 ——
    「产物相同」在空数据时会误判（没表情的群 emoji_payload 恒 None），所以宁可
    按层算。l1 没复用等于 kept/texts/tokens 全换了，所有项都要重算。

    extras 没有独立层，它跟着 stats / chains / emoji / l1 一起变：只要其中任何
    一层重跑过就当作变了。
    """

    if cache is None:
        #: 没有缓存 = 全新跑，所有项都要算。
        return set(_INSIGHT_SOURCES)

    if "l1" not in reused:
        return set(_INSIGHT_SOURCES)

    changed: Set[str] = set()
    if "emoji" not in reused:
        changed.add("emoji")
    if "memes2" not in reused:
        changed.update(("memes", "short_memes", "numerics"))
    if "chains" not in reused:
        changed.update(("chains", "repeats"))
    if "wordpairs" not in reused:
        changed.add("word_pairs")
    if not reused & {"stats", "chains", "emoji"}:
        #: extras 由 stats 的互动榜 / chains 的复读榜 / l1 的资源统计拼成，
        #: 三者都没重跑时它才是旧的那一份。
        changed.add("extras")
    return changed


#: 分析项可能读的全部可选数据源（ctx 字段名）。没被重算的那些不会进 changed。
_INSIGHT_SOURCES: Tuple[str, ...] = (
    "emoji",
    "memes",
    "short_memes",
    "numerics",
    "chains",
    "repeats",
    "word_pairs",
    "extras",
    "export",
    "filter_stats",
    "texts",
    "tokens",
    "word_freq",
)


def run_analysis(
    export_path: str,
    *,
    options: Optional[AnalyzeOptions] = None,
    report_id: str = "",
    output_path: Optional[str] = None,
    progress: Optional[ProgressFn] = None,
    should_stop: Optional[StopFn] = None,
    plan: Optional[Dict[str, object]] = None,
    cache: Optional[RunCache] = None,
) -> AnalysisResult:
    """跑完整流程并把 report.json 写到 output_path（缺省写到内存不落盘）。

    should_stop 是一个「取消探针」：每个段边界问一次，返回 True 就抛
    AnalysisCancelled，此时**磁盘上不会留下任何文件**（落盘是最后一段）。

    plan 是取舍偏好（见 app/render/plans.py）：给了就套在**正式报告**上，
    候选包永远是全量 —— 取舍页要能撤回到「什么都没改」，所以候选包不能被
    上一轮的 plan 污染。不给就是全量直出，与 v2 一致。
    """

    opt = options or AnalyzeOptions()
    tick = _Progress(progress, should_stop)
    timings = TimingBreakdown()
    wall = time.perf_counter()
    path = Path(export_path).resolve()
    rid = report_id or new_report_id()
    #: 重新分析时把上一轮的中间结果带进来（见 RunCache 的 docstring）。它只复用
    #: cache.ready 里点过名的层，其余照常重算 —— 所以「复用了哪几层」与参数是否
    #: 真的改过无关，是调用方（app/api/reports.py 的 reanalyze）算出来的。
    reused = _usable_layers(cache, set(cache.ready) if cache is not None else set())
    layers: List[str] = [key for key in param_registry.LAYER_KEYS if key not in reused]

    # ---- 1. 读取
    if "l1" in reused and cache is not None and cache.kept:
        tick("load", 1.0, "复用上一轮的读入结果")
        export = cache.export
        identity = cache.identity
        rules = cache.rules
        bots = cache.bots
        scoped = cache.scoped
        kept = cache.kept
        filter_stats = cache.filter_stats
        segmenter = cache.segmenter
        texts = cache.texts
        sender_keys = cache.sender_keys
        has_link = cache.has_link
        tokens = cache.tokens
    else:
        tick("load", 0.1, "正在读取导出文件…")
        mark = time.perf_counter()
        export = load_export(str(path), force_stream=opt.force_stream)
        timings.load = time.perf_counter() - mark
        tick("load", 1.0, "读入 %d 条消息" % len(export.messages))

        # ---- 2. 身份归并
        tick("identity", 0.2)
        mark = time.perf_counter()
        identity = build_identity_index(export.messages)
        timings.identity = time.perf_counter() - mark
        tick("identity", 1.0, "认出 %d 位发言人" % len(identity.senders))

        # ---- 3. 过滤（含机器人识别）
        tick("filter", 0.2)
        mark = time.perf_counter()
        rules = param_registry.build_filter_rules(opt)
        bots = detect_bots(export.messages, identity, rules) if rules.drop_bots else ()
        scoped = _in_range(export.messages, opt.start_ms, opt.end_ms)
        kept, filter_stats = apply_filters(scoped, identity, rules)
        # apply_filters 的 total_input 是「这次传进去的条数」，时间范围裁过之后
        # 要如实反映，否则报告里「共 8 万条、分析 6 万条」会对不上。
        filter_stats.total_input = len(scoped)
        timings.filter = time.perf_counter() - mark
        tick("filter", 1.0, "保留 %d 条，剔除 %d 条" % (filter_stats.kept, filter_stats.dropped_total))

        # ---- 4. 分词
        tick("segment", 0.15)
        mark = time.perf_counter()
        stopwords = load_stopwords() if opt.use_stopwords else frozenset()
        segmenter = Segmenter(param_registry.build_segment_options(opt), set(stopwords))
        texts = []
        sender_keys = []
        #: 短梗通道要用「这条消息带没带链接」来剔「转发链接时顺手打的几个字」。
        #: 与 texts 一一对应，所以只能在这个循环里收（后面的榜单统计拿不到这个顺序）。
        has_link = []
        for message in kept:
            if not message.text:
                continue
            texts.append(message.text)
            sender_keys.append(identity.key_of(message.sender))
            has_link.append(bool(message.has_link))
        tokens = [segmenter.cut_filtered(text) for text in texts]
        timings.segment = time.perf_counter() - mark
        tick("segment", 1.0, "切了 %d 条有正文的消息" % len(texts))

        if cache is not None:
            #: 传进来的缓存由流水线自己填 L1 这一段（调用方只负责 prepare 与
            #: release）：谁算的谁填，省得两处各写一遍字段名还容易漏。
            cache.report_id = rid
            cache.export = export
            cache.identity = identity
            cache.rules = rules
            cache.bots = bots
            cache.scoped = scoped
            cache.kept = kept
            cache.filter_stats = filter_stats
            cache.segmenter = segmenter
            cache.texts = texts
            cache.sender_keys = sender_keys
            cache.has_link = has_link
            cache.tokens = tokens


    # ---- 5. 新词 + 热词
    tick("words", 0.1)
    mark = time.perf_counter()
    word_options = param_registry.build_word_mining_options(opt)
    if "mining" in reused and cache is not None and cache.mining is not None:
        mining = cache.mining
        collapsed = cache.collapsed
        d_mining = cache.d_mining
    else:
        miner = WordMiner(word_options, segmenter)
        mining = miner.discover(
            texts,
            tokens,
            freq_dict=segmenter.known_words,
            senders_per_text=sender_keys,
        )
        # 5b. 「剔除复读内容」的另一套热词：先把接龙链折叠掉再挖一遍。
        #: 这一段产物按「是不是要折叠」分两种，折叠关掉时它就是空的 —— 空的也
        #: 存进缓存，否则重跑时无从判断「上一轮压根没算」还是「算出来是空的」。
        collapsed = 0
        d_mining = None
        if opt.collapse_repeats:
            tick("words", 0.55, "正在折叠复读接龙…")
            collapsed_messages, collapsed, _chain_count = collapse_repeats(
                kept,
                key_of=identity.key_of,
                options=param_registry.build_collapse_options(opt),
            )
            d_texts: List[str] = []
            d_keys: List[str] = []
            for message in collapsed_messages:
                if not message.text:
                    continue
                d_texts.append(message.text)
                d_keys.append(identity.key_of(message.sender))
            d_tokens = [segmenter.cut_filtered(text) for text in d_texts]
            d_mining = WordMiner(word_options, segmenter).discover(
                d_texts,
                d_tokens,
                freq_dict=segmenter.known_words,
                senders_per_text=d_keys,
            )
        if cache is not None:
            cache.mining = mining
            cache.d_mining = d_mining
            cache.collapsed = collapsed
    if "finalize" in reused and cache is not None and cache.word_entries:
        word_entries = cache.word_entries
        dedup_entries = cache.dedup_entries
        candidate_words = cache.candidate_words
    else:
        word_entries = finalize_word_frequency(mining, word_options, identity=identity)
        dedup_entries = []
        if opt.collapse_repeats and d_mining is not None:
            dedup_entries = finalize_word_frequency(d_mining, word_options, identity=identity)
        #: 候选包要一份更宽的热词表（freq>=5 的全量，取舍页才有的可剔）：finalize 是纯
        #: 函数，二次调用只多重排一次序，成本可忽略。
        #: 上限给 3000 而不是全量：候选包实测 5000 词要 1.16 MB（占整包的 62%），
        #: 而取舍页上没人会滚过 3000 行 —— 截在 3000 是「够用」与「不虚胖」的中间点。
        candidate_words = word_entries
        if opt.with_candidates:
            wide_word_options = replace(word_options, top_n=3000, min_freq=5)
            if wide_word_options != word_options:
                candidate_words = finalize_word_frequency(
                    mining, wide_word_options, identity=identity
                )
        if cache is not None:
            cache.word_entries = word_entries
            cache.dedup_entries = dedup_entries
            cache.candidate_words = candidate_words

    # 5c. 拼词建议：两个 token 总挨在一起，可能该是一个词。
    #: 单独一层缓存：它实测 4.1s（wordpair.mine_word_pairs 要跑 PMI + 左右熵），
    #: 而 top_words 之类只影响 finalize 的改动不该连带把它重算一遍。
    if "wordpairs" in reused and cache is not None and cache.wordpairs_done:
        pair_rows = cache.pair_rows
    else:
        pair_rows = []
        if opt.with_wordpairs:
            tick("words", 0.8, "正在找拼词候选…")
            pair_result = mine_word_pairs(
                texts,
                segmenter.cut,
                options=param_registry.build_word_pair_options(opt),
                known_words=segmenter.known_words,
            )
            pair_rows = [row.as_dict() for row in pair_result.suggested]
        if cache is not None:
            cache.pair_rows = pair_rows
            cache.wordpairs_done = True
    timings.words = time.perf_counter() - mark
    tick("words", 1.0, "热词 %d 个、拼词建议 %d 条" % (len(word_entries), len(pair_rows)))

    # ---- 6. 13 个常规榜
    #: 榜单的建造宽度。只给 top_n=10 的话，用户想在取舍页把榜长拉到 200 就得重新
    #: 分析一遍；按 200 建榜只多 0.16 秒（8 万条语料），却能把「榜长」从分析参数
    #: 降级成纯渲染参数 —— 报告里仍按 top_n 切片，切出来的 rank / value 与窄口径
    #: 建榜逐行一致（_build_entries 的截断点在排序之后）。
    wide_top_n = max(opt.top_n, opt.candidate_top_n) if opt.with_candidates else opt.top_n
    tick("stats", 0.3)
    mark = time.perf_counter()
    bot_keys = frozenset(bot.key for bot in bots)
    #: 被 exclude_uins 点名剔除的人，也要从「手滑榜」这种吃全量消息的榜里消失，
    #: 所以把 uin 换算成归并主键，和 bot 的 key 合成一个集合。
    dropped_keys = frozenset(
        key for key in (identity.key_of_uin(uin) for uin in rules.exclude_uins) if key
    )
    hidden_keys = bot_keys | dropped_keys
    if "stats" in reused and cache is not None and cache.boards is not None:
        boards = cache.boards
        months = cache.months
        weekdays = cache.weekdays
        interact = cache.interact
    else:
        boards = compute_leaderboards(kept, identity, top_n=wide_top_n, exclude_keys=hidden_keys)
        months, weekdays = calendar_distribution(kept)
        #: 互动动作（拍一拍 / 踢了踢 / 戳了戳 …）在 QCE 里是 subType=17 的 system
        #: 消息，默认过滤规则整条丢掉，kept 里一条都没有，所以这里传 scoped。
        #: 代价 <0.01 秒（8 万条里 3,792 条），不做开关。
        interact = compute_interact_boards(
            scoped, identity, top_n=wide_top_n, exclude_keys=hidden_keys
        )
        if cache is not None:
            cache.boards = boards
            cache.months = months
            cache.weekdays = weekdays
            cache.interact = interact
    timings.stats = time.perf_counter() - mark
    tick("stats", 1.0, "榜单算完")

    # ---- 7. 表情维度
    #: 扫的是 kept（不是 scoped）：互动动作是系统消息，没有正文也就没有表情。
    #: 一条表情都没有时 mine_emoji 返回 None —— 报告顶层就不写 emoji 这个键，
    #: 模板按「块不可用」处理，而不是画出一片 0。
    mark = time.perf_counter()
    emoji_payload: Optional[Dict[str, object]] = None
    if opt.with_emoji:
        tick("emoji", 0.1)
        if "emoji" in reused and cache is not None and cache.emoji_done:
            emoji_payload = cache.emoji
        else:
            #: 丝带的起止必须与 meta.time_range 同源（build_report 用的是 export.messages
            #: 的首末，不是 kept 的首末 —— 过滤掉头尾几条消息时天数才对得上）。
            export_messages = export.messages
            start_ms = min((m.timestamp_ms for m in export_messages), default=0)
            end_ms = max((m.timestamp_ms for m in export_messages), default=0)
            emoji_payload = mine_emoji(
                kept,
                identity,
                options=param_registry.build_emoji_options(opt),
                start_ms=start_ms,
                end_ms=end_ms,
            )
            if cache is not None:
                cache.emoji = emoji_payload
                cache.emoji_done = True
        tick("emoji", 1.0, "表情 %d 种" % (len(emoji_payload["overview"]["all"]) if emoji_payload else 0))
    timings.emoji = time.perf_counter() - mark

    # ---- 8. 长梗 + 短梗 + 数字串
    mark = time.perf_counter()
    memes = None
    short_memes = ShortMemeResult([], {})
    numerics = NumericResult([], {})
    stage1: Optional[MemeStage1] = None
    if opt.with_memes:
        tick("memes", 0.1)
        #: 阶段 1（归一化 + 全量分词）用最宽的 min_len=2 建一次缓存：取舍页要反复
        #: 换 min_len / min_count 试参数，每次重建就是 1.6 秒的纯浪费，而缓存的是
        #: 「文档集 + 每篇 token」这一层，不含任何中间候选 —— 所以重跑结果与全新
        #: 计算逐条一致（8 组参数实测等价，见 docs/UX-UPGRADE-PLAN.md §1.1）。
        if "memes1" in reused and cache is not None and cache.stage1 is not None:
            stage1 = cache.stage1
        else:
            stage1 = build_stage1(kept, key_of=identity.key_of, cut=segmenter.cut)
        meme_options = param_registry.build_meme_options(opt, wide_top_n)
        if "memes2" in reused and cache is not None and cache.memes is not None:
            memes = cache.memes
            short_memes = cache.short_memes
            numerics = cache.numerics
        else:
            memes = mine_memes_cached(stage1, cut=segmenter.cut, options=meme_options)
            tick("memes", 0.7, "梗候选 %d 条" % len(memes.candidates))
            if opt.with_short_memes:
                #: 短梗复用上面那份全量词频（WordMiner 已经算过），所以增量只有 0.8 秒；
                #: 它只产候选、不判定，inDict 只是一列提示（在词典里的也可能是梗）。
                short_memes = mine_short_memes(
                    texts,
                    tokens,
                    sender_keys,
                    has_link,
                    word_freq=mining.word_freq,
                    known_words=segmenter.known_words,
                    options=param_registry.build_short_meme_options(opt),
                )
                tick("memes", 0.9, "短梗候选 %d 条" % len(short_memes.items))
            if opt.with_numeric:
                #: 纯数字永远过不了梗的字符闸门（len(set(text)) <= 2 会挡掉 666/233/42），
                #: 所以单开一条通道把数字串摆出来让人勾 —— 自动判定必错，清单不会。
                numerics = mine_numeric_strings(
                    texts,
                    sender_keys,
                    options=param_registry.build_numeric_options(opt),
                )
                tick("memes", 1.0, "数字串 %d 条" % len(numerics.items))
        if cache is not None:
            cache.stage1 = stage1
            cache.memes = memes
            cache.short_memes = short_memes
            cache.numerics = numerics
    timings.memes = time.perf_counter() - mark

    # ---- 9. 接龙 + 复读
    #: 两件事放在同一段计时里：都是「同一句话被多人重复」的扫描，输入同一份
    #: kept，实测加起来 0.4 秒（接龙 0.24 + 复读 0.22），单开一段只为计时好看
    #: 不值当，反而会打乱前端进度条的 12 段预设。
    mark = time.perf_counter()
    if "chains" in reused and cache is not None and cache.repeats is not None:
        chains = cache.chains
        repeats = cache.repeats
    else:
        chains = None
        repeats = None
        if opt.with_chains:
            tick("chains", 0.2)
            #: 同时给 key_of 与 name_of：name_of 收归并主键，能拿到群名片优先级
            #: 最高的展示名（只用 sender.name 会退化成原始昵称）
            #: top_n 给 1e9：接龙栏在 report.py 里按需截断，但候选包要全量。
            #: 传大只影响最后 finished[:top_n] 那一步，前面的扫描一分不少也一分不多。
            chains = detect_chains(
                kept,
                options=param_registry.build_chain_options(opt),
                key_of=identity.key_of,
                name_of=identity.name_of,
            ).chains
            tick("chains", 0.6, "接龙 %d 条" % len(chains))
        if opt.with_repeats:
            #: top_n 给 1e9：复读三榜里「事件」那一栏要在 report.py 里截断，
            #: 但「复读者 / 首发者」两个个人榜要的是全量聚合，先截了会漏人。
            repeats = detect_repeats(
                kept,
                options=param_registry.build_repeat_options(opt),
                key_of=identity.key_of,
                name_of=identity.name_of,
            )
            tick("chains", 1.0, "复读事件 %d 条" % repeats.stats.get("events", 0))
        if cache is not None:
            cache.chains = chains
            cache.repeats = repeats
    timings.chains = time.perf_counter() - mark

    #: 分词到此为止（后面只剩榜单组装与落盘）。切词缓存装的是全量原文，
    #: 一份 8 万条导出约 400 万字符，早一步还掉，别拖到函数返回才由 GC 收。
    #: 缓存里仍留着 segmenter 引用（下次重跑还能用），但里面那份切词缓存先还掉。
    segmenter.clear_cache()

    # ---- 9a. 兜底三榜（手滑 / 文件 / 图片）
    #: 前移到分析项之前：emote 与 media 的十几项要读 `extras.resource_stats` 与
    #: `extras.biggest_file`，而分析项只算一次、算完不再回填。
    #: 传 scoped（时间窗过滤后、但**尚未**按过滤规则裁过的全量）：撤回提示本身就是
    #: system 消息，apply_filters 默认会把它丢掉，所以不能传 kept；但也不能传
    #: export.messages，那会让 start_ms/end_ms 在「手滑榜」上失效（BUGS-FOUND recall 条）。
    extras_recall = compute_recall_board(scoped, identity, top_n=wide_top_n, exclude_keys=hidden_keys)
    storage_board, image_board, biggest_rows, resource_stats = compute_resource_boards(
        kept, identity, top_n=wide_top_n, exclude_keys=hidden_keys
    )

    extras_leaderboards = {
        "recall": extras_recall,
        "storage": storage_board,
        "image_count": image_board,
        "interact_sent": interact.sent,
        "interact_recv": interact.received,
    }
    if repeats is not None:
        extras_leaderboards.update(
            build_repeat_boards(
                repeats, identity, top_n=wide_top_n, exclude_keys=hidden_keys
            )
        )

    extras = ExtraBoards(
        leaderboards=extras_leaderboards,
        biggest_file=biggest_rows,
        resource_stats=resource_stats,
    )

    # ---- 9b. 分析项（133 条，进报告的新顶层键 blocks）
    #: 它只依赖 l1 的 kept / identity 与 words 段的 texts / tokens / 词频，所以放在
    #: 这里：分词缓存已经还掉（分析项不碰 segmenter），榜单与梗也都算完了（少数项
    #: 要读 repeats，见 base.repeat_events）。
    #: 只算一次，正式报告与候选包共用同一份 —— 两份 build_report 各算一遍会白烧 6 秒。
    mark = time.perf_counter()
    blocks_payload: Optional[Dict[str, object]] = None
    insight_reused = 0
    #: 项级复用：把「这一轮有哪些数据源是新算的」算出来。声明过 sources 的项
    #: 若与 changed 没有交集，就直接搬上一轮那一块，连函数都不调 —— 改一个表情
    #: 参数不该让 189 项全跑一遍。
    #: 注意这里**不能**只看「insights 层在不在 reused 里」：改一个梗参数时 insights
    #: 自己没被点名重跑，但它读的 memes 变了，整层搬旧块会端出一份过期的梗榜
    #: （tests/test_reanalyze.py 的 meme 用例钉的就是这条）。
    insight_changed = _insights_changed(
        cache, reused, emoji_payload=emoji_payload, memes=memes,
        short_memes=short_memes, numerics=numerics, chains=chains,
        repeats=repeats, word_pairs=pair_rows, extras=extras,
    )
    if (
        "insights" in reused
        and cache is not None
        and cache.insights_done
        and not insight_changed
    ):
        #: 一条数据源都没变（连 l1 都没重跑）才整层搬走：此时项级复用本来也会
        #: 全命，但那样还得白付 ctx 构造的 0.47 秒。
        blocks_payload = cache.blocks
    else:
        tick("insights", 0.1, "正在计算分析项…")
        #: 起止与 meta.time_range 同源：取 export.messages 的首末，不是 kept 的首末。
        export_messages = export.messages
        insight_start = min((m.timestamp_ms for m in export_messages), default=0)
        insight_end = max((m.timestamp_ms for m in export_messages), default=0)
        insight_result = build_insights_report(
            kept,
            identity,
            texts=texts,
            tokens=tokens,
            word_freq=mining.word_freq,
            emoji=emoji_payload,
            chains=chains,
            repeats=repeats,
            all_messages=export_messages,
            known_words=segmenter.known_words,
            start_ms=insight_start,
            end_ms=insight_end,
            bot_keys=[bot.key for bot in filter_stats.bots],
            bot_senders=list(filter_stats.bots),
            #: 群级元信息（群名/群号/导出时间）与剔除明细要读这两份。
            export=export,
            filter_stats=filter_stats,
            #: 梗三源 + 拼词建议：流水线已经算过，这里只读不重算。
            memes=memes,
            short_memes=short_memes,
            numerics=numerics,
            word_pairs=pair_rows,
            extras=extras,
            boards=boards,
            #: changed=None 会退化成全量跑（第一次分析、没有上一轮缓存时就是这条路径）；
            #: 有上一轮 blocks 才做项级复用。
            changed=insight_changed if cache is not None and cache.insights_done else None,
            #: 传的是 items（id -> 块）那一层，不是 as_report() 的整份结构 ——
            #: 后者外面还套着 version / order / errors，拿它当 reuse 会一条都命不中。
            reuse=_reusable_blocks(cache),
        )
        blocks_payload = insight_result.as_report()
        insight_reused = insight_result.reused
        if cache is not None:
            cache.blocks = blocks_payload
            cache.insights_done = True
            cache.insights_changed = insight_changed
        #: 只有真有复用条数时才提「复用」——全量跑（第一次分析）不该出现这两个字。
        tick(
            "insights",
            1.0,
            "分析项 %d 条" % len(insight_result.blocks)
            if not insight_result.reused
            else "分析项 %d 条（复用 %d 条）"
            % (len(insight_result.blocks), insight_result.reused),
        )
    timings.insights = time.perf_counter() - mark

    # ---- 10. 头像
    tick("avatars", 0.2)
    mark = time.perf_counter()
    avatar_data: Dict[str, str] = {}
    avatar_bytes = 0
    avatar_source = 0
    avatar_zip: Optional[Path] = None
    #: 候选包的头像：uin -> 文件名，文件名 -> webp 字节。名字用 a0001.webp 这种序号
    #: 而不是 uin，隐私模式下从文件名也反推不出是谁；用序号则是为了让两次分析
    #: 出来的目录结构稳定可比。
    avatar_files: Dict[str, str] = {}
    avatar_payloads: Dict[str, bytes] = {}
    #: 走接口时「候选包头像」不落文件：候选包只记 uin，前端拿 /api/avatar/<rid>/<uin>
    #: 现取（后端同源代理腾讯，见 api/reports.py 的 get_avatar）。这样分析期一个字节都不下载，
    #: 报告体积也从「头像占 9.6%」变成 0。
    avatar_source_mode = (opt.avatar_source or "auto").strip().lower()
    if avatar_source_mode not in ("auto", "zip", "api", "none"):
        avatar_source_mode = "auto"
    if avatar_source_mode == "none":
        opt_with_avatars = False
    else:
        opt_with_avatars = opt.with_avatars
    if "avatars" in reused and cache is not None and cache.avatar_done:
        avatar_data = cache.avatar_data
        avatar_bytes = cache.avatar_bytes
        avatar_source = cache.avatar_source
        avatar_files = cache.avatar_files
        avatar_payloads = cache.avatar_payloads
    elif opt_with_avatars:
        avatar_zip = Path(opt.avatars_path) if opt.avatars_path else find_avatar_zip(path)
        use_zip = avatar_source_mode in ("auto", "zip") and bool(avatar_zip and avatar_zip.exists())
        if avatar_source_mode == "api":
            use_zip = False
        if use_zip:
            wanted = [s.uin for s in identity.senders.values() if s.uin]
            bundle = load_avatars(str(avatar_zip), wanted)
            avatar_data = bundle.as_data_uris()
            avatar_bytes = bundle.total_bytes
            avatar_source = bundle.source_bytes
            if opt.with_candidates and bundle.assets:
                for index, uin in enumerate(sorted(bundle.assets), start=1):
                    asset = bundle.assets[uin]
                    if not asset.payload:
                        continue
                    name = "a%04d.webp" % index
                    avatar_files[uin] = name
                    avatar_payloads[name] = asset.payload
            tick("avatars", 1.0, "头像 %d 张" % bundle.matched_uins)
        elif avatar_source_mode in ("auto", "api"):
            #: 接口档：只收集 uin，不下载、不落文件。报告里的 avatars 记成 uin -> uin，
            #: 前端/模板看到裸数字就拼 /api/avatar/<rid>/<uin>；取不到自然退回首字占位。
            avatar_data = {s.uin: s.uin for s in identity.senders.values() if s.uin}
            avatar_bytes = 0
            avatar_source = 0
            tick("avatars", 1.0, "头像 %d 人走接口" % len(avatar_data))
    if cache is not None:
        cache.avatar_data = avatar_data
        cache.avatar_bytes = avatar_bytes
        cache.avatar_source = avatar_source
        cache.avatar_files = avatar_files
        cache.avatar_payloads = avatar_payloads
        cache.avatar_done = True
    timings.avatars = time.perf_counter() - mark
    if not avatar_data:
        tick("avatars", 1.0, "没有头像包")

    # ---- 11. 兜底三榜（手滑 / 文件 / 图片）
    tick("render", 0.2)
    #: 已前移到 9b 之前（见上），这里只留占位说明，不再重复构造。

    # ---- 12. 组装
    warnings: List[str] = []
    #: 只有「本来想要头像、结果一个都没弄到」才值得提醒。接口档 avatar_data 是 uin 列表，
    #: 不会为空；zip 档找不到包、或 none 档用户主动关掉，都不该再报「没找到头像包」。
    if opt_with_avatars and not avatar_data:
        warnings.append("没有找到头像包：报告里不会显示头像（可在设置里切到接口头像，或上传时手动选一个 zip）")
    if filter_stats.dropped_bot and bots:
        warnings.append(
            "已剔除 %d 个机器人共 %d 条消息：%s"
            % (
                len(bots),
                filter_stats.dropped_bot,
                "、".join("%s(%d)" % (b.display_name, b.message_count) for b in bots),
            )
        )
    if collapsed:
        warnings.append("「剔除复读内容」折叠了 %d 条接龙重复消息" % collapsed)

    report = build_report(
        export,
        identity,
        boards,
        word_entries,
        filter_stats,
        timings,
        avatars=avatar_data,
        avatar_bytes=avatar_bytes,
        avatar_source_bytes=avatar_source,
        bot_keys=[bot.key for bot in bots],
        top_n=opt.top_n,
        memes=memes,
        short_memes=short_memes,
        numerics=numerics,
        chains=chains,
        repeats=repeats.events if repeats is not None else None,
        extras=extras,
        months=months,
        weekdays=weekdays,
        dedup_words=dedup_entries,
        title=opt.title,
        warnings=warnings,
        emoji=emoji_payload,
        blocks=blocks_payload,
    )

    # ---- 13. 隐私裁剪
    tick("privacy", 0.3)
    policy = PrivacyPolicy.from_mode(opt.privacy_mode)
    report, privacy_stats = apply_privacy(report, policy, avatar_by_uin=avatar_data)
    report["meta"]["privacy"] = privacy_stats.as_dict()
    report["report_id"] = rid

    #: 取舍偏好要**在隐私裁剪之后**才套：plan 是照着候选包勾出来的，而候选包
    #: 已经过同一条 apply_privacy —— 匿名档里行主键是「群友 07」这种假名，
    #: 裁之前套上去会一个都命中不了（榜级开关照旧生效，行级/值级会静默失效）。
    #: 无条件套一遍（plan 可能是 None）：项级默认值属于规格 —— struct / cross /
    #: qa 三组「试验档」默认关，没给 plan 也不等于 133 项全上。
    report = apply_plan(report, plan)

    # ---- 13.5 候选包（宽口径的第二份 report，头像换成文件名）
    #: 取舍界面要的是「还没剪的素材」：榜单 200 行、热词 freq>=5 全量、接龙与复读
    #: 不截断。它跟 report 同形（前端复用同一套类型），只是 top_n 更大、头像换成
    #: 文件名 —— 头像字节单独给，落盘时写成 avatars/*.webp，导出时再内联回去。
    #: 走同一条 apply_privacy，所以隐私口径与正式报告绝不会漂移。
    candidates_payload: Optional[Dict[str, object]] = None
    if opt.with_candidates:
        tick("privacy", 0.6, "整理候选包…")
        #: replace(timings) 是刻意的：build_report 会把 timings.render 当成自己的
        #: 计时器重写一遍，传同一个对象进去会把正式报告的耗时改坏。
        candidate_report = build_report(
            export,
            identity,
            boards,
            candidate_words,
            filter_stats,
            replace(timings),
            avatars=dict(avatar_files),
            avatar_bytes=avatar_bytes,
            avatar_source_bytes=avatar_source,
            bot_keys=[bot.key for bot in bots],
            top_n=opt.candidate_top_n,
            memes=memes,
            short_memes=short_memes,
            numerics=numerics,
            chains=chains,
            repeats=repeats.events if repeats is not None else None,
            extras=extras,
            months=months,
            weekdays=weekdays,
            dedup_words=dedup_entries,
            title=opt.title,
            warnings=warnings,
            emoji=emoji_payload,
            blocks=blocks_payload,
        )
        candidate_report, _ = apply_privacy(candidate_report, policy, avatar_by_uin=avatar_files)
        #: 热词的例句截到 30 字。候选包是给取舍界面看的，例句只是「这词什么意思」的
        #: 速览，30 字足够认出语境；正式报告里仍是完整 80 字。
        for row in candidate_report.get("topWords") or []:
            sample = row.get("sample")
            if isinstance(sample, str) and len(sample) > 30:
                row["sample"] = sample[:30]
        candidate_report["report_id"] = rid
        candidate_report["meta"]["candidate"] = True
        candidate_report["meta"]["candidateTopN"] = opt.candidate_top_n
        candidates_payload = candidate_report
    tick("privacy", 1.0)

    # ---- 14. 落盘
    tick("save", 0.2)
    mark = time.perf_counter()
    timings.render = max(timings.render, 0.0)
    report["meta"]["timings"] = timings.as_dict()
    payload = json.dumps(report, ensure_ascii=False, separators=(",", ":"))
    json_path = Path(output_path) if output_path else Path(os.devnull)
    size = len(payload.encode("utf-8"))
    if output_path:
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(payload, encoding="utf-8")
    tick("save", 1.0, "报告已生成")
    timings.render += time.perf_counter() - mark

    return AnalysisResult(
        report=report,
        report_id=rid,
        json_path=json_path,
        json_bytes=size,
        seconds=time.perf_counter() - wall,
        timings=timings.as_dict(),
        word_pairs=pair_rows,
        short_memes=short_memes,
        numerics=numerics,
        meme_stage1=stage1,
        candidates=candidates_payload,
        candidate_avatars=avatar_payloads,
        layers=layers,
        emoji=emoji_payload,
        insight_reused=insight_reused,
    )
