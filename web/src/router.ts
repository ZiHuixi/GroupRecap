// 工作台采用 hash 路由，页面刷新无需服务器配置路由回退。
import { createRouter, createWebHashHistory } from 'vue-router'
import Upload from './views/Upload.vue'
import { setSurface } from './store'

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
      // 未指定分析时打开最近一份可用报告。
      path: '/report/:id?',
      name: 'report',
      // 报告页较大，按需加载
      component: () => import('./views/Report.vue'),
      props: true,
      meta: { title: '年度报告', surface: 'report' }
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
      // 取舍页：两栏编辑器 —— 左边素材库、右边实时预览，版式与数据改动都存成 plan。
      path: '/select/:id',
      name: 'select',
      component: () => import('./views/Select.vue'),
      props: true,
      meta: { title: '取舍' }
    },
    {
      // 个人页：/p/<id> 是名单，/p/<id>/<address> 是单卡。
      // 个人卡由同一份 Analysis 事实按需生成，
      // 所以也**不吃报告主题** —— 与取舍页一样是白色操作界面。
      path: '/p/:id/:address?',
      name: 'person',
      component: () => import('./views/Person.vue'),
      meta: { title: '个人页' }
    },
    {
      // 成员页属于报告线的延伸：它按成员展开报告里的数据，所以同样吃报告主题。
      path: '/members/:id?',
      name: 'members',
      component: () => import('./views/Members.vue'),
      props: true,
      meta: { title: '成员', surface: 'report' }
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

//: 主题只作用于报告页：每次路由变化先把「表面」设好，再渲染目标页。
//: 默认（没有 meta.surface）一律 workspace —— 操作页面白色简约。
//: 这个钩子在首屏导航时也会跑一次，所以 main.ts 不需要再单独设一次。
router.beforeEach((to) => {
  setSurface(to.meta.surface === 'report' ? 'report' : 'workspace')
  return true
})

router.afterEach((to) => {
  const title = (to.meta.title as string) || '年度报告'
  document.title = title + ' · QQ 群聊年度报告'
})
