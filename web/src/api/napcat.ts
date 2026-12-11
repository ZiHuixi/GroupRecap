import type { Diagnostic } from '../lib/diagnostics'
import { requestJSON } from './http'
import type { StorageRow } from './settings'
import type { MemberFilterResponse, Privacy } from '../types/analysis'

export interface MediaMapping {
  container: string
  host: string
}

export interface ExternalBridgeConfig {
  mode: 'managed' | 'external'
  managedSupported: boolean
  host: string
  port: number
  listenHost: string
  isLoopback: boolean
  tokenConfigured: boolean
  tokenPreview: string
  mediaMappings: MediaMapping[]
  pluginDir: string
  pluginExported: boolean
}

export interface ExternalPluginSetup {
  pluginDir: string
  bridgeJson: { token: string; host: string; port: number }
  envVars: Record<string, string>
  dockerComposeExample: string
}

export interface QQConnection {
  mode?: 'managed' | 'external'
  managedSupported?: boolean
  external?: ExternalBridgeConfig
  externalSetup?: ExternalPluginSetup
  prepared: boolean
  running: boolean
  connected: boolean
  account: { uin: string; nick: string; online?: boolean } | null
  message: string
  frameworkSource?: string
  qqPath?: string
  qqVersion?: string
  qqVersionWarning?: string
  injectionTimedOut?: boolean
  runtimeHome?: string
  integrationVersion?: string
}

export interface QQGroup {
  id: string
  name: string
  avatar: string
  members: number
}

export interface HistoryAnalysis {
  analysisId: string
  bytes?: number
  stage: string
  done?: boolean
  message?: string
  privacy?: Privacy['mode']
  created?: number
  dataset?: { corpusId: string; datasetId: string }
}

export interface HistoryTask {
  id: string
  status: string
  message: string
  messages: number
  corpusDbBytes?: number | null
  dataset?: HistoryAnalysis['dataset']
  analyses?: HistoryAnalysis[]
  completedSegments?: number
  totalSegments?: number
  avatars?: { total: number; ready: number; failed: number; pending: number }
  mediaPrefetch?: { ready: number; attempted: number; target: number }
  captureProgress?: {
    startedAt: number
    overallFraction: number
    activeRange: { start: number; end: number } | null
    remainingSeconds: number | null
    remainingRange?: { minSeconds: number; maxSeconds: number } | null
    estimateAt?: number | null
  }
  diagnostics?: Record<string, number>
  diagnostic?: Diagnostic
  coverage?: {
    reusedSegments: number
    unconfirmedEdges: number
    suspectedGaps: number
    gapCountCapped: boolean
    samples: { start: number; end: number; span: number }[]
  }
  forwardFailures?: number
  segments?: { id: number; start: number; end: number; error: string }[]
  spec: { name: string; group: string; start: number; end: number }
}

export interface UnreferencedArchive {
  corpusId: string
  name: string
  group: string
  messages: number
  bytes: number
}

export const historyBusy = (status: string) => ['queued', 'running', 'waiting', 'verifying'].includes(status)
export const historyReady = (status: string) => ['complete', 'complete_with_warnings'].includes(status)
export const historyDate = (seconds: number) => new Date(seconds * 1000).toLocaleDateString('en-CA', { timeZone: 'Asia/Shanghai' })
export const qqGroupAvatar = (id: string) => `https://p.qlogo.cn/gh/${id}/${id}/100`

export const fetchQQConnection = () => requestJSON<QQConnection>('/napcat/status')
export const fetchExternalPluginSetup = () => requestJSON<ExternalPluginSetup>('/napcat/external/plugin')
export const fetchQQGroups = (cached = false) => requestJSON<QQGroup[]>(`/napcat/groups${cached ? '?cached=true' : ''}`)
export const fetchHistory = () => requestJSON<HistoryTask[]>('/napcat/tasks')
export function fetchTaskMembers(jobId: string, range?: { startMs?: number; endMs?: number }): Promise<MemberFilterResponse> {
  const params = new URLSearchParams()
  if (range?.startMs) params.set('startMs', String(range.startMs))
  if (range?.endMs) params.set('endMs', String(range.endMs))
  const query = params.toString()
  return requestJSON<MemberFilterResponse>(
    `/napcat${historyTaskPath(jobId)}/members${query ? `?${query}` : ''}`,
  )
}
export const historyTaskPath = (id: string) => `/tasks/${encodeURIComponent(id)}`
export const fetchHistoryStorage = (id: string) => requestJSON<{ rows: StorageRow[] }>(
  `/napcat${historyTaskPath(id)}/storage`, { cache: 'no-store' },
)
export const deleteHistoryTask = (id: string) => requestJSON<{id: string; removed: boolean; archiveRemoved: boolean; reclaimedBytes: number}>(
  `/napcat${historyTaskPath(id)}`, { method: 'DELETE' },
)
export const fetchUnreferencedArchives = () => requestJSON<UnreferencedArchive[]>('/napcat/corpora/unreferenced')
export const deleteUnreferencedArchive = (id: string) => requestJSON<{corpusId: string; messages: number; reclaimedBytes: number}>(
  `/napcat/corpora/${encodeURIComponent(id)}`, { method: 'DELETE' },
)

export function napcatAction<T = unknown>(path: string, body: unknown = {}) {
  return requestJSON<T>(`/napcat${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}
