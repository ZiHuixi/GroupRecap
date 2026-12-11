# 从 Windows 微信获取群聊

工作台「聊天记录 → 从微信获取」有两条入口。「连接微信并读取群列表」从运行中、已登录的 Windows 微信 4.x 直接读取；「使用已有快照清单」接受已授权、已经可读的 SQLite 快照。两条入口之后流程相同：选择群和北京时间起止日期，预览后确认归档，再从「微信归档」启动文字审核、选模板和报告导出。应用只读打开清单及输入文件。原始数据保存在应用数据目录的群消息库中，站点 ZIP 经过已有的分享隐私投影。

## 从运行中的微信读取

读取分两步，每一步只碰它需要的数据库。

| 步骤 | 实现 | 说明 |
| --- | --- | --- |
| 账号发现 | `app/wechat/discovery.py` | 读 `%APPDATA%\Tencent\xwechat\config\*.ini`（内容可能是 `MyDocument:` 或绝对路径）、注册表 `FileSavePath` 和文档目录，再浅层扫描各盘。接受 `xwechat_files`、账号目录、`db_storage` 或其下的库目录。 |
| 版本 | `discovery.install_version()` | 取安装目录下版本号子目录名。注册表 `Version` 是打包构建号，不是市场版本号，不用于清单。 |
| 取密钥 | `app/wechat/keys.py` | 在 `Weixin.exe` 内存中定位 `com.Tencent.WCDB.Config.Cipher` 配置对象，按固定掩码异或还原 `x'<密钥><盐>'` 字面量。每个候选都用对应数据库第一页的 HMAC-SHA512 校验后才采用；采样工作集仅使用 `PROCESS_QUERY_LIMITED_INFORMATION` 最小权限句柄。 |
| 密钥保存 | `app/wechat/keystore.py` | 密钥按 salt 分组，用 Windows DPAPI 加密后存入 `data/providers/wechat/wechat-keys.bin`，绑定当前登录用户。读取时仍用第一页 HMAC 校验，微信轮换密钥后自动失效并重扫。解密失败静默回退到扫内存。 |
| 解密 | `app/wechat/cipher.py` | SQLCipher 4 参数：4096 页、PBKDF2-HMAC-SHA512 256000 轮、每页 HMAC-SHA512、80 字节保留区（16 IV + 64 MAC）、文件前 16 字节为盐。 |
| WAL | `cipher._merge_wal` | 微信运行时持有 `-wal`。先复制快照再解密，只合并已提交且盐与文件头一致的帧，避免旧世代帧覆盖新页。 |
| 独立副本 | `cipher.finalize` | 合并后把日志模式改回回滚日志并删除旁文件，因为下游契约要求不带 SQLite 日志的独立副本。 |
| 列群 | `native.connect()` | 只解密 `session.db` 和 `contact.db`。群来自 `SessionTable`；群成员经 `chat_room.id` 和 `contact.id` 两次映射得到稳定 username；群昵称从 `chat_room.ext_buffer` 的 protobuf 解析；微信昵称取 `contact.nick_name`。联系人备注不采集。此步不解密任何消息分片。 |
| 按群提取 | `native.prepare()` | 逐分片判断是否含 `Msg_<群 ID 的 MD5>`，含则解密并只保留该群表与该群引用的 `Name2Id` 行，不含则写占位空库以保留 `absentShards` 计数。`rowid` 原样复制，因为它支撑兜底消息 ID。 |

### 受控范围

分析一个群时，磁盘上只有这个群的消息。已验证跨全部 5 个分片的群：裁剪后 `read`、`stableIds`、`readableShards`、`absentShards`、`unplaced`、`first`、`last`、预览摘要和诊断计数与全量解密逐项一致；逐行逐列含 `typeof()` 的摘要一致；`Name2Id` 覆盖该群全部 `real_sender_id`。

裁剪白名单只有目标群的 `Msg_*` 表和 `Name2Id`。分片里的 `TimeStamp`、`DeleteInfo`、`SendInfo`、`HistorySysMsgInfo`、`MessageGroupTimeInfo` 等表不在现有归档契约的读取范围内，因此不复制。若将来扩展分析维度需要这些表，要同时扩展白名单。

### 明文副本

明文副本是解密中间产物，位于 `data/providers/wechat/wechat-live/`，不是消息记录。归档结果位于应用数据目录的 `corpora/<id>/corpus.sqlite3`（与历史 `data/napcat/corpora/` 兼容读取），两者独立。删除明文不影响已归档的群和已生成的报告，只影响再次预览或补采——那需要重新连接微信。

清理时机：应用退出时自动清理；工作台提供「删除明文副本」按钮和占用显示。不做空闲超时，因为分析可能持续很久，中途清理会让补采变成重新连接。

### 表情图集与贴纸按需拉取

