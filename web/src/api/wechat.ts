import { requestJSON } from './http'
import type { Diagnostic } from '../lib/diagnostics'

type Dataset = { corpusId: string; datasetId: string; startMs: number; endMs: number }
export type WechatSource = {
  sourceToken: string; wechatVersion: string; shardCount: number; groups: { id: string; name: string }[]
}
export type WechatPreview = {
  previewToken: string; readableShards: number; absentShards: number; read: number; stableIds: number
  first: number | null; last: number | null; unplaced: number; diagnostics: Record<string, number>
  attachments: Record<string, number>
  avatars: Record<string, number>
}
export type WechatArchive = {
  dataset: Dataset; wechatVersion: string; groupName: string; read: number; archived: number; added: number
  duplicates: number; conflicts: number; unplaced: number; analyzed: number; archivedSystem: number
  excluded: number; excludedUnknownSender: number; stableIdReceipts: number
  matchedInRange: number; priorOnly: number
  attachments: Record<string, number>
  avatars: Record<string, number>
  quotesResolvedInRange: number; quotesOutsideOrMissing: number; diagnostics: Record<string, number>
}
export type WechatJob = { done: boolean; message: string; progress: number; error?: string; cancelled?: boolean
  cancelling?: boolean; result?: WechatArchive; diagnostic?: Diagnostic; operationId?: string }
export type WechatAccount = { wxid: string; folder: string }
export type WechatConnected = { wechatVersion: string; archiveKey: string; groups: { id: string; name: string }[] }
export type WechatPrepared = { manifest: string; decryptedShards: number; plaintextBytes: number; avatars: number }
export type WechatConnectJob = { done: boolean; message: string; progress: number; error?: string
  cancelled?: boolean; cancelling?: boolean; result?: WechatConnected | WechatPrepared
  diagnostic?: Diagnostic; operationId?: string }

function post<T>(path: string, body?: unknown) {
  return requestJSON<T>(`/wechat${path}`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body ?? {}),
  })
}
export const wechatAccounts = () =>
  requestJSON<{ accounts: WechatAccount[]; version: string }>('/wechat/accounts')
export const connectWechat = (folder?: string) => post<{ jobId: string }>('/connect', { folder })
export const prepareWechat = (group: string, start: string, end: string) =>
  post<{ jobId: string }>('/prepare', { group, start, end })
export const wechatConnectJob = (id: string) => requestJSON<WechatConnectJob>(`/wechat/connect-jobs/${id}`,
  { signal: AbortSignal.timeout(8000) }, false)
export const cancelWechatConnect = (id: string) => post<WechatConnectJob>(`/connect-jobs/${id}/cancel`)
export const wechatPlaintext = () => requestJSON<{ bytes: number; files: number }>('/wechat/plaintext')
export const clearWechatPlaintext = () => post<{ cleared: boolean }>('/plaintext/clear')
export const clearWechatKeys = () => post<{ cleared: boolean }>('/keys/clear')
export const inspectWechat = (path: string) => post<WechatSource>('/inspect', { path })
export const previewWechat = (sourceToken: string, group: string, start: string, end: string) =>
  post<WechatPreview>('/preview', { sourceToken, group, start, end })
export const archiveWechat = (previewToken: string) => post<{ jobId: string }>('/archive', { previewToken })
export const wechatJob = (id: string) => requestJSON<WechatJob>(`/wechat/archive-jobs/${id}`,
  { signal: AbortSignal.timeout(8000) }, false)
export const cancelWechat = (id: string) => post<WechatJob>(`/archive-jobs/${id}/cancel`)
export const wechatArchives = () => requestJSON<{ archives: WechatArchive[]; diagnostics?: Diagnostic[] }>('/wechat/archives')
export type DeletedWechatArchive = {
  corpusId: string; datasetId: string; removed: boolean; archiveRemoved: boolean; reclaimedBytes: number
}
export const deleteWechatArchive = (corpusId: string, datasetId: string) =>
  requestJSON<DeletedWechatArchive>(`/wechat/archives/${encodeURIComponent(corpusId)}/${encodeURIComponent(datasetId)}`, {
    method: 'DELETE',
  })
