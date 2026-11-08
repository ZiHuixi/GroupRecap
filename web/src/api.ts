// 后端契约层。
// 说明：report.json 是唯一的数据契约；其余接口都是「拿报告 / 出 HTML / 跑分析 / 导出」。
// 所有地址都以 /api 开头，开发期由 vite proxy 转到 http://127.0.0.1:8765。

import type {
  BlockCatalog,
  LayoutInstance, LayoutResult, LayoutScene, MotionSpec, ParamsPayload, PersonCell, PersonDetail,
  PersonList, PersonRow, PersonShape, PersonSpec, Plan,
  PlanOps, PrimCapability, ReanalyzeResult, Report,
  ThemeCatalog, ThemeGroup, ThemeModule, ThemeOption, ThemeSlotModule, TopWord, WordPair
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
  prompt?: string
  apiKey?: string
}): Promise<string> {
  const res = await fetch(API_BASE + '/ai/copy', {
    method: 'POST',
    headers: withKey({ 'Content-Type': 'application/json' }, payload.apiKey),
    body: JSON.stringify({ report_id: payload.report_id, prompt: payload.prompt })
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
      trial: x.trial === true,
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
      trial: x.trial === true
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
 * 读已存的版式方案。没改过时返回 null（不是 404）。
 *
 * plan 只有两种「真的改过」的形态：default 模式带非空 overrides、custom 模式
 * 带非空 items。后端在文件不存在时返回的规范形状是
 * {version:3, theme:"", mode:"default", overrides:{}} —— 那不是「改动」，
 * 读回来会让编辑以为用户改过，所以这里按内容判定。
 */
export async function fetchPlan(id: string): Promise<Plan | null> {
  const res = await fetch(API_BASE + '/plan/' + encodeURIComponent(id))
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  const plan = data.plan
  if (!plan || typeof plan !== 'object') return null
  const raw = plan as Record<string, unknown>
  const overrides = raw.overrides && typeof raw.overrides === 'object' ? raw.overrides : {}
  const touched =
    Object.keys(overrides).length > 0 ||
    (Array.isArray(raw.items) && raw.items.length > 0)
  if (!touched) return null
  return plan as Plan
}

/** 存版式方案。传 null 等于清空（回到主题的默认版式）。返回后端归一化后的 plan。 */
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
  if (!saved || typeof saved !== 'object') return { version: 3 }
  return saved
}

export interface PlanExportResult {
  reportId: string
  path: string
  bytes: number
  topN: number
  /** 报告里一共有多少个分析项（不是「画出来几个」—— 画几个由主题决定） */
  items: number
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
    items: Number(data.items) || 0
  }
}

/* ------------------------------------------------------- 主题（单文件 HTML 报告） */
// 一个主题就是 templates/<id>/ 下的四件文件（manifest.json / index.html / style.css /
// app.js），由后端拼成单文件 HTML（app/render/templates.py）：样式、共享层、数据、
// 解析好的版式全部内联，可以拷走后 file:// 直开。
//
// 「主题说了算」的落点是 app/render/layout.py：它把 manifest 的默认版式与用户的 plan
// 合成一棵扁平的屏树，主题只认这棵树，不自己理解嵌套组。

/** 一个可用的主题（GET /api/templates 的 templates 数组里的一项）。 */
export interface TemplateInfo {
  id: string
  name: string
  tagline?: string
  version?: string
  /** 模板包格式版本，只可能是 1 */
  standard?: string
  /** 默认版式一共几屏（只看结构，不看数据） */
  scenes?: number
  /** 声明了几个内容模块 */
  modules?: number
  /** 声明了几个整页槽位模块 */
  slotModules?: number
  /** 声明了几个模块组 */
  groups?: number
  accent?: string
  accent2?: string
}

export interface TemplateListResult {
  templates: TemplateInfo[]
  /** 后端建议的默认主题 id；一个主题都没有时是空串。 */
  fallback: string
}

/** 读一串字符串：非数组给空、空串丢掉、去重。 */
function readStrings(raw: unknown): string[] {
  if (!Array.isArray(raw)) return []
  const out: string[] = []
  for (const item of raw) {
    const text = String(item ?? '').trim()
    if (text && !out.includes(text)) out.push(text)
  }
  return out
}

function readFacade(x: Record<string, unknown>): TemplateInfo {
  return {
    id: String(x.id ?? ''),
    name: String(x.name ?? x.id ?? '未命名主题'),
    tagline: String(x.tagline ?? ''),
    version: String(x.version ?? ''),
    standard: String(x.standard ?? ''),
    scenes: Number(x.scenes) || 0,
    modules: Number(x.modules) || 0,
    slotModules: Number(x.slotModules) || 0,
    groups: Number(x.groups) || 0,
    accent: String(x.accent ?? ''),
    accent2: String(x.accent2 ?? '')
  }
}

/** 列出可用主题。读不出 manifest 的主题后端已经跳过了，这里不会再撞上白屏目录。 */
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
    .map(readFacade)
    .filter((t) => t.id)
  const fallback = String(data.default ?? '') || (templates[0]?.id ?? '')
  return { templates, fallback }
}

