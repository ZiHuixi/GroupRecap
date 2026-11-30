<p align="center">
  <img src="docs/branding/grouprecap-lockup.svg" width="420" alt="GroupRecap">
</p>

<h1 align="center">把群聊，整理成一份大家能回看的报告</h1>

<p align="center">
  用一段 QQ 群聊记录，做一份可编辑的群聊回顾，为每位成员生成自己的回顾页。<br>
  从发言、作息到群里的梗和表情包，选出值得回看的内容，分享成网页或海报。
</p>

<p align="center">
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/badge/license-AGPL--3.0-237a70?style=flat-square"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white">
</p>

<p align="center">
  <a href="#开始使用">开始使用</a> ·
  <a href="#报告预览">报告预览</a> ·
  <a href="#报告可以看什么">分析内容</a> ·
  <a href="#常用操作">常用操作</a> ·
  <a href="#隐私与数据">隐私与数据</a> ·
  <a href="#技术与开发">技术与开发</a>
</p>

## 开始使用

### 1. 启动工作台

已有 Windows 完整包时，把整个 ZIP 解压到普通文件夹，再打开 `GroupRecap.exe`。保留同级的 `_internal`、`web`、`templates` 和包内运行文件。完整包自带 NapCat，直接获取记录时需要本机安装 QQ。应用会尝试打开浏览器。若没有自动打开，可访问控制台显示的本机地址。

