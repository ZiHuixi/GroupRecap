# -*- coding: utf-8 -*-
"""分析项的唯一真源：一张表声明全部条目，其余全部派生。

**加一项分析项 = 在这个文件里加一行 + 写一个 `@register_item` 函数。** 别处不用改：
规格表、域分组、设计单元归属、取舍页、模板兼容判断都从这一张表派生。

**序号不手写。** `order` 由这一行在 `ITEMS` 里的位置决定（第 1 行 = 1），
所以插入一行不需要重新编号任何别的行。手写序号会让「加一行」退化成
「加一行 + 改 N 行的号」，那就又不是一处改动了。

排序口径：`ITEMS` 里先按档位（一档 → 二档 → 三档）、再按域、最后按声明顺序。
档位只在取舍页默认排序里用，不影响产出顺序（产出按 `order`）。

为什么原来不是这样（历史包袱，已拆）：声明曾散在四张手写表里 ——
`meta.py` 的 `ITEM_META`（名称/原语/一句话/档位/序号/成本）与 `DOMAIN_IDS`（域分组）、
`units.py` 的 `ITEM_UNIT`（设计单元归属），外加 `blocks.py` 自己拼的规格行。
同一个 id 要在三处同步写，漏一处就是运行期静默少一项或 KeyError。四张表已合并到这里，
`meta.py` 与 `units.py` 现在只是派生视图（保留旧名字给已有引用点）。

**设计单元仍然手写**（不从 `prim` 推）：`rank` 有 7 种形态，
`msg.deadAir`（负榜）与 `msg.longPost`（正榜）都是 `rank`，机器推不出来。
但它现在是同一行的一个字段，所以「加一项」仍然只改一处。
"""

from dataclasses import dataclass, replace
from typing import Dict, List, Sequence, Tuple

#: 12 原语。顺序只用于文档与校验，不决定产出顺序。
PRIMITIVES: Tuple[str, ...] = (
    "rank",
    "pairs",
    "dist",
    "person",
    "stat",
    "record",
    "series",
    "compare",
    "meta",
    "graph",
    "cloud",
    "calendar",
)

#: 合法的层（与 app/core/params.py 的 LAYERS 对齐）。
LAYERS: Tuple[str, ...] = (
    "l1",
    "mining",
    "finalize",
    "stats",
)

#: 档位（只用于取舍页默认排序）。
TIERS: Tuple[str, ...] = ("一档", "二档", "三档")

#: 名次口径（见 ItemDecl.sort）。
SORTS: Tuple[str, ...] = ("desc", "asc", "absdesc", "none")


@dataclass(frozen=True, slots=True)
class ItemDecl:
    """一个分析项的完整声明。"""

    id: str            # "time.hour"
    name: str          # "24 小时分布"
    prim: str          # 12 原语之一
    desc: str          # 一句话（取舍页与报告卡片都显示）
    domain: str        # "time"
    tier: str          # 一档 / 二档 / 三档
    cost: str          # 实测成本（人读的字符串）
    design_unit: str   # 18 个设计单元之一
    order: int = 0     # 序号，**由位置派生**（见文件尾的 ORDER），不要手写
    scope: str = "group"   # group / person / both —— 有没有「每人一条」的维度
    #: 名次怎么排。desc = 越大越靠前（默认）；asc = 越小越靠前；absdesc = 按绝对值
    #: 降序（偏离群均值两侧都有意义）；none = 值不可比或本身就是标签，不参与排名。
    #: **名次不入库**，读取时按这个字段现算并列竞赛排名（见 render/persons.py）。
    sort: str = "desc"
    attach: bool = False
    layer: str = "stats"
    default_on: bool = True
    #: 这一项读了哪些**可能变**的数据源（ctx 字段名）。重跑时只有「来源被重算过」
    #: 的项才真跑，其余从上一轮的 blocks 原样搬过来 —— 见 base.build_insights 的
    #: changed / reuse 两个参数。空元组 = 只读消息本身，消息没变就不用重算。
    sources: Tuple[str, ...] = ()


def _i(
    item_id: str,
    name: str,
    prim: str,
    desc: str,
    domain: str,
    tier: str,
    cost: str,
    design_unit: str,
    *,
    attach: bool = False,
    layer: str = "stats",
    scope: str = "group",
    sort: str = "desc",
    default_on: bool = True,
    sources: Tuple[str, ...] = (),
) -> ItemDecl:
    """声明一行的简写（省掉重复的关键字）。序号留给文件尾按位置派生。"""

    return ItemDecl(
        id=item_id,
        name=name,
        prim=prim,
        desc=desc,
        domain=domain,
        tier=tier,
        cost=cost,
        design_unit=design_unit,
        scope=scope,
        sort=sort,
        attach=attach,
        layer=layer,
        default_on=default_on,
        sources=sources,
    )