/** 主题的素材库（GET /api/templates/{id}）：编辑器左栏「能拖什么」的唯一来源。 */
export interface TemplateDetail extends TemplateInfo {
  catalog: ThemeCatalog
}

function readOptions(raw: unknown): Record<string, ThemeOption> {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return {}
  const out: Record<string, ThemeOption> = {}
  for (const [key, value] of Object.entries(raw as Record<string, unknown>)) {
    if (!value || typeof value !== 'object') continue
    const row = value as Record<string, unknown>
    const type = String(row.type ?? '')
    if (!['text', 'longtext', 'number', 'range', 'bool', 'select', 'color'].includes(type)) continue
    const option: ThemeOption = {
      type: type as ThemeOption['type'],
      label: String(row.label ?? key)
    }
    if ('default' in row) option.default = row.default
    if (row.hint) option.hint = String(row.hint)
    if (typeof row.min === 'number') option.min = row.min
    if (typeof row.max === 'number') option.max = row.max
    if (typeof row.step === 'number') option.step = row.step
    if (Array.isArray(row.choices)) {
      option.choices = row.choices
        .filter((c): c is Record<string, unknown> => !!c && typeof c === 'object')
        .map((c) => ({ value: String(c.value ?? ''), label: String(c.label ?? c.value ?? '') }))
        .filter((c) => c.value)
    }
    out[key] = option
  }
  return out
}

function readCatalog(raw: unknown): ThemeCatalog {
  const empty: ThemeCatalog = {
    modules: [], slotModules: [], groups: [], motions: [], defaultMotion: '', defaultPlan: [], page: { width: 390, height: 844 },
  }
  if (!raw || typeof raw !== 'object') return empty
  const row = raw as Record<string, unknown>
  const modules: ThemeModule[] = []
  if (Array.isArray(row.modules)) {
    for (const item of row.modules) {
      if (!item || typeof item !== 'object') continue
      const m = item as Record<string, unknown>
      const id = String(m.id ?? '').trim()
      const tier = String(m.tier ?? '')
      if (!id || !['full', 'half', 'third'].includes(tier)) continue
      modules.push({
        id,
        kind: m.kind === 'template' ? 'template' : 'compatible',
        tier: tier as ThemeModule['tier'],
        label: String(m.label ?? ''),
        renderer: String(m.renderer ?? ''),
        inputs: m.inputs && typeof m.inputs === 'object' ? Object.fromEntries(
          Object.entries(m.inputs as Record<string, unknown>).map(([key, value]) => [key, String(value)])
        ) : {},
        accepts: readStrings(m.accepts),
        options: readOptions(m.options),
        data: (m.data && typeof m.data === 'object' ? m.data : undefined) as ThemeModule['data']
      })
    }
  }
  const slotModules: ThemeSlotModule[] = []
  if (Array.isArray(row.slotModules)) {
    for (const item of row.slotModules) {
      if (!item || typeof item !== 'object') continue
      const b = item as Record<string, unknown>
      const id = String(b.id ?? '').trim()
      const tier = String(b.tier ?? '')
      if (!id || !['half', 'third'].includes(tier)) continue
      slotModules.push({ id, tier: tier as ThemeSlotModule['tier'], label: String(b.label ?? ''), renderer: String(b.renderer ?? ''), slots: readStrings(b.slots) })
    }
  }
  const groups: ThemeGroup[] = []
  if (Array.isArray(row.groups)) {
    for (const item of row.groups) {
      if (!item || typeof item !== 'object') continue
      const g = item as Record<string, unknown>
      const id = String(g.id ?? '').trim()
      if (!id) continue
      groups.push({
        id,
        name: String(g.name ?? id),
        motion: readMotion(g.motion),
        items: Array.isArray(g.items) ? g.items as Record<string, unknown>[] : []
      })
    }
  }
  return {
    modules,
    slotModules,
    groups,
    motions: readStrings(row.motions),
    defaultMotion: String(row.defaultMotion ?? ''),
    defaultPlan: Array.isArray(row.defaultPlan) ? row.defaultPlan as Record<string, unknown>[] : [],
    page: row.page && typeof row.page === 'object'
      ? { width: Number((row.page as Record<string, unknown>).width) || 390, height: Number((row.page as Record<string, unknown>).height) || 844 }
      : { width: 390, height: 844 }
  }
}

