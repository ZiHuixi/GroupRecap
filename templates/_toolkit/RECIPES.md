# 数据、指标与解读配方

主题仍通过 `source` 和 `inputs` 读取具名输出，群聊与个人模块使用同一编排系统。新增图形、文字或组合模块，不必新增分析算法。不要在主题里扫描聊天记录。

先运行：

```powershell
python tools/theme.py catalog --item time.hour,time.night,time.early,time.month,social.repeatFaction,cross.repeatNet,pack.top --out tools/out/recipe-catalog.json
```

目录里的 `metrics` 给出可复用指标的公式、数据集和参数。每个已迁移项目的 `recipe` 给出指标引用、操作、参数绑定、解读案例和解释边界；`outputs` 给出具名输出、字段和真实的合成预览。`recipe: null` 表示该项还使用专门计算器，不能据名称猜它已与其他项统一公式。

| 共享事实 | 指标 | 当前配方 | 可参考的呈现 |
|---|---|---|---|
| 成员 × 小时消息计数 | `activity.hourShare` | `time.night`、`time.early` | 占比榜、昼夜比例卡、个人与全群对照 |
| 成员 × 小时/日期消息计数 | `activity.distribution` | `time.hour`、`time.weekday`、`time.month` | 小时钟盘、一周热度条、连续年月折线 |
| 复读事件参与者 | `repeat.coParticipation` | `social.repeatFaction`、`cross.repeatNet` | 两人搭档卡、关系网络；节点与边含义不同 |
| 表情包资源及 MD5 | `resource.stickers` | 除传播外的全部 9 个表情包配方 | 图片画廊、库存、热度榜、个人最爱、月趋势、体积 |
| 表情包的首次与跟用事件 | `resource.stickerSpread` | `pack.spread` | 传播搭档、个人带动记录 |
| 图片、文件、卡片与资源 URL | `resource.media` | 全部 11 个媒体配方 | 图片墙、平台构成、扩展名、最大资源、月度空间账单 |
| 成员 × 日期计数及报告起止日 | `activity.calendar` | 6 个生命周期配方 | 日历、七日均线、每日人数、集中度、跨度、距离末次发言 |
| 相邻消息时间与发送者 | `activity.silence` | `life.silence`、`life.revival` | 最长沉默纪录、首位开口者与个人纪录 |
| 小时与星期消息向量 | `activity.rhythm`、`activity.weekendOffset`、`activity.hourContrast` | `time.rhythm`、`time.weekend`、`time.lunch` | 作息原型、周末偏移、午间对照 |

例如，主题可以同时声明两个模块，都接受 `time.hour::main`：一个画圆形时钟，一个画横向折线；也可以用 `inputs` 将小时分布、夜间占比和消息数放进同一个故事模块。这些是呈现方式，无需再添加一份统计计算。

占比结果额外保留 `numerator / denominator`，可在读者点开时解释具体条数。`n / minN / state` 仍是判断样本是否足够的依据；隐藏榜单上的成员不改变指标分母或真实名次。数据校对引发重新分析后，指标随报告统一范围改变。

月度分布使用 `YYYY-MM`，保留跨年边界，首末观测月之间无记录的月份为 0。个人 `bins` 与 `labels` 一一对应。数据为 0 只表示导出范围内无记录；不要据此声称导出完整。月环比仍执行独立的起始月纳入规则。

`pack.top` 的 `imageUrl` 来自导出中的 HTTP(S) 图片地址。使用 `<img loading="lazy" referrerpolicy="no-referrer">`，不下载图片或将远程图转为 base64。缺失或失效时提供可读的占位，并保留次数；可点按放大。隐私发布会删除可能包含身份、文件或时间信息的远程媒体链接，主题不得根据 MD5 或账号自行重建。

这些接口已经用于标准主题。图表、文案、个人入口与交互写在主题中；公式和成员/时间范围写在引擎中。当前 39 个配方切换到声明式执行，其余 164 项仍走专门计算器。全量 catalog 的 `migration` 给出实时总数和各域进度；不要根据文档里的固定数字推测未来状态。

配方参数中的 `$参数名` 引用本项设置，`@start_day`、`@end_day` 绑定报告统一日期范围。样本门槛仍按项独立；例如只调整表情包最爱展示门槛，不重建库存指标。不要在主题中解释或执行这些绑定语法，主题继续读取 `outputs` 中的已计算值。

口径提示：`pack.density` 是资源出现次数除以个人消息条数，一条消息有多张图时可超过 100%；`media.dedup` 沿用图片总数减已知 MD5 种数的算法，缺 MD5 时不能包装成精确重复率；`pack.people` 是观察到的使用库存，不是设备收藏数。作息类型来自人工参考曲线，不能推断人格和真实睡眠。每项的 `recipe.boundary` 提供更具体的限制。
