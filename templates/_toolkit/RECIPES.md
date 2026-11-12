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
| 表情包资源及 MD5 | `resource.stickers` | `pack.top` | 图片画廊、热度榜、个人最爱 |

例如，主题可以同时声明两个模块，都接受 `time.hour::main`：一个画圆形时钟，一个画横向折线；也可以用 `inputs` 将小时分布、夜间占比和消息数放进同一个故事模块。这些是呈现方式，无需再添加一份统计计算。

占比结果额外保留 `numerator / denominator`，可在读者点开时解释具体条数。`n / minN / state` 仍是判断样本是否足够的依据；隐藏榜单上的成员不改变指标分母或真实名次。数据校对引发重新分析后，指标随报告统一范围改变。

月度分布使用 `YYYY-MM`，保留跨年边界，首末观测月之间无记录的月份为 0。个人 `bins` 与 `labels` 一一对应。数据为 0 只表示导出范围内无记录；不要据此声称导出完整。月环比仍执行独立的起始月纳入规则。

`pack.top` 的 `imageUrl` 来自导出中的 HTTP(S) 图片地址。使用 `<img loading="lazy" referrerpolicy="no-referrer">`，不下载图片或将远程图转为 base64。缺失或失效时提供可读的占位，并保留次数；可点按放大。隐私发布会删除可能包含身份、文件或时间信息的远程媒体链接，主题不得根据 MD5 或账号自行重建。

这些接口已经用于标准主题。图表、文案、个人入口与交互写在主题中；公式和成员/时间范围写在引擎中。当前只有表中 8 个配方切换到声明式执行，其余项目仍走专门计算器，后续按事实家族迁移。
