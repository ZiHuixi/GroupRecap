// reports: HTTP resource functions and their response readers.
import { API_BASE } from './http'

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

  // A delayed or missed SSE terminal frame must not hide a saved result.
  const checkStatus = async () => {
    if (closed || checking) return
    checking = true
    try {
      const res = await fetch(base + '/status')
      if (closed) return
      if (!res.ok) {
        if (res.status === 404 && Date.now() - lastBeat > 20000) {
          finish()
          onError(new Error('这次分析未保存或已被移除，请从已保存的聊天任务重新分析'))
        }
        return
      }
      const data = (await res.json()) as ProgressEvent
      if (closed) return
      onEvent(data)
      if (data.done || data.error) finish()
    } catch { /* Keep the stream and the next status check alive. */ }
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
      onEvent(data)
      if (data.done || data.error) finish()
    } catch {
      onEvent({ message: raw })
    }
  }

  try {
    source = new EventSource(url)
    source.onmessage = (ev) => handle(ev.data)
    source.addEventListener('progress', (ev) => handle((ev as MessageEvent).data))
    source.addEventListener('stage', (ev) => handle((ev as MessageEvent).data))
    source.addEventListener('done', (ev) => {
      if (closed) return
      let payload: ProgressEvent = { done: true, progress: 1 }
      try {
        payload = { ...(JSON.parse((ev as MessageEvent).data) as ProgressEvent), done: true, progress: 1 }
      } catch {
        /* 空 data 也当作完成 */
      }
      onEvent(payload)
      finish()
    })
    source.addEventListener('cancelled', (ev) => {
      if (closed) return
      let payload: ProgressEvent = {}
      try { payload = JSON.parse((ev as MessageEvent).data) as ProgressEvent } catch { /* Invalid event; the next status update remains authoritative. */ }
      onEvent({ ...payload, done: true, cancelled: true, message: '已取消' })
      finish()
    })
    source.addEventListener('error', (ev) => {
      if (closed) return
      const payload = (ev as MessageEvent).data
      if (payload) {
        onEvent({ error: String(payload) })
        finish()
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