#: **唯一真源。** 顺序 = 档位 → 域 → 声明顺序；`order` 由位置派生。
ITEMS: Tuple[ItemDecl, ...] = (
    _i("group.profile", "群身份", "meta", "群名、群号、群主、成员总数——这份报告讲的是哪个群", "group", "一档", "<1ms", "meta", sources=("export",)),
    _i("group.span", "时间跨度", "meta", "第一条到最后一条隔了多少天、中间断没断", "group", "一档", "<1ms", "meta"),
    _i("group.volume", "体量", "meta", "总条数、总字数、参与人数、日均条数", "group", "一档", "<1ms", "meta"),
    _i("group.filter", "剔除明细", "meta", "剔掉了多少条、为什么剔（机器人/系统/空消息）", "group", "一档", "<1ms", "meta", sources=("filter_stats",)),
    _i("group.identity", "身份合并", "meta", "同一个人换了号或改了名，合并成了几条", "group", "一档", "<1ms", "meta"),
    _i("group.resources", "资源体积", "meta", "图片/视频/文件各占多少 MB", "group", "一档", "<1ms", "meta", sources=("extras", "export")),
    _i("group.notices", "分析提示", "meta", "数据本身有什么毛病（缺字段、解析失败、时长全 0）", "group", "一档", "<1ms", "meta"),
    _i("time.rhythm", "昼夜节律指纹", "rank", "把每个人的作息归成晨型/夜型/双峰/全天/脉冲", "time", "一档", "实测 0.0796s / 223 人", "rank.group", scope="person", sort="none"),
    _i("time.night", "深夜份额", "rank", "0–5 点发言占个人总条数的比例", "time", "一档", "<1ms", "rank.ratio", attach=True, scope="person"),
    _i("time.weekend", "周末偏移", "rank", "同一个人周末和平日的作息差多少", "time", "一档", "<10ms", "rank.ratio", attach=True, scope="person", sort="absdesc"),
    _i("time.golden", "黄金 15 分钟", "record", "全群最密集的 15 分钟是哪一段", "time", "一档", "<10ms", "record", scope="person"),
    _i("time.lunch", "午休塌陷", "stat", "12–13 点是不是真的比前后小时安静", "time", "一档", "<1ms", "stat"),
    _i("time.hour", "24 小时分布", "dist", "一天里哪个小时最吵、哪个最静", "time", "一档", "<1ms", "dist", scope="person"),
    _i("time.weekday", "7 星期分布", "dist", "一周里哪天最吵", "time", "一档", "<1ms", "dist", scope="person"),
    _i("time.month", "12 月分布", "dist", "一年里哪个月最吵", "time", "一档", "<1ms", "dist", scope="person"),
    _i("msg.latency", "个人回复时延", "rank", "别人说话后他多久回（按被回复者聚合）", "msg", "一档", "<10ms", "rank.ratio", attach=True, scope="person", sort="asc"),
    _i("msg.deadAir", "冷场制造者", "rank", "谁说完话之后 30 分钟没人接", "msg", "一档", "<10ms", "rank.negative", attach=True, scope="person"),
    _i("msg.flood", "刷屏段", "rank", "谁连续发 5 条以上、相邻不超 30 秒", "msg", "一档", "<10ms", "rank.person", attach=True, scope="person"),
    _i("msg.longPost", "长文轰炸", "rank", "谁发 200 字以上长文最多", "msg", "一档", "<10ms", "rank.person", attach=True, scope="person"),
    _i("msg.short", "极短回复率", "rank", "1–2 个字的消息占比", "msg", "一档", "<10ms", "rank.ratio", attach=True, scope="person"),
    _i("msg.punct", "标点密度", "rank", "每千字用几个标点，分不用/正常/密集三态", "msg", "一档", "<10ms", "rank.ratio", attach=True, sources=("texts",), scope="person"),
    _i("msg.typing", "打字节奏", "rank", "相邻两条消息的间隔中位数", "msg", "一档", "<10ms", "rank.ratio", attach=True, scope="person", sort="asc"),
    _i("msg.particle", "句尾语气词", "cloud", "谁最爱用「呢吧啊哦嘛」结尾", "msg", "一档", "<10ms", "cloud", sources=("texts",)),
    _i("msg.count", "按消息条数", "rank", "谁发得最多", "msg", "一档", "<1ms", "rank.person", attach=True, scope="person"),
    _i("msg.chars", "按文本字数", "rank", "谁打的总字数最多", "msg", "一档", "<1ms", "rank.person", attach=True, scope="person"),
    _i("msg.avgChars", "按平均每条字数", "rank", "谁一条平均最长", "msg", "一档", "<1ms", "rank.ratio", attach=True, scope="person"),
    _i("msg.recall", "按撤回次数", "rank", "谁最爱撤回", "msg", "一档", "<1ms", "rank.negative", attach=True, scope="person"),
    _i("social.pagerank", "影响力 PageRank", "rank", "谁在这个 @ 网络里最核心", "social", "一档", "实测 0.0080s / 30 轮", "rank.person", scope="person"),
    _i("social.focus", "专注度", "rank", "他 @ 的人里，有没有一个人占了过半", "social", "一档", "<10ms", "rank.ratio", attach=True, scope="person"),
    _i("social.cited", "被引用率", "rank", "他的发言被回复的比例", "social", "一档", "<10ms", "rank.ratio", attach=True, scope="person"),
    _i("social.triad", "三元环", "stat", "三个人互相都说过话的组合有多少", "social", "一档", "<10ms", "stat"),
    _i("social.forward", "按合并转发条数", "rank", "谁转发得最多", "social", "一档", "<1ms", "rank.person", attach=True, scope="person"),
    _i("social.replySent", "按回复条数", "rank", "谁最爱回复别人", "social", "一档", "<1ms", "rank.person", attach=True, scope="person"),
    _i("social.replyRecv", "按被回复次数", "rank", "谁最常被别人回复", "social", "一档", "<1ms", "rank.person", attach=True, scope="person"),
    _i("social.atSent", "按发出 @ 次数", "rank", "谁最爱 @ 人", "social", "一档", "<1ms", "rank.person", attach=True, scope="person"),
    _i("social.atRecv", "按被 @ 次数", "rank", "谁最常被 @", "social", "一档", "<1ms", "rank.person", attach=True, scope="person"),
    _i("social.linkCount", "按带链接消息数", "rank", "谁最爱发链接", "social", "一档", "<1ms", "rank.person", attach=True, scope="person"),
    _i("social.interactSent", "按发出互动次数", "rank", "谁最爱戳别人", "social", "一档", "<1ms", "rank.person", attach=True, scope="person"),
    _i("social.interactRecv", "按被互动次数", "rank", "谁最常被戳", "social", "一档", "<1ms", "rank.person", attach=True, scope="person"),
    _i("rel.ignored", "谁总被无视", "rank", "被 @ 后 30 分钟没说话的比例（实测 22.0%）", "rel", "一档", "<10ms", "rank.negative", attach=True, scope="person"),
    _i("rel.chain", "追着回复", "rank", "一个话题里连续回复同一个人", "rel", "一档", "<10ms", "rank.person", attach=True, scope="person"),
    _i("rel.selfReply", "自回复", "rank", "回复自己消息的人", "rel", "一档", "<10ms", "rank.person", attach=True, scope="person"),
    _i("rel.pet", "群宠/群欺", "rank", "被 @ 和被互动最多/最少的人", "rel", "一档", "<10ms", "rank.person", attach=True, scope="person"),
    _i("rel.replyTendency", "回复倾向", "rank", "他更愿意回熟人还是回所有人", "rel", "一档", "<10ms", "rank.ratio", attach=True, scope="person"),
    _i("word.density", "信息密度", "rank", "每句话有多少实词，去掉虚词后还剩多少", "word", "一档", "分词前置 8.4s", "rank.ratio", attach=True, layer="mining", sources=("texts", "tokens"), scope="person"),
    _i("word.repeatInMsg", "单条内词重复", "rank", "同一条消息里同一个词说了几遍", "word", "一档", "分词前置 8.4s", "rank.person", attach=True, layer="mining", sources=("tokens",), scope="person"),
    _i("word.punctOnly", "纯标点消息", "rank", "只发「？？？」「……」的消息有多少条", "word", "一档", "<10ms", "rank.text", attach=True, layer="mining", sources=("texts",), scope="person"),
    _i("word.cloud", "关键词云", "cloud", "全群最常出现的词", "word", "一档", "分词前置 8.4s", "cloud", layer="mining", sources=("word_freq",)),
    _i("word.abbrev", "缩写与字母词", "cloud", "yyds、awsl、xswl 这类字母词谁用得最多", "word", "一档", "分词前置 8.4s", "cloud", layer="mining", sources=("texts",)),
    _i("topic.surge", "话题突增", "record", "哪个词某天突然被刷起来", "topic", "一档", "实测 0.0636s", "record", layer="mining", sources=("tokens",), scope="person"),
    _i("topic.question", "提问密度", "rank", "谁最爱提问（问号∪疑问词，不只数问号）", "topic", "一档", "<10ms", "rank.person", attach=True, scope="person"),
    _i("topic.answerRate", "问句回答率", "stat", "一个提问多久有人回答、多少没被回答", "topic", "一档", "<10ms", "stat"),
    _i("topic.proper", "高频未登录词", "cloud", "词典里没有但出现很多的词（人名/梗/黑话）", "topic", "一档", "分词前置 8.4s", "cloud", layer="mining", sources=("word_freq",)),
    _i("media.hotImage", "全群最热图片", "rank", "同一张图被反复发了多少次", "media", "一档", "<10ms", "rank.event", attach=True, scope="person"),
    _i("media.space", "空间账单", "rank", "按人/按类型算存储占用", "media", "一档", "实测 <10ms", "rank.person", attach=True, scope="person"),
    _i("media.cards", "卡片来源榜", "rank", "分享卡片来自哪个 App（B站/微博…）", "media", "一档", "<10ms", "rank.text", scope="person"),
    _i("media.links", "链接域名谱", "rank", "链接都指向哪些域名", "media", "一档", "<10ms", "rank.text", scope="person"),
    _i("media.biggest", "最大的图", "record", "单张图体积最大的是哪张、谁发的", "media", "一档", "<10ms", "record", scope="person"),
    _i("media.dedup", "图片去重账本", "stat", "发了多少张图、去重后多少张、重复率", "media", "一档", "<10ms", "stat"),
    _i("media.shareTitles", "分享内容考古", "cloud", "被分享最多的标题是什么", "media", "一档", "<10ms", "cloud"),
    _i("media.imageCount", "按图片张数", "rank", "谁发的图最多", "media", "一档", "<1ms", "rank.person", attach=True, scope="person"),
    _i("media.fileSize", "按单文件体积", "rank", "谁发的文件最大", "media", "一档", "<1ms", "rank.ratio", attach=True, scope="person"),
    _i("emote.overview", "表情四类账本", "stat", "QQ 自带表情 / 商城表情 / 表情包 / Unicode 表情符号，四类各多少条、多少人、多少种", "emote", "一档", "<1ms", "stat", sources=("emoji",)),
    _i("emote.mix", "四类构成比", "dist", "四类各占表情总量的百分之几（实测表情包 56.8%、emoji 36.2%）", "emote", "一档", "<1ms", "dist", sources=("emoji",), scope="person"),
    _i("emote.count", "按表情总数", "rank", "把四类加起来，谁发得最多", "emote", "一档", "<1ms", "rank.person", attach=True, sources=("emoji",), scope="person"),
    #: ---- 表情三域（face = QQ 自带 / market = 表情商城 / pack = 表情包图片）
    _i("face.count", "按自带表情次数", "rank", "谁发的 QQ 小黄脸最多", "face", "一档", "<1ms", "rank.person", scope="person"),
    _i("face.top", "最常用自带表情", "rank", "哪个小黄脸用得最多", "face", "一档", "<10ms", "rank.text", scope="person"),
    _i("market.count", "按商城表情次数", "rank", "谁发的商城表情最多", "market", "一档", "<1ms", "rank.person", scope="person"),
    _i("pack.count", "按表情包发送次数", "rank", "谁发的表情包最多", "pack", "一档", "<1ms", "rank.person", scope="person"),
    _i("pack.inventory", "全群表情包库存", "stat", "一共用过多少张、按 md5 去重后多少张", "pack", "一档", "<10ms", "stat"),
    _i("pack.people", "每人库存", "rank", "谁收藏的表情包最多", "pack", "一档", "<10ms", "rank.person", scope="person"),
    _i("pack.top", "最热表情包", "rank", "单张被发最多的是哪张", "pack", "一档", "<10ms", "rank.text", scope="person"),
    _i("emoji.count", "按 emoji 个数", "rank", "谁打的 Unicode emoji 字符最多", "emoji", "一档", "<1ms", "rank.person", attach=True, sources=("emoji",), scope="person"),
    _i("emoji.top", "最常用 emoji", "rank", "哪个 emoji 用得最多（实测 😭 638 次、62 人用过）", "emoji", "一档", "<10ms", "rank.text", sources=("emoji",), scope="person"),
    _i("meme.hot", "梗榜", "rank", "全群公认的梗，按出现次数排", "meme", "一档", "实测 2.11s（阶段1）＋ 1.0–4.9s（阶段2）", "rank.text", sources=("memes",), scope="person"),
    _i("meme.long", "长梗榜", "rank", "多字短语型的长梗（≥4 字）", "meme", "一档", "实测 2.11s（阶段1）＋ 1.0–4.9s（阶段2）", "rank.text", sources=("memes",), scope="person"),
    _i("meme.repeat", "复读榜", "rank", "被复读最多的那句话", "meme", "一档", "实测 0.219s", "rank.event", sources=("repeats",), scope="person"),
    _i("meme.chain", "接龙榜", "rank", "接龙事件最多的是哪一段", "meme", "一档", "<10ms", "rank.event", sources=("chains",), scope="person"),
    _i("person.ghost", "装死者", "rank", "加群了但几乎不说话的人", "person", "一档", "<10ms", "rank.negative", attach=True, scope="person"),
    _i("person.roster", "成员名册", "person", "每个成员的名字、号、发言量、首次出现", "person", "一档", "<10ms", "person", scope="person"),
    _i("life.silence", "沉默期", "record", "连续多少天没人说话，最长一次多久", "life", "一档", "<10ms", "record", scope="person"),
    _i("rec.longest", "最长一条", "record", "全年最长的一条消息", "rec", "一档", "<1ms", "record", attach=True, scope="person"),
    _i("rec.busiestMinute", "最热闹一分钟", "record", "单分钟消息数最多的是哪一分钟", "rec", "一档", "<10ms", "record", scope="person"),
    _i("rec.sameSecond", "一秒多人", "record", "同一秒里有几个人同时说话", "rec", "一档", "<10ms", "record", scope="person"),
    _i("rec.copyPaste", "复制粘贴怪", "rank", "把同一段话反复发的人", "rec", "一档", "<10ms", "rank.negative", attach=True, scope="person"),
    _i("rec.repetitive", "最重复的人", "rank", "重复内容占比最高的人", "rec", "一档", "<10ms", "rank.ratio", attach=True, scope="person"),
    _i("rec.topText", "最高频文本", "rank", "被发过最多遍的同一段文字", "rec", "一档", "<10ms", "rank.text", scope="person"),
    _i("rec.emojiBomb", "表情轰炸", "rank", "一条消息里表情最多的", "rec", "一档", "<10ms", "rank.person", attach=True, scope="person"),
    _i("rec.imageBurst", "图片连发", "rank", "连续发图最多的人", "rec", "一档", "<10ms", "rank.person", attach=True, scope="person"),
    _i("cmp.stability", "榜单稳定度", "rank", "冠军榜换过几个人", "cmp", "一档", "<10ms", "rank.record", scope="person"),
    _i("cmp.oneDayKing", "一日之王", "record", "某一天发得特别多的人", "cmp", "一档", "<10ms", "record", attach=True, scope="person"),
    _i("cmp.imageTextRatio", "图文比", "rank", "每个人图/文比例", "cmp", "一档", "<1ms", "rank.ratio", attach=True, scope="person"),
    _i("cmp.dayNight", "昼夜比", "rank", "每个人白天/夜里发言比例", "cmp", "一档", "<1ms", "rank.ratio", attach=True, scope="person"),
    _i("cmp.monthlyChampion", "月度冠军", "calendar", "每个月的发言冠军是谁", "cmp", "一档", "<10ms", "calendar", scope="person"),
    _i("play.undercover", "谁是卧底", "rank", "用词最独特的人（卧底式玩法）", "play", "一档", "分词前置 8.4s", "rank.ratio", attach=True, sources=("word_freq",), scope="person"),
    _i("play.stickerCup", "表情包大赛", "rank", "单张表情被用最多的排行", "play", "一档", "<10ms", "rank.event", scope="person"),
    _i("struct.gini", "发言基尼", "stat", "发言是不是高度集中（实测 0.8169）", "struct", "一档", "<1ms", "stat"),
    _i("struct.pareto", "二八分布", "stat", "前 20% 的人占了多少条（实测 87.7%）", "struct", "一档", "<1ms", "stat"),
    _i("struct.entropy", "时间熵", "stat", "发言在 24 小时里摊得匀不匀（实测 4.089）", "struct", "一档", "<1ms", "stat"),
    _i("struct.hhi", "HHI", "stat", "发言集中度指数（实测 0.031）", "struct", "一档", "<1ms", "stat"),
    _i("struct.density", "网络密度", "stat", "@ 网络里实际连了多少条边", "struct", "一档", "<1ms", "stat"),
    _i("struct.lengthEntropy", "长度熵", "stat", "消息长度分得散不散", "struct", "一档", "<1ms", "stat"),
    _i("struct.textEntropy", "文本熵", "stat", "用词多样性", "struct", "一档", "<1ms", "stat", sources=("word_freq",)),
    _i("time.allNight", "熬夜代价", "compare", "熬夜的第二天是不是话变少了", "time", "二档", "<10ms", "compare", scope="person"),
    _i("time.drift", "月度作息漂移", "series", "每月作息分布和上个月差多远", "time", "二档", "<10ms", "series", scope="person"),
    _i("time.early", "清晨份额", "rank", "5–8 点发言占比，看谁起得早", "time", "二档", "<1ms", "rank.ratio", scope="person"),
    _i("msg.lengthDist", "长度分布", "rank", "他的消息长度分布和全群差多远（KS 距离）", "msg", "二档", "<10ms", "rank.ratio", attach=True, scope="person"),
    _i("msg.lengthHour", "长度×时段", "dist", "一天里哪个时段的发言最长", "msg", "二档", "<10ms", "dist", scope="person"),
    _i("social.balance", "双向对等度", "pairs", "两个人互相回复的比例是否对等", "social", "二档", "<10ms", "pairs", scope="person"),
    _i("social.arrow", "纯单箭头", "pairs", "只有 A 找 B、B 从不找 A 的配对", "social", "二档", "<10ms", "pairs", scope="person"),
    _i("social.repeatFaction", "复读派系", "pairs", "一起复读同一句的人构成小圈子", "social", "二档", "<10ms", "pairs", sources=("repeats",), scope="person"),
    _i("social.at", "@ 有向图", "graph", "谁 @ 谁，画出有向网络", "social", "二档", "实测 0.0080s（1,409 边建图）", "graph"),
    _i("social.reply", "回复网络", "graph", "谁回复谁，另一张有向图", "social", "二档", "实测 0.0080s（1,547 边建图）", "graph"),
    _i("social.interactVerbs", "互动动词分布", "dist", "踢了踢/拍了拍/戳了戳各用了多少次", "social", "二档", "<1ms", "dist", scope="person"),
    _i("rel.closest", "最黏的一对", "pairs", "两个人互相回复次数最多的组合", "rel", "二档", "<10ms", "pairs", scope="person"),
    _i("rel.oneArrow", "单箭头榜", "pairs", "我总找你、你从不理我", "rel", "二档", "<10ms", "pairs", scope="person"),
    _i("rel.intimate", "亲密配对", "pairs", "回复间隔特别短、频率特别高的对", "rel", "二档", "<10ms", "pairs", scope="person"),
    _i("rel.interact", "拍一拍冤家", "pairs", "戳来戳去最多的一对", "rel", "二档", "<10ms", "pairs", scope="person"),
    _i("rel.hobby", "同好配对", "pairs", "表情/链接/话题偏好最像的一对", "rel", "二档", "<10ms", "pairs", scope="person"),
    _i("word.habit", "口头禅", "person", "每个人自己最常用的那几个词", "word", "二档", "分词前置 8.4s", "person", attach=True, layer="mining", sources=("word_freq",), scope="person", sort="none"),
    _i("word.punctPersona", "标点人格", "person", "用不用句号、几个感叹号，分成几种人", "word", "二档", "<10ms", "person", layer="mining", sources=("texts",), scope="person", sort="none"),
    _i("word.emojiPos", "表情位置三态", "dist", "表情放句首/句中/句尾的偏好", "word", "二档", "<10ms", "dist", layer="mining", sources=("texts",), scope="person"),
    _i("word.pairs", "拼词建议", "pairs", "哪两个词老挨在一起，建议合成一个词", "word", "二档", "实测 4.15s", "pairs", sources=("word_pairs",), scope="person"),
    _i("topic.cooccur", "词共现绑定", "pairs", "哪两个词总是同时出现", "topic", "二档", "分词前置 8.4s", "pairs", layer="mining", sources=("word_freq",), scope="person"),
    _i("topic.migration", "话题迁移", "compare", "上个月聊的词这个月还在不在", "topic", "二档", "分词前置 8.4s", "compare", layer="mining", sources=("tokens",), scope="person"),
    _i("topic.sentiment", "情绪倾向", "series", "按月看整体情绪正负变化", "topic", "二档", "<10ms", "series", layer="mining", sources=("tokens",), scope="person"),
    _i("topic.linkType", "链接内容类型", "dist", "分享的链接是视频/文章/代码仓库", "topic", "二档", "<10ms", "dist", scope="person"),
    _i("media.spaceTrend", "每月上传体积", "series", "按月看上传了多少 MB", "media", "二档", "<10ms", "series", scope="person"),
    _i("media.fileTypes", "文件类型谱", "dist", "图片/视频/文件的扩展名分布", "media", "二档", "<10ms", "dist", scope="person"),
    _i("emote.people", "四类渗透率", "dist", "每一类各有百分之几的人用过（实测表情包 63.6%、QQ 自带 41.0%）", "emote", "二档", "<1ms", "dist", sources=("emoji",), scope="person"),
    _i("emote.bare", "裸表情率", "stat", "只发表情、一个字不打的消息占多少", "emote", "二档", "<1ms", "stat", sources=("emoji",)),
    _i("emote.multi", "多表情消息", "dist", "一条消息里塞了几个表情（实测四类互斥、基本只带 1 个，此项信息量低）", "emote", "二档", "<1ms", "dist", sources=("emoji",), scope="person"),
    _i("emote.byHour", "表情分时", "dist", "一天里哪个小时表情最多", "emote", "二档", "<1ms", "dist", sources=("emoji",), scope="person"),
    _i("emote.byMonth", "表情分月", "dist", "一年里哪个月表情最多", "emote", "二档", "<1ms", "dist", sources=("emoji",), scope="person"),
    _i("emote.byWeek", "表情分星期", "dist", "一周里哪天表情最多", "emote", "二档", "<1ms", "dist", sources=("emoji",), scope="person"),
    _i("emote.heat", "表情热力", "calendar", "星期×小时的二维热力图", "emote", "二档", "<1ms", "calendar", sources=("emoji",), scope="person"),
    _i("emote.ribbon", "表情逐日丝带", "series", "每天表情量的逐日色带", "emote", "二档", "<10ms", "series", sources=("emoji",), scope="person"),
    _i("face.mood", "自带表情情绪", "dist", "按哭/笑/怒/惊/爱 5 类情绪分", "face", "二档", "<10ms", "dist", scope="person"),
    _i("face.diversity", "自带表情多样性", "dist", "用过几种小黄脸，是不是只反复用那两三个", "face", "二档", "<10ms", "dist", scope="person"),
    _i("market.top", "最常用商城表情", "rank", "哪个商城表情用得最多", "market", "二档", "<10ms", "rank.text", scope="person"),
    _i("market.package", "商城表情出处", "dist", "这些商城表情都来自哪些表情包", "market", "二档", "<10ms", "dist", scope="person"),
    _i("pack.reuse", "表情包复用率", "dist", "一张表情平均被发几次、多少张只被发过一次", "pack", "二档", "<10ms", "dist", scope="person"),
    _i("pack.solo", "独占表情包", "rank", "谁手里那些只有自己在用的表情包最多", "pack", "二档", "<10ms", "rank.person", scope="person"),
    _i("pack.spread", "表情包传播链", "pairs", "第一个人用过之后，隔多久第二个人才跟用", "pack", "二档", "<100ms", "pairs", scope="person"),
    _i("pack.density", "表情包密度", "rank", "他发的消息里含表情包的占几成", "pack", "二档", "<1ms", "rank.ratio", scope="person"),
    _i("pack.favorite", "个人最爱一张", "person", "每个人自己反复用的那一张", "pack", "二档", "<10ms", "person", scope="person"),
    _i("pack.timeline", "表情包月趋势", "series", "每月发了多少张、新收了几张", "pack", "二档", "<10ms", "series", scope="person"),
    _i("pack.space", "表情包体积", "stat", "这些表情包总共多大", "pack", "二档", "<1ms", "stat"),
    _i("emoji.mood", "emoji 情绪分类", "dist", "按 10 类情绪分（哭/笑/怒/惊/爱/赞/食/兽/物/杂）", "emoji", "二档", "<10ms", "dist", sources=("emoji",), scope="person"),
    _i("emoji.diversity", "emoji 多样性", "dist", "用过多少种 emoji、集中度如何", "emoji", "二档", "<10ms", "dist", sources=("emoji",), scope="person"),
    _i("meme.short", "短梗通道", "rank", "2–4 字、词典里没有但用法固定的词", "meme", "二档", "实测 0.828s", "rank.text", sources=("short_memes",), scope="person"),
    _i("meme.numeric", "纯数字串", "rank", "666/233/799 这类数字梗，裸发率多少", "meme", "二档", "实测 0.063s", "rank.text", sources=("numerics",), scope="person"),
    _i("meme.verdicts", "五类判定", "dist", "候选词被判定为梗/接龙/模板/通用短语/长尾", "meme", "二档", "<10ms", "dist", sources=("memes",), scope="person"),
    _i("meme.stats", "梗统计", "meta", "候选数、保留数、抑制数", "meme", "二档", "<1ms", "meta", sources=("memes",)),
    _i("meme.repeatFollowers", "按被复读次数", "rank", "谁的话最常被大家跟着复读", "meme", "二档", "<1ms", "rank.person", attach=True, sources=("repeats",), scope="person"),
    _i("meme.repeatInitiators", "按首发次数", "rank", "谁最爱起头带节奏", "meme", "二档", "<1ms", "rank.person", attach=True, sources=("repeats",), scope="person"),
    _i("person.twin", "相似度双子", "pairs", "行为最像的两个人", "person", "二档", "<100ms", "pairs", scope="person", sort="asc"),
    _i("person.robotLike", "最像机器人", "rank", "发言规律得像定时任务的人", "person", "二档", "<10ms", "rank.negative", attach=True, scope="person"),
    _i("person.rename", "改名史", "person", "谁改过名、改了几次、都叫过什么", "person", "二档", "<10ms", "person", attach=True, scope="person"),
    _i("person.avatar", "头像映射", "person", "成员和头像的对应关系", "person", "二档", "<1ms", "person", scope="person", sort="none"),
    _i("life.revival", "复活事件", "pairs", "沉默很久之后谁第一个把群救活", "life", "二档", "<10ms", "pairs", scope="person"),
    _i("life.cohort", "老人 vs 新人", "compare", "建群就在的人和后来加入的人，行为差多少", "life", "二档", "<10ms", "compare", scope="person"),
    _i("life.curve", "活跃度曲线", "series", "每一天发了多少条，一眼看出群的起伏", "life", "二档", "<10ms", "series", scope="person"),
    _i("life.activePeople", "每日活跃人数", "series", "每天有多少人开口，数人不数条", "life", "二档", "<10ms", "series", scope="person"),
    _i("life.concentration", "参与集中度", "series", "每天说话的人里，前 20% 占了多少条", "life", "二档", "<10ms", "series", scope="person"),
    _i("life.span", "存活率曲线", "dist", "第一次说话的人，多少天后还在说", "life", "二档", "<10ms", "dist", attach=True, scope="person"),
    _i("life.halfLife", "半衰期", "dist", "一半活跃的人多久换一批", "life", "二档", "<10ms", "dist", attach=True, scope="person"),
    _i("life.monthlyPeople", "月度活跃人数", "series", "按月看人数，不看条数", "life", "二档", "<10ms", "series", scope="person"),
    _i("rec.floodKing", "连续刷屏王", "rank", "一口气连发最多条的人", "rec", "二档", "<10ms", "rank.negative", attach=True, scope="person"),
    _i("rec.sameMillisecond", "同一毫秒连发", "rank", "相邻消息时间戳完全相同（含导出精度影响）", "rec", "二档", "<10ms", "rank.person", scope="person"),
    _i("cmp.monthOverMonth", "环比变化", "pairs", "这个月比上个月多了还是少了", "cmp", "二档", "<10ms", "pairs", scope="person"),
    _i("cmp.halfYear", "上半年 vs 下半年", "pairs", "两半年的各项指标对比", "cmp", "二档", "<10ms", "pairs", scope="person"),
    _i("cmp.qaRole", "提问/回答角色", "pairs", "谁专门问、谁专门答", "cmp", "二档", "<10ms", "pairs", attach=True, scope="person"),
    _i("cmp.weekly", "周榜", "series", "按周排的冠军变化", "cmp", "二档", "<10ms", "series", scope="person"),
    _i("play.mbti", "群内 MBTI", "person", "四轴二分出 16 型人格（M=Member，B=Behavior）", "play", "二档", "<100ms", "person", attach=True, scope="person", sort="none"),
    _i("struct.zipf", "词频 Zipf", "dist", "词频分布是不是符合幂律", "struct", "二档", "<10ms", "dist", sources=("word_freq",), scope="person"),
    _i("struct.repeatPower", "复读幂律", "dist", "复读次数分布的长尾有多长", "struct", "二档", "<10ms", "dist", sources=("repeats",), scope="person"),
    _i("hist.necro", "化石级消息", "record", "隔了很久才被回复的老消息（实测最长 22.0 天）", "hist", "二档", "<10ms", "record", scope="person"),
    _i("hist.types", "消息类型演化", "series", "文字/图片/表情/卡片的比例怎么变的", "hist", "二档", "<10ms", "series", scope="person"),
    _i("hist.system", "系统消息史", "dist", "撤回/戳一戳/加群这些系统事件的历史", "hist", "二档", "<1ms", "dist", scope="person"),
    _i("cross.cardCrowd", "卡片×人群", "pairs", "爱发卡片的是哪类人", "cross", "二档", "<10ms", "pairs", scope="person"),
    _i("cross.replyBond", "回复×关系强度", "compare", "关系越近回复越快吗", "cross", "二档", "<10ms", "compare", scope="person"),
    _i("cross.lengthCrowd", "长度×人群", "compare", "活跃的人说话更长还是更短", "cross", "二档", "<10ms", "compare", scope="person"),
    _i("cross.titleBehavior", "头衔×行为", "compare", "有头衔的人行为有没有不同", "cross", "二档", "<10ms", "compare", scope="person"),
    _i("cross.botHuman", "机器人×人类", "compare", "机器人和人各占多少条", "cross", "二档", "<1ms", "compare", scope="person"),
    _i("cross.deadAirBond", "冷场×关系", "compare", "熟人之间更不容易冷场吗", "cross", "二档", "<10ms", "compare", scope="person"),
    _i("cross.timeCrowd", "时段×人群", "dist", "哪类人集中在哪个时段说话", "cross", "二档", "<10ms", "dist", scope="person"),
    _i("cross.emojiHour", "表情×时段", "dist", "表情用量和时段的关系", "cross", "二档", "<10ms", "dist", scope="person"),
    _i("cross.imageHour", "图片×时段", "dist", "发图和时段的关系", "cross", "二档", "<10ms", "dist", scope="person"),
    _i("cross.repeatNet", "复读×人群", "graph", "复读网络里的圈子", "cross", "二档", "<10ms", "graph", sources=("repeats",)),
    _i("cross.typeHour", "类型×时段", "dist", "各时段偏爱哪种消息类型", "cross", "二档", "<10ms", "dist", scope="person"),
    _i("social.isolated", "孤立者", "rank", "只跟一两个人说话的人", "social", "三档", "<10ms", "rank.negative", scope="person", sort="asc"),
    _i("social.bridge", "桥接者", "rank", "连接两个圈子的人是谁", "social", "三档", "<10ms", "rank.person", scope="person"),
    _i("social.community", "小团体", "graph", "用标签传播把群切成几个圈子", "social", "三档", "实测 0.0038s", "graph"),
    _i("rel.cold", "冷落者", "rank", "发言很多但几乎没人回复的人", "rel", "三档", "<10ms", "rank.negative", attach=True, scope="person"),
    _i("word.kaomoji", "颜文字", "cloud", "(╯°□°)╯ 这类颜文字谁在用", "word", "三档", "<10ms", "cloud", layer="mining", sources=("texts",)),
    _i("topic.cluster", "上下文话题聚类", "graph", "把消息按话题自动聚成几堆", "topic", "三档", "<100ms", "graph", layer="mining", sources=("word_freq",)),
    _i("meme.shortStats", "短梗统计", "meta", "短梗通道的统计明细", "meme", "三档", "<1ms", "meta", sources=("short_memes",)),
    _i("meme.numericStats", "数字串统计", "meta", "数字串的统计明细", "meme", "三档", "<1ms", "meta", sources=("numerics",)),
    _i("person.air", "空气人", "person", "在群里但完全没存在感的人", "person", "三档", "<10ms", "person", attach=True, scope="person", sort="asc"),
    _i("life.phase", "生命阶段拐点", "series", "群的活跃度有没有明显的阶段性转折", "life", "三档", "<10ms", "series", scope="person"),
    _i("qa.seqGap", "seq 缺口", "meta", "导出数据里序号跳过了多少条（实测 21.8%）", "qa", "三档", "<1ms", "meta", layer="l1"),
    _i("qa.emptyRef", "空引用", "meta", "回复目标找不到对应消息的有多少条", "qa", "三档", "<1ms", "meta", layer="l1"),
    _i("qa.cardParse", "卡片解析失败", "meta", "卡片消息里解析不出字段的比例", "qa", "三档", "<1ms", "meta", layer="l1"),
    _i("qa.missingField", "字段缺失", "meta", "哪些字段整列为空", "qa", "三档", "<1ms", "meta", layer="l1"),
    _i("qa.videoDuration", "视频时长全 0", "meta", "视频消息的时长字段全为 0，不可用", "qa", "三档", "<1ms", "meta", layer="l1"),
    _i("qa.systemShare", "系统消息占比", "meta", "系统消息占全部消息的比例（实测 5.5%）", "qa", "三档", "<1ms", "meta", layer="l1"),
)

