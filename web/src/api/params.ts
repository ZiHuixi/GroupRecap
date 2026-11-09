// params: HTTP resource functions and their response readers.
import type { ParamsPayload, ReanalyzeResult } from '../types'
import { API_BASE, ApiError, asRecord, readError, requestJSON } from './http'
import type { Analysis, AnalysisParameters, InputSettings, ItemParameters, ItemParams, Privacy } from '../types/analysis'

export function fetchAnalysisParameters(id: string): Promise<AnalysisParameters> {
  return requestJSON('/analysis/' + encodeURIComponent(id) + '/params')
}

export function fetchItemParameters(id: string, itemId: string): Promise<ItemParameters> {
  return requestJSON('/analysis/' + encodeURIComponent(id) + '/params/' + encodeURIComponent(itemId))
}

/** A reanalysis creates another immutable snapshot and returns its new ID. */
export function reanalyzeItems(id: string, changes: ItemParams, inputSettings?: InputSettings, privacy?: Privacy): Promise<Analysis> {
  return requestJSON('/analysis/' + encodeURIComponent(id) + '/reanalyze', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ changes, ...(inputSettings ? { inputSettings } : {}), ...(privacy ? { privacy } : {}) })
  })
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
