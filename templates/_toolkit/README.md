# 主题开发套件

这个目录提供当前程序可直接使用的作者工具。无需读取仓库外的设计文档，也不需要另一套报告格式。

- [AGENT.md](AGENT.md)：交给 agent 的工作入口和验收流程。
- [RECIPES.md](RECIPES.md)：共享指标、全部配方、图形案例和解释边界。
- [GUIDE.md](GUIDE.md)：创建、预览、验证、发布的操作指南。
- [CONTRACT.md](CONTRACT.md)：清单、Plan、Scene、数据与舞台接口。
- [PROMPT.md](PROMPT.md)：可复制给 agent 的任务说明。
- [QUESTIONING.md](QUESTIONING.md)：何时需要澄清，以及如何避免反复询问。
- [DESIGN-NOTES.example.md](DESIGN-NOTES.example.md)：设计与验收记录样例。
- `starter/`：最小可运行主题，演示群聊/个人版式、固定组合、具名绑定与上下行槽。
- `dataset/`：合成的原始导出和 Analysis；不含真实群聊。
- [../standard/README.md](../standard/README.md)：完整样板主题的适配与交互说明。

快速开始（在仓库根运行）：

```powershell
python tools/theme.py new example --name 示例主题
python tools/theme.py catalog --item time.hour,social.balance --out tools/out/reference.json
python tools/theme.py check example
python tools/theme.py render example
python tools/theme.py verify example
python tools/theme.py verify example --scope person
python tools/theme.py export example --out tools/out/example-site.zip
python tools/theme.py publish example
```

`verify / shoot` 需要 Python Playwright 和 Chromium 或本机 Chrome；未安装时可运行 `pip install playwright`、`python -m playwright install chromium`。也可用 `--browser "C:/Program Files/Google/Chrome/Application/chrome.exe"` 指定已安装浏览器。渲染和静态检查不需要浏览器。

合成样例由 `python templates/_toolkit/dataset/make_corpus.py --analysis` 重建。它用于验证结构和显示，不用于判断现实群聊的行为规律。真实数据只放在忽略的本机输出目录；不提交报告、截图或带真实内容的目录导出。
