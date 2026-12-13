// analysis: HTTP resource functions and their response readers.
import type { BlockCatalog, BlockSpec } from '../types'
import { API_BASE, ApiError, readError, requestJSON, fetchLocal } from './http'
import type { StorageRow } from './settings'
import { streamProgress } from './progress'
import type { ProgressEvent } from './progress'
import type { AnalysisSource } from '../lib/report-workflow'
import type { Analysis, AnalysisCatalog, AnalysisSummary, AnalysisTask, Member, MemberFilterResponse } from '../types/analysis'

export function cancelAnalysis(id: string): Promise<AnalysisTask> {
  return requestJSON('/analysis/' + encodeURIComponent(id) + '/cancel', { method: 'POST' })
}

export function streamAnalysisProgress(id: string, onEvent: (event: ProgressEvent) => void, onError: (error: Error) => void): () => void {
  return streamProgress(id, onEvent, onError)
}

export async function fetchReportCompatibility(id: string) {
  return requestJSON<import('../types/analysis').ReportCompatibility>(`/analysis/${encodeURIComponent(id)}/compatibility`)
}

export async function recoverReport(id: string) {
  return requestJSON<{ analysisId: string; stage: string }>(`/analysis/${encodeURIComponent(id)}/recover`, { method: 'POST' })
}

export function fetchAnalyses(limit = 50, offset = 0, includeMissing = false): Promise<{ analyses: AnalysisSummary[] }> {
  const query = new URLSearchParams({ limit: String(limit), offset: String(offset) })
  if (includeMissing) query.set('includeMissing', 'true')
  return requestJSON(`/analysis?${query}`)
}

export async function fetchAllAnalyses(includeMissing = false): Promise<AnalysisSummary[]> {
  const limit = 500
  // 新报告可能在两次分页请求之间插入到列表头部。
  const reports = new Map<string, AnalysisSummary>()
  for (let offset = 0; ; offset += limit) {
    const { analyses } = await fetchAnalyses(limit, offset, includeMissing)
    for (const row of analyses) reports.set(row.analysisId, row)
    if (analyses.length < limit) return [...reports.values()]
  }
}

export const fetchAnalysisStorage = (id: string) => requestJSON<{ rows: StorageRow[] }>(
  `/analysis/${encodeURIComponent(id)}/storage`, { cache: 'no-store' },
)

export interface ActiveAnalysis extends ProgressEvent {
  analysisId: string
  source: AnalysisSource
  task?: string | null
  parent?: string | null
}

export function fetchActiveAnalyses(): Promise<{ jobs: ActiveAnalysis[] }> {
  return requestJSON('/analysis/jobs')
}

export function deleteAnalysis(id: string): Promise<{ analysisId: string; removed: boolean; inputRetained: boolean; archiveRemoved?: boolean; referencesUnknown?: boolean; reclaimedBytes?: number }> {
  return requestJSON('/analysis/' + encodeURIComponent(id), { method: 'DELETE' })
}

export function fetchAnalysisCatalog(): Promise<AnalysisCatalog> {
  return requestJSON('/analysis/catalog')
}

/* --------------------------------------------------------------- 取舍（plan） */
// 分析项目录由当前声明提供。
export async function fetchBlocks(): Promise<BlockCatalog> {
  let res: Response
  try {
    res = await fetchLocal(API_BASE + '/blocks')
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
      trial: x.trial === true,
      outputs: x.outputs as BlockSpec['outputs']
    }))
    .filter((x) => x.key)
  return {
    domains,
    items
  }
}

export function fetchAnalysisMembers(id: string): Promise<MemberFilterResponse> {
  return requestJSON<MemberFilterResponse>(`/analysis/${encodeURIComponent(id)}/members`)
}

/** Small editor input: no legacy report conversion or complete measure download. */
export interface EditorData {privacy:Analysis['privacy'];group:Analysis['group'];roster:Member[];availableItems:string[];skippedItems?:string[]}
export function fetchEditorData(id:string):Promise<EditorData>{return requestJSON('/analysis/'+encodeURIComponent(id)+'/editor')}
