# 诊断与反馈

出错时点「复制诊断」，把诊断文本随反馈一并贴出。稍后可打开「设置 → 诊断与反馈」，选择近期记录或输入完整编号，再预览、复制或下载。剪贴板不可用时，复制按钮会选中文本，供手动复制。启动失败时，控制台会打印编号和本机文件位置，Windows 对话框可以用 Ctrl+C 复制。

每份记录包含应用版本、诊断编号、错误码、步骤、已保存状态和可执行的下一步。有来源的操作可带来源标识。同一次操作的多份诊断可通过 `operationId` 关联，QQ 续传还可关联前一次诊断编号。浏览器本地记录可在当前页面会话内使用，应用写出的服务端记录可在刷新后按编号查找。诊断保存于实际数据目录的 `diagnostics/`，最长 14 天、总量 16 MiB、每份上限 512 KiB。写盘失败时仍可使用当前故障现场的摘要。

诊断中的素材证据是条目位置、字段类型、相对边界、计数和系统错误码等白名单值。文件内容、聊天正文、账号、群号、原始 ID、绝对路径、凭据、提示词、第三方响应、异常原文及性能日志均留在原本的本机数据边界。报告、模板、站点 ZIP 和 AI 请求沿用各自的内容契约。

## 错误码索引

| 错误码 | 如何定位 |
| --- | --- |
| `acquire.page.peer_mismatch`、`acquire.page.invalid_field`、`acquire.page.time_out_of_range`、`acquire.page.cursor_out_of_range` | QQ 采集在接纳当前页之前发现不一致。结合 `stage`、`queryMode`、`field`、`valueType`、`valueShape`、`entryIndex`、`invalidCount`/`validCount`、`direction`、`sequenceDelta`、`timeDeltaSeconds` 及消息类型读数查看，已提交断点可续传。 |
| `acquire.account.changed`、`acquire.transport.interrupted`、`acquire.capture.incomplete` | 核对连接、账号或尚未完成的读取区间。 |
| `acquire.source.not_ready`、`acquire.source.unsupported`、`acquire.source.unavailable` | 核对来源进程、客户端版本、访问权限和接入阶段。 |
| `acquire.snapshot.expired`、`acquire.snapshot.changed` | 重新读取来源，预览并冻结所选的范围。 |
| `archive.write.failed`、`archive.freeze.unavailable`、`archive.list.partial_failure` | 检查写入、已发布数据集或部分列表缺失。来源从归档元信息确认，库打不开时可省略该字段。 |
| `archive.cleanup.busy`、`archive.cleanup.failed` | 等待使用临时副本的任务结束，再检查锁定、权限或清理状态。 |
| `analysis.worker.start_failed`、`analysis.worker.failed`、`analysis.worker.exit_unconfirmed`、`analysis.worker.cleanup_pending` | 结合初始化、计算项、审核索引、发布等阶段及进程退出状态定位。可用的原数据仍能重新发起分析。 |
| `analysis.worker.memory_allocation` | 有明确内存分配失败证据：工作进程上报分配失败、退出码为 `0xc0000017`/`0xc000012d`/`0xc0000044`，或 Windows 作业对象通知内存上限已拒绝分配（`memoryLimitHit` 为 `job`/`process`）。核对进程数、工作内存上限、进程树与单进程峰值（`peakJobCommitBytes`、`peakProcessCommitBytes`）和退出码。多进程任务首次因此失败时，程序保持内存上限不变、自动降为单进程重试一次；诊断中的 `initialMaxWorkers` 与 `fallbackAttempted=serial` 表示已降级重试仍失败。接近上限但没有分配失败证据的退出仍记为 `analysis.worker.exit_unconfirmed`，峰值只作线索。默认 3 GiB，系统有余量时可先试 4 GiB，并保持范围与进程数以便比较。 |
| `media.fetch.partial_failure`、`ai.request.failed`、`ai.request.interrupted` | 查看素材完成数、第三方状态或费用核对提示。 |
| `export.budget.exceeded`、`export.write.failed` | 检查容量预算、渲染或产物写入阶段。 |
| `desktop.start.failed`、`desktop.cleanup.failed`、`update.install.failed` | 按启动、清理、安装、试运行或回滚步骤查看，结合已恢复状态重试。 |
| `request.rejected`、`request.invalid`、`operation.failed` | API 业务校验、输入校验及未分类的底层故障。查看组件、步骤和允许分享的系统错误码。 |
| `client.network`、`client.invalid_response`、`client.http`、`client.progress_unreachable`、`client.runtime` | 浏览器本地的连接、返回解析、HTTP、状态查询和运行时故障。进度暂不可读时，以重新连通后收到的任务状态为准。 |

服务端文案和证据范围见 [诊断模块](../app/infra/diagnostics.py)。浏览器本地诊断见 [前端诊断模块](../web/src/lib/diagnostics.ts)。新增内置来源随服务和工作进程启动注册，通过 `ProviderSpec` 提供归档查询和分析能力。来源特有的错误由其适配层映射。

## 验证覆盖

| 入口 | 自动化场景与验证方式 |
| --- | --- |
| QQ 获取与续传 | 合成错会话、字段与边界错误，断点及补查预算持久化。[NapCat 测试](../tests/test_napcat.py) |
| 微信连接、准备、预览、归档与临时文件 | 合成快照、过期或变更来源、归档核验、临时文件被占用后重试。浏览器模拟微信进度查询断网并刷新。[微信测试](../tests/test_wechat_native.py) · [诊断测试](../tests/test_diagnostics.py) |
| 跨来源归档与分析 | 用 QQ 和微信合成归档调用同一个分析 API，读取已发布报告。用第三个合成来源验证独立列出归档、入队和计算。隔离其中一个来源的失败。[诊断测试](../tests/test_diagnostics.py) |
| 分析进程与发布 | 明确分配失败、未知退出、原数据保留、配置冻结及进程树清理。串行与并行结果对照，并验证并行产物复用。[进程测试](../tests/test_analysis_worker_tree.py) · [并行测试](../tests/measure/test_parallel_sources.py) |
| 审核、版式、模板、媒体、存储、AI 和导出 | 接口参数与业务拒绝、底层读写故障、AI 响应失败、导出规格及站点独立运行。自动检查覆盖关键入口，未分类错误由统一 API 入口记录。[诊断测试](../tests/test_diagnostics.py) · [站点检查](../tools/check_site.py) |
| 诊断分享与进度 | 合成私密数据与篡改记录经磁盘、复制、预览和下载验证。检查容量、过期、写入失败、刷新及进度重连。[诊断测试](../tests/test_diagnostics.py) · [前端进度测试](../web/scripts/check-progress.mjs) |
| 启动、退出及升级 | Windows 打包实测本机服务、两种归档的分析、工作台诊断、启动失败的临时目录回退和正常退出。用临时签名和两版实包验证试启动、切换、失败回滚、数据库设置保留与回滚诊断。[升级测试](../tests/test_desktop_update.py) |

本轮获取和第三方故障验收使用合成输入。发行签名和真实账号环境各自需要对应的发布或联调环境。
