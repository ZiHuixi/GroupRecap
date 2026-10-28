# qqreport-web · QQ 群聊年度报告前端

Vue 3 + Vite + TypeScript（`<script setup>`）的纯前端渲染层。它吃后端产出的 `report.json`，
把一年的群聊数据渲染成带主题切换的年度报告页，并能导出 PNG / 自包含 HTML。

- 零 UI 框架依赖：图表（柱状图、词云）全部手写 SVG，不引入 echarts / element-plus / tailwind / html2canvas。
- 零外部资源：不加载任何 CDN、不下载网络字体，断网可用，`file://` 直接打开也能跑（hash 路由 + `base:'./'`）。
- 四套内置主题，全部由 CSS 变量驱动；运行时还能从 `/api/themes` 拉后端主题。

---

## 快速开始

```bash
cd web
npm install

# 开发（默认 http://127.0.0.1:5173 ，/api 代理到后端 127.0.0.1:8765）
npm run dev

# 生产构建（vue-tsc 类型检查 → vite build → 内联出 dist/standalone.html）
npm run build

# 本地预览构建产物（node 静态服务器，不需要后端）
npm run build
npm run mock      # 生成 scripts/mock.json
npm run serve     # http://127.0.0.1:4173/
                  #   /mock.html     → 注入 mock 的报告页（脚本内联注入）
                  #   /preview.html  → 同样的效果，但由 web/preview.html 自己 fetch 组装

# 只要构建、跳过类型检查
npm run build:only

# 只重跑单文件内联这一步（依赖已有的 vite build 产物目录，会自己再构建一次）
npm run build:standalone
```

构建会产出两样东西：

- `dist/index.html` + `dist/assets/*`：常规多文件产物，挂本地服务器 / 部署用；
- `dist/standalone.html`：把 JS 与 CSS 全内联进一个 HTML（214 KB），**双击就能用 `file://` 打开**。
  因为浏览器对 `file://` 下的 ES module 有 CORS 限制，常规产物在那条路径上是白屏，
  单文件版才是「发给别人直接看」的形态。

后端不启动时，也可以直接把一份 `report.json` 拖进上传页 —— 前端识别出它已经是报告结构，
就会跳过上传、直接进报告页（导出 HTML 按钮此时会置灰，因为后端没有对应的 report id）。

---

## 目录结构

```
web/
├── index.html                  # 单页入口（#app）
├── preview.html                # 独立预览壳：fetch dist/index.html + mock.json 后自组装
├── package.json
├── tsconfig.json
├── vite.config.ts              # base './' · outDir 'dist' · /api 代理
├── vite.standalone.config.ts   # 单文件版构建：inlineDynamicImports + 固定文件名 app.js/app.css
├── scripts/
│   ├── build-standalone.mjs    # 把 dist-standalone 的 JS/CSS 内联成 dist/standalone.html
│   ├── make-mock.mjs           # 生成 scripts/mock.json（含 1x1 PNG 头像，纯 Node）
│   ├── serve.mjs               # 静态预览服务器（/mock.json · /mock.html · /preview.html · /health）
│   ├── smoke.mjs               # headless Chrome 冒烟：4 个 tab + PNG 导出 + 三个页面
│   ├── preview-smoke.mjs       # headless Chrome 冒烟：只验 preview.html 能挂载
│   ├── probe.mjs               # 响应式溢出 / 主题切换 / 打印规则探针
│   └── _file-probe.mjs         # file:// 打开验证（headless，检查 #app 是否真的挂载）
└── src/
    ├── main.ts                 # createApp + router + 初始主题
    ├── App.vue                 # 顶栏（品牌 + 导航胶囊）
    ├── router.ts               # hash 路由：/ · /report/:id? · /members/:id? · /settings
    ├── api.ts                  # 后端契约（上传 / SSE 进度 / 报告 / 主题 / 导出 HTML）
    ├── store.ts                # 全局响应式 store（报告、榜单顺序、主题、设置、派生数据）
    ├── types.ts                # report.json 的完整 TS 接口
    ├── env.d.ts
    ├── lib/
    │   ├── png.ts              # 纯浏览器 DOM → PNG（foreignObject 方案）
    │   ├── wordcloud.ts        # 词云布局（阿基米德螺线 + 矩形碰撞）
    │   └── format.ts           # 数字/时间/体积格式化（zh-CN）
    ├── themes/
    │   ├── index.css           # @import 汇总
    │   ├── base.css            # :root 兜底变量 + 全局组件类
    │   ├── classic.css         # 经典（金 + 深蓝）
    │   ├── cyber.css           # 赛博（青 + 紫）
    │   ├── paper.css           # 纸感（米白 + 砖红）
    │   └── vivid.css           # 鲜明（红 + 蓝）
    ├── components/
    │   ├── Avatar.vue          # 头像（失败降级为首字色块）
    │   ├── BarChart.vue        # 纯 SVG 柱状图
    │   ├── BoardCard.vue       # 榜单卡片外壳（分发到下面四种渲染器）
    │   ├── ChainBoard.vue      # 接龙榜
    │   ├── EmptyState.vue      # 空态「本群没有这类数据」
    │   ├── FileBoard.vue       # 单文件最大
    │   ├── MemeBoard.vue       # 梗榜
    │   ├── MembersTable.vue    # 可搜索成员表
    │   ├── RankList.vue        # 普通榜单排名列表
    │   ├── StatTile.vue        # 指标块
    │   ├── TabBar.vue          # 顶部 tab
    │   ├── Toolbar.vue         # 模板（主题）下拉 + 导出 PNG/HTML + 打印
    │   └── WordCloud.vue       # SVG 词云
    └── views/
        ├── Upload.vue          # 上传页（拖拽 + SSE 进度）
        ├── Report.vue          # 报告页（总览 / 榜单 / 热词 / 成员）
        ├── Members.vue         # 成员页（独立路由）
        └── Settings.vue        # 设置页（AI 开关 + API Key）
```