#: id -> 序号。序号 = 在 `ITEMS` 里的位置（从 1 起）。
#:
#: **不要手写序号**：手写就又要为插入一行去改别的行，与「加一项 = 加一行」冲突。
ORDER: Dict[str, int] = {item.id: index + 1 for index, item in enumerate(ITEMS)}

#: 补上序号后的最终声明表。`ItemDecl` 是 frozen，所以用 `replace` 生成新元组。
ITEMS = tuple(replace(item, order=ORDER[item.id]) for item in ITEMS)

#: id -> 声明。
ITEM_BY_ID: Dict[str, ItemDecl] = {item.id: item for item in ITEMS}

#: 域 -> 中文名。取舍页按这个分组显示（顺序 = ITEMS 里第一次出现的顺序）。
DOMAIN_NAMES: Dict[str, str] = {
    "group": "群级元信息",
    "time": "时间作息",
    "msg": "消息行为",
    "social": "社交网络",
    "rel": "关系情感",
    "word": "语言文本",
    "topic": "话题语义",
    "media": "媒体文件",
    "emote": "表情总览",
    "face": "QQ 自带表情",
    "market": "商城表情",
    "pack": "表情包",
    "emoji": "Unicode 表情",
    "meme": "梗文化",
    "person": "行为画像",
    "life": "生命周期",
    "rec": "极端纪录",
    "cmp": "对比排名",
    "play": "可玩性",
    "struct": "结构统计",
    "hist": "群史考古",
    "cross": "跨维度",
    "qa": "数据质量",
}

