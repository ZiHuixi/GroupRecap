# 报告模板

模板通过当前 Analysis 视图与 Scene 渲染报告，不读取原始聊天导出，也不读取报告、候选或个人统计文件。结构和业务约束见 [架构文档](../../docs/ARCHITECTURE.md)。

- `ring/`：现役模板“年轮”。
- `_shared/`：文本与数值工具、十二个原语渲染器、翻页舞台。
- `_toolkit/`：作者手册、合成数据与设计记录样例。
- `_workshop/`：本机开发草稿，不进入运行时模板列表与发行包。

每个模板有清单、入口 HTML、样式、渲染脚本与静态资源。清单只维护一套当前结构。数据源统一写为 `itemId::outputId`；模块通过 `inputs`、`accepts` 和 `slots` 声明能力，使用 `tier` 指定 full/half/third 档位。

```powershell
python tools/check_theme.py
python tools/preview.py --analysis templates/_toolkit/dataset/analysis.json
```

模板的预览、编辑器和 HTML 导出共用同一拼装及交付逻辑。具体写法见 [_toolkit/GUIDE.md](_toolkit/GUIDE.md)。
