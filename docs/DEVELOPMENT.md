# 开发说明

## 运行与验证

Windows 为主要支持与发行平台（提供桌面完整包、托管 NapCat 与 Windows 微信原生读取）；macOS 与 Linux 可从源码运行分析、编辑、导出及外部 NapCat 桥接采集。开发需要 Python 3.10+、Node.js 22 和 npm。以下命令从仓库根目录运行。

```powershell
python -m pip install -e ".[dev,lint]"
npm --prefix web ci
npm --prefix web run build
python -m app.main --port 8765
```

开发时可另开终端执行 `npm --prefix web run dev`，Vite 默认代理本机 8765 端口，改用其他地址时设置 `GROUPREPORT_API`。后端支持 `--data-dir`、`--port` 和 `--no-browser`。实际数据位置见启动日志或 `/api/health`。使用独立数据目录和合成样例进行回归，真实群聊、日志和导出产物留在本机。

```powershell
python -m pytest tests/ -q
python -m ruff check app/
node --test tests/napcat-plugin.test.mjs
npm --prefix web test
npm --prefix web run build
python tools/check_theme.py
```

需要浏览器验收时先安装 Playwright 和 Chromium，再运行编辑器或站点检查。工作台检查需要本地应用已启动，并提供已完成的 NapCat 测试任务 ID。站点检查自行生成样例。更多浏览器命令见 [CI](../.github/workflows/ci.yml)。

```powershell
python -m pip install playwright
python -m playwright install chromium
python tools/check_editor_workspace.py --url http://127.0.0.1:8765 --task-id <任务ID>
python tools/check_site.py
```

## Windows 打包

先构建前端，再从仓库根目录执行下列命令。第一条生成应用包，第二条生成带 NapCat Framework 的完整包。

```powershell
python tools/build.py
python tools/build.py --napcat-runtime "path-to-napcat-runtime"
```

输出为 `dist/GroupRecap/GroupRecap.exe` 及发行 ZIP。部署时保留同级运行文件。可用 `--windowed` 隐藏控制台、`--no-zip` 跳过压缩。Framework 使用未做本机适配的原始目录，构建会排除账号状态、聊天和媒体缓存。已有部署目录可通过 `python tools/package_napcat.py --help` 查看补装参数。

## 发布与更新

打包 ZIP 时会从实际打包的模板生成 `dist/grouprecap-versions.json`。创建 GitHub Release 时，用 `v` 加当前应用版本作为 tag，把 ZIP 和该 JSON 一起上传为同一 Release 的附件。版本清单里的 `appVersion` 必须与 tag 对应。模板有改动要更新各自的 `manifest.json` 版本号，才能给已安装该模板的用户提示。应用使用稳定版及预发布版的现有频道规则。

版本清单使用 `schema: 1`，包含 `appVersion` 和 `templates`（模板 ID 到版本字符串的映射）。较早的 Release 缺少清单时仍可比较应用版本。

### 签署 Windows 一键更新包

维护者首次发布前用 `python -m tools.create_update_key D:\private\grouprecap-release.pem` 生成加密的 Ed25519 发布密钥。私钥保存在仓库和发行目录外，并纳入维护者的密钥备份。后续构建使用同一把密钥，口令由发布环境注入 `GROUPRECAP_SIGNING_PASSWORD`。

```powershell
npm --prefix web run build
python tools/build.py --update-signing-key D:\private\grouprecap-release.pem
```

签名构建先把公开验证密钥写入程序目录，再打 ZIP。`grouprecap-versions.json` 额外包含 `windows`，记录 ZIP 文件名、字节数、SHA-256、报告索引与消息库格式版本，以及绑定应用版本的 Ed25519 签名。上传同一次构建产生的 ZIP 与 JSON。已经按同一把密钥打好的 ZIP 可以用 `python -m tools.release_index dist/GroupRecap/templates dist --zip <发行ZIP> --signing-key <私钥>` 重新生成签名清单。更新签名密钥时需要发布用户手动安装的过渡版本，以此分发新的公钥。