#: 默认不进报告的域（§1.12.6 的 K / P / Q 三组「试验档」）。
#:
#: * struct（结构统计 9 项）：基尼 / 帕累托 / 熵这类结构指标，看的人少，
#:   但取舍页要能看到并手动打开。
#: * cross（跨维度 11 项）：交叉分析，结论多但证据链长。
#: * qa（数据质量 6 项）：这些是给「这份导出有没有问题」用的检查项，
#:   不是群友想看的年报告内容。
DEFAULT_OFF_DOMAINS: Tuple[str, ...] = ("struct", "cross", "qa")


# ---------------------------------------------------------------- 派生视图
# 下面全部从 ITEMS 派生。**不要在这里手写任何一项的名字或归属** ——
# 手写就又是第二个真源，就又回到「四地同步改」的老路。


def _build_domains() -> Dict[str, Tuple[str, ...]]:
    """按域分组（顺序 = 域第一次出现的顺序）。"""

    out: Dict[str, List[str]] = {}
    for item in ITEMS:
        out.setdefault(item.domain, []).append(item.id)
    return {key: tuple(ids) for key, ids in out.items()}


#: 域 -> id 元组（兼容旧名 meta.DOMAIN_IDS）。
DOMAIN_IDS: Dict[str, Tuple[str, ...]] = _build_domains()

