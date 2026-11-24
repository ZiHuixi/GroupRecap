import { createRouter, createWebHashHistory } from 'vue-router'
import { requestJSON } from './api/http'
import { fetchAnalysisPlan } from './api/plans'

export const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    { path: '/', name: 'reports', component: () => import('./views/Reports.vue'), meta: { title: '报告列表' } },
    { path: '/new', name: 'new', component: () => import('./views/Acquire.vue'), meta: { title: '获取聊天记录', source: true } },
    { path: '/history', name: 'history', component: () => import('./views/History.vue'), meta: { title: '聊天记录' } },
    { path: '/new/import', name: 'import', component: () => import('./views/Upload.vue'), meta: { title: '导入文件', source: true } },
    { path: '/reports/:id/candidates', name: 'candidates', component: () => import('./views/TextAudit.vue'), props: true, meta: { title: '文字审核' } },
    { path: '/reports/:id/template', name: 'theme', component: () => import('./views/ChooseTemplate.vue'), props: true, meta: { title: '选模板', reviewed: true } },
    { path: '/reports/:id/edit', name: 'editor', component: () => import('./views/ReportEditor.vue'), props: true, meta: { title: '编辑报告', reviewed: true, planned: true } },
    { path: '/reports/:id/unavailable', name: 'unavailable', component: () => import('./views/ReportUnavailable.vue'), meta: { title: '无法打开报告' } },
    { path: '/settings', name: 'settings', component: () => import('./views/Settings.vue'), meta: { title: '设置' } },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach(async (to, from) => {
  if (!to.meta.reviewed) return
  const id = String(to.params.id)
  try {
    if (from.params.id !== id || !from.meta.reviewed) {
      const review = await requestJSON<{ confirmed: boolean }>(`/analysis/${encodeURIComponent(id)}/text-review?limit=1`)
      if (!review.confirmed) return { name: 'candidates', params: { id } }
    }
    if (to.meta.planned && (from.params.id !== id || !from.meta.planned)) {
      const { templateAvailable } = await fetchAnalysisPlan(id)
      if (!templateAvailable) return { name: 'theme', params: { id } }
    }
  } catch (error) {
    return { name: 'unavailable', params: { id }, query: { target: String(to.name), reason: error instanceof Error ? error.message : String(error) } }
  }
})

router.afterEach((to, from, failure) => {
  if (failure) return
  document.title = `${to.meta.title || '报告列表'} · GroupRecap`
  if (to.path !== from.path) document.querySelector('.app-main')?.scrollTo(0, 0)
})
