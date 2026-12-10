import { createApp } from 'vue'
import App from './App.vue'
import { router } from './router'
import { localDiagnostic, surfaceDiagnostic } from './lib/diagnostics'
import './styles/base.css'
import './styles/editor.css'

const app = createApp(App)
function runtimeFailure() {
  if (Date.now() / 1000 - (lastFailure ?? 0) < 10) return
  lastFailure = Date.now() / 1000
  surfaceDiagnostic(localDiagnostic('client.runtime'))
}
let lastFailure: number | undefined
app.config.errorHandler = runtimeFailure
window.addEventListener('error', runtimeFailure)
window.addEventListener('unhandledrejection', event => {
  if (event.reason?.name !== 'AbortError' && event.reason?.name !== 'ApiError') runtimeFailure()
})
app.use(router).mount('#app')