#: id -> (name, prim, desc, tier, order, cost)（兼容旧名 meta.ITEM_META）。
ITEM_META: Dict[str, Tuple[str, str, str, str, int, str]] = {
    item.id: (item.name, item.prim, item.desc, item.tier, item.order, item.cost) for item in ITEMS
}

#: id -> 设计单元（兼容旧名 units.ITEM_UNIT）。
ITEM_UNIT: Dict[str, str] = {item.id: item.design_unit for item in ITEMS}

#: 全部 id（按清单顺序）。
ALL_IDS: Tuple[str, ...] = tuple(item.id for item in ITEMS)

#: **有「每人一条」维度的 id**（按清单顺序）。个人页的台账只搬运这些项 ——
#: 不在这个元组里的项只有群级形态，落在 persons.json 的 group_items 里。
#:
#: 这不是手抄的第二真源：它就是 scope == "person" 的那一批，测试
#: tests/test_ledger.py::test_个人项与清单的_scope_一一对应 钉住两者相等。
PERSON_IDS: Tuple[str, ...] = tuple(item.id for item in ITEMS if item.scope == "person")


def ids() -> Tuple[str, ...]:
    """全部 id（按清单顺序）。"""

    return ALL_IDS


def decl_of(insight_id: str) -> ItemDecl:
    """id -> 声明。认不出来的 id 抛 KeyError 并点名文件。"""

    try:
        return ITEM_BY_ID[insight_id]
    except KeyError:
        raise KeyError(
            "分析项 %r 不在清单里，去 app/core/insights/registry.py 加一行" % insight_id
        ) from None


