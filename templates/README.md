# 报告主题

| 内置主题 | 风格与内容 |
| --- | --- |
| [群聊纪事（standard）](standard/README.md) | 默认主题，用白底、蓝色重点、头像地图和图表组织群聊回顾。提供群聊与个人版式，也是主题开发的完整参考。 |
| [表情现场（emoji-pop）](emoji-pop/) | 用立体 Emoji、彩色图表和群友名片组织群聊与个人报告。 |

两套主题均提供群聊和个人 PNG 海报。默认报告已编排，可以在编辑器为两种视角继续添加或调整模块。[合成样例效果图](../README.md#内置主题)

- `_shared/`：文本工具、十二个原语的基础绘制、翻页舞台，以及离线 ECharts 图表包。
- `_toolkit/`：作者入口、当前契约、可运行脚手架和合成数据。
- `_workshop/`：本机草稿和参考材料，不进入运行时主题列表与发行包。

主题只消费应用提供的 Analysis 展示数据与 Scene，不读取原始导出，不重新计算业务指标。数据源写成 `itemId::outputId`；清单通过 `inputs / accepts / slots` 声明能力，`tier` 指定整屏、半屏、三分屏。

作者从 [_toolkit/README.md](_toolkit/README.md) 开始；agent 先读 [_toolkit/AGENT.md](_toolkit/AGENT.md)。开发工具、编辑器预览和 HTML 导出共用应用的拼装与交付逻辑。

```powershell
python tools/theme.py check standard
python tools/theme.py coverage standard --require-all
python tools/theme.py render standard
```

图表使用 Apache ECharts，构建来源和许可证见 [_shared/CHARTS-NOTICES.txt](_shared/CHARTS-NOTICES.txt)；运行及离线报告不连接 CDN。
