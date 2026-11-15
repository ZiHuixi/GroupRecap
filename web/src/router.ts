// 工作台采用 hash 路由，页面刷新无需服务器配置路由回退。
import { createRouter, createWebHashHistory } from 'vue-router'
import Upload from './views/Upload.vue'
import { requestJSON } from './api/http'

export const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    {path:'/audit/:id',name:'audit',component:()=>import('./views/TextAudit.vue'),props:true,meta:{title:'文字审计'}},
    { path: '/acquire', name: 'acquire', component: () => import('./views/Acquire.vue'), meta: { title: '获取聊天记录' } },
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

router.beforeEach(async to=>{
  if(to.name!=='select')return
  const id=String(to.params.id)
  const review=await requestJSON<{confirmed:boolean}>('/analysis/'+encodeURIComponent(id)+'/text-review')
  if(!review.confirmed)return {name:'audit',params:{id}}
})

// Report themes render exclusively inside the editor frame and exported site.
document.documentElement.dataset.surface='workspace'

router.afterEach((to) => {
  const title = (to.meta.title as string) || '年度报告'
  document.title = title + ' · QQ 群聊年度报告'
})
