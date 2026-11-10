# 开发与打包工具

## 模板检查与预览

```powershell
python tools/check_theme.py
python tools/preview.py --analysis templates/_toolkit/dataset/analysis.json
python templates/_toolkit/dataset/make_corpus.py --analysis
```

`check_theme.py` 使用与运行时相同的清单、引用、拼装和 HTML 交付逻辑。`preview.py` 生成可直接打开的 HTML，可用 `--theme ring`、`--page 7` 和 `--open`。

模板工作区与发布工具：

```powershell
python tools/theme.py new example
python tools/theme.py check example
python tools/theme.py render example
python tools/theme.py shoot example --pages 1,3
python tools/theme.py publish example
```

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
