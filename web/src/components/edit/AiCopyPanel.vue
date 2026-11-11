<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { fetchCopySlots, generateModuleCopies, type CopyContext, type CopyTask, type CopyResult } from '../../api/ai'
import { settings } from '../../store'

const props = defineProps<{ context: CopyContext; nodeId?: string; memberLabel?: string }>()
const emit = defineEmits<{ (event: 'close'): void; (event: 'apply', rows: CopyResult[]): void }>()
// Freeze the generation source; applying checks the current Scene fingerprints again.
const context = JSON.parse(JSON.stringify(props.context)) as CopyContext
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
const dirty = ref<string[]>([])
const chosen = computed(() => tasks.value.filter(task => selected.value.includes(task.id)))
const ready = computed(() => settings.aiEnabled && !!settings.apiKey.trim() && !!settings.aiModel.trim())
const validDraft = (task: CopyTask) => {
  const count = Array.from((drafts.value[task.id] || '').trim()).length
  return count === 0 || (count >= (task.slot.minChars || 1) && count <= task.slot.maxChars)
}
const applicable = computed(() => tasks.value.filter(task => dirty.value.includes(task.id) && validDraft(task)))
function positionLabel(position:string) {
  return ({'after-heading':'标题下方','after-content':'内容下方',footer:'页尾'} as Record<string,string>)[position] || '主题指定位置'
}
function edit(task: CopyTask, text: string) {
  drafts.value[task.id] = text
  if (!dirty.value.includes(task.id)) dirty.value.push(task.id)
}
async function load() {
  try {
    const result = await fetchCopySlots(context)
    tasks.value = result.tasks.filter(task => !props.nodeId || task.nodeId === props.nodeId)
    batchSize.value = result.batchSize
    selected.value = tasks.value.filter(task => !task.fresh).map(task => task.id)
    drafts.value = Object.fromEntries(tasks.value.map(task => [task.id, task.existing]))
  } catch (cause) { error.value = cause instanceof Error ? cause.message : String(cause) }
  finally { loading.value = false }
}
async function generate() {
  if (!ready.value || busy.value || !chosen.value.length) return
  busy.value = true; stopped.value = false; error.value = ''; message.value = ''; done.value = 0
  const queue = [...chosen.value]
  try {
    for (let offset = 0; offset < queue.length && !stopped.value; offset += batchSize.value) {
      const batch = queue.slice(offset, offset + batchSize.value)
      const result = await generateModuleCopies(context, batch.map(task => task.id), settings)
      for (const row of result.copies) {
        const task = tasks.value.find(task => task.id === row.id)
        if (task && task.fingerprint === row.fingerprint) edit(task, row.text)
      }
      done.value += batch.length
    }
    message.value = stopped.value ? '已停止后续请求，已完成的文案保留在下方。' : '生成完成。可以修改后采用，也可以重新生成选中的槽位。'
  } catch (cause) { error.value = cause instanceof Error ? cause.message : String(cause) }
  finally { busy.value = false }
}
function apply() {
  emit('apply', applicable.value.map(task => ({ id: task.id, nodeId: task.nodeId, slotId: task.slotId,
    member: task.member, fingerprint: task.fingerprint, text: (drafts.value[task.id] || '').trim() })))
  emit('close')
}
onMounted(load)
onBeforeUnmount(() => { stopped.value = true })
</script>

