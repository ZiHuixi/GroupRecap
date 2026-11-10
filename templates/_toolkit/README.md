# 模板作者工具箱

当前契约见 [架构文档](../../../docs/ARCHITECTURE.md)，示例实现见 `../ring/`。

- [GUIDE.md](GUIDE.md)：清单、数据源、版面、动效与渲染规则。
- [AGENT.md](AGENT.md)：从参考、设计到发布的工作步骤。
- [QUESTIONING.md](QUESTIONING.md)：设计需求访谈参考。
- [PROMPT.md](PROMPT.md)：可复用的作者任务说明。
- `dataset/corpus.json`：合成原始导出，无真实群聊数据。
- `dataset/analysis.json`：由同一度量引擎生成的 Analysis。

重建示例：`python templates/_toolkit/dataset/make_corpus.py --analysis`。不要用合成数据分布判断实际群聊规律。

作者在 `templates/_workshop/<id>/` 创作，通过检查后发布到 `templates/<id>/`。工作区不进入模板列表，发行包也不复制它。
