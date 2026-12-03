<script setup lang="ts">
import WorkspaceIcon from '../WorkspaceIcon.vue'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { fetchCopySlots, generateModuleCopies, estimateCopies, moneyRange, type CostEstimate, type CopyContext, type CopyTask, type CopyResult } from '../../api/ai'
import { aiProfileLabel, savedCopyJobProfile, settings } from '../../store'
import AiUsage from './AiUsage.vue'
import { copyRepetition } from '../../api/aiCopyQuality'
import AiCopyBatch from './AiCopyBatch.vue'
import AiCopyManual from './AiCopyManual.vue'

const props = defineProps<{ context: CopyContext; nodeId?: string; members: {pid:string;name:string}[]; applyCopies:(rows:CopyResult[])=>Promise<void> }>()
const emit = defineEmits<{ (event: 'close'): void }>()
const mode=ref<'batch'|'single'|'external'>(props.nodeId?'single':'batch')
const externalScope = ref<'batch'|'single'>(props.nodeId ? 'single' : 'batch')
const externalSingle = computed(() => mode.value === 'external' && externalScope.value === 'single')
const batchBusy=ref(false),batchProfileLocked=ref(false),applying=ref(false)
const profileId = ref(settings.defaultAiProfileId)
const profile = computed(() => settings.aiProfiles.find(candidate => candidate.id === profileId.value))
let profileChosen = false
function chooseProfile() { profileChosen = true }
function restoreJobProfile(config: Record<string, unknown>, explicit = false) {
  if (profileChosen && !explicit) return
  const saved = savedCopyJobProfile(config)
  if (saved) profileId.value = saved.id
}
// Applying a draft checks its Scene fingerprint against the current layout.
const batchContext = JSON.parse(JSON.stringify(props.context)) as CopyContext
const editorMember = ref(props.context.member || '')
const onlyNode = ref(!!props.nodeId)
const contentMode = ref(true)
const context = computed<CopyContext>(() => ({
  ...batchContext,
  scope: editorMember.value ? 'person' : 'group',
  member: editorMember.value || undefined,
  content_mode: contentMode.value,
  image_tier: settings.aiImageTier,
}))
const tasks = ref<CopyTask[]>([])
const selected = ref<string[]>([])
const drafts = ref<Record<string, string>>({})
const loading = ref(true)
const busy = ref(false)
defineExpose({ running: computed(() => busy.value || batchBusy.value) })
const stopped = ref(false)
const error = ref('')
const message = ref('')
const batchSize = ref(8)
const done = ref(0)
const generationTotal = ref(0)
const edited = ref<Record<string, CopyTask>>({})
const notices = ref<Record<string,string>>({})
const estimate = ref<CostEstimate | null>(null)
const estimateError = ref('')
const estimating = ref(false)
const usageRevision = ref(0)
let estimateTimer: ReturnType<typeof setTimeout> | undefined
let estimateRevision = 0
const chosen = computed(() => tasks.value.filter(task => task.eligible && selected.value.includes(task.id)))
const manualSelection=computed(()=>({tasks:chosen.value.map(t=>t.id),content_mode:contentMode.value,analyze_images:contentMode.value,image_limit:20}))
function importManual(rows:CopyResult[]){for(const row of rows){const task=tasks.value.find(t=>t.id===row.id&&t.fingerprint===row.fingerprint);if(task)edit(task,row.text)}message.value='已接收外部 AI 文案，请检查后采用。';mode.value='single'}
const repetition = computed(() => copyRepetition(tasks.value.filter(t=>t.fresh||!!edited.value[t.id]).map(t=>({id:t.id,text:drafts.value[t.id]||''}))))
const canEstimate = computed(() => settings.aiEnabled && !!profile.value?.aiModel.trim())
const ready = computed(() => canEstimate.value && !!profile.value?.apiKey.trim())
const validDraft = (task: CopyTask) => {
  const count = Array.from((drafts.value[task.id] || '').trim()).length
  return count === 0 || (count >= (task.slot.minChars || 1) && count <= task.slot.maxChars)
}
const applicable = computed(() => Object.values(edited.value).filter(validDraft))
function positionLabel(position:string) {
  return ({'after-heading':'标题下方','after-content':'内容下方','story-bottom':'故事页底部',footer:'页尾'} as Record<string,string>)[position] || '主题指定位置'
}
function edit(task: CopyTask, text: string) {
  drafts.value[task.id] = text
  edited.value[task.id] = task
}
let loadRevision = 0
async function load(preserveSelection = false) {
  const revision = ++loadRevision
  const previousSelection = new Set(selected.value)
  loading.value = true
  tasks.value = []
  error.value = ''
  try {
    const result = await fetchCopySlots(context.value, profile.value)
    if (revision !== loadRevision) return
    const filterNode = onlyNode.value && context.value.scope === batchContext.scope
    tasks.value = result.tasks.filter(task => !filterNode || task.nodeId === props.nodeId)
    batchSize.value = result.batchSize
    selected.value = tasks.value.filter(task => task.eligible && (preserveSelection ? previousSelection.has(task.id) : !task.fresh)).map(task => task.id)
    for (const task of tasks.value) {
      if (edited.value[task.id]?.fingerprint !== task.fingerprint) {
        delete edited.value[task.id]
        drafts.value[task.id] = task.existing
      }
    }
  } catch (cause) {
    if (revision === loadRevision) error.value = cause instanceof Error ? cause.message : String(cause)
  } finally { if (revision === loadRevision) loading.value = false }
}
async function generate(only?: string[]) {
  const queue = only ? tasks.value.filter(t=>t.eligible&&only.includes(t.id)) : [...chosen.value]
  const config = profile.value
  if (!config || !ready.value || busy.value || !queue.length) return
  busy.value = true; stopped.value = false; error.value = ''; message.value = ''; done.value = 0; generationTotal.value = queue.length
  const covered: string[] = []
  const runId = crypto.randomUUID()
  try {
    for (let offset = 0; offset < queue.length && !stopped.value; offset += batchSize.value) {
      const batch = queue.slice(offset, offset + batchSize.value)
      const result = await generateModuleCopies(context.value, batch.map(task => task.id), config, covered, runId)
      for(const task of batch)delete notices.value[task.id]
      for(const notice of result.notices||[])notices.value[notice.id]=notice.message
      usageRevision.value++
      for (const row of result.copies) {
        const task = tasks.value.find(task => task.id === row.id)
        if (task && task.fingerprint === row.fingerprint) {edit(task, row.text);if(row.text.trim())covered.push(task.id)}
      }
      done.value += batch.length
    }
    message.value = stopped.value ? '已停止后续请求，已完成的文案保留在下方。' : '生成完成。空白处沿用主题文案；相近措辞会提示，可逐处重写或修改后采用。'+(Object.keys(notices.value).length?' 部分文案有长度或保底处理说明，已在对应位置标明。':'')
  } catch (cause) { error.value = cause instanceof Error ? cause.message : String(cause) }
  finally { busy.value = false; usageRevision.value++; scheduleEstimate() }
}
function scheduleEstimate() {
  clearTimeout(estimateTimer)
  const revision = ++estimateRevision
  estimate.value = null
  estimateError.value = ''
  const config = profile.value
  if (!config || mode.value !== 'single' || loading.value || busy.value || !canEstimate.value || !chosen.value.length) { estimating.value = false; return }
  estimating.value = true
  estimateTimer = setTimeout(async()=>{
    try { const result=await estimateCopies(context.value,config,chosen.value.map(t=>t.id))
      if(revision===estimateRevision){estimate.value=result;estimateError.value=''}
    } catch(e) {if(revision===estimateRevision)estimateError.value=e instanceof Error?e.message:String(e)}
    finally {if(revision===estimateRevision)estimating.value=false}
  },400)
}
watch([mode, externalSingle, context, onlyNode], () => { if (mode.value === 'single' || externalSingle.value) void load() }, { immediate: true })
watch([() => profile.value?.aiBaseUrl, () => profile.value?.aiModel], () => {
  if (mode.value === 'single' && contentMode.value) void load(true)
})
watch(()=>[loading.value, selected.value, profile.value, canEstimate.value],scheduleEstimate,{deep:true})
async function apply() {
  applying.value=true
  try{
    await props.applyCopies(applicable.value.map(task => ({ id: task.id, nodeId: task.nodeId, slotId: task.slotId,
      member: task.member, fingerprint: task.fingerprint, text: (drafts.value[task.id] || '').trim() })))
    emit('close')
  }catch(cause){error.value=cause instanceof Error?cause.message:String(cause)}
  finally{applying.value=false}
}
onBeforeUnmount(() => { stopped.value = true; loadRevision++; estimateRevision++; clearTimeout(estimateTimer) })
</script>

