import type { Diagnostic } from '../lib/diagnostics'
import type { CopySlot, Plan } from '../types'
import { requestJSON, withKey, readError, fetchLocal } from './http'

export interface AiConnection {
  aiBaseUrl: string
  aiModel: string
}

export interface AiProfile extends AiConnection {
  id: string
  name: string
  apiKey: string
  costOptions: CostOptions
  streamCopy: boolean
  copyReadTimeout: number
}

export const DEFAULT_COPY_READ_TIMEOUT = 180
export const IMAGE_TIERS = { compact: '精简', balanced: '均衡', extended: '扩展' } as const
export type ImageTier = keyof typeof IMAGE_TIERS
export const IMAGE_TIER_DESCRIPTIONS: Record<ImageTier, string> = {
  compact: '群聊只取榜首，入选成员各取榜首。',
  balanced: '先覆盖群聊和入选成员的榜首，再补群聊图至前三。',
  extended: '先覆盖群聊和入选成员的榜首，再补群聊图至前五。需要对比的个人文案可多用一张。',
}
export const IMAGE_TIER_NOTE = '按待生成文案需要选图。同一张图可供多份文案使用，已有识图结果可直接复用，新增识图受张数上限约束。'
const transport = (config: AiProfile) => ({ stream: config.streamCopy, read_timeout: config.copyReadTimeout })

export function fetchAiModels(config: Pick<AiProfile, 'aiBaseUrl' | 'apiKey'>) {
  return requestJSON<{ models: string[] }>('/ai/models', {
    method: 'POST', headers: withKey({ 'Content-Type': 'application/json' }, config.apiKey),
    body: JSON.stringify({ base_url: config.aiBaseUrl }),
  })
}

export function testAiConnection(config: AiConnection & Pick<AiProfile, 'apiKey'>) {
  return requestJSON<{ ok: boolean }>('/ai/test-connection', {
    method: 'POST', headers: withKey({ 'Content-Type': 'application/json' }, config.apiKey),
    body: JSON.stringify({ base_url: config.aiBaseUrl, model: config.aiModel }),
  })
}

export interface CopyContext {
  report_id: string
  template: string
  plan: Plan
  scope: 'group' | 'person'
  member?: string
  content_mode?:boolean
  image_tier?:ImageTier
}
export interface CopyTask {
  id: string
  nodeId: string
  slotId: string
  member: string
  fingerprint: string
  existing: string
  fresh: boolean
  eligible: boolean
  label: string
  slot: CopySlot
  contentEvidence?:unknown[]
  facts: Record<string, unknown>
  templateContext: Record<string, string>
  writingStyle: {tone?: string; examples?: string[]; avoid?: string[]}
  recapOutline: {id: string; order: number; purpose: string; sources: string[]}[]
}
export interface CopyResult {
  id: string
  nodeId: string
  slotId: string
  member: string
  fingerprint: string
  text: string
}
export interface CopyNotice {id:string;kind:'adjusted'|'fallback';message:string}
export interface CopyMember {pid: string; name: string; messages: number; activityRank: number}
export interface BatchCopySelection {members: string[]; include_group: boolean; only_missing: boolean; completed: Record<string, string>; batch_members?:number; concurrency?:number; content_mode?:boolean; analyze_images?:boolean; image_limit?:number; image_tier?:ImageTier}
export const fetchCopyMembers = (context: CopyContext) => requestJSON<{members: CopyMember[]}>('/ai/members', {
  method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(context)
})
export const applyCopyResults = (context: CopyContext, copies: CopyResult[]) => requestJSON<{plan: Plan; applied:number; skipped:number}>('/ai/apply-copies', {
  method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({...context,copies})
})
export function estimateBatchCopies(context: CopyContext, config: Pick<AiProfile, 'aiBaseUrl' | 'aiModel' | 'costOptions'>, selection: BatchCopySelection) {
  return requestJSON<CostEstimate>('/ai/estimate', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({
    ...context,...selection,base_url:config.aiBaseUrl,model:config.aiModel,cost_options:config.costOptions
  })})
}
export function fetchCopySlots(context: CopyContext, config?: AiConnection) {
  return requestJSON<{ tasks: CopyTask[]; batchSize: number }>('/ai/slots', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({...context,...(config?{base_url:config.aiBaseUrl,model:config.aiModel}:{})})
  })
}
export function generateModuleCopies(context: CopyContext, tasks: string[], config: AiProfile, coveredTasks: string[] = [], runId?: string) {
  return requestJSON<{ copies: CopyResult[]; request: UsageRecord; notices?:CopyNotice[] }>('/ai/modules', {
    method: 'POST', headers: withKey({ 'Content-Type': 'application/json' }, config.apiKey),
    body: JSON.stringify({ ...context, tasks, covered_tasks: coveredTasks, run_id: runId, base_url: config.aiBaseUrl, model: config.aiModel, cost_options: config.costOptions, ...transport(config) })
  })
}

