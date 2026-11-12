"""Reusable numeric definitions. Presentation and entertainment labels live in recipes/themes."""

from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True, slots=True)
class MetricDecl:
    id: str
    dataset: str
    unit: str
    formula: str
    parameters: tuple[str, ...] = ()
    computeRevision: int = 1


METRICS = MappingProxyType(
    {
        row.id: row
        for row in (
            MetricDecl(
                "activity.structure",
                "temporal",
                "比例/bit",
                "消息份额的基尼、HHI、前20%份额和小时熵",
                (),
            ),
            MetricDecl(
                "relation.density",
                "relation_facts",
                "比例",
                "无向非自环边数除以报告参与者完全图边数",
                ("people",),
            ),
            MetricDecl(
                "message.lengthEntropy",
                "message_facts",
                "bit",
                "合并指定字数桶后的香农熵",
                ("width",),
            ),
            MetricDecl(
                "repeat.lengths", "repeat_facts", "条/段", "复读长度分布、个人最长段和参与段数", ()
            ),
            MetricDecl(
                "event.summary",
                "event_facts",
                "次/比例",
                "系统事件、撤回以及月度类型计数与份额",
                (),
            ),
            MetricDecl(
                "relation.archaeology",
                "relation_facts",
                "天",
                "有效引用原消息和回复时间差，群级与个人最大值",
                (),
            ),
            MetricDecl(
                "relation.qaRoles",
                "relation_facts",
                "次",
                "回复问句的有向配对次数、个人问答次数与最强搭档",
                ("floor",),
            ),
            MetricDecl(
                "report.readings",
                "report_facts",
                "条/比例/天",
                "报告范围聚合与全导出质量观测的分母、比例和连续无记录日",
                (),
            ),
            MetricDecl(
                "member.summary", "member_facts", "个/条", "成员身份元信息与行为基础计数", ()
            ),
            MetricDecl(
                "member.ghost", "member_facts", "次", "相邻活跃日差达到指定天数的次数", ("days",)
            ),
            MetricDecl(
                "member.air", "member_facts", "布尔", "发言不超过门槛且未被提及和回复", ("maximum",)
            ),
            MetricDecl(
                "member.twins",
                "member_facts",
                "距离",
                "参考队列标准化九维向量，精确最近邻和参考成员两两距离",
                ("minimum", "top", "start", "end"),
            ),
            MetricDecl(
                "member.playfulTypes",
                "member_facts",
                "类型",
                "群内中位数切分四轴；不足四位样本充分成员不分类",
                ("floor", "long_chars", "edge_ratio"),
            ),
            MetricDecl(
                "resource.stickerPopularity",
                "resource_facts",
                "次",
                "贴纸按md5、URL、文件名依次识别，汇总群级与个人次数",
                (),
            ),
            MetricDecl(
                "cross.periods",
                "member_facts",
                "次/比例/秒",
                "七时段消息、人群、资源比、主类型份额及个人极值",
                ("mode",),
            ),
            MetricDecl(
                "cross.cohorts",
                "member_facts",
                "次/比例/秒",
                "成员中位数/头衔/冷场首尾四分位分组及其完整分母",
                ("mode", "floor", "seconds"),
            ),
            MetricDecl(
                "relation.replyBond",
                "relation_facts",
                "次/比例/秒",
                "每对三个回复样本、至少四对关系，以互动20次分组比较中位时延",
                (),
            ),
            MetricDecl(
                "resource.cardCrowd",
                "resource_facts",
                "次/比例/秒",
                "每人卡片条数和占本人消息份额",
                ("counts",),
            ),
            MetricDecl(
                "population.comparison",
                "bot_population",
                "次/比例/秒",
                "同一报告筛选下暂保留机器人，两个互斥人群的消息数与份额",
                (),
            ),
            MetricDecl(
                "culture.memes",
                "meme_facts",
                "次/段",
                "完整候选的个人逐消息命中次数、最常用候选和判定类别命中种数",
                (),
            ),
            MetricDecl(
                "culture.short", "short_meme_facts", "次/段", "短梗候选的个人逐消息命中次数", ()
            ),
            MetricDecl(
                "culture.numeric", "numeric_facts", "次/段", "数字串候选的个人逐消息命中次数", ()
            ),
            MetricDecl(
                "repeat.summary", "repeat_facts", "次/段", "完整复读事件、首发段数与被跟随次数", ()
            ),
            MetricDecl("chain.summary", "chains", "次/段", "接龙事件和个人发起段数及最长链", ()),
            MetricDecl(
                "relation.participation",
                "relation_facts",
                "比例/布尔",
                "被提及与互动次数比、回复倾向及无入向互动标记",
                ("floor", "minimum"),
            ),
            MetricDecl(
                "relation.citedShare",
                "relation_facts",
                "比例",
                "成员被回复次数除以其发言条数，以及同范围群级比例",
                (),
            ),
            MetricDecl(
                "expression.inventory",
                "emote_facts",
                "次/比特",
                '命名字形计数与Unicode16.0示意分组，不推断人的情绪',
                ("kind",),
            computeRevision=2,),
            MetricDecl(
                "expression.summary",
                "emote_facts",
                "次/条",
                "四类互斥出现次数、使用人数、裸发、多表情消息及群级和个人时间分布",
            ),
            MetricDecl(
                "activity.denseWindow",
                "temporal",
                "条",
                "分钟桶上连续十五分钟窗口的最大消息数，终点不含",
                (),
            ),
            MetricDecl(
                "activity.nightComparison",
                "temporal",
                "条/比例",
                "有指定时段消息的日期，其次日与前一日消息均值和变化率",
                ("start", "end"),
            ),
            MetricDecl(
                "activity.monthDrift",
                "temporal",
                "散度",
                "相邻且各有消息的自然月小时向量之间的 JS 散度",
                (),
            ),
            MetricDecl(
                "activity.cohort",
                "temporal",
                "条/比例",
                "按首次发言日分三批，汇总消息、字数、夜间份额与个人相对同批均值的偏差",
                ("start", "end", "sort_keys"),
            ),
            MetricDecl(
                "activity.phase",
                "temporal",
                "条/比例",
                "相邻自然月变化，零基线不计算；阈值为 max(最低变化,2*变化率均方根)",
                ("start_day", "end_day", "start_limit", "minimum_change", "minimum_points"),
            ),
            MetricDecl(
                "activity.monthLeaders",
                "temporal",
                "次/月",
                "按月对成员消息数排序，汇总前 N 名出现次数及每月冠军",
                ("top", "sort_keys"),
            ),
            MetricDecl(
                "activity.dailyRecord",
                "temporal",
                "条",
                "成员逐日消息数的个人峰值及全群最高纪录",
                (),
            ),
            MetricDecl(
                "activity.weekly", "temporal", "条/人", "日序号除以七分桶，累计消息与成员集合", ()
            ),
            MetricDecl(
                "activity.halfPeriod",
                "temporal",
                "条/人/字",
                "报告天数中点前后消息数、字数、人数及个人变化率",
                ("start_day", "end_day"),
            ),
            MetricDecl(
                "activity.monthChanges",
                "temporal",
                "百分比",
                "(本月-上月)/上月*100，零基线不适用，分别校验基线和合计样本",
                ("start_day", "end_day", "start_limit", "floor", "combined"),
            ),
            MetricDecl(
                "message.summary",
                "message_facts",
                "条/字/比例",
                "成员消息数、字数、平均长度、资源次数比、标点密度与句尾词频",
                (),
            ),
            MetricDecl(
                "message.lengthThreshold",
                "message_facts",
                "条/比例",
                '阈值次数/对应分母；short仅统计非空正文',
                ("limit", "mode"),
            computeRevision=2,),
            MetricDecl(
                "message.gapMedians",
                "message_facts",
                "秒",
                '本人≤60秒相邻发言间隔取均值，被引用等待≤24小时取中位数',
                ("kind",),
            computeRevision=2,),
            MetricDecl(
                "message.coldShare",
                "message_facts",
                "比例",
                '下一他人消息的超时占比；另累计相邻不重叠沉默间隔；排除末尾观察不足',
                ("seconds",),
            computeRevision=2,),
            MetricDecl(
                "message.floodRuns",
                "message_facts",
                "段",
                "同人连续发送且相邻间隔不超过阈值的消息段",
                ("seconds", "minimum"),
            ),
            MetricDecl(
                "message.lengthShape",
                "message_facts",
                "比特/距离",
                "长度直方图、熵、个人和全群累计分布的最大差",
                ("width", "buckets"),
            ),
            MetricDecl(
                "message.lengthByHour",
                "message_facts",
                "字",
                '东八区24小时消息字数算术平均数',
                (),
            computeRevision=2,),
            MetricDecl(
                "message.contentRepetition",
                "message_facts",
                "次/比例",
                '非空去首尾空白正文频次、复制段与文本重复率',
                ("min_chars", "min_hits"),
            computeRevision=2,),
            MetricDecl(
                "message.records",
                "message_facts",
                "字/人/次",
                "最长文本、同秒参与、相邻同毫秒、单条 Unicode 切簇最大数",
                (),
            ),
            MetricDecl(
                "message.imageBursts",
                "message_facts",
                "次",
                "以每条图为起点的同人定长窗口图片数达到门槛的次数，重叠窗口分别计数",
                ("seconds", "minimum"),
            ),
            MetricDecl("message.flags", "message_facts", "条", "按成员汇总转发次数和含链接消息数"),
            MetricDecl(
                "relation.events",
                "relation_facts",
                "次/比例",
                "已解析的回复、提及与互动事件及各成员次数",
                (),
            ),
            MetricDecl(
                "relation.summary",
                "relation_facts",
                "次/比例",
                "双向权重、个人最大出边份额、对等度、单向联系和最强搭档",
                (),
            ),
            MetricDecl(
                "relation.topology",
                "relation_facts",
                "次/比例",
                '无向去重对象度数、闭环及实例；实验社区与二跳可达启发式',
                (),
            computeRevision=2,),
            MetricDecl(
                "relation.pagerank",
                "relation_facts",
                "次/比例",
                "按 @ 边权迭代 PageRank；沿用不重分配悬挂节点质量的实验公式",
                ("damping", "rounds"),
            ),
            MetricDecl(
                "relation.ignored",
                "relation_facts",
                "次/比例",
                '被@后未在窗口开口的比例，末尾未覆盖窗口的事件排除',
                ("seconds",),
            computeRevision=2,),
            MetricDecl(
                "relation.proximity",
                "relation_facts",
                "次/比例",
                "不同成员相邻发言间隔不超过时限的配对次数",
                ("seconds",),
            ),
            MetricDecl(
                "relation.interactions",
                "relation_facts",
                "次/比例",
                "互动动作无向合计及个人最强搭档",
                (),
            ),
            MetricDecl(
                "relation.oneArrow",
                "relation_facts",
                "次/比例",
                '达标方向(n-back)*n/(n+back)与原始双向次数',
                ("minimum", "factor"),
            computeRevision=2,),
            MetricDecl(
                "relation.sharedTargets",
                "relation_facts",
                "次/比例",
                "活跃成员共同互动对象的 Jaccard 比例",
                ("top", "minimum"),
            ),
            MetricDecl(
                "language.cloud",
                "word_freq",
                "次/比例",
                "质量筛选后的挖掘词频，保留原始与去复读两种词表",
                ("settings", "keep"),
            ),
            MetricDecl(
                "language.summary",
                "language_facts",
                "次/比例",
                "对齐发送者的词频、逐日逐月计数、标点与 emoji 位置",
                (),
            ),
            MetricDecl(
                "language.density",
                "language_facts",
                "次/比例",
                "非标点 token 个数除以汉字数",
                ("minimum",),
            ),
            MetricDecl(
                "language.repeatedWords",
                "language_facts",
                "次/比例",
                "同条消息相同 token 最大频次达到门槛的消息数",
                ("minimum",),
            ),
            MetricDecl(
                "language.kaomoji",
                "language_facts",
                "次/比例",
                "符合长度上限和字符限制的括号片段次数",
                ("maximum",),
            ),
            MetricDecl(
                "language.preferences",
                "language_facts",
                "次/比例",
                '质量合格、跨日重复词的平滑频率偏好',
                ("frequencies",),
            computeRevision=2,),
            MetricDecl(
                "language.punctuationPersona",
                "language_facts",
                "次/比例",
                "每千字标点向量经固定初始化 k-means 分成两类",
                ("minimum", "counts"),
            ),
            MetricDecl(
                "language.pairContributions",
                "language_facts",
                "次/比例",
                "每条拼词建议在个人消息中命中的条数",
                ("pairs",),
            ),
            MetricDecl(
                "language.divergence",
                "language_facts",
                "次/比例",
                "个人内容词分布相对全群词频分布的 KL 散度",
                ("frequencies",),
            ),
            MetricDecl(
                "language.structure",
                "language_facts",
                "次/比例",
                "词频熵与 log-log 频次排名线性拟合",
                ("frequencies", "top"),
            ),
            MetricDecl(
                "language.surge",
                "language_facts",
                "次/比例",
                "词逐日频次峰值相对报告日均的标准分；个人以其首末发言范围为基线",
                ("start_day", "end_day", "minimum", "z_limit", "personal_minimum"),
            ),
            MetricDecl(
                "language.cooccurrence",
                "language_facts",
                "次/比例",
                "同条唯一词集合配对，累计次数和 PMI；共现图共用此表",
                ("frequencies", "top"),
            ),
            MetricDecl(
                "language.migration",
                "language_facts",
                "次/比例",
                "相邻有词月份 top 词集合 Jaccard 与新增移除集合",
                ("top", "personal_top"),
            ),
            MetricDecl(
                "language.sentiment", "language_facts", "次/比例", "规则正负词命中次数与占比", ()
            ),
            MetricDecl(
                "language.proper",
                "language_facts",
                "次/比例",
                "频次表中词典外的至少双字词",
                ("frequencies", "known_words"),
            ),
            MetricDecl(
                "resource.linkTypes",
                "resource_facts",
                "次/比例",
                "卡片与资源 URL 按域名提示分类",
                (),
            ),
            MetricDecl(
                "activity.hourShare",
                "temporal",
                "比例",
                "指定小时内消息数 ÷ 同一范围全部消息数；跨午夜按环形区间，终点不含",
                ("start", "end"),
            ),
            MetricDecl(
                "activity.distribution",
                "temporal",
                "条",
                "按小时、星期或自然月汇总消息条数；月份保留年份并补齐首末观测月之间的空月",
                ("dimension",),
            ),
            MetricDecl(
                "repeat.coParticipation",
                "repeat_facts",
                "段",
                "同一复读事件每位成员计一次，每对不同成员共同参与计一次",
            ),
            MetricDecl(
                "resource.stickers",
                "resource_facts",
                "次",
                "按图片 MD5 识别表情包，累计发送次数、成员库存、首次时间、逐月发送与资源体积",
                computeRevision=2,
            ),
            MetricDecl(
                "resource.stickerSpread",
                "resource_facts",
                "张",
                "每张表情包首次发送后，首位不同成员在时限内跟用计一次传播；保留来源、跟用者与时延",
                ("max_hours",),
            ),
            MetricDecl(
                "resource.media",
                "resource_facts",
                "次/字节",
                "一次聚合图片身份、发送者、卡片来源、域名、标题、扩展名、逐月体积与个人最大资源",
            ),
            MetricDecl(
                "activity.calendar",
                "temporal",
                "条/人/天",
                "报告日期轴、七日滑动均值、每日与每月参与人数、前 20% 成员消息份额及个人活跃跨度",
                ("start_day", "end_day"),
            ),
            MetricDecl(
                "activity.silence",
                "message_gaps",
                "毫秒/次",
                "相邻消息间隔达到阈值时记录沉默与首位开口者；个人最长间隔使用自己的相邻消息",
                ("seconds",),
            ),
            MetricDecl(
                "activity.rhythm",
                "temporal",
                "相似度",
                "成员 24 小时消息向量归一化，与五条人工参考曲线计算余弦相似度并选择最高者",
            ),
            MetricDecl(
                "activity.weekendOffset",
                "temporal",
                "比例差",
                "个人周末消息占比减同范围已识别成员的全群周末消息占比，保留个人周末分子与总数",
            ),
            MetricDecl(
                "activity.hourContrast",
                "temporal",
                "比值",
                "目标时段每小时平均消息量除以基准时段每小时平均消息量；基准为零时不适用",
                ("focus", "baseline"),
            ),
        )
    }
)
