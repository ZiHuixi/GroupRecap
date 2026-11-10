// plans: HTTP resource functions and their response readers.
import type { Plan } from '../types'
import { API_BASE, ApiError, readError } from './http'
import { requestJSON } from './http'
import type { Plan as NativePlan } from '../types/plan'

export function fetchAnalysisPlan(id: string): Promise<{ analysisId: string; plan: NativePlan | null }> {
  return requestJSON('/plans/' + encodeURIComponent(id))
}

export function saveAnalysisPlan(id: string, plan: NativePlan | null): Promise<{ analysisId: string; plan: NativePlan | null }> {
  return requestJSON('/plans/' + encodeURIComponent(id), {
    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ plan })
  })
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
  if (raw.version === 5) throw new ApiError('这份版面使用新版输出引用，当前编辑器尚不支持直接编辑；原版面已保留，可使用分析导出接口读取。')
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