export interface BatchDraft extends CopyResult {label:string;minChars:number;maxChars:number;targetChars?:number;notice?:string}
export interface ImageSummary {referenced:number;missing:number;cached:number;new:number;omitted:number;limit:number;tier?:ImageTier;personalCandidates?:number;personalCovered?:number}
export interface ImageResult {
  index: number
  status: 'cached' | 'success' | 'queued' | 'running' | 'failed' | 'skipped' | 'uncertain' | 'unavailable'
  description?: string
  error?: string
  review?: 'edited' | 'redone'
  redoError?: string
  originalDescription?: string
}
export interface CostRange {low:number|null;high:number|null}
export interface BudgetPrediction {range:CostRange;textRange?:CostRange;imageRange?:CostRange&{requests:number;samples:number};currency:string;historySamples:number;cacheCoverage:number;createdAt?:string;pricing?:CostOptions}
export interface BudgetSpent {reference:number;reportedRequests:number;pricedRequests:number;unknownUsage:number;incompleteCache:number;image:number;copy:number;retry:number}
export interface JobBudget {currency:string;spent:BudgetSpent;otherCurrencies:Record<string,BudgetSpent>;remaining:BudgetPrediction;projected:CostRange;projectedText:CostRange;attempts:number;retries:number;comparison:{referenceWithinRange:boolean;referenceOnly:boolean;scope:'text'|'all'}|null}
export interface CopyJobEta {phase:'image'|'copy';phaseRemainingSeconds:number|null;remainingSeconds:number|null}
export interface CopyBatchProgress {number:number;status:string;slots:number;signal?:'waiting'|'connected'|'reasoning'|'output';elapsedSeconds?:number;idleSeconds?:number|null;preview?:string}
export interface CopyJob {id:string;status:'running'|'pausing'|'paused'|'completed';revision:number;members:string[];include_group:boolean;only_missing:boolean;error:string;copies:BatchDraft[];config:Record<string,unknown>;images:ImageSummary;totalRequests:number;completedRequests:number;totalSlots:number;completedSlots:number;activeRequests:number;failedRequests:number;imageCompleted:number;needsImageReview:boolean;phase:'image'|'copy';copyBatches:CopyBatchProgress[];uncertain:boolean;failedImages:number;warnings:string[];initialBudget?:BudgetPrediction|null;budget?:JobBudget|null;eta?:CopyJobEta|null;diagnostic?:Diagnostic|null}
export interface BatchPreview {batchCount:number;batchIndex:number;messages:unknown[];entries:{member:string;label:string;contentEvidence:unknown[]}[];images:ImageSummary;thumbnails:{url:string;cached:boolean}[];note:string}
function batchBody(context:CopyContext,config: Pick<AiProfile, 'aiBaseUrl' | 'aiModel' | 'costOptions'> | undefined,selection:BatchCopySelection){return {...context,...selection,base_url:config?.aiBaseUrl,model:config?.aiModel,cost_options:config?.costOptions}}
export const previewBatchCopies=(context:CopyContext,config:Parameters<typeof batchBody>[1],selection:BatchCopySelection,index=0)=>requestJSON<BatchPreview>('/ai/batch-preview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...batchBody(context,config,selection),batch_index:index})})
export const startCopyJob=(context:CopyContext,config:AiProfile,selection:BatchCopySelection)=>requestJSON<CopyJob>('/ai/jobs',{method:'POST',headers:withKey({'Content-Type':'application/json'},config.apiKey),body:JSON.stringify({...batchBody(context,config,selection),profile_id:config.id,review_images:selection.analyze_images,...transport(config)})})
export const latestCopyJob=(context:CopyContext)=>requestJSON<{job:CopyJob|null}>('/ai/jobs/latest?report_id='+encodeURIComponent(context.report_id)+'&template='+encodeURIComponent(context.template))
export const fetchCopyJob=(id:string,after=0)=>requestJSON<CopyJob>('/ai/jobs/'+encodeURIComponent(id)+'?after='+after)
export const fetchCopyJobImages = (id: string, signal: AbortSignal) =>
  requestJSON<{ images: ImageResult[] }>('/ai/jobs/'+encodeURIComponent(id)+'/images', { signal })
export const saveCopyJobImage = (id: string, index: number, action: 'edit' | 'restore', description?: string) =>
  requestJSON<{ ok: boolean }>(`/ai/jobs/${encodeURIComponent(id)}/images/${index}`, {
    method: 'PATCH', headers: {'Content-Type':'application/json'}, body: JSON.stringify({action, description}),
  })
export const pauseCopyJob=(id:string)=>requestJSON<CopyJob>('/ai/jobs/'+encodeURIComponent(id)+'/pause',{method:'POST'})
export function resumeCopyJob(id: string, config: AiProfile, concurrency: number, imageAction: {
  skip_images?: boolean; approve_images?: boolean; redo_image?: { index: number; feedback?: string }
} = {}) {
  return requestJSON<CopyJob>('/ai/jobs/'+encodeURIComponent(id)+'/resume', {
    method: 'POST', headers: withKey({'Content-Type':'application/json'}, config.apiKey),
    body: JSON.stringify({...imageAction, concurrency, cost_options:config.costOptions, ...transport(config),
      profile_id:config.id, base_url:config.aiBaseUrl, model:config.aiModel})
  })
}

export interface ManualPackage {id:string;batchCount:number;batchIndex:number;slots:number;imageCount:number;prompt:string;createdAt:string;mode:'batch'|'single';scope:'group'|'person';member:string}
export interface ManualImport {copies:BatchDraft[];imported:number;skipped:number;missing:number;notices:{id:string;message:string}[]}
export type ManualSelection=BatchCopySelection|{tasks:string[];content_mode:boolean;analyze_images?:boolean;image_limit?:number}
export const createManualPackage=(context:CopyContext,config:AiConnection|undefined,selection:ManualSelection)=>requestJSON<ManualPackage>('/ai/manual/packages',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...context,...selection,base_url:config?.aiBaseUrl,model:config?.aiModel})})
export const fetchManualPackage=(id:string,batch=0)=>requestJSON<ManualPackage>('/ai/manual/packages/'+encodeURIComponent(id)+'?batch='+batch)
export const latestManualPackage=(context:CopyContext,mode:'batch'|'single')=>requestJSON<{package:ManualPackage|null}>('/ai/manual/packages/latest?'+new URLSearchParams({report_id:context.report_id,template:context.template,mode,scope:context.scope,member:context.member||''}))
export const importManualCopies=(context:CopyContext,packageId:string,contents:string[])=>requestJSON<ManualImport>('/ai/manual/import',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...context,package_id:packageId,contents})})
export async function downloadManualPackage(id:string){
  const response=await fetchLocal('/api/ai/manual/packages/'+encodeURIComponent(id)+'/download')
  if(!response.ok)throw new Error(await readError(response))
  const url=URL.createObjectURL(await response.blob()),link=document.createElement('a')
  link.href=url;link.download='recap-prompts-'+id.slice(0,8)+'.zip';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000)
}

