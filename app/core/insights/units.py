# -*- coding: utf-8 -*-
"""18 个设计单元（原语 × 展示形态）与 133 个分析项的归属。

原语只是「数据形状」，不是「画法」：同一个 `rank` 至少有 6 种画法，所以模板
兼容的最小单位是 **设计单元** = 原语 × 展示形态。这张表是
`docs/TEMPLATE-STANDARD.md` §9.5.3 的机器可读副本，**只存声明、不存算法**。

三条用途：

* `blocks.py` 把 `designUnit` 放进 `GET /api/blocks`，取舍页按它判断「当前模板吃不吃」；
* 模板 manifest 的 `featured` / `accepts` 用的就是这里的 id；
* 用户勾了一项、模板没单独设计它时，走 `primitives.js` 的同名默认设计。

规则（§9.5.4）：`featured ⊆ accepts`；不在 `accepts` 的单元在取舍页置灰；
每个分析项必须写 `design_unit`，不能只写 `prim` —— 只写 `prim` 时 `rank` 的
六种形态无法区分，模板也就无法表达「我接受人物榜、不接受比值榜」。
"""

from typing import Dict, Sequence, Tuple

#: (id, prim, 名字, 展示形态, 一句话)
DESIGN_UNITS: Tuple[Tuple[str, str, str, str, str], ...] = (
    ("rank.person", "rank", "人物正榜", "竖排名次条，前 3 放大、4–10 紧凑、11 后折叠", "人越多越好，榜首是「最」"),
    ("rank.negative", "rank", "人物负榜", "同上，但语义是「比谁最差」", "榜首是「最差」，报告里要写清是反向榜"),
    ("rank.text", "rank", "文本榜", "大字报式，按出现次数放大排布", "比「说了什么」不比人"),
    ("rank.event", "rank", "事件榜", "紧凑列表，不放大字", "比「发生了哪一次」"),
    ("rank.ratio", "rank", "比值榜", "必须带单位与量纲的数值榜", "数值不是计数，离开单位就读不懂"),
    ("rank.group", "rank", "分组榜", "先分类再榜（如五类作息）", "行上带 label，同组内再排序"),
    ("rank.record", "rank", "榜单+纪录", "榜单 + 一条冠军详情", "只有 1 项（榜单稳定度）"),
    ("record", "record", "纪录", "时间戳卡片：大字 + 原文 + 一句文案", "单点极值，天然带「那一刻」"),
    ("person", "person", "人物画像", "人物卡：头像 + 标签 + 多维字段", "一人一版，个人页的底座"),
    ("stat", "stat", "单值指标", "巨型数字 + 单位 + 一句解读", "一个数字撑一屏"),
    ("pairs", "pairs", "配对", "左右双卡 + 中间连线（不对称用箭头）", "关系类内容"),
    ("dist", "dist", "分布", "横向条形，定类/长尾/交叉三种子型", "形状本身是内容"),
    ("graph", "graph", "关系图", "力导向（默认设计降级为邻接矩阵）", "节点 + 边 + 社区"),
    ("series", "series", "时间序列", "折线 + 峰值标注（0 值断开）", "按时间铺开"),
    ("cloud", "cloud", "词云", "定宽标签墙", "词频"),
    ("calendar", "calendar", "日历", "月历格子 / 丝带", "按月份铺开"),
    ("compare", "compare", "两两对比", "左右两栏 + 差值", "两个数谁大谁小"),
    ("meta", "meta", "数据质量", "小字表格，只在自检页", "导出数据的体检报告"),
)

#: 18 个设计单元 id（顺序即 §9.5.3 的表序）
UNIT_IDS: Tuple[str, ...] = tuple(row[0] for row in DESIGN_UNITS)

#: id -> (prim, 名字, 展示形态, 一句话)
UNIT_BY_ID: Dict[str, Tuple[str, str, str, str]] = {
    row[0]: (row[1], row[2], row[3], row[4]) for row in DESIGN_UNITS
}

