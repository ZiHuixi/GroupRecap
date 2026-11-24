# GroupRecap · QQ 群 Recap

![GroupRecap 标志](docs/branding/grouprecap-lockup.svg)

通过 NapCat 在本机获取、归档 QQ 群聊天记录，生成可编辑、可分享的年度或自选日期报告。当前注册表包含 **154 个分析项、23 个域**，覆盖时间作息、消息行为、词频、长短表达、媒体表情、互动关系、人物画像和数据质量。分析结果与主题版式独立，可导出站点 ZIP。

项目处于开发阶段，本轮使用新的消息库与分析结构，不提供改造前任务目录和报告输入布局的自动迁移。旧数据目录应保留备份；测试新版本可使用新的 `--data-dir`，重新采集或导入。

## 数据与分析

- 每个账号与群共用一个 SQLite 消息库。原生消息以 Zstd 块保存，归一化消息、历史版本、采集游标与固定数据集都在库中。补采复用已有记录，已生成报告固定到原版本。
- 原生分析直接引用数据集，不生成完整 JSON 中间文件，不再设置整份原生快照 2 GB 的前置上限。按需下载为 `.jsonl.zst`；单条记录、磁盘余量、缓存和计算仍有明确预算。
- QCE JSON 作为可选外部适配器，流式写入同一消息库；导入与原生采集共用后续分析、审核和媒体入口。
- 原文、回复与媒体使用索引。已发布的词与梗候选保留完整本机证据，审核支持筛选、分页、变体与原句定位。新的任意词查询可能需要一次可取消的冷扫描。
- 分析源、指标和逐项产物按数据、参数和计算修订持久缓存。每个数据目录同时执行一个分析任务，最多 8 项排队；设置页可选 1/2/4/8 个计算进程，独立阶段按依赖和实时内存调度，Windows 整个任务进程树共用 3 GiB 提交内存预算。
- 所有必需计算、证据和隐私处理成功后才发布报告；取消、失败与重启中断保留已完成的源产物。

详细设计与实际验收范围分别见 [架构方案](docs/MESSAGE-STORAGE-AND-ANALYSIS-DESIGN.md)、[实施与容量记录](docs/CORPUS-IMPLEMENTATION.md)、[运行维护、备份与回收](docs/CORPUS-OPERATIONS.md)。容量与延迟以实测支持矩阵为准，消息数量不能单独代表文本、候选、关系和媒体复杂度。

首次完整报告的依赖图、多核、精确事实和审核证据优化见 [五分钟目标实施与验收](docs/FIVE-MINUTE-REPORT.md)。

## 源码运行

需要 Python 3.10+，前端构建需要 Node.js 与 npm。在仓库根目录安装后端依赖：

```powershell
python -m pip install -e ".[dev,lint]"
```

构建前端：

```powershell
cd web
npm install
npm run build
cd ..
```

启动本机应用：

```powershell
python -m app.main
```

可指定独立数据目录和端口：

```powershell
python -m app.main --data-dir grouprecap-data --port 8765 --no-browser
```

页面提供 QQ 连接、保存的获取任务、分析进度、报告编辑、词与梗审核及导出。QQ/NapCat 需要在页面手动启动；扫码、登录和账号验证由本人完成。采集方法见 [NapCat 使用说明](docs/NAPCAT_USAGE.md)。

默认优先使用程序目录下的 `data/`；不可写时使用系统本地应用数据目录。实际目录在启动日志及 `/api/health` 中显示。退出程序后备份整个实际数据目录，可保留报告、消息、审核证据、设置和素材。运行中备份单库应使用 SQLite Backup API，见维护说明。

## 让 Agent 带你做报告模板

把当前仓库作为编码 Agent 的项目打开，然后说一句「我想做一个报告模板」即可。也可以直接描述想讲的故事，比如「做一份像深夜电台的群聊回顾，重点讲夜间聊天和今年的名场面」。Agent 会给出可选方向，做出可以打开的预览，按反馈调整并交付本地主题。没有真实群聊数据时可以用仓库自带的合成样例开始。

支持 `AGENTS.md` 的 Agent 会从 [仓库指引](AGENTS.md) 进入流程。其他 Agent 可以使用这份 [开场指令](templates/_toolkit/PROMPT.md)。[主题开发套件](templates/_toolkit/README.md) 提供当前契约和工具说明。

## 开发验证与打包

```powershell
python -m pytest tests/ -q
python -m ruff check app/
node --test tests/napcat-plugin.test.mjs
cd web
npm test
npm run build
cd ..
```

```powershell
python tools/build.py
python tools/build.py --napcat-runtime "path-to-napcat-runtime"
```

完整部署需保留 EXE 旁的 `_internal`、`web`、`templates` 及包内运行文件。NapCat 打包排除账号登录状态、聊天和媒体缓存；构建工具不会包含用户数据。实际部署与连接边界见 [NapCat 使用说明](docs/NAPCAT_USAGE.md)。

代码按职责组织：

| 目录 | 职责 |
| --- | --- |
| `app/napcat` | 连接、采集、断点和原生媒体 |
| `app/corpus` | 共享消息库、冻结数据集、查询与证据 |
| `app/ingest` | 消息标准化、身份和外部导入适配 |
| `app/declare` | 分析项、源、指标、配方与输出契约 |
| `app/measure` | 统计、词与梗算法、持久分析产物 |
| `app/infra` | 数据目录、任务调度、状态与工作进程 |
| `app/api`、`app/view` | HTTP 与审核、编辑投影 |
| `app/compose`、`app/deliver`、`templates` | 版式、素材与报告导出 |
| `web` | Vue 编辑和审核界面 |
| `tests`、`tools` | 回归测试、构建及容量探针 |

本机真实记录和基准中间文件不应提交仓库。合成主题开发数据位于 `templates/_toolkit/dataset`。

## 隐私与许可证

消息解析、统计和报告渲染在本机执行。QQ 连接、头像和素材获取会访问相应服务；可选 AI 功能按配置向模型服务发送界面说明的请求内容。分享前使用报告隐私设置并核对导出结果。本机私有消息库和证据不随静态报告一起导出。

仅分析自己有权使用的群聊记录，公开分享前确认成员隐私与使用范围。

[GNU Affero General Public License v3.0](LICENSE)。Copyright (C) 2025 ZiHuixi & yujingkun1。

感谢 NapCat、jieba / jieba_fast、FastAPI、Vue、Vite、qq-chat-exporter、SQLite、Zstandard、PyInstaller 及提供反馈的使用者。
