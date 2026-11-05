# 报告模板目录（`templates/`）

> 这里放**报告模板**：每份模板 = 一份 `manifest.json`（声明） + 一个渲染器（消费候选包 + 取舍 plan）。
> 标准全文在 [`docs/TEMPLATE-STANDARD.md`](../docs/TEMPLATE-STANDARD.md)，块 ID 全集在
> [`docs/DATA-CATALOG.md`](../docs/DATA-CATALOG.md)。**这份文件只讲「怎么在这个目录里干活」。**

---

## 0. 一句话

后端算数，目录决定有哪些数据，plan 决定取舍，**模板只决定排序 / 字号 / 配色 / 动效**。
模板不许自己扫原始导出，不许发明数据块，不许绕过 plan。

---

## 1. 目录形状

```
templates/
  _shared/                  # 四层共享代码，顺序即依赖
    util.js                 #   DOM 构造（零 innerHTML）/ 数字单位 / 头像文件名解析
    manifest.js             #   白名单式 manifest 校验（PLAN-207 §5.1）+ planScenes
    primitives.js           #   12 原语的默认设计（模板没有专属设计时走这里）
    engine.js               #   装配：applyPlan → planScenes → 逐屏渲染 + 翻页导航
  emoji/                    # 内置模板（表情年报，30 屏）
    manifest.json
    index.html
    style.css
    app.js                  #   启动器：拿 manifest → boot → 挂「表情优先 / 数据优先」预设按钮
    data.js                 #   仅本地预览用（真实导出时由后端注入 __REPORT_DATA__）
    plan.js                 #   仅本地预览用（真实导出时由后端注入 __REPORT_PLAN__）
```

`index.html` 的引用顺序不能改：
`style.css` → `data.js` → `plan.js` → `util` → `manifest` → `primitives` →
（一段设 `__REPORT_BOOT_MANUAL__` 的启动块）→ `engine` → `app.js`。
**`engine.js` 必须排在数据/渲染层之后**，它一加载就去取 `window.QQ_UTIL` / `QQ_MANIFEST` / `QQ_BLOCKS_PRIM`。

旧的目录块体系（`catalog.js` 60 个块 + `blocks-core.js` + `blocks-emoji.js`）已随 PLAN-207 退场：
现在模板**只认 12 原语**（rank / pairs / dist / person / stat / record / series / compare / meta / graph /
cloud / calendar），`engine.js:rendererFor(kind)` 只查 `QQ_BLOCKS_PRIM[kind]`，没有任何目录块回退。

---

## 2. 加一份新模板

1. 复制 `emoji/` 成 `templates/<新 id>/`，`id` 必须匹配 `^[a-z][a-z0-9-]{1,31}$` 且**等于目录名**
   （`manifest.json` 里写错 id，加载器会直接拒绝，见 §2.1 第二条）。
2. 改 `manifest.json` 的 `name` / `tagline` / `theme` / `layout`，以及白名单三张表
   `standard_items` / `adapted` / `unsupported`。**白名单式（PLAN-207 §5.1）：没提到的项自动走 `fallback`，
   新增项永远不会让老模板校验失败。** 必填键只有 `standard` / `id` / `name` / `tagline` / `version` /
   `theme` / `layout` 七个；`supports` / `requires` / `levels` / `recommended` 都变可选。
   `supports` 仍然保留 —— 后端 `app/render/templates.py` 用它报「N 屏 · 支持 M 项」计数，
   `app/render/images.py` 校验 `imagePlan.cards[].blocks` 必须 ⊆ `supports`。
3. `app.js` 里的 `PRESETS` / `applyPreset` 是**这一份模板自己的预设**，新模板要重写（别留着 emoji 的权重表）。
4. 改完把 `index.html` 拖进浏览器（或 `python -m app.main --port 8899` 后访问 `/templates/<id>/`）验一遍：
   控制台零报错、`window.__TEMPLATE_READY__ === true`、`window.__TEMPLATE_SCENES__` 的屏序符合预期。
5. 跑 `POST /api/export/<rid>/html?template=<id>` 出一次单文件，再用 `file://` 直开验一遍 ——
   单文件版**没有后端**，任何「拼 `/api/...` 链接」的写法都会 404。

---

## 3. 单文件导出是怎么来的（`app/render/templates.py`）

`POST /api/export/{report_id}/html?template=<id>&name=<文件名>` 一条路由做完五件事：

| 步骤 | 做什么 | 为什么 |
|---|---|---|
| 1 | 读候选包 → 套 plan → 头像换 data URI → 收尾 meta | 与 `POST /api/export/{id}` 共用 `_build_final_report`，**同一份取舍** |
| 2 | 覆盖写回 `reports/<rid>.json` | 导出后刷新页面看到的是取舍结果 |
| 3 | `templates.render()` 把 `index.html` 的每一处外链换成内联 | 单文件版要能拷到任何地方、`file://` 直开 |
| 4 | 注入 `__REPORT_DATA__` / `__REPORT_PLAN__` / `__REPORT_TEMPLATE__` / `__REPORT_AVATAR_INLINE__` | 数据、取舍、清单、头像内联开关 |
| 5 | 组装完做一次「还有没有残留 `<script src>` / `<link href>`」检查 | 漏一处就是断网即白屏 |

内联顺序与 `index.html` 里的出现顺序一致（`_shared/*.js` 按正则**逐个收集**，不写死文件名），
所以新增共享层文件只要在 `index.html` 里加一行 `<script src="../_shared/xxx.js"></script>` 即可，
**不用改 Python**。