<template>
  <section class="copy-workspace" aria-labelledby="copy-title">
        <header class="copy-heading">
          <div class="desk-title"><span class="desk-glyph"><WorkspaceIcon name="copy" :size="22" /></span><h1 id="copy-title">AI 文案</h1></div>
          <button class="btn btn-sm" :disabled="busy||batchBusy||applying" @click="emit('close')">返回版式编辑</button>
        </header>
        <div class="copy-toolbar">
          <nav class="copy-mode desk-segments" aria-label="文案工作">
            <button type="button" :aria-pressed="mode==='batch'" :disabled="busy||batchBusy||applying" @click="mode='batch'">批量文案</button>
            <button type="button" :aria-pressed="mode==='single'" :disabled="busy||batchBusy||applying" @click="mode='single'">逐屏编辑</button>
            <button type="button" :aria-pressed="mode==='external'" :disabled="busy||batchBusy||applying" @click="externalScope = mode === 'single' ? 'single' : 'batch'; mode='external'">使用外部 AI</button>
          </nav>
          <div class="copy-profile" v-if="settings.aiProfiles.length">
            <label for="copy-profile">生成配置</label>
            <select id="copy-profile" v-model="profileId" class="select" :disabled="busy||batchBusy||batchProfileLocked||applying" @change="chooseProfile">
              <option v-for="candidate in settings.aiProfiles" :key="candidate.id" :value="candidate.id">
                {{ aiProfileLabel(candidate) }}{{ candidate.id === settings.defaultAiProfileId ? '（默认）' : '' }}{{ !candidate.apiKey ? ' · 缺少密钥' : '' }}
              </option>
            </select>
            <RouterLink to="/settings?section=copy">管理模型配置</RouterLink>
          </div>
        </div>
        <label v-if="mode === 'external'" class="copy-tools">提示词范围
          <select v-model="externalScope" class="select" aria-label="外部 AI 提示词范围"><option value="batch">批量选择成员和群聊</option><option value="single">逐屏选择</option></select>
        </label>
        <AiCopyBatch v-if="mode==='batch'||(mode==='external'&&!externalSingle)" :external="mode==='external'" :context="batchContext" :profile="profile" :apply-copies="applyCopies" @imported="mode='batch'" @job-profile="restoreJobProfile" @profile-lock="batchProfileLocked=$event" @busy="batchBusy=$event" @close="emit('close')"/>
        <template v-else>
        <div class="copy-tools">
          <label>报告范围 <select v-model="editorMember" class="select" :disabled="busy||applying" aria-label="逐屏编辑范围">
            <option value="">群聊报告</option>
            <optgroup v-if="members.length" label="个人报告"><option v-for="member in members" :key="member.pid" :value="member.pid">{{member.name}}</option></optgroup>
          </select></label>
          <label v-if="nodeId && context.scope===batchContext.scope"><input v-model="onlyNode" type="checkbox" :disabled="busy||applying"> 当前模块</label>
          <button class="btn btn-sm" :disabled="busy || loading" @click="selected=tasks.filter(task=>task.eligible).map(task=>task.id)">全选可生成项</button>
          <button class="btn btn-sm" :disabled="busy || loading" @click="selected=tasks.filter(task=>task.eligible&&!task.fresh).map(task=>task.id)">只选缺失或已过期</button>
          <button v-if="!externalSingle" class="btn btn-sm btn-primary" :disabled="!ready || busy || !chosen.length" @click="generate()">一键生成所选 {{chosen.length}} 处</button>
          <button v-if="busy" class="btn btn-sm" :disabled="stopped" @click="stopped=true">{{stopped?'本批完成后停止':'停止后续请求'}}</button>
          <span v-if="busy" role="status">已生成 {{done}} / {{generationTotal}} 处，每批最多 {{batchSize}} 处</span>
        </div>
        <p v-if="loading" class="copy-notice">正在读取主题槽位…</p>
        <p v-if="error" class="copy-notice copy-error" role="alert">{{error}}</p>
        <p v-if="message" class="copy-notice" role="status">{{message}}</p>
        <div class="copy-list">
          <section class="copy-options" aria-label="生成设置">
        <div class="copy-intro">
          <label><input v-model="contentMode" type="checkbox" :disabled="busy||loading"> 联动具体内容（关闭后仅发送统计）</label>
          <p v-if="contentMode" class="desk-note">包含聊天原文节选，过滤后仍可能含有可识别的信息。</p>
          <details class="desk-details">
            <summary>发送范围</summary>
            <p>可附带本屏词语、梗、复读节选和缓存的图片描述。会过滤可识别的昵称、账号、链接和提及，不发送头像。首次识图请使用批量生成。</p>
          </details>
          <p v-if="!ready">到 <RouterLink to="/settings?section=copy">设置</RouterLink> 配置 AI 服务。手动编辑可直接使用。</p>
        </div>
        <details class="cost-preview desk-details">
          <summary>费用预估<span v-if="estimate"> · {{moneyRange(estimate.range,estimate.currency)}}</span></summary>
          <div class="cost-preview-heading"><strong>{{ chosen.length }} 处已选</strong><RouterLink to="/settings?section=copy">配置模型价格</RouterLink></div>
          <p v-if="estimating">正在计算输入与输出用量…</p><p v-if="estimateError" role="alert" class="copy-error">{{estimateError}}</p>
          <template v-if="estimate">
            <p>{{estimate.slots}} 处文案 · {{estimate.requests}} 次请求 · 跳过 {{estimate.skipped}} 处</p>
            <div class="cost-numbers"><span>输入 <b>{{estimate.lowerTokens.input?.toLocaleString()}}–{{estimate.conservativeTokens.input?.toLocaleString()}}</b></span><span>输出（含推理） <b>{{estimate.lowerTokens.output?.toLocaleString()}}–{{estimate.conservativeTokens.output?.toLocaleString()}}</b></span></div>
            <p><strong>预计费用 {{moneyRange(estimate.range,estimate.currency)}}</strong><span v-if="estimate.cost==null"> · 请在设置中填写价格</span></p>
            <small>{{estimate.batches[0]?.method || '未选择文案'}} · {{estimate.historySamples}} 次相似请求校准 · 缓存字段覆盖 {{(estimate.cacheCoverage*100).toFixed(0)}}%</small>
            <small>正文、推理与缓存分别估计；样本不足时范围较宽。区间不是扣费上限。</small>
          </template>
        </details>
          </section>
          <AiUsage class="copy-usage" :report-id="context.report_id" :revision="usageRevision"/>
          <AiCopyManual v-if="externalSingle" :key="editorMember" :context="context" :connection="profile" :selection="manualSelection" :disabled="busy||applying||loading" expanded @imported="importManual"/>
          <p v-if="!loading && !tasks.length">当前版式没有可生成文案的位置。</p>
          <article v-for="task in tasks" :key="task.id" class="copy-card">
            <label class="copy-select"><input v-model="selected" type="checkbox" :value="task.id" :disabled="busy||!task.eligible"><strong>{{task.label}} · {{task.slot.label}}</strong><small>{{!task.eligible?'事实不足，保留主题文案':task.fresh?'已有有效文案':task.existing?'数据已变化，原文案暂不展示':'使用主题默认文案'}}</small></label>
            <p class="copy-requirement">{{task.slot.purpose}}<span v-if="task.slot.targetChars"> · 建议 {{task.slot.targetChars}} 字符内</span> · 版面 {{task.slot.minChars || 1}}–{{task.slot.maxChars}} 字符 · {{positionLabel(task.slot.position)}}</p>
            <textarea class="input" :value="drafts[task.id]" :disabled="busy" rows="3" :aria-label="task.label+'的'+task.slot.label" @input="edit(task,($event.target as HTMLTextAreaElement).value)"></textarea>
            <p v-if="repetition[task.id]" class="copy-quality" role="status">{{repetition[task.id]}}</p>
            <p v-if="notices[task.id]" class="copy-quality" role="status">{{notices[task.id]}}</p>
            <div class="copy-meta"><span :class="{'copy-error':!validDraft(task)}">{{Array.from(drafts[task.id] || '').length}} / {{task.slot.maxChars}} 字符</span><button class="btn btn-sm btn-ghost" :disabled="busy||!ready||!task.eligible" @click="generate([task.id])">重写这处</button><button class="btn btn-sm btn-ghost" :disabled="busy" @click="edit(task,'')">恢复主题文案</button></div>
            <details><summary>查看将发送的汇总事实与要求</summary><pre>{{JSON.stringify({template:task.templateContext,requirements:task.slot,facts:task.facts,contentEvidence:task.contentEvidence,writingStyle:task.writingStyle,recapOutline:task.recapOutline},null,2)}}</pre></details>
          </article>
        </div>
        <footer class="copy-footer"><span>{{ applicable.length }} 处可采用</span><button class="btn btn-primary" :disabled="busy || applying || !applicable.length" @click="apply">{{applying?'正在采用…':'采用 '+applicable.length+' 处修改'}}</button></footer>
        </template>
  </section>