### GitHub Actions 自动发版

仓库配置了 [.github/workflows/release.yml](../.github/workflows/release.yml)。在仓库 **Settings → Secrets and variables → Actions** 中配置以下 Secret 后即可启用：

- `UPDATE_SIGNING_KEY`（必填）：Ed25519 私钥 `.pem` 文件完整内容。
- `GROUPRECAP_SIGNING_PASSWORD`（可选）：私钥加密口令（无口令可不填）。
- 如需升级或改用自建 NapCat Framework 镜像，可在 **Variables** 中覆盖 `NAPCAT_RUNTIME_URL` 与 `NAPCAT_RUNTIME_SHA256`（私有仓库可额外在 **Secrets** 中配置 `NAPCAT_RUNTIME_TOKEN`）；默认拉取已固定 SHA-256 校验值的 NapCat Framework `v4.18.42`。

发版时先更新 `app/__init__.py`、`docs/CHANGELOG.md`（及有变动的模板 `manifest.json`）并推送到 `main`，再推送与版本号一致的标签（如 `git tag v1.0.1 && git push origin v1.0.1`）。工作流会自动构建前端、拉取并校验 NapCat、打包签名并验证签名，随后生成草稿 Release，核对无误后在 GitHub 发布页点击 **Publish release**。

用户手动安装第一个带验证公钥的 Windows 发行包后，即可在「关于与更新」下载后续签名版本。更新等待活动任务结束，用原始 `GroupRecap.exe` 作为入口，在同级 `.grouprecap-update` 中启动新版本，继续使用原 `data` 或 `--data-dir` 指定的路径。报告索引在试启动前备份。新程序通过健康检查后才切换启动入口，试启动失败则恢复索引并启动上一个可用版本。消息库格式变化的发行包继续提供手动下载，等该格式有单独的迁移方案后再开放一键切换。

### 数据兼容

报告摘要保留创建版本、分析格式和输出修订号，保存版式时记录版式格式和模板版本。无标记的历史记录在打开时校验。能够读取的报告照常编辑，无法读取但仍有原消息快照的报告可重算为独立副本。旧报告、原始版式和已导出的文件保留。主 SQLite 索引用 `PRAGMA user_version` 管理，新增迁移应在单事务中完成，并覆盖上一格式的升级和失败路径。

程序启动后延迟 3 秒检查。每个本地数据目录和发布频道保存上次尝试时间及最近成功结果，24 小时内重新启动沿用缓存。「关于与更新」的手动检查可以立即刷新。工作台和模板页只展示缓存结果。发现更新时，发布页提供对应的安装包。

## 修改入口

| 范围 | 入口 |
| --- | --- |
| 多源注册与能力模型 | `app/providers`、`app/api/providers.py` |
| 获取、消息库 | `app/napcat`、`app/ingest`、`app/corpus` |
| 微信只读快照与原生读取 | `app/wechat`、`app/api/wechat.py` · [微信获取与验证说明](WECHAT_SNAPSHOT.md) |
| 分析定义、算法、任务 | `app/declare`、`app/measure`、`app/infra` |
| API、事实投影、拼装与交付 | `app/api`、`app/view`、`app/compose`、`app/deliver` |
| 多来源诊断与脱敏反馈 | `app/infra/diagnostics.py`、`app/api/diagnostics.py`、`web/src/lib/diagnostics.ts` · [错误码与验收](DIAGNOSTICS.md) |
| 工作台和模板 | `web/src`、`templates` |

开发按 [分析架构](ANALYSIS_ARCHITECTURE.md) 核对数据边界。报告创建依次经过文字审核、选模板和编辑，导出面板在编辑器内打开。前端路由以 [router.ts](../web/src/router.ts) 为准。

修改主题从 [主题开发套件](../templates/_toolkit/README.md) 开始。修改分析项时，同步更新方法说明和公开合成夹具，并核对主题覆盖。逐项文档和审阅报告按需生成。[工具入口](../tools/README.md)
