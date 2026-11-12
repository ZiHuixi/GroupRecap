"""Interpretation recipes bind metrics and options, without copying their formulas."""
from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True, slots=True)
class RecipeDecl:
    id: str
    metric: str
    operation: str
    arguments: tuple[tuple[str, object], ...] = ()
    explanation: str = ""
    boundary: str = ""
    computeRevision: int = 1


RECIPES = MappingProxyType({row.id: row for row in (
    RecipeDecl("time.night", "activity.hourShare", "person-share", (("start", "$night.start_hour"), ("end", "$night.end_hour")),
               "夜间占比榜、昼夜比例卡、个人与全群对照都可使用同一个指标。", "这是发消息的时间分布，不能证明睡眠时长。"),
    RecipeDecl("time.early", "activity.hourShare", "person-share", (("start", 5), ("end", 8)),
               "清晨出没的人；个人占比可以配合全群清晨基线展示。", "早上发言不能证明早起，也不能推断职业。"),
    RecipeDecl("time.hour", "activity.distribution", "distribution", (("dimension", "hour"),),
               "小时钟盘、24 小时热度条、忙闲时段卡；个人报告显示自己的分布。"),
    RecipeDecl("time.weekday", "activity.distribution", "distribution", (("dimension", "weekday"),),
               "一周的节奏、工作日与周末的形状。", "条数尚未按各星期在报告内的出现天数归一化。"),
    RecipeDecl("time.month", "activity.distribution", "distribution", (("dimension", "month"),),
               "月度折线、月历、峰值月份；同一日计数可做逐日走势。", "只表示所选导出范围，不等于完整自然月。"),
    RecipeDecl("social.repeatFaction", "repeat.coParticipation", "pairs", (),
               "展示谁经常一起参与复读；每对成员的共同事件数。", "共同复读不能证明私交。"),
    RecipeDecl("cross.repeatNet", "repeat.coParticipation", "network", (),
               "同一份共同参与表画关系图；节点是参与段数，边是共同段数。", "节点数和边权的含义不同；展示应限制可见节点。"),
    RecipeDecl("pack.top", "resource.stickers", "stickers", (),
               "表情包画廊、热度卡、个人最爱；图片加载失败仍保留统计。", "图片链接来自导出，可能失效；没有链接时不能凭 MD5 还原图片。"),
)})
