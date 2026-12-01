import { createApp } from 'vue'
import App from './App.vue'
import { router } from './router'
import './styles/base.css'
import './styles/editor.css'

createApp(App).use(router).mount('#app')
