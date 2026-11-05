# GroupReport v2 打包说明

把 v2 的 FastAPI 后端 + 已构建好的前端，打成 **onedir** 形式的 Windows 可执行程序：
解压 `dist/GroupReport-v2.0.0-win64.zip`，双击 `GroupReport.exe`，浏览器自动打开界面。
不需要用户装 Python、不需要装依赖、不需要联网。

## 快速开始

```bat
python tools\build.py
```

产物：

| 路径 | 内容 |
| --- | --- |
| `dist/GroupReport/GroupReport.exe` | 主程序，双击即用 |
| `dist/GroupReport/_internal/` | Python 运行时、三方库、jieba 词典等（PyInstaller 6.x 的默认布局） |
| `dist/GroupReport/web/dist/` | 前端静态资源，**必须在 exe 同级**（见下） |
| `dist/GroupReport/data/` | 首次运行自动生成的数据目录（portable 模式） |
| `dist/GroupReport-v2.0.0-win64.zip` | 上面整个目录的压缩包，对外发布用这个 |

## 参数

| 参数 | 作用 |
| --- | --- |
| 无 | 正式构建：**带控制台窗口**（双击出黑窗、打印访问地址、关窗口即退出）+ 生成 zip |
| `--windowed` | 无控制台构建（没有窗口可关，退出只剩页面按钮与 Ctrl+C，不推荐） |
| `--no-zip` | 只出目录，不压 zip（反复迭代时省 3 秒） |
| `--keep` | 不清 `dist/` 和 `build/`，增量重打（PyInstaller 自己会复用缓存） |

## 三个关键点（都是踩过的坑）

### 1. 入口在 `tools/` 下，必须显式 `--paths ROOT`

PyInstaller 只把**入口脚本所在目录**加进分析期的 `sys.path`。
`tools/entry.py` 里写的是 `from app.main import main`，而 `app` 包在仓库根，
第一次打出来的 exe 一启动就：

```
ModuleNotFoundError: No module named 'app.main'
```

所以 `pyinstaller_args()` 里那行 `--paths str(ROOT)` 不能删。

### 2. `web/dist` 必须在 exe 同级，不能只在 `_internal` 里

`app/infra/paths.py` 的 `program_dir()` 冻结后返回 `Path(sys.executable).parent`；
`app/server.py:70-75` 的 `_web_dist()` 就是在 `program_dir()/web/dist` 找 `index.html`。
而 PyInstaller 6.x 的 onedir 会把 `--add-data` 的东西全塞进 `_internal/`。
所以 `build.py` 在构建完成后`copy_web_dist()` 又拷了一份到 exe 同级，
否则程序能起来但打开是 404 空白页。

### 3. 必须排除本机装了但项目不用的重依赖

本机 `site-packages` 里有 paddleocr / paddle / cv2 等等，
PyInstaller 顺着 `--collect-submodules app` 之外的可选 import 一路拖，
不排的话第一次就打出了 194 MiB 的包。见 `build.py` 的 `EXCLUDES`。

## 为什么是 onedir 不是 onefile

onefile 每次启动都要把整个运行时解压到 `%TEMP%\_MEIxxxxx`，
这会增加冷启动耗时：

* 杀进程后 `_MEI*` 目录残留，长期使用会在用户机器上堆垃圾目录；
* 企业环境的杀软/沙箱更容易拦「往 TEMP 里写 exe/dll」这个动作。

onedir 直接使用解包后的文件，删除安装目录即可卸载。

## 数据目录

`app/infra/paths.py` 的解析顺序：

1. `--data-dir <路径>`
2. 环境变量 `GROUPREPORT_DATA_DIR`
3. `<exe 同级>/data`（**能写就用，portable=True**）
4. `%LOCALAPPDATA%\GroupReport`（exe 放在 Program Files 之类只读位置时的兜底）

第 3 条让整个程序变成绿色的：解压到 U 盘、桌面、任意目录都能跑，
所有状态（`uploads/`、`reports/`、`cache/`、`logs/`、`groupreport.db`）都在同一个
`data` 目录里，删掉程序目录就全没了。

## 验证

```bash
# 启动并看健康检查
dist\GroupReport\GroupReport.exe --no-browser --port 8000
curl http://127.0.0.1:8000/api/health

# 端到端：上传一份导出走同步分析
# 端到端冒烟脚本原本在 bench_v2/pack/qqr/smoke.py（清理时已删除，未留副本）；
# 现可直接用 curl 走同一套接口：POST /api/report → GET /api/report/{id}
```

