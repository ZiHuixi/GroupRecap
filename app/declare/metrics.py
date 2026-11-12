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


METRICS = MappingProxyType({row.id: row for row in (
    MetricDecl("activity.hourShare", "temporal", "比例", "指定小时内消息数 ÷ 同一范围全部消息数；跨午夜按环形区间，终点不含", ("start", "end")),
    MetricDecl("activity.distribution", "temporal", "条", "按小时、星期或自然月汇总消息条数；月份保留年份并补齐首末观测月之间的空月", ("dimension",)),
    MetricDecl("repeat.coParticipation", "repeat_facts", "段", "同一复读事件每位成员计一次，每对不同成员共同参与计一次"),
    MetricDecl("resource.stickers", "resource_facts", "次", "按图片 MD5 识别表情包，累计发送次数、成员库存、首次时间、逐月发送与资源体积", computeRevision=2),
    MetricDecl("resource.stickerSpread", "resource_facts", "张", "每张表情包首次发送后，首位不同成员在时限内跟用计一次传播；保留来源、跟用者与时延", ("max_hours",)),
    MetricDecl("resource.media", "resource_facts", "次/字节", "一次聚合图片身份、发送者、卡片来源、域名、标题、扩展名、逐月体积与个人最大资源"),
    MetricDecl("activity.calendar", "temporal", "条/人/天", "报告日期轴、七日滑动均值、每日与每月参与人数、前 20% 成员消息份额及个人活跃跨度", ("start_day", "end_day")),
    MetricDecl("activity.silence", "message_gaps", "毫秒/次", "相邻消息间隔达到阈值时记录沉默与首位开口者；个人最长间隔使用自己的相邻消息", ("seconds",)),
    MetricDecl("activity.rhythm", "temporal", "相似度", "成员 24 小时消息向量归一化，与五条人工参考曲线计算余弦相似度并选择最高者"),
    MetricDecl("activity.weekendOffset", "temporal", "比例差", "个人周末消息占比减同范围已识别成员的全群周末消息占比，保留个人周末分子与总数"),
    MetricDecl("activity.hourContrast", "temporal", "比值", "目标时段每小时平均消息量除以基准时段每小时平均消息量；基准为零时不适用", ("focus", "baseline")),
)})
