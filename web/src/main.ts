import { createApp } from 'vue'
import type { ComponentPublicInstance } from 'vue'
import App from './App.vue'
import { router } from './router'
import { localDiagnostic, readDiagnostic, surfaceDiagnostic } from './lib/diagnostics'
import './styles/base.css'
import './styles/editor.css'

type RuntimeEvidence = Record<string, string | number>

const app = createApp(App)
let lastFailure: number | undefined

function safeComponentName(instance?: ComponentPublicInstance | null) {
  const type = instance?.$?.type as { name?: unknown; __name?: unknown } | undefined
  const name = typeof type?.name === 'string' ? type.name : type?.__name
  return typeof name === 'string' && /^[A-Za-z][A-Za-z0-9_.-]{0,79}$/.test(name) ? name : undefined
}

function classifyMessage(message: string, evidence: RuntimeEvidence, name?: unknown) {
  if (/failed to fetch|networkerror|load failed/i.test(message)) evidence.errorKind = 'failed_fetch'
  else if (/is not a function|not callable/i.test(message)) evidence.errorKind = 'not_callable'
  else if (/cannot read|undefined|null/i.test(message) && /property|properties|reading/i.test(message)) {
    evidence.errorKind = 'cannot_read_property'
  } else if (name === 'ReferenceError') evidence.errorKind = 'undefined_variable'
}

function errorDetails(error: unknown, eventMeta?: { filename?: string; lineno?: number; colno?: number; message?: string }): RuntimeEvidence {
  const evidence: RuntimeEvidence = { exceptionType: 'Error', errorKind: 'other' }
  if (typeof error === 'string') {
    classifyMessage(error, evidence)
  } else if (error && typeof error === 'object') {
    const value = error as { name?: unknown; message?: unknown; stack?: unknown }
    const allowedTypes = new Set(['Error', 'TypeError', 'ReferenceError', 'RangeError', 'SyntaxError',
      'URIError', 'EvalError', 'AggregateError', 'DOMException', 'QuotaExceededError', 'SecurityError', 'AbortError'])
    if (typeof value.name === 'string' && allowedTypes.has(value.name)) evidence.exceptionType = value.name

    // Read text only for coarse classification. Never persist the message or stack.
    const message = typeof value.message === 'string' ? value.message : (eventMeta?.message || '')
    classifyMessage(message, evidence, value.name)

    if (typeof value.stack === 'string') {
      const match = value.stack.match(/(?:^|[\\/])([^\\/\n?:]+\.(?:[cm]?[jt]sx?|vue))(?:\?[^:\s]*)?:(\d+):(\d+)/m)
      if (match) {
        const file = match[1]
        const line = Number(match[2])
        const col = Number(match[3])
        if (/^[A-Za-z0-9_.-]{1,120}$/.test(file)) evidence.sourceFile = file
        if (Number.isSafeInteger(line) && line > 0) evidence.sourceLine = line
        if (Number.isSafeInteger(col) && col > 0) evidence.sourceColumn = col
      }
    }
  } else if (eventMeta?.message) {
    classifyMessage(eventMeta.message, evidence)
  }

  if (!evidence.sourceFile && eventMeta?.filename) {
    const match = eventMeta.filename.match(/([^\\/\n?:]+\.(?:[cm]?[jt]sx?|vue))(?:$|\?)/i)
    const file = match?.[1]
    if (file && /^[A-Za-z0-9_.-]{1,120}$/.test(file)) evidence.sourceFile = file
  }
  if (!evidence.sourceLine && eventMeta?.lineno && Number.isSafeInteger(eventMeta.lineno) && eventMeta.lineno > 0) {
    evidence.sourceLine = eventMeta.lineno
  }
  if (!evidence.sourceColumn && eventMeta?.colno && Number.isSafeInteger(eventMeta.colno) && eventMeta.colno > 0) {
    evidence.sourceColumn = eventMeta.colno
  }
  return evidence
}

const VUE_PROD_ERROR_INFO: Record<string, string> = {
  '0': 'setup', '1': 'render', '2': 'watcher', '3': 'watcher', '4': 'watcher',
  '5': 'event_handler', '6': 'event_handler', '7': 'lifecycle', '8': 'lifecycle',
  '9': 'lifecycle', '10': 'lifecycle', '11': 'lifecycle', '12': 'lifecycle',
  '13': 'lifecycle', '14': 'lifecycle', '15': 'scheduler', '16': 'component_update', '17': 'render',
}

function vueErrorKind(info: string): string {
  if (info in VUE_PROD_ERROR_INFO) return VUE_PROD_ERROR_INFO[info]
  const value = info.toLowerCase()
  if (value.includes('render')) return 'render'
  if (value.includes('update')) return 'component_update'
  if (value.includes('watch')) return 'watcher'
  if (value.includes('event')) return 'event_handler'
  if (value.includes('scheduler')) return 'scheduler'
  if (value.includes('setup')) return 'setup'
  if (value.includes('lifecycle') || value.includes('hook')) return 'lifecycle'
  return 'unknown'
}

function reportRuntimeFailure(error: unknown, vueInfo?: string, instance?: ComponentPublicInstance | null,
  eventMeta?: { filename?: string; lineno?: number; colno?: number; message?: string }) {
  const now = Date.now() / 1000
  if (now - (lastFailure ?? 0) < 10) return
  lastFailure = now

  const evidence = errorDetails(error, eventMeta)
  if (vueInfo) evidence.vueInfo = vueErrorKind(vueInfo)
  const componentName = safeComponentName(instance)
  if (componentName) evidence.componentName = componentName

  void (async () => {
    try {
      const response = await fetch('/api/diagnostics/client-runtime', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ evidence }),
      })
      if (!response.ok) throw new Error('diagnostic persistence failed')
      const body = await response.json() as { diagnostic?: unknown }
      surfaceDiagnostic(readDiagnostic(body.diagnostic) || localDiagnostic('client.runtime', undefined, undefined, evidence))
    } catch {
      surfaceDiagnostic(localDiagnostic('client.runtime', undefined, undefined, evidence))
    }
  })()
}

const benignResizeObserver = /^ResizeObserver loop (?:completed with undelivered notifications|limit exceeded)\.?$/i

function isBenignWindowError(event: ErrorEvent) {
  return !event.error && benignResizeObserver.test(event.message || '')
}

app.config.errorHandler = (error, instance, info) => reportRuntimeFailure(error, info, instance)
window.addEventListener('error', event => {
  if (isBenignWindowError(event)) return
  reportRuntimeFailure(event.error, undefined, undefined, {
    filename: event.filename, lineno: event.lineno, colno: event.colno, message: event.message,
  })
})
window.addEventListener('unhandledrejection', event => {
  const reason = event.reason as { name?: unknown } | null
  if (reason?.name !== 'AbortError' && reason?.name !== 'ApiError') reportRuntimeFailure(event.reason)
})
app.use(router).mount('#app')
