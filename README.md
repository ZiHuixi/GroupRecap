# GroupReport · QQ 群年度报告生成器

> 消息存储与分析架构使用按账号和群保存的共享消息库：采集、QCE 导入、原文审核和重新分析引用冻结数据集。见 [实施记录](docs/CORPUS-IMPLEMENTATION.md) 与 [维护说明](docs/CORPUS-OPERATIONS.md)。

> 消息存储与分析架构已改为按账号和群共享的 SQLite corpus：NapCat 分批归档、Zstandard 原生块、固定版本数据集、独立分析进程和持久审核证据。实施进度、实际容量测量及维护方式见 [Corpus 实施记录](docs/CORPUS-IMPLEMENTATION.md)。

> 中文词语／表达家族算法更新（2026-11-16）：新增原文边界合并、新词证据、消息级复用计数与待审核的单槽位表达家族；下文旧版样例数字不代表本轮性能或准确率。

> 当前使用流程和分享设置见 [报告生成与分享流程](docs/REPORT-WORKFLOW.md)：文字审计是进入编辑器和导出前的必经步骤；QQ 连接改为手动启动；默认分享保留号码，可逐项隐藏。

> 新增 QQ 直接获取：本项目管理 NapCat 启停，支持选群、日期、分段获取和中断续传。见 [使用说明](docs/NAPCAT_USAGE.md) 与 [实施及验证记录](docs/NAPCAT_INTEGRATION.md)；冻结版首次部署验证状态以验证记录为准。

直接通过 NapCat 获取 QQ 群聊天记录，在本机归档并生成可翻阅、可分享的年度报告；也可将 QCE JSON 分批导入同一个消息库：
**207 个分析项**（23 个域：群史 / 作息 / 消息 / 用词 / 四类表情 / 话题 / 社交网络 / 关系 /
人物画像 / 极端纪录 / 梗 / 结构 / 对比 / 考古 / 交叉 / 玩法 / 数据质量），最后导出成一个**单文件 HTML**。

**本地优先，隐私优先，零上传。** 解析、统计、渲染全部在这台机器上完成；
不配置 AI 也完全可用，配了 AI 也只是把「已经算好的榜单」发给模型写一段点评。

> 截图占位：<!-- TODO: 截图 --> `docs/screenshot-overview.png`、`docs/screenshot-words.png`、`docs/screenshot-export.png`

---

## 1. 功能特性

### 数据接入

