import { createApp } from 'vue'
import App from './App.vue'
import { startHeartbeat } from './alive'
import { router } from './router'
import './styles/base.css'
import './styles/editor.css'

createApp(App).use(router).mount('#app')

// 告诉后端这个页面还活着（桌面壳据此判断窗口关没关）。file:// 下自动跳过。
startHeartbeat()
