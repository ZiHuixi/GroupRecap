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
  group: { name: string; id: string; totalMessages: number; analyzedMessages: number; range: string[]; days: number; selectedRange?: string[]; selectedDays?: number; scopeMessages?: number }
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
export interface AnalysisBlocks {
  analysisId: string
  blocks: Record<string, Record<string, Record<string, JsonValue>>>
  diagnostics: { itemId: string; outputId?: string; code: string }[]
}
export interface AnalysisPersonItem {
  itemId: string
  outputId: string
  name: string
  unit: string
  prim: Primitive
  domain: string
  domainName: string
  tier: string
  sort: 'asc' | 'desc' | 'absdesc' | 'none'
  minN: number
  desc: string
  note: string
}
export interface AnalysisRank {
  rank: number | null
  of: number
  avg: number
}
export interface AnalysisPersonGroup {
  name: string
  id: string
  range: string[]
  selectedRange: string[]
  days: number
  selectedDays: number
  totalMessages: number
  scopeMessages: number
  analyzedMessages: number
  people: number
}
export interface AnalysisPerson {
  analysisId: string
  addressing: 'uin' | 'key' | 'hmac'
  person: Member
  cells: Record<string, Record<string, Cell | { state: 'not_computed' | 'skipped' | 'failed' | 'no_result'; reasonCode?: string }>>
  items: AnalysisPersonItem[]
  rankings: Record<string, Record<string, AnalysisRank>>
  shape: { hour?: number[]; week?: number[] }
  group: AnalysisPersonGroup
  groupItems: Record<string, Record<string, JsonValue>>
  diagnostics: { itemId: string; outputId: string; code: string; message?: string }[]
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
export interface AnalysisExport {
  exportId: string
  analysisId: string
  template: string
  format: 'site' | 'html' | 'png'
  site?: { deployedBytes: number; fileCount: number; largestFileBytes: number; fileLimit: number; totalLimit: number }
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
  name: string
  createdAt: string
  totalMessages: number
  analyzedMessages: number
  bytes: number
  exists: boolean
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
