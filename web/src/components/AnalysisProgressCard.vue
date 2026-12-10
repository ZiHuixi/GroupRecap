<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { cancelAnalysis, streamAnalysisProgress } from '../api/analysis'
import type { ActiveAnalysis } from '../api/analysis'
import type { ProgressEvent } from '../api/progress'
import { duration } from '../lib/format'
import WorkspaceIcon from './WorkspaceIcon.vue'
import DiagnosticCard from './DiagnosticCard.vue'
import { type Diagnostic } from '../lib/diagnostics'

const props = defineProps<{ job: ActiveAnalysis }>()
const emit = defineEmits<{ finished: [id: string]; dismiss: []; returnSource: [] }>()
const progress = ref<ProgressEvent>(props.job)
const disconnected = ref('')
const connectionIssue = ref<Diagnostic>()
const actionError = ref('')
const cancels = ref(false)
const cancelRequested = ref(false)
const now = ref(Date.now())
let clock: number | undefined
let stop: (() => void) | undefined

const states: Record<string, string> = {
  queued: '等待其他分析结束', load: '读取聊天记录', measure: '统计消息', publish: '准备报告',
  done: '分析已完成', cancelled: '分析已取消', error: '分析失败', interrupted: '分析已中断',
}
const state = computed(() => {
  if (progress.value.cancelled) return 'cancelled'
  if (progress.value.error) return 'error'
  return progress.value.stage || (progress.value.done ? 'done' : '')
})
const terminal = computed(() => !!progress.value.done || state.value === 'error' || state.value === 'cancelled')
const title = computed(() => props.job.source === 'reanalyze' ? '重新分析' : '新报告分析')
const isCancelling = computed(() => !terminal.value && (cancels.value || cancelRequested.value || progress.value.cancelling))
const phase = computed(() => disconnected.value || connectionIssue.value ? '未能读取进度' : isCancelling.value ? '正在取消…' : states[state.value] || '正在连接分析任务…')
const detail = computed(() => progress.value.error || progress.value.message)
const count = computed(() => {
  const { completedUnits, totalUnits } = progress.value
  return typeof completedUnits === 'number' && typeof totalUnits === 'number' && totalUnits > 0 ? { completed: completedUnits, total: totalUnits } : null
})
const overall = computed(() => Math.max(0, Math.min(.999, progress.value.progress ?? 0)))
function estimateDuration(seconds: number) {
  const interval = seconds < 60 ? 5 : seconds < 3600 ? 30 : 300
  return duration(Math.max(interval, Math.ceil(seconds / interval) * interval))
}
const remaining = computed(() => {
  const { remainingSeconds, remainingRange, estimateAt } = progress.value
  if (remainingSeconds == null || estimateAt == null) return '正在测算'
  const age = Math.max(0, now.value / 1000 - estimateAt)
  const high = (remainingRange?.maxSeconds ?? remainingSeconds) - age
  if (high <= 0) return '正在更新估时'
  const low = (remainingRange?.minSeconds ?? remainingSeconds) - age
  const upper = estimateDuration(high)
  if (low <= 0) return `不到 ${upper}`
  const lower = estimateDuration(low)
  return lower === upper ? `约 ${upper}` : `约 ${lower}–${upper}`
})
const source = computed(() => {
  if (props.job.source === 'history') return { name: 'history', query: { task: props.job.task } }
  if (props.job.source === 'wechat') return { name: 'wechat' }
  if (props.job.source === 'archive') return { name: 'history' }
  if (props.job.parent) return { name: 'editor', params: { id: props.job.parent } }
  return null
})
const next = computed(() => ({ name: props.job.source === 'reanalyze' ? 'editor' : 'candidates', params: { id: props.job.analysisId } }))

function update(event: ProgressEvent) {
  if (terminal.value) return
  connectionIssue.value = event.connectionIssue
  if (event.connectionIssue) return
  if (event.cancelling) cancelRequested.value = true
  if (event.revision != null && progress.value.revision != null && event.revision < progress.value.revision) return
  progress.value = event
  if (terminal.value) {
    cancels.value = false
    stop?.()
    if (state.value === 'done') emit('finished', props.job.analysisId)
  }
}

function connect() {
  stop?.()
  disconnected.value = ''
  connectionIssue.value = undefined
  actionError.value = ''
  stop = streamAnalysisProgress(props.job.analysisId, update, error => {
    disconnected.value = error.message
    cancels.value = false
  })
}

