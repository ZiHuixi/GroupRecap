# 报告工作台

Vue 工作台负责上传、浏览分析、编辑版面和发起导出。数据始终来自当前后端 Analysis，不接收预生成的报告 JSON；可独立打开的报告 HTML 由模板交付层生成。

```powershell
npm install
npm run build
```

在仓库根运行 `python -m app.main` 可使用构建后的工作台。前后端分开开发时，启动后端并在本目录运行 `npm run dev`。前端开发服务的代理配置见 `vite.config.ts`。

- `src/types/analysis.ts` 定义 Analysis 与视图接口。
- `src/types.ts` 定义页面展示模型、Plan 与展开结果。
- `src/api/` 封装当前资源接口；不提供旧报告路由或文件读取回退。
- `src/lib/plan.ts` 维护版面树和编辑操作，直接将 Plan 发给后端。
- `src/components/edit/` 是素材库、画布与按项参数控件。
- `src/views/` 提供上传、分析浏览、报告、成员与设置页面。

Plan 使用 `theme / mode / items / overrides`，数据源必须是 `itemId::outputId`。版面只保存引用和展示设置；所有计算参数进入 Analysis。算法及预处理参数按项独立，消息范围和成员筛选对整份报告生效。

本地偏好使用 `groupreport.settings`、`groupreport.plan` 等无格式代次的键。页面报告模型只是 API 数据的内存投影，没有单独的报告文件。

运行 `npm run build` 会先做完整类型检查再生成 `dist/`。构建后的 API、上传、调参、版面、成员和导出回归由仓库测试及浏览器检查覆盖；示例数据使用 `templates/_toolkit/dataset/analysis.json`。

## 离线主题图表

默认主题使用单独的 ECharts 构建包，与 Vue 工作台构建分开。改动 `scripts/theme-charts.mjs` 的组件选择或升级依赖后，运行 `npm run build:theme-charts`，并提交 `templates/_shared/echarts.js` 与 `CHARTS-NOTICES.txt`。生成包保留许可证，HTML 交付时直接内联；日常前端构建无需重建它。交互适配在 `templates/standard/charts.js`。
