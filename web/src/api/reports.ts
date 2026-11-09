// reports: HTTP resource functions and their response readers.
import type { Report } from '../types'
import { API_BASE, ApiError, readError, withKey } from './http'

export interface ProgressEvent {
  stage?: string
  progress?: number
  message?: string
  done?: boolean
  error?: string
  /** 用户点了取消：cancelling = 已请求未停下，cancelled = 已确认停下 */
  cancelled?: boolean
  cancelling?: boolean
  report_id?: string
  reportId?: string
  analysisId?: string
  /** 重新分析时后端报告这次实际重跑了哪几层（job.layers） */
  layers?: string[]
}

/** 隐私档：private = 不脱敏（默认）／share／public。生成时生效，不是渲染时打码。 */
export type PrivacyMode = 'private' | 'share' | 'public'

export interface UploadOptions {
  avatarZip?: File | null
  autoSelect?: boolean
  useStopwords?: boolean
  startDate?: string
  endDate?: string
  aiEnabled?: boolean
  apiKey?: string
  privacyMode?: PrivacyMode
  /** 参数面板挑的那一组（key -> value）。后端按注册表校验，认不出的键会被丢掉。 */
  params?: Record<string, unknown>
}

/**
 * 是否是「已经生成的 report.json」（而不是 QCE 原始导出）。
 *
 * 判据从 leaderboards 换成了 meta + senders：旧的 24 榜已整体退场，一份新报告
 * 顶层可能连 blocks 都没有（项级没算过），但 meta 与 senders 是 7 个必需键里
 * 最先出现、最不会缺的两个 —— 拿它们认报告，比拿一个已经不存在的键稳。
 */
export function looksLikeReport(value: unknown): value is Report {
  if (!value || typeof value !== 'object') return false
  const obj = value as Record<string, unknown>
  const meta = obj.meta
  return typeof meta === 'object' && meta !== null && Array.isArray(obj.senders)
}

/** 读取本地文件为文本（带 BOM 兼容）。 */
export function readFileText(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      const text = String(reader.result ?? '').replace(/^\uFEFF/, '')
      resolve(text)
    }
    reader.onerror = () => reject(new ApiError('读取文件失败：' + file.name))
    reader.readAsText(file, 'utf-8')
  })
}

export interface UploadHandle {
  id: string
  report?: Report
}

/**
 * 上传 QCE 导出，后端分析。返回 report_id（或后端直接回传的报告）。
 * 上传成功后由 streamProgress 订阅 SSE 进度。
 */
export async function uploadExport(file: File, options: UploadOptions = {}): Promise<UploadHandle> {
  const form = new FormData()
  form.append('file', file, file.name)
  if (options.avatarZip) form.append('avatars', options.avatarZip, options.avatarZip.name)
  if (options.autoSelect !== undefined) form.append('auto_select', String(options.autoSelect))
  if (options.useStopwords !== undefined) form.append('use_stopwords', String(options.useStopwords))
  if (options.startDate) form.append('start_date', options.startDate)
  if (options.endDate) form.append('end_date', options.endDate)
  if (options.aiEnabled) form.append('ai_enabled', 'true')
  if (options.privacyMode) form.append('privacy_mode', options.privacyMode)
  //: 参数走一个 JSON 串而不是一百多个 Form 字段：注册表随时加参数，逐个列出来每加
  //: 一个都得改签名、改前端、改用例。后端 _params_form 负责解析与校验。
  if (options.params && Object.keys(options.params).length) {
    form.append('params', JSON.stringify(options.params))
  }

  let res: Response
  try {
    res = await fetch(API_BASE + '/report', {
      method: 'POST',
      body: form,
      headers: withKey({}, options.aiEnabled ? options.apiKey : undefined)
    })
  } catch {
    throw new ApiError('连不上后端服务（请确认它已在本机运行）')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)

  const data = (await res.json()) as Record<string, unknown>
  if (looksLikeReport(data)) {
    const id = String(data.report_id ?? (data.meta as Record<string, unknown> | undefined)?.report_id ?? '')
    return { id, report: data as Report }
  }
  const id = String(data.id ?? data.report_id ?? data.reportId ?? '')
  if (!id) throw new ApiError('后端没有返回 report_id')
  return { id, report: looksLikeReport(data.report) ? (data.report as Report) : undefined }
}

/**
 * 订阅解析进度（SSE）。返回取消函数。
 * 后端事件形如：event: progress / data: {"stage":"...","progress":0.4,"message":"..."}
 * 结束后会收到 event: done（或 progress 里 done:true）。
 */
