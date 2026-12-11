<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { recoveryLabels, serializeDiagnostic, stages, type Diagnostic } from '../lib/diagnostics'

const props = defineProps<{ diagnostic: Diagnostic; preview?: boolean }>()
const text = computed(() => serializeDiagnostic(props.diagnostic))
const manual = ref(false)
const copied = ref(false)
const field = ref<HTMLTextAreaElement>()
const runtimeDetails = computed(() => {
  const evidence = props.diagnostic.evidence || {}
  const kinds: Record<string, string> = {
    cannot_read_property: '读取属性失败', not_callable: '调用了不可调用的值',
    undefined_variable: '引用了未定义变量', failed_fetch: '网络请求失败', other: '未分类异常',
  }
  const phases: Record<string, string> = {
    render: '渲染组件', component_update: '更新组件', lifecycle: '组件生命周期', watcher: '侦听器',
    event_handler: '事件处理', scheduler: '渲染调度', setup: '组件初始化', unknown: '未知阶段',
  }
  const details: string[] = []
  if (typeof evidence.exceptionType === 'string') details.push(evidence.exceptionType)
  if (typeof evidence.errorKind === 'string') details.push(kinds[evidence.errorKind] || evidence.errorKind)
  if (typeof evidence.vueInfo === 'string') details.push(phases[evidence.vueInfo] || evidence.vueInfo)
  if (typeof evidence.componentName === 'string') details.push(`组件 ${evidence.componentName}`)
  if (typeof evidence.sourceFile === 'string') {
    details.push(`代码位置 ${evidence.sourceFile}${typeof evidence.sourceLine === 'number' ? `:${evidence.sourceLine}` : ''}`)
  }
  if (typeof evidence.field === 'string') {
    const shape = typeof evidence.valueShape === 'string' ? `/${evidence.valueShape}` : ''
    const kind = typeof evidence.valueType === 'string' ? ` (${evidence.valueType}${shape})` : ''
    details.push(`字段 ${evidence.field}${kind}`)
  }
  if (typeof evidence.entryIndex === 'number' && typeof evidence.pageSize === 'number') {
    details.push(`第 ${evidence.entryIndex}/${evidence.pageSize} 条`)
  }
  if (typeof evidence.invalidCount === 'number' && typeof evidence.validCount === 'number') {
    details.push(`异常 ${evidence.invalidCount} / 有效 ${evidence.validCount}`)
  }
  if (typeof evidence.sequenceDelta === 'number') details.push(`序号差 +${evidence.sequenceDelta}`)
  if (typeof evidence.timeDeltaSeconds === 'number') {
    const dir = evidence.direction === 'before' ? '早于' : evidence.direction === 'after' ? '晚于' : '偏离'
    details.push(`时间${dir} ${evidence.timeDeltaSeconds}s`)
  }
  if (typeof evidence.queryMode === 'string') details.push(`查询 ${evidence.queryMode}`)
  const peak = evidence.peakJobCommitBytes, limit = evidence.jobMemoryLimitBytes
  if (typeof peak === 'number' && typeof limit === 'number' && limit > 0) {
    const gib = (value: number) => (value / 1024 ** 3).toFixed(2)
    details.push(`峰值内存 ${gib(peak)} / ${gib(limit)} GiB (${Math.round(peak / limit * 100)}%)`)
  }
  if (typeof evidence.maxWorkers === 'number') {
    details.push(typeof evidence.initialMaxWorkers === 'number' && evidence.initialMaxWorkers !== evidence.maxWorkers
      ? `进程数 ${evidence.initialMaxWorkers}→${evidence.maxWorkers}（已降级重试）` : `进程数 ${evidence.maxWorkers}`)
  }
  if (evidence.memoryLimitHit === 'job' || evidence.memoryLimitHit === 'process') {
    details.push('系统已拒绝超出内存上限的分配')
  }
  if (typeof evidence.itemId === 'string') details.push(`计算项 ${evidence.itemId}`)
  if (typeof evidence.exitCode === 'number' && evidence.exitCode !== 0) {
    details.push(`退出码 0x${(evidence.exitCode >>> 0).toString(16)}`)
  }
  return details
})
watch(() => props.diagnostic.id, () => { manual.value = false; copied.value = false })

async function copy() {
  try {
    await navigator.clipboard.writeText(text.value)
    copied.value = true
  } catch {
    manual.value = true
    await nextTick()
    field.value?.focus()
    field.value?.select()
  }
}
</script>

<template>
  <section class="desk-alert diagnostic" aria-label="操作诊断">
    <strong>{{ stages[diagnostic.stage] || diagnostic.stage }} · {{ diagnostic.message }}</strong>
    <p>{{ recoveryLabels[diagnostic.recoveryState] || recoveryLabels.unknown }}。{{ diagnostic.nextAction }}。</p>
    <p v-if="runtimeDetails.length" class="tiny">{{ runtimeDetails.join(' · ') }}</p>
    <p class="tiny muted">{{ diagnostic.code }} · <code>{{ diagnostic.id }}</code></p>
    <div class="desk-actions">
      <button class="btn btn-sm" type="button" @click="copy">{{ copied ? '已复制诊断' : '复制诊断' }}</button>
      <slot />
    </div>
    <textarea v-if="manual || preview" ref="field" class="input diagnostic-text" aria-label="脱敏诊断内容"
      :value="text" rows="8" readonly spellcheck="false" />
  </section>
</template>

<style scoped>
.diagnostic { display: grid; gap: 5px; overflow-wrap: anywhere; }
.diagnostic p { margin: 0; }
.diagnostic-text { width: 100%; font-family: monospace; }
</style>
