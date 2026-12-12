# 主题开发套件

在编码 Agent 中打开仓库后，说「我想做一个报告模板」即可开始。Agent 会从 [仓库指引](../../AGENTS.md) 进入创作流程，先和你挖掘想法与参考，再做可交互样张、逐屏规划、完成默认报告并验收发布。

- [AGENT.md](AGENT.md)：从构思、样张和反馈到验收交付的工作流程。
- 核心风格锚点、逐屏高度分配、长短屏样张和真机验收。 [屏高适配规范](RESPONSIVE.md)
- [DESIGN-RECORD.md](DESIGN-RECORD.md)：新草稿自动带上的设计记录与默认版式逐屏表。
- [RECIPES.md](RECIPES.md)：共享指标、全部配方、图形案例和解释边界。
- [GUIDE.md](GUIDE.md)：创建、预览、验证、发布的操作指南。
- [CONTRACT.md](CONTRACT.md)：清单、Plan、Scene、数据与舞台接口。
- [AI.md](AI.md)：AI 槽位、文案和外部生成契约。
- [READER-UI.md](READER-UI.md) 规定群员选择、PNG 海报规格与发布验收。
- `starter/` 接入共享阅读容器，并演示群聊/个人版式、具名绑定、上下行槽、群员选择及海报预览和保存。
- `dataset/`：参考两个群的汇总统计生成的合成语料、Analysis 和合成头像。
- [../standard/README.md](../standard/README.md)：完整样板主题的适配与交互说明。

快速开始（在仓库根运行）：

```powershell
python tools/theme.py new example --name 示例主题
python tools/theme.py catalog --item time.hour,social.balance --out tools/out/reference.json
python tools/theme.py check example --draft
python tools/theme.py render example --draft --out tools/out/example-group.html
python tools/theme.py render example --draft --scope person --out tools/out/example-person.html
python tools/theme.py verify example --draft --editor --all-modules --out tools/out/example-group-verification.json
python tools/theme.py verify example --draft --scope person --editor --all-modules --out tools/out/example-person-verification.json
python tools/theme.py export example --draft --out tools/out/example-site.zip
python tools/theme.py publish example
```

`verify / shoot / publish` 需要 Python Playwright 和 Chromium 或本机 Chrome；未安装时可运行 `python -m pip install playwright`、`python -m playwright install chromium`。也可用 `--browser "C:/Program Files/Google/Chrome/Application/chrome.exe"` 指定已安装浏览器。发布会重验待安装文件，失败时保留草稿与既有主题。渲染和静态检查不需要浏览器。

「今晚谁带球 🏸」是开发套件和应用只读示例共用的虚构羽毛球群。需要补充样例时，编辑 `dataset/corpus.json` 中的合成对话和对应的合成消息元素，再运行 `python templates/_toolkit/dataset/make_corpus.py --analysis` 重新计算 Analysis。适合在原有上下文中补足素材，保留真实群聊也会出现的空项和样本不足。使用默认样例渲染时会自动加载随包头像和表情图。它用于验证结构和显示，不用于判断现实群聊的行为规律。真实数据只放在忽略的本机输出目录；不提交报告、截图或带真实内容的目录导出。