---

## 后端接口契约（前端实际调用）

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| `POST` | `/api/report` | multipart 上传导出文件；字段 `file`、`avatars`(zip)、`auto_select`、`use_stopwords`、`start_date`、`end_date`、`ai_enabled`；返回 `{ id }`（或直接带 `report`） |
| `GET` | `/api/report/{id}/events` | SSE 进度事件：`progress` / `stage` / `done` / `error` |
| `GET` | `/api/report/{id}/status` | 轮询兜底（SSE 不可用时） |
| `GET` | `/api/report/{id}` | 取最终 `report.json` |
| `GET` | `/api/report/{id}/html` | 下载后端生成的自包含单文件 HTML |
| `GET` | `/api/themes` | `[{id,name,description,vars}]`，可选；失败则用内置四套 |
| `POST` | `/api/ai/copy` | AI 文案（带 `X-API-Key`，Key 只存 localStorage） |

进度流：SSE 打开后 20 秒没有心跳会自动降级为 `/status` 轮询（1200ms 一次），
所以后端只实现轮询也能跑通。

---

## report.json 字段 → 视图对应表

| 字段 | 出现在哪里 |
| --- | --- |
| `meta.group_name` / `group_avatar` / `title` | 报告页封面卡、成员页标题、导出文件名 |
| `meta.time_range.{start,end,days}` | 封面「时间范围」与「共 N 天」 |
| `meta.total_messages` / `analyzed_messages` | 封面 4 格、总览 StatTile、日均计算 |
| `meta.filter.{totalInput,kept,textMessages,textlessKept,droppedTotal}` | 总览「哪些内容被过滤了」6 格 |
| `meta.filter.dropped.{system,bot}` | 同上（系统消息 / 判定为 bot） |
| `meta.filter.bots[]` | 总览「被当成 bot 过滤的成员」列表；成员页侧栏 |
| `meta.identity.{senders,multi_card_count}` | 封面参与人数、总览成员数 |
| `meta.timings` / `generated_at` / `source_file` / `source_bytes` / `qce_version` / `streamed` | 总览底部「元信息」卡 |
| `meta.warnings[]` | 元信息卡里的告警条 |
| `leaderboards[].entries[]` | 榜单 tab 普通卡（`RankList`，前 10 名 + 数值条） |
| `leaderboards.chain.items[]` | 榜单 tab「接龙榜」（文本 / 次数 / 人数 / 时长 / 发起人 / 开始时间） |
| `leaderboards.meme.items[]` | 榜单 tab「梗榜」（文本 / 次数 / 人数 / 跨度 / 判定徽章 / 首末时间 / 左右槽） |
| `leaderboards.biggest_file.items[]` | 榜单 tab「单文件最大」（文件名 / 体积 / 发送者 / 时间） |
| `topWords[]` | 热词 tab：词云（字号 ∝ `freq`）+ 明细表（词 / 次数 / 最长使用者 / `sample` 提示） |
| `topWords[].isEmoji` | 热词「表情也计入」开关的过滤依据 |
| `topWordsNoRepeat`（或 `topWordsDedup` 等别名） | 热词「剔除复读内容」开关；**字段不存在时该开关自动隐藏** |
| `hourDistribution[24]` | 总览 24 小时柱状图 + 高峰文案 |
| `monthDistribution[12]` | 总览「月度分布」柱状图（缺失则空态） |
| `weekdayDistribution[7]` | 总览「星期分布」柱状图（缺失则空态） |
| `avatars[uin]` | `Avatar` 组件按 uin 查表 |
| `senders[].{name,title,aliases,nicknames,remarks,message_count,analyzed_messages,is_bot}` | 成员 tab / 成员页表格与搜索 |