拼接一律用 `indexOf` + 切片（`_swap`），**不用 `str.replace`** —— payload 里出现 `$&` / `$'` 会被当成
替换模式展开（这个坑在 `_archive/old-trees/design/build-single.js` 上踩过一次）。

---

## 4. 头像：网页版走接口，单文件版走 data URI

- 候选包里的 `avatars` 是 `{ "uin 或 sender_key": "a0001.webp" }`，**只是文件名**。
- 网页版：`engine.js` 的 `avatarUrlFn(rid)` 拼成 `/api/avatar/{report_id}/{name}`。
- 单文件版：导出接口把 `avatars` 整份换成 `data:image/webp;base64,...`，并设 `__REPORT_AVATAR_INLINE__ = true`，
  `avatarUrlFn` 见到它就直接返回原值，**不再拼链接**。
- 两种形态都走 `util.js` 的 `avatarFile(avatars, row)` 解析文件名，回退链是 `uin → sender_key → name` ——
  与后端 `plans.py` 的 `_row_key` 一致（隐私档匿名化后 `sender_key` 会被清空，只靠它会让行级取舍失配）。

---

## 5. 取舍（plan）在模板里怎么生效

模板只做三件事，**`value` 永远不许碰**：

| plan 字段 | 模板怎么用 |
|---|---|
| `boards[].on === false` | 这一榜从数据里整个剔除（`engine.js:applyPlan`） |
| `boards[].order` | **有显式数字 order 才重排**，没写的保持候选包原键序 |
| `boards[].title` / `unit` | 覆写标题与单位，覆写过才打 `customTitle: true` |
| `boards[].drop` / `pin` | 删行 / 置顶，行主键走 `rowKey`（`sender_key → uin → name`） |
| `boards[].cells[].name` / `.display` | 只改「显示名」与「那格显示文本」，**`value` 不动**，改完 `rank` 重编 |

`engine.js` 的 `applyPlan` 是 `app/render/plans.py` 的本地镜像，**改一边必须改另一边**，
否则取舍页的预览与导出的单文件会逐格对不上。

---

## 6. 容量上限（`limits`）

模板可以比后端更保守（后端行级上限 `MAX_ROWS=20000`）。渲染器**必须**自己截断，
并在截断处写明「显示前 N 行 / 前 N 人 / 前 N 张」—— 静默截断等于骗人。

渲染器认得的键：`maxRowsPerBoard` / `maxCellsPerBoard` / `maxPeople`（默认 12） /
`maxAvatars`（默认 16） / `maxItems`（默认 6） / `maxScenes`。`0` 是合法值 = 这段不画。
屏级 `limits` 会先过 `engine.js:fitLimits()`：`vh < 640` 时 ×0.5、`vh < 700` 时 ×0.62，
再 `floor` 并夹到 ≥1 —— 所以同一个模板在 360×640 的机器上会自动收得更紧。

---

## 7. 三条不能破的约定

1. **零 `innerHTML`**。全模板体系只用 `U.el` / `U.add` / `createTextNode` —— 群名、昵称、梗文本、
   文件名全是用户原话，一旦拼进 HTML 就是 XSS（v1 在这上面栽过，实测 `window.__XSS === true`）。
2. **含 emoji 的容器不许 `line-height:1` + `overflow:hidden`**。emoji 字宽 ≈ 1.373em、墨迹会溢出 em 框，
   压 `line-height:1` 会把上下沿切掉。
3. **定列数网格必须 `minmax(0,1fr)`，列数由真实长度决定**（不能写死 300 列，也不能让 `--k` 字号倍率
   参与宽度计算 —— 后者会把块顶出视口）。

---

## 8. 本地预览（不经过后端）

`emoji/data.js` 与 `emoji/plan.js` 是**给本地预览用的**：

- `data.js` 里是 `window.__REPORT_DATA__ = {...}`（一份真实候选包）
- `plan.js` 里是 `window.__REPORT_PLAN__ = null`（默认全选；要试取舍就写一份 plan 对象）

直接双击 `emoji/index.html` 即可（`manifest.json` 走 XHR，`file://` 下 Chrome 会拦 —— 要么用
`python -m app.main` 起服务，要么用 `_archive/old-trees/design/templates/build-single.js` 打一份单文件）。

> 注意：**`data.js` / `plan.js` 不进打包**（`tools/build.py` 的 `copy_templates()` 只拷 `templates/`，
> 而这两个文件在 `_archive/old-trees/design/templates/emoji/` 下；`repo/templates/emoji/` 里没有它们）。
> 打包版的单文件导出由后端注入真实数据，不读这两个文件。

---

## 9. 相关文档

| 文件 | 讲什么 |
|---|---|
| [`docs/PLAN-207.md`](../docs/PLAN-207.md) | 207 项分析项 + 12 原语 + 模板白名单式契约（§4 旧体系退场 / §5.1 白名单式） |
| [`docs/TEMPLATE-STANDARD.md`](../docs/TEMPLATE-STANDARD.md) | 标准全文：theme 语义、三级取舍、limits（**块 ID 与 manifest 校验已改按 PLAN-207**） |
| [`docs/EMOJI-PAYLOAD.md`](../docs/EMOJI-PAYLOAD.md) | 表情层 12 块的真实数据结构 |
| [`README.md`](../README.md) | 项目总览、13 段流水线、30 条路由、测试基线 |