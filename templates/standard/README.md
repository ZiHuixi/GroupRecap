# 标准主题

以清晰、轻松的手机阅读为主，作为项目的默认报告和主题能力参考。默认按概览、时间、成员、语言、表情、变化、说明编排；全部分析输出可在编辑器选用。

## 适配结构

- `adaptations.js`：逐个具名输出的标题、含义、领域、展示类型、额外字段及格式规则。每个输出有专用整屏模块，适合紧凑呈现的输出另有半屏/三分屏。
- `charts.js`：交互绘图与触屏选择，只消费已拼装 payload。小时节律、时间曲线、横条排行、分桶、环形组成、关系网/矩阵、热力、词频块、个人分布、双向对等、组合和前后变化分别适配。
- `renderers.js`：Scene、槽位、封面/概览/章节/结尾、文本纪录和质量提示；图表不适用时保留语义与额外信息。
- `style.css`：手机与桌面的同一阅读顺序、行槽、滚动详情、减少动画与舞台样式。
- `manifest.json`：精确的输出绑定、默认版式、可选组、展示操作和选项。

可复用绘图机制，但不同数据不强行使用一种图形：双向量不是单个百分比榜单，混合单位的变化不共享数轴，连续缺值不补零，非可加数据不做成分图。

## 能力参考

默认版式之外，编辑器可选全部具名输出、两行/三行槽、固定多输入概览、章节、选项演示与动效演示组。`capabilities` 演示七种选项；`effects` 组演示嵌套组、空槽与同分段跨屏元素。头像由舞台返回内联资源；缺失时使用首字占位。

```powershell
python tools/theme.py coverage standard --require-all
python tools/theme.py render standard
python tools/theme.py render standard --all-modules
python tools/theme.py verify standard --all-modules
python tools/theme.py shoot standard --pages 4,11,13,19
```

共享 ECharts 包由项目构建并随 HTML 内联，来源和许可在 `../_shared/CHARTS-NOTICES.txt`。用户打开导出的 HTML 无需联网。离屏图表释放资源，返回时恢复；交互只改变呈现，不修改分析事实。

默认版式的标题和引导文案保存在组内实例 options 中，模块库保持直接的数据标题。作者可以只改讲述与排版，不影响通用模块的准确性。

关键点按回归：`python tools/check_standard_interactions.py`，覆盖时钟、配对、关系图、组成、词频、指标切换、群聊原话和个人分布选择；并检查离线请求与图表恢复。