### 容错约定

后端字段可能缺省，前端一律按「缺省即空」处理：

- 榜单缺 `entries` 与 `items` → 卡片内显示「本群没有这类数据」，不会留白。
- 分布数组缺失或长度不足 → 自动补 0 到 24 / 12 / 7；整组为 0 时改显示「后端没有提供月度分布」。
- `meta.filter` 缺失 → 过滤区块整体隐藏。
- 24 个榜单按固定顺序渲染（`store.ts` 的 `BOARD_ORDER`），后端多给的榜单追加在最后，少给的跳过。

---

## 主题机制

1. 启动时 `main.ts` 调 `applyTheme(settings.themeId || 'classic')`。
2. `store.applyTheme(id)` 先取内置主题（4 套，硬编码在 `store.ts`），再用 `themeVarSnapshot()` 覆盖；
   若 `/api/themes` 返回了同 id 的主题，则用后端的 `vars`。每个变量通过
   `document.documentElement.style.setProperty(name, value)` 逐条写入，同时设置 `data-theme` 属性。
3. 变量名兼容：后端若给 `--accent2` / `--text` / `--card`，会被映射到 `--accent-2` / `--fg` / `--panel`。
4. 必备变量（`base.css` 里都有默认值兜底）：`--bg --panel --fg --muted --accent --accent2 --border --radius --font`。
5. 主题选择持久化在 `localStorage['qqreport.settings.v1']`。

---

## 导出 PNG（`src/lib/png.ts`）

完全手写，不用 html2canvas 或任何截图库：

1. `cloneNode(true)` 克隆目标节点，套上固定宽度与主题变量的容器；
2. 遍历 `document.styleSheets`，把 `cssRules` 拼成一段 `<style>` 内联（跨域样式表按 `cssRules` 异常跳过）；
3. 所有 `<img>` 的 `src` 用 `canvas.drawImage` 重画一遍再 `toDataURL` 转 data URI（跨域污染时降级为占位块，不炸整张图）；
4. 包成 `<svg xmlns><foreignObject>` → `new Image()` → `canvas.drawImage` → `toDataURL('image/png')`；
5. 生成 `<a download>` 触发下载。

默认 `scale: 2`（长图上限按 2400px 宽计算），canvas 面积超过浏览器上限（约 134M 像素）时自动降 scale 重试。

## 导出 HTML

前端不自己拼 HTML —— 点「导出 HTML」走 `GET /api/report/{id}/html`，
用 `fetch` + `blob` 拿后端生成的自包含单文件再触发下载。没有后端 id（`file://` 直接打开本地 json）时按钮置灰并给出提示。

前端自己构建出的 `dist/standalone.html` 是另一回事：那只是**这个前端**的单文件打包（JS + CSS 内联），
不含报告数据，双击打开后仍然要你选 / 拖一份 `report.json`。后端生成的 `/html` 才是**数据也内联**的成品报告。

---

## 自检

### 1. 构建

```bash
cd web
npm install
npm run build           # vue-tsc --noEmit && vite build && node scripts/build-standalone.mjs
```

实测输出（vite 7.3.7，86 modules，主构建 **1.81s**、单文件构建 **1.55s**，dist 合计 **233 KB + 214 KB**；
构建耗时随机器状态浮动，同一份代码复跑在 1.5–1.9s 之间）：

```
dist/index.html                    0.56 kB │ gzip:  0.39 kB
dist/assets/style-BHOsG68J.css    42.20 kB │ gzip:  8.43 kB
dist/assets/Members-D_zdFNce.js    2.68 kB │ gzip:  1.33 kB
dist/assets/Settings-6pXG7cyx.js   3.97 kB │ gzip:  2.09 kB
dist/assets/MembersTable-CobCn3jb.js  5.72 kB │ gzip:  2.62 kB
dist/assets/Report-BCbOtu9o.js    34.43 kB │ gzip: 13.32 kB
dist/assets/index-BNLBQFRa.js    131.55 kB │ gzip: 51.59 kB
✓ built in 1.81s
▸ 1/3 单文件构建（内联动态 import）…
dist-standalone/index.html    0.53 kB │ gzip:  0.36 kB
dist-standalone/app.css      42.20 kB │ gzip:  8.41 kB
dist-standalone/app.js      176.52 kB │ gzip: 66.37 kB
✓ built in 1.55s
▸ 2/3 内联 JS / CSS …
▸ 3/3 写入 .\web\dist\standalone.html
✔ dist/standalone.html  214 KB（JS 168 KB + CSS 41 KB）
```

