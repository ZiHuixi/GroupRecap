import { createApp } from 'vue'
import App from './App.vue'
import { startHeartbeat } from './alive'
import { router } from './router'
import { applyTheme, setReport, settings } from './store'
import { looksLikeReport } from './api'
import './themes/index.css'

// 启动即落主题：settings 里存的优先，否则用 classic。
// 注意：主题变量现在只写进 :root[data-surface="report"] 作用域（见 store.applyVars），
// 所以这里「提前落主题」不会再污染上传页/设置页 —— 那些页面由 router 的
// beforeEach 设成 workspace 表面，吃 base.css 的白色令牌。
applyTheme(settings.themeId || 'classic')

createApp(App).use(router).mount('#app')

// 告诉后端这个页面还活着（桌面壳据此判断窗口关没关）。file:// 下自动跳过。
startHeartbeat()

/* --------------------------------------------------------------- 预览注入 */
// scripts/serve.mjs 的 /mock.html 会把 mock 报告塞进 window.__REPORT_MOCK__，
// 这里认领它：直接进报告页，不用手动拖文件。纯本地开发便利，生产环境不会有这个变量。
declare global {
  interface Window {
    __REPORT_MOCK__?: unknown
    __REPORT_MOCK_CLAIMED__?: boolean
  }
}

function claimMockReport(): boolean {
  const mock = window.__REPORT_MOCK__
  if (window.__REPORT_MOCK_CLAIMED__ || !looksLikeReport(mock)) return false
  window.__REPORT_MOCK_CLAIMED__ = true
  setReport(mock, 'local')
  void router.isReady().then(() => {
    if (router.currentRoute.value.path === '/') void router.replace('/report')
  })
  return true
}

if (!claimMockReport()) {
  // mock.json 是异步 fetch 的，可能晚于挂载到达
  window.addEventListener('report-mock-ready', () => {
    claimMockReport()
  })
}
