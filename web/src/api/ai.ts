// ai: HTTP resource functions and their response readers.
import { API_BASE, ApiError, readError, withKey } from './http'

/** AI 文案：后端可选能力，失败时前端回退到规则文案。 */
export async function generateCopy(payload: {
  report_id?: string
  prompt?: string
  apiKey?: string
}): Promise<string> {
  const res = await fetch(API_BASE + '/ai/copy', {
    method: 'POST',
    headers: withKey({ 'Content-Type': 'application/json' }, payload.apiKey),
    body: JSON.stringify({ report_id: payload.report_id, prompt: payload.prompt })
  })
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  const data = (await res.json()) as Record<string, unknown>
  return String(data.text ?? data.copy ?? '')
}
