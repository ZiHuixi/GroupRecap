// 后端契约层。
// 说明：report.json 是唯一的数据契约；其余接口都是「拿报告 / 出 HTML / 跑分析 / 导出」。
// 所有地址都以 /api 开头，开发期由 vite proxy 转到 http://127.0.0.1:8765。

import type {
  BlockCatalog, PageSpec, ParamsPayload, PersonDetail, PersonList, Plan, ReanalyzeResult, Report, Theme,
  TopWord, WordPair
} from './types'

export const API_BASE = '/api'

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

export class ApiError extends Error {
  status: number
  constructor(message: string, status = 0) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

function withKey(headers: Record<string, string>, apiKey?: string): Record<string, string> {
  if (apiKey) headers['X-API-Key'] = apiKey
  return headers
}

async function readError(res: Response): Promise<string> {
  try {
    const data = await res.json()
    if (data && typeof data === 'object') {
      return String((data as Record<string, unknown>).error ?? (data as Record<string, unknown>).message ?? JSON.stringify(data))
    }
    return String(data)
  } catch {
    try {
      const text = await res.text()
      return text.slice(0, 300)
    } catch {
      return 'HTTP ' + res.status
    }
  }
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
  onError: (err: Error) => void
): () => void {
  const url = API_BASE + '/report/' + encodeURIComponent(id) + '/events'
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
    source.addEventListener('cancelled', () => {
      //: 后端在段边界停下后发这个事件，之后还会补一个 done 帧
      onEvent({ cancelled: true, message: '已取消' })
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
        const res = await fetch(API_BASE + '/report/' + encodeURIComponent(id) + '/status')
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

/** 自包含单文件 HTML 的下载地址。 */
export function reportHtmlUrl(id: string): string {
  return API_BASE + '/report/' + encodeURIComponent(id) + '/html'
}

/** 一次导出落盘的结果：文件已经在后端的 data/exports/ 里，path 是绝对路径。 */
export interface ExportResult {
  name: string
  path: string
  dir: string
  suffix: string
  bytes: number
}

/**
 * 导出 HTML —— **由后端直接写盘**，不经过浏览器。
 *
 * 为什么不用 downloadReportHtml：那条路把落盘交给浏览器，在某些受限环境里
 * Chrome 会弹「没有权限在此位置保存文件」；失败发生在浏览器内部，我们既拿不到
 * 异常也写不进日志。后端写盘则是确定性的：拿到 200 就一定有这个文件。
 */
export async function exportReportHtml(id: string, name: string): Promise<ExportResult> {
  const url = API_BASE + '/report/' + encodeURIComponent(id) + '/export/html?name=' + encodeURIComponent(name)
  let res: Response
  try {
    res = await fetch(url, { method: 'POST' })
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  return (await res.json()) as ExportResult
}

/** 导出 PNG —— 图在浏览器里画好，字节交给后端写盘（同样避开浏览器落盘）。 */
export async function exportReportPng(id: string, blob: Blob, name: string): Promise<ExportResult> {
  const url = API_BASE + '/report/' + encodeURIComponent(id) + '/export?name=' + encodeURIComponent(name)
  let res: Response
  try {
    res = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'image/png' },
      body: blob
    })
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  return (await res.json()) as ExportResult
}

/** 在系统文件管理器里选中一个导出文件（路径必须是 exports/ 之内的）。 */
export async function revealExport(path: string): Promise<void> {
  let res: Response
  try {
    res = await fetch(API_BASE + '/export/reveal', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path })
    })
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
}

/** 触发浏览器下载（fetch + blob，失败时回退到 <a download>）。 */
export async function downloadReportHtml(id: string, filename: string): Promise<void> {
  let res: Response
  try {
    res = await fetch(reportHtmlUrl(id))
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  //: 后端在找不到 standalone.html 时会退化成下载 report.json（application/json），
  //: 但文件名还是 .html —— 不拦下来用户会得到一个「打不开的网页」。见 4.7。
  const type = (res.headers.get('content-type') || '').toLowerCase()
  if (type.includes('application/json')) {
    throw new ApiError('后端没有可用的 HTML 模板（standalone.html 缺失），请先运行 npm run build:standalone')
  }
  const blob = await res.blob()
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 4000)
}

/**
 * 主题列表。**前端已经没有消费者了** —— 四套「页面主题」按 §1.11 整体下架，
 * 「主题」一词从此只指报告模板。这里保留它是因为后端 GET /api/themes 还在
 * （它同时给 data/themes/*.json 里的自定义主题留了口子），删掉会让契约层与
 * 后端路由对不上。要复活页面主题时从这里接回去即可。
 */
export async function fetchThemes(): Promise<Theme[]> {
  const res = await fetch(API_BASE + '/themes')
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const text = await res.text()
  let data: unknown
  try {
    data = JSON.parse(text)
  } catch {
    // 静态托管把 /api/themes 回退成 index.html 时会走到这里
    throw new ApiError('主题接口不可用')
  }
  const list = Array.isArray(data) ? data : ((data as Record<string, unknown>).themes as unknown[])
  if (!Array.isArray(list)) throw new ApiError('主题接口返回格式不对')
  return list
    .filter((x): x is Record<string, unknown> => !!x && typeof x === 'object')
    .map((x) => ({
      id: String(x.id ?? x.name ?? ''),
      name: String(x.name ?? x.id ?? '未命名主题'),
      description: x.description ? String(x.description) : '',
      vars: (x.vars as Record<string, string>) ?? {},
      builtin: Boolean(x.builtin)
    }))
    .filter((t) => t.id)
}

export interface ReportWords {
  words: TopWord[]
  pairs: WordPair[]
}

/** 热词 + 拼词建议（拼词微调面板的数据源）。pairs 只在本进程分析过该报告时才有。 */
export async function fetchReportWords(id: string): Promise<ReportWords> {
  const res = await fetch(API_BASE + '/report/' + encodeURIComponent(id) + '/words')
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  const words = Array.isArray(data.words) ? (data.words as TopWord[]) : []
  const pairs = Array.isArray(data.pairs) ? (data.pairs as WordPair[]) : []
  return { words, pairs }
}

/** 把两个词合成一个写进本机词表（下次分析生效，不改旧报告）。 */
export async function mergeWords(
  id: string,
  payload: { word: string; groupId?: string; weight?: number }
): Promise<{ ok: boolean; id: number; word: string }> {
  const res = await fetch(API_BASE + '/report/' + encodeURIComponent(id) + '/words/merge', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ word: payload.word, group_id: payload.groupId ?? '', weight: payload.weight })
  })
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  return { ok: Boolean(data.ok), id: Number(data.id) || 0, word: String(data.word ?? payload.word) }
}

