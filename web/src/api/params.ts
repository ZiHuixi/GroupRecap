// params: HTTP resource functions and their response readers.
import type { ParamsPayload } from '../types'
import { API_BASE, ApiError, asRecord, readError, requestJSON, fetchLocal } from './http'
import { readDiagnostic, surfaceDiagnostic } from '../lib/diagnostics'
import type { Analysis, AnalysisParameters, InputSettings, ItemParameters, ItemParams, Privacy } from '../types/analysis'

export function fetchAnalysisParameters(id: string): Promise<AnalysisParameters> {
  return requestJSON('/analysis/' + encodeURIComponent(id) + '/params')
}

export function fetchItemParameters(id: string, itemId: string): Promise<ItemParameters> {
  return requestJSON('/analysis/' + encodeURIComponent(id) + '/params/' + encodeURIComponent(itemId))
}

/** A reanalysis creates another immutable snapshot and returns its new ID. */
export async function reanalyzeItems(id: string, changes: ItemParams, inputSettings?: InputSettings, privacy?: Privacy): Promise<Analysis> {
  const job=await requestJSON<{analysisId:string}>('/analysis/' + encodeURIComponent(id) + '/reanalyze?wait=false', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ changes, ...(inputSettings ? { inputSettings } : {}), ...(privacy ? { privacy } : {}) })
  })
  while(true){
    const state=await requestJSON<{done:boolean;error?:string;cancelled?:boolean;message?:string;diagnostic?:unknown}>('/analysis/'+encodeURIComponent(job.analysisId)+'/status')
    if(state.done){
      if(state.error||state.cancelled){
        const diag=readDiagnostic(state.diagnostic)
        surfaceDiagnostic(diag)
        throw new ApiError(state.error||state.message||'分析已取消', 0, diag)
      }
      return requestJSON<Analysis>('/analysis/'+encodeURIComponent(job.analysisId))
    }
    await new Promise(resolve=>setTimeout(resolve,500))
  }
}

/* ------------------------------------------------- 参数注册表（§1.6 参数全开放） */
// 注册表定义控件；计算依赖由后端按分析项处理。

/** 上传前的参数面板：只要注册表 + 我的默认（不需要 report_id）。 */
export async function fetchParamSchema(): Promise<ParamsPayload> {
  const res = await fetchLocal(API_BASE + '/params')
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
    total: Number(data.total) || 0
  }
}

/** 把一组参数存成「我的默认」；clear = true 清空。 */
export async function saveParamDefaults(
  values: Record<string, unknown> | null
): Promise<Record<string, unknown>> {
  let res: Response
  try {
    res = await fetchLocal(API_BASE + '/params/defaults', {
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