- **自带表情**：归档投影（当前修订 `PROJECTION_REVISION = 5`）会提取正文 `[表情名]` 形式的标准微信自带表情，并在报告渲染与离线站点打包阶段自动绑定内置的 `wechat-faces` 共享图集（111 张 96px WebP）。
- **自定义贴纸**：表情包分析不自动全量下载图片。编辑器「图片与头像」面板按拉取张数分档，微信默认推荐仅拉取群聊页精选贴纸的轻量档位，也提供 0 张纯文字档位。`app/wechat/media.py` 仅允许官方 CDN 下载端点、串行间隔拉取、校验 MD5 并使用常规请求头；遇到网关拒绝时立即中止。
- **本地聊天图片**：不解密微信本地加密图片缓存，普通图片仅保留元信息，不进入默认报告版式。

### 权限

读取微信进程内存时，微信与 GroupRecap 同属当前用户即可成功，不需要提权。失败时按原因区分提示：无法打开进程（微信以管理员运行，或安全软件拦截）、未找到配置（未登录或未打开过聊天）、配置存在但无可用密钥。只有在普通尝试失败后才尝试启用 `SeDebugPrivilege`。

## 来源核对

本机安装并运行的 Windows 微信可执行文件版本是 **4.2.0.53**。安装版本与快照清单自报版本分别记录。2026 年 12 月 7 日从微信原生数据目录（`<xwechat_files>\<account>`）发现 1 个账号目录，`db_storage` 下 28 个加密库含 1 个会话库、1 个联系人库和 5 个消息分片。全部文件无标准 SQLite 文件头，普通 SQLite 以只读、immutable 模式打开返回 `SQLITE_NOTADB`。同日在本机用上述实现取回全部 28 个 salt 的密钥并完成解密。

### 官方接口和导出格式