/** AI 文案：后端可选能力，失败时前端回退到规则文案。 */
export async function generateCopy(payload: {
  report_id?: string
  scope: 'overview' | 'boards'
  prompt?: string
  apiKey?: string
}): Promise<string> {
  const res = await fetch(API_BASE + '/ai/copy', {
    method: 'POST',
    headers: withKey({ 'Content-Type': 'application/json' }, payload.apiKey),
    body: JSON.stringify({ report_id: payload.report_id, scope: payload.scope, prompt: payload.prompt })
  })
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  return String(data.text ?? data.copy ?? '')
}

/* --------------------------------------------------------------- 取舍（plan） */
// 三段流水线：POST /report 分析 → GET /candidates/{id} 浏览候选（top_n=200、头像外置）
// → POST /plan/{id} 存取舍 → POST /export/{id} 落盘成正式报告。
// plan 只存覆写字段，原始值永远在候选包里；值级只有 name 与 display。

/** 取候选包：与正式报告同形，差别只有 top_n=200 和 avatars 是文件名（走 avatarUrl）。 */
export async function fetchCandidates(id: string): Promise<Report> {
  const res = await fetch(API_BASE + '/candidates/' + encodeURIComponent(id))
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  let data: unknown
  try {
    data = await res.json()
  } catch {
    //: 静态托管会把 404 兜成 index.html，JSON.parse 在这里就炸了 —— 报同一句话。
    throw new ApiError('候选包不存在（可能已经删除，或者分析还没跑完）')
  }
  if (looksLikeReport(data)) return data as Report
  throw new ApiError('候选包不存在（可能已经删除，或者分析还没跑完）')
}

/**
 * 分析项目录（207 项 / 23 域）。取舍页的项级开关全靠这一份渲染，
 * 前端不硬编码任何分析项 —— 加一项只改 Python 清单（app/core/insights/meta.py）。
 *
 * 坏数据一律按空处理而不是抛：这项能力缺了，取舍页只把「分析项」区藏起来，
 * 榜级取舍照常工作。
 */
