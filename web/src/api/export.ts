import type { Diagnostic } from '../lib/diagnostics'
// export: HTTP resource functions and their response readers.
import { API_BASE, ApiError, readError, requestJSON, fetchLocal } from './http'
import type { AnalysisExport, Privacy, SiteBudget } from '../types/analysis'
import type { Plan } from '../types'

export interface ExportJob {
  diagnostic?: Diagnostic | null
  id: string
  analysisId: string
  name: string
  createdAt: string
  status: 'queued' | 'running' | 'done' | 'failed' | 'cancelled'
  stage: 'queued' | 'prepare' | 'assets' | 'render' | 'package' | 'compress' | 'optimize' | 'saving'
  progress: number
  etaSeconds: number | null
  queuePosition: number | null
  error: string | null
  budget?: SiteBudget | null
  result?: Pick<AnalysisExport, 'name' | 'path' | 'bytes' | 'privacy'> | null
  cancelRequested: boolean
  canCancel: boolean
}

export function queueAnalysisExport(id: string, options: { template?: string; plan?: Plan; name?: string; privacy?: Privacy; compressImages?: boolean } = {}): Promise<ExportJob> {
  return requestJSON('/analysis/' + encodeURIComponent(id) + '/exports/jobs', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(options)
  })
}

export const fetchExportJobs = (analysisId?: string) => requestJSON<{ jobs: ExportJob[] }>(
  '/export/jobs' + (analysisId ? `?analysisId=${encodeURIComponent(analysisId)}` : ''), { cache: 'no-store' },
)

export const cancelExportJob = (id: string) => requestJSON<ExportJob>(`/export/jobs/${encodeURIComponent(id)}/cancel`, { method: 'POST' })

export const fetchExportHistory = () => requestJSON<{ exports: AnalysisExport[] }>('/export/history', { cache: 'no-store' })

export function fetchExportPrivacy(id: string): Promise<Privacy> {
  return requestJSON(`/analysis/${encodeURIComponent(id)}/export-privacy`)
}

export function saveExportPrivacy(id: string, privacy: Privacy): Promise<Privacy> {
  return requestJSON(`/analysis/${encodeURIComponent(id)}/export-privacy`, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(privacy),
  })
}

export async function readExport(id: string, signal: AbortSignal) {
  const response = await fetchLocal(API_BASE + '/export/' + encodeURIComponent(id) + '/preview', { method: 'POST', signal })
  if (!response.ok) throw new ApiError(await readError(response), response.status)
  return response.text()
}

/** 在系统文件管理器里选中一个导出文件（路径必须是 exports/ 之内的）。 */
export async function revealExport(path: string): Promise<void> {
  let res: Response
  try {
    res = await fetchLocal(API_BASE + '/export/reveal', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path })
    })
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
}