def domain_of(insight_id: str) -> str:
    """id -> 域。"""

    return decl_of(insight_id).domain


def design_unit_of(insight_id: str) -> str:
    """id -> 设计单元（兼容旧名 units.unit_of）。"""

    return decl_of(insight_id).design_unit


def default_on(insight_id: str) -> bool:
    """这一项的默认开关。认不出来的 id 默认开（宁可多给，不要静默丢）。"""

    decl = ITEM_BY_ID.get(str(insight_id))
    return True if decl is None else decl.default_on


def items_in_domain(domain: str) -> Tuple[ItemDecl, ...]:
    """某个域的全部声明（按清单顺序）。"""

    return tuple(item for item in ITEMS if item.domain == domain)


def domains_with_names() -> List[Dict[str, object]]:
    """域分组（只含真在清单里的域，顺序 = 第一次出现顺序）。"""

    out: List[Dict[str, object]] = []
    for domain, ids_tuple in DOMAIN_IDS.items():
        if not ids_tuple:
            continue
        out.append(
            {
                "key": domain,
                "name": DOMAIN_NAMES.get(domain, domain),
                "count": len(ids_tuple),
                "defaultOn": domain not in DEFAULT_OFF_DOMAINS,
            }
        )
    return out


def check() -> List[str]:
    """自检：返回问题清单（空列表 = 全部合规）。

    只查**这张表自身**的一致性；与已注册项的对齐由 tools/check_insights.py
    和 tests/test_insights.py 查（那两个能看到运行期的 REGISTRY）。
    """

    problems: List[str] = []
    seen: Dict[str, int] = {}
    for item in ITEMS:
        if item.id in seen:
            problems.append("id 重复：%s" % item.id)
        seen[item.id] = seen.get(item.id, 0) + 1
        if not item.id or "." not in item.id:
            problems.append("id 格式不是「域.驼峰」：%r" % item.id)
        elif item.id.split(".", 1)[0] != item.domain:
            problems.append(
                "id 前缀 %r 与域 %r 不一致：%s" % (item.id.split(".", 1)[0], item.domain, item.id)
            )
        if item.prim not in PRIMITIVES:
            problems.append("未知原语 %r：%s" % (item.prim, item.id))
        if item.layer not in LAYERS:
            problems.append("未知层 %r：%s" % (item.layer, item.id))
        if item.tier not in TIERS:
            problems.append("未知档位 %r：%s" % (item.tier, item.id))
        if item.scope not in ("group", "person", "both"):
            problems.append("未知 scope %r：%s" % (item.scope, item.id))
        if item.sort not in SORTS:
            problems.append("未知 sort %r，只认 %s：%s" % (item.sort, "/".join(SORTS), item.id))
        if len(item.desc) > 60:
            problems.append("一句话超过 60 字（%d 字）：%s" % (len(item.desc), item.id))
        if item.domain not in DOMAIN_NAMES:
            problems.append("域 %r 没有中文名：%s" % (item.domain, item.id))
    return problems