export async function fetchBlocks(): Promise<BlockCatalog> {
  let res: Response
  try {
    res = await fetch(API_BASE + '/blocks')
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  let data: unknown
  try {
    data = await res.json()
  } catch {
    //: 静态托管把 /api/blocks 兜成 index.html 时 JSON.parse 在这里就炸
    throw new ApiError('分析项目录接口不可用')
  }
  return normalizeBlocks(data)
}

function normalizeBlocks(raw: unknown): BlockCatalog {
  const data = (raw ?? {}) as Record<string, unknown>
  const domainRows = Array.isArray(data.domains) ? data.domains : []
  const itemRows = Array.isArray(data.items) ? data.items : []
  const domains = domainRows
    .filter((x): x is Record<string, unknown> => !!x && typeof x === 'object')
    .map((x) => ({
      key: String(x.key ?? ''),
      name: String(x.name ?? x.key ?? ''),
      defaultOn: x.defaultOn !== false,
      count: Number(x.count) || 0
    }))
    .filter((x) => x.key)
  const items = itemRows
    .filter((x): x is Record<string, unknown> => !!x && typeof x === 'object')
    .map((x) => ({
      key: String(x.key ?? ''),
      domain: String(x.domain ?? ''),
      domainName: String(x.domainName ?? x.domain ?? ''),
      name: String(x.name ?? x.key ?? ''),
      prim: String(x.prim ?? ''),
      desc: String(x.desc ?? ''),
      tier: String(x.tier ?? ''),
      order: Number(x.order) || 0,
      scope: String(x.scope ?? ''),
      attach: Boolean(x.attach),
      layer: String(x.layer ?? ''),
      cost: String(x.cost ?? ''),
      designUnit: String(x.designUnit ?? ''),
      defaultOn: x.defaultOn !== false
    }))
    .filter((x) => x.key)
  //: 设计单元目录：老后端没有这一段时给空数组（取舍页据此判断「能不能判兼容」）。
  const unitRows = Array.isArray(data.units) ? data.units : []
  const units = unitRows
    .filter((x): x is Record<string, unknown> => !!x && typeof x === 'object')
    .map((x) => ({
      id: String(x.id ?? ''),
      prim: String(x.prim ?? ''),
      name: String(x.name ?? x.id ?? ''),
      form: String(x.form ?? ''),
      why: String(x.why ?? '')
    }))
    .filter((x) => x.id)
  return {
    version: Number(data.version) || 1,
    domains,
    units,
    items
  }
}

/**
 * 读已存的取舍。没改过时返回 null（不是 404）。
 *
 * v2 的 plan 有 blocks / template / mode / pages 四段（v1 的 boards 段已废弃）。
 * 判断「改没改过」不能只看 blocks：只调过排版、没动任何开关时，plan 里只有
 * {"version":2,"template":...,"pages":[...]} —— 那份**必须**读回来，否则重开
 * 取舍页排版就没了（2026-11-06 实测踩到：存得进、读不回）。
 * 四个键一个都没有才当「没改过」，回退到默认全量。
 */
export async function fetchPlan(id: string): Promise<Plan | null> {
  const res = await fetch(API_BASE + '/plan/' + encodeURIComponent(id))
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  const plan = data.plan
  if (!plan || typeof plan !== 'object') return null
  const raw = plan as Record<string, unknown>
  const touched =
    Array.isArray(raw.blocks) ||
    Array.isArray(raw.pages) ||
    Boolean(raw.template) ||
    Boolean(raw.mode)
  if (!touched) return null
  return plan as Plan
}

/** 存取舍。传 null 等于清空（回到全量）。返回后端归一化后的 plan。 */
export async function savePlan(id: string, plan: Plan | null): Promise<Plan> {
  let res: Response
  try {
    res = await fetch(API_BASE + '/plan/' + encodeURIComponent(id), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ plan })
    })
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  const saved = data.plan as Plan | undefined
  //: 与 fetchPlan 同一条判据：只调过排版 / 只选过模板的 plan 也是有效 plan。
  if (!saved || typeof saved !== 'object') return { version: 2 }
  return saved
}

export interface PlanExportResult {
  reportId: string
  path: string
  bytes: number
  topN: number
  boards: number
}

