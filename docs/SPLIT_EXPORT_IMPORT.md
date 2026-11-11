# 分份导入与本地分析审计

程序接受当前 QCE 群聊导出的普通 JSON，以及 `manifest.json` 声明 `chunked.format = jsonl` 的分片目录。这是消息输入形式的支持，不涉及历史报告格式。

## 在界面导入

上传页有两种选择方式：

1. **选择导出目录**：选择包含各段导出的最外层目录。程序递归查找 `manifest.json`，上传清单和 JSONL 消息分片；忽略 `.conversion-work` 等点目录，以及 SQLite 下载缓存、日志和进度旁文件。不要只选择 `chunks` 目录。
2. **选择导出文件**：可选择同一群的多份普通 `.json`；或者选择一个保留相对目录结构的 `.zip`。分片 ZIP 必须同时包含清单和它引用的所有消息分片。

例如以下结构可直接选择 `group-export`：

```text
group-export/
  week-01/
    manifest.json
    chunks/c000001.jsonl
  week-02/
    manifest.json
    chunks/c000001.jsonl
  download-cache.sqlite3       # 目录选择不上传
  .conversion-work/            # 目录选择不上传
```

导入后仍是一次群聊分析，可以继续使用编辑、按项调参和重新分析。头像 ZIP 通过独立头像入口提供，不能与消息 ZIP 混选。

## 合并规则

- 所有消息必须属于同一个群。多份导出必须带可比较的群标识；跨群输入直接拒绝。
- 按消息时间、序号及稳定标识排序。优先用消息 ID，缺 ID 时用非零序号识别重复；重叠导出的同一消息保留一次。
- 没有可靠 ID/序号的消息原样保留。相同时间、相同文本可能是正常复读，不能据此删除。
- 相同标识而消息内容不同会拒绝，不静默选一份。发送者显示名变化不单独造成冲突；资源字段发生变化等内容差异仍按保守冲突处理。
- 逐行验证 JSONL，并核对清单声明的分片存在性、条数和可用的字节数。缺片、坏行、重复路径、越界路径都会拒绝，不生成部分分析。
- 通过本地临时 SQLite 做合并与排序，避免为合并同时把所有原始 JSON 消息装入内存。正式分析本身仍会载入规范化消息，并非所有计算都流式。
- 消息输入合计最多 512 MiB；ZIP 解压总量最多 512 MiB、最多 10,000 个条目。ZIP 请只打包消息导出和分片，避免把超过 1 GB 的下载缓存装进去。

程序检查的是**已选文件之间的一致性**，不能证明没有选择漏掉的另一段，也不据序号缺口判断某个月的导出是否完整。月环比仍按当前报告首月起始日阈值等设置执行。

这是一次导入时归并，不是跨次上传自动追加、数据库同步或中断后续跑。

## API 与 Python

`POST /api/analysis`（异步）和 `POST /api/analysis/sync`（同步）的 multipart 字段 `file` 可以重复。目录上传时每个文件名必须保留相对路径，例如 `week-01/manifest.json`、`week-01/chunks/c000001.jsonl`。普通单文件调用方式不变。

Python 读取单份 JSON、目录、manifest 或 ZIP 使用同一个入口：

```python
from app.ingest.qce import load_export

export = load_export(r"E:\path\group-export")
print(len(export.messages))
print(export.meta.raw.get("groupReportImport"))
```

合并统计包括段数 `parts`、消息文件数 `chunks`、输入条数 `inputMessages`、去重条数 `duplicateMessages` 和结果条数 `messages`。

