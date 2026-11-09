// export: HTTP resource functions and their response readers.
import { API_BASE, ApiError, readError, requestJSON } from './http'
import type { AnalysisExport, Privacy } from '../types/analysis'
import type { Plan } from '../types/plan'

export function exportAnalysisHTML(id: string, options: { template?: string; plan?: Plan; name?: string; privacy?: Privacy } = {}): Promise<AnalysisExport> {
  return requestJSON('/analysis/' + encodeURIComponent(id) + '/exports', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(options)
  })
}

export function fetchAnalysisExports(id: string): Promise<{ analysisId: string; exports: AnalysisExport[] }> {
  return requestJSON('/analysis/' + encodeURIComponent(id) + '/exports')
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