/** 按当前 plan 导出：覆盖写成正式 report.json，之后报告页看到的就是取舍后的版本。 */
export async function exportPlan(id: string): Promise<PlanExportResult> {
  let res: Response
  try {
    res = await fetch(API_BASE + '/export/' + encodeURIComponent(id), { method: 'POST' })
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  return {
    reportId: String(data.report_id ?? id),
    path: String(data.path ?? ''),
    bytes: Number(data.bytes) || 0,
    topN: Number(data.topN) || 0,
    boards: Number(data.boards) || 0
  }
}

/* ------------------------------------------------------- 报告模板（单文件 HTML） */
// 模板是 _archive/old-trees/design/templates/<id>/ 下的一整套静态文件（现役副本在 templates/<id>/），由后端拼成单文件 HTML
// （app/render/templates.py）：css / js / 数据 / 头像 / 取舍全部内联，可以拷走后
// file:// 直开。与上面的 exportReportHtml 不是一回事 —— 那个导出的是 Vue 报告页的壳。

/** 模板声明的出图方案（manifest 里 imagePlan 的摘要，GET /api/templates 带出来的）。 */
export interface ImagePlanSummary {
  /** 出几张。 */
  count: number
  /** 比例，如 3:4。 */
  ratio: string
  /** 画布像素尺寸，由 ratio 与 width 推出来，模板不自己写 height。 */
  width: number
  height: number
  cards: { id: string; kind: string; title: string }[]
}

/** 一个可用的报告模板（GET /api/templates 的 templates 数组里的一项）。 */
export interface TemplateInfo {
  id: string
  name: string
  tagline?: string
  version?: string
  standard?: string
  scenes?: number
  supports?: number
  accent?: string
  accent2?: string
  /** 单独设计过的设计单元（招牌版式）；这些项走模板自己的版式 */
  featured?: string[]
  /** 接受哪些设计单元；不在这个列表里的分析项在取舍页置灰 */
  accepts?: string[]
  /** 出图方案；模板没声明 imagePlan（或声明是坏的）时是 null —— 这种模板不出图。 */
  images?: ImagePlanSummary | null
}

export interface TemplateListResult {
  templates: TemplateInfo[]
  /** 后端建议的默认模板 id；一个模板都没有时是空串。 */
  fallback: string
}

/** 收一串字符串 id（featured / accepts）：非数组给空、空串丢掉、不校验语义。 */
function readStrings(raw: unknown): string[] {
  if (!Array.isArray(raw)) return []
  const out: string[] = []
  for (const item of raw) {
    const text = String(item ?? '').trim()
    if (text && !out.includes(text)) out.push(text)
  }
  return out
}

/** 把接口给的出图摘要收成强类型；坏数据当「不出图」，不抛（列模板不该因此失败）。 */
function readImagePlan(raw: unknown): ImagePlanSummary | null {
  if (!raw || typeof raw !== 'object') return null
  const box = raw as Record<string, unknown>
  const count = Number(box.count) || 0
  if (count <= 0) return null
  const cards = Array.isArray(box.cards) ? box.cards : []
  return {
    count,
    ratio: String(box.ratio ?? ''),
    width: Number(box.width) || 0,
    height: Number(box.height) || 0,
    cards: cards
      .filter((x): x is Record<string, unknown> => !!x && typeof x === 'object')
      .map((x) => ({
        id: String(x.id ?? ''),
        kind: String(x.kind ?? ''),
        title: String(x.title ?? '')
      }))
  }
}

/** 列出可用模板。读不出 manifest 的坏模板后端已经跳过了，这里不会再撞上白屏目录。 */
export async function fetchTemplates(): Promise<TemplateListResult> {
  let res: Response
  try {
    res = await fetch(API_BASE + '/templates')
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  const rows = Array.isArray(data.templates) ? data.templates : []
  const templates = rows
    .filter((x): x is Record<string, unknown> => !!x && typeof x === 'object')
    .map((x) => ({
      id: String(x.id ?? ''),
      name: String(x.name ?? x.id ?? '未命名模板'),
      tagline: String(x.tagline ?? ''),
      version: String(x.version ?? ''),
      standard: String(x.standard ?? ''),
      scenes: Number(x.scenes) || 0,
      supports: Number(x.supports) || 0,
      accent: String(x.accent ?? ''),
      accent2: String(x.accent2 ?? ''),
      featured: readStrings(x.featured),
      accepts: readStrings(x.accepts),
      images: readImagePlan(x.images)
    }))
    .filter((t) => t.id)
  const fallback = String(data.default ?? '') || (templates[0]?.id ?? '')
  return { templates, fallback }
}

/** 一个模板的完整白名单（GET /api/templates/{id}）。
 *  与 TemplateInfo 的区别：这里多给 standard_items / unsupported / fallback / future，
 *  取舍页靠它们算「标准模式装了哪些项」。契约在 app/render/templates.py:whitelist()。 */
export interface TemplateDetail extends TemplateInfo {
  /** 标准模式的项集合（顺序即模板推荐顺序）；不在里面的项不进标准模式 */
  standard_items: string[]
  /** 常见项的单独适配（语义是「默认关」） */
  adapted: string[]
  /** 模板明确不支持的项：两种模式下一律不出现，取舍页要置灰 */
  unsupported: string[]
  /** 兜底设计的原语清单；非空 = 模板声明了兜底，自定义模式才把白名单外的项算进来 */
  fallback: string[]
  /** 后来新增的项是否自动可选：accept / reject / ask */
  future: string
  /** 模板自己的分屏（manifest.layout，模块化编辑器的初始页）；契约在 templates.py:template_pages() */
  pages: TemplatePage[]
}

/** 模板的一屏（后端 templates.py 的 _scene_row 裁出来的形状）。 */
export interface TemplatePage {
  id: string
  label: string
  title: string
  lede: string
  glyph: string
  accent: string
  weight: number
  /** 1–4 */
  columns: number
  blocks: string[]
  limits: Record<string, unknown>
  /** 屏内每块跨几列（§2.2）；没声明 = 全单列 */
  spans?: Record<string, number>
  /** 逐模块配置（§2.3）；没声明 = 用它自带的单位与标题 */
  specs?: Record<string, PageSpec>
}

/**
 * 模板分屏上两个**可选**键（§2.2 占比 / §2.3 逐模块配置）。
 *
 * 形状校验故意留给 lib/plan.ts 的 normalizeSpans / normalizeSpecs —— 那边是编辑器
 * 真正用的那份裁形，与后端 clip_spans / clip_specs 逐条对齐；这里只负责「别把它
 * 丢掉」，丢掉的话模板声明的排版到不了编辑器，且不报错。
 */
function readPageExtras(row: Record<string, unknown>): { spans?: Record<string, number>; specs?: Record<string, PageSpec> } {
  const out: { spans?: Record<string, number>; specs?: Record<string, PageSpec> } = {}
  if (row.spans && typeof row.spans === 'object' && !Array.isArray(row.spans)) {
    out.spans = row.spans as Record<string, number>
  }
  if (row.specs && typeof row.specs === 'object' && !Array.isArray(row.specs)) {
    out.specs = row.specs as Record<string, PageSpec>
  }
  return out
}

/** 模板分屏（templates.py:_scene_row 的镜像）：字段逐个收口，认不出来的屏丢掉。 */
function readPages(value: unknown): TemplatePage[] {
  if (!Array.isArray(value)) return []
  const out: TemplatePage[] = []
  for (const raw of value) {
    if (!raw || typeof raw !== 'object') continue
    const row = raw as Record<string, unknown>
    const id = String(row.id ?? '').trim()
    if (!id) continue
    const limits = row.limits && typeof row.limits === 'object' ? (row.limits as Record<string, unknown>) : {}
    out.push({
      id,
      label: String(row.label ?? ''),
      title: String(row.title ?? ''),
      lede: String(row.lede ?? ''),
      glyph: String(row.glyph ?? ''),
      accent: String(row.accent ?? ''),
      weight: Number(row.weight) || 0,
      columns: Number(row.columns) || 1,
      blocks: readStrings(row.blocks),
      limits,
      ...readPageExtras(row)
    })
  }
  return out
}

/** 读一个模板的完整白名单。模板不存在 / manifest 坏了 → 404，这里抛 ApiError。 */
export async function fetchTemplateDetail(id: string): Promise<TemplateDetail> {
  const wanted = String(id || '').trim()
  if (!wanted) throw new ApiError('没有指定模板')
  let res: Response
  try {
    res = await fetch(API_BASE + '/templates/' + encodeURIComponent(wanted))
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  //: 后端 GET /api/templates/{id} 的返回体是 {"template": {...}}（app/api/reports.py:2164）。
  //: 少解这一层会让 pages / standard_items 全部读成空 —— 右半屏一屏都没有、标准模式 0 项。
  const row = (
    data.template && typeof data.template === 'object' ? data.template : data
  ) as Record<string, unknown>
  return {
    id: String(row.id ?? wanted),
    name: String(row.name ?? wanted),
    tagline: String(row.tagline ?? ''),
    version: String(row.version ?? ''),
    standard: String(row.standard ?? ''),
    scenes: Number(row.scenes) || 0,
    supports: Number(row.supports) || 0,
    accent: String(row.accent ?? ''),
    accent2: String(row.accent2 ?? ''),
    featured: readStrings(row.featured),
    accepts: readStrings(row.accepts),
    images: readImagePlan(row.images),
    standard_items: readStrings(row.standard_items),
    adapted: readStrings(row.adapted),
    unsupported: readStrings(row.unsupported),
    fallback: readStrings(row.fallback),
    future: String(row.future ?? 'ask'),
    pages: readPages(row.pages)
  }
}

/** 单文件 HTML 的导出结果：在 PlanExportResult 之上多给模板名与落盘路径。 */
export interface TemplateExportResult extends PlanExportResult {
  template: string
  /** 写进 data/exports/ 的文件名（已做非法字符清洗）。 */
  name: string
  htmlPath: string
  htmlDir: string
  htmlBytes: number
}

/** 按模板 imagePlan 出的一批图片（POST /export/{id}/images 的结果）。 */
export interface ImageExportResult {
  reportId: string
  template: string
  ratio: string
  width: number
  height: number
  count: number
  /** 逐张落盘结果（文件名 + 绝对路径 + 字节数）。 */
  images: { name: string; path: string; bytes: number }[]
  /** 写入目录（data/exports/）。 */
  dir: string
}

/**
 * 按模板声明的 imagePlan 出一批 PNG。
 *
 * 与出 HTML 的区别：HTML 是把模板页面拼成单文件；图片是模板**自己定义**的版面
 * （几张、什么比例、每张取哪些块），不是截图，所以这条路完全不启浏览器。
 * 后端同样会重写 reports/<id>.json，效果是「导出成品 + 顺带把正式报告定稿」。
 */
export async function exportImages(id: string, template = ''): Promise<ImageExportResult> {
  const url =
    API_BASE +
    '/export/' +
    encodeURIComponent(id) +
    '/images' +
    (template ? '?template=' + encodeURIComponent(template) : '')
  let res: Response
  try {
    res = await fetch(url, { method: 'POST' })
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  const rows = Array.isArray(data.images) ? data.images : []
  return {
    reportId: String(data.report_id ?? id),
    template: String(data.template ?? template),
    ratio: String(data.ratio ?? ''),
    width: Number(data.width) || 0,
    height: Number(data.height) || 0,
    count: Number(data.count) || rows.length,
    images: rows
      .filter((x): x is Record<string, unknown> => !!x && typeof x === 'object')
      .map((x) => ({
        name: String(x.name ?? ''),
        path: String(x.path ?? ''),
        bytes: Number(x.bytes) || 0
      })),
    dir: String(data.dir ?? '')
  }
}

/**
 * 按当前取舍渲染出一份**单文件 HTML**，由后端写到 data/exports/。
 *
 * 这条路由同时会重写 reports/<id>.json（与 exportPlan 同源同逻辑），所以调用它的
 * 效果是「导出成品 + 顺带把正式报告定稿」。模板名留空则用后端默认模板。
 */
export async function exportTemplateHtml(
  id: string,
  template = '',
  name = ''
): Promise<TemplateExportResult> {
  const query: string[] = []
  if (template) query.push('template=' + encodeURIComponent(template))
  if (name) query.push('name=' + encodeURIComponent(name))
  const url = API_BASE + '/export/' + encodeURIComponent(id) + '/html' + (query.length ? '?' + query.join('&') : '')
  let res: Response
  try {
    res = await fetch(url, { method: 'POST' })
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  return {
    reportId: String(data.report_id ?? id),
    path: String(data.path ?? ''),
    bytes: Number(data.bytes) || 0,
    topN: Number(data.topN) || 0,
    boards: Number(data.boards) || 0,
    template: String(data.template ?? template),
    name: String(data.name ?? ''),
    htmlPath: String(data.htmlPath ?? ''),
    htmlDir: String(data.htmlDir ?? ''),
    htmlBytes: Number(data.htmlBytes) || 0
  }
}

/**
 * 按**当前界面上的**取舍渲染一份 HTML，只为预览（POST /preview/{id}/html）。
 *
 * 与 exportTemplateHtml 的区别（这三条是预览存在的理由）：
 * - 不落盘：不写 data/exports/，也不改写 reports/<id>.json。看一眼不等于定稿。
 * - plan 从请求体走：用户改完还没保存时，预览必须反映屏幕上那一份，
 *   哪怕取舍还没保存到后端。plan 传 null 表示「不做任何取舍」。
 * - 返回 HTML 本体，不是文件路径 —— 直接塞 iframe 的 srcdoc。
 *
 * 渲染实测 ~10ms，但仍然建议调用方防抖：每敲一下就打一次后端没有意义。
 */
export async function previewHtml(
  id: string,
  plan: Plan | null | undefined,
  template = '',
  signal?: AbortSignal
): Promise<string> {
  const body: Record<string, unknown> = {}
  //: 只有调用方**明确**传了 plan 才带上这个键 —— 缺键 = 「读盘上那份」，
  //: null = 「不要取舍」。两者在后端是不同分支（app/api/reports.py 的预览路由）。
  if (plan !== undefined) body.plan = plan
  if (template) body.template = template
  let res: Response
  try {
    res = await fetch(API_BASE + '/preview/' + encodeURIComponent(id) + '/html', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal
    })
  } catch (err) {
    //: AbortError 要原样抛出去，让调用方能区分「用户又改了一次」与「真的连不上」
    if (err instanceof DOMException && err.name === 'AbortError') throw err
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  return res.text()
}

/** 候选包里的头像地址。name 是候选包 avatars 里的文件名（形如 a0001.webp）。 */
export function avatarUrl(id: string, name: string): string {
  return API_BASE + '/avatar/' + encodeURIComponent(id) + '/' + encodeURIComponent(name)
}


/* ------------------------------------------------- 参数注册表（§1.6 参数全开放） */
// 注册表由后端 app/core/params.py 出：126 个参数、每组一行说明、每个参数自带重跑层。
// 前端不做任何「哪些参数要重跑」的判断，只按 layer 显示代价。

/** 上传前的参数面板：只要注册表 + 我的默认（不需要 report_id）。 */
export async function fetchParamSchema(): Promise<ParamsPayload> {
  const res = await fetch(API_BASE + '/params')
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  return normalizeParams(await res.json())
}

/** 这份报告的参数：注册表 + 它自己当前用的那一组 + 我的默认。 */
export async function fetchParams(id: string): Promise<ParamsPayload> {
  let res: Response
  try {
    res = await fetch(API_BASE + '/params/' + encodeURIComponent(id))
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  return normalizeParams(await res.json())
}

function normalizeParams(raw: unknown): ParamsPayload {
  const data = (raw ?? {}) as Record<string, unknown>
  const groups = Array.isArray(data.groups) ? (data.groups as ParamsPayload['groups']) : []
  return {
    groups,
    values: asRecord(data.values),
    defaults: asRecord(data.defaults),
    saved: asRecord(data.saved),
    levels: asRecord(data.levels) as Record<string, number>,
    layers: Array.isArray(data.layers) ? (data.layers as ParamsPayload['layers']) : [],
    total: Number(data.total) || 0
  }
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' ? (value as Record<string, unknown>) : {}
}

/** 把一组参数存成「我的默认」；clear = true 清空。 */
export async function saveParamDefaults(
  values: Record<string, unknown> | null
): Promise<Record<string, unknown>> {
  let res: Response
  try {
    res = await fetch(API_BASE + '/params/defaults', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(values === null ? { clear: true } : { values })
    })
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  return asRecord(data.values)
}

/**
 * 带新参数重新分析这份报告。只传改动过的项，服务端自己 diff 出脏集合。
 * 返回 stage='unchanged' 表示一个参数都没变、没有重跑。
 */
export async function reanalyze(id: string, values: Record<string, unknown>): Promise<ReanalyzeResult> {
  let res: Response
  try {
    res = await fetch(API_BASE + '/reanalyze/' + encodeURIComponent(id), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ values })
    })
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  return {
    reportId: String(data.report_id ?? id),
    stage: String(data.stage ?? ''),
    message: data.message === undefined ? undefined : String(data.message),
    changed: Array.isArray(data.changed) ? (data.changed as string[]) : [],
    layers: Array.isArray(data.layers) ? (data.layers as string[]) : [],
    estimate: Number(data.estimate) || 0,
    values: asRecord(data.values)
  }
}

/**
 * 请后端退出（桌面壳会跟着收工）。
 *
 * 普通标签页模式下没有「窗口进程」可等，这是唯一能秒退的路径：服务端只置一个
 * 进程内的 Event，uvicorn 收到 should_exit 后 orderly 收尾（正在跑的分析会先
 * 落盘或取消，SQLite 正常关闭）。
 *
 * 返回后**页面还在**（浏览器标签不会自己关），所以调用方要自己把界面切成
 * 「已退出」状态，并提示用户关掉这个标签页。
 */
export async function shutdownApp(): Promise<void> {
  let res: Response
  try {
    res = await fetch(API_BASE + '/shutdown', { method: 'POST' })
  } catch {
    throw new ApiError('连不上后端服务，可能已经退出了')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
}


/* ------------------------------------------------------- 个人页（Phase I） */
// 切片在 app/render/persons.py：它把已经算好的榜单与分析项按人筛一遍，
// **不重算**。所以个人卡里的行与报告里的行同形，前端能复用同一套渲染。

/**
 * 这份报告有哪些人的个人卡。
 *
 * 只回「地址 + 名字 + 条数」：222 人的完整切片是 651 KB，而名单只需要可点的入口。
 */
export async function fetchPersons(id: string): Promise<PersonList> {
  let res: Response
  try {
    res = await fetch(API_BASE + '/persons/' + encodeURIComponent(id))
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  let data: unknown
  try {
    data = await res.json()
  } catch {
    //: 静态托管会把 404 兜成 index.html，JSON.parse 在这里就炸 —— 报同一句话。
    throw new ApiError('个人页切片读不出来（可能已删除，或者分析还没跑完）')
  }
  const raw = (data ?? {}) as Record<string, unknown>
  const rows = Array.isArray(raw.persons) ? raw.persons : []
  return {
    report_id: String(raw.report_id ?? id),
    addressing: String(raw.addressing ?? ''),
    count: Number(raw.count) || 0,
    group: asRecord(raw.group) as PersonList['group'],
    persons: rows
      .filter((x): x is Record<string, unknown> => !!x && typeof x === 'object')
      .map((x) => ({
        address: String(x.address ?? ''),
        name: String(x.name ?? x.uin ?? '未知'),
        uin: String(x.uin ?? ''),
        count: Number(x.count) || 0
      }))
      .filter((x) => x.address)
  }
}

/** 全群发言名次：每个人必有，是这张卡的最低保障。 */
function readVolume(value: unknown): PersonDetail['person']['volume'] {
  const raw = (value && typeof value === 'object' ? value : {}) as Record<string, unknown>
  return {
    rank: Number(raw.rank) || 0,
    of: Number(raw.of) || 0,
    value: Number(raw.value) || 0,
    display: String(raw.display ?? '')
  }
}

/**
 * 一个人的个人卡。
 *
 * @@address@@ 三档都认（明文 QQ 号 / 假名 / 摘要）：后端 find_person 会挨个比，
 * 所以用户直接把 QQ 号填进地址栏也能查到 —— 不必先知道这份报告用哪种寻址。
 */
export async function fetchPerson(id: string, address: string): Promise<PersonDetail> {
  let res: Response
  try {
    res = await fetch(
      API_BASE + '/persons/' + encodeURIComponent(id) + '/' + encodeURIComponent(address)
    )
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  let data: unknown
  try {
    data = await res.json()
  } catch {
    throw new ApiError('这张个人卡读不出来')
  }
  const raw = (data ?? {}) as Record<string, unknown>
  const card = (raw.person ?? {}) as Record<string, unknown>
  return {
    report_id: String(raw.report_id ?? id),
    addressing: String(raw.addressing ?? ''),
    group: asRecord(raw.group) as PersonDetail['group'],
    person: {
      key: String(card.key ?? ''),
      uin: String(card.uin ?? ''),
      name: String(card.name ?? card.uin ?? '未知'),
      aliases: Array.isArray(card.aliases) ? card.aliases.map(String) : [],
      messageCount: Number(card.messageCount) || 0,
      share: String(card.share ?? ''),
      volume: readVolume(card.volume),
      bests: Array.isArray(card.bests) ? (card.bests as PersonDetail['person']['bests']) : [],
      items: Array.isArray(card.items) ? (card.items as PersonDetail['person']['items']) : [],
      records: Array.isArray(card.records) ? (card.records as PersonDetail['person']['records']) : []
    }
  }
}

/** 寻址档。uin=明文 QQ 号，key=假名，hmac=服务端密钥算的摘要。 */
export interface AddressingState {
  addressing: 'uin' | 'key' | 'hmac'
  modes: string[]
  has_key: boolean
}

function readAddressing(data: unknown): AddressingState {
  const raw = (data ?? {}) as Record<string, unknown>
  const mode = String(raw.addressing ?? '')
  const modes = Array.isArray(raw.modes) ? raw.modes.map(String) : []
  return {
    addressing: (mode === 'key' || mode === 'hmac' ? mode : 'uin') as AddressingState['addressing'],
    modes,
    has_key: Boolean(raw.has_key)
  }
}

/**
 * 读个人页寻址档。
 *
 * 这一档存在**服务端**（本机 SQLite），不是浏览器偏好：hmac 档的密钥要跟着
 * 报告一起用，换个浏览器也得是同一套地址。
 */
export async function fetchAddressing(): Promise<AddressingState> {
  let res: Response
  try {
    res = await fetch(API_BASE + '/persons/addressing')
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  try {
    return readAddressing(await res.json())
  } catch {
    throw new ApiError('寻址档读不出来')
  }
}

/** 改寻址档。hmac 档第一次开启时服务端自己生成密钥并留着复用。 */
export async function saveAddressing(mode: string): Promise<AddressingState> {
  let res: Response
  try {
    res = await fetch(API_BASE + '/persons/addressing', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ addressing: mode })
    })
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  try {
    return readAddressing(await res.json())
  } catch {
    throw new ApiError('寻址档改不动')
  }
}

/**
 * 用 QQ 号查个人卡。
 *
 * 为什么不直接拼 /persons/<id>/<号码>：hmac 档下地址是服务端算的摘要，密钥
 * 不在浏览器里。所以前端只提交「用户敲的号码」，换算交给后端 —— 这样同一套
 * 界面在三种寻址档下都能用。
 */
export async function lookupPerson(id: string, uin: string): Promise<PersonDetail> {
  let res: Response
  try {
    res = await fetch(API_BASE + '/persons/' + encodeURIComponent(id) + '/lookup', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ uin })
    })
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  let data: unknown
  try {
    data = await res.json()
  } catch {
    throw new ApiError('这张个人卡读不出来')
  }
  const raw = (data ?? {}) as Record<string, unknown>
  const card = (raw.person ?? {}) as Record<string, unknown>
  return {
    report_id: String(raw.report_id ?? id),
    addressing: String(raw.addressing ?? ''),
    group: asRecord(raw.group) as PersonDetail['group'],
    person: {
      key: String(card.key ?? ''),
      uin: String(card.uin ?? ''),
      name: String(card.name ?? card.uin ?? '未知'),
      aliases: Array.isArray(card.aliases) ? card.aliases.map(String) : [],
      messageCount: Number(card.messageCount) || 0,
      share: String(card.share ?? ''),
      volume: readVolume(card.volume),
      bests: Array.isArray(card.bests) ? (card.bests as PersonDetail['person']['bests']) : [],
      items: Array.isArray(card.items) ? (card.items as PersonDetail['person']['items']) : [],
      records: Array.isArray(card.records) ? (card.records as PersonDetail['person']['records']) : []
    },
    //: lookup 时地址是服务端算的（hmac 档尤其），带上它前端才能跳转
    address: String(raw.address ?? '') || undefined
  }
}