/** 读一个主题的素材库。主题不存在 / manifest 坏了 → 404，这里抛 ApiError。 */
export async function fetchTemplateDetail(id: string): Promise<TemplateDetail> {
  const wanted = String(id || '').trim()
  if (!wanted) throw new ApiError('没有指定主题')
  let res: Response
  try {
    res = await fetch(API_BASE + '/templates/' + encodeURIComponent(wanted))
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  //: 后端返回体是 {"template": {...}}（app/api/reports.py 的 template_detail）。
  const row = (
    data.template && typeof data.template === 'object' ? data.template : data
  ) as Record<string, unknown>
  return { ...readFacade(row), catalog: readCatalog(row.catalog) }
}

/** 单文件 HTML 的导出结果：在 PlanExportResult 之上多给主题名与落盘路径。 */
export interface TemplateExportResult extends PlanExportResult {
  template: string
  /** 写进 data/exports/ 的文件名（已做非法字符清洗）。 */
  name: string
  htmlPath: string
  htmlDir: string
  htmlBytes: number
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
    items: Number(data.items) || 0,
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

/**
 * 取报告解出来的屏树（POST /api/layout/{id}）。
 *
 * 与 previewHtml 同一套 plan 语义：缺键 = 用盘上那份，null = 不套任何改动。
 * 与它的区别是**返回结构而不是 HTML** —— 左栏屏卡、齿轮面板、拖拽落点判定都靠它，
 * 前端因此不需要再解析一遍主题清单（解析只有 app/render/layout.py 一份）。
 *
 * 每次拖拽都会调，所以后端刻意不内联头像（avatars=False）：那是两百多次读文件。
 */
export async function fetchLayout(
  id: string,
  plan: Plan | null | undefined,
  template = '',
  signal?: AbortSignal
): Promise<LayoutResult> {
  const body: Record<string, unknown> = {}
  if (plan !== undefined) body.plan = plan
  if (template) body.template = template
  let res: Response
  try {
    res = await fetch(API_BASE + '/layout/' + encodeURIComponent(id), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal
    })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') throw err
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  return readLayout(await res.json())
}

function asList(raw: unknown): any[] {
  return Array.isArray(raw) ? raw : []
}

function asMap(raw: unknown): Record<string, any> {
  return raw && typeof raw === 'object' && !Array.isArray(raw) ? (raw as Record<string, any>) : {}
}

/** 把后端返回的屏树过一遍，认不出的字段给安全默认值 —— 后端换版时前端不该白屏。 */
function readLayout(raw: any): LayoutResult {
  const o = asMap(raw)
  return {
    report_id: String(o.report_id ?? ''),
    theme: String(o.theme ?? ''),
    mode: o.mode === 'custom' ? 'custom' : 'default',
    standard: Number(o.standard) || 1,
    motion: readMotion(o.motion),
    //: 后端给 deck / flat 两个读数；认不出来按 deck 走（成品那条路更保守：
    //: 主题接管滚动是它自己的事，编辑器那条接口会明确给 flat）。
    viewport: o.viewport === 'flat' ? 'flat' : 'deck',
    scenes: asList(o.scenes).map(readScene),
    issues: asList(o.issues).map((x: any) => {
      const it = asMap(x)
      return {
        where: String(it.where ?? ''),
        code: String(it.code ?? ''),
        message: String(it.message ?? '')
      }
    }),
    capabilities: readCapabilities(o.capabilities),
    plan: o.plan && typeof o.plan === 'object' ? (o.plan as Plan) : null
  }
}

function readScene(raw: any): LayoutScene {
  const s = asMap(raw)
  const bg = asMap(s.background)
  const boundary = String(s.groupBoundary ?? '')
  const spec = readMotion(s.motion)
  return {
    id: String(s.id ?? ''),
    no: String(s.no ?? ''),
    index: Number(s.index) || 0,
    tier: s.tier === 'full' || s.tier === 'third' ? s.tier : 'half',
    motion: {
      name: spec.name,
      css: String(asMap(s.motion).css ?? ''),
      params: spec.params ?? {}
    },
    group: String(s.group ?? ''),
    groupBoundary: boundary === 'start' || boundary === 'inside' || boundary === 'end' ? boundary : 'cut',
    background: s.background && typeof s.background === 'object'
      ? {
          module: String(bg.module ?? ''),
          tier: bg.tier === 'third' ? 'third' : 'half',
          options: asMap(bg.options)
        }
      : null,
    modules: asList(s.modules).map(readInstance)
  }
}

/** 动效规格：字符串简写等价于 `{ name }`，认不出就退成空名（后端会按 fallback 处理）。 */
function readMotion(raw: unknown): MotionSpec {
  if (typeof raw === 'string') return { name: raw.trim(), sequence: [], params: {} }
  const m = asMap(raw)
  return {
    name: String(m.name ?? ''),
    sequence: readStrings(m.sequence),
    params: asMap(m.params)
  }
}

function readInstance(raw: any): LayoutInstance {
  const m = asMap(raw)
  const ol = asMap(m.outline)
  return {
    module: String(m.module ?? ''),
    tier: m.tier === 'full' || m.tier === 'third' ? m.tier : 'half',
    source: String(m.source ?? ''),
    prim: String(m.prim ?? ''),
    ops: asMap(m.ops) as PlanOps,
    options: asMap(m.options),
    outline: {
      slot: String(ol.slot ?? ''),
      count: Number(ol.count) || 0,
      rows: asList(ol.rows).map((r: any) => {
        const row = asMap(r)
        return { key: String(row.key ?? ''), label: String(row.label ?? '') }
      })
    }
  }
}

function readCapabilities(raw: unknown): Record<string, PrimCapability> {
  const out: Record<string, PrimCapability> = {}
  const all = asMap(raw)
  for (const key of Object.keys(all)) {
    const c = asMap(all[key])
    const lim = asMap(c.limit)
    out[key] = {
      ops: readStrings(c.ops),
      slot: typeof c.slot === 'string' ? c.slot : null,
      rename: readStrings(c.rename),
      limit: c.limit && typeof c.limit === 'object'
        ? { min: Number(lim.min) || 0, max: Number(lim.max) || 0 }
        : null
    }
  }
  return out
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


/* ------------------------------------------------------- 个人页（v4 列式切片） */
// 切片在 app/render/persons.py：items 是 165 项列定义，cells 是每列的值。
// 单卡接口把这个人那一格切出来，并把名次（rank / of / avg）现算好 —— 前端不必再排一遍。

function numOrNull(value: unknown): number | null {
  if (value === null || value === undefined) return null
  const n = Number(value)
  return Number.isFinite(n) ? n : null
}

function numArray(value: unknown, length: number): number[] {
  const list = Array.isArray(value) ? value : []
  const out: number[] = []
  for (let i = 0; i < length; i += 1) {
    const n = Number(list[i])
    out.push(Number.isFinite(n) && n > 0 ? n : 0)
  }
  return out
}

function readPersonSpecs(value: unknown): PersonSpec[] {
  const rows = Array.isArray(value) ? value : []
  return rows
    .filter((x): x is Record<string, unknown> => !!x && typeof x === 'object')
    .map((x) => ({
      id: String(x.id ?? ''),
      name: String(x.name ?? ''),
      unit: String(x.unit ?? ''),
      prim: String(x.prim ?? ''),
      scope: String(x.scope ?? ''),
      domain: String(x.domain ?? ''),
      domain_name: String(x.domain_name ?? x.domain ?? ''),
      tier: String(x.tier ?? ''),
      sort: String(x.sort ?? 'desc'),
      minN: Number(x.minN) || 0,
      desc: String(x.desc ?? ''),
      design_unit: String(x.design_unit ?? ''),
      note: String(x.note ?? '')
    }))
    .filter((x) => x.id)
}

function readPersonCells(value: unknown): PersonCell[] {
  const rows = Array.isArray(value) ? value : []
  return rows
    .filter((x): x is Record<string, unknown> => !!x && typeof x === 'object')
    .map((x) => {
      const cell: PersonCell = { id: String(x.id ?? ''), v: numOrNull(x.v) }
      if (x.rank !== null && x.rank !== undefined) cell.rank = Number(x.rank) || 0
      if (x.of !== null && x.of !== undefined) cell.of = Number(x.of) || 0
      if (x.avg !== null && x.avg !== undefined) cell.avg = Number(x.avg)
      if (x.n !== null && x.n !== undefined) cell.n = numOrNull(x.n)
      if (x.d !== null && x.d !== undefined) cell.d = String(x.d)
      if (x.x && typeof x.x === 'object') cell.x = x.x as Record<string, unknown>
      return cell
    })
    .filter((x) => x.id)
}

function readPersonShape(value: unknown): PersonShape | null {
  const raw = (value && typeof value === 'object' ? value : null) as Record<string, unknown> | null
  if (!raw) return null
  const hour = numArray(raw.hour, 24)
  const week = numArray(raw.week, 7)
  if (!hour.some(Boolean) && !week.some(Boolean)) return null
  return { hour, week }
}

function readPersonRow(value: unknown): PersonRow {
  const raw = (value && typeof value === 'object' ? value : {}) as Record<string, unknown>
  const volume = (raw.volume_rank && typeof raw.volume_rank === 'object' ? raw.volume_rank : null) as
    | Record<string, unknown>
    | null
  return {
    address: String(raw.address ?? ''),
    key: String(raw.key ?? ''),
    uin: String(raw.uin ?? ''),
    name: String(raw.name ?? raw.uin ?? '未知'),
    aliases: Array.isArray(raw.aliases) ? raw.aliases.map(String) : [],
    messages: Number(raw.messages) || 0,
    share: Number(raw.share) || 0,
    volume_rank: volume
      ? {
          rank: Number(volume.rank) || 0,
          of: Number(volume.of) || 0,
          value: Number(volume.value) || 0,
          display: String(volume.display ?? '')
        }
      : null
  }
}

/**
 * 这份报告有哪些人。
 *
 * 只回「pid + 地址 + 名字 + 条数」：2000 人的完整切片太大，而名单只需要可点的入口。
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
        pid: Number(x.pid) || 0,
        address: String(x.address ?? ''),
        name: String(x.name ?? x.uin ?? '未知'),
        uin: String(x.uin ?? ''),
        count: Number(x.count) || 0
      }))
      .filter((x) => x.address)
  }
}

function readPersonDetail(data: unknown, id: string): PersonDetail {
  const raw = (data ?? {}) as Record<string, unknown>
  const groupItems = (raw.group_items && typeof raw.group_items === 'object' ? raw.group_items : {}) as
    Record<string, Record<string, unknown>>
  const detail: PersonDetail = {
    report_id: String(raw.report_id ?? id),
    addressing: String(raw.addressing ?? ''),
    group: asRecord(raw.group) as PersonDetail['group'],
    person: readPersonRow(raw.person),
    items: readPersonSpecs(raw.items),
    cells: readPersonCells(raw.cells),
    group_items: groupItems,
    shape: readPersonShape(raw.shape)
  }
  const address = String(raw.address ?? '')
  if (address) detail.address = address
  return detail
}

/**
 * 一个人的完整台账。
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
  return readPersonDetail(data, id)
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
  return readPersonDetail(data, id)
}