export interface CostOptions {
  rates: {input: number | null; output: number | null; cacheRead: number | null; cacheWrite: number | null}
  currency: string
  tokenizer: string
  cacheMode: string
  cacheReadRatio: number
  cacheWriteRatio: number
  outputTokenRatio: number
  outputFillRatio: number
  reasoningTokens: number
  source: string
}
export interface TokenUsage {input: number | null; output: number | null; cacheRead: number | null; cacheWrite: number | null; reasoning?: number | null; reported?: boolean}
export interface UsageRecord {
  id: string; analysisId: string; model: string; slots: number; createdAt: string; status: string
  scope?: string; template?: string; jobId?: string; runId?: string; unitId?: number; finishedAt?: string
  resourceId?: string; description?: string
  results?: {id: string; label: string; member: string; status: string; text?: string; message?: string}[]
  error?: string
  usage?: TokenUsage; pricing: CostOptions; durationSeconds?: number
  cost?: {total: number | null; baseline: number | null; currency: string}
}
export interface CostEstimate extends BudgetPrediction {
  requests: number; slots: number; skipped: number; members: number; tokens: TokenUsage
  cost: number | null; conservativeCost: number | null; currency: string
  historySamples: number; cacheSamples: number; cacheReadRatio: number; cacheWriteRatio: number
  lowerTokens:TokenUsage;conservativeTokens:TokenUsage
  batches: {method: string; encoding: string}[]; notes: string[]
  images?:ImageSummary;notesExtra?:string[]
  owners?: {member:string;slots:number;requests:number}[]
}
export interface UsageHistory {
  records: UsageRecord[]; totalRequests: number
  totals: Record<string, {requests: number; cost: number; baseline: number; incomplete: number; input: number; output: number; cacheRead: number; cacheWrite: number; missingUsage: number; missingCacheRead: number; missingCacheWrite: number}>
}
export const defaultCostOptions = (): CostOptions => ({rates: {input: null, output: null, cacheRead: null, cacheWrite: null}, currency:'USD', tokenizer:'auto', cacheMode:'history', cacheReadRatio:0, cacheWriteRatio:0, outputTokenRatio:1.5, outputFillRatio:.75, reasoningTokens:0, source:'custom'})
export const defaultBaseUrl = 'https://api.openai.com/v1'
export const defaultAiModel = 'gpt-4o-mini'

