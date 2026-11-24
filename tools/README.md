# 开发与打包工具

## 模板检查与预览

```powershell
python tools/check_theme.py
python tools/theme.py render standard
python templates/_toolkit/dataset/make_corpus.py --analysis
```

`check_theme.py` 使用与运行时相同的清单、引用、拼装和 HTML 交付逻辑。`theme.py render` 使用同一交付流程生成可直接打开的 HTML。

模板工作区与发布工具：

```powershell
python tools/theme.py new example
python tools/theme.py check example --draft
python tools/theme.py render example --draft
python tools/theme.py shoot example --draft --pages 1,3
python tools/theme.py publish example
```

更多工具：`catalog` 导出当前字段与示例，`coverage --require-all` 检查全部输出绑定，`verify --all-modules` 在手机和电脑尺寸检查全部变体，`shoot --pages 1,3` 生成截图。`publish` 在安装前对待安装文件重跑浏览器验收，需要 Playwright 和 Chromium 或本机 Chrome。`render / verify / shoot / publish` 可用 `--analysis` 指定当前 Analysis。标准主题的点按回归可运行 `python tools/check_standard_interactions.py`（同样支持 `--browser`）。完整作者说明见 [主题开发套件](../templates/_toolkit/README.md)。

交互图表包通过 `npm --prefix web run build:theme-charts` 重建，生成包和许可证随仓库发行，运行时无需 npm 或 CDN。

模板脚手架和样例只使用当前 Analysis、Plan、Scene 契约。

## Windows 打包

先构建前端，再在仓库根运行：

```powershell
npm --prefix web run build
python tools/build.py
```

输出为 `dist/GroupReport/GroupReport.exe` 与包含软件发行版本的压缩包。默认保留控制台窗口；`--windowed` 显式关闭控制台，`--no-zip` 跳过压缩，`--keep` 保留构建缓存。

前端 `web/dist/` 和运行时模板必须放在可执行程序同级。打包工具复制这些资源，同时排除模板工具箱、工作区草稿和未使用的重依赖。实际包体和启动速度需在新构建上测量。

数据目录优先级：`--data-dir`、`GROUPREPORT_DATA_DIR`、程序旁可写的 `data`、系统本地应用数据目录。保存的内容包括原始上传、Analysis、Plan、头像、缓存、日志及本机数据库；事实只存于 Analysis 文件。

可运行 `python -m pytest -ra` 检查当前功能，再启动实际打包程序检查上传、浏览、编辑、个人页和 HTML 导出。


## 分析配方与全量验收

全部分析通过数据集、指标和配方执行。增加能力后更新公开合成夹具与方法说明：

```powershell
python templates/_toolkit/dataset/make_corpus.py --analysis
python tools/build_analysis_methods.py
python tools/theme.py coverage standard --require-all
```

容量工具 `benchmark_analysis_scale.py --items all` 支持全目录；不传 all 时使用逗号分隔的项。它在独立 worker 中施加内存、时限与系统可用内存保护；扩展复用正文和资源对象且固定成员，不能替代更大真实数据的正式容量验收。
