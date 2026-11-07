# 主题设计规范（一册够用版）

> 这份文件是 **写给做主题的人的**。它不是契约的替代品 ——
> 契约（[`docs/THEME-CONTRACT.md`](../../../docs/THEME-CONTRACT.md)）是「系统怎么实现的」，
> 这里只讲「你要做出什么，以及怎么算做对了」。
>
> 配套：[模板任务书](../../../theme-kit/docs/模板任务书.md)（四轮访谈流程）·
> [校验器](../../tools/check_theme.py) · [离线预览](../../tools/preview.py)。

---

## 0. 三十秒版本

一份主题 = `templates/<id>/` 下的四个文件：

| 文件 | 你写什么 | 篇幅参考 |
|---|---|---|
| `manifest.json` | 声明：这个主题有哪些模块、哪些背景、怎么排成默认版式 | 400–1000 行 |
| `index.html` | 骨架。四个锚点各出现**恰好一次**，其余随便 | 20–40 行 |
| `style.css` | 外观。全部视觉决定都在这里 | 600–900 行 |
| `app.js` | 特有画法。能走 12 原语的就别自己画 | 300–600 行 |

三份现成参照：`min`（17 行 CSS，验证下限）、`ring`（暖金年轮，37 屏）、`grid`（冷色方格，25 屏）。

---

## 1. 你要做的第一个决定：气质

风格不是「加点渐变色」。先回答四个问题，答案会决定后面所有的取舍：

1. **这是给谁看的？** 群友自己回味的（亲昵、有梗）／发到群里的（好认、好截图）／存档的（耐看、信息密度高）
2. **像什么实物？** 年轮 / 报纸 / 票据 / 仪表盘 / 相册 / 手账 —— **选一个，别混**
3. **主色是什么？** 一个主色 + 一个副色，够了。三色以上就会花
4. **密度多高？** 一屏一块（呼吸感）／一屏两三块（信息量）—— 这决定你写多少 half / third 模块

四个答案写进 `DESIGN-NOTES.md`，再开始动手。写不出来说明还没想清楚。

---

## 2. 屏、背景、模块：三层关系

```
一屏（scene）
├─ full 档：  1 个 full 模块，无背景
├─ half 档：  1 个 half 背景开 2 个槽 ─┬─ 1 个 half 模块
│                                      └─ 1 个 half 模块
└─ third 档： 1 个 third 背景开 3 个槽 ─┬─ 1 个 third 模块
                                       ├─ 1 个 third 模块
                                       └─ 1 个 third 模块
```

三条硬规则（违反会被布局引擎拒绝，不会自动降级）：

- **R1 背景恒占整屏**，不能只占半屏
- **R2 档位唯一映射**：full 模块只能进 full 屏，half 只能进 half 槽，third 只能进 third 槽
- **R3 不降级**：half 模块拖进 full 屏 → 报错「放不进」，**不会**自动改成 full

槽可以空着（少画一块），但背景不能空（背景是这一屏的底）。

---

## 3. 模块怎么写

```json
"rank-hero": {
  "tier": "full",
  "uses": ["msg.count", "emoji.count", "word.count"],
  "options": {
    "headline": { "type": "text", "default": "话最多的人", "label": "大标题" },
    "showAvatar": { "type": "bool", "default": true, "label": "显示头像" }
  }
}
```

- **`uses` 是白名单，不是选择器**。它说「这个模块能画这几项」，具体画哪一项由实例的 `source` 决定；
  没给 `source` 就取 `uses[0]`。**主题必须写 `var it = data.blocks.items[instance.source]`，不许写死 id**
  （写死的话用户一换数据源就白屏）。
- **`uses` 里的项必须同原语**。一个模块不能今天画排行榜、明天画词云 —— 那需要两个模块。
- **纯装饰模块**（分隔线、大数字、引号）写 `"uses": []`，它不吃数据。
- **`prim:<原语>` 是兜底模块**，不进默认版式，只作编辑器素材。
  它的作用是「用户想画某个原语但你没做专属模块时，还能出图」。

`options` 只有七种类型：`text` / `longtext` / `number` / `range` / `bool` / `select` / `color`。
**不许放函数名或代码片段** —— 那是让主题变成可执行配置，等于把 XSS 面开回来。

---

## 4. 默认版式 vs 用户改动

`layout` 指向模块组树里的一个大组，它展开就是**默认版式**（用户第一次打开看到的）。

用户改完存下来的是 `plan`：

- **`mode: "default"`** —— 只存 `overrides`（`{屏id: {data, options}}`）。主题升级后**新屏自动出现**，
  失效的 override 按 id 丢弃。这是绝大多数改动的形态（改数据、改选项、换同档位模块）。
- **`mode: "custom"`** —— 存完整树。插屏、删屏、拖排序、换不同档位的模块会让模式切到 custom。
  之后主题升级**不会**自动吃到新屏（用户已经自己排过了）。

**想让用户能改某一块，主题就必须给它写 `id`。** 没写 id 的实例由编辑器按路径生成（`main/2/0`），
主题一改版路径就变了，那条 override 直接失效。要长期可改的实例，一律显式写 id。

---

## 5. 三个 DOM 属性（编辑器全靠它们）

| 属性 | 写在哪 | 写什么 |
|---|---|---|
| `data-scene` | 每屏的最外层元素 | 这一屏的 id |
| `data-mod` | **每一个模块**画出来的元素（特有画法分支也必须写） | 模块 id |
| `data-bg` | 背景模块的框 | 背景模块 id |

编辑器**不认任何 class 名、不认 DOM 结构**，只认这三个属性。少一个，用户就点不开那一处。

---

## 6. 三条不能破的约定（都是 v1 栽过的）

