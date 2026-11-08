# 报告模板目录

此目录存放报告模板（主题）及共享渲染资源。模板与编辑器的产品和数据规则见 [统一标准](../../docs/REPORT-TEMPLATE-EDITOR-STANDARD.md)；该文档是唯一标准，模板实现、编辑器与校验器都应按它演进。动效与分段的细节以 [主题契约 v4](../../docs/CONTRACT-MOTION-V4.md) 为例证口径。

## 要动手做一份主题，先读这一份

做一份主题的入口是 [templates/_toolkit/AGENT.md](_toolkit/AGENT.md)。它给出一条固定的八步路线：摆参考、问清细节、出图对比、搭骨架、写模块、写动效、自检、发布。第一次做主题就从它开始，不要从任何一个具体主题目录开始模仿 —— `ring/` 是成品，不是教程。

配套的两份：卡住的时候翻 [GUIDE.md](_toolkit/GUIDE.md)（九条作者规则速查），要问用户细节的时候翻 [QUESTIONING.md](_toolkit/QUESTIONING.md)（五轮、每轮一套现成问题）。这三份都是只读手册，不要改。

三件事先说清楚，免得走错门：

- `templates/_toolkit/` 是只读套件。手册、规则、合成数据都在里面，改它等于改所有人的规矩。
- `templates/_workshop/` 是工作区。你的主题在 `templates/_workshop/<id>/` 里写、改、反复渲染；参考图丢进 `templates/_workshop/refs/<id>/`，agent 只读不删。
- `templates/<id>/` 是正式主题，只由 `python tools/theme.py publish <id>` 写。直接手改这里的东西，下次发布会把它覆盖掉。

## 当前目录

- `ring/` —— 现役主题「年轮」，默认主题，也是唯一一份完整主题。它按 v4 契约迁移过：`motions` 是对象、`defaultMotion` 显式声明；`groups.*.motion` 两种写法都用了 —— 多数组是字符串简写（如 `"rise"`），`voice` 组用的是对象形式 `{"name": "rise", "sequence": [...], "params": {"duration": 620, "stagger": 80}}`，演示逐屏动效序列与参数透传；`voice` 组还示范了 `data-share` 跨屏接力。
- `_shared/` —— 三件共享层，主题在入口 HTML 里按固定顺序引用：`util.js` → `primitives.js` → `stage.js`。`stage.js` 是视觉中立的舞台运行时（状态类、翻页事件、跨屏测量），不含任何「长什么样」的决定。这三件是所有主题共用的，改一处会影响全部主题。
- `_toolkit/` —— 作者工具：开工手册（[AGENT.md](_toolkit/AGENT.md)）、提问手册（[QUESTIONING.md](_toolkit/QUESTIONING.md)）、规则速查（[GUIDE.md](_toolkit/GUIDE.md)）、AI 提示词、设计记录样例和合成语料。
- `_workshop/` —— 工作区，`theme.py new` 在这里生成主题骨架，`refs/` 下按 id 收参考文件。不进 Git 的主题产物都在这里。
- `_workshop/refs/<id>/` —— 用户投参考图、参考文案、喜欢的截图的地方。agent 只读，不删不改。

## 写一份新主题

完整流程见 [AGENT.md](_toolkit/AGENT.md)，这里只留最短的骨架和几条容易踩的坑。

1. 先读统一标准 §6（声明示例、清单字段、素材与版面树、渲染器接口）和 §3.7（动效设计）。
2. 用 `python tools/theme.py new <id>` 起一份能跑的最小主题（想照抄现役主题就加 `--from ring`），别从空目录开始。
3. 目录里至少要有一份 `manifest.json`；入口 HTML、样式、脚本的文件名由清单的 `entry` 决定——不写 `entry` 时平台按缺省名 `index.html` / `style.css` / `renderers.js` 找文件。**`entry` 声明即生效**：`styles` 里的每一份都会按顺序拼接进样式槽、`scripts` 里的每一份都会按顺序拼接进脚本槽，可以放心拆成多个文件。`data.js` 与 `layout.js` 由平台注入，不要放进目录、也不要在别处另存一份。
4. 入口 HTML 的四个槽位锚点与启动块位置固定，`_shared/` 的引用顺序固定 —— 平台靠它们做单文件打包。锚点里写的文件名只是槽位名，不限制文件数量。
5. 清单 `assets` 声明即生效：平台把声明的文件读成 `data:` URI 内联进成品，入口 HTML 的 `src`/`href` 与样式里的 `url(...)` 若指向它们会被自动替换；单件上限 8 MB。主题目录不对外静态服务，所以资源必须走 `assets` 声明，不能指望相对路径在成品里还能取到。示例见 `ring/`：`style.css` 的 `body::after` 引 `assets/grain.png`，清单里对应一条 `{"id": "grain", "path": "assets/grain.png"}`。
6. 声明完跑 `python tools/theme.py check <id>`（或 `python tools/check_theme.py`）：它做静态结构、`entry`/`assets` 文件存在性、旧字段检查，并真的跑一遍 `layout.build()`，把 `issues` 原样报出来。**0 错误之前不要 publish。**
7. 用 `python tools/theme.py render <id>` 看 HTML、`shoot <id> --pages 1,3` 出 PNG（画布尺寸取自清单 `page`，多张图会拼对比图）。想在报告里看到效果，用编辑器的内容库和画布分别预览一遍：预览与画布必须是同一套渲染逻辑。
8. 确认没问题再 `python tools/theme.py publish <id>`，然后 `python tools/preview.py --theme <id>` 出图复核。
