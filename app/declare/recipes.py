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
    RecipeDecl("pack.top", "resource.stickers", "sticker:top", (),
               "表情包画廊、热度卡、个人最爱；图片加载失败仍保留统计。", "图片链接来自导出，可能失效；没有链接时不能凭 MD5 还原图片。"),
    *(RecipeDecl("pack." + operation, "resource.stickers", "sticker:" + operation,
                 explanation=explanation, boundary=boundary) for operation, explanation, boundary in (
        ("count", "按人累计发送次数，可与库存卡组合呈现。", "每次资源出现计一次，不等同于含表情包消息数。"),
        ("inventory", "全群发送次数、不同图片、使用人数和复用图片概览。", "按 MD5 去重，缺少标识的图片不计入库存。"),
        ("people", "每位成员使用过的不同图片数，可与发送次数对照。", "仅观察到的使用库存，不代表设备收藏。"),
        ("solo", "只被一名成员使用的图片库存。", "所选报告范围内独占，不推断图片来源或版权。"),
        ("density", "个人表情包出现次数与消息条数对照。", "一条消息可以出现多张表情包，比例可能超过 100%。"),
        ("favorite", "个人反复使用的那张图片和展示门槛。", "门槛只决定默认展示，不改变已计算的次数。"),
        ("timeline", "每月发送次数与全群首次出现的图片数。", "个人新增指本人用过且全群首次出现于该月的图片。"),
        ("space", "累计发送体积与去重库存体积对照。", "缺少体积的图片不计入体积分布，不代表零字节。"),
    )),
    RecipeDecl("pack.spread", "resource.stickerSpread", "sticker-spread", (("max_hours", 720),),
               "传播搭档和个人带动记录共用每张图的首位跟用事件。", "观察到的先后使用不能证明真实传播或因果关系。"),
    *(RecipeDecl("media." + operation, "resource.media", "media:" + operation,
                 explanation=explanation, boundary=boundary) for operation, explanation, boundary in (
        ("hotImage", "重复图片热度和个人最常发送图片。", "群级展示至少出现两次的图片，个人保留自己的最常用。"),
        ("space", "成员资源体积与全群类型构成。", "仅统计导出提供的体积字段。"),
        ("cards", "分享卡片按平台分类，个人展示主要分享平台。", "平台由域名提示识别，不代表来源应用的精确识别。"),
        ("links", "卡片和资源地址的域名分布。", "同一消息的多个链接分别计数，不是唯一消息数。"),
        ("biggest", "全群及个人最大图片纪录。", "缺少有效体积时不产生最大值。"),
        ("dedup", "图片发送次数与 MD5 去重数量对照。", "沿用图片总数减已知 MD5 种数口径；缺 MD5 时不能当作真实重复率。"),
        ("shareTitles", "卡片标题频次，可作分享墙。", "相同标题不一定指向同一内容。"),
        ("spaceTrend", "按自然年月累计体积与个人峰值月。", "年月不合并，缺资源体积不代表没有分享。"),
        ("fileTypes", "资源扩展名分类和个人主要类型。", "按文件名推断，不验证实际文件内容。"),
        ("imageCount", "个人普通图片发送量与全群去重概览。", "个人普通图片计数和全群 image 资源总数范围不同，保留原口径。"),
        ("fileSize", "每位成员最大文件纪录。", "只取 file 类型且提供正数体积的资源。"),
    )),
    *(RecipeDecl("life." + operation, "activity.calendar", "calendar:" + operation,
                 (("start_day", "@start_day"), ("end_day", "@end_day")),
                 explanation, boundary) for operation, explanation, boundary in (
        ("curve", "逐日消息与七日均线，个人展示自己的单日峰值。", "零值只表示报告范围内无记录。"),
        ("activePeople", "每天开口人数，个人展示点亮了多少天。", "开口人数不等于全群成员数。"),
        ("concentration", "每日头部 20% 的消息份额，个人展示自己活跃日的平均份额。", "群级只取当天至少 10 条；个人不使用这个群级筛选。"),
        ("span", "按个人首末发言跨度分桶，个人页保留起止日期。", "首次观测不是入群时间，跨度不是连续活跃天数。"),
        ("halfLife", "成员末次发言距报告终点的天数分布。", "沉默不能证明退群；名称不代表真正的统计半衰期。"),
        ("monthlyPeople", "逐月开口人数，个人展示跨越的活跃月份数。", "只计观察到的活跃月份，不判断导出完整。"),
    )),
    *(RecipeDecl("life." + operation, "activity.silence", "silence:" + operation,
                 (("seconds", "$threshold.life.silence_seconds"),), explanation, boundary)
      for operation, explanation, boundary in (
          ("silence", "群级最长消息间隔与个人最长间隔纪录。", "群级沉默阈值独立；个人间隔不套用群级阈值。"),
          ("revival", "沉默后的首位开口者、次数和累计沉默时长。", "只表示相邻消息先后，不代表此人引发了后续讨论。"),
      )),
    RecipeDecl("time.rhythm", "activity.rhythm", "rhythm", (), "作息标签、类型分布与个人小时曲线可以配合展示。", "五种类型来自人工原型，不是学习出的分类，也不代表真实睡眠或人格。"),
    RecipeDecl("time.weekend", "activity.weekendOffset", "weekend", (), "对照个人与全群周末消息份额。", "没有按周末和平日的天数归一化，不代表每天的聊天强度。"),
    RecipeDecl("time.lunch", "activity.hourContrast", "lunch", (("focus", (12,13)), ("baseline", (10,11,14,15))), "午间与前后时段的热度对照。", "这是发消息量的对照，不能据此证明是否午休。"),
)})


def validate_recipes():
    """Reject missing sources or unbound arguments before any analysis starts."""
    from .metrics import METRICS
    from .registry import ITEMS_BY_ID
    from .sources import effective_keys, source_order

    for recipe in RECIPES.values():
        item, metric = ITEMS_BY_ID[recipe.id], METRICS[recipe.metric]
        arguments = dict(recipe.arguments)
        if len(arguments) != len(recipe.arguments) or set(arguments) != set(metric.parameters):
            raise ValueError("Recipe metric argument mismatch: " + recipe.id)
        if metric.dataset not in source_order(item.sources):
            raise ValueError("Recipe dataset is not declared: " + recipe.id)
        keys = effective_keys(item)
        for value in arguments.values():
            if isinstance(value, str) and value.startswith("$") and value[1:] not in keys:
                raise ValueError("Recipe parameter is not declared: " + recipe.id)
            if isinstance(value, str) and value.startswith("@") and value not in ("@start_day", "@end_day"):
                raise ValueError("Unknown report scope argument: " + recipe.id)
