# -*- coding: utf-8 -*-
"""参数注册表：把散在 12 个 dataclass 里的调参项收成一张表。

为什么要有这张表（docs/UX-UPGRADE-PLAN.md §1.6）：

1. **界面要能自动生成** —— 前端不写死任何参数名，滑块/开关/数字框/JSON 文本框全按
   注册表渲染。加一个参数只改这一处，不用同时改 Vue 模板和接口文档。
2. **重跑要能算最小集合** —— 用户把「梗最小长度」从 4 拖到 6，只需要重跑 memes2
   那一层（实测 1.5–2.3 秒），不该整份重来（10 秒）。哪层脏由 spec.layer 决定。
3. **校验要有唯一出口** —— 三级入口允许直接贴 JSON，服务端必须按同一条规则校验、
   把认不出的键名原样报出来，而不是 setattr 塞进去等运行到一半才崩。

**默认值一律从 dataclass 现读**（dataclasses.fields），不在这里抄一遍：抄一遍就会漂，
而这份表的全部意义就是「后端定义什么，界面就能调什么」。

两个刻意的设计：

* **每个参数只有一个规范位置**。``memes.min_len`` 与 ``analyze.meme_min_len`` 说的是
  同一件事，规范位置是后者（取舍页第一层滑块的入口），前者登记成 derived 只读，
  想改会得到一句「改 analyze.meme_min_len」而不是两份值互相打架。
* **重跑层是参数的属性，不是界面的属性**。同一个滑块拖到哪一层由这里决定，
  界面只负责把 ``layer`` 翻译成「这次会重跑：L1 → 5（约 10 秒）」。
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, replace
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .chains import ChainOptions, CollapseOptions
from .emoji import EmojiOptions
from .memes import MemeOptions
from .repeat import RepeatOptions
from .segment import SegmentOptions
from .shortmeme import NumericOptions, ShortMemeOptions
from .wordpair import WordPairOptions
from .words import WordMiningOptions
from ..ingest.filters import FilterRules


class ParamError(ValueError):
    """参数校验失败。带键名，接口层直接拼进 400 的报文里。"""

    def __init__(self, message: str, *, key: str = "") -> None:
        super().__init__(message)
        self.key = key


# ------------------------------------------------------------------ 分组

#: 组的顺序 = 界面上「参数」面板的分段顺序。中文名只用于展示。
GROUPS: Tuple[Tuple[str, str], ...] = (
    ("analyze", "分析"),
    ("filters", "过滤"),
    ("segment", "分词"),
    ("words", "新词发现"),
    ("wordpair", "拼词"),
    ("memes", "长梗"),
    ("shortmeme", "短梗"),
    ("numeric", "数字串"),
    ("emoji", "表情"),
    ("chains", "接龙"),
    ("collapse", "折叠复读"),
    ("repeat", "复读"),
)

#: 重跑层的顺序。**顺序即依赖**：靠前的层脏了，后面全部作废。
LAYERS: Tuple[Tuple[str, str], ...] = (
    ("l1", "读取 + 归并 + 过滤 + 分词"),
    ("mining", "新词发现"),
    ("finalize", "热词汇总"),
    ("stats", "常规榜"),
    ("emoji", "表情维度"),
    ("memes1", "梗阶段 1"),
    ("memes2", "梗阶段 2"),
    ("chains", "接龙与复读"),
    ("insights", "分析项"),
    ("wordpairs", "拼词"),
    ("avatars", "头像"),
    ("render", "组装报告"),
)

#: 每层的实测耗时（秒，8.1 万条真实导出）。只用来在按钮上写「约 N 秒」，
#: 真实耗时逐次返回给前端。数值来自 docs/UX-UPGRADE-PLAN.md §1.6 的实测表。
LAYER_COST: Dict[str, float] = {
    "l1": 4.2,
    "mining": 3.9,
    "finalize": 0.3,
    "stats": 0.6,
    "emoji": 0.6,
    "memes1": 1.1,
    "memes2": 2.1,
    "chains": 0.5,
    "insights": 6.0,
    "wordpairs": 1.9,
    "avatars": 0.1,
    "render": 0.3,
}

#: 层的中文短名，进度与错误信息里用。
LAYER_KEYS: Tuple[str, ...] = tuple(key for key, _label in LAYERS)


# ------------------------------------------------------------------ 规格

@dataclass(frozen=True, slots=True)
class ParamSpec:
    """一个可调参数的完整描述。界面上的一行 = 一个 ParamSpec。"""

    key: str            #: "memes.fixedness_min"
    group: str          #: "memes"
    field: str          #: "fixedness_min"
    label: str
    kind: str           #: int / float / bool / str / strings
    default: Any
    minimum: Optional[float] = None
    maximum: Optional[float] = None
    step: Optional[float] = None
    scale: float = 1.0  #: 界面显示值 = 原值 / scale（接龙窗口按小时显示就是 3600）
    unit: str = ""
    level: int = 3
    layer: str = "render"
    hint: str = ""
    derived: bool = False
    derived_from: str = ""   #: derived=True 时，真正的入口是哪个键

    def as_dict(self, value: Any = None) -> Dict[str, Any]:
        data: Dict[str, Any] = {
            "key": self.key,
            "group": self.group,
            "field": self.field,
            "label": self.label,
            "kind": self.kind,
            "level": self.level,
            "layer": self.layer,
            "unit": self.unit,
            "scale": self.scale,
            "hint": self.hint,
            "derived": self.derived,
        }
        if self.derived_from:
            data["derivedFrom"] = self.derived_from
        if self.minimum is not None:
            data["min"] = self.minimum
        if self.maximum is not None:
            data["max"] = self.maximum
        if self.step is not None:
            data["step"] = self.step
        if value is not None or not self.derived:
            data["default"] = _jsonable(self.default)
            data["value"] = _jsonable(self.default if value is None else value)
        return data


#: 一级参数（常显，21 个）。键 -> (标签, 附加约束, 提示)。
_LEVEL1: Tuple[Tuple[str, str, Dict[str, Any], str], ...] = (
    ("analyze.avatar_source", "头像来源", {},
     "auto=有头像包就用、没有就取接口；api=只走接口；zip=只用头像包；none=不取"),
    ("analyze.top_n", "榜单行数", {"minimum": 5, "maximum": 50, "step": 1},
     "每个榜最多显示几行；候选包里永远有 200 行可挑"),
    ("analyze.top_words", "热词条数", {"minimum": 50, "maximum": 1000, "step": 10},
     "只影响最后的截断，实测 0.11 秒"),
    ("analyze.meme_min_len", "梗最小长度", {"minimum": 4, "maximum": 12, "step": 1},
     "4 = 中间档；调小到 3 会增加候选与计算开销"),
    ("analyze.meme_min_count", "梗最少出现次数", {"minimum": 3, "maximum": 20, "step": 1},
     "越低越多，5 是实测的中间档"),
    ("analyze.meme_min_cjk_ratio", "梗中文占比", {"minimum": 0.0, "maximum": 0.6, "step": 0.05},
     "低于这个比例的多半是表情或符号串"),
    ("analyze.numeric_min_bare_ratio", "数字串裸发率", {"minimum": 0.0, "maximum": 0.6, "step": 0.01},
     "0.10 出 6 条，调到 0 就是全部 107 条"),
    ("numeric.min_occ", "数字串最少次数", {"minimum": 3, "maximum": 50, "step": 1},
     "全群里出现几次以上才列出来"),
    ("repeat.min_event_count", "复读最少条数", {"minimum": 2, "maximum": 10, "step": 1},
     "同一句话被重复几次算一次复读事件"),
    ("repeat.window_seconds", "复读窗口", {"minimum": 300, "maximum": 7200, "step": 60,
                                        "scale": 60, "unit": "分钟"},
     "窗口内的重复才归到同一次"),
    ("chains.window_seconds", "接龙窗口", {"minimum": 1800, "maximum": 86400, "step": 600,
                                         "scale": 3600, "unit": "小时"},
     "两个人之间隔多久还算同一个接龙"),
    ("chains.min_count", "接龙最少条数", {"minimum": 3, "maximum": 20, "step": 1}, ""),
    ("chains.min_participants", "接龙最少人数", {"minimum": 2, "maximum": 20, "step": 1}, ""),
    ("emoji.contagion_window_seconds", "传染时间窗", {"minimum": 30, "maximum": 1800, "step": 30,
                                                   "scale": 60, "unit": "分钟"},
     "同一表情上一条是别人发的、间隔不超过它，才算「被传染」"),
    ("emoji.solo_min_count", "独占表情最少次数", {"minimum": 1, "maximum": 30, "step": 1},
     "全群只有一个人用过，且至少这么多次，才算他的独占表情"),
    ("emoji.top_glyphs", "字形榜长", {"minimum": 20, "maximum": 200, "step": 10},
     "overview.all 留多少个字形；候选包与报告用的是同一份"),

    ("analyze.with_short_memes", "短梗通道", {}, "抓「不在词典但用法固定」的 2–4 字词"),
    ("analyze.drop_bots", "自动剔机器人", {}, "判据：名字像机器人 ∧ 有模板证据"),
    ("analyze.drop_forward", "合并转发", {}, "改这个会重跑整条流水线（约 10 秒）"),
    ("analyze.drop_cards", "卡片消息", {}, "分享卡片、小程序卡片"),
    ("analyze.drop_pure_image", "纯图片", {}, "只有图没有字的消息"),
    ("analyze.drop_sticker", "表情包", {}, "商城表情与贴纸"),
)

#: 二级参数（折叠在「更多参数」里，33 个）。
_LEVEL2: Tuple[Tuple[str, str, Dict[str, Any], str], ...] = (
    ("words.pmi_threshold", "新词 PMI 阈值", {"minimum": 0.0, "maximum": 10.0, "step": 0.1},
     "两人成词的最低凝聚度"),
    ("words.entropy_threshold", "新词左右熵阈值", {"minimum": 0.0, "maximum": 4.0, "step": 0.1},
     "左右邻居越杂，越像一个独立词"),
    ("words.new_word_min_freq", "新词最少出现", {"minimum": 2, "maximum": 200, "step": 1}, ""),
    ("words.merge_min_freq", "合并最少出现", {"minimum": 2, "maximum": 500, "step": 1}, ""),
    ("words.merge_min_prob", "合并最小概率", {"minimum": 0.0, "maximum": 1.0, "step": 0.05}, ""),
    ("words.merge_max_len", "合并最大长度", {"minimum": 2, "maximum": 12, "step": 1}, ""),
    ("words.enable_merge", "启用合并", {}, "关掉就只做新词发现，不做合并"),
    ("words.min_word_len", "词最小长度", {"minimum": 1, "maximum": 6, "step": 1}, ""),
    ("words.max_word_len", "词最大长度", {"minimum": 2, "maximum": 20, "step": 1}, ""),
    ("words.single_min_solo_ratio", "单字独立率", {"minimum": 0.0, "maximum": 1.0, "step": 0.01},
     "单字要单独成词，得先证明它不是碎片"),
    ("words.single_min_solo_count", "单字独立次数", {"minimum": 1, "maximum": 50, "step": 1}, ""),
    ("wordpair.min_freq", "拼词最少共现", {"minimum": 2, "maximum": 200, "step": 1}, ""),
    ("wordpair.min_pmi", "拼词最小 PMI", {"minimum": 0.0, "maximum": 12.0, "step": 0.5}, ""),
    ("wordpair.min_entropy", "拼词最小熵", {"minimum": 0.0, "maximum": 4.0, "step": 0.1}, ""),
    ("wordpair.max_token_len", "拼词最大 token 长", {"minimum": 2, "maximum": 12, "step": 1}, ""),
    ("wordpair.score_cutoff", "拼词分数下限", {"minimum": 0.0, "maximum": 20.0, "step": 0.5}, ""),
    ("memes.fixedness_min", "梗固定度下限", {"minimum": 0.0, "maximum": 1.0, "step": 0.01},
     "低于它判成「通用短语」而不是「梗」"),
    ("memes.cohesion_min", "凝聚度下限", {"minimum": 0.0, "maximum": 20.0, "step": 0.5}, ""),
    ("memes.meme_cohesion_min", "判梗凝聚度", {"minimum": 0.0, "maximum": 30.0, "step": 0.5}, ""),
    ("memes.meme_min_senders", "判梗最少人数", {"minimum": 2, "maximum": 30, "step": 1},
     "至少几个人用过才算梗"),
    ("memes.burst_gap_h", "爆发切分间隔", {"minimum": 0.5, "maximum": 72.0, "step": 0.5,
                                       "unit": "小时"}, ""),
    ("memes.persona_penalty", "人设句惩罚", {"minimum": 0.0, "maximum": 1.0, "step": 0.05},
     "「我是 xxx」这类人设句降权多少"),
    ("memes.doc_cap", "文档长度上限", {"minimum": 50, "maximum": 2000, "step": 10},
     "超过这个字数的消息不进梗挖掘"),
    ("memes.max_tokens", "梗最大 token 数", {"minimum": 2, "maximum": 20, "step": 1}, ""),
    ("emoji.contagion_top", "传染链条数", {"minimum": 1, "maximum": 30, "step": 1},
     "最多列几条「谁传给谁」的传染链"),
    ("emoji.person_top", "个人榜取几人", {"minimum": 1, "maximum": 20, "step": 1},
     "个人画像里的 top / 多表情 / 裸发三处都按它取人"),
    ("emoji.flat_top", "浓度榜条数", {"minimum": 1, "maximum": 20, "step": 1},
     "「谁最爱发表情」留几行"),
    ("emoji.multi_top", "多表情串条数", {"minimum": 1, "maximum": 40, "step": 1},
     "同字重复 / 混合两种多表情串各留几条"),
    ("emoji.cat_top", "每类代表个数", {"minimum": 1, "maximum": 20, "step": 1},
     "哭 / 笑 / 怒 … 每一类各留几个代表字形"),
    ("emoji.champion_users", "年度表情带几人", {"minimum": 1, "maximum": 20, "step": 1},
     "年度表情下面列几个用得最多的人"),
    ("emoji.fresh_from_month", "新表情起算月", {"minimum": 1, "maximum": 12, "step": 1},
     "从这个月起才第一次出现的表情算「新表情」，默认 7 = 下半年"),
    ("emoji.night_start_hour", "夜猫起点", {"minimum": 0, "maximum": 23, "step": 1},
     "几点之后算深夜（含本小时）"),
    ("emoji.night_end_hour", "夜猫终点", {"minimum": 0, "maximum": 23, "step": 1},
     "几点之前算深夜（不含本小时）"),
)

#: 其余参数的默认重跑层（组级默认，个别字段单独覆盖）。
_GROUP_LAYER: Dict[str, str] = {
    "analyze": "render",
    "filters": "l1",
    "segment": "l1",
    "words": "mining",
    "wordpair": "wordpairs",
    "memes": "memes2",
    "shortmeme": "memes2",
    "numeric": "memes2",
    "emoji": "emoji",
    "chains": "chains",
    "collapse": "finalize",
    "repeat": "chains",
}

#: 字段级覆盖（组默认不够用时）。
_FIELD_LAYER: Dict[str, str] = {
    "analyze.top_words": "finalize",
    "analyze.candidate_top_n": "stats",
    "analyze.with_wordpairs": "wordpairs",
    "analyze.with_memes": "memes2",
    "analyze.with_chains": "chains",
    "analyze.with_repeats": "chains",
    "analyze.with_emoji": "emoji",
    "analyze.with_short_memes": "memes2",
    "analyze.with_numeric": "memes2",
    "analyze.numeric_min_bare_ratio": "memes2",
    "analyze.meme_min_len": "memes2",
    "analyze.meme_min_count": "memes2",
    "analyze.meme_min_cjk_ratio": "memes2",
    "analyze.with_avatars": "avatars",
    "analyze.avatars_path": "avatars",
    "analyze.avatar_source": "avatars",
    "analyze.avatar_api_size": "avatars",
    "analyze.collapse_repeats": "finalize",
    "analyze.use_stopwords": "l1",
    "analyze.extra_words": "l1",
    "analyze.force_stream": "l1",
    "analyze.start_ms": "l1",
    "analyze.end_ms": "l1",
    "analyze.exclude_uins": "l1",
    "analyze.only_uins": "l1",
    "analyze.drop_bots": "l1",
    "analyze.drop_system": "l1",
    "analyze.drop_cards": "l1",
    "analyze.drop_pure_image": "l1",
    "analyze.drop_forward": "l1",
    "analyze.drop_sticker": "l1",
    "memes.pure_text_only": "memes1",
    "words.min_word_len": "finalize",
    "words.max_word_len": "finalize",
    "words.min_freq": "finalize",
    "words.single_min_solo_ratio": "finalize",
    "words.single_min_solo_count": "finalize",
}

#: 只读参数：规范位置在别处，这里只是「完整列出 143 个」的账。
_DERIVED: Dict[str, str] = {
    "filters.drop_bots": "analyze.drop_bots",
    "filters.drop_system": "analyze.drop_system",
    "filters.drop_cards": "analyze.drop_cards",
    "filters.drop_pure_image": "analyze.drop_pure_image",
    "filters.drop_forward": "analyze.drop_forward",
    "filters.drop_sticker": "analyze.drop_sticker",
    "filters.exclude_uins": "analyze.exclude_uins",
    "filters.only_uins": "analyze.only_uins",
    "segment.use_stopwords": "analyze.use_stopwords",
    "segment.extra_words": "analyze.extra_words",
    "words.top_n": "analyze.top_words",
    "memes.min_len": "analyze.meme_min_len",
    "memes.min_count": "analyze.meme_min_count",
    "memes.min_cjk_ratio": "analyze.meme_min_cjk_ratio",
    "memes.top_n": "候选包宽度（内部按 200 建榜）",
    "numeric.min_bare_ratio": "analyze.numeric_min_bare_ratio",
    "chains.top_n": "接龙栏按需截断（内部先算全量）",
    "repeat.top_n": "复读事件按需截断（内部先算全量）",
}

#: 中文标签（一级/二级之外的那些，没写的就显示字段名）。
_LABELS: Dict[str, str] = {
    "analyze.with_candidates": "产出候选包",
    "analyze.with_wordpairs": "拼词建议",
    "analyze.with_memes": "挖长梗",
    "analyze.with_chains": "找接龙",
    "analyze.with_repeats": "复读三榜",
    "analyze.with_emoji": "表情维度",
    "analyze.with_numeric": "数字串清单",
    "analyze.with_avatars": "加载头像",
    "analyze.avatars_path": "头像包路径",
    "analyze.avatar_source": "头像来源",
    "analyze.avatar_api_size": "头像清晰度",
    "analyze.collapse_repeats": "剔除复读内容",
    "analyze.candidate_top_n": "候选包榜长",
    "analyze.force_stream": "强制流式解析",
    "analyze.privacy_mode": "隐私口径",
    "analyze.title": "报告标题",
    "filters.drop_recalled": "剔除撤回提示",
    "filters.drop_empty_text": "剔除空正文",
    "filters.min_text_length": "正文最短字数",
    "filters.bot_min_hits": "机器人的模板条数",
    "filters.bot_min_ratio": "机器人的模板占比",
    "segment.use_hmm": "启用 HMM 新词",
    "segment.max_token_length": "单 token 最大长度",
    "segment.user_dict_paths": "用户词典路径",
    "memes.pure_text_only": "只挖纯文本消息",
    "memes.max_len": "梗最大长度",
    "memes.cohesion_full": "凝聚度满分线",
    "memes.burst_share_max": "爆发占比上限",
    "memes.burst_dur_max_h": "爆发持续时间上限",
    "memes.burst_nb_max": "爆发次数上限",
    "memes.meme_burst_share_max": "判梗爆发占比上限",
    "memes.meme_burst_nb_max": "判梗爆发次数上限",
    "memes.persona_min_clusters": "人设句聚类下限",
    "memes.persona_min_senders": "人设句人数下限",
    "memes.persona_min_len": "人设句最短长度",
    "memes.copy_len": "复制粘贴判定长度",
    "memes.copy_overlap": "复制粘贴重合字数",
    "memes.slots_top": "槽位展示个数",
    "shortmeme.min_freq": "短梗最少次数",
    "shortmeme.min_occ": "短梗最少出现",
    "shortmeme.min_senders": "短梗最少人数",
    "shortmeme.min_frame_share": "主框架占比下限",
    "shortmeme.max_link_ratio": "带链接占比上限",
    "shortmeme.max_span_tokens": "短梗最大 token 数",
    "shortmeme.top_n": "短梗候选上限",
    "numeric.top_n": "数字串候选上限",
    "collapse.window_seconds": "折叠窗口",
    "collapse.max_skipped": "折叠允许跳过的条数",
    "collapse.min_count": "折叠最少条数",
    "collapse.min_chars": "折叠最短字数",
    "collapse.max_chars": "折叠最长字数",
    "chains.max_skipped": "接龙允许跳过的条数",
    "chains.min_chars": "接龙最短字数",
    "chains.max_chars": "接龙最长字数",
    "repeat.max_skipped": "复读允许跳过的条数",
    "repeat.min_chars": "复读最短字数",
    "repeat.max_chars": "复读最长字数",
    "wordpair.n_examples": "拼词例句数",
    "wordpair.example_pool": "拼词例句池",
    "wordpair.top_n": "拼词建议上限",
    "words.max_ngram": "最大 n-gram",
    "words.min_freq": "词最少出现",
    "analyze.use_stopwords": "停用词",
    "analyze.drop_system": "系统消息",
    "analyze.exclude_uins": "排除的人",
    "analyze.only_uins": "只算这些人",
    "analyze.start_ms": "起始时间",
    "analyze.end_ms": "结束时间",
    "analyze.extra_words": "自定义词",
    "filters.drop_bots": "剔除机器人",
    "filters.drop_system": "剔除系统消息",
    "filters.drop_cards": "剔除卡片消息",
    "filters.drop_pure_image": "剔除纯图片",
    "filters.drop_forward": "剔除合并转发",
    "filters.drop_sticker": "剔除表情包",
    "filters.exclude_uins": "排除的人",
    "filters.only_uins": "只算这些人",
    "segment.use_stopwords": "停用词",
    "segment.extra_words": "自定义词",
    "words.top_n": "热词条数",
    "memes.min_count": "梗最少出现次数",
    "memes.min_len": "梗最小长度",
    "memes.min_cjk_ratio": "梗中文占比",
    "memes.top_n": "长梗候选上限",
    "numeric.min_bare_ratio": "数字串裸发率",
    "chains.top_n": "接龙栏上限",
    "repeat.top_n": "复读事件上限",
    "emoji.bare_top": "裸发表情榜长",
    "emoji.solo_top": "独占表情榜长",
    "emoji.fresh_top": "新表情榜长",
    "emoji.persona_top": "人格标签给几人",
}

#: 每组的一行说明。
_GROUP_HINTS: Dict[str, str] = {
    "analyze": "顶层开关。过滤类参数改的是「哪些消息算数」，下游全部作废。",
    "filters": "过滤规则的细节。",
    "segment": "分词器配置。改了要重新切 7.4 万条。",
    "words": "新词发现：PMI 与左右熵决定「两个字总挨着」算不算一个词。",
    "wordpair": "拼词建议：两个 token 老挨在一起，提示你合并成一个词。",
    "memes": "长梗：先按 min_len/min_count 取文档集，再逐条算固定度与凝聚度。",
    "shortmeme": "短梗：复用热词的全量词表，只产候选、不判定。",
    "numeric": "数字串：666 / 325 这类，纯数字过不了梗的字符闸门。",
    "chains": "接龙与复读：同一句话被多人在窗口内重复。",
    "collapse": "折叠复读：把接龙里的重复消息折掉，另算一套热词。",
    "repeat": "复读三榜：事件 / 复读者 / 首发者。",
    "emoji": "表情维度：字形 / 时段 / 情绪分类 / 传染链 / 年度表情 / 个人画像。",
}

#: 每个参数自己的说明。原来所有字段共用一句组级说明（「过滤规则的细节。」），
#: 界面上 143 行有 102 行的提示是同一句话 —— 等于没有提示。这里逐条写。
_FIELD_HINTS: Dict[str, str] = {
    "words.top_n": "只读：等于 analyze.top_words",
    "analyze.avatar_source": "auto=有头像包就用、没有就取接口；api=只走接口；zip=只用头像包；none=不取",
    "analyze.avatar_api_size": "接口档的清晰度，只认 100 / 140 / 640（140 实测均 6.8 KB）",
    "memes.min_len": "只读：等于 analyze.meme_min_len",
    "memes.min_count": "只读：等于 analyze.meme_min_count",
    "memes.min_cjk_ratio": "只读：等于 analyze.meme_min_cjk_ratio",
    "memes.top_n": "只读：候选池比展示条数宽，内部按 200 建榜",
    "numeric.min_bare_ratio": "只读：等于 analyze.numeric_min_bare_ratio",
    "chains.top_n": "只读：接龙先算全量再截断，不按条数省时间",
    "repeat.top_n": "只读：复读事件先算全量再截断，不按条数省时间",
    "filters.drop_bots": "只读：等于 analyze.drop_bots",
    "filters.drop_system": "只读：等于 analyze.drop_system",
    "filters.drop_cards": "只读：等于 analyze.drop_cards",
    "filters.drop_pure_image": "只读：等于 analyze.drop_pure_image",
    "filters.drop_forward": "只读：等于 analyze.drop_forward",
    "filters.drop_sticker": "只读：等于 analyze.drop_sticker",
    "filters.exclude_uins": "只读：等于 analyze.exclude_uins",
    "filters.only_uins": "只读：等于 analyze.only_uins",
    "segment.use_stopwords": "只读：等于 analyze.use_stopwords",
    "segment.extra_words": "只读：等于 analyze.extra_words",
    "analyze.use_stopwords": "关掉会把「的」「了」这类虚词也当候选词；改了要重切 7.4 万条",
    "analyze.drop_system": "入群提示、撤回提示这类系统消息算不算数",
    "analyze.exclude_uins": "这些 QQ 号的消息一条都不统计（精确匹配 uin）",
    "analyze.only_uins": "只统计这些 QQ 号；留空 = 全群",
    "analyze.start_ms": "只算这个时刻之后的消息（毫秒时间戳）；0 = 不限",
    "analyze.end_ms": "只算这个时刻之前的消息（毫秒时间戳）；0 = 不限",
    "analyze.candidate_top_n": "候选包里每个榜留几行给取舍页挑；正式报告的行数另由「榜单行数」决定",
    "analyze.with_candidates": "关掉就不写 data/candidates/，取舍页与「重新分析」都用不了了",
    "analyze.with_wordpairs": "跑「两个字总挨在一起」的拼词建议，约 1.9 秒",
    "analyze.with_memes": "挖长梗：4 字以上、多次出现、用法固定",
    "analyze.with_chains": "找接龙：同一句话被几个人在窗口内轮着发",
    "analyze.with_numeric": "单独列 666 / 325 这类纯数字串 —— 梗的字符闸门会挡掉它们",
    "analyze.with_repeats": "复读三榜：事件 / 复读者 / 首发者",
    "analyze.with_emoji": "统计表情：字形榜 / 时段热力 / 九类情绪 / 传染链 / 年度表情；关掉顶层就没有 emoji 键",
    "analyze.with_avatars": "从头像 zip 抽 96px 的 webp；关掉之后榜上只有首字占位",
    "analyze.avatars_path": "本机路径，不进参数快照（换台机器就失效）",
    "analyze.collapse_repeats": "把接龙里的重复消息从热词统计里折掉，另出一份「不含复读」的热词",
    "analyze.privacy_mode": "private 什么都不隐藏 / share 藏 uin 与链接 / public 连时间也打粗",
    "analyze.title": "报告顶部的大标题；留空 = 群名 + 年度报告",
    "analyze.force_stream": "导出很大时强制流式解析，平时不用动",
    "analyze.extra_words": "想让分词器额外认识的自造词，一行一个",
    "filters.drop_recalled": "撤回提示这条灰字消息算不算一条消息",
    "filters.drop_empty_text": "正文为空的纯图片 / 纯表情消息算不算数",
    "filters.min_text_length": "正文短于这个字数的消息不进分词与热词",
    "filters.bot_min_hits": "名字像机器人时，要有几条模板消息才真的判成机器人",
    "filters.bot_min_ratio": "名字像机器人时，模板消息占比到多少才判成机器人",
    "segment.user_dict_paths": "额外的词典文件（一行一个词）；一般不用动",
    "segment.use_hmm": "HMM 负责把没见过的连续字猜成一个词；关掉更保守",
    "segment.max_token_length": "单个词最多几十个字，超了就在这个长度剪断",
    "words.new_word_min_freq": "新词发现阶段，一个候选至少要出现几次",
    "words.merge_min_freq": "两个词合并成一个，合并体至少出现几次",
    "words.merge_min_prob": "合并体里「总是连在一起」的比例下限",
    "words.merge_max_len": "合并之后最长几个字",
    "words.max_ngram": "最长按几个 token 拼候选",
    "words.min_word_len": "最终热词表里词的最短长度",
    "words.max_word_len": "最终热词表里词的最长长度",
    "words.min_freq": "最终热词表的最低出现次数",
    "words.single_min_solo_count": "单字要单独上榜，得单独出现几次以上",
    "wordpair.min_freq": "两个 token 至少一起出现几次",
    "wordpair.min_pmi": "拼起来的凝聚度下限，越高越保守",
    "wordpair.min_entropy": "左右邻居的丰富度下限",
    "wordpair.max_token_len": "参与拼词的 token 最长几个字",
    "wordpair.n_examples": "每对拼词给几个例句",
    "wordpair.example_pool": "从句池里抽多少条来选例句",
    "wordpair.top_n": "拼词建议最多列几条",
    "wordpair.score_cutoff": "综合分低于它的不列出来",
    "memes.max_len": "一条消息最长多少字还能当梗的上下文",
    "memes.max_tokens": "梗最多由几个 token 组成",
    "memes.cohesion_min": "凝聚度低于它的不进候选池",
    "memes.cohesion_full": "凝聚度到这个值就打满分，再高不加分",
    "memes.meme_cohesion_min": "判成「梗」而不是「通用短语」的凝聚度门槛",
    "memes.burst_gap_h": "间隔超过这么久就算另一次爆发",
    "memes.burst_share_max": "单次爆发占全部分布的比例上限，超了当异常",
    "memes.burst_dur_max_h": "一次爆发最多持续几小时",
    "memes.burst_nb_max": "最多允许几次爆发",
    "memes.meme_burst_share_max": "判梗时更严的爆发占比上限",
    "memes.meme_burst_nb_max": "判梗时允许的爆发次数",
    "memes.persona_min_clusters": "「我是 xxx」这类人设句要聚成几簇才算套路",
    "memes.persona_min_senders": "人设句至少几个人用过",
    "memes.persona_min_len": "人设句最短多少字才判",
    "memes.copy_len": "超过这个长度且高度重合，判成复制粘贴",
    "memes.copy_overlap": "相邻两条重合多少字算复制粘贴",
    "memes.pure_text_only": "只要纯文本消息（带图带表情的整条跳过）；改了要重建梗阶段1",
    "memes.slots_top": "每条梗展示左右各几个搭配词",
    "shortmeme.min_freq": "短梗候选的最少出现次数",
    "shortmeme.min_occ": "短梗候选的最少出现条数（与出现次数分开算）",
    "shortmeme.min_senders": "至少几个人用过",
    "shortmeme.min_frame_share": "同一个框架占比要到多少，才说明它不是随口一说",
    "shortmeme.max_link_ratio": "带链接的比例超过它就不算梗（多半是转发文案）",
    "shortmeme.max_span_tokens": "短梗最多由几个 token 组成",
    "shortmeme.top_n": "短梗候选最多列几条",
    "numeric.top_n": "数字串候选最多列几条",
    "chains.max_skipped": "中间允许被几个人打断，还算同一条接龙",
    "chains.min_count": "同一条接龙至少几条消息",
    "chains.min_participants": "同一条接龙至少几个人参与",
    "chains.min_chars": "参与接龙的消息最短几个字",
    "chains.max_chars": "参与接龙的消息最长几个字",
    "collapse.window_seconds": "多久之内的重复算同一次折叠",
    "collapse.max_skipped": "折叠时中间允许被几个人打断",
    "collapse.min_count": "重复几次才折",
    "collapse.min_chars": "被折掉的消息最短几个字",
    "collapse.max_chars": "被折掉的消息最长几个字",
    "repeat.max_skipped": "复读中间允许被几个人打断",
    "repeat.min_chars": "算复读的消息最短几个字",
    "repeat.max_chars": "算复读的消息最长几个字",
    "emoji.top_glyphs": "overview.all 留多少个字形；候选包与正式报告都按它截断",
    "emoji.solo_min_count": "全群只有一个人用过，还要出现这么多次，才算他的「独占表情」",
    "emoji.contagion_window_seconds": "上一条同款表情是别人发的、且间隔在窗口内，就算一次「被传染」",
    "emoji.contagion_top": "传染链先按 (表情, 发起人, 接棒人) 次数排序，再截到这个条数",
    "emoji.person_top": "个人画像的 top 字形、多表情人数、裸发人数三处共用这一个条数",
    "emoji.flat_top": "只在发言量前 30 的人里排，再按「每百条消息里的表情数」截前几名",
    "emoji.fresh_from_month": "该表情全年第一次出现不早于这个月，且出现至少两次，才算「新表情」",
    "emoji.night_start_hour": "深夜档的起点（含）：这个小时及之后发的表情算夜猫",
    "emoji.night_end_hour": "深夜档的终点（不含）：这个小时之前发的表情算夜猫",
    "emoji.champion_users": "年度表情下面「谁用得最多」列几个人；无表情时这一格是空的",
    "emoji.multi_top": "同字重复（😂😂😂）与混合（😭❤️）两种串各自留几条",
    "emoji.cat_top": "哭 / 笑 / 怒 / 惊 / 爱 / 赞 / 食 / 兽 / 物 / 杂 每类留几个代表字形",
    "emoji.bare_top": "整条消息只有一个表情时算「裸发」，这一榜留几个字形",
    "emoji.solo_top": "独占表情榜最多列几条（soloCount 仍是全量计数，不受它影响）",
    "emoji.fresh_top": "「下半年才第一次出现」的新表情榜留几条",
    "emoji.persona_top": "四维人格标签只给表情用得最多的前几个人算，后面的 people[] 不带 persona",
}

#: 值类型推断不出来时的兜底。
_KIND_BY_ANNOTATION: Dict[str, str] = {
    "bool": "bool",
    "int": "int",
    "float": "float",
    "str": "str",
}


# ------------------------------------------------------------------ 构建（惰性）

#: AnalyzeOptions 里的簿记字段，不是「可调参数」，不进注册表。
_SKIP_FIELDS = frozenset({"overrides"})

_CACHE: Dict[str, Any] = {}


def _group_classes() -> Dict[str, Any]:
    """组 -> dataclass。惰性导入，避免 params 与 pipeline 循环 import。"""

    if "classes" not in _CACHE:
        from ..pipeline import AnalyzeOptions

        _CACHE["classes"] = {
            "analyze": AnalyzeOptions,
            "filters": FilterRules,
            "segment": SegmentOptions,
            "words": WordMiningOptions,
            "wordpair": WordPairOptions,
            "memes": MemeOptions,
            "shortmeme": ShortMemeOptions,
            "numeric": NumericOptions,
            "emoji": EmojiOptions,
            "chains": ChainOptions,
            "collapse": CollapseOptions,
            "repeat": RepeatOptions,
        }
    return _CACHE["classes"]


def _kind_of(field: "dataclasses.Field[Any]", default: Any) -> str:
    if isinstance(default, bool):
        return "bool"
    if isinstance(default, int):
        return "int"
    if isinstance(default, float):
        return "float"
    if isinstance(default, str):
        return "str"
    if isinstance(default, (tuple, list, frozenset, set)):
        return "strings"
    annotation = getattr(field.type, "__name__", str(field.type))
    return _KIND_BY_ANNOTATION.get(annotation, "str")


def _default_of(field: "dataclasses.Field[Any]") -> Any:
    if field.default is not dataclasses.MISSING:
        return field.default
    if field.default_factory is not dataclasses.MISSING:  # type: ignore[misc]
        return field.default_factory()  # type: ignore[misc]
    return None


def _build() -> Tuple[Dict[str, ParamSpec], List[str]]:
    classes = _group_classes()
    table: Dict[str, ParamSpec] = {}
    order_list: List[str] = []

    decorations: Dict[str, Tuple[str, Dict[str, Any], str]] = {}
    for key, label, extra, hint in _LEVEL1:
        decorations[key] = (label, dict(extra, level=1), hint)
    for key, label, extra, hint in _LEVEL2:
        decorations[key] = (label, dict(extra, level=2), hint)

    for group, _group_label in GROUPS:
        cls = classes[group]
        for field in dataclasses.fields(cls):
            if field.name in _SKIP_FIELDS:
                continue
            key = "%s.%s" % (group, field.name)
            default = _default_of(field)
            spec_kwargs: Dict[str, Any] = {
                "key": key,
                "group": group,
                "field": field.name,
                "label": _LABELS.get(key, field.name),
                "kind": _kind_of(field, default),
                "default": default,
                "layer": _FIELD_LAYER.get(key, _GROUP_LAYER.get(group, "render")),
                "hint": _FIELD_HINTS.get(key) or _GROUP_HINTS.get(group, ""),
                "level": 3,
            }
            if key in decorations:
                label, extra, hint = decorations[key]
                level = extra.pop("level")
                spec_kwargs.update(extra)
                spec_kwargs["label"] = label
                spec_kwargs["level"] = level
                #: 字段级说明优先（_FIELD_HINTS 是逐字段维护的），装饰项那句只兜空
                if hint and not _FIELD_HINTS.get(key):
                    spec_kwargs["hint"] = hint
            if key in _DERIVED:
                spec_kwargs["derived"] = True
                spec_kwargs["derived_from"] = _DERIVED[key]
                spec_kwargs["level"] = 3
            table[key] = ParamSpec(**spec_kwargs)
            order_list.append(key)
    return table, order_list


def specs() -> Dict[str, ParamSpec]:
    """全部 145 个参数（含 18 个 derived 只读项）。"""

    if "table" not in _CACHE:
        table, order_list = _build()
        _CACHE["table"] = table
        _CACHE["order"] = order_list
    return _CACHE["table"]


def order() -> List[str]:
    specs()
    return list(_CACHE["order"])


def settable() -> List[ParamSpec]:
    return [spec for spec in specs().values() if not spec.derived]


# ------------------------------------------------------------------ 值与校验


def _jsonable(value: Any) -> Any:
    if isinstance(value, (frozenset, set)):
        return sorted(str(v) for v in value)
    if isinstance(value, tuple):
        return list(value)
    return value


def _coerce(spec: ParamSpec, raw: Any) -> Any:
    kind = spec.kind
    if kind == "bool":
        if isinstance(raw, bool):
            return raw
        raise ParamError("「%s」要 true / false，收到 %r" % (spec.key, raw), key=spec.key)
    if kind == "int":
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise ParamError("「%s」要整数，收到 %r" % (spec.key, raw), key=spec.key)
        if isinstance(raw, float) and not raw.is_integer():
            raise ParamError("「%s」要整数，收到 %r" % (spec.key, raw), key=spec.key)
        value: Any = int(raw)
    elif kind == "float":
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise ParamError("「%s」要数字，收到 %r" % (spec.key, raw), key=spec.key)
        value = float(raw)
    elif kind == "str":
        if not isinstance(raw, str):
            raise ParamError("「%s」要字符串，收到 %r" % (spec.key, raw), key=spec.key)
        value = raw
    elif kind == "strings":
        if isinstance(raw, str):
            return (raw,) if raw else ()
        if isinstance(raw, (list, tuple, set, frozenset)):
            if not all(isinstance(item, str) for item in raw):
                raise ParamError("「%s」要是字符串数组" % spec.key, key=spec.key)
            return tuple(raw)
        raise ParamError("「%s」要是字符串数组，收到 %r" % (spec.key, raw), key=spec.key)
    else:  # pragma: no cover - 注册表里没有别的 kind
        raise ParamError("「%s」的类型 %r 不支持" % (spec.key, kind), key=spec.key)

    if spec.minimum is not None and value < spec.minimum:
        raise ParamError(
            "「%s」不能小于 %s（收到 %s）" % (spec.key, spec.minimum, value), key=spec.key
        )
    if spec.maximum is not None and value > spec.maximum:
        raise ParamError(
            "「%s」不能大于 %s（收到 %s）" % (spec.key, spec.maximum, value), key=spec.key
        )
    return value


def validate(values_in: Mapping[str, Any]) -> Dict[str, Any]:
    """校验并归一化一组参数。键必须是注册表里的 key，且不能是 derived。"""

    if not isinstance(values_in, Mapping):
        raise ParamError("参数要一个对象（key -> value）")
    out: Dict[str, Any] = {}
    for key, raw in values_in.items():
        spec = specs().get(str(key))
        if spec is None:
            raise ParamError("没有这个参数：%s" % key, key=str(key))
        if spec.derived:
            raise ParamError(
                "「%s」是只读的，它跟着「%s」走" % (spec.key, spec.derived_from), key=spec.key
            )
        out[spec.key] = _coerce(spec, raw)
    return out


# ------------------------------------------------------------------ 读 / 写 AnalyzeOptions


def overrides_map(options: Any) -> Dict[str, Any]:
    """把 AnalyzeOptions.overrides 还原成 {key: value}。"""

    out: Dict[str, Any] = {}
    for group, field, value in getattr(options, "overrides", ()) or ():
        out["%s.%s" % (group, field)] = _jsonable(value)
    return out


def values(options: Any) -> Dict[str, Any]:
    """这份 options 的全部可调参数（derived 项在能算出来的情况下也填上）。"""

    table = specs()
    out: Dict[str, Any] = {}
    overrides = overrides_map(options)
    for key, spec in table.items():
        if spec.derived:
            continue
        if spec.group == "analyze":
            out[key] = _jsonable(getattr(options, spec.field, spec.default))
        elif key in overrides:
            out[key] = _jsonable(overrides[key])
        else:
            out[key] = _jsonable(spec.default)
    for key, spec in table.items():
        if spec.derived and spec.derived_from in out:
            out[key] = out[spec.derived_from]
    return out


def public_values(options: Any) -> Dict[str, Any]:
    """写进报告 meta 的那一份：只留可调项，去掉本机路径这类会跟着报告外流的内容。"""

    out = dict(values(options))
    for key in ("analyze.avatars_path",):
        out.pop(key, None)
    return out


def apply(options: Any, values_in: Mapping[str, Any]) -> Any:
    """把 {key: value} 套到 options 上，返回新的 AnalyzeOptions。

    analyze.* 直接改字段；其余组收进 overrides 元组——这样 AnalyzeOptions 不用为了
    108 个参数长成 108 个字段，而 dataclass 仍然 frozen / 可哈希 / 可比较。
    """

    checked = validate(values_in)
    analyze_kwargs: Dict[str, Any] = {}
    override_map = overrides_map(options)
    for key, value in checked.items():
        spec = specs()[key]
        if spec.group == "analyze":
            analyze_kwargs[spec.field] = value
        else:
            override_map[key] = _jsonable(value)
    overrides_list: List[Tuple[str, str, Any]] = []
    for key in sorted(override_map):
        spec = specs()[key]
        value = override_map[key]
        #: 存元组不存列表：AnalyzeOptions 是 frozen 的，要能 hash / 能比较，
        #: 列表是可变且不可哈希的，塞进去会让整份 options 变成不可哈希。
        if isinstance(value, list):
            value = tuple(value)
        overrides_list.append((spec.group, spec.field, value))
    analyze_kwargs["overrides"] = tuple(overrides_list)
    return replace(options, **analyze_kwargs)


def apply_snapshot(options: Any, snapshot: Mapping[str, Any]) -> Any:
    """把一份 values() / public_values() 快照套回 options。

    与 apply() 的差别只有一条：**只读项自动跳过，不报错**。快照天然包含那些
    derived 的同义项（filters.drop_bots 跟着 analyze.drop_bots 走），它们本来就是
    「读出来的」而不是「写进去的」—— 拿一份快照去重建 options 时把它们当错误，
    等于要求调用方先把表拆成两半，太容易写漏。
    """

    table = specs()
    usable = {
        str(key): value
        for key, value in snapshot.items()
        if str(key) in table and not table[str(key)].derived
    }
    return apply(options, usable)

def changed_keys(before: Mapping[str, Any], after: Mapping[str, Any]) -> List[str]:
    """两份 values() 之间真正变了的键（顺序按注册表）。

    比较前两边都过一遍 ``_jsonable``：快照从 JSON 读回来时数组是 list，而
    ``validate`` 校验出来的字符串数组是 tuple —— 直接比会把「一个都没改」判成
    「改了 exclude_uins / only_uins / extra_words」，进而把 l1 拖进重跑集合。
    """

    out: List[str] = []
    for key in order():
        if _jsonable(before.get(key)) != _jsonable(after.get(key)):
            out.append(key)
    return out


def layers_for(keys: Iterable[str]) -> List[str]:
    """键 -> 要重跑的层（已展开依赖、按 LAYERS 顺序）。"""

    dirty = set()
    for key in keys:
        spec = specs().get(str(key))
        if spec is not None:
            dirty.add(spec.layer)
    return expand(dirty)


def expand(dirty: Iterable[str]) -> List[str]:
    """把「脏了哪几层」展开成「实际要跑哪几层」，按 LAYERS 顺序。"""

    wanted = set(dirty)
    if "l1" in wanted:
        wanted = set(LAYER_KEYS)
    else:
        if "mining" in wanted:
            wanted.add("finalize")
        if "memes1" in wanted:
            wanted.add("memes2")
    if wanted:
        wanted.add("render")
    return [key for key in LAYER_KEYS if key in wanted]


def estimate_seconds(layers: Sequence[str]) -> float:
    return round(sum(LAYER_COST.get(key, 0.0) for key in layers), 2)


# ------------------------------------------------------------------ 建子 dataclass


def _group_kwargs(options: Any, group: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for key, value in overrides_map(options).items():
        spec = specs()[key]
        if spec.group != group or spec.derived:
            continue
        out[spec.field] = tuple(value) if isinstance(value, list) else value
    return out


def build_segment_options(options: Any) -> SegmentOptions:
    base = SegmentOptions(
        use_stopwords=options.use_stopwords, extra_words=tuple(options.extra_words)
    )
    return replace(base, **_group_kwargs(options, "segment"))


def build_filter_rules(options: Any) -> FilterRules:
    base = FilterRules(
        drop_bots=options.drop_bots,
        drop_system=options.drop_system,
        drop_cards=options.drop_cards,
        drop_pure_image=options.drop_pure_image,
        drop_forward=options.drop_forward,
        drop_sticker=options.drop_sticker,
        exclude_uins=frozenset(options.exclude_uins),
        only_uins=frozenset(options.only_uins),
    )
    return replace(base, **_group_kwargs(options, "filters"))


def build_word_mining_options(options: Any) -> WordMiningOptions:
    base = WordMiningOptions(top_n=options.top_words)
    return replace(base, **_group_kwargs(options, "words"))


def build_meme_options(options: Any, top_n: int) -> MemeOptions:
    base = MemeOptions(
        min_len=options.meme_min_len,
        min_count=options.meme_min_count,
        min_cjk_ratio=options.meme_min_cjk_ratio,
        top_n=max(40, top_n),
    )
    return replace(base, **_group_kwargs(options, "memes"))


def build_chain_options(options: Any) -> ChainOptions:
    base = ChainOptions(top_n=10 ** 9)
    return replace(base, **_group_kwargs(options, "chains"))


def build_collapse_options(options: Any) -> CollapseOptions:
    return replace(CollapseOptions(), **_group_kwargs(options, "collapse"))


def build_repeat_options(options: Any) -> RepeatOptions:
    base = RepeatOptions(top_n=10 ** 9)
    return replace(base, **_group_kwargs(options, "repeat"))


def build_emoji_options(options: Any) -> EmojiOptions:
    return replace(EmojiOptions(), **_group_kwargs(options, "emoji"))


def build_short_meme_options(options: Any) -> ShortMemeOptions:
    return replace(ShortMemeOptions(), **_group_kwargs(options, "shortmeme"))


def build_numeric_options(options: Any) -> NumericOptions:
    base = NumericOptions(min_bare_ratio=options.numeric_min_bare_ratio)
    return replace(base, **_group_kwargs(options, "numeric"))


def build_word_pair_options(options: Any) -> WordPairOptions:
    return replace(WordPairOptions(), **_group_kwargs(options, "wordpair"))


# ------------------------------------------------------------------ 给接口用


def describe(current: Optional[Mapping[str, Any]] = None) -> List[Dict[str, Any]]:
    """注册表的 JSON 形态：按组分组，每组带一行说明。"""

    current = current or {}
    groups: List[Dict[str, Any]] = []
    for group, label in GROUPS:
        rows = [
            spec.as_dict(current.get(spec.key))
            for spec in specs().values()
            if spec.group == group
        ]
        if not rows:
            continue
        groups.append(
            {
                "key": group,
                "label": label,
                "hint": _GROUP_HINTS.get(group, ""),
                "params": rows,
            }
        )
    return groups


def levels() -> Dict[str, int]:
    """各级参数条数（给界面写「还有 N 个藏在更多参数里」）。"""

    counts = {"1": 0, "2": 0, "3": 0}
    for spec in specs().values():
        if spec.derived:
            continue
        counts[str(spec.level)] = counts.get(str(spec.level), 0) + 1
    return counts