- 直接吃 [qq-chat-exporter](https://github.com/shuakami/qq-chat-exporter) 导出的 QQ 群 JSON（含 `messages` / `chatInfo` / 头像 zip）。
- 小于 80MB 整份解析，更大自动切 `ijson` 流式（峰值 RSS 51MiB，对比一次性加载 541MiB）。
- 整份解析优先用 `orjson`：同一份 63.7MiB 导出同进程交替实测 **1.14s vs 标准库 1.72s**（约 1.5 倍），没装则静默回退。
- 同一人的多个群名片（改昵称、加后缀、换头像）会被自动归并成一个成员，报告里显示别名列表。
- 系统消息、机器人、纯表情、撤回提示按规则剔除，剔除条数写进报告的「过滤统计」。

### 分析内核（纯本地，无网络）

- **207 个分析项**：注册在 `app/core/insights/registry.py` 的 `ITEMS`（唯一真源，23 个域 / 18 个设计单元）。每项是一个 `ItemDecl` 声明（id / 名字 / 原语 / 一句人话 / 域 / 档位 / 成本 / 设计单元），算法在 `app/core/insights/` 下的 16 个域文件里，用 `@register_item("域.id")` 注册。**加一项 = 改一个文件的一处**，取舍页、模板引擎、`GET /api/blocks` 全自动跟上；`tools/check_insights.py` 校验清单与程序是否对齐（实测 207/207、退出码 0）。
- **中性 label，不写玩梗**：后端算出来的每项名字都是计量口径（「按消息条数」「按复读条数」），趣味名（「话痨榜」「复读机」）只在前端 `web/src/lib/blockNames.ts` 里 —— 报告本身可以被别处复用，不该把玩梗写死在数据层。
- **互动动作**：「拍了拍」「踢了踢」「戳了戳」这类 `subType=17` 消息单独抽出来（`NormalizedMessage.interact`），动词取群里用得最多的那一个，出一进一出两个榜。
- **复读三榜**：放宽到「同一个人隔几条重复也算」的口径，出**事件榜**（哪句话被反复刷）、**被复读榜**（谁最爱跟着说）、**首发榜**（谁是复读的源头）。
- **短梗与数字串**：短表达通道扫描最多 4 个连续 token，并在挖掘阶段按消息合并少量轻后缀变体（例如“笑死／笑死了／笑死我了”）；数字串清单单列「666 / 233 / 799」这类纯数字表达并计算裸发率。候选由频率与复用信号筛选，最终仍供 recap 取舍。
- **词频与词云**：`jieba_fast` 分词 + 停用词表；「剔除复读内容」后会另出一套 `topWordsNoRepeat`。
- **新词发现**：n-gram 频次 + 左右邻接熵 + PMI，专抓群里的黑话与新人名，而不是把词典词再数一遍。词频重算那一步做过优化：**6.028s → 0.389s（15.5×）**。
- **接龙检测**：识别「A 说一句、B 原样跟一句」的复读链。
- **长梗挖掘**：扫描多词表达并抑制重复的子串候选，区分梗、接龙、通用短语和模板。
- **梗变体归并（实验模块，未接进报告）**：`app/core/variants.py` 已实现三路信号聚类（拼音编辑距离 + 字面 Dice + 左右邻接分布 JS 散度，union-find）和 11 条单元测试，但**它不在 14 段流水线里**，报告里不会出现变体簇。
- **头像走接口**：默认不再把头像塞进报告 —— 分析期只记下 uin，界面和模板按 `/api/avatar/<id>/<uin>` 现取（后端同源代理 `q1.qlogo.cn`，**四个 qlogo 域名都没有 CORS，浏览器不能直连**）。实测 234 人覆盖 234/234、8 并发 1.97s。报告里头像体积 0、覆盖率 100%。仍支持头像 zip（设置里切「头像包」档，压成 96×96 WebP q82，单张 ≤16KB），但**默认关闭**；`none` 档完全不取，全部退成昵称首字。⚠️ 接口档会把 QQ 号明文发给腾讯，界面里有这句提示。

### 可视化

- Vue 3 + Vite + TypeScript 前端，操作页白色简约、报告页深色兜底（靠 `data-surface` 令牌分层）。
- **页面主题已下架**（§1.11）：报告页只吃 `web/src/themes/base.css` 的兜底深色令牌。
  「主题」一词现在只指**报告主题**（`templates/<id>/`）。后端 `GET /api/themes` 与
  `data/themes/*.json` 的自定义主题加载保留着（暂时没有前端消费者），要复活页面主题从这里接回去。
- 榜单、词云、时段分布、成员卡片都是响应式布局。
- **单文件 HTML 导出**（**唯一的导出格式**）：JS/CSS/数据全部内联，产出一个可以直接双击打开的 `.html`，不需要服务器、不需要域名、不上传到任何地方 —— 一个文件即整个报告，怎么分发由你自己决定。**头像不内联**：能连网时直连 `q1.qlogo.cn` 现取，断网就退成昵称首字占位（这样单文件从 2.2 MB 降到 1.4 MB 左右）。
- **报告主题**（`templates/<id>/`）：把「有哪些数据」与「怎么画」拆开。主题只拿到**已经算好的屏树**
  （每屏几个模块、每个模块画哪一项、那一项的前几行），按自己的 `manifest.json` 决定配色、版式、动效。
  现役一份：`ring`（默认，暖金年轮，37 屏）。开发新主题在 `templates/_workshop/` 里做，
  见 [docs/PLAN-THEME-STUDIO.md](../docs/PLAN-THEME-STUDIO.md)。
  `POST /api/export/{id}/html` 一步出单文件。写新主题只看 [`templates/README.md`](templates/README.md)
  与 [`docs/REPORT-TEMPLATE-EDITOR-STANDARD.md`](../docs/REPORT-TEMPLATE-EDITOR-STANDARD.md)。
- **历史报告**：分析过的报告留在 `data/reports/` 并在上传页列出最近 20 份，点一下直接翻；
  删除会连报告 json、索引行和上传的原始导出一起清掉（`data/uploads/<id>.json` 也删）。
- **可取消**：分析中途点取消，会在下一个段边界停下，**磁盘上不留半份报告**（落盘是最后一段）。

#### 候选、编辑与报告

分析完不直接出报告，中间多了一层可以改的东西：

1. **候选页**（`#/analyze/<id>`）—— 只读。看看这一轮算出了什么：消息数 / 成员数 / 项数 /
   候选行数，每项最多 200 行（正式报告默认只留 10 行）。
2. **报告编辑器**（`#/select/<id>`）—— 目前代码中仍是旧素材模型的两栏界面。
   它尚未按现行的模板模块、兼容模块、槽位模块和模块组标准实现；本页不再把旧交互当作需求。
   目标体验与数据关系见 [报告模板与编辑器标准](../docs/REPORT-TEMPLATE-EDITOR-STANDARD.md)。
3. **报告页**（`#/report/<id>`）—— 导出的正式报告。
4. **个人页**（`#/p/<id>` 名单、`#/p/<id>/<地址>` 单卡）—— 每个人的那一份：他在榜上的位置、
   在分析项里的自己、全群纪录。**切片不重算**：直接从已算好的 `blocks.items` 按人筛，所以个人页
   上的数字与报告页逐字节一致。

导出结果写成 `data/reports/<id>.json`
（zip 档才把头像从 `/api/avatar` 的独立文件回填成 data URI；接口档保留 uin，由前端拼 `/api/avatar/<id>/<uin>`）。

plan 的形状（`app/render/plans.py`，`PLAN_VERSION = 3`）：

```jsonc
{
  "version": 3,
  "theme": "ring",           // 这份方案是按哪个主题排的
  "mode": "default",         // default = 只存 overrides；custom = 存完整屏树
  "overrides": {             // 键是「屏 id」或「屏 id.槽号」，值是对这一个模块的改动
    "talkers": { "data": { "limit": 5 } },
    "face-pack.1": { "source": "face.top", "data": { "drop": ["10086"] } }
  },
  "items": null              // 只有 custom 模式才有：完整的屏树 / 分组 / 过渡
}
```

四条容易踩的实现约束：

- **plan 套在隐私裁剪之后**。候选包本身已经过 `apply_privacy`，匿名档（`share` / `public`）里
  行主键是「群友 07」这种假名、`sender_key` 被清空。套用点在 `app/pipeline.py` 的隐私段之后，
  不在 `build_report` 里 —— 否则行级删行 / 改名与值级覆写会**一个都命中不了**（项级开关照旧生效，
  所以这个错很难在界面上看出来）。
- **候选包永远不套 plan**。它要能让你一路撤回到"什么都没改"，被上一轮的取舍污染就退不回去了。
- **改完 ops 必须重算 payload**（`layout.py` 的 `_repaint`）。payload 是建实例那一刻按 ops 算出来的快照，
  只合 ops 不重算，`limit` / `drop` / `rename` 就只改了记录、画面一格不动 —— 预览明明重画了却看不出任何变化。
- **屏树压平后要把分组带出来**。`_flatten` 之后模块组就没了，编辑器再想插屏 / 删屏 / 拖排序时还原不出原来的分组；
  所以每屏额外带 `group` / `groupBoundary` 两个字段（主题画图不看它们）。
**梗与热词的双份归属**：梗榜里每条梗的左右搭配（"喵"、"依旧"这种）如果本身也在热词表里，
会在界面上高亮成 `.is-hot`；反过来热词明细表多一列「出现在梗里」，告诉你有几条梗用了这个词。
两边都只看词面、不看位置。真数据实测：200 条梗里 77 条的搭配命中热词表。

### 隐私与分发

- **三档隐私模式**（`private` / `share` / `public`），在**数据层**裁剪，不是前端遮一遮：
  - `private`（默认）：什么都不隐藏。报告只在本机看，藏起来只会让自己看不懂。
  - `share`：隐藏群号、QQ 号、资源 URL、文件名。
  - `public`：在 `share` 基础上再隐藏群名、精确时间、头像，并把 QQ 号换成「群友 01」这样的**稳定假名**（同一个人在同一份报告里始终是同一个代号）。
- **数据目录有明确规则**：优先用程序目录下的 `data/`（绿色版，拷贝即走）；不可写时退到 `%LOCALAPPDATA%\GroupReport`；**绝不写临时目录、当前工作目录或用户主目录**。可用 `--data-dir` 或环境变量 `GROUPREPORT_DATA_DIR` 覆盖。
- **零上传**：除「AI 点评」这一个可选功能外，程序不发任何网络请求；AI 点评默认关闭，只有你自己填了 API Key 才会调用，且只发送榜单摘要，不发送原始聊天记录。

---

## 2. 快速开始

### 2.1 源码运行（开发/自用）

```bash
git clone https://github.com/ZiHuixi/QQgroup-annual-report-analyzer.git
cd QQgroup-annual-report-analyzer
python -m pip install -e ".[dev]"
python -m app.main
```

浏览器会自动打开 `http://127.0.0.1:<port>`（`--port 0` 表示自动挑空端口）。
只要后端接口、不想要界面时加 `--no-browser`。

常用参数：

| 参数 | 说明 |
| --- | --- |
| `--port PORT` | 指定端口，`0`（默认）= 自动挑一个空闲端口 |
| `--no-browser` | 只起服务，不自动开浏览器 |
| `--plain-browser` | 用普通标签页打开，不用 Edge/Chrome 的 `--app` 窗口模式 |
| `--data-dir DIR` | 数据目录（默认：程序目录下的 `data/`） |
| `--version` | 打印版本号后退出（当前 `2.0.0`） |

可选依赖（按需装，不装也能跑）：

```bash
# Pillow 与 httpx 已包含在基础依赖，用于头像压缩和报告素材获取
pip install -e ".[pinyin]"    # pypinyin：实验模块 variants.py 的拼音通道，不装退回内置同音字表
pip install -e ".[fastjson]"  # ijson + orjson：超大导出流式解析、更快的 JSON
```

### 2.2 前端构建（要改界面时才需要）

```bash
cd web
npm install
npm run build        # vue-tsc 类型检查 + vite build + 生成单文件版
```

产物在 `web/dist/`，后端启动时自动挂载。**仓库不提交 `web/dist/`**（见 `.gitignore`），
所以源码运行时如果没有构建过前端，`/` 会是 404 —— 先跑一次 `npm run build`，
或者直接用下面的桌面版。

### 2.3 桌面版（推荐给非开发者）

到 Releases 下载 `GroupReport-v2.0.0-win64.zip`，解压到任意目录，双击 `GroupReport.exe` 即可。
双击后会弹出一个黑色控制台窗口，**窗口里会打印访问地址**（形如 `http://127.0.0.1:8765`），
浏览器一般会自动打开；万一没打开，把这个地址粘到浏览器地址栏就行。
**关掉这个控制台窗口就退出程序**（页面上也有「退出程序」按钮）。
绿色版：整个目录拷走就能用，数据在 `GroupReport/data/`。

自己打包：

```bash
python tools/build.py              # 正式构建（带控制台窗口，双击出黑窗并显示访问地址）
python tools/build.py --windowed   # 无控制台构建（没有窗口可关，不推荐）
python tools/build.py --no-zip     # 只出目录，不压 zip
```

产物 `dist/GroupReport/GroupReport.exe` + 同级 `web/dist/`，另有一个 `dist/GroupReport-v2.0.0-win64.zip`。

---

## 3. 从 v1 升级

**v2 是一次重写，不是改造；v1 的代码已经从仓库里删掉了。**

| | v1（旧） | v2（当前） |
| --- | --- | --- |
| 后端 | Flask + `backend/app.py` | FastAPI + `app/server.py` |
| 前端 | `frontend/`（旧脚手架） | `web/`（Vue 3 + Vite + TS） |
| 存储 | MySQL（可选 JSON） | SQLite（`data/groupreport.db`），无需外部服务 |
| 启动 | `start.bat` 拉起前后端两个进程 | `python -m app.main`，单进程 |
| 报告 | Jinja2 模板服务器渲染 | 后端算数据、前端渲染、**唯一交付物是单文件 HTML** |
| 解析 | 读 `content.text`（渲染结果） | 读 `elements`（真实零件） |

- **v1 全部代码已删除**：`analyzer.py` / `personal_analyzer.py` / `report_generator.py` /
  `image_generator.py` / `utils.py` / `logger.py` / `main.py` / `config.example.py` /
  `start.bat` / `backend/` / `frontend/` / `templates/` / `resources/` /
  `Dockerfile` / `docker-compose.yml` / `DOCKER.md` / `requirements.txt`。
  不留兼容层、不留 `if old_version`、不留 deprecated 分支。
- **要看旧实现**：完整归档在 git tag `upstream-base`，`git checkout upstream-base` 即可。
- **数据目录**：v1 把产物写到 `runtime_outputs/` 和 `exports/`；v2 统一在 `data/`
  （`uploads/` / `reports/` / `candidates/` / `plans/` / `exports/` / `cache/` / `logs/` + `groupreport.db`）。
  升级不需要迁移旧数据，两边互不干扰；旧目录留着不影响运行。
- **v1 的 Docker 部署没有了**。v2 是桌面应用（`GroupReport.exe`），不以服务端形态分发；
  `upstream-base` 里的 Dockerfile 随时可以拿回来，但它跑的是 v1 的代码。

---

## 4. 目录结构

```text
repo/
├─ app/                     # v2 主程序（Python 包）
│  ├─ main.py               # 入口：解析参数、起服务、开窗口
│  ├─ launcher.py           # uvicorn 启动器（挑端口 / 等就绪 / 打开浏览器）
│  ├─ server.py             # FastAPI 装配：/api 路由 + web/dist 静态资源 + SPA catch-all
│  ├─ pipeline.py           # 14 段流水线（见下）
│  ├─ api/                  # HTTP 层
│  │  ├─ jobs.py            #   任务登记表：建任务、跑流水线、SSE 进度、取消标志
│  │  └─ reports.py         #   上传 / 列表 / 读取 / 取消 / 删除 / HTML / 词表 / 主题 / AI
│  ├─ core/                 # 分析内核（纯计算，不碰 IO）
│  │  ├─ segment.py         #   分词封装（jieba_fast，回退 jieba）+ 停用词
│  │  ├─ words.py           #   词频、新词发现（PMI + 邻接熵）、词频重算
│  │  ├─ stats.py           #   13 个常规榜
│  │  ├─ extra.py           #   手滑榜 + 文件三榜 + 互动两榜 + 复读两榜
│  │  ├─ chains.py          #   复读接龙检测
│  │  ├─ repeat.py          #   复读三榜（事件 / 被复读者 / 首发者）
│  │  ├─ emoji.py           #   表情维度 22 个顶层键（总览 / 之最 / 分布 / 冷门 / 传染 / 分类 / 复读 / 混搭 / 裸发 / 彩带 / 极端）
│  │  ├─ shortmeme.py       #   短梗通道 + 数字串清单
│  │  ├─ memes.py           #   长梗挖掘与分类（含阶段 1 缓存）
│  │  ├─ wordpair.py        #   拼词候选（两个字粘成一个词）
│  │  ├─ variants.py        #   梗变体归并（实验模块，未接进流水线）
│  │  └─ resources/         #   随包分发的停用词表
│  ├─ ingest/               # 读入与清洗
│  │  ├─ qce.py             #   QCE 导出解析（json / ijson / orjson）
│  │  ├─ elements.py        #   消息元素（文本/图片/文件/合并转发）提取
│  │  ├─ filters.py         #   系统消息、机器人、空消息过滤
│  │  ├─ identity.py        #   同一人多个群名片归并
│  │  ├─ models.py          #   NormalizedMessage 等中间结构
│  │  └─ privacy.py         #   三档隐私裁剪
│  ├─ render/               # 报告组装
│  │  ├─ report.py          #   report.json 结构
│  │  ├─ themes.py          #   主题变量清单 + 自定义主题加载（前端已无消费者，保留接口）
│  │  ├─ avatars.py         #   头像压缩与 data URI 内嵌
│  │  ├─ candidates.py      #   候选包落盘（candidates/<rid>/ + avatars/*.webp）
│  │  ├─ plans.py           #   取舍方案：归一化 normalize_plan / 套用 apply_plan
│  │  ├─ templates.py       #   模板单文件渲染（内联 css / js / data / manifest / 头像）
│  │  └─ ai.py              #   OpenAI 点评（可选、默认关闭）
│  └─ infra/                # 基础设施
│     ├─ paths.py           #   数据目录解析（绿色版 / LOCALAPPDATA）
│     ├─ db.py              #   SQLite 存取
│     └─ log.py             #   日志
├─ web/                     # 前端（Vue 3 + Vite + TS）
│  ├─ src/                  #   源码（views / components / themes(令牌) / store）
│  │  ├─ views/             #    Upload / Analyze / Select / Report / Members / Person / Settings
│  │  ├─ components/        #    Select 页三件：LibraryPane（素材库）/ PageEditor（预览即版式条）/ GearPanel（齿轮面板）
│  │  └─ lib/plan.ts        #    屏树的本地镜像（normalizePlan / materialize / setOverride，与后端逐条对齐）
│  └─ scripts/              #   构建辅助（单文件打包、自检、mock）
├─ templates/               # 报告主题（打包时拷到 exe 同级）
│  ├─ _shared/              #   共享渲染层：util → primitives → stage（530 行舞台运行时）
│  ├─ _toolkit/             #   作者套件（只读）：AGENT.md 开工手册 / QUESTIONING.md 提问手册 / GUIDE / 合成数据
│  ├─ _workshop/            #   主题开发工作区（不入库、不进包）：<id>/ 里写、refs/<id>/ 里收参考
│  ├─ ring/                 #   默认主题（暖金年轮，37 屏，39 个模块）
│  └─ README.md             #   主题目录入口
├─ tests/                   # pytest 用例（48 个 test_*.py / 1271 条 + 夹具）
├─ tools/
│  ├─ build.py              # PyInstaller 打包脚本
│  ├─ build.spec            # 打包配置
│  ├─ check_theme.py        # 主题校验器（41 条规则，8 组）
│  ├─ preview.py            # 预览：把主题渲染成单文件 HTML
│  ├─ theme.py              # 主题开发工作台（list / new / refs / render / shoot / check / publish）
│  └─ entry.py              # 打包入口（调 app.main:main）
├─ pyproject.toml           # 打包配置、依赖、pytest/ruff 设置
└─ LICENSE                  # AGPL-3.0
```

### 流水线 14 段

| # | 阶段 | 做什么 |
| --- | --- | --- |
| 1 | `load` | 读导出文件、解头像 zip |
| 2 | `identity` | 合并同一人的多个群名片 |
| 3 | `filter` | 剔除系统消息与机器人 |
| 4 | `segment` | 分词 |
| 5 | `words` | 发现新词与热词 |
| 6 | `stats` | 计算 13 个常规榜（候选包里按 `candidate_top_n` 宽口径建，渲染时再切） |
| 7 | `emoji` | 扫表情维度（22 个顶层键：总览 / 之最 / 分布 / 冷门 / 传染 / 分类 / 复读 / 混搭 / 裸发 / 彩带 / 极端） |
| 8 | `memes` | 挖长梗 + 短梗 + 数字串 |
| 9 | `chains` | 找接龙与复读 |
| 10 | `insights` | 算 207 个分析项（`app/core/insights/`，23 个域 / 18 个设计单元） |
| 11 | `avatars` | 处理头像 |
| 12 | `render` | 组装报告 |
| 13 | `privacy` | 隐私裁剪（段内顺带组装候选包，不单独占一段） |
| 14 | `save` | 写入报告文件 |

---

## 5. 开发

### 5.1 环境

- Python **3.10+**（实测 3.11.5）
- Node **18+**（只在改前端时需要；实测 22.22.0）

### 5.2 装依赖

```bash
python -m pip install -e ".[dev]"
```

`[dev]` 里有 `pytest`、`httpx`（FastAPI TestClient 需要）、`pyinstaller`；
代码检查用的 `ruff` 单独放在 `[lint]` 里（离线环境装不上 ruff 时不该拖垮开发环境）：

```bash
python -m pip install -e ".[dev,lint]"   # 需要跑 ruff 时
```
**依赖只有一个来源：`pyproject.toml`。** v1 那份扁平 `requirements.txt`
（还带着 jinja2 / playwright / python-dotenv / pymysql）已经随 v1 一起删掉了，
别再`pip install -r requirements.txt`。

### 5.3 跑测试

```bash
python -m pytest tests/ -q
```

Windows 上中文断言信息需要 UTF-8 输出，否则 pytest 自己会抛 `UnicodeEncodeError`：

```bash
# PowerShell
$env:PYTHONIOENCODING = "utf-8"; python -m pytest tests/ -q
# cmd
set PYTHONIOENCODING=utf-8 && python -m pytest tests/ -q
# bash
PYTHONIOENCODING=utf-8 python -m pytest tests/ -q
```


> 本机还有两个必须加的参数：`-o addopts=""`（pyproject.toml 的 `addopts="-q"` 会吞掉汇总行）与
> `-p no:cacheprovider`（`repo/.pytest_cache` 建不出来时，pytest 收尾的 `mkdtemp` 会空转，全 PASSED 后卡在 96%）。
其中 P0 / P1 级的**全部已修**并补了回归用例，剩下的都是「不影响正确性、但值得记一笔」的行为说明。

需要真数据的用例统一打 `@pytest.mark.real`，并靠环境变量 `GROUPREPORT_REAL_EXPORT` 指向真实导出文件后才会跑：

```bash
GROUPREPORT_REAL_EXPORT=/path/to/export.json python -m pytest tests/ -q -m real
```

### 5.4 代码检查

```bash
python -m ruff check app/          # 需先 pip install -e ".[lint]"
```

`pyproject.toml` 里只开了 **E9 / F63 / F7 / F82** 四条「一定是 Bug」的规则
（未定义名、语法错误、`==` 写成 `=`、`__future__` 位置错）。
没有开全量 E/F/W：现有 `app/` 上大约有 90 条风格问题（长行 24 条、未用 import 约 41 条、空 f-string 27 条），
强推风格门禁只会让 PR 全红。想收紧就改 `[tool.ruff.lint] select`，然后一次性格式化。

### 5.5 前端

```bash
cd web
npm install
npm run dev        # 开发服务器（5173，后端已放行这个源的 CORS）
npm run build      # 构建到 web/dist/
npm run typecheck  # 只跑 vue-tsc
```

后端 `app/server.py` 只从 `<program_dir>/web/dist`（或 `dist-single`）读静态资源；
开发时请让 Vite 的 dev server 代理 `/api` 到后端端口。

### 5.6 持续集成

`.github/workflows/ci.yml`：push / PR 到 `main`、`v2` 时触发，
Python **3.10 / 3.11 / 3.12** × **ubuntu-latest / windows-latest** 六格矩阵，
每格 15 分钟超时。步骤是「装依赖 → `python -m app.main --version` 冒烟 → `pytest tests/ -q` → 可选 ruff」。
CI 里**不构建前端**：没有 `web/dist/index.html` 时 SPA 相关用例会自动 skip，不影响后端逻辑的验证。

### 5.7 HTTP 接口

**39 条** `/api` 路由，全部在 `app/api/reports.py` 的同一个 `APIRouter(prefix="/api")` 里。没有 OpenAPI 页面
（`docs_url=None`），要看结构就读 `app/api/reports.py` 里的路由声明；`tests/test_api.py` 的
`test_openapi_暴露全部_api_路由` 钉住了完整清单。

> `/`、`/favicon.ico`、`/{path:path}` 三条在 `app/server.py`，是静态资源与 SPA 兜底，不在这张表里。

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| POST | `/api/report` | 上传导出，起后台分析，返回 `report_id` |
| POST | `/api/report/sync` | 同步分析（命令行/测试用，8 万条要等约 20s） |
| GET | `/api/reports` | 历史报告列表（`?limit=50`），每行带 `exists` |
| DELETE | `/api/reports/{id}` | 删报告：json + 索引行 + 上传原件 + 候选包 + 个人页切片 |
| POST | `/api/report/{id}/cancel` | 请求取消（段边界生效，不立刻杀线程） |
| GET | `/api/report/{id}` | 取整份报告 JSON |
| GET | `/api/report/{id}/status` | 任务快照（stage / progress / done / cancelled） |
| GET | `/api/report/{id}/events` | SSE 进度流（`progress` / `done` / `error` / `cancelled`） |
| GET | `/api/report/{id}/html` | 单文件 HTML（把数据内联进 `standalone.html`），交给浏览器下载 |
| GET | `/api/report/{id}/words` | 热词 + 拼词建议 |
| POST | `/api/report/{id}/words/merge` | 把拼词候选写进本机词表（下次分析生效） |
| POST | `/api/report/{id}/export` | 遗留接口：把 PNG / HTML **写到服务端 `data/exports/`**，返回绝对路径。**产品只把单文件 HTML 当交付物**，PNG 这一档已无前端入口，保留仅为兼容 |
| POST | `/api/report/{id}/export/html` | 单文件 HTML 由后端拼、后端写进 `data/exports/`（不经过浏览器） |
| GET | `/api/report/{id}/exports` | 这份报告已经导出过哪些文件 |
| POST | `/api/export/reveal` | 在资源管理器里定位一个导出文件（路径必须落在 `data/exports/` 内） |
| GET | `/api/avatar/{id}/{name}` | 头像。`name` 是 `a0001.webp` 时读候选包文件；是纯数字 uin 时现取腾讯接口（服务端代理 + 内存缓存 512 条 / 24h，腾讯默认灰头像 md5 命中则 404 走首字占位） |
| GET | `/api/candidates/{id}` | 候选包（与正式报告同形，207 项、每项 200 行、头像给文件名） |
| GET | `/api/blocks` | 分析项全集（207 项 + 23 域 + 18 设计单元 + 每项的默认开关），取舍页据此画控件 |
| GET | `/api/plan/{id}` | 这份报告的取舍方案；没改过返回 `{"plan": null}`（**不是 404**） |
| POST | `/api/plan/{id}` | 存取舍方案（归一化后落 `data/plans/<id>.json`；传 `null` = 清空） |
| POST | `/api/export/{id}` | 把候选包套上 plan，写成正式报告（覆盖 `data/reports/<id>.json`），顺带重建个人页切片 |
| GET | `/api/templates` | 可用主题列表（`templates/<id>/manifest.json` 的摘要：屏数 / 模块数 / 槽位模块数 / 组数 / 主色）+ 默认主题 id（清单里 `"default": true` 的那份，都没写时按 id 字母序取第一个） |
| GET | `/api/templates/{id}` | 单个主题的素材库（modules / slotModules / groups / motions / defaultMotion / defaultPlan / page），编辑器左栏据此画「能拖什么」。形状见 [统一标准](../docs/REPORT-TEMPLATE-EDITOR-STANDARD.md) §6.2–§6.3 |
| POST | `/api/export/{id}/html` | 套 plan 后按模板渲染成**单文件 HTML**（数据/样式/脚本全内联，`file://` 直开；头像不内联，能联网就现取、断网用首字），写进 `data/exports/` |
| POST | `/api/preview/{id}/html` | 按**请求体里带的 plan** 渲染一份 HTML 直接返回（取舍页的实时预览）。刻意不读盘上 plan、不写报告、不写 `data/exports/`，响应头 `no-store` |
| POST | `/api/layout/{id}` | 按请求体里的 plan 算扁平屏树（每屏带 modules / motion / groupBoundary），编辑器据此画版式条。注入 `viewport=flat` |
| GET | `/api/themes` | 4 套内置页面主题 + `data/themes/` 里的自定义主题（**前端已无消费者**，页面主题已下架） |
| GET | `/api/persons/{id}` | 个人页名单：每人一个地址 + 名字 + 条数（三档寻址都认） |
| GET | `/api/persons/{id}/{address}` | 单个人的卡：在榜上的位置 / 分析项里的自己 / 全群纪录 |
| POST | `/api/persons/{id}/lookup` | 用 QQ 号查个人卡（hmac 档下由服务端算摘要，密钥不出本机） |
| GET | `/api/persons/addressing` | 当前寻址档 + 可选档 + 是否已生成密钥 |
| POST | `/api/persons/addressing` | 换寻址档（`uin` / `key` / `hmac`） |
| GET | `/api/params` | 参数注册表（12 组 / 145 个参数的默认值、范围、说明、重跑层）+ 我的默认值 |
| GET | `/api/params/{id}` | 这份报告当前用的那一组参数（读 `candidates/<id>/params.json`） |
| POST | `/api/params/defaults` | 把我的默认参数存进 SQLite `meta` 表（key `params.defaults`） |
| POST | `/api/reanalyze/{id}` | 只重跑脏层：body 带整份参数快照，服务端自己 diff；没变返回 `stage: "unchanged"` |
| POST | `/api/ai/copy` | AI 点评（要带 `X-API-Key`，失败即降级） |
| GET | `/api/alive` | 前端心跳（桌面壳据此判断窗口还开着；无 IO、无锁竞争） |
| POST | `/api/shutdown` | 页面按钮请求退出（挡跨站来源与 DNS rebinding，由桌面壳 orderly 收尾） |
| GET | `/api/health` | `{ok, version, data_root, portable, reports, indexed}` |

取消的语义值得单独说一句：它是**请求**不是**命令**。接口立刻返回 `cancelled: true`
表示标志已置上，真正的停止发生在下一个段边界（最长一段 `words` 约 2.2 秒，`memes`
约 1.8 秒），前端要等 SSE 的 `cancelled` 事件才算确认。换来的是「报告要么完整、要么不存在」：
落盘是最后一段，中途停下不会留下半份 json。

---

## 6. 隐私说明

这是本项目的核心设计，值得单独讲清楚。

**默认 `private` 模式什么都不隐藏。** 这不是偷懒，而是刻意的：报告只在你本机打开，
把群名和昵称涂黑只会让自己看不懂。**隐私是导出分享时的事，不是分析时的事。**

只有当你把报告发给别人（`share`）或打算发给很多人（`public`）时，才需要脱敏，此时：

| 字段 | `private` | `share` | `public` |
| --- | --- | --- | --- |
| 群号 `group_id` | 原样 | 隐藏 | 隐藏 |
| QQ 号 `uin` | 原样 | 隐藏 | 隐藏（换成「群友 01」稳定假名） |
| 文件名 `filename` | 原样 | 隐藏 | 隐藏 |
| 群名 `group_name` | 原样 | 原样 | 隐藏 |
| 精确时间 `precise_time` | 原样 | 原样 | 隐藏 |
| 头像 `avatar` | 原样 | 原样 | 隐藏 |

「稳定假名」的意思是：同一个 uin 在同一份报告里永远是同一个「群友 NN」，
跨榜单能对上号，但看不出是谁。

裁剪发生在 `app/ingest/privacy.py`，是**数据层**的：被裁掉的字段根本不会进入
`report.json`，也就不会出现在导出的 HTML 里。前端拿不到就渲染不出来，不存在「藏起来但还在 DOM 里」的问题。

> **为什么没有「资源链接」这一项**：报告里根本不存图片/文件的 URL。分析阶段只在内存里
> 取域名（`media.cards` 的 `key` 是 `b23.tv` 这种），URL 本身从不落盘 —— 所以没有可隐藏的东西。
> 唯一带 URL 的是群头像 `meta.group_avatar`，它是头像，归在下面 `avatar` 那一档。

**其他几条边界：**

- 除了可选的「AI 点评」，程序不发起任何外部网络请求。
- AI 点评默认关闭；开启需要你自己填 API Key（存在本机设置里），且只发送**已经算好的榜单摘要**，不发送原始聊天记录。
- 数据目录只写 `<程序目录>/data` 或 `%LOCALAPPDATA%\GroupReport`，**不写临时目录、不写当前工作目录、不写用户主目录**。
- 上传的原始导出文件在你**删除报告**时会一起清掉（`DELETE /api/reports/{id}` 顺手删 `data/uploads/<id>.json`）；
  只删除报告文件、不删索引的情况不会发生 —— 反过来「索引删不掉但文件删掉了」是允许的，文件没了就算没了。
  `data/candidates/<id>/`（候选包）与 `data/exports/<id>-*`（导出产物）也一起清除：前者是分析中间产物，
  后者里嵌着完整报告 JSON，留着就是没人认领的数据副本。

### 6.1 唯一的交付物：单文件 HTML

**产品只认一种导出格式 —— 单文件 HTML**（模板渲染出来的那份，JS/CSS/数据全内联，双击就能开）。
它同时是最省事的分享方式：整个报告就是一个文件，用户自己决定放哪、发给谁，**不需要服务器、不需要域名、也不上传到任何地方**。生成器本身是桌面程序，不提供托管、不提供分享链接，这一条是设计决定而不是没做完（论证见 [`_archive/托管平台可行性评估.md`](../_archive/托管平台可行性评估.md)）。

点「导出报告」时，文件**不由浏览器保存**，而是后端写到 `data/exports/`，
再把绝对路径回给界面，提示条上显示「已保存到 `<目录>`」，旁边给一个「打开所在文件夹」。

这不是随意选择。早先的版本把落盘交给浏览器原生 `<a download>`，在受限环境里 Chrome 会弹
「没有权限在此位置保存文件」—— 失败发生在浏览器进程内部，程序既拿不到异常也写不进日志，
用户只能看到一句系统对话框。改成后端写盘是确定性的：接口返回 200 就一定有这个文件。

> **PNG 那一档已退场**：`/api/report/{id}/export` 仍接受 `.png`（`app/render/exports.py` 的 `EXPORT_SUFFIXES`），
> 但前端早已没有入口，`Report.vue` 的 PNG / 打印按钮在 §1.11 就删掉了。
> 保留它只是为了不改动既有测试与历史产物，**不是支持的导出格式**。

本地文件模式（直接把 `report.json` 拖进网页、没有后端 id）没有后端可用，仍走浏览器下载，
提示语里会写明「存到哪由浏览器决定」。

---

## 7. 许可证

[GNU Affero General Public License v3.0](LICENSE)（AGPL-3.0）。

Copyright (C) 2025 ZiHuixi & yujingkun1。

简单说：你可以自由使用、修改、分发，但**如果你把它做成网络服务供他人使用，必须公开修改后的源码**。
这是一份个人项目，选 AGPL 是为了防止有人拿它做闭源的付费群报告服务。

---

## 8. 致谢



---

## 9. 免责声明

本项目仅用于**自己所在的群、且已获得群成员知情同意**的聊天记录分析。
请勿用于分析他人聊天记录、请勿公开传播包含他人隐私的报告。
导出与使用数据前请遵守当地法律法规与群规。