可在 [GitHub 发布页](https://github.com/ZiHuixi/GroupRecap/releases)查看是否已有对应版本的 Windows 完整包。已有本版源码时，也可以[从源码运行](#从源码运行)或[自行打包](DEVELOPMENT.md#windows-打包)。

「设置 → 关于与更新」可查看应用和已安装模板的版本。点击「检查更新」会请求 GitHub 发布列表，发现新版时可打开发布页手动下载。内置模板随应用包交付。

### 2. 在「聊天记录」添加一段群聊

| 入口 | 操作 |
| --- | --- |
| **从 QQ 获取** | 先退出另行启动的 QQ。打开「从 QQ 获取」，点击「启动连接」，在 QQ 窗口完成登录或扫码验证。点击「读取群列表」，选群和日期，可勾选「同时预取报告素材」，然后点击「获取聊天记录」。 |
| **导入文件** | 已有 QQ Chat Exporter 导出的群聊标准 JSON 时，可选择或拖入一份文件，单次上限为 512 MiB。「导入日期」留空时使用文件中的全部日期。检查范围和隐私后，点击「开始分析」。 |

采集日期按北京时间计算，包含起止两天。选到当天时，截止到创建任务的时刻。源码运行时，如页面提示环境尚未准备，可在「从 QQ 获取」里指定本机的 NapCat Framework 目录并点击「准备运行环境」。[获取、续传与补图说明](docs/NAPCAT_USAGE.md)

### 3. 开始分析并确认文字结果

采集完成后，在记录详情点击「开始分析」，选择要纳入报告的日期、统计规则和分析快照隐私，再点「开始分析此记录」。文件导入会直接进入分析任务。若采集记录显示「已保存 · 有提示」，可以先查看疑似缺口和未展开转发，再决定是否用已保存的记录做报告。

分析完成后打开「文字审核」。可搜索词语、表达和数字，点「查原文」核对使用场景，展开「统计依据与写法」查看分词、变体和计数。遇到误拆或重复写法，可调整合词、拆分、归并或排除规则，再应用修改。核对完成后点击「确认文字结果，继续」。

### 4. 选择主题并编辑报告

在「选模板」页选中主题，点击「使用此模板，进入编辑」。在「版式编辑」中切换「群聊报告」和「个人报告」，用内容库增删、移动或替换模块，并在预览中检查效果。个人报告共用一套个人版式，切换预览成员即可核对不同成员的数据和页面。

需要图片时可打开「报告素材」补取。想加入旁白或短评时可打开「AI 文案」，检查草稿后采用。默认版式可以直接预览和导出，AI 文案按需使用。

### 5. 检查隐私并导出

回到「版式编辑」，点击「导出报告」。从「群内分享」或「公开传播」预设开始，按需调整成员资料、时间、聊天原文和个人报告的可见范围。在「分享预览」确认实际展示的文字、图片和入口，然后点击「导出站点 ZIP」。

- **本地阅读**：解压 ZIP，双击 `index.html`。报告主体可离线阅读，普通远程头像需要网络。
- **发链接给群友**：把解压后的完整目录上传到静态托管，分享站点地址。读者可以从群聊报告进入允许分享的个人回顾。
- **发图片到群里**：在应用了最终分享隐私的报告中，使用标准主题的海报入口保存群聊或个人 PNG。正式托管的页面可在海报中加入当前页二维码。

## 报告预览

| 群聊回顾 | 个人回顾 |
| --- | --- |
| **截图占位**<br>此处后续补充群聊阅读页 | **截图占位**<br>此处后续补充个人阅读页 |
| 从全群的活跃日、成员对照和互动关系，一路看到热词、表情包和群聊纪录。 | 从一位成员的发言、作息、常用表达和互动对象，回看其在群里的经历。 |

标准主题按数据和隐私设置决定实际出现的页面。群聊有分章节的叙事和数据总览，个人回顾会按成员的有效数据取舍页面。[标准主题的默认章节与交互](templates/standard/README.md)

## 报告可以看什么

项目分析目录涵盖 **23 个域、154 个分析项**。下表按使用场景给出报告中的代表性问题。每个域内的项目、计数方式、样本条件和输出都可在[分析项目录](docs/ANALYSIS_CATALOG.md#按域查找)逐项查阅。

| 想回看什么 | 对应分析域 |
| --- | --- |
| 群里有多少消息、哪些天热闹、谁常出现？ | [群级元信息](docs/ANALYSIS_CATALOG.md#domain-group)、[时间作息](docs/ANALYSIS_CATALOG.md#domain-time)、[生命周期](docs/ANALYSIS_CATALOG.md#domain-life)、[对比排名](docs/ANALYSIS_CATALOG.md#domain-cmp) |
| 大家怎么发消息、主要和谁聊？ | [消息行为](docs/ANALYSIS_CATALOG.md#domain-msg)、[社交网络](docs/ANALYSIS_CATALOG.md#domain-social)、[关系情感](docs/ANALYSIS_CATALOG.md#domain-rel)、[行为画像](docs/ANALYSIS_CATALOG.md#domain-person) |
| 聊过什么话题、流行过哪些口头禅和复读？ | [语言文本](docs/ANALYSIS_CATALOG.md#domain-word)、[话题语义](docs/ANALYSIS_CATALOG.md#domain-topic)、[梗文化](docs/ANALYSIS_CATALOG.md#domain-meme)、[群史考古](docs/ANALYSIS_CATALOG.md#domain-hist) |
| 常发哪些图片、表情和表情包？ | [媒体文件](docs/ANALYSIS_CATALOG.md#domain-media)、[表情总览](docs/ANALYSIS_CATALOG.md#domain-emote)、[QQ 自带表情](docs/ANALYSIS_CATALOG.md#domain-face)、[商城表情](docs/ANALYSIS_CATALOG.md#domain-market)、[表情包](docs/ANALYSIS_CATALOG.md#domain-pack)、[Unicode 表情](docs/ANALYSIS_CATALOG.md#domain-emoji) |
| 有哪些群聊纪录和趣味比较？ | [极端纪录](docs/ANALYSIS_CATALOG.md#domain-rec)、[可玩性](docs/ANALYSIS_CATALOG.md#domain-play)、[跨维度](docs/ANALYSIS_CATALOG.md#domain-cross) |
| 数据里有哪些消息结构、覆盖和缺失情况？ | [结构统计](docs/ANALYSIS_CATALOG.md#domain-struct)、[数据质量](docs/ANALYSIS_CATALOG.md#domain-qa) |

例如，群聊行为字母卡用 **E/I**、**N/S**、**F/T**、**J/P** 表示成员在主动互动、长消息、视觉表达和活跃日覆盖上的群内相对位置，供趣味回顾。样本不足时可能没有字母结果。各维度的分母、分界和样本门槛见[行为字母卡的统计口径](docs/ANALYSIS_CATALOG.md#item-play-mbti)。

## 常用操作

| 遇到的情况 | 在哪里处理 |
| --- | --- |
| **QQ 断开，或想补采更多日期** | 在「聊天记录」打开原任务，点「继续获取」或「更新日期范围」。补采会保留已完成区间，已有报告仍引用原数据版本。要让新增消息出现在报告中，从更新后的记录再发起一次分析。 |
| **统计数字、日期或纳入的成员需要修正** | 用编辑器里的「数据校对」或「统计规则」调整并重新分析。原主题与版式会沿用，新结果需要再次完成文字审核。 |
| **只想调整页面或隐藏一条榜单记录** | 用「版式编辑」调整，保留原统计值和名次。若希望之后分析同一群时沿用某个合词，可在文字审核中选择「下次分析本群也使用」。 |
| **报告里有缺图** | 在「报告素材」查看需求和失败原因，可调整总量、每位成员的图片上限和压缩尺寸，再点击「应用并重算」和「获取素材」或「获取缺失图片」。直接采集的记录可能需要连接原 QQ 账号来补取图片。导入文件可从「设置 → 数据来源 → 导入记录补图」查找本机缓存或补图连接。过期或无法定位的图片会保留缺图状态，统计仍可使用。 |
| **想找回之前做过的报告** | 打开「报告列表」继续编辑，也可以在「聊天记录」查看同一段记录生成过的分析。 |
| **想留一份聊天归档** | 对已保存的采集记录点击「保存聊天快照」，可另存为 `.jsonl.zst`。如果要换机后继续编辑、补图或重算，请[备份实际数据目录](#隐私与数据)。 |

### 可选的 AI 文案

编辑器支持按群聊或所选成员批量生成，也可以逐屏重写。两种方式生成的文案都先进入草稿，报告导出使用已经采用且仍有效的文案。

- **应用内生成**：到「设置 → AI 文案」填写接口、模型和密钥。回到编辑器查看预算和发送内容，再启动生成。
- **外部工具生成**：在编辑器复制分批提示词，或导出含所选图片的任务 ZIP。交给你使用的 AI 工具后，把结果粘贴或导回 GroupRecap。这个方式无需在 GroupRecap 配置 API。

启用内容联动或识图时，发送内容可能包括聊天节选或选中的图片。提交前可以逐批查看；实际费用以所使用的服务商账单为准。[AI 文案、发送内容和费用](docs/AI-COST.md)

## 隐私与数据

消息归档、统计和报告渲染在本机执行。主动连接 QQ、在线获取素材或使用 AI 时，会访问对应服务。

| 哪一步 | 设置影响什么 |
| --- | --- |
| **分析快照隐私** | 决定保存的分析快照保留哪些字段，影响后续文字审核和编辑。原始聊天记录仍保存在本机。要在快照里恢复已经隐藏的字段，可以从原始记录重新分析。 |
| **分享隐私** | 决定分享预览和本次导出包含什么。关闭个人报告会移除个人入口及个人阅读数据。隐藏聊天原文后，热词、梗和汇总统计仍可能展示。以后更改设置时，需重新导出并替换已经分享的文件。 |

**备份或换机时**，从启动日志确认实际数据目录，退出应用并等待任务结束，再复制整个目录。关闭网页后后台应用仍可能运行。自制主题也要随备份保留，AI 接口、密钥和费率需在新浏览器中重新设置。站点 ZIP 适合存档和阅读，继续编辑或重算需要恢复本机数据。[数据目录、备份和清理](docs/CORPUS-OPERATIONS.md)

## 技术与开发

### 从源码运行

需要 Python 3.10+、Node.js 22 和 npm。使用包含 `app/` 和 `web/` 的本版源码，在仓库根目录执行：

```powershell
python -m pip install -e ".[dev]"
npm --prefix web ci
npm --prefix web run build
python -m app.main
```

可用 `--port 8765` 指定端口、`--no-browser` 关闭自动打开浏览器、`--data-dir` 指定本机数据目录。[开发模式、测试和浏览器验收](DEVELOPMENT.md#运行与验证) · [Windows 打包](DEVELOPMENT.md#windows-打包)

### 业务与分析架构

```text
NapCat 采集 / 文件导入
        ↓
本机消息库 → 版本与冻结数据集
        ↓
数据源 → 指标 → 分析配方 → Analysis
        ↓
文字审核 → 报告 Plan → Scene → 群聊与个人站点
```

来源适配器将记录规范化并写入本机消息库。分析读取指定版本的冻结数据集，按数据、参数和计算版本复用可用产物。文字审核确认分析结果，报告 Plan 保存版式选择，Scene 将已发布的 `Analysis` 绑定到主题模块。站点交付时应用分享隐私，并打包页面、阅读数据和素材。[项目业务流程与数据契约](docs/ANALYSIS_ARCHITECTURE.md)

| 要做的事 | 入口 |
| --- | --- |
| 查分析方法、具名输出和计算边界 | [分析项目录](docs/ANALYSIS_CATALOG.md)、[分析架构](docs/ANALYSIS_ARCHITECTURE.md) |
| 修改采集、导入和消息存储 | [`app/napcat/`](app/napcat/)、[`app/ingest/`](app/ingest/)、[`app/corpus/`](app/corpus/) |
| 修改指标与分析配方 | [`app/declare/`](app/declare/)、[`app/measure/`](app/measure/) |
| 修改工作台、阅读数据和站点交付 | [`web/src/`](web/src/)、[`app/view/`](app/view/)、[`app/compose/`](app/compose/)、[`app/deliver/`](app/deliver/) |
| 创作报告主题，生成样张和验证导出 | [主题开发套件](templates/_toolkit/README.md)、[主题契约](templates/_toolkit/CONTRACT.md)、[标准主题](templates/standard/README.md) |
| 运行测试、构建和排查本机数据 | [开发说明](DEVELOPMENT.md)、[工具入口](tools/README.md)、[数据维护](docs/CORPUS-OPERATIONS.md) |

## 许可与反馈

[GNU Affero General Public License v3.0](LICENSE) · [GitHub Issues](https://github.com/ZiHuixi/GroupRecap/issues)

仅分析自己有权使用的群聊记录。分享前请在导出预览中检查成员隐私与使用范围。
