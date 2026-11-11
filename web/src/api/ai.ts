import type { CopySlot, Plan } from '../types'
import { requestJSON, withKey } from './http'

export interface CopyContext {
  report_id: string
  template: string
  plan: Plan
  scope: 'group' | 'person'
  member?: string
}
export interface CopyTask {
  id: string
  nodeId: string
  slotId: string
  member: string
  fingerprint: string
  existing: string
  fresh: boolean
  label: string
  slot: CopySlot
  facts: Record<string, unknown>
  templateContext: Record<string, string>
}
export interface CopyResult {
  id: string
  nodeId: string
  slotId: string
  member: string
  fingerprint: string
  text: string
}
export function fetchCopySlots(context: CopyContext) {
  return requestJSON<{ tasks: CopyTask[]; batchSize: number }>('/ai/slots', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(context)
  })
}
export function generateModuleCopies(context: CopyContext, tasks: string[], config: {
  apiKey: string; aiBaseUrl: string; aiModel: string
}) {
  return requestJSON<{ copies: CopyResult[] }>('/ai/modules', {
    method: 'POST', headers: withKey({ 'Content-Type': 'application/json' }, config.apiKey),
    body: JSON.stringify({ ...context, tasks, base_url: config.aiBaseUrl, model: config.aiModel })
  })
}