<template>
  <Teleport to="body">
    <div class="copy-backdrop" @click.self="!busy && emit('close')">
      <section class="copy-dialog" role="dialog" aria-modal="true" aria-labelledby="copy-title">
        <header class="copy-heading">
          <div><small>主题提供位置、长度和写作要求</small><h2 id="copy-title">AI 文案工作台</h2></div>
          <button class="btn btn-sm" :disabled="busy" @click="emit('close')">关闭</button>
        </header>
        <div class="copy-intro">
          <p>{{context.scope==='person' ? '为「'+(memberLabel || '当前成员')+'」的已放置模块生成，文案只用于该成员。' : '为群聊报告中已放置、且主题声明了文案槽位的模块生成。'}}</p>
          <p>只发送下方可展开查看的汇总事实和主题要求。不会发送聊天原文、词表、昵称、账号和头像；生成结果采用后随报告导出。</p>
          <p v-if="!ready">先到 <RouterLink to="/settings">设置</RouterLink> 启用 AI 并填写接口、模型和密钥。手动编辑文案不需要 API Key。</p>
        </div>
        <div class="copy-tools">
          <button class="btn btn-sm" :disabled="busy || loading" @click="selected=tasks.map(task=>task.id)">全选</button>
          <button class="btn btn-sm" :disabled="busy || loading" @click="selected=tasks.filter(task=>!task.fresh).map(task=>task.id)">只选缺失或已过期</button>
          <button class="btn btn-sm btn-primary" :disabled="!ready || busy || !chosen.length" @click="generate">一键生成所选 {{chosen.length}} 处</button>
          <button v-if="busy" class="btn btn-sm" :disabled="stopped" @click="stopped=true">{{stopped?'本批完成后停止':'停止后续请求'}}</button>
          <span v-if="busy" role="status">已生成 {{done}} / {{chosen.length}} 处，每批最多 {{batchSize}} 处</span>
        </div>
        <p v-if="loading" class="copy-notice">正在读取主题槽位…</p>
        <p v-if="error" class="copy-notice copy-error" role="alert">{{error}}</p>
        <p v-if="message" class="copy-notice" role="status">{{message}}</p>
        <div class="copy-list">
          <p v-if="!loading && !tasks.length">当前版式没有可生成的文案槽位。可由主题作者在模块清单中声明。</p>
          <article v-for="task in tasks" :key="task.id" class="copy-card">
            <label class="copy-select"><input v-model="selected" type="checkbox" :value="task.id" :disabled="busy"><strong>{{task.label}} · {{task.slot.label}}</strong><small>{{task.fresh?'已有有效文案':task.existing?'数据已变化，原文案暂不展示':'使用主题默认文案'}}</small></label>
            <p class="copy-requirement">{{task.slot.purpose}} · {{task.slot.minChars || 1}}–{{task.slot.maxChars}} 字符 · {{positionLabel(task.slot.position)}}</p>
            <textarea class="input" :value="drafts[task.id]" :disabled="busy" rows="3" :aria-label="task.label+'的'+task.slot.label" @input="edit(task,($event.target as HTMLTextAreaElement).value)"></textarea>
            <div class="copy-meta"><span :class="{'copy-error':!validDraft(task)}">{{Array.from(drafts[task.id] || '').length}} / {{task.slot.maxChars}} 字符</span><button class="btn btn-sm btn-ghost" :disabled="busy" @click="edit(task,'')">恢复主题文案</button></div>
            <details><summary>查看将发送的汇总事实与要求</summary><pre>{{JSON.stringify({template:task.templateContext,requirements:task.slot,facts:task.facts},null,2)}}</pre></details>
          </article>
        </div>
        <footer class="copy-footer"><span>生成仅在点击时请求；采用可通过编辑器撤销。</span><button class="btn btn-primary" :disabled="busy || !applicable.length" @click="apply">采用 {{applicable.length}} 处修改</button></footer>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.copy-backdrop{position:fixed;inset:0;z-index:1000;background:#17203366;display:flex;align-items:center;justify-content:center;padding:24px}.copy-dialog{width:min(960px,94vw);height:min(900px,92vh);display:flex;flex-direction:column;background:var(--panel,var(--bg));color:var(--fg);border:1px solid var(--border);border-radius:var(--radius,14px);box-shadow:0 22px 80px #0003;overflow:hidden}.copy-heading,.copy-footer{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:18px 24px;border-bottom:1px solid var(--border)}.copy-heading h2{margin:5px 0 0;font-size:21px}.copy-heading small,.copy-footer span{color:var(--muted);font-size:12px}.copy-intro{padding:8px 24px;font-size:13px;line-height:1.7;color:var(--muted)}.copy-intro p{margin:6px 0}.copy-tools{display:flex;align-items:center;flex-wrap:wrap;gap:8px;padding:10px 24px;border-block:1px solid var(--border)}.copy-tools span{font-size:12px}.copy-list{flex:1;min-height:0;overflow:auto;padding:16px 24px;display:flex;flex-direction:column;gap:14px}.copy-card{border:1px solid var(--border);border-radius:10px;padding:16px;background:var(--bg-soft,var(--bg))}.copy-select{display:flex;align-items:center;gap:10px}.copy-select strong{font-size:14px;flex:1}.copy-select small{font-size:11px;color:var(--muted)}.copy-requirement{font-size:12px;line-height:1.65;color:var(--muted);margin:10px 0}.copy-card textarea{width:100%;resize:vertical;min-height:80px;font:inherit;font-size:14px;line-height:1.8}.copy-meta{display:flex;justify-content:space-between;align-items:center;font-size:12px;color:var(--muted)}details{font-size:12px;color:var(--muted)}summary{cursor:pointer}pre{max-height:220px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere;padding:12px;background:var(--panel-2);border-radius:6px}.copy-notice{padding:5px 24px;margin:5px 0;font-size:13px}.copy-error{color:#df5b58}.copy-footer{border-top:1px solid var(--border);border-bottom:0}
</style>
