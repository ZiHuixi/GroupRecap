// reports: HTTP resource functions and their response readers.
import { API_BASE } from './http'
import { localDiagnostic, readDiagnostic, surfaceDiagnostic, type Diagnostic } from '../lib/diagnostics'

export interface ProgressEvent {
  stage?: string
  progress?: number
  message?: string
  done?: boolean
  error?: string
  /** 用户点了取消：cancelling = 已请求未停下，cancelled = 已确认停下 */
  cancelled?: boolean
  cancelling?: boolean
  analysisId?: string
  activeSteps?: string[]
  elapsedSeconds?: number
  completedUnits?: number
  totalUnits?: number
  stepLabel?: string
  unitLabel?: string
  remainingSeconds?: number
  remainingRange?: { minSeconds: number; maxSeconds: number }
  estimateAt?: number
  revision?: number
  operationId?: string
  diagnostic?: Diagnostic
  connectionIssue?: Diagnostic
}

/** 隐私档：private = 不脱敏（默认）／share／public。生成时生效，不是渲染时打码。 */
export type PrivacyMode = 'private' | 'share' | 'public'

/**
 * 订阅解析进度（SSE）。返回取消函数。
 * 后端事件形如：event: progress / data: {"stage":"...","progress":0.4,"message":"..."}
 * 结束后会收到 event: done（或 progress 里 done:true）。
 */
export function streamProgress(
  id: string,
  onEvent: (evt: ProgressEvent) => void,
  onError: (err: Error) => void,
): () => void {
  const base = API_BASE + '/analysis/' + encodeURIComponent(id)
  const url = base + '/events'
  let source: EventSource | null = null
  let closed = false
  let lastBeat = Date.now()
  let pollTimer: number | undefined
  let checking = false
  let firstMissingAt: number | undefined
  let revision = 0
  let operationId: string | undefined
  let connectionIssue: Diagnostic | undefined

  const accept = (data: ProgressEvent) => {
    if (data.revision !== undefined) {
      if (data.revision < revision) return
      revision = data.revision
    }
    operationId = data.operationId || operationId
    connectionIssue = undefined
    onEvent({ ...data, diagnostic: readDiagnostic(data.diagnostic) })
    if (data.done || data.error || data.cancelled) finish()
  }

  const disconnected = (message: string) => {
    if (closed) return
    finish()
    onError(new Error(message))
  }

  const unreachable = (status?: number) => {
    if (connectionIssue) return
    connectionIssue = localDiagnostic('client.progress_unreachable', status, operationId)
    surfaceDiagnostic(connectionIssue)
    onEvent({ connectionIssue })
  }

  // A delayed or missed SSE terminal frame must not hide a saved result.
  const checkStatus = async () => {
    if (closed || checking) return
    checking = true
    try {
      const res = await fetch(base + '/status', { signal: AbortSignal.timeout(8000) })
      if (closed) return
      if (!res.ok) {
        let diag: Diagnostic | undefined
        try {
          const body = await res.json() as { diagnostic?: unknown }
          diag = readDiagnostic(body?.diagnostic)
        } catch { /* ignore unreadable error payload */ }
        if (diag) surfaceDiagnostic(diag)
        if (res.status === 404) {
          firstMissingAt ??= Date.now()
          if (Date.now() - firstMissingAt > 3000 && Date.now() - lastBeat > 3000) {
            if (diag) onEvent({ diagnostic: diag })
            disconnected('未找到本次分析。可返回数据来源重试。')
          }
        } else if (diag) {
          onEvent({ diagnostic: diag })
        } else if (Date.now() - lastBeat > 20000) {
          unreachable(res.status)
        }
        return
      }
      const data = (await res.json()) as ProgressEvent
      if (closed) return
      firstMissingAt = undefined
      lastBeat = Date.now()
      accept(data)
    } catch {
      if (Date.now() - lastBeat > 20000) unreachable()
    }
    finally { checking = false }
  }

  const finish = () => {
    if (closed) return
    closed = true
    if (source) source.close()
    if (pollTimer !== undefined) window.clearInterval(pollTimer)
  }

  const handle = (raw: string) => {
    if (closed) return
    lastBeat = Date.now()
    if (!raw) return
    try {
      const data = JSON.parse(raw) as ProgressEvent
      accept(data)
    } catch {
      unreachable()
    }
  }

  try {
    source = new EventSource(url)
    source.onmessage = (ev) => handle(ev.data)
    source.addEventListener('progress', (ev) => handle((ev as MessageEvent).data))
    source.addEventListener('stage', (ev) => handle((ev as MessageEvent).data))
    source.addEventListener('interrupted', (ev) => handle((ev as MessageEvent).data))
    source.addEventListener('done', (ev) => {
      if (closed) return
      let payload: ProgressEvent = { done: true, progress: 1 }
      try {
        const parsed = JSON.parse((ev as MessageEvent).data) as ProgressEvent
        payload = { ...parsed, diagnostic: readDiagnostic(parsed.diagnostic), done: true, progress: 1 }
      } catch {
        /* 空 data 也当作完成 */
      }
      onEvent(payload)
      finish()
    })
    source.addEventListener('cancelled', (ev) => {
      if (closed) return
      let payload: ProgressEvent = {}
      try {
        const parsed = JSON.parse((ev as MessageEvent).data) as ProgressEvent
        payload = { ...parsed, diagnostic: readDiagnostic(parsed.diagnostic) }
      } catch { /* Invalid event; the next status update remains authoritative. */ }
      onEvent({ ...payload, done: true, cancelled: true, message: '已取消' })
      finish()
    })
    source.addEventListener('error', (ev) => {
      if (closed) return
      const payload = (ev as MessageEvent).data
      if (payload) {
        try { accept({ ...JSON.parse(payload), done: true }) }
        catch { void checkStatus() }
        return
      }
      // Keep status polling alive if the event stream cannot recover.
      if (Date.now() - lastBeat > 20000) {
        source?.close()
        source = null
        void checkStatus()
      }
    })
  } catch {
    // 环境不支持 EventSource 时退化为轮询
    // Polling below also supports environments without EventSource.
  }

  pollTimer = window.setInterval(() => { void checkStatus() }, 1200)
  void checkStatus()

  return finish
}