#: 133 个分析项 -> 设计单元。表是手写的（不是从 prim 推出来的），因为 `rank` 的
#: 六种形态只能靠语义判：`msg.deadAir` 与 `msg.longPost` 都是 rank，但一个是负榜、
#: 一个是正榜，机器推不出来。
ITEM_UNIT: Dict[str, str] = {
    "time.rhythm": "rank.group",
    "time.night": "rank.ratio",
    "time.weekend": "rank.ratio",
    "time.golden": "record",
    "msg.latency": "rank.ratio",
    "msg.deadAir": "rank.negative",
    "msg.flood": "rank.person",
    "msg.longPost": "rank.person",
    "msg.short": "rank.ratio",
    "msg.punct": "rank.ratio",
    "msg.typing": "rank.ratio",
    "social.pagerank": "rank.person",
    "social.focus": "rank.ratio",
    "social.cited": "rank.ratio",
    "word.density": "rank.ratio",
    "word.repeatInMsg": "rank.person",
    "word.punctOnly": "rank.text",
    "media.hotImage": "rank.event",
    "media.space": "rank.person",
    "media.cards": "rank.text",
    "media.links": "rank.text",
    "media.biggest": "record",
    "topic.surge": "record",
    "topic.question": "rank.person",
    "life.silence": "record",
    "rel.ignored": "rank.negative",
    "rel.chain": "rank.person",
    "rel.selfReply": "rank.person",
    "rel.pet": "rank.person",
    "rel.replyTendency": "rank.ratio",
    "rec.longest": "record",
    "rec.busiestMinute": "record",
    "rec.sameSecond": "record",
    "rec.copyPaste": "rank.negative",
    "rec.repetitive": "rank.ratio",
    "rec.topText": "rank.text",
    "rec.emojiBomb": "rank.person",
    "rec.imageBurst": "rank.person",
    "cmp.stability": "rank.record",
    "cmp.oneDayKing": "record",
    "cmp.imageTextRatio": "rank.ratio",
    "cmp.dayNight": "rank.ratio",
    "person.ghost": "rank.negative",
    "play.undercover": "rank.ratio",
    "play.stickerCup": "rank.event",
    "time.lunch": "stat",
    "msg.particle": "cloud",
    "social.triad": "stat",
    "word.cloud": "cloud",
    "word.abbrev": "cloud",
    "media.dedup": "stat",
    "media.shareTitles": "cloud",
    "topic.answerRate": "stat",
    "topic.proper": "cloud",
    "struct.gini": "stat",
    "struct.pareto": "stat",
    "struct.entropy": "stat",
    "struct.hhi": "stat",
    "struct.density": "stat",
    "struct.lengthEntropy": "stat",
    "struct.textEntropy": "stat",
    "cmp.monthlyChampion": "calendar",
    "msg.lengthDist": "rank.ratio",
    "social.balance": "pairs",
    "social.arrow": "pairs",
    "social.repeatFaction": "pairs",
    "word.habit": "person",
    "word.punctPersona": "person",
    "topic.cooccur": "pairs",
    "life.revival": "pairs",
    "rel.closest": "pairs",
    "rel.oneArrow": "pairs",
    "rel.intimate": "pairs",
    "rel.interact": "pairs",
    "rel.hobby": "pairs",
    "rec.floodKing": "rank.negative",
    "rec.sameMillisecond": "rank.person",
    "cmp.monthOverMonth": "pairs",
    "cmp.halfYear": "pairs",
    "cmp.qaRole": "pairs",
    "person.twin": "pairs",
    "person.robotLike": "rank.negative",
    "person.rename": "person",
    "hist.necro": "record",
    "play.mbti": "person",
    "cross.cardCrowd": "pairs",
    "time.allNight": "compare",
    "topic.migration": "compare",
    "life.cohort": "compare",
    "cross.replyBond": "compare",
    "cross.lengthCrowd": "compare",
    "cross.titleBehavior": "compare",
    "cross.botHuman": "compare",
    "cross.deadAirBond": "compare",
    "time.drift": "series",
    "msg.lengthHour": "dist",
    "social.at": "graph",
    "social.reply": "graph",
    "word.emojiPos": "dist",
    "media.spaceTrend": "series",
    "media.fileTypes": "dist",
    "topic.sentiment": "series",
    "topic.linkType": "dist",
    "life.curve": "series",
    "life.activePeople": "series",
    "life.concentration": "series",
    "life.span": "dist",
    "life.halfLife": "dist",
    "life.monthlyPeople": "series",
    "struct.zipf": "dist",
    "struct.repeatPower": "dist",
    "cmp.weekly": "series",
    "hist.types": "series",
    "hist.system": "dist",
    "cross.timeCrowd": "dist",
    "cross.emojiHour": "dist",
    "cross.imageHour": "dist",
    "cross.repeatNet": "graph",
    "cross.typeHour": "dist",
    "social.isolated": "rank.negative",
    "social.bridge": "rank.person",
    "rel.cold": "rank.negative",
    "word.kaomoji": "cloud",
    "social.community": "graph",
    "qa.seqGap": "meta",
    "qa.emptyRef": "meta",
    "qa.cardParse": "meta",
    "qa.missingField": "meta",
    "qa.videoDuration": "meta",
    "qa.systemShare": "meta",
    "person.air": "person",
    "topic.cluster": "graph",
    "life.phase": "series",
}


def unit_of(insight_id: str) -> str:
    """分析项 -> 设计单元。表里没有就抛 ``KeyError``（新增分析项必须同时登记）。"""

    try:
        return ITEM_UNIT[insight_id]
    except KeyError:
        raise KeyError("分析项 %r 没有登记设计单元，去 app/core/insights/units.py 补一行" % insight_id) from None


def units_for_prim(prim: str) -> Tuple[str, ...]:
    """某个原语的全部设计单元（`rank` 有 6 个，其余各 1 个）。"""

    return tuple(row[0] for row in DESIGN_UNITS if row[1] == prim)


def as_dicts() -> Sequence[Dict[str, str]]:
    """给 `GET /api/blocks` 与前端下拉用：`[{id, prim, name, form, why}]`。"""

    return [
        {"id": row[0], "prim": row[1], "name": row[2], "form": row[3], "why": row[4]}
        for row in DESIGN_UNITS
    ]
