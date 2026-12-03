# 报告工作台

安装、启动和验证见 [开发说明](../docs/DEVELOPMENT.md)。Vue 工作台由后端提供构建后的页面，本地开发代理见 [vite.config.ts](vite.config.ts)。

- `src/router.ts` 定义报告列表、聊天记录、采集、文字审核、选模板、编辑、导出中心和设置入口。
- `src/api/` 和 `src/types/analysis.ts` 对应后端资源与响应，`src/lib/plan.ts` 管理版式引用和编辑操作。
- `src/components/edit/` 包含画布、面板和导出界面。

离线主题 ECharts 与工作台分开构建。从仓库根目录执行 `npm --prefix web run build:theme-charts`，入口是 [build-theme-charts.mjs](scripts/build-theme-charts.mjs)，图表组件在 [theme-charts.mjs](scripts/theme-charts.mjs) 声明。更新图表包时一同核对 [第三方声明](../templates/_shared/CHARTS-NOTICES.txt)。群聊纪事的交互适配在 [charts.js](../templates/standard/charts.js)。
