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
    MetricDecl("resource.stickers", "resource_facts", "次", "按图片 MD5 识别表情包，累计发送次数、参与成员和首次时间"),
)})
