# 报告主题目录（`templates/`）

> 这里放**报告主题**：一份主题 = 一个目录，里面四件文件（`manifest.json` / `index.html` /
> `style.css` / `app.js`），外加可选的 `DESIGN-NOTES.md`。
> **契约全文在 [`docs/THEME-CONTRACT.md`](../docs/THEME-CONTRACT.md) —— 这份文件只讲「怎么在这个目录里干活」。**

---

## 0. 一句话

后端算数、数据层给好每项的 payload、布局引擎算好屏树，**主题只决定「这一屏长什么样」**。
主题不许自己扫原始导出，不许发明数据，不许改数值（`value` 永远不许碰）。

---

## 1. 目录形状

```
templates/
  _shared/                  # 三层共享代码，顺序即依赖
    util.js                 #   DOM 构造（零 innerHTML）/ 数字单位 / 头像文件名解析
    primitives.js           #   12 原语的默认画法（主题没做专属设计时走这里）
    stage.js                #   舞台：逐屏挂载、翻页、过渡、失败兜底
  ring/                     # 默认主题（暖金年轮，manifest 里 "default": true）
    manifest.json           #   声明：模块 / 背景 / 组 / 默认版式
    index.html              #   四行骨架 + 五个注入锚点
    style.css               #   外观
    app.js                  #   特有画法（SPECIAL 表）+ 启动
  min/                      # 极简主题（17 行 CSS，验证「少写也能出报告」的下限）
  grid/                     # 冷色网格主题（与 ring 的暖金对立，验证「同一数据两副面孔」）
```

`index.html` 的引用顺序不能改：
`style.css`（head 里的 `<link>`）→ `../_shared/util.js` → `../_shared/primitives.js` →
`../_shared/stage.js` → `./data.js` → `./layout.js` → 启动块 → `./app.js`。
**`stage.js` 必须排在 `app.js` 之前** —— 它一加载就取 `window.QQ_UTIL` 并挂 `QQ_STAGE`。

后端 `app/render/templates.py` 按**出现顺序**逐个内联 `_shared/*.js`（不排序、不去重），
所以想加共享层文件，只在 `index.html` 里加一行脚本标签即可，**不用改 Python**。

---

## 2. 加一份新主题

1. 复制 `min/`（最小可跑）或 `ring/`（完整示范）成 `templates/<新 id>/`。
   `id` 必须匹配 `/^[a-z][a-z0-9-]{1,31}$/` 且**等于目录名**，清单里写错会被加载器直接跳过。
2. 改 `manifest.json`：`id` / `name` / `tagline` / `version` / `standard: 1`，以及四张表
   `modules`（模块）/ `backgrounds`（背景）/ `groups`（模块组）/ `layout`（默认版式）。
   形状见 THEME-CONTRACT §3.2；模块的 `tier` 只能是 `full` / `half` / `third`。
3. 写 `app.js`：**只写「特有画法」**。能走 `window.QQ_PRIM` 的就别自己画；
   真需要定制（封面、时环、热格这类）才在 `SPECIAL` 表里加一个函数。
   `stage.js` 已经把「一次只画一屏、换屏、过渡、出错」全包了，主题不碰这些。
4. 三个 DOM 属性必须写（编辑器靠它们定位，见 THEME-CONTRACT §3.8.1）：
   `/data-scene`（每屏顶层元素）／`data-mod`（**每一个模块**画出来的元素，特有画法分支也要写）／
   `/data-bg`（背景模块的框）。缺一个，编辑器里就点不开那一处。
5. 验：`POST /api/preview/<rid>/html` body `/{"template":"<id>"}` 返回 200；
   再看 `POST /api/layout/<rid>` 的 `issues` 数组，**每一条都要能读懂并认账**。
6. 想当默认主题就在 `manifest.json` 里写 `/{"default": true}`（只该有一份有；都没写时按 id 字母序取第一个）。

---

## 3. 单文件导出是怎么来的（`app/render/templates.py`）

`render()` 只做六件事，全部是「找到锚点、换掉」。`_swap()` 要求锚点**恰好出现一次**，
多一处少一处都直接抛 `TemplateError`：

| 步 | 换什么 | 锚点 |
|---:|---|---|
| 1 | 样式 | `<link rel="stylesheet" href="./style.css">` |
| 2 | 共享层 | `index.html` 里每一行 `<script src="../_shared/xxx.js"></script>` |
| 3 | 数据 | `<script src="./data.js"></script>` |
| 4 | 屏树 | `<script src="./layout.js"></script>` |
| 5 | 主题脚本 | `<script src="./app.js"></script>` |
| 6 | 启动块 | 含 `/__REPORT_BOOT_MANUAL__` 的那一段 `<script>` |

