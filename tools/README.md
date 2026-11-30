# 开发工具

源码环境和 Windows 打包见 [开发说明](../DEVELOPMENT.md)。创建、预览和发布主题见 [主题操作指南](../templates/_toolkit/GUIDE.md)。备份、回收和性能基准见 [数据维护](../docs/CORPUS-OPERATIONS.md)。

## 分析方法与产物

修改分析项时，核对 `analysis_methods.tsv`，更新公开合成样例并检查当前输出及标准主题的绑定。

```powershell
python templates/_toolkit/dataset/make_corpus.py --analysis
python tools/theme.py catalog --item time.hour
python tools/theme.py coverage standard --require-all
```

修改注册表、配方口径或方法表后，运行 `python tools/build_analysis_methods.py --catalog` 同步仓库里的逐项目录。可用 `--check-catalog` 检查生成内容是否与当前声明一致。[分析项目录](../docs/ANALYSIS_CATALOG.md)

完整公式 Markdown 按需生成在 `tools/out/analysis-architecture/`。

```powershell
python tools/build_analysis_methods.py
```