1. **零 `innerHTML`**。群名、昵称、梗文本全是用户原话，拼进 HTML 就是 XSS。
   只用 `U.el` / `U.add` / `createTextNode`。
2. **含 emoji 的容器不许 `line-height:1` + `overflow:hidden`**。
   emoji 字宽 ≈ 1.373em，墨迹会溢出 em 框，压 `line-height:1` 会把上下沿切掉。
3. **定列数网格必须 `minmax(0,1fr)`**。写死列数、或让字号倍率参与宽度计算，都会把块顶出视口。

---

## 7. 移动端：先按 390px 画

报告大概率在手机上看。**先按 390×844 设计，再用 `@media (min-width: 640px)` 放大到桌面**，
而不是反过来 —— 反过来做出来的东西在手机上一定溢出。

三个具体坑：

- 一屏必须 `height: 100svh; overflow: hidden`，不能用 `min-height`（内容一多就撑成两屏）
- 三格屏在 390px 下每格只剩约 110px，装不下就**纵向堆叠**，别硬排
- 长文本一律 `clip()` + `title` 属性，不要靠 `text-overflow`（它对多行无效）

---

## 8. 12 原语的 payload 键（写画法时查这张表）

| 原语 | 键 | 典型用途 |
|---|---|---|
| `rank` | `rows[{key,name,value,display,rank,uin}]` `unit` `note` `total` | 排行榜 |
| `pairs` | `pairs[{a,b,value,display}]` `unit` `note` | 两两关系 |
| `dist` | `bins[{label,value,display}]` `unit` `note` | 分布直方图 |
| `series` | `points[{label,value}]` `unit` `note` `axis` | 折线 / 曲线 |
| `stat` | `value` `display` `unit` `note` | 一个大数字 |
| `record` | `value` `display` `who` `ts` `time` `text` `unit` | 极值记录 |
| `compare` | `left` `right` `unit` `note` `delta` | 左右对比 |
| `meta` | `checks[{label,value,display,ok,hint}]` `note` | 事实清单 |
| `graph` | `nodes` `edges` `note` | 关系网络 |
| `cloud` | `words[{text,weight}]` `note` | 词云 |
| `person` | `rows[{name,value,display}]` `note` | 人物榜 |
| `calendar` | `cells[{label,value}]` `unit` `note` | 日历 / 热格 |

不用原语库也行 —— 这些键就是 JSON，你想怎么画怎么画。
但**数值不许改**：`value` 是算出来的，改一格就是骗人。要截断就写「显示前 N 条，共 M 条」。

---

## 9. 校验：交付前跑这两条

```bash
cd repo

# 静态检查 + 默认版式解析（14 条规则，0 FAIL 才算过）
python -X utf8 tools/check_theme.py templates/<你的主题>

# 渲染成一个能双击打开的 HTML（带真实数据）
python -X utf8 tools/preview.py --theme <你的主题> \
    --report templates/_toolkit/dataset/report.json --open
```

校验器**不照规范重抄规则** —— 它把你的 manifest 当「用户什么都没改」交给
`app.render.layout.build()` 跑一遍，把 issues 原样报出来。所以它和真实流水线不会漂。

前者的断言是「0 FAIL」；后者没有断言，要你**用眼睛看** ——
CSS 的错只有看才能发现（撑破屏、重叠、字太小、emoji 被切）。

---

## 10. 八条验收（契约 §7，逐条自检）

| # | 要求 | 怎么验 |
|---:|---|---|
| 1 | 舞台层薄 | `stage.js` ≤ 120 行，且 grep 不到 title/label/sort/weight |
| 2 | 少写也能出报告 | `min` 主题：17 行 CSS 出 9 屏 |
| 3 | 同一数据两副面孔 | 你这份与 `ring` 的 `app.js` **没有一行相同的代码** |
| 4 | 档位不降级 | half 模块拖进 full 屏 → 被拒并给原因 |
| 5 | 插子组过渡正确 | 内部用组过渡、接缝走默认过渡 |
| 6 | 改数据不切模式 | default 模式改 limit 仍生效，主题升级后新屏自动出现 |
| 7 | 换数据源画法不变 | `source` 变了、`prim` 不变、数值变 |
| 8 | 存盘重开逐字节相同 | `normalize_plan` 跑两遍等价 |

第 4–8 条已固化成测试（`tests/test_acceptance.py`）；第 1–3 条用 `check_theme.py` 加人工核对。

---

## 11. 常见退回原因

| 症状 | 根因 | 修法 |
|---|---|---|
| 一屏被撑成两屏 | 用了 `min-height` | 改 `height: 100svh; overflow: hidden` |
| 手机上字挤成一团 | 用了 `vw` 而不是 `cqw` | 换成容器查询单位 |
| 头像是一片碎图 | 没接 `img.onerror` | 加载失败退回首字 |
| 编辑器点不开某一块 | 漏了 `data-mod` | 每一块都写 |
| 用户换数据源就白屏 | 写死了 `items["msg.count"]` | 用 `items[instance.source]` |
| 主题升级后用户的改动全丢了 | 实例没写 `id` | 要长期可改的实例显式写 id |
| emoji 上下被切 | `line-height:1` + `overflow:hidden` | 至少给到 1.2 |

---

## 12. 工具箱里还有什么

| 文件 | 用途 |
|---|---|
| `dataset/make_corpus.py` | 造一份去敏合成语料 → 跑真实流水线 → 出 207 项全有数据的报告 |
| `dataset/corpus.json` | 造好的合成语料（3,823 条，19 人，180 天） |
| `dataset/report.json` | 跑出来的报告（408 KB，**207/207 项有数据**） |
| `PROMPT.md` | 给 AI 的提示词：让它按这份规范做一份主题 |