| 来源 | 查阅结果 |
| --- | --- |
| [微信 Windows 官方页面](https://pc.weixin.qq.com/) · [微信官方隐私政策](https://www.wechat.com/en/privacy_policy.html) | 官方客户端提供迁移和备份恢复入口。查阅的公开页面未提供消费版 Windows 群聊逐条导出的文件契约或授权读取 API。此次也没有可验证的官方备份或个人数据导出产物。 |
| [企业微信会话内容存档接口](https://developer.work.weixin.qq.com/document/path/91774) | 官方接口属于企业微信的企业会话存档，有独立的启用范围和凭据。 |

GroupRecap 使用自己的归档契约和解析层读取可读分片。正式兼容确认需要 4.2.0.53 的授权可读来源、分片身份与范围，并最好带有相同群和时间段的独立逐条 ID 清单。

## 快照清单

清单及所有引用文件放在同一个本机目录树。分片必须是已经完成 SQLite 检查点的独立副本。清单中的群 ID 对应 `Msg_<群 ID 的 MD5>`，表应提供 `local_id`、`server_id`、`local_type`、`sort_seq`、`real_sender_id`、`create_time`、`message_content`。时间使用 Unix 秒。可选的 `Name2Id.user_name` 通过本分片的 rowid 关联发送者。

```json
{
  "format": "grouprecap-wechat-sqlite-v1",
  "archiveKey": "my-local-snapshot-set",
  "wechatVersion": "4.2.0.53",
  "observedAt": "2026-12-06T16:30:00+08:00",
  "groups": [{
    "id": "example@chatroom",
    "name": "示例群",
    "members": {
      "example-member": {
        "groupNickname": {"value": "群昵称", "source": "群成员资料"},
        "wechatNickname": {"value": "微信昵称", "source": "联系人昵称字段"}
      }
    },
    "attachments": [
      {"message": "s:123456789", "role": "original", "path": "media/image.png"},
      {"message": "l:message-0/42", "role": "thumbnail", "path": "media/preview.png"}
    ],
    "avatars": {
      "example-member": {"path": "media/avatar.png", "source": "群成员头像快照"}
    }
  }],
  "shards": [{"id": "message-0", "path": "message_0.db"}]
}
```

补采时沿用同一 `archiveKey`、群 ID 和分片 ID。有效服务端消息 ID 以 `s:` 开头。其余消息使用 `l:<分片 ID>/<SQLite rowid>`，只在分片键及行号保持稳定时跨次去重。清单中的名字分别声明证据，`contactRemark` 只写入本机名称观测表。工作台上的日期和分片覆盖说明只代表清单声明的这些输入。

## 归档、对账和覆盖

- 原始回执保留 SQLite 逻辑列值、分片 ID、表和行号。二进制与不可解码文本分别编码以可逆保存。时间空缺或无效的行以未定位回执保留。归档事务同时提交原始回执与规范化输入指针。
- 每次选区按来源物理行对账。读入数等于新增、重复、同 ID 冲突及未定位之和。范围内归档另区分本次一致的消息和只在既有归档中的消息。冲突保留两份来源回执，冻结数据集沿用首次接受的版本。
- 原始回执、归一化、日期范围、发布和报告的快照互相引用。取消或退出后再次预览同一输入并确认，会复用已提交的批次。修改解析规则时提升解析修订号，再从已保留原始回执重新投影。
- 文本支持 UTF-8 及 Zstandard 数据。投影 v5 提取正文 URL、标准自带表情 `[名称]`、系统拍一拍（`Interact`）、撤回（`is_recalled`）、入群（`joined_members`）、引用回复中的 `refermsg/chatusr` 以及结构化分享与群活动明细（小程序、视频号/直播、文章/公众号、群接龙、红包/转账、名片、定位、音视频通话），并在归档观测阶段按群隔离群内昵称、清理跨群污染的旧昵称缓存及统一采用稳定 `uid` 寻址。系统、未知类型、坏 XML 和未知发送者可核对数量。引用用服务端 ID 匹配，在归档界面统计本范围中可定位和范围外或缺失。转发支持可解析 XML 的父子层级，未知层标记未展开。结构化 @ 只按来源列中的成员 ID 解析。
- 图片、表情贴图、语音、视频和文件可根据正文提取类型和部分元数据。清单可显式提供已取得的原件与缩略图。原始文件按 SHA-256 留存，图片验证格式，语音和视频仅检查 WAV 或 MP4 容器头，文件通用校验为可读和哈希。提供有效图片 MD5 时同时校验原件。归档显示原件、缩略图、仅元数据、缺来源、读取或解码失败。头像按成员与冻结快照绑定，使用已有 WebP 和分享隐私流程。普通附件进入本机归档，附件播放、下载与随报告交付仍待接入。
- 成员按稳定 ID 聚合。报告优先采用群昵称、微信昵称和稳定群友代号。不同成员同名仍分属各自 ID，联系人备注不进入规范化成员字段。当前名称观测可更新后续报告的显示，改名统计缺少历史事件时标记为不可用。

## 验证

```powershell
python -m pytest tests/test_wechat_native.py tests/test_wechat_client.py -q
python -m ruff check app/
npm --prefix web run build
python -m app.main --port 8765 --no-browser --data-dir <独立测试目录>
```

`tests/test_wechat_client.py` 用合成 SQLCipher 页覆盖密钥校验、解密、WAL 合并、独立副本、账号目录解析、群成员与昵称解析、DPAPI 密钥保存与轮换失效，以及清单在未改动的快照加载器下可用。取密钥一步需要运行中的微信，不进自动化测试。

测试夹具在临时目录生成纯合成分片。单日工作台验收读取 20 条，归档 17 条，另有 1 条重复、1 条冲突、1 条未定位，19 条带稳定服务端 ID 并完成回执对照。默认分析纳入 15 条，排除 1 条系统消息和 1 条无发送者记录。另测取消重跑、分段补采、旧快照、嵌套转发、缺失引用、附件状态及私人备注隔离。启动应用后在 Chromium 完成归档、文字审核、选模板、报告预览和离线 ZIP。基线 `81fc653` 生成的 QQ 报告在新分支重开时，原快照及其 154 项结果一致，并通过浏览器预览、ZIP 导出和离线打开。

Windows 合成负载用 3 个明文分片共 21,000 条短文本和系统记录。首日 20,000 条预览 0.557 秒，归档和默认筛选 10.678 秒（约 1,873 条/秒），原范围再次获取 1.030 秒。次日 1,000 条补采 0.795 秒。Python 进程累计峰值工作集 77.2 MiB。最终消息库主文件约 28.9 MiB，源数据库约 1.46 MiB。此负载不含附件、完整报告计算和真实微信数据。

### 真实微信实测

2026 年 12 月 7 日，微信 4.2.0.53 已登录，账号 `<account>`，`db_storage` 下 28 个加密库、5 个消息分片。

| 阶段 | 结果 |
| --- | --- |
| 取密钥 | 28 个 salt 全部取回，未提权（`SeDebugPrivilege` 未启用） |
| 首次连接 | 2.5 至 7.3 秒，203 个群，磁盘上消息明文 0 字节 |
| 再次连接（命中 DPAPI） | 0.6 秒，密钥一致 |
| 按群提取（示例群） | 4.07 秒，5 个分片，明文 1.92 MiB |
| 预览与归档 | 读取 3161 条，全部带稳定服务端 ID；新增 3161、0 重复、0 冲突、0 未定位；默认分析纳入 3118 条 |
| 退出清理 | 明文归零，归档数不变，密钥文件保留 |

按群裁剪在三个群上验证（跨 5 分片 5128 行、跨 5 分片 3161 行、单分片 1 行），全时间范围逐行逐列含类型摘要一致，预览摘要与诊断计数一致。全量解密时明文为 199.4 MiB，裁剪后为 0.2 至 6.88 MiB。
