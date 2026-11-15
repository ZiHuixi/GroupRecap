<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { fetchCopySlots, generateModuleCopies, estimateCopies, moneyRange, type CostEstimate, type CopyContext, type CopyTask, type CopyResult } from '../../api/ai'
import { settings } from '../../store'
import AiUsage from './AiUsage.vue'
import { copyRepetition } from '../../api/aiCopyQuality'
import AiCopyBatch from './AiCopyBatch.vue'
import AiCopyManual from './AiCopyManual.vue'

const props = defineProps<{ context: CopyContext; nodeId?: string; memberLabel?: string; applyCopies:(rows:CopyResult[])=>Promise<void> }>()
const emit = defineEmits<{ (event: 'close'): void }>()
const mode=ref(props.nodeId?'single':'batch')
const batchBusy=ref(false),applying=ref(false)
// Freeze the generation source; applying checks the current Scene fingerprints again.
const context = JSON.parse(JSON.stringify(props.context)) as CopyContext
const contentMode=ref(true)
context.content_mode=true
const tasks = ref<CopyTask[]>([])
const selected = ref<string[]>([])
const drafts = ref<Record<string, string>>({})
const loading = ref(true)
const busy = ref(false)
const stopped = ref(false)
const error = ref('')
const message = ref('')
const batchSize = ref(8)
const done = ref(0)
const generationTotal = ref(0)
const dirty = ref<string[]>([])
const notices = ref<Record<string,string>>({})
const estimate = ref<CostEstimate | null>(null)
const estimateError = ref('')
const estimating = ref(false)
const usageRevision = ref(0)
let estimateTimer: ReturnType<typeof setTimeout> | undefined
let estimateRevision = 0
const chosen = computed(() => tasks.value.filter(task => task.eligible && selected.value.includes(task.id)))
const manualSelection=computed(()=>({tasks:chosen.value.map(t=>t.id),content_mode:contentMode.value,analyze_images:contentMode.value,image_limit:20}))
function importManual(rows:CopyResult[]){for(const row of rows){const task=tasks.value.find(t=>t.id===row.id&&t.fingerprint===row.fingerprint);if(task)edit(task,row.text)}message.value='已接收外部 AI 文案，请检查后采用。'}
const repetition = computed(() => copyRepetition(tasks.value.filter(t=>t.fresh||dirty.value.includes(t.id)).map(t=>({id:t.id,text:drafts.value[t.id]||''}))))
const ready = computed(() => settings.aiEnabled && !!settings.apiKey.trim() && !!settings.aiModel.trim())
const validDraft = (task: CopyTask) => {
  const count = Array.from((drafts.value[task.id] || '').trim()).length
  return count === 0 || (count >= (task.slot.minChars || 1) && count <= task.slot.maxChars)
}
const applicable = computed(() => tasks.value.filter(task => dirty.value.includes(task.id) && validDraft(task)))
function positionLabel(position:string) {
  return ({'after-heading':'标题下方','after-content':'内容下方','story-bottom':'故事页底部',footer:'页尾'} as Record<string,string>)[position] || '主题指定位置'
}
function edit(task: CopyTask, text: string) {
  drafts.value[task.id] = text
  if (!dirty.value.includes(task.id)) dirty.value.push(task.id)
}
async function load() {
  try {
    const result = await fetchCopySlots(context,settings)
    tasks.value = result.tasks.filter(task => !props.nodeId || task.nodeId === props.nodeId)
    batchSize.value = result.batchSize
    selected.value = tasks.value.filter(task => task.eligible && !task.fresh).map(task => task.id)
    drafts.value = Object.fromEntries(tasks.value.map(task => [task.id, task.existing]))
  } catch (cause) { error.value = cause instanceof Error ? cause.message : String(cause) }
  finally { loading.value = false }
}
async function generate(only?: string[]) {
  const queue = only ? tasks.value.filter(t=>t.eligible&&only.includes(t.id)) : [...chosen.value]
  if (!ready.value || busy.value || !queue.length) return
  busy.value = true; stopped.value = false; error.value = ''; message.value = ''; done.value = 0; generationTotal.value = queue.length
  const covered: string[] = []
  try {
    for (let offset = 0; offset < queue.length && !stopped.value; offset += batchSize.value) {
      const batch = queue.slice(offset, offset + batchSize.value)
      const result = await generateModuleCopies(context, batch.map(task => task.id), settings, covered)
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
  if (loading.value || busy.value) return
  estimating.value = true
  estimateTimer = setTimeout(async()=>{
    try { const result=await estimateCopies(context,settings,chosen.value.map(t=>t.id))
      if(revision===estimateRevision){estimate.value=result;estimateError.value=''}
    } catch(e) {if(revision===estimateRevision)estimateError.value=e instanceof Error?e.message:String(e)}
    finally {if(revision===estimateRevision)estimating.value=false}
  },400)
}
watch(contentMode,async(value)=>{
  context.content_mode=value
  const oldDrafts={...drafts.value},oldDirty=[...dirty.value]
  loading.value=true
  await load()
  for(const id of oldDirty)if(tasks.value.some(t=>t.id===id))drafts.value[id]=oldDrafts[id]
  dirty.value=oldDirty.filter(id=>tasks.value.some(t=>t.id===id))
  scheduleEstimate()
})
watch(()=>[loading.value, selected.value, settings.aiModel, settings.aiBaseUrl, settings.aiCostProfiles],scheduleEstimate,{deep:true})
async function apply() {
  applying.value=true
  try{
    await props.applyCopies(applicable.value.map(task => ({ id: task.id, nodeId: task.nodeId, slotId: task.slotId,
      member: task.member, fingerprint: task.fingerprint, text: (drafts.value[task.id] || '').trim() })))
    emit('close')
  }catch(cause){error.value=cause instanceof Error?cause.message:String(cause)}
  finally{applying.value=false}
}
onMounted(load)
onBeforeUnmount(() => { stopped.value = true; estimateRevision++; clearTimeout(estimateTimer) })
</script>

<template>
  <Teleport to="body">
    <div class="copy-backdrop" @click.self="!busy && !batchBusy && !applying && emit('close')">
      <section class="copy-dialog" role="dialog" aria-modal="true" aria-labelledby="copy-title">
        <header class="copy-heading">
          <div><small>主题提供位置、长度和写作要求</small><h2 id="copy-title">AI 文案工作台</h2></div>
          <button class="btn btn-sm" :disabled="busy||batchBusy||applying" @click="emit('close')">关闭</button>
        </header>
        <nav class="copy-mode" aria-label="文案生成方式"><button :class="{on:mode==='batch'}" :disabled="busy||batchBusy||applying" @click="mode='batch'">批量生成</button><button :class="{on:mode==='single'}" :disabled="busy||batchBusy||applying" @click="mode='single'">{{context.scope==='person'?'当前成员 · 逐屏编辑':'群聊 · 逐屏编辑'}}</button><button :class="{on:mode==='manual'}" :disabled="busy||batchBusy||applying" @click="mode='manual'">手动生成（免 API）</button></nav>
        <AiCopyBatch v-if="mode!=='single'" :context="context" :manual-only="mode==='manual'" :apply-copies="applyCopies" @busy="batchBusy=$event" @close="emit('close')"/>
        <template v-else>
        <div class="copy-intro">
          <p>{{context.scope==='person' ? '为「'+(memberLabel || '当前成员')+'」的已放置模块生成，文案只用于该成员。' : '为群聊报告中已放置、且主题声明了文案槽位的模块生成。'}}</p>
          <p>可联动本屏词语、梗、复读原句节选和已缓存的图片描述；下方可以逐屏查看。首次识图请使用批量入口。过滤可识别的昵称、账号、链接和提及，不发送头像。</p>
          <label><input v-model="contentMode" type="checkbox" :disabled="busy||loading"> 联动具体内容（关闭后仅发送统计）</label>
          <p v-if="!ready">先到 <RouterLink to="/settings">设置</RouterLink> 启用 AI 并填写接口、模型和密钥。手动编辑文案不需要 API Key。</p>
        </div>
        <div class="cost-preview">
          <div class="cost-preview-heading"><strong>生成前成本预估</strong><RouterLink to="/settings">配置模型价格</RouterLink></div>
          <p v-if="estimating">正在计算输入与输出用量…</p><p v-if="estimateError" role="alert" class="copy-error">{{estimateError}}</p>
          <template v-if="estimate">
            <p>{{estimate.slots}} 处文案 · {{estimate.requests}} 次请求 · 跳过 {{estimate.skipped}} 处</p>
            <div class="cost-numbers"><span>输入 <b>{{estimate.lowerTokens.input?.toLocaleString()}}–{{estimate.conservativeTokens.input?.toLocaleString()}}</b></span><span>输出（含推理） <b>{{estimate.lowerTokens.output?.toLocaleString()}}–{{estimate.conservativeTokens.output?.toLocaleString()}}</b></span></div>
            <p><strong>预计费用 {{moneyRange(estimate.range,estimate.currency)}}</strong><span v-if="estimate.cost==null"> · 请在设置中填写价格</span></p>
            <small>{{estimate.batches[0]?.method || '未选择文案'}} · {{estimate.historySamples}} 次相似请求校准 · 缓存字段覆盖 {{(estimate.cacheCoverage*100).toFixed(0)}}%</small>
            <small>正文、推理与缓存分别估计；样本不足时范围较宽。区间不是扣费上限。</small>
          </template>
          <AiUsage :report-id="context.report_id" :revision="usageRevision"/>
        </div>
        <div class="copy-tools">
          <button class="btn btn-sm" :disabled="busy || loading" @click="selected=tasks.filter(task=>task.eligible).map(task=>task.id)">全选可生成项</button>
          <button class="btn btn-sm" :disabled="busy || loading" @click="selected=tasks.filter(task=>task.eligible&&!task.fresh).map(task=>task.id)">只选缺失或已过期</button>
          <button class="btn btn-sm btn-primary" :disabled="!ready || busy || !chosen.length" @click="generate()">一键生成所选 {{chosen.length}} 处</button>
          <button v-if="busy" class="btn btn-sm" :disabled="stopped" @click="stopped=true">{{stopped?'本批完成后停止':'停止后续请求'}}</button>
          <span v-if="busy" role="status">已生成 {{done}} / {{generationTotal}} 处，每批最多 {{batchSize}} 处</span>
        </div>
        <p v-if="loading" class="copy-notice">正在读取主题槽位…</p>
        <p v-if="error" class="copy-notice copy-error" role="alert">{{error}}</p>
        <p v-if="message" class="copy-notice" role="status">{{message}}</p>
        <div class="copy-list">
          <AiCopyManual :context="context" :selection="manualSelection" :disabled="busy||applying||loading" @imported="importManual"/>
          <p v-if="!loading && !tasks.length">当前版式没有可生成的文案槽位。可由主题作者在模块清单中声明。</p>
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
        <footer class="copy-footer"><span>生成仅在点击时请求；采用可通过编辑器撤销。</span><button class="btn btn-primary" :disabled="busy || applying || !applicable.length" @click="apply">{{applying?'正在采用…':'采用 '+applicable.length+' 处修改'}}</button></footer>
        </template>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.copy-mode{display:flex;flex-wrap:wrap;gap:6px;padding:10px 24px;border-bottom:1px solid var(--border);flex:none}.copy-mode button{font:inherit;font-size:13px;background:transparent;border:0;padding:8px 14px;color:var(--muted);cursor:pointer;border-radius:6px}.copy-mode button.on{color:var(--fg);background:var(--bg-soft,var(--bg));font-weight:600}
.cost-preview{padding:12px 24px;font-size:12px;line-height:1.7;max-height:270px;overflow:auto;flex-shrink:0;background:var(--bg-soft,var(--bg))}.cost-preview-heading{display:flex;justify-content:space-between;gap:12px}.cost-preview p{margin:5px 0}.cost-preview small{display:block;color:var(--muted)}.cost-numbers{display:flex;flex-wrap:wrap;gap:8px 20px}.cost-numbers b{font-variant-numeric:tabular-nums}.cost-preview .usage-box{margin-top:10px}
.copy-backdrop{position:fixed;inset:0;z-index:1000;background:#17203366;display:flex;align-items:center;justify-content:center;padding:24px}.copy-dialog{width:min(960px,94vw);height:min(900px,92vh);display:flex;flex-direction:column;background:var(--panel,var(--bg));color:var(--fg);border:1px solid var(--border);border-radius:var(--radius,14px);box-shadow:0 22px 80px #0003;overflow:hidden}.copy-heading,.copy-footer{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:18px 24px;border-bottom:1px solid var(--border)}.copy-heading h2{margin:5px 0 0;font-size:21px}.copy-heading small,.copy-footer span{color:var(--muted);font-size:12px}.copy-intro{padding:8px 24px;font-size:13px;line-height:1.7;color:var(--muted)}.copy-intro p{margin:6px 0}.copy-tools{display:flex;align-items:center;flex-wrap:wrap;gap:8px;padding:10px 24px;border-block:1px solid var(--border)}.copy-tools span{font-size:12px}.copy-list>:deep(.manual-copy){flex:none}.copy-list{flex:1;min-height:0;overflow:auto;padding:16px 24px;display:flex;flex-direction:column;gap:14px}.copy-card{border:1px solid var(--border);border-radius:10px;padding:16px;background:var(--bg-soft,var(--bg))}.copy-select{display:flex;align-items:center;gap:10px}.copy-select strong{font-size:14px;flex:1}.copy-select small{font-size:11px;color:var(--muted)}.copy-requirement{font-size:12px;line-height:1.65;color:var(--muted);margin:10px 0}.copy-card textarea{width:100%;resize:vertical;min-height:80px;font:inherit;font-size:14px;line-height:1.8}.copy-meta{display:flex;justify-content:space-between;align-items:center;font-size:12px;color:var(--muted)}details{font-size:12px;color:var(--muted)}summary{cursor:pointer}pre{max-height:220px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere;padding:12px;background:var(--panel-2);border-radius:6px}.copy-notice{padding:5px 24px;margin:5px 0;font-size:13px}.copy-quality{font-size:12px;color:#8a6828;line-height:1.7;margin:8px 0}.copy-error{color:#df5b58;white-space:pre-line;overflow-wrap:anywhere}.copy-footer{border-top:1px solid var(--border);border-bottom:0}
</style>
