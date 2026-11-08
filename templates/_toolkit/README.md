# 模板工具箱

模板与编辑器的全部产品规则以 [REPORT-TEMPLATE-EDITOR-STANDARD.md](../../../docs/REPORT-TEMPLATE-EDITOR-STANDARD.md) 为准，动效与分段的细节以 [CONTRACT-MOTION-V4.md](../../../docs/CONTRACT-MOTION-V4.md) 为准。这里放的不是规则，是一套能让人（或 agent）从零做完一份主题的开工具材：入口手册、提问手册、速查规则、给 AI 的开场词、记录样例和一份合成数据。

这个目录是只读的。别在这里改东西，也别在这里写你的主题。

## 目录里有什么

做完这一步的标志：你知道哪一份该先读，哪一份是卡住的时候才翻。

```text
templates/_toolkit/
├─ AGENT.md                    唯一开工入口：八步做完一整份主题
├─ QUESTIONING.md              多轮提问手册：五轮，每轮一套现成问题
├─ GUIDE.md                    作者规则速查：九条，写代码时抬头看
├─ PROMPT.md                   把同一套要求交给别的 AI 时的开场词
├─ DESIGN-NOTES.example.md     设计记录样例，照着填写
├─ README.md                   本文件
└─ dataset/                    合成语料与报告样例
   ├─ make_corpus.py           合成语料生成器
   ├─ corpus.json              合成群聊输入
   └─ report.json              跑完流水线后的报告
```

## 这六份怎么配合

做完这一步的标志：你不再把六份都读一遍才开始，而是知道第一份读哪、剩下五份什么时候翻。

`AGENT.md` 是唯一入口。它给出一条固定的八步路线：摆参考、问清细节、出图对比、搭骨架、写模块、写动效、自检、发布。第一次做主题，从它开始，别从 GUIDE 开始。

`QUESTIONING.md` 是 AGENT.md 第二步的展开。它把「问用户」拆成五个维度，每个维度下面有十几条能直接照抄的问题。真正决定这份主题好不好看的，是这一步，不是代码。

`GUIDE.md` 是速查。九条规则压缩在一页里，写 `renderers.js` 的时候放在旁边，比翻标准快。它和标准的冲突以标准为准。

`PROMPT.md` 用在你把活交给另一个 AI 的时候。它只负责把要求说清楚、把该问的问题问出来，不替代 AGENT.md 的流程。

`DESIGN-NOTES.example.md` 是记录样例。三个关键决定、放弃了什么、还不满意的地方 —— 这些记下来，返工能省一大半。

`dataset/` 是数据。见下面「关于合成数据」。

## 从零写一份主题

做完这一步的标志：`templates/_workshop/<id>/` 里有一份能渲染出来的最小主题，`check` 是 OK。

```bash
# 以下命令都在 repo/ 下执行
python tools/theme.py list                       # 看看现在有哪些工作区主题和正式主题
python tools/theme.py new my-theme                # 内置脚手架：两份模块、一份两屏版式，最小可跑
python tools/theme.py new my-theme --from ring    # 或者照抄一份现役主题来改
python tools/theme.py check my-theme              # 声明层面的自检，看到 OK 再往下
```

`new` 会生成 `manifest.json`、`index.html`、`style.css`、`renderers.js`、`variants/README.md`、`.devlog/DECISIONS.md`、`.devlog/ROUNDS.md` 和 `shots/`，同时在 `templates/_workshop/refs/<id>/README.md` 写一份「这里放什么」的说明。`--from <id>` 抄的是另一份主题的 `entry` 声明文件，并把 `id` / `name` 换成新的、`default` 强制改成 `false`（照抄 ring 时尤其重要，两份都标默认就变成按目录序挑了）。

工作区是 `templates/_workshop/`，参考图丢进 `templates/_workshop/refs/<id>/`，正式主题 `templates/<id>/` 只由 `publish` 写。这三条产线是分开的：手册只读、工作区可写、正式目录不手改。

完整八步见 [AGENT.md](./AGENT.md)。

## 关于合成数据

做完这一步的标志：你能在没有真实报告的情况下，看到「数据长什么样、画出来什么效果」。

`dataset/` 里的语料全部由脚本现造，不含任何真实群聊内容：

```bash
# 在 repo/ 下
python templates/_toolkit/dataset/make_corpus.py            # 只造 corpus.json
python templates/_toolkit/dataset/make_corpus.py --report   # 再跑一遍流水线出 report.json
```

生成器用固定种子，改动种子等于换一份数据，覆盖率读数也会跟着变。`report.json` 的形状就是 `app/render/layout.py` 消费的 `items`（207 个分析项）与 `order`，字段含义见 [DATA-CATALOG.md](../../../docs/DATA-CATALOG.md)。

合成数据只用于视觉检查：它能证明「这一屏画得出来」，不能证明数据分布、隐私处理或统计口径。那些由 [DATA-CATALOG.md](../../../docs/DATA-CATALOG.md) 与 [EMOJI-PAYLOAD.md](../../../docs/EMOJI-PAYLOAD.md) 负责。

## 验收

做完这一步的标志：`check` 是 0 错误，`render` 出过真实数据的一屏，`shoot` 的图你自己看过。

声明层面的自检跑这两个里的任意一个，`theme.py check` 对工作区主题更顺手：

```bash
python tools/theme.py check my-theme
python tools/check_theme.py
```

`check_theme.py` 做静态结构、`entry`/`assets` 文件存在性、已删除字段的检查，并真的跑一遍 `layout.build()`，把 `issues` 原样报出来。它不判断设计好坏，也不代替真机上看一眼。

要出图就用 `render`（纯 HTML，不需要浏览器）或 `shoot`（PNG）：

```bash
python tools/theme.py render my-theme            # 默认出 1,2,3 屏；--pages 5 只看第 5 屏
python tools/theme.py shoot my-theme --pages 1,3 # PNG 落在 templates/_workshop/my-theme/shots/
```

`shoot` 的**画布尺寸由清单的 `page.width` / `page.height` 决定**，命令行上没有 `--width` / `--height` —— 主题的版心是它自己的事，出图不该和渲染尺寸不一致。截多屏用 `--pages`，像素倍率用 `--scale`（默认 2），整页长图加 `--full`。

模板与编辑器的完整验收口径见统一标准第 7 节：模板 15 条、编辑器 11 条。AGENT.md 第七步把和你有关的那些挑出来了。

## 这份手册本身怎么改

做这一步的标志：你改的是标准，而不是手册。

`AGENT.md`、`QUESTIONING.md`、`GUIDE.md`、`PROMPT.md` 都是只读手册。发现手册和标准对不上，先确认标准是不是真的改了；要改就四份一起改，别只改一份 —— 一份和标准脱节的手册比没有手册更容易把人带错。
