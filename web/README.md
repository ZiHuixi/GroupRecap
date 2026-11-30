# 报告工作台

安装、启动和验证见 [开发说明](../DEVELOPMENT.md)。Vue 工作台由后端提供构建后的页面，本地开发代理见 [vite.config.ts](vite.config.ts)。

- `src/router.ts` 定义报告列表、采集、导入、文字审核、选模板、编辑与设置入口。
- `src/api/` 和 `src/types/analysis.ts` 对应后端资源与响应，`src/lib/plan.ts` 管理版式引用和编辑操作。
- `src/components/edit/` 包含画布、面板和导出界面。

离线主题 ECharts 与工作台分开构建。修改 `scripts/theme-charts.mjs` 的组件或升级对应依赖后，从仓库根目录执行 `npm --prefix web run build:theme-charts`，一起更新 `templates/_shared/echarts.js` 与 `CHARTS-NOTICES.txt`。标准主题的交互适配在 `templates/standard/charts.js`。
