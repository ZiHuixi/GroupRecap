// http: HTTP resource functions and their response readers.
import { localDiagnostic, readDiagnostic, surfaceDiagnostic, type Diagnostic } from '../lib/diagnostics'

export const API_BASE = '/api'

export class ApiError extends Error {
  status: number
  diagnostic?: Diagnostic
  constructor(message: string, status = 0, diagnostic?: Diagnostic) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.diagnostic = diagnostic
  }
}

export function withKey(headers: Record<string, string>, apiKey?: string): Record<string, string> {
  if (apiKey) headers['X-API-Key'] = apiKey
  return headers
}

const ALLOWED_METHODS = new Set(['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD'])

function safeMethod(options?: RequestInit): string | undefined {
  const m = (options?.method || 'GET').toUpperCase()
  return ALLOWED_METHODS.has(m) ? m : undefined
}

async function responseError(res: Response, method?: string): Promise<ApiError> {
  let message = 'HTTP ' + res.status
  let diagnostic: Diagnostic | undefined
  let expectedState = false
  try {
    const data = await res.json()
    if (data && typeof data === 'object') {
      const body = data as Record<string, unknown>
      diagnostic = readDiagnostic(body.diagnostic)
      expectedState = body.operationState === 'waiting' || body.operationState === 'cancelled'
      if (typeof body.error === 'string' || typeof body.message === 'string') {
        message = String(body.error ?? body.message)
      } else if (typeof body.detail === 'string') {
        message = body.detail
      } else if (Array.isArray(body.detail) && body.detail.length) {
        const first = body.detail[0] as Record<string, unknown> | undefined
        const msg = typeof first?.msg === 'string' ? first.msg : typeof first?.type === 'string' ? first.type : ''
        if (msg) message = `HTTP ${res.status} (${msg})`
      }
    } else if (typeof data === 'string') {
      message = data
    }
  } catch {
    // Use HTTP status when the response is unreadable.
  }
  const fallbackEv: Record<string, string | number> = { subReason: 'client_http_error' }
  if (method) fallbackEv.method = method
  return new ApiError(message, res.status, diagnostic || (expectedState ? undefined : localDiagnostic('client.http', res.status, undefined, fallbackEv)))
}

export async function readError(res: Response): Promise<string> {
  const error = await responseError(res)
  surfaceDiagnostic(error.diagnostic)
  return error.message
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

export async function fetchLocal(url: string, options?: RequestInit, reportFailure = true): Promise<Response> {
  try {
    return await fetch(url, options)
  } catch (error) {
    if (options?.signal?.aborted && options.signal.reason?.name !== 'TimeoutError') throw error
    const timedOut = options?.signal?.reason?.name === 'TimeoutError'
      || (error instanceof Error && error.name === 'TimeoutError')
    const ev: Record<string, string | number> = {
      subReason: timedOut ? 'client_timeout' : 'client_network_error',
    }
    const method = safeMethod(options)
    if (method) ev.method = method
    const diagnostic = localDiagnostic('client.network', undefined, undefined, ev)
    if (reportFailure) surfaceDiagnostic(diagnostic)
    throw new ApiError(diagnostic.message, 0, diagnostic)
  }
}

/** Shared transport for result resources. HTTP failures retain their status. */
export async function requestJSON<T>(path: string, options?: RequestInit, reportFailure = true): Promise<T> {
  function failure(error: ApiError): never {
    if (reportFailure) surfaceDiagnostic(error.diagnostic)
    throw error
  }
  const method = safeMethod(options)
  const response = await fetchLocal(API_BASE + path, options, reportFailure)
  if (!response.ok) return failure(await responseError(response, method))
  try {
    return await response.json() as T
  } catch {
    const ev: Record<string, string | number> = { subReason: 'client_invalid_json' }
    if (method) ev.method = method
    return failure(new ApiError('服务返回的数据无法读取', response.status, localDiagnostic('client.invalid_response', response.status, undefined, ev)))
  }
}
