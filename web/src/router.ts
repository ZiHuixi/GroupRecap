// hash 模式：既能被本地服务器打开，也能被后端生成的自包含 HTML / file:// 直接打开。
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
      // id 可选是刻意保留的：用户直接拖进来的 report.json 没有后端 id，
      // 只能靠内存态渲染，地址里就是裸的 /report。
      // 已实测：裸 /report 命中本路由，params.id 是**空字符串**（不是 undefined），
      // 因此不会被下面的 :pathMatch 兜底吃掉，Report.vue 也据此区分「有没有 id」。
      path: '/report/:id?',
      name: 'report',
      // 报告页较大，按需加载
      component: () => import('./views/Report.vue'),
      props: true,
      meta: { title: '年度报告' }
    },
    {
      // 分析完之后先落到候选页：这一轮全量算出了什么，只读不做取舍。
      path: '/analyze/:id',
      name: 'analyze',
      component: () => import('./views/Analyze.vue'),
      props: true,
      meta: { title: '候选' }
    },
    {
      // 取舍页（Phase B）：勾选 + 调参 + 改值，导出前把 plan 存到后端。
      path: '/select/:id',
      name: 'select',
      component: () => import('./views/Select.vue'),
      props: true,
      meta: { title: '取舍' }
    },
    {
      path: '/members/:id?',
      name: 'members',
      component: () => import('./views/Members.vue'),
      props: true,
      meta: { title: '成员' }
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

router.afterEach((to) => {
  const title = (to.meta.title as string) || '年度报告'
  document.title = title + ' · QQ 群聊年度报告'
})
