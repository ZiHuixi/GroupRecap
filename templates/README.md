# 报告主题

`standard/` 是默认主题“标准”：白底、蓝绿配色、按数据含义选择图形，默认是一份经过编排的报告；其余分析输出和紧凑模块在编辑器中选择。它也是主题开发的完整参考。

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
