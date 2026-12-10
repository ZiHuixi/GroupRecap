<script setup lang="ts">
import DiagnosticCard from '../DiagnosticCard.vue'
import {computed,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {fetchCopyMembers,fetchCopySlots,estimateBatchCopies,moneyRange,startCopyJob,latestCopyJob,fetchCopyJob,pauseCopyJob,resumeCopyJob,previewBatchCopies,
  type AiProfile,type CopyContext,type CopyMember,type CopyResult,type CostEstimate,type CopyJob,type BatchPreview} from '../../api/ai'
import {aiProfileLabel,imageTier,savedCopyJobProfile,settings} from '../../store'
import {IMAGE_TIERS,IMAGE_TIER_DESCRIPTIONS,IMAGE_TIER_NOTE,type CopyBatchProgress,type ImageTier} from '../../api/ai'
import AiUsage from './AiUsage.vue'
import AiCopyManual from './AiCopyManual.vue'
import AiJobBudget from './AiJobBudget.vue'
import AiImageResults from './AiImageResults.vue'
import WorkspaceIcon from '../WorkspaceIcon.vue'
import {copyRepetition} from '../../api/aiCopyQuality'
import {duration} from '../../lib/format'

const props=defineProps<{context:CopyContext;profile?:AiProfile;external?:boolean;applyCopies:(rows:CopyResult[])=>Promise<void>}>()
const emit=defineEmits<{(event:'busy',value:boolean):void;(event:'close'):void;(event:'job-profile',config:Record<string,unknown>,explicit?:boolean):void;(event:'profile-lock',locked:boolean):void;(event:'imported'):void}>()
type Draft=CopyResult&{label:string;minChars:number;maxChars:number;targetChars?:number;notice?:string}
type Stage = 'setup' | 'images' | 'run' | 'review'
const stages = [
  { id: 'setup', label: '准备生成', icon: 'settings' },
  { id: 'images', label: '识图确认', icon: 'media' },
  { id: 'run', label: '生成文案', icon: 'progress' },
  { id: 'review', label: '检查并采用', icon: 'editor' },
] as const
const stage = ref<Stage>('setup')
const scrollArea = ref<HTMLElement>()
const members=ref<CopyMember[]>([]),selected=ref<string[]>([]),includeGroup=ref(true),onlyMissing=ref(true)
const loading=ref(true),submitting=ref(false),pausing=ref(false),applying=ref(false),job=ref<CopyJob|null>(null)
const contentMode=ref(true),analyzeImages=ref(true),imageLimit=ref(100),batchMembers=ref(3),concurrency=ref(3)
const selectedImageTier = ref<ImageTier>(settings.aiImageTier)
const preview=ref<BatchPreview|null>(null),previewLoading=ref(false)
const previewError = ref('')
const imageResultsOpen = ref(false)
const imageReviewBusy = ref(false)
const busy=computed(()=>submitting.value||job.value?.status==='running'||job.value?.status==='pausing')
watch(busy, locked => emit('profile-lock', locked))
const progressTitle=computed(()=>{
  const j=job.value
  if (submitting.value) return '正在准备任务'
  if (stage.value === 'images' && j?.phase === 'copy') return '识图已完成'
  if (j?.status === 'completed') return completeDrafts.value.length ? '文案已生成' : '任务已完成'
  if (j?.needsImageReview) return '请确认识图结果'
  if (j?.status === 'paused') return '任务已暂停'
  if (j?.status === 'pausing') return '正在等待在途请求结束'
  return identifyingImages.value ? '正在识图' : '正在生成文案'
})
const identifyingImages = computed(() => job.value?.phase === 'image')
const activeBatches = computed(() => job.value?.copyBatches.filter(batch => batch.status === 'running') ?? [])
const queuedBatches = computed(() => job.value?.copyBatches.filter(batch => batch.status === 'queued').length ?? 0)
const copySignals: Record<NonNullable<CopyBatchProgress['signal']>, string> = {
  waiting: '等候接口响应', connected: '已连接，等待输出', reasoning: '已收到推理信号', output: '正在接收文案',
}
const remainingTime = computed(() => {
  const eta = job.value?.eta
  if (job.value?.status !== 'running' || !eta) return ''
  if (eta.remainingSeconds != null) return `预计还需 ${duration(eta.remainingSeconds)}`
  if (eta.phaseRemainingSeconds != null) return `本阶段预计还需 ${duration(eta.phaseRemainingSeconds)}`
  return '正在估算剩余时间…'
})
const originalProfile = computed(() => job.value ? savedCopyJobProfile(job.value.config) : undefined)
const usingOriginalProfile = computed(() => !!props.profile && originalProfile.value?.id === props.profile.id)
const progressHint=computed(()=>{
  const j=job.value
  if (j?.status === 'pausing') return '正在保存已返回的结果，剩余批次可在暂停后继续。'
  if (j?.needsImageReview) return '确认后，文案会使用当前显示的描述。'
  if (j?.status === 'paused' && !canResume.value) return '选择原模型配置并恢复任务范围后，可以继续剩余批次。'
  if (j?.status === 'paused') return '已完成结果已保留。继续时会重试失败和未完成的批次。'
  if (j?.status === 'completed') return completeDrafts.value.length ? '草稿已保存，可按成员检查并采用。' : '本次任务没有待检查的草稿。'
  return '离开工作台后任务仍会运行。退出程序会暂停任务。'
})
let pollTimer:ReturnType<typeof setTimeout>|undefined,cursor=0,savedJobId='',dismissedJob=''
const error=ref(''),message=ref(''),storageError=ref(''),query=ref(''),topN=ref(20)
const drafts=ref<Record<string,Draft>>({}),reviewOwner=ref(''),reviewLoading=ref(false)
const excludedDrafts = ref<string[]>([])
const adoptedDrafts = ref<Record<string, string>>({})
const reviewIssuesOnly = ref(false)
const reviewQuery = ref('')
const estimate=ref<CostEstimate|null>(null),estimating=ref(false),estimateError=ref('')
const usageRevision=ref(0)
let estimateTimer:ReturnType<typeof setTimeout>|undefined,estimateRevision=0,previewRevision=0,alive=true,reviewRevision=0
const checkpointKey='groupreport.ai-batch.'+props.context.report_id+'.'+props.context.template
const canEstimate = computed(() => settings.aiEnabled && !!props.profile?.aiModel.trim())
const ready = computed(() => canEstimate.value && !!props.profile?.apiKey.trim())
const jobProfileLabel = computed(() => {
  const config = job.value?.config
  if (!config) return ''
  const profile = originalProfile.value
  return profile ? aiProfileLabel(profile) : String(config.model || '')
})
const selectedMembers=computed(()=>{const set=new Set(selected.value);return members.value.filter(m=>set.has(m.pid))})
const filteredMembers=computed(()=>members.value.filter(m=>!query.value.trim()||m.name.toLocaleLowerCase().includes(query.value.trim().toLocaleLowerCase())))
const owners=computed(()=>[...(includeGroup.value?['']:[]),...selectedMembers.value.map(m=>m.pid)])
const completed=computed(()=>Object.fromEntries(Object.values(drafts.value).map(d=>[d.id,d.fingerprint])))
const name=(pid:string)=>pid?(members.value.find(m=>m.pid===pid)?.name||'成员'):'群聊 Recap'
const draftsByOwner = computed(() => {
  const grouped = new Map<string, Draft[]>()
  for (const draft of Object.values(drafts.value)) {
    const rows = grouped.get(draft.member)
    if (rows) rows.push(draft)
    else grouped.set(draft.member, [draft])
  }
  return grouped
})
const completeDrafts = computed(() => Object.values(drafts.value))
const reviewOwners = computed(() => ['', ...members.value.map(member => member.pid)].filter(pid => draftsByOwner.value.has(pid)))
const visibleReviewOwners = computed(() => {
  const query = reviewQuery.value.trim().toLocaleLowerCase()
  return reviewOwners.value.filter(pid => name(pid).toLocaleLowerCase().includes(query))
})
const ownerDrafts=(pid:string)=>draftsByOwner.value.get(pid) ?? []
const reviewRows=computed(()=>ownerDrafts(reviewOwner.value))
const repetition=computed(()=>copyRepetition(reviewRows.value.map(d=>({id:d.id,text:d.text}))))
const valid=(d:Draft)=>!d.text.trim()||(Array.from(d.text.trim()).length>=d.minChars&&Array.from(d.text.trim()).length<=d.maxChars)
const applicable = computed(() => completeDrafts.value.filter(valid))
const selectedForApply = computed(() => {
  const excluded = new Set(excludedDrafts.value)
  return applicable.value.filter(draft => !excluded.has(draft.id))
})
const reviewIssue = (draft: Draft) => !valid(draft) || !!draft.notice || !!repetition.value[draft.id]
const visibleReviewRows = computed(() => reviewIssuesOnly.value ? reviewRows.value.filter(reviewIssue) : reviewRows.value)
const ownerStatus = (pid: string) => {
  const rows = ownerDrafts(pid)
  const invalid = rows.filter(draft => !valid(draft)).length
  return invalid ? `${rows.length} 处 · ${invalid} 处需修改` : `${rows.length} 处草稿`
}
const primaryError = computed(() => (error.value || job.value?.error || '').split('\n')[0])
const errorDetail = computed(() => (error.value || job.value?.error || '').split('\n').slice(1).join('\n'))
const costInterval = computed(() => estimate.value?.range.low == null ? estimate.value?.textRange : estimate.value?.range)
const estimatedImageStage = computed(() => !!(estimate.value?.images?.new || estimate.value?.images?.cached))
const selection=()=>({members:selectedMembers.value.map(m=>m.pid),include_group:includeGroup.value,only_missing:onlyMissing.value,completed:completed.value,
  content_mode:contentMode.value,analyze_images:contentMode.value&&analyzeImages.value,image_limit:Number(imageLimit.value),image_tier:selectedImageTier.value,batch_members:Number(batchMembers.value),concurrency:Number(concurrency.value)})
const manualSelection=computed(selection)
function importManual(rows: Draft[]) {
  for (const row of rows) drafts.value[row.id] = row
  persist()
  message.value = '外部 AI 文案已导入草稿。'
  showStage('review')
  emit('imported')
}
const canResume=computed(()=>{
  const j=job.value
  if(!j||j.status!=='paused'||!usingOriginalProfile.value)return false
  const c=j.config,s=selection()
  return JSON.stringify(j.members)===JSON.stringify(s.members)&&j.include_group===s.include_group&&j.only_missing===s.only_missing&&
    ['content_mode','analyze_images','image_limit','batch_members'].every(k=>c[k]===(s as Record<string,unknown>)[k]) &&
    (!c.image_tier || c.image_tier === s.image_tier)
})
const canGenerate = computed(() => !loading.value && !busy.value && !applying.value && ready.value &&
  !imageReviewBusy.value && owners.value.length > 0 && (canResume.value || (!estimating.value && estimate.value?.slots !== 0)))

function showStage(next: Stage) {
  if (stage.value === next) return
  stage.value = next
  if (next !== 'images') {
    imageResultsOpen.value = false
    imageReviewBusy.value = false
  }
  if (scrollArea.value) scrollArea.value.scrollTop = 0
  if (next === 'review') {
    const owner = reviewOwners.value.includes(reviewOwner.value) ? reviewOwner.value : reviewOwners.value[0]
    if (owner !== undefined) void inspect(owner)
  }
}

function toggleDraft(id: string, checked: boolean) {
  excludedDrafts.value = checked ? excludedDrafts.value.filter(key => key !== id) : [...excludedDrafts.value, id]
  persist()
}

function selectAllDrafts(checked: boolean) {
  excludedDrafts.value = checked ? [] : completeDrafts.value.map(draft => draft.id)
  persist()
}
function chooseTop(){selected.value=members.value.slice(0,Math.max(0,Math.min(members.value.length,Math.floor(Number(topN.value)||0)))).map(m=>m.pid)}
function chooseAll(){selected.value=members.value.map(m=>m.pid);topN.value=members.value.length}
function toggle(pid:string){selected.value=selected.value.includes(pid)?selected.value.filter(p=>p!==pid):[...selected.value,pid]}
function persist(){
  if(loading.value)return
  try {
    localStorage.setItem(checkpointKey, JSON.stringify({
      version: 1, selected: selected.value, includeGroup: includeGroup.value, onlyMissing: onlyMissing.value,
      imageTier: selectedImageTier.value,
      topN: topN.value, contentMode: contentMode.value, analyzeImages: analyzeImages.value, imageLimit: imageLimit.value,
      batchMembers: batchMembers.value, concurrency: concurrency.value, drafts: drafts.value,
      excludedDrafts: excludedDrafts.value, adoptedDrafts: adoptedDrafts.value, jobId: job.value?.id || savedJobId,
      cursor, dismissedJob,
    }))
    storageError.value = ''
  }
  catch{storageError.value='浏览器草稿空间不足。服务端保留已完成结果；手动修改请及时采用。'}
}
function restore(){
  try{
    const saved=JSON.parse(localStorage.getItem(checkpointKey)||'null')
    if(saved?.version!==1)return false
    const roster=new Set(members.value.map(m=>m.pid))
    selected.value=Array.isArray(saved.selected)?saved.selected.filter((p:unknown)=>typeof p==='string'&&roster.has(p)):[]
    includeGroup.value=saved.includeGroup===true;onlyMissing.value=saved.onlyMissing!==false;topN.value=Number(saved.topN)||20
    contentMode.value=saved.contentMode!==false;analyzeImages.value=saved.analyzeImages!==false
    selectedImageTier.value = saved.imageTier ? imageTier(saved.imageTier) : settings.aiImageTier
    imageLimit.value=Math.max(0,Math.min(100,Number(saved.imageTier ? saved.imageLimit ?? 100 : 100)));batchMembers.value=Math.max(1,Math.min(4,Number(saved.batchMembers)||3));concurrency.value=Math.max(1,Math.min(6,Number(saved.concurrency)||3))
    savedJobId=typeof saved.jobId==='string'?saved.jobId:'';dismissedJob=typeof saved.dismissedJob==='string'?saved.dismissedJob:'';cursor=Number(saved.cursor)||0
    if(saved.drafts&&typeof saved.drafts==='object'){
      for(const d of Object.values(saved.drafts) as Draft[]){
        if(d&&typeof d.id==='string'&&typeof d.member==='string'&&(!d.member||roster.has(d.member))&&typeof d.text==='string'&&d.text.length<=600&&typeof d.fingerprint==='string'&&d.fingerprint.length===64&&typeof d.nodeId==='string'&&typeof d.slotId==='string'&&typeof d.label==='string'&&Number.isFinite(d.minChars)&&Number.isFinite(d.maxChars))drafts.value[d.id]=d
      }
    }
    if (Array.isArray(saved.excludedDrafts)) excludedDrafts.value = saved.excludedDrafts.filter((id: unknown) => typeof id === 'string' && drafts.value[id])
    if (saved.adoptedDrafts && typeof saved.adoptedDrafts === 'object') {
      adoptedDrafts.value = Object.fromEntries(Object.entries(saved.adoptedDrafts).filter(([, value]) => typeof value === 'string' && value.length === 64)) as Record<string, string>
    }
    return true
  }catch{return false}
}
function restoreJobSetup(saved: CopyJob, explicit = false) {
  selected.value = [...saved.members]
  includeGroup.value = saved.include_group
  onlyMissing.value = saved.only_missing
  contentMode.value = saved.config.content_mode === true
  analyzeImages.value = saved.config.analyze_images === true
  imageLimit.value = saved.status === 'completed' ? 100 : Number(saved.config.image_limit ?? 20)
  selectedImageTier.value = saved.status !== 'completed' && saved.config.image_tier ? imageTier(saved.config.image_tier) : settings.aiImageTier
  batchMembers.value = Number(saved.config.batch_members ?? 3)
  concurrency.value = Number(saved.config.concurrency ?? 3)
  if (saved.status !== 'completed') emit('job-profile', saved.config, explicit)
}

async function load(){
  try {
    const result = await fetchCopyMembers(props.context)
    if (!alive) return
    members.value = result.members
    if(!restore()){includeGroup.value=props.context.scope==='group';chooseTop()}
    const latest=(await latestCopyJob(props.context)).job
    if (!alive) return
    if (latest && latest.id !== dismissedJob) {
      restoreJobSetup(latest)
      receive(latest, true)
      pollSoon()
    } else if (completeDrafts.value.length) {
      showStage('review')
    }
  } catch (cause) {
    if (alive) error.value = cause instanceof Error ? cause.message : String(cause)
  } finally {
    if (alive) { loading.value = false; persist(); scheduleEstimate() }
  }
}
function scheduleEstimate(){
  clearTimeout(estimateTimer);const revision=++estimateRevision
  estimate.value=null;estimateError.value='';estimating.value=false
  const config = props.profile
  if(!config||!canEstimate.value||loading.value||busy.value||!owners.value.length)return
  estimating.value=true
  estimateTimer=setTimeout(async()=>{
    try{const result=await estimateBatchCopies(props.context,config,selection())
      if(alive&&revision===estimateRevision)estimate.value=result
    }catch(e){if(alive&&revision===estimateRevision)estimateError.value=e instanceof Error?e.message:String(e)}
    finally{if(alive&&revision===estimateRevision)estimating.value=false}
  },400)
}
function receive(result:CopyJob,initial=false){
  const previousPhase = job.value?.phase
  const changedJob = result.id !== job.value?.id
  if (result.id !== savedJobId) {
    adoptedDrafts.value = {}
    imageResultsOpen.value = false
  }
  for (const row of result.copies) {
    if (adoptedDrafts.value[row.id] === row.fingerprint || (initial && result.id === savedJobId && drafts.value[row.id])) continue
    drafts.value[row.id] = row
  }
  const previous=job.value?.status
  const previousRevision=job.value?.revision
  if(result.status==='paused')concurrency.value=Number(result.config.concurrency??3)
  job.value=result;cursor=result.revision;savedJobId=result.id;error.value='';persist()
  if(previous!==result.status||previousRevision!==result.revision) usageRevision.value++
  if(previous!==result.status) scheduleEstimate()
  const progressStage = result.phase === 'image' ? 'images' : 'run'
  if (initial || submitting.value || (['images','run'].includes(stage.value) && (changedJob || previousPhase !== result.phase))) showStage(progressStage)
  if (result.needsImageReview && stage.value === 'images') imageResultsOpen.value = true
}
function pollSoon() {
  clearTimeout(pollTimer)
  const current = job.value
  if (!alive || pausing.value || !current || !['running', 'pausing'].includes(current.status)) return
  pollTimer = setTimeout(async () => {
    try {
      const result = await fetchCopyJob(current.id, cursor)
      if (alive && job.value === current && !pausing.value) receive(result)
    } catch (cause) {
      if (alive && job.value === current) error.value = '读取进度失败：' + (cause instanceof Error ? cause.message : String(cause))
    } finally { pollSoon() }
  }, 1000)
}
async function showPreview(index = 0) {
  const revision = ++previewRevision
  previewLoading.value = true
  previewError.value = ''
  try {
    const result = await previewBatchCopies(props.context, props.profile, selection(), index)
    if (alive && revision === previewRevision) preview.value = result
  } catch (errorValue) {
    if (alive && revision === previewRevision) previewError.value = errorValue instanceof Error ? errorValue.message : String(errorValue)
  } finally {
    if (revision === previewRevision) previewLoading.value = false
  }
}
async function generate(skipImages=false){const config = props.profile
  if(!config||!canGenerate.value||(skipImages&&!canResume.value))return
  const current = canResume.value ? job.value : null
  const requested = selection()
  submitting.value=true;error.value='';message.value='';estimateRevision++;clearTimeout(estimateTimer);estimating.value=false
  if (current) showStage(current.phase === 'image' ? 'images' : 'run')
  else if (estimate.value || !requested.analyze_images) showStage(estimatedImageStage.value ? 'images' : 'run')
  try {
    const result = current
      ? await resumeCopyJob(current.id, config, Number(concurrency.value), {skip_images: skipImages, approve_images: current.needsImageReview})
      : await startCopyJob(props.context, config, requested)
    if (alive) { receive(result); pollSoon() }
  } catch (cause) {
    if (alive) error.value = cause instanceof Error ? cause.message : String(cause)
  } finally {
    if (alive) { submitting.value = false; scheduleEstimate() }
  }
}
async function redoImage(index: number, feedback?: string) {
  const current = job.value, config = props.profile
  if (!current?.needsImageReview || !config || !ready.value || !canResume.value) throw new Error('请恢复本次任务的模型配置')
  const result = await resumeCopyJob(current.id, config, Number(concurrency.value), {redo_image: {index, feedback}})
  if (alive && job.value?.id === current.id) {
    receive(result)
    pollSoon()
  }
}
async function pause() {
  if (!job.value || pausing.value) return
  pausing.value = true
  try {
    const result = await pauseCopyJob(job.value.id)
    if (alive) receive(result)
  } catch (cause) { if (alive) error.value = cause instanceof Error ? cause.message : String(cause) }
  finally { pausing.value = false; pollSoon() }
}
async function inspect(owner:string){
  reviewOwner.value=owner;const revision=++reviewRevision;reviewLoading.value=true
  try{
    const result=await fetchCopySlots({...props.context,scope:owner?'person':'group',member:owner||undefined})
    if(!alive||revision!==reviewRevision)return
    const tasks=new Map(result.tasks.map(t=>[t.id,t]))
    for(const d of ownerDrafts(owner))if(tasks.get(d.id)?.fingerprint!==d.fingerprint)delete drafts.value[d.id]
  }catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{if(revision===reviewRevision)reviewLoading.value=false}
}
async function apply(){
  if(busy.value||applying.value||reviewLoading.value||!selectedForApply.value.length)return
  applying.value=true;emit('busy',true);error.value=''
  try{
    const rows=selectedForApply.value.map(({id,nodeId,slotId,member,fingerprint,text})=>({id,nodeId,slotId,member,fingerprint,text:text.trim()}))
    await props.applyCopies(rows)
    for(const row of rows){
      delete drafts.value[row.id]
      if (job.value) adoptedDrafts.value[row.id] = row.fingerprint
    }
    if(job.value?.status==='completed'&&!completeDrafts.value.length)dismissedJob=job.value.id
    persist();emit('close')
  }catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{applying.value=false;emit('busy',false)}
}
function clearDrafts(){
  if(job.value)dismissedJob=job.value.id
  job.value=null;savedJobId='';cursor=0;drafts.value={};excludedDrafts.value=[];adoptedDrafts.value={}
  error.value='';message.value='本次草稿已清空。';persist();showStage('setup')
}
watch(()=>[selected.value,includeGroup.value,onlyMissing.value,contentMode.value,analyzeImages.value,imageLimit.value,selectedImageTier.value,batchMembers.value,concurrency.value,canEstimate.value,props.profile,completed.value],()=>{persist()
  previewRevision++
  previewLoading.value = false
  preview.value = null
  previewError.value = ''
  scheduleEstimate()},{deep:true})
watch(drafts,persist,{deep:true})
onMounted(load)
onBeforeUnmount(()=>{emit('profile-lock',false);alive=false;clearTimeout(pollTimer);reviewRevision++;estimateRevision++;clearTimeout(estimateTimer);persist()})
</script>

<template>
  <div class="batch-body">
    <nav v-if="!external" class="batch-stages" aria-label="批量文案流程">
      <button v-for="step in stages" :key="step.id" type="button" class="stage-button"
        :aria-current="stage === step.id ? 'step' : undefined"
        :disabled="submitting || applying || imageReviewBusy || (step.id === 'run' && (!job || identifyingImages) && stage !== 'run') || (step.id === 'images' && !job?.images.referenced) || (step.id === 'review' && !completeDrafts.length)"
        @click="showStage(step.id)">
        <span class="stage-icon"><WorkspaceIcon :name="step.icon" :size="17" /></span>
        <strong>{{ step.label }}</strong>
        <span v-if="step.id === (identifyingImages ? 'images' : 'run') && job?.status === 'running'" class="stage-running" aria-label="任务运行中"></span>
        <small v-if="step.id === 'review' && completeDrafts.length" class="stage-count num" aria-hidden="true">{{ completeDrafts.length }}</small>
      </button>
    </nav>

    <div ref="scrollArea" class="batch-scroll">
      <DiagnosticCard v-if="job?.diagnostic" :diagnostic="job.diagnostic" />
      <div v-if="primaryError && (stage !== 'setup' || error)" class="desk-alert batch-alert" role="alert">
        <strong>{{ primaryError }}</strong>
        <details v-if="errorDetail">
          <summary>查看失败详情</summary>
          <p class="batch-diagnostic">{{ errorDetail }}</p>
        </details>
      </div>
      <p v-if="storageError" class="desk-alert batch-alert" role="alert">{{ storageError }}</p>
      <p v-if="message" class="batch-message" role="status">{{ message }}</p>

      <div v-show="external || stage === 'setup'" class="batch-setup">
        <div class="batch-stack">
          <section class="batch-card" aria-labelledby="batch-scope-heading">
            <div class="batch-section-head">
              <h2 id="batch-scope-heading">生成范围</h2>
              <span class="pill num">已选 {{ selected.length }} / {{ members.length }} 人</span>
            </div>
            <div class="scope-switches">
              <label class="batch-option">
                <input v-model="includeGroup" type="checkbox" :disabled="busy || applying">
                <span><strong>群聊报告</strong><small>一并生成群聊文案</small></span>
              </label>
              <label class="batch-option">
                <input v-model="onlyMissing" type="checkbox" :disabled="busy || applying">
                <span><strong>只补齐缺失或过期文案</strong><small>已有的有效文案会跳过</small></span>
              </label>
            </div>
            <div class="batch-section-head roster-head"><h3>个人报告</h3></div>
            <div class="batch-actions member-actions">
              <button v-for="n in [10,20,50]" :key="n" class="btn btn-sm" :disabled="loading || busy || applying"
                @click="topN=n;chooseTop()">前 {{ n }} 人</button>
              <label class="batch-number">前 <input v-model="topN" aria-label="最活跃人数" type="number"
                min="0" :max="members.length" :disabled="busy || applying"> 人</label>
              <button class="btn btn-sm" :disabled="loading || busy || applying" @click="chooseTop">选定</button>
              <button class="btn btn-sm btn-ghost" :disabled="loading || busy || applying" @click="chooseAll">全选成员</button>
              <button class="btn btn-sm btn-ghost" :disabled="busy || applying || !selected.length" @click="selected=[]">清空成员</button>
            </div>
            <div class="member-search">
              <WorkspaceIcon name="search" :size="17" />
              <input v-model="query" class="input" type="search" aria-label="搜索批量成员" placeholder="搜索成员昵称">
            </div>
            <div class="batch-roster" aria-label="批量成员名单">
              <p v-if="loading" class="batch-empty" role="status">正在读取成员…</p>
              <label v-for="member in filteredMembers" :key="member.pid">
                <input type="checkbox" :checked="selected.includes(member.pid)" :disabled="busy || applying" @change="toggle(member.pid)">
                <span class="batch-rank num">{{ member.activityRank }}</span>
                <span class="batch-member-name" :title="member.name">{{ member.name }}</span>
                <small class="num">{{ member.messages.toLocaleString() }} 条</small>
              </label>
              <p v-if="!loading && !filteredMembers.length" class="batch-empty">{{ query.trim() ? '没有匹配的成员。' : '没有可选成员。' }}</p>
            </div>
          </section>
        </div>
        <div class="batch-stack batch-setup-side">
          <aside v-if="!external" class="batch-summary batch-card" aria-labelledby="batch-summary-heading">
            <div class="batch-section-head">
              <h2 id="batch-summary-heading">任务摘要</h2>
              <p class="summary-scope">{{ includeGroup ? '群聊报告' : selected.length ? '仅个人报告' : '尚未选择报告' }}<span v-if="selected.length"> · {{ selected.length }} 位成员</span></p>
            </div>
            <dl class="summary-metrics">
              <div><dt>待生成文案</dt><dd>{{ estimate?.slots ?? '—' }}<small v-if="estimate"> 处</small></dd></div>
              <div><dt>文案请求</dt><dd>{{ estimate?.requests ?? '—' }}<small v-if="estimate"> 批</small></dd></div>
              <div><dt>新增识图</dt><dd>{{ estimate ? (estimate.images?.new ?? 0) : '—' }}<small v-if="estimate"> 张</small></dd></div>
            </dl>
            <div class="summary-cost">
              <div v-if="estimate" class="summary-price num">预计费用 {{ moneyRange(costInterval,estimate.currency) }}</div>
              <p v-if="estimating" role="status" class="muted">正在计算文案数量和费用…</p>
              <p v-else-if="estimateError" role="alert" class="batch-error">{{ estimateError }}</p>
              <p v-else-if="!owners.length" class="muted">请选择生成范围。</p>
              <p v-else-if="!canEstimate" class="muted">启用 AI 并选择模型后可估算费用。</p>
              <p v-if="estimate && estimate.range.low == null && estimate.textRange?.low != null" class="muted tiny">当前区间仅含文案费用。</p>
              <p v-if="estimate?.cost == null && estimate" class="muted tiny">模型缺少价格，可前往设置填写。</p>
              <RouterLink v-if="ready && estimate && estimate.cost == null" to="/settings?section=copy">配置模型价格</RouterLink>
            </div>
            <details v-if="estimate" class="desk-details">
              <summary>用量和估算依据</summary>
              <p>跳过 {{ estimate.skipped }} 处。输入 {{ estimate.lowerTokens.input?.toLocaleString() }}–{{ estimate.conservativeTokens.input?.toLocaleString() }} tokens，输出（含推理）{{ estimate.lowerTokens.output?.toLocaleString() }}–{{ estimate.conservativeTokens.output?.toLocaleString() }} tokens。</p>
              <p v-if="estimate.images && contentMode && analyzeImages">复用缓存 {{ estimate.images.cached }} 张 · 缺少素材 {{ estimate.images.missing }} 张 · 超出上限 {{ estimate.images.omitted }} 张。</p>
              <p>近期相似请求 {{ estimate.historySamples }} 次 · 缓存字段覆盖 {{ (estimate.cacheCoverage*100).toFixed(0) }}%。实际费用以服务商账单为准。</p>
              <p v-if="estimate.imageRange?.requests">新增识图预计 {{ moneyRange(estimate.imageRange,estimate.currency) }}（{{ estimate.imageRange.samples }} 次样本）。</p>
              <p v-for="note in estimate.notesExtra || []" :key="note" class="batch-quality">{{ note }}</p>
            </details>
          </aside>
          <section class="batch-card batch-content" aria-labelledby="batch-content-heading">
            <div class="batch-section-head">
              <h2 id="batch-content-heading">发送内容</h2>
              <button v-if="ready" class="btn btn-sm" :disabled="loading || busy || previewLoading || !owners.length"
                @click="showPreview()">{{ previewLoading ? '正在准备预览…' : '预览将发送的内容' }}</button>
            </div>
            <div class="scope-switches">
              <label class="batch-option">
                <input v-model="contentMode" type="checkbox" :disabled="busy || applying">
                <span><strong>联动聊天内容</strong><small>词语、梗和复读原句节选</small></span>
              </label>
              <label class="batch-option" :class="{ 'option-unavailable': !contentMode }">
                <input v-model="analyzeImages" type="checkbox" :disabled="busy || applying || !contentMode">
                <span><strong>使用已获取的图片和表情包</strong><small>确认识图结果后生成文案</small></span>
              </label>
            </div>
            <div v-if="contentMode && analyzeImages" class="image-tier">
              <label class="batch-number">识图档位
                <select v-model="selectedImageTier" aria-describedby="batch-image-tier-help" :disabled="busy || applying">
                  <option v-for="(label,tier) in IMAGE_TIERS" :key="tier" :value="tier">{{ label }}</option>
                </select>
              </label>
              <div id="batch-image-tier-help" class="image-tier-help muted tiny">
                <p v-for="(label,tier) in IMAGE_TIERS" :key="tier"><strong>{{ label }}</strong> {{ IMAGE_TIER_DESCRIPTIONS[tier] }}</p>
                <p>{{ IMAGE_TIER_NOTE }}</p>
              </div>
            </div>
            <p v-if="estimate?.images?.tier" class="muted tiny">入选成员首选图片预计覆盖 {{ estimate.images.personalCovered }} / {{ estimate.images.personalCandidates }} 人<span v-if="estimate.images.omitted"> · {{ estimate.images.omitted }} 张超出费用上限</span></p>
            <p v-if="contentMode" class="desk-note privacy-hint"><WorkspaceIcon name="info" :size="16" />发送前会过滤昵称、账号、链接和提及。原文节选仍可能含有可识别的信息。</p>
            <p v-else class="muted tiny">当前仅发送统计数据。</p>
            <details class="desk-details batch-advanced">
              <summary>高级批次设置</summary>
              <div class="batch-actions">
                <label class="batch-number">新增识图费用上限 <input v-model="imageLimit" aria-label="新增识图上限" type="number"
                  min="0" max="100" :disabled="busy || applying || !contentMode || !analyzeImages"> 张</label>
                <label class="batch-number">每批成员数
                  <select v-model="batchMembers" aria-label="每批成员数" :disabled="busy || applying">
                    <option v-for="n in [1,2,3,4]" :key="n" :value="n">{{ n }} 人</option>
                  </select>
                </label>
                <label v-if="ready" class="batch-number">并发数
                  <select v-model="concurrency" aria-label="生成并发数" :disabled="busy || applying">
                    <option v-for="n in [1,2,3,4,5,6]" :key="n" :value="n">{{ n }}</option>
                  </select>
                </label>
              </div>
              <p class="muted tiny">重写已有文案时，取消「只补齐」并清空本次草稿。</p>
            </details>
            <p v-if="previewError" class="desk-alert" role="alert">{{ previewError }}</p>
            <div v-if="preview" class="batch-preview">
              <div class="batch-section-head">
                <h3>请求预览<span v-if="preview.batchCount"> · 第 {{ preview.batchIndex + 1 }} / {{ preview.batchCount }} 批</span></h3>
                <div v-if="preview.batchCount > 1" class="batch-actions">
                  <button class="btn btn-sm" :disabled="busy || previewLoading || preview.batchIndex === 0" @click="showPreview(preview.batchIndex - 1)">上一批</button>
                  <button class="btn btn-sm" :disabled="busy || previewLoading || preview.batchIndex + 1 >= preview.batchCount" @click="showPreview(preview.batchIndex + 1)">下一批</button>
                </div>
              </div>
              <p v-if="!preview.batchCount" class="muted">当前范围没有待生成的批次。</p>
              <template v-else>
                <p class="muted tiny">{{ preview.note }}</p>
                <div v-if="preview.thumbnails.length" class="batch-thumbnails">
                  <figure v-for="(pic,i) in preview.thumbnails" :key="pic.url">
                    <img :src="pic.url" :alt="'待识别图片 '+(i+1)">
                    <figcaption>{{ pic.cached ? '复用缓存' : '单独识别一次' }}</figcaption>
                  </figure>
                </div>
                <details class="desk-details">
                  <summary>查看内容样本</summary>
                  <div class="batch-evidence">
                    <article v-for="(entry,i) in preview.entries.filter(e=>e.contentEvidence.length)" :key="i">
                      <strong>{{ name(entry.member) }} · {{ entry.label }}</strong>
                      <pre>{{ JSON.stringify(entry.contentEvidence,null,2) }}</pre>
                    </article>
                    <p>{{ preview.entries.filter(e=>!e.contentEvidence.length).length }} 处仅使用统计事实。</p>
                  </div>
                </details>
                <details class="desk-details"><summary>展开完整请求</summary><pre>{{ JSON.stringify(preview.messages,null,2) }}</pre></details>
              </template>
            </div>
          </section>
          <AiCopyManual v-if="external" :context="context" :connection="profile" :selection="manualSelection" :disabled="busy || applying || loading" expanded @imported="importManual" />
        </div>
      </div>

      <div v-if="stage === 'run' || stage === 'images'" v-show="!external" class="batch-run">
        <section class="batch-progress batch-card" aria-labelledby="batch-progress-heading" :data-state="job?.status">
          <div class="progress-heading" role="status">
            <span class="progress-icon"><WorkspaceIcon name="progress" :size="23" /></span>
            <div><h2 id="batch-progress-heading">{{ progressTitle }}</h2><p v-if="jobProfileLabel">{{ jobProfileLabel }}</p></div>
            <span v-if="remainingTime && !submitting" class="progress-eta num">{{ remainingTime }}</span>
          </div>
          <template v-if="job && !submitting">
            <div class="progress-phases">
              <div v-if="stage === 'images'" class="progress-phase" :class="{ 'phase-current': identifyingImages }">
                <div class="batch-section-head">
                  <strong>识图</strong>
                  <span v-if="job.images.new" class="num">{{ job.imageCompleted }} / {{ job.images.new }} 张</span>
                  <span v-else-if="job.images.cached" class="num">{{ job.images.cached }} 张已缓存</span>
                </div>
                <progress v-if="job.images.new" :value="job.imageCompleted" :max="job.images.new" aria-label="识图进度"></progress>
                <small v-if="job.failedImages" class="batch-quality">{{ job.failedImages }} 张识图失败</small>
                <button type="button" class="btn btn-sm btn-ghost image-results-toggle" :aria-expanded="imageResultsOpen"
                  aria-controls="batch-image-results" :disabled="imageReviewBusy" @click="imageResultsOpen = !imageResultsOpen">
                  {{ imageResultsOpen ? '收起识图结果' : '查看识图结果' }}
                </button>
              </div>
              <div v-else class="progress-phase" :class="{ 'phase-current': job.eta?.phase === 'copy' }">
                <div class="batch-section-head"><strong>生成文案</strong><span class="num">{{ job.completedSlots }} / {{ job.totalSlots }} 处</span></div>
                <progress :value="job.completedSlots" :max="Math.max(1,job.totalSlots)" aria-label="文案进度"></progress>
                <small class="muted num">已完成 {{ job.completedRequests }} / {{ job.totalRequests }} 批 · 进行中 {{ activeBatches.length }} · 排队 {{ queuedBatches }}<span v-if="job.failedRequests"> · {{ job.failedRequests }} 批失败</span></small>
              </div>
            </div>
            <div v-if="stage === 'images'" id="batch-image-results" :hidden="!imageResultsOpen">
              <AiImageResults v-if="imageResultsOpen" :key="job.id" :job="job" :can-redo="ready && canResume" :redo-image="redoImage"
                @editing="imageReviewBusy = $event" />
            </div>
            <div v-if="stage === 'run'" class="copy-batch-progress">
              <article v-for="batch in activeBatches" :key="batch.number" class="progress-phase">
                <div class="batch-section-head"><strong>第 {{ batch.number }} 批 · {{ batch.slots }} 处</strong><span v-if="batch.elapsedSeconds != null" class="num">已等待 {{ duration(batch.elapsedSeconds) }}</span></div>
                <small>{{ copySignals[batch.signal ?? 'waiting'] }}<template v-if="batch.idleSeconds != null"> · {{ duration(batch.idleSeconds) }}前收到回传</template></small>
                <details v-if="batch.preview" class="desk-details"><summary>查看已回传的文案片段</summary><pre>{{ batch.preview }}</pre></details>
              </article>
              <details v-if="job.copyBatches.length" class="desk-details">
                <summary>查看全部批次</summary>
                <ul class="batch-units"><li v-for="batch in job.copyBatches" :key="batch.number">
                  <span>第 {{ batch.number }} 批 · {{ batch.slots }} 处</span>
                  <small>{{ ({queued:'等待生成',running:'正在处理',success:'已完成',failed:'失败',uncertain:'结果未知',skipped:'已跳过'} as Record<string,string>)[batch.status] }}</small>
                </li></ul>
              </details>
            </div>
            <div class="batch-section-head progress-info">
              <p>{{ progressHint }}</p>
              <span v-if="busy" class="pill num">在途 {{ job.activeRequests }} · 并发 {{ job.config.concurrency ?? 3 }}</span>
            </div>
            <p v-for="(warning,i) in job.warnings || []" :key="i" class="batch-quality">{{ warning }}</p>
          </template>
          <p v-else class="muted">{{ submitting ? '正在整理批次并提交生成任务。' : '返回准备生成，确认设置后再试。' }}</p>
        </section>
        <AiJobBudget v-if="job && !submitting" class="run-budget" :job="job" />
      </div>

      <section v-if="!external && stage === 'review'" class="batch-review" aria-labelledby="batch-review-heading">
        <aside class="review-members batch-card">
          <h2 id="batch-review-heading">文案草稿 <span class="pill num">{{ completeDrafts.length }} 处</span></h2>
          <div v-if="reviewOwners.length > 5" class="member-search">
            <WorkspaceIcon name="search" :size="17" />
            <input v-model="reviewQuery" class="input" type="search" aria-label="搜索有草稿的报告" placeholder="搜索成员或群聊">
          </div>
          <div v-if="reviewOwners.length" class="batch-owner-list" aria-label="有草稿的报告">
            <button v-for="owner in visibleReviewOwners" :key="owner" type="button" class="batch-owner"
              :aria-pressed="reviewOwner === owner" :disabled="applying" @click="inspect(owner)">
              <span :title="name(owner)">{{ name(owner) }}</span><small>{{ ownerStatus(owner) }}</small>
            </button>
            <p v-if="!visibleReviewOwners.length" class="batch-empty">没有匹配的报告。</p>
          </div>
          <p v-else class="batch-empty">当前没有可检查的草稿。</p>
        </aside>
        <div class="review-drafts">
          <div class="batch-section-head review-heading">
            <div><h2>{{ name(reviewOwner) }}</h2><p class="muted tiny">{{ reviewRows.length }} 处草稿 · {{ reviewRows.filter(valid).length }} 处可采用</p></div>
            <label><input v-model="reviewIssuesOnly" type="checkbox"> 只看有提示项</label>
          </div>
          <p v-if="busy" class="desk-note">生成期间可以查看已返回的草稿。暂停或完成后可编辑和采用。</p>
          <p v-if="reviewLoading" class="batch-empty" role="status">正在核对当前草稿…</p>
          <p v-else-if="!visibleReviewRows.length" class="batch-empty">{{ reviewIssuesOnly ? '当前报告没有带提示的草稿。' : '当前报告没有可检查的草稿。' }}</p>
          <article v-for="draft in visibleReviewRows" :key="draft.id" class="batch-draft batch-card">
            <div class="batch-section-head">
              <h3>{{ draft.label }}</h3>
              <label class="review-choice" :class="{ muted: !valid(draft) }">
                <input type="checkbox" :checked="valid(draft) && !excludedDrafts.includes(draft.id)"
                  :aria-label="'采用'+draft.label" :disabled="busy || applying || reviewLoading || !valid(draft)"
                  @change="toggleDraft(draft.id,($event.target as HTMLInputElement).checked)">
                {{ valid(draft) ? '采用这处' : '待修改' }}
              </label>
            </div>
            <textarea v-model="draft.text" class="input" rows="2" :disabled="busy || applying || reviewLoading"
              :aria-label="name(draft.member)+'的'+draft.label"></textarea>
            <p class="tiny num" :class="valid(draft) ? 'muted' : 'batch-error'">
              {{ Array.from(draft.text.trim()).length }} / {{ draft.maxChars }} 字符
              <span v-if="!valid(draft)"> · 需 {{ draft.minChars }}–{{ draft.maxChars }} 字符</span>
              <span v-else-if="draft.targetChars"> · 建议 {{ draft.targetChars }} 字符内</span>
              <span v-if="!draft.text.trim()"> · 采用后沿用主题文案</span>
            </p>
            <p v-if="repetition[draft.id]" class="batch-quality">{{ repetition[draft.id] }}</p>
            <p v-if="draft.notice" class="batch-quality">{{ draft.notice }}</p>
          </article>
        </div>
      </section>
      <AiUsage v-if="job || canEstimate" v-show="!external" class="batch-usage" :report-id="context.report_id" :revision="usageRevision" />
    </div>

    <footer v-if="!external" class="batch-footer">
      <p v-if="stage === 'setup'" class="muted">
        <template v-if="submitting">正在整理批次并提交任务。</template>
        <template v-else-if="busy">任务正在运行，可随时查看进度。</template>
        <template v-else-if="estimate">{{ estimate.slots }} 处待生成 · {{ estimate.requests }} 批</template>
        <template v-else-if="!ready">配置 AI 接口后可直接生成。</template>
        <template v-else>{{ selected.length }} 位成员{{ includeGroup ? ' · 包含群聊' : '' }}</template>
      </p>
      <p v-else-if="stage === 'images' || stage === 'run'" class="muted">{{ stage === 'images' && job?.needsImageReview ? '识图已结束。确认后开始生成文案。' : `${completeDrafts.length} 处草稿已保存` }}</p>
      <div v-else class="review-footer">
        <p class="muted">已选 {{ selectedForApply.length }} / {{ applicable.length }} 处可采用</p>
        <button v-if="completeDrafts.length" class="btn btn-sm btn-ghost" :disabled="busy || applying" @click="selectAllDrafts(selectedForApply.length < applicable.length)">
          {{ selectedForApply.length < applicable.length ? '全选可用文案' : '取消全选' }}
        </button>
        <details v-if="completeDrafts.length && !busy && !applying" class="review-more">
          <summary aria-label="草稿的更多操作"><WorkspaceIcon name="more" :size="19" /></summary>
          <div class="review-menu"><button class="btn btn-sm btn-ghost" @click="clearDrafts">清空本次草稿</button></div>
        </details>
      </div>

      <div v-if="stage === 'setup'" class="batch-actions footer-actions">
        <button v-if="submitting" class="btn btn-primary" disabled>正在提交…</button>
        <button v-else-if="busy && job" class="btn btn-primary" @click="showStage(identifyingImages ? 'images' : 'run')">查看任务进度</button>
        <button v-else-if="ready" class="btn btn-primary" :disabled="!canGenerate" @click="generate()">
          {{ canResume && job?.needsImageReview ? '确认识图并生成文案' : canResume ? '继续生成剩余' : estimate?.images?.new ? '开始识图' : estimate?.images?.cached ? '检查识图缓存' : '开始生成文案' }}
        </button>
        <RouterLink v-else class="btn" to="/settings?section=copy">管理模型配置</RouterLink>
      </div>
      <div v-else-if="stage === 'run' || stage === 'images'" class="batch-actions footer-actions">
        <button v-if="completeDrafts.length && job?.status !== 'completed'" class="btn" @click="showStage('review')">检查已有草稿</button>
        <button v-if="submitting" class="btn btn-primary" disabled>正在提交…</button>
        <button v-else-if="busy && job" class="btn" :disabled="pausing || job.status === 'pausing'" @click="pause">
          {{ pausing || job.status === 'pausing' ? '在途完成后暂停' : '暂停后续生成' }}
        </button>
        <template v-else-if="job?.status === 'paused' && canResume && ready">
          <button v-if="job.failedImages" class="btn" :disabled="!canGenerate" @click="generate(true)">{{ job.config.review_images ? '跳过失败图片' : '跳过剩余识图，继续文案' }}</button>
          <button class="btn btn-primary" :disabled="!canGenerate" @click="generate()">{{ job.needsImageReview ? '确认识图并生成文案' : '继续生成剩余' }}</button>
        </template>
        <button v-else-if="completeDrafts.length && job?.status === 'completed'" class="btn btn-primary" @click="showStage('review')">检查并采用</button>
        <button v-else-if="job?.status === 'paused' && !canResume && originalProfile?.apiKey && settings.aiEnabled" class="btn btn-primary" @click="restoreJobSetup(job,true)">恢复原任务设置</button>
        <button v-else class="btn btn-primary" @click="showStage('setup')">{{ job?.status === 'paused' ? '调整生成设置' : '返回准备生成' }}</button>
      </div>
      <div v-else class="batch-actions footer-actions">
        <button v-if="job && job.status !== 'completed'" class="btn" @click="showStage(identifyingImages ? 'images' : 'run')">查看任务进度</button>
        <button class="btn btn-primary" :disabled="busy || applying || reviewLoading || !selectedForApply.length" @click="apply">
          {{ applying ? '正在采用…' : '采用 '+selectedForApply.length+' 处文案' }}
        </button>
      </div>
    </footer>
  </div>
</template>

<style scoped>
.batch-body {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
}
.batch-stages {
  display: grid;
  grid-template-columns: repeat(4,minmax(0,1fr));
  flex: none;
  gap: 6px;
  padding: 10px 24px;
  border-bottom: 1px solid var(--border);
}
.stage-button {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 44px;
  padding: 5px 8px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--muted);
}
.stage-button:disabled { opacity: .48; }
.stage-button:hover:not(:disabled) { background: var(--panel-2); }
.stage-button[aria-current=step] { border-color: var(--border); color: var(--accent-hover); background: var(--accent-soft); }
.stage-icon { display: grid; place-items: center; flex: none; }
.stage-count { padding-inline: 5px; border-radius: var(--radius-sm); background: var(--panel); }
.stage-running { width: 7px; height: 7px; flex: none; border-radius: 50%; background: var(--accent); }
.batch-scroll { flex: 1; min-height: 0; overflow: auto; padding: 20px 24px; background: var(--panel-2); }
.batch-setup, .batch-run, .batch-review { display: grid; gap: 16px; align-items: start; }
.batch-setup { grid-template-columns: minmax(0, 1.85fr) minmax(275px, 1fr); }
.batch-run { grid-template-columns: minmax(0, 1.55fr) minmax(268px, 1fr); }
.batch-run > .batch-progress:only-child { grid-column: 1 / -1; }
.batch-review { grid-template-columns: minmax(175px, .63fr) minmax(0, 2.37fr); }
.batch-stack, .review-drafts { display: grid; gap: 14px; min-width: 0; }
.batch-card {
  display: grid;
  gap: 12px;
  min-width: 0;
  padding: 18px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--panel);
}
.batch-card h2, .batch-review h2 { font-size: var(--text-label); }
.batch-card h3 { font-size: var(--text-sm); }
.batch-section-head, .batch-actions, .batch-number, .batch-footer, .review-choice, .review-footer {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 10px;
}
.batch-section-head, .batch-footer { justify-content: space-between; }
.scope-switches { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 8px; }
.batch-option {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  padding: 9px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--panel-2);
  line-height: 1.45;
}
.batch-option:has(input:checked:not(:disabled)) { border-color: color-mix(in srgb, var(--accent) 28%, var(--border)); }
.batch-option small, .batch-owner small { display: block; margin-top: 2px; color: var(--muted); }
.option-unavailable { opacity: .55; }
.roster-head { padding-top: 10px; border-top: 1px solid var(--border); }
.member-actions { gap: 5px; }
.batch-number { gap: 6px; white-space: nowrap; font-size: var(--text-sm); }
.batch-number input, .batch-number select { min-height: var(--control-compact); padding: 4px 6px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--panel); }
.batch-number input { width: 60px; }
.image-tier, .image-tier-help { display: grid; gap: 6px; }
.image-tier-help strong { color: var(--fg); margin-inline-end: 4px; }
.member-search { position: relative; color: var(--muted); }
.member-search svg { position: absolute; inset-inline-start: 11px; top: 50%; transform: translateY(-50%); pointer-events: none; }
.member-search .input { padding-inline-start: 36px; color: var(--fg); }
.batch-roster {
  display: grid;
  grid-template-columns: repeat(2,minmax(0,1fr));
  max-height: 188px;
  overflow: auto;
  overscroll-behavior: contain;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
}
.batch-roster > label {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  padding: 6px 8px;
  border-bottom: 1px solid var(--border);
  cursor: pointer;
}
.batch-roster > label:hover { background: var(--panel-2); }
.batch-rank, .batch-roster small { color: var(--muted); font-size: var(--text-xs); }
.batch-rank { min-width: 17px; }
.batch-roster small { margin-inline-start: auto; white-space: nowrap; }
.batch-member-name, .batch-owner span { min-width: 0; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.batch-empty { padding: 9px 10px; color: var(--muted); }
.privacy-hint { align-items: flex-start; }
.batch-advanced .batch-actions { margin-bottom: 7px; }
.batch-preview { display: grid; gap: 10px; min-width: 0; padding-top: 12px; border-top: 1px solid var(--border); }
.batch-evidence { max-height: 270px; overflow: auto; }
.batch-evidence article + article { padding-top: 8px; border-top: 1px solid var(--border); }
.batch-preview pre, .batch-diagnostic { max-height: 300px; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; }
.batch-preview pre { padding: 9px; border-radius: var(--radius-sm); background: var(--bg-soft); font-size: var(--text-xs); }
.batch-thumbnails { display: flex; gap: 8px; overflow: auto; }
.batch-thumbnails figure { margin: 0; flex: none; font-size: var(--text-xs); }
.batch-thumbnails img { width: 84px; height: 84px; object-fit: contain; border-radius: var(--radius-sm); background: var(--bg-soft); }
.batch-stack > :deep(.manual-copy) { margin: 0; }
.run-budget { min-width: 0; }
.batch-usage { margin-top: 16px; background: var(--panel); }
.batch-summary { gap: 8px; padding: 14px; border-top: 3px solid var(--accent); }
.batch-setup-side .scope-switches { grid-template-columns: 1fr; }
.batch-content .batch-section-head { align-items: baseline; }
.batch-content .batch-option { padding-block: 7px; }
.summary-scope { color: var(--muted); font-size: var(--text-xs); }
.summary-metrics {
  display: grid;
  grid-template-columns: repeat(3,minmax(0,1fr));
  gap: 1px;
  overflow: hidden;
  margin: 0;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--border);
}
.summary-metrics > div { padding: 9px 7px; background: var(--panel-2); }
.summary-metrics dt { color: var(--muted); font-size: var(--text-xs); }
.summary-metrics dd { margin: 1px 0 0; font-size: 20px; font-weight: 650; font-variant-numeric: tabular-nums; }
.summary-metrics small { color: var(--muted); font-weight: 500; }
.summary-cost { display: grid; gap: 5px; }
.summary-price { color: var(--accent-hover); font-size: var(--text-label); font-weight: 700; overflow-wrap: anywhere; }
.batch-summary .desk-details p { margin-top: 5px; font-size: var(--text-xs); color: var(--muted); }
.progress-heading { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.progress-heading h2 { font-size: var(--text-section); }
.progress-heading p { color: var(--muted); font-size: var(--text-xs); overflow-wrap: anywhere; }
.progress-icon { display: grid; place-items: center; width: 43px; height: 43px; color: var(--accent); border-radius: var(--radius-sm); background: var(--accent-soft); }
.progress-eta { margin-inline-start: auto; color: var(--accent-hover); font-size: var(--text-sm); font-weight: 650; }
.progress-phases { display: grid; grid-template-columns: repeat(auto-fit,minmax(178px,1fr)); gap: 9px; }
.progress-phase { display: grid; gap: 6px; padding: 10px; border: 1px solid var(--border); border-radius: var(--radius-sm); }
.copy-batch-progress { display: grid; gap: 8px; min-width: 0; }
.batch-units { display: grid; gap: 4px; max-height: 220px; overflow-y: auto; padding: 0; margin: 6px 0; list-style: none; }
.batch-units li { display: flex; justify-content: space-between; gap: 6px; padding: 4px 6px; background: var(--panel-2); border-radius: var(--radius-sm); }
.image-results-toggle { justify-self: start; }
.phase-current { background: var(--panel-2); border-color: color-mix(in srgb, var(--accent) 28%, var(--border)); }
.progress-phase progress { display: block; width: 100%; height: 7px; appearance: none; border: 0; border-radius: 999px; overflow: hidden; accent-color: var(--accent); }
.progress-phase progress::-webkit-progress-bar { background: var(--border); }
.progress-phase progress::-webkit-progress-value { background: var(--accent); }
.progress-phase progress::-moz-progress-bar { background: var(--accent); }
.progress-info { color: var(--muted); font-size: var(--text-xs); }
.batch-progress[data-state=paused] .progress-icon { color: #806121; background: #fff2d6; }
.batch-alert, .batch-message { margin-bottom: 12px; }
.batch-alert details { margin-top: 4px; font-size: var(--text-sm); }
.batch-message { padding: 8px 12px; color: var(--accent-hover); border-radius: var(--radius-sm); background: var(--accent-soft); }
.batch-diagnostic { margin-top: 6px; }
.batch-error { color: var(--danger); overflow-wrap: anywhere; }
.batch-quality { color: #806121; font-size: var(--text-xs); overflow-wrap: anywhere; }
.review-members { position: sticky; top: 0; }
.review-members h2 { display: flex; flex-wrap: wrap; gap: 6px; align-items: baseline; }
.batch-owner-list { display: grid; gap: 4px; max-height: min(42vh,390px); overflow: auto; }
.batch-owner {
  display: grid;
  gap: 1px;
  min-width: 0;
  text-align: start;
  padding: 6px 8px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
}
.batch-owner:hover { background: var(--panel-2); }
.batch-owner[aria-pressed=true] { color: var(--accent-hover); background: var(--accent-soft); border-color: var(--border); }
.review-heading { min-height: 40px; }
.review-choice { gap: 3px; font-size: var(--text-xs); }
.batch-draft { gap: 7px; }
.batch-draft textarea { resize: vertical; min-height: 60px; }
.batch-footer { flex: none; min-height: 60px; padding: 10px 24px; border-top: 1px solid var(--border); background: var(--panel); }
.batch-footer p { font-size: var(--text-sm); }
.footer-actions { margin-inline-start: auto; }
.review-more { position: relative; }
.review-more summary { display: grid; place-items: center; width: 32px; height: 32px; color: var(--muted); border-radius: var(--radius-sm); list-style: none; }
.review-more summary:hover { background: var(--bg-soft); }
.review-menu { position: absolute; z-index: 1; bottom: calc(100% + 4px); inset-inline-start: 0; padding: 4px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--panel); box-shadow: 0 4px 14px #19191d18; }
.review-menu button { color: var(--danger); }
@media (max-width: 1050px) {
  .batch-roster { grid-template-columns: 1fr; }
  .batch-card { padding: 14px; }
}
@media (max-width: 800px) {
  .batch-setup, .batch-run, .batch-review { grid-template-columns: 1fr; }
  .review-members { position: static; }
  .scope-switches { grid-template-columns: 1fr; }
  .batch-stages, .batch-scroll, .batch-footer { padding-inline: 12px; }
}
@media (max-width: 520px) {
  .stage-button { gap: 3px; padding-inline: 3px; font-size: var(--text-xs); }
  .stage-icon { display: none; }
}
@media (forced-colors: active) { .progress-phase progress { appearance: auto; } }
</style>
