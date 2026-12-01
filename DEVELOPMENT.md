# 开发说明

## 运行与验证

需要 Python 3.10+、Node.js 22 和 npm。以下命令从仓库根目录运行。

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

需要浏览器验收时先安装 Playwright 和 Chromium，再运行编辑器或站点检查。工作台检查需要本地应用已启动，并提供已完成的 NapCat 测试任务 ID。站点检查自行生成样例。更多浏览器命令见 [CI](.github/workflows/ci.yml)。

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

## 修改入口

| 范围 | 入口 |
| --- | --- |
| 获取、消息库 | `app/napcat`、`app/ingest`、`app/corpus` |
| 分析定义、算法、任务 | `app/declare`、`app/measure`、`app/infra` |
| API、事实投影、拼装与交付 | `app/api`、`app/view`、`app/compose`、`app/deliver` |
| 工作台和模板 | `web/src`、`templates` |

开发按 [分析架构](docs/ANALYSIS_ARCHITECTURE.md) 核对数据边界。报告创建依次经过文字审核、选模板和编辑，导出面板在编辑器内打开。前端路由以 [router.ts](web/src/router.ts) 为准。

修改主题从 [主题开发套件](templates/_toolkit/README.md) 开始。修改分析项时，同步更新方法说明和公开合成夹具，并核对主题覆盖。逐项文档和审阅报告按需生成。[工具入口](tools/README.md)
