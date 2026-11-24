# 主题开发套件

在编码 Agent 中打开仓库后，说「我想做一个报告模板」即可开始。Agent 会从 [仓库指引](../../AGENTS.md) 进入创作流程，根据你的想法给方向、做预览，再完成验证和交付。也可以在下面查看当前格式和命令，直接动手。

- [AGENT.md](AGENT.md)：从构思、样张和反馈到验收交付的工作流程。
- [RECIPES.md](RECIPES.md)：共享指标、全部配方、图形案例和解释边界。
- [GUIDE.md](GUIDE.md)：创建、预览、验证、发布的操作指南。
- [CONTRACT.md](CONTRACT.md)：清单、Plan、Scene、数据与舞台接口。
- [PROMPT.md](PROMPT.md)：给需要手动指定仓库指引的 Agent 使用的开场指令。
- [QUESTIONING.md](QUESTIONING.md)：何时需要澄清，以及如何避免反复询问。
- [DESIGN-NOTES.example.md](DESIGN-NOTES.example.md)：设计与验收记录样例。
- `starter/`：最小可运行主题，演示群聊/个人版式、固定组合、具名绑定与上下行槽。
- `dataset/`：合成的原始导出和 Analysis；不含真实群聊。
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

合成样例由 `python templates/_toolkit/dataset/make_corpus.py --analysis` 重建。它用于验证结构和显示，不用于判断现实群聊的行为规律。真实数据只放在忽略的本机输出目录；不提交报告、截图或带真实内容的目录导出。