最后还会扫一遍「有没有残留的外链脚本与样式表」，有就抛错 ——
单文件版要能拷到任何地方、`file://` 直开，漏一处就是断网即白屏。

拼接一律用 `indexOf` + 切片，**不用 `str.replace`** —— 数据里出现 `$&` 会被当成替换模式展开。

---

## 4. 头像：网页版走接口，单文件版走 data URI

- 数据里的 `avatars` 是「uid → 文件名」的映射，**只是文件名**。
- 网页版：`QQ_STAGE.avatarUrl(uid)` 拼成 `/api/avatar/{report_id}/{name}`。
- 单文件版：导出接口把 `avatars` 整份换成 `data:image/webp;base64,...` 并置 `/__REPORT_AVATAR_INLINE__`，
  `avatarUrl` 见到它就原样返回，**不再拼链接**。
- 两种形态都走 `util.js` 的 `avatarFile(avatars, row)` 解析文件名，回退链 `uin → sender_key → name`。

---

## 5. 主题不许碰的东西

| 不许 | 为什么 |
|---|---|
| 改 payload 里的数值 | 数值是算出来的，改一格就是骗人（契约 §2.4.3） |
| 自己截断而不说 | 截断处必须写「显示前 N 条，共 M 条」 |
| 读原始导出 / 调用后端接口 | 主题只拿到注入好的数据 |
| 依赖编辑器的 class 名 | 编辑器只承诺 `data-scene` / `data-mod` / `data-bg` 三个属性 |
| 在 JS 里排屏序 | 屏序由布局引擎算好，主题照单画 |

---

## 6. 三条不能破的约定

1. **零 innerHTML**。全模板体系只用 `U.el` / `U.add` / `createTextNode` ——
   群名、昵称、梗文本全是用户原话，一旦拼进 HTML 就是 XSS（v1 在这上面栽过）。
2. **含 emoji 的容器不许 `line-height:1` + `overflow:hidden`**。emoji 字宽 ≈ 1.373em、
   墨迹会溢出 em 框，压 `line-height:1` 会把上下沿切掉。
3. **定列数网格必须 `minmax(0,1fr)`**，列数由真实长度决定 —— 写死列数或让字号倍率参与宽度计算，
   都会把块顶出视口。

---

## 7. 舞台契约（`_shared/stage.js`）

`stage.js` 只有 120 行，导出 `window.QQ_STAGE`：

| 成员 | 是什么 |
|---|---|
| data / manifest / layout / plan | 后端注入的四份数据 |
| scenes | `layout.scenes`，已经排好序 |
| start() | 读四份全部数据、调 `QQ_THEME.render(data, manifest, layout)`、再 `settle()` |
| settle() | 主题画完后调一次：把 `[data-scene]` 屏扫出来，返回屏数 |
| avatarUrl(who) | 头像地址（网页版拼接口、单文件版返回 data URI） |
| onSceneEnter(fn) | 滚动到某屏时回调 `fn(element, index)` |
| fail(msg) | 出错兜底：清空 `#deck` 显示红字而不是白屏 |

**主题只实现 `window.QQ_THEME.render(data, manifest, layout)`**：自己按
`layout.scenes` 逐屏建元素挂到 `#deck` 上，每屏顶层元素写 `data-scene`。
挂载、滚屏高亮、窗口尺寸变化和失败兜底归舞台 —— 主题不碰这些。

---

## 8. 相关文档

| 文件 | 讲什么 |
|---|---|
| [docs/THEME-CONTRACT.md](../docs/THEME-CONTRACT.md) | **主题契约全文**：五个概念 / 数据层契约 / 主题契约 / 舞台契约 / 编辑器 / 验收标准 |
| [docs/DATA-CATALOG.md](../docs/DATA-CATALOG.md) | 207 项逐项明细（档位 / 原语 / 设计单元） |
| [docs/EMOJI-PAYLOAD.md](../docs/EMOJI-PAYLOAD.md) | 表情维度 payload 的键名契约 |
| [docs/INDEX.md](../docs/INDEX.md) | 全部文档的索引 |
| [README.md](../README.md) | 项目总览、流水线、路由表、测试基线 |