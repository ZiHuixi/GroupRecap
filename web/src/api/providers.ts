import { requestJSON } from './http'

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

export function fetchAllArchives(): Promise<{ archives: ArchiveEntry[] }> {
  return requestJSON<{ archives: ArchiveEntry[] }>('/archives')
}
