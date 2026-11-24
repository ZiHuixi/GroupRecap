// http: HTTP resource functions and their response readers.

export const API_BASE = '/api'

export class ApiError extends Error {
  status: number
  constructor(message: string, status = 0) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

export function withKey(headers: Record<string, string>, apiKey?: string): Record<string, string> {
  if (apiKey) headers['X-API-Key'] = apiKey
  return headers
}

export async function readError(res: Response): Promise<string> {
  try {
    const data = await res.json()
    if (data && typeof data === 'object') {
      const body = data as Record<string, unknown>
      return String(body.error ?? body.message ?? (typeof body.detail === 'string' ? body.detail : JSON.stringify(body)))
    }
    return String(data)
  } catch {
    try {
      const text = await res.text()
      return text.slice(0, 300)
    } catch {
      return 'HTTP ' + res.status
    }
  }
}

export function asList(raw: unknown): any[] {
  return Array.isArray(raw) ? raw : []
}

export function asMap(raw: unknown): Record<string, any> {
  return raw && typeof raw === 'object' && !Array.isArray(raw) ? (raw as Record<string, any>) : {}
}

export function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' ? (value as Record<string, unknown>) : {}
}

/** Shared transport for result resources. HTTP failures retain their status. */
export async function requestJSON<T>(path: string, options?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(API_BASE + path, options)
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!response.ok) throw new ApiError(await readError(response), response.status)
  try {
    return await response.json() as T
  } catch {
    throw new ApiError('服务返回的数据无法读取', response.status)
  }
}
