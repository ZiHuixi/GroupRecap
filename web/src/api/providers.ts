import { requestJSON } from './http'
import { type Diagnostic } from '../lib/diagnostics'

export type ProviderPrivacyLabels = Record<string, [string, string]>

export interface ProviderMeta {
  id: string
  displayName: string
  acquireRoute: string
  acquireLabel: string
  faceCollection: string
  faceLabel: string
  privacyLabels: ProviderPrivacyLabels
  capabilities: string[]
  avatarExposesAccount: boolean
}

export interface ArchiveEntry {
  provider: string
  providerName: string
  groupName: string
  groupId?: string
  dataset: {
    corpusId: string
    datasetId: string
    revision: number
    startMs: number
    endMs: number
  }
  archived: number
  analyzed?: number
  taskId?: string
  status?: string
  wechatVersion?: string
  createdAt?: string
}

let cachedProviders: Promise<{ default: string; providers: ProviderMeta[] }> | null = null

export function fetchProviders(): Promise<{ default: string; providers: ProviderMeta[] }> {
  if (!cachedProviders) {
    const pending = requestJSON<{ default: string; providers: ProviderMeta[] }>('/providers').catch((error: unknown) => {
      cachedProviders = null
      throw error
    })
    cachedProviders = pending
  }
  return cachedProviders
}

export function fetchAllArchives(): Promise<{ archives: ArchiveEntry[]; diagnostics?: Diagnostic[] }> {
  return requestJSON('/archives')
}

export function analyzeArchive(dataset: Pick<ArchiveEntry['dataset'], 'corpusId' | 'datasetId'>, privacy: unknown) {
  const path = `/archives/${encodeURIComponent(dataset.corpusId)}/${encodeURIComponent(dataset.datasetId)}/analyze`
  return requestJSON<{ analysisId: string }>(path, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ privacy }),
  })
}