async function cancel() {
  cancels.value = true
  actionError.value = ''
  try { update(await cancelAnalysis(props.job.analysisId)) }
  catch (err) { actionError.value = err instanceof Error ? err.message : String(err) }
  finally { cancels.value = false }
}

onMounted(() => {
  if (!terminal.value) connect()
  clock = window.setInterval(() => { now.value = Date.now() }, 1000)
})
onBeforeUnmount(() => {
  stop?.()
  if (clock !== undefined) window.clearInterval(clock)
})
</script>

<template>
  <article class="analysis-card">
    <span class="task-icon"><WorkspaceIcon name="progress" :size="20" /></span>
    <div class="task-body">
      <header>
        <strong>{{ title }}</strong>
        <span class="muted num">{{ job.analysisId }}</span>
      </header>
      <div class="task-status" role="status">
        <strong>{{ phase }}</strong>
        <p v-if="detail && detail !== phase && !disconnected && !progress.error" class="muted">{{ detail }}</p>
        <ul v-if="!terminal && !disconnected && progress.activeSteps?.length" class="task-steps" aria-label="正在执行">
          <li v-for="step in progress.activeSteps" :key="step">{{ step }}</li>
        </ul>
      </div>
      <template v-if="!terminal && !disconnected && !connectionIssue && state && state !== 'queued'">
        <progress :value="overall" :max="1" aria-label="分析总体进度" />
        <dl class="task-metrics">
          <div><dt>总体进度</dt><dd>{{ Math.floor(overall * 100) }}%</dd></div>
          <div v-if="count"><dt>{{ progress.stepLabel || '已处理' }}</dt><dd>{{ count.completed.toLocaleString('zh-CN') }} / {{ count.total.toLocaleString('zh-CN') }} {{ progress.unitLabel }}</dd></div>
          <div v-if="progress.elapsedSeconds !== undefined"><dt>已用</dt><dd>{{ duration(progress.elapsedSeconds) }}</dd></div>
          <div v-if="!isCancelling"><dt>预计总剩余</dt><dd>{{ remaining }}</dd></div>
        </dl>
      </template>
      <p v-if="progress.error || disconnected || actionError" class="desk-alert" role="alert">{{ progress.error || disconnected || actionError }}</p>
      <DiagnosticCard v-if="progress.diagnostic || connectionIssue" :diagnostic="(progress.diagnostic || connectionIssue)!" />
      <div class="desk-actions task-actions">
        <RouterLink v-if="terminal && state === 'done'" class="btn btn-primary btn-sm" :to="next">{{ job.source === 'reanalyze' ? '打开报告' : '开始文字审核' }}</RouterLink>
        <RouterLink v-else-if="(terminal || disconnected) && source" class="btn btn-sm" :to="source" @click="$emit('returnSource')">返回数据来源</RouterLink>
        <button v-if="terminal" class="btn btn-sm btn-ghost" @click="$emit('dismiss')">关闭</button>
        <button v-else-if="disconnected" class="btn btn-sm" @click="connect">重新连接</button>
        <button v-else class="btn btn-sm" :disabled="isCancelling" @click="cancel">取消分析</button>
      </div>
    </div>
  </article>
</template>

<style scoped>
.analysis-card { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 12px; padding: 16px; border: 1px solid var(--border); border-radius: var(--radius); background: var(--panel); }
.task-icon { display: grid; width: 38px; height: 38px; place-items: center; background: var(--accent-soft); color: var(--accent); border-radius: var(--radius-sm); }
.task-body { display: grid; gap: 9px; align-content: start; }
header { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 4px 10px; }
header span, .task-status p, .task-metrics, .task-steps { font-size: var(--text-sm); }
.task-status p { margin: 2px 0 0; }
.task-steps { display: flex; flex-wrap: wrap; gap: 5px 7px; list-style: none; padding: 0; margin: 6px 0 0; }
.task-steps li { background: var(--accent-soft); border-radius: var(--radius-sm); padding: 2px 7px; }
progress { display: block; width: 100%; height: 6px; accent-color: var(--accent); }
.task-metrics { display: flex; flex-wrap: wrap; gap: 5px 16px; margin: 0; font-variant-numeric: tabular-nums; }
.task-metrics div { display: flex; gap: 6px; }
.task-metrics dt { color: var(--muted); }
.task-metrics dd { margin: 0; }
.task-actions { flex-wrap: wrap; }
@media (max-width: 640px) { .analysis-card { padding: 12px; gap: 8px; } }
</style>