export function streamProgress(
  id: string,
  onEvent: (evt: ProgressEvent) => void,
  onError: (err: Error) => void,
  resource: 'report' | 'analysis' = 'report'
): () => void {
  const base = API_BASE + '/' + resource + '/' + encodeURIComponent(id)
  const url = base + '/events'
  let source: EventSource | null = null
  let closed = false
  let lastBeat = Date.now()
  let pollTimer: number | undefined

  const finish = () => {
    if (closed) return
    closed = true
    if (source) source.close()
    if (pollTimer !== undefined) window.clearInterval(pollTimer)
  }

  const handle = (raw: string) => {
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
      let payload: ProgressEvent = {}
      try { payload = JSON.parse((ev as MessageEvent).data) as ProgressEvent } catch { /* Legacy empty event. */ }
      onEvent({ ...payload, done: true, cancelled: true, message: '已取消' })
      finish()
    })
    source.addEventListener('error', (ev) => {
      const payload = (ev as MessageEvent).data
      if (payload) {
        onEvent({ error: String(payload) })
        finish()
        return
      }
      // 网络层错误：EventSource 会自动重连；连续 3 次无心跳才判定失败
      if (Date.now() - lastBeat > 20000) {
        finish()
        onError(new ApiError('进度连接中断，请重试或直接打开报告'))
      }
    })
  } catch {
    // 环境不支持 EventSource 时退化为轮询
    pollTimer = window.setInterval(async () => {
      try {
        const res = await fetch(base + '/status')
        if (!res.ok) return
        const data = (await res.json()) as ProgressEvent
        onEvent(data)
        if (data.done || data.error) finish()
      } catch {
        /* 下一拍再试 */
      }
    }, 1200)
  }

  return finish
}

/** 历史报告条目（后端 /api/reports 的一行，字段已转成 camelCase）。 */
export interface ReportSummary {
  id: string
  groupName: string
  groupId: string
  title: string
  totalMessages: number
  analyzedMessages: number
  jsonBytes: number
  generatedAt: string
  createdTs: number
  /** false = 索引里有、磁盘上的 json 已经没了 */
  exists: boolean
}

export interface ReportList {
  reports: ReportSummary[]
  /** 索引表里的行数 */
  indexed: number
  /** 磁盘上的 json 数量。与 indexed 不等说明有漂移 */
  onDisk: number
}

/**
 * 历史报告列表。数据源是后端 SQLite 索引 + 磁盘补漏，
 * 所以老报告（索引是后加的那几次）也会出现在这里。
 */
export async function fetchReports(limit = 50): Promise<ReportList> {
  const res = await fetch(API_BASE + '/reports?limit=' + encodeURIComponent(String(limit)))
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  const raw = Array.isArray(data.reports) ? data.reports : []
  const reports = raw
    .filter((x): x is Record<string, unknown> => !!x && typeof x === 'object')
    .map((x) => ({
      id: String(x.id ?? ''),
      groupName: String(x.group_name ?? ''),
      groupId: String(x.group_id ?? ''),
      title: String(x.title ?? ''),
      totalMessages: Number(x.total_messages ?? 0) || 0,
      analyzedMessages: Number(x.analyzed_messages ?? 0) || 0,
      jsonBytes: Number(x.json_bytes ?? 0) || 0,
      generatedAt: String(x.generated_at ?? ''),
      createdTs: Number(x.created_ts ?? 0) || 0,
      exists: x.exists !== false
    }))
    .filter((x) => x.id)
  return {
    reports,
    indexed: Number(data.indexed ?? 0) || 0,
    onDisk: Number(data.on_disk ?? 0) || 0
  }
}

/** 删掉一份报告（json 文件 + 索引行 + 上传的原文件）。 */
export async function deleteReport(id: string): Promise<void> {
  const res = await fetch(API_BASE + '/reports/' + encodeURIComponent(id), { method: 'DELETE' })
  if (!res.ok) throw new ApiError(await readError(res), res.status)
}

/**
 * 请求取消一个后台任务。
 * 返回 true = 取消标志已置上（后台会在段边界停下，最长等一段）；
 * 返回 false = 任务已经结束了，没什么可取消的。
 */
export async function cancelReport(id: string): Promise<boolean> {
  const res = await fetch(API_BASE + '/report/' + encodeURIComponent(id) + '/cancel', { method: 'POST' })
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  return Boolean(data.cancelled)
}

export async function fetchReport(id: string): Promise<Report> {
  const res = await fetch(API_BASE + '/report/' + encodeURIComponent(id))
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  if (looksLikeReport(data)) return data as Report
  if (looksLikeReport(data.report)) return data.report as Report
  throw new ApiError('后端返回的不是 report.json')
}