`dist/index.html` 里是相对路径（`base:'./'`）：

```html
<script type="module" crossorigin src="./assets/index-BNLBQFRa.js"></script>
<link rel="stylesheet" crossorigin href="./assets/style-BHOsG68J.css">
```

### 2. 静态服务器 + curl

```bash
npm run mock            # 生成 scripts/mock.json（24 个榜单 / 32 位成员 / 24 小时）
npm run serve           # 另开一个终端，http://127.0.0.1:4173
```

实测（全部 200）：

```
GET /                                -> 200 text/html            562
GET /index.html                      -> 200 text/html            562
GET /standalone.html                 -> 200 text/html         219243
GET /assets/index-BNLBQFRa.js        -> 200 text/javascript  131550
GET /assets/style-BHOsG68J.css       -> 200 text/css          42198
GET /assets/Report-BCbOtu9o.js       -> 200 text/javascript   34426
GET /assets/Members-D_zdFNce.js      -> 200 text/javascript    2684
GET /assets/MembersTable-CobCn3jb.js  -> 200 text/javascript    5719
GET /assets/Settings-6pXG7cyx.js     -> 200 text/javascript    3974
GET /mock.json                       -> 200 application/json    74949
GET /preview.html                    -> 200 text/html            4255
GET /mock.html                       -> 200 text/html             776
GET /health                          -> 200 text/plain              2
GET /api/themes                      -> 404 application/json       60   ← 无后端时的预期行为
```

`/api/*` 在无后端时明确回 404 JSON（绝不回退成 index.html），前端据此回落到内置四套主题。
`/nope` 这类未知路径回 200 + index.html（SPA 回退，hash 路由靠前端自己消化）。

### 3. 浏览器冒烟（headless Chrome，无后端）

```bash
node scripts/smoke.mjs          # 需要本机有 Chrome 或 Edge，可用 CHROME=/path 覆盖
node scripts/preview-smoke.mjs  # 只验 preview.html
```

`smoke.mjs` 实测（exit 0）：

```
页面高度: 3061
✔ png   摆烂研究所-年度报告-members.png · 1154 KB · 2360×5656
✔ membersPage ✔ settingsPage ✔ uploadPage
✔ groupName ✔ hourChart ✔ filterBlock ✔ botList
✔ chainBoard ✔ memeBoard ✔ fileBoard ✔ wordCloud ✔ memberTable
控制台无错误
```

其中 `png` 一行是**真的点了「导出 PNG」**、拦下 `<a download>` 后从 data URI 还原出的文件，
尺寸由 PNG 头部读出（`2360×5656`，scale 2），说明 `foreignObject` 管线在 Chrome 里可用。

截图落在 `scripts/_smoke/`（`overview.png` / `boards.png` / `words.png` / `members.png` / `export.png` 等），
纯文本快照在 `scripts/_smoke/text.txt`。

### 4. `file://` 直接打开

```bash
node scripts/_file-probe.mjs "./web/dist/standalone.html"
```

实测（exit 0）：

```
#app 内容: "<div data-v-f39a6ec5="" class="app-shell">…"
body 文本长度: 455
文本含: 年度报告 / QQ 群聊 · 本地渲染 / 这一年的群聊，值得被认真翻一遍。 / 把 .json 导出文件拖到这里
        / 离线可用  24 个榜单  4 套主题  一键出长图
控制台无错误
```

对照组：同样用 `file://` 打开 `dist/index.html` 时 `#app` 是空的（`<script type="module" src="./assets/…">`
在 `file://` 下被 CORS 拦掉），所以对外分发请用 `dist/standalone.html`。

### 5. 布局 / 主题探针

```bash
node scripts/probe.mjs   # 需要 serve.mjs 已在 4173 跑着
```

实测（exit 0）——四种宽度 × 四个 tab 均无横向溢出，主题变量确实落到了 `:root`：

```
1440px / 1024px / 768px / 390px  ×  总览 / 榜单 / 热词 / 成员
    每一项 scrollWidth == clientWidth ✔
主题切换: {"before":"#e8b34b","after":"#31e5e0","bg":"#07060f","radius":"10px","attr":"cyber",
          "opts":"classic,cyber,paper,vivid"}
打印规则: ["@media print { .report-bar, .report-tabs { display: none !important; } … }"]
```

`before/after` 是 `--accent` 在切换前后的实测值（`getComputedStyle(document.documentElement)
.getPropertyValue('--accent')`），说明 `setProperty` 真的生效而不是只改了 select。
