/** Analysis contracts: facts, effective per-item parameters and named views. */
export type JsonValue = string | number | boolean | null | JsonValue[] | { [key: string]: JsonValue }
export type Primitive = 'rank' | 'pairs' | 'dist' | 'person' | 'stat' | 'record' | 'series' | 'compare' | 'meta' | 'graph' | 'cloud' | 'calendar'

export interface OutputRef { itemId: string; outputId: string }
export interface Privacy { mode: 'private' | 'share' | 'public'; hide?: string[] }
export interface InputSettings {
  excludedWords?: string[]
  excludedMemes?: string[]
  mergedWords?: Record<string,string>
  joinedWords?: string[]
  mergedMemes?: Record<string, string>
  splitMemes?: Record<string, string[]>
  addedMemes?: string[]
  splitWords?: Record<string,string[]>
  startMs?: number
  endMs?: number
  filters?: Record<string, boolean | number | string[]>
}
export type ItemParams = Record<string, Record<string, JsonValue>>
export interface Member {
  avatarUrl?: string
  avatarRef?: string
  pid: string
  address: string
  name: string
  aliases: string[]
  messages: number
  volumeRank?: number
}
export interface Cell {
  v?: number
  n?: number
  minN?: number
  state?: 'ok' | 'insufficient' | 'not_applicable'
  reasonCode?: string
  d?: string
  x?: Record<string, JsonValue>
}
export interface Measure {
  subject: 'person' | 'group'
  rows: Record<string, Cell>
  facts?: Record<string, JsonValue>
  edges?: { key: string; source: string; target: string; v?: number; x?: Record<string, JsonValue> }[]
  detail?: { key: string; cell: Cell }[]
}
export interface ItemResult {
  status: 'ok' | 'skipped' | 'failed'
  computeRevision: number
  outputRevisions: Record<string, number>
  outputStates?: Record<string, { status: 'skipped'; reasonCode: string }>
  signature?: string
  reasonCode?: string
}
export interface Analysis {
  analysisId: string
  createdAt: string
  addressing: 'uin' | 'alias'
  privacy: Privacy
  provenance: {
    inputFingerprint: string
    dataset?: { corpusId: string; datasetId: string; revision: number; startMs: number; endMs: number }
    datasetRedacted?: boolean
    localEvidence?: boolean
    inputSettings: InputSettings
    uploadId?: string
    parentAnalysisId?: string
    inputSettingsRedacted?: boolean
    redactedParams?: { itemId: string; key: string }[]
  }
  params: ItemParams
  group: { name: string; id: string; avatarRef?: string; totalMessages: number; analyzedMessages: number; range: string[]; days: number; selectedRange?: string[]; selectedDays?: number; scopeMessages?: number }
  roster: Member[]
  results: Record<string, ItemResult>
  measures: Record<string, Record<string, Measure>>
}
export interface AnalysisCatalog {
  params: Record<string, ParameterSpec>
  inputSettings: InputSettings
  filters: ParameterSpec[]
  items: { id: string; name: string; desc: string; domain: string; grade: string; keys: string[];
    outputs: Record<string, { subject: 'person' | 'group'; prim: Primitive; schemaRevision: number }> }[]
}
export interface ParameterSpec {
  key: string
  label: string
  kind: 'bool' | 'int' | 'float' | 'hour' | 'str' | 'text' | 'strings'
  default: JsonValue
  min: number | null
  max: number | null
  hint: string
  group: string
  field: string
  level: number
  unit: string
  scale: number
  step: number | null
}
export interface ItemParameters {
  analysisId: string
  itemId: string
  values: Record<string, JsonValue>
  specs: ParameterSpec[]
}
export interface AnalysisParameters {
  analysisId: string
  values: ItemParams
  items: { id: string; name: string; domain: string; keys: string[] }[]
  inputSettings: InputSettings
  inputSettingsRedacted: boolean
  redactedParams: { itemId: string; key: string }[]
  filters: ParameterSpec[]
}
export interface SiteBudget {
  deployedBytes: number
  fileCount: number
  largestFile?: string
  largestFileBytes: number
  fileLimit: number
  totalLimit: number
  fileCountLimit?: number
  zipLimit?: number
  zipBytes?: number
  optimization?: {
    before: { fileCount: number; deployedBytes: number; largestFileBytes: number; zipBytes?: number }
    mergedAssets: number
    compressedImages: number
  }
}
export interface AnalysisExport {
  exportId: string
  analysisId: string
  reportName?: string
  template: string
  format: 'site'
  site?: SiteBudget
  path: string
  name: string
  bytes: number
  createdAt: string
  privacy: Privacy
  contentHash: string
  renderSignature: string
  exists?: boolean
}

export interface AnalysisSummary {
  analysisId: string
  provider?: string
  providerName?: string
  addressing?: 'uin' | 'uid' | 'alias'
  group: Analysis['group']
  privacy?: Privacy
  createdAt: string
  bytes: number
  exists: boolean
  compatibility?: 'unchecked' | 'compatible' | 'reanalyze' | 'newer'
  versions?: { appVersion?: string; analysisFormat?: number; plan?: { format: number; templateId: string; templateVersion: string } }
}
export interface ReportCompatibility {
  status: 'compatible' | 'reanalyze' | 'newer'
  message?: string
  canRecover?: boolean
}
export type MemberShieldMode = 'normal' | 'self' | 'all'
export interface MemberFilterCandidate {
  pid: string
  address: string
  name: string
  aliases: string[]
  messages: number
  isBot: boolean
  botReasons: string[]
}
export interface MemberFilterResponse {
  analysisId?: string
  addressing: 'uin' | 'uid' | 'alias'
  privacyRedacted?: boolean
  dropBots?: boolean
  excludeUins?: string[]
  excludeInteractionUins?: string[]
  redactedExcludedCount?: number
  members: MemberFilterCandidate[]
}

export interface AnalysisTask {
  analysisId: string
  stage: string
  message: string
  progress: number
  done: boolean
  error?: string
  cancelled?: boolean
  cancelling?: boolean
  seconds?: number
}
