// analysis: HTTP resource functions and their response readers.
import type { BlockCatalog, BlockSpec } from '../types'
import { API_BASE, ApiError, readError, requestJSON } from './http'
import { streamProgress } from './progress'
import type { ProgressEvent } from './progress'
import type { Analysis, AnalysisBlocks, AnalysisCatalog, AnalysisSummary, AnalysisTask, InputSettings, ItemParams, Member, Privacy } from '../types/analysis'

type AnalysisOptions = { params?: ItemParams; inputSettings?: InputSettings; privacy?: Privacy; avatarZip?: File | null; avatarSource?: string }

function analysisForm(file: File | File[], options: AnalysisOptions): FormData {
  const form = new FormData()
  for (const part of Array.isArray(file) ? file : [file]) form.append('file', part, part.webkitRelativePath || part.name)
  if (options.params) form.append('params', JSON.stringify(options.params))
  if (options.inputSettings) form.append('input_settings', JSON.stringify(options.inputSettings))
  if (options.privacy) form.append('privacy', JSON.stringify(options.privacy))
  if (options.avatarZip) form.append('avatars', options.avatarZip, options.avatarZip.name)
  if (options.avatarSource) form.append('avatar_source', options.avatarSource)
  return form
}

export function startAnalysis(file: File | File[], options: AnalysisOptions = {}): Promise<{ analysisId: string; stage: string }> {
  return requestJSON('/analysis', { method: 'POST', body: analysisForm(file, options) })
}

export function fetchAnalysisStatus(id: string): Promise<AnalysisTask> {
  return requestJSON('/analysis/' + encodeURIComponent(id) + '/status')
}

export function cancelAnalysis(id: string): Promise<AnalysisTask> {
  return requestJSON('/analysis/' + encodeURIComponent(id) + '/cancel', { method: 'POST' })
}

export function streamAnalysisProgress(id: string, onEvent: (event: ProgressEvent) => void, onError: (error: Error) => void): () => void {
  return streamProgress(id, onEvent, onError)
}

export function fetchAnalyses(limit = 50): Promise<{ analyses: AnalysisSummary[] }> {
  return requestJSON('/analysis?limit=' + encodeURIComponent(String(limit)))
}

export function deleteAnalysis(id: string): Promise<{ analysisId: string; removed: boolean; inputRetained: boolean }> {
  return requestJSON('/analysis/' + encodeURIComponent(id), { method: 'DELETE' })
}

function readAnalysis(value: Analysis, expectedId?: string): Analysis {
  if (!value || !value.analysisId || expectedId && value.analysisId !== expectedId || !Array.isArray(value.roster) || !value.measures || !value.results) {
    throw new ApiError('分析数据版本或标识不匹配')
  }
  return value
}

export function fetchAnalysisCatalog(): Promise<AnalysisCatalog> {
  return requestJSON('/analysis/catalog')
}

export async function fetchAnalysis(id: string): Promise<Analysis> {
  return readAnalysis(await requestJSON<Analysis>('/analysis/' + encodeURIComponent(id)), id)
}

export async function uploadAnalysis(file: File, options: AnalysisOptions = {}): Promise<Analysis> {
  return readAnalysis(await requestJSON<Analysis>('/analysis/sync', { method: 'POST', body: analysisForm(file, options) }))
}

export function fetchAnalysisBlocks(id: string, options: { items?: string[]; output?: string; top?: number } = {}): Promise<AnalysisBlocks> {
  const query = new URLSearchParams()
  if (options.items) query.set('items', options.items.join(','))
  if (options.output) query.set('output', options.output)
  if (options.top !== undefined) query.set('top', String(options.top))
  return requestJSON('/analysis/' + encodeURIComponent(id) + '/blocks?' + query)
}

/* --------------------------------------------------------------- 取舍（plan） */
// 分析项目录由当前声明提供。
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
      trial: x.trial === true,
      outputs: x.outputs as BlockSpec['outputs']
    }))
    .filter((x) => x.key)
  return {
    domains,
    items
  }
}

/** Small editor input: no legacy report conversion or complete measure download. */
export interface EditorData {group:Analysis['group'];roster:Member[];availableItems:string[]}
export function fetchEditorData(id:string):Promise<EditorData>{return requestJSON('/analysis/'+encodeURIComponent(id)+'/editor')}