export function costProfileKey(config: AiConnection) {
  return JSON.stringify([(config.aiBaseUrl.trim() || defaultBaseUrl).replace(/\/+$/, ''), config.aiModel.trim() || defaultAiModel])
}

export function matchesCopyJobProfile(config: Record<string, unknown>, profile: AiProfile) {
  if (config.profile_id && config.profile_id !== profile.id) return false
  if (typeof config.base_url !== 'string' || typeof config.model !== 'string') return false
  return costProfileKey({aiBaseUrl: config.base_url, aiModel: config.model}) === costProfileKey(profile)
}

export function estimateCopies(context: CopyContext, config: Pick<AiProfile, 'aiBaseUrl' | 'aiModel' | 'costOptions'>, tasks: string[], allMembers = false) {
  return requestJSON<CostEstimate>('/ai/estimate', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({
    ...context, tasks: allMembers ? undefined : tasks, all_members:allMembers, only_missing:allMembers,
    base_url:config.aiBaseUrl, model:config.aiModel, cost_options:config.costOptions
  })})
}
export function fetchUsage(reportId?: string, offset = 0) {
  const query = new URLSearchParams({offset: String(offset)})
  if (reportId) query.set('report_id', reportId)
  return requestJSON<UsageHistory>('/ai/usage?' + query)
}
export function money(value: number | null | undefined, currency = 'USD') {
  return value == null ? '未确定' : `${currency} ${value.toLocaleString('en-US', {minimumFractionDigits:6, maximumFractionDigits:8})}`
}
export function moneyRange(value:CostRange|null|undefined,currency='USD'){
  if(value?.low==null||value.high==null)return '待校准'
  const digits=value.high>0?Math.max(2,Math.min(8,1-Math.floor(Math.log10(value.high)))):2
  const scale=10**digits
  const low=Math.floor(value.low*scale+1e-9)/scale,high=Math.ceil(value.high*scale-1e-9)/scale
  const format=(n:number)=>n.toLocaleString('en-US',{minimumFractionDigits:digits,maximumFractionDigits:digits})
  return `${currency} ${format(low)}${low===high?'':'–'+format(high)}`
}
