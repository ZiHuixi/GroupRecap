import type { Plan } from '../types'
import { requestJSON } from './http'

export const deleteStoredPlan = (id: string) => requestJSON<{ removed: boolean }>(
  '/plans/' + encodeURIComponent(id), { method: 'DELETE' },
)

export function fetchPlanTemplate(id: string): Promise<{ analysisId: string; theme: string | null; templateAvailable: boolean }> {
  return requestJSON('/plans/' + encodeURIComponent(id) + '/template')
}
export function fetchAnalysisPlan(id: string): Promise<{ analysisId: string; plan: Plan | null; templateAvailable: boolean }> {
  return requestJSON('/plans/' + encodeURIComponent(id))
}
export function saveAnalysisPlan(id: string, plan: Plan | null): Promise<{ analysisId: string; plan: Plan | null }> {
  return requestJSON('/plans/' + encodeURIComponent(id), {
    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ plan })
  })
}
