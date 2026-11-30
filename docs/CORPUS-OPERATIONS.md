# 数据、备份与维护

实际数据目录可在启动日志和 `/api/health` 查看。按 `--data-dir`、`GROUPREPORT_DATA_DIR`、程序旁可写的 `data/`、系统本地应用数据目录的优先级选择。

## 数据位置

| 相对于数据目录 | 用途 |
| --- | --- |
| `napcat/corpora/<id>/corpus.sqlite3` | 原始消息压缩块、归一化事实、采集游标、版本和冻结数据集 |
| 群库同目录的 `evidence.sqlite3` 与 `identity/` | 审核原文、候选证据和冻结身份 |
| 群库同目录的 `derived/` | 可重建的分析产物和计算工作表 |
| `analyses/`、`plans/` | 分析快照，以及分别保存的群聊与个人版式 |
| `text-reviews/`、`reviews/`、`export-privacy/` | 文字确认、编辑器的数据校对进度、保存的分享隐私 |
| `exports/`、`media/`、`assets/` | 本机导出文件、补图设置与报告素材、输入相关资源 |
| `groupreport.db`、`jobs/` | 服务端设置、本机群词库、首页摘要、任务、锁和运行状态 |
| `uploads/`、`cache/`、`logs/` | 导入相关文件、缓存和日志，由应用管理 |

## 备份和恢复

退出应用并等待采集和计算结束，再复制整个实际数据目录。恢复时同样先退出应用。运行时直接复制单个 SQLite 文件可能漏掉 WAL 内的已提交数据。

AI 接口、模型、密钥与费率配置保存在浏览器的站点存储中。换电脑、浏览器配置或应用地址后，需要在新环境重新查看和配置。依赖外部图片目录、缓存或补图连接的报告，恢复时也要核对实际路径和连接。[AI 设置与用量](AI-COST.md) · [补图设置](NAPCAT_USAGE.md#报告素材与缺图处理)

使用自制主题的报告还需保留主题文件。应用从程序目录的 `templates/<主题 ID>/` 加载已发布主题，报告版式通过主题 ID 找回模块。换机时随备份保留这份已发布目录。要继续制作主题，也需要保留源码环境中 `templates/_workshop/<主题 ID>/` 的草稿和设计记录。[主题的发布与覆盖](../templates/_toolkit/GUIDE.md#本机发布)

源码环境可以使用 SQLite Backup API 单独备份一个消息库。目标文件须为新文件。这份备份只包含消息库，其余数据需要完整目录备份。

```powershell
python tools/corpus_maintenance.py --data 'grouprecap-data' --corpus 群库ID --backup 'backups\corpus.sqlite3'
```

较早的任务目录和报告输入布局需要重新采集或导入原始记录。升级前保留原数据目录，另用一个数据目录启动当前版本。

## 删除、回收与任务

删除单份分析会移除对应报告、版式和本机导出文件。删除一条采集记录会移除该任务和续传断点。仍有采集记录或报告引用的消息库会保留，最后一个引用删除时可能同步清理归档。还可在「聊天记录」的「本机消息归档」清理孤立归档。

报告 JSON 保存已计算读数。补图、文字原文查询和重算需要本机冻结数据或审核证据。站点 ZIP 用于阅读发布结果。换机后要继续编辑、补图或重算，应恢复完整数据目录及相关来源配置。

源码环境显式清理无引用快照、不可达旧版本、无引用审核证据和超预算派生缓存时，可以运行下列命令。工具持有分析与采集锁，忙碌时退出。SQLite 会复用回收后的页，文件可能维持原有大小。

```powershell
python tools/corpus_maintenance.py --data 'grouprecap-data' --corpus 群库ID --prune
```

应用同一时间运行一个分析任务，最多 8 项排队。取消时先请求合作停止，再结束仍未退出的计算进程。重启会标记已失去所有者的任务，重新提交可利用已完成的派生产物。每个报告固定到生成时的数据版本。[分析架构](ANALYSIS_ARCHITECTURE.md)

## 资源与诊断

- 设置页「分析性能」可选 1／2／4／8 个计算进程，默认 2。Windows 提交内存预算默认 3 GiB，可选 4／6 GiB，由整个分析进程树共用。设置在入队时固定，QQ 和 NapCat 独立运行。任务仍会按依赖、CPU 和可用内存调度。
- 单条原生消息上限 32 MiB。应用会检查磁盘余量，派生缓存空闲保留预算默认 8 GiB，计算工作预算 32 GiB。工作文件位于数据目录内，包含 `cache/worker-temp`、`cache/server-temp` 和群库派生目录。
- 进度和用量见 `logs/analysis-<id>.performance.jsonl`。优先用 `selfSeconds` 比较互斥阶段，用 `treePeakCommitBytes`、`treeCpuSeconds` 查看 Windows 进程树。任务是否成功以最终报告和任务状态为准。

```powershell
python tools/analysis_performance.py 'grouprecap-data\logs\analysis-分析ID.performance.jsonl' --watch
```

## 性能基准

以下是发布前历史实测，使用 Windows ASGI 分析与工作进程，从冻结数据集冷启动到完整报告发布。QQ 采集、首次入库及冻结耗时另计。数据行数、不同正文数、回复与资源量都会影响耗时。

| 输入 | 历史实测 |
| --- | --- |
| 300 万条高重复合成，约 2 万种正文，无显式回复、@ 或媒体 | 第 17／18 轮 246.71／426.51 秒。第 17 轮采用 8 个进程和 3 GiB 进程树上限，峰值 2.51 GiB |
| 10 万条混合合成，约 7.5 万种正文，含回复、@ 和资源 | `f9decff` 用时 914.00 秒，峰值 1.59 GiB |
| 463,299 条真实原生消息 | 发布前同机改动后 416.46 秒，峰值 2.39 GiB |

运行 `git show 106bca5:docs/REPORT-RELEASE-ALGORITHM-AUDIT.md` 可查看完整输入条件和对照。用 `tools/benchmark_corpus_capacity.py` 准备合成输入，`tools/benchmark_corpus_api.py` 在隔离目录执行分析，`tools/verify_corpus_benchmark.py` 比较分析和审核证据。真实数据和中间产物留在本机。