</template>

<style scoped>
.copy-toolbar { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; flex: none; gap: 8px 16px; padding: 9px 24px; border-bottom: 1px solid var(--border); }
.copy-profile { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 10px; min-width: 0; font-size: var(--text-sm); }
.copy-profile label { color: var(--muted); }
.copy-profile select { width: auto; min-height: var(--control-compact); max-width: min(320px, 100%); padding-block: 4px; }
.copy-mode button { font-size: var(--text-sm); }
.cost-preview{padding:12px 24px;font-size:12px;line-height:1.7;max-height:270px;overflow:auto;flex-shrink:0;background:var(--bg-soft,var(--bg))}.cost-preview-heading{display:flex;justify-content:space-between;gap:12px}.cost-preview p{margin:5px 0}.cost-preview small{display:block;color:var(--muted)}.cost-numbers{display:flex;flex-wrap:wrap;gap:8px 20px}.cost-numbers b{font-variant-numeric:tabular-nums}
.copy-workspace{width:min(100%,1120px);min-height:0;margin-inline:auto;display:flex;flex-direction:column;background:var(--panel);border:1px solid var(--border);border-radius:var(--radius)}.copy-heading,.copy-footer{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:18px 24px;border-bottom:1px solid var(--border)}.copy-heading h1{margin:0;font-size:var(--text-section)}.copy-heading small,.copy-footer span{color:var(--muted);font-size:12px}.copy-intro{padding:8px 24px;font-size:13px;line-height:1.7;color:var(--muted)}.copy-intro p{margin:6px 0}.copy-tools{display:flex;align-items:center;flex-wrap:wrap;gap:8px;padding:10px 24px;border-block:1px solid var(--border)}.copy-tools span{font-size:12px}.copy-list>:deep(.manual-copy){flex:none}.copy-list{flex:1;min-height:0;overflow:auto;padding:16px 24px;display:flex;flex-direction:column;gap:14px}.copy-card{border:1px solid var(--border);border-radius:10px;padding:16px;background:var(--bg-soft,var(--bg))}.copy-select{display:flex;align-items:center;gap:10px}.copy-select strong{font-size:14px;flex:1}.copy-select small{font-size:11px;color:var(--muted)}.copy-requirement{font-size:12px;line-height:1.65;color:var(--muted);margin:10px 0}.copy-card textarea{width:100%;resize:vertical;min-height:80px;font:inherit;font-size:14px;line-height:1.8}.copy-meta{display:flex;justify-content:space-between;align-items:center;font-size:12px;color:var(--muted)}details{font-size:12px;color:var(--muted)}summary{cursor:pointer}pre{max-height:220px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere;padding:12px;background:var(--panel-2);border-radius:6px}.copy-notice{padding:5px 24px;margin:5px 0;font-size:13px}.copy-quality{font-size:12px;color:#8a6828;line-height:1.7;margin:8px 0}.copy-error{color:#df5b58;white-space:pre-line;overflow-wrap:anywhere}.copy-footer{border-top:1px solid var(--border);border-bottom:0}
.copy-options { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); align-items: start; gap: 12px; }
.copy-intro, .cost-preview { margin: 0; padding: 12px 14px; border: 1px solid var(--border); border-radius: var(--radius); }
.cost-preview summary { font-weight: 600; color: var(--fg); }
.cost-preview-heading { margin-top: 10px; }
.copy-list > :deep(.manual-copy) { margin: 0; }
.copy-workspace { overflow: hidden; align-self: stretch; width: min(100%, 1220px); box-shadow: 0 10px 28px #23274511; }
.copy-heading { padding-block: 13px; }
.copy-list { background: var(--panel-2); }
.copy-card, .copy-intro, .cost-preview, .copy-usage { background: var(--panel); }
.copy-usage { flex: none; }
@media (max-width: 720px) { .copy-options { grid-template-columns: 1fr; } }
</style>
