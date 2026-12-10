import type { Diagnostic } from '../lib/diagnostics'
// settings: HTTP resource functions and their response readers.
import { API_BASE, ApiError, readError, requestJSON, fetchLocal } from './http'
import { requireTemplateVersion } from './templates'

export interface VersionInfo {
  version: string
  releasesPage: string
  templates: { id: string; name: string; version: string }[]
}

export interface UpdateCheck {
  available: boolean
  latest: { version: string; url: string; prerelease: boolean } | null
  templates: Record<string, { version: string; url: string }>
  templateIndexAvailable: boolean
  attemptedAt: number | null
  checkedAt: number | null
  error: string
  checking: boolean
}

export async function fetchVersionInfo(): Promise<VersionInfo> {
  const info = await requestJSON<VersionInfo>('/settings/version', { cache: 'no-store' })
  for (const template of info.templates) requireTemplateVersion(template.id, template.version)
  return info
}

export const fetchUpdateStatus = () => requestJSON<UpdateCheck>('/settings/update-status', { cache: 'no-store' })

export const checkForUpdate = () => requestJSON<UpdateCheck>('/settings/check-update', { method: 'POST' })

export interface DesktopUpdate {
  diagnostic?: Diagnostic
  outcomeDiagnostic?: Diagnostic
  phase: 'idle' | 'downloading' | 'ready' | 'installing' | 'error'
  available: boolean
  targetVersion?: string
  version?: string
  bytes?: number
  total?: number
  message?: string
  outcome?: string
}

export const fetchDesktopUpdate = () => requestJSON<DesktopUpdate>('/settings/desktop-update', { cache: 'no-store' })
export const downloadDesktopUpdate = () => requestJSON<DesktopUpdate>('/settings/desktop-update/download', { method: 'POST' })
export const installDesktopUpdate = () => requestJSON<DesktopUpdate>('/settings/desktop-update/install', { method: 'POST' })

export interface StorageRow {
  key: string
  label: string
  bytes: number
  shared: boolean
  impact?: string
}

export type CleanupKey = 'avatars' | 'jieba' | 'workerTemp' | 'derived' | 'chatMedia' | 'rotatedLogs'

export interface CleanupItem {
  key: CleanupKey
  bytes: number
  files: number
  recommended: boolean
}

export interface CleanupResult {
  reclaimedBytes: number
  removedFiles: number
  rows: { key: CleanupKey; reclaimedBytes: number; removedFiles: number; errors: number; busy: boolean }[]
}

export const fetchStorage = () => requestJSON<{
  root: string; bytes: number; rows: StorageRow[]; cleanup: CleanupItem[]; napcatRuntime: { bytes: number; files: number }
}>(
  '/settings/storage', { cache: 'no-store' },
)

export const cleanStorage = (keys: CleanupKey[]) => requestJSON<CleanupResult>('/settings/storage/cleanup', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ keys, confirmed: true }),
})

export interface StoredFile { path: string; bytes: number }
export const fetchStorageFiles = (category: string, after = '') => requestJSON<{ files: StoredFile[]; next: string | null }>(
  `/settings/storage/files?${new URLSearchParams({ category, after })}`, { cache: 'no-store' },
)

function storageAction<T>(action: string, body: object) {
  return requestJSON<T>(`/settings/storage/${action}`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
}

export const revealStorage = (path = '') => storageAction<{ ok: boolean }>('reveal', { path })
export const deleteStoredExport = (path: string) => storageAction<{ reclaimedBytes: number }>('delete-export', { path, confirmed: true })
export const removeNapCatStorage = () => storageAction<{ ok: boolean }>('remove-napcat', { confirmed: true })

export type DatabaseCleanup = 'aiImageCache' | 'aiUsage' | 'compact'
interface DatabaseStorage {
  freeBytes: number
  records: Record<Exclude<DatabaseCleanup, 'compact'>, number>
}
export const fetchDatabaseStorage = () => requestJSON<DatabaseStorage>('/settings/storage/database', { cache: 'no-store' })
export const maintainDatabaseStorage = (action: DatabaseCleanup) => storageAction<DatabaseStorage & { removedRecords: number }>(
  'database', { action, confirmed: true },
)

export type ExportLimits = { fileLimitMb: number; totalLimitMb: number; zipLimitMb: number; fileCountLimit: number }
type ExportLimitSettings = { limits: ExportLimits; defaults: ExportLimits }

export const fetchExportLimits = () => requestJSON<ExportLimitSettings>('/settings/export-limits', { cache: 'no-store' })

export const saveExportLimits = (limits: ExportLimits) => requestJSON<ExportLimitSettings>('/settings/export-limits', {
  method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(limits),
})

export type AnalysisExecution = { maxWorkers: 1 | 2 | 4 | 8; maxMemoryGiB: 3 | 4 | 6; memoryLimitBytes: number }

export async function fetchAnalysisExecution(): Promise<AnalysisExecution> {
  const res = await fetchLocal(API_BASE + '/settings/analysis-execution')
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  return res.json()
}

export async function saveAnalysisExecution(value: Pick<AnalysisExecution, 'maxWorkers' | 'maxMemoryGiB'>): Promise<AnalysisExecution> {
  const res = await fetchLocal(API_BASE + '/settings/analysis-execution', {
    method: 'PUT', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(value),
  })
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  return res.json()
}

/**
 * 请后端退出（桌面壳会跟着收工）。
 *
 * 普通标签页模式下没有「窗口进程」可等，这是唯一能秒退的路径：服务端只置一个
 * 进程内的 Event，uvicorn 收到 should_exit 后 orderly 收尾（正在跑的分析会先
 * 落盘或取消，SQLite 正常关闭）。
 *
 * 返回后**页面还在**（浏览器标签不会自己关），所以调用方要自己把界面切成
 * 「已退出」状态，并提示用户关掉这个标签页。
 */
export async function shutdownApp(): Promise<void> {
  let res: Response
  try {
    res = await fetchLocal(API_BASE + '/shutdown', { method: 'POST' })
  } catch {
    throw new ApiError('连不上后端服务，可能已经退出了')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
}
