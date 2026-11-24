// export: HTTP resource functions and their response readers.
import { API_BASE, ApiError, readError, requestJSON } from './http'
import type { AnalysisExport, Privacy } from '../types/analysis'
import type { Plan } from '../types'

export function exportAnalysisReport(id: string, options: { template?: string; plan?: Plan; name?: string; privacy?: Privacy } = {}): Promise<AnalysisExport> {
  return requestJSON('/analysis/' + encodeURIComponent(id) + '/exports', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(options)
  })
}

export function fetchAnalysisExports(id: string): Promise<{ analysisId: string; exports: AnalysisExport[] }> {
  return requestJSON('/analysis/' + encodeURIComponent(id) + '/exports')
}

export function fetchExportPrivacy(id: string): Promise<Privacy> {
  return requestJSON(`/analysis/${encodeURIComponent(id)}/export-privacy`)
}

export function saveExportPrivacy(id: string, privacy: Privacy): Promise<Privacy> {
  return requestJSON(`/analysis/${encodeURIComponent(id)}/export-privacy`, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(privacy),
  })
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
