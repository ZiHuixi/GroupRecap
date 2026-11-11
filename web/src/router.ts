// 工作台采用 hash 路由，页面刷新无需服务器配置路由回退。
import { createRouter, createWebHashHistory } from 'vue-router'
import Upload from './views/Upload.vue'

export const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    {
      path: '/',
      name: 'upload',
      component: Upload,
      meta: { title: '上传导出文件' }
    },
    {
      // 桌面工作区：编排、真实主题预览与上下文数据校对。
      path: '/select/:id',
      name: 'select',
      component: () => import('./views/Select.vue'),
      props: true,
      meta: { title: '报告编辑器' }
    },
    {
      path: '/settings',
      name: 'settings',
      component: () => import('./views/Settings.vue'),
      meta: { title: '设置' }
    },
    { path: '/:pathMatch(.*)*', redirect: '/' }
  ],
  scrollBehavior(to, _from, saved) {
    if (saved) return saved
    if (to.hash) return { el: to.hash, behavior: 'smooth' }
    return { top: 0 }
  }
})

// Report themes render exclusively inside the editor frame and exported site.
document.documentElement.dataset.surface='workspace'

router.afterEach((to) => {
  const title = (to.meta.title as string) || '年度报告'
  document.title = title + ' · QQ 群聊年度报告'
})
