<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import ParamPanel from './ParamPanel.vue'
import { fetchItemParameters, reanalyzeItems } from '../../api/params'
import type { ParamGroup, ParamSpec } from '../../types'
import type { AnalysisParameters, InputSettings, ItemParams, JsonValue, ParameterSpec } from '../../types/analysis'

const props = defineProps<{ settings: AnalysisParameters; disabled?: boolean; createMode?: boolean; initialSpecs?: Record<string, ParameterSpec[]>; showDates?: boolean; initialItem?: string }>()
const emit = defineEmits<{ (e: 'dirty', keys: string[]): void; (e: 'created', id: string): void;
  (e: 'configuration', params: ItemParams, input: InputSettings): void }>()
const clone = <T,>(value: T): T => value === undefined ? value : JSON.parse(JSON.stringify(value)) as T
const selected = ref(props.initialItem || (props.createMode ? 'word.cloud' : props.settings.items[0]?.id ?? ''))
watch(() => props.initialItem, id => { if(id){selected.value=id;open.value=true} })
const drafts = ref<ItemParams>(clone(props.settings.values))
const forced = ref<Record<string, string[]>>({})
const specs = ref<Record<string, ParameterSpec[]>>(props.initialSpecs ?? {})
const filters = ref(clone(props.settings.inputSettings.filters ?? {}))
const date = (ms?: number) => ms ? new Date(ms + 28800000).toISOString().slice(0, 10) : ''
const start = ref(date(props.settings.inputSettings.startMs))
const end = ref(date(props.settings.inputSettings.endMs))
const open = ref(!!props.initialItem)
const box = ref<HTMLDetailsElement | null>(null)
const loading = ref(false)
const busy = ref(false)
const error = ref('')
const created = ref('')
const groupNames: Record<string, string> = { segment: '分词与文本清洗', words: '词频与质量筛选', collapse: '复读折叠',
  night: '深夜定义', samples: '样本门槛', threshold: '算法阈值', thresholds: '算法阈值', topWords: '热词范围', chains: '接龙', repeat: '复读',
  memes: '梗发现', shortmeme: '短梗', numerics: '数字串', emoji: '表情分析', wordpair: '拼词建议', analyze: '分析选项' }

function control(spec: ParameterSpec, key = spec.key): ParamSpec {
  return { ...spec, key, kind: spec.kind === 'hour' ? 'int' : spec.kind === 'text' ? 'str' : spec.kind,
    min: spec.min ?? undefined, max: spec.max ?? undefined, step: spec.step ?? undefined }
}
const groups = computed<ParamGroup[]>(() => {
  const result = new Map<string, ParamGroup>()
  for (const spec of specs.value[selected.value] ?? []) {
    const key = spec.group || 'algorithm'
    if (!result.has(key)) result.set(key, { key, label: groupNames[key] || '算法参数', hint: '', params: [] })
    result.get(key)!.params.push(control(spec))
  }
  return [...result.values()]
})
const filterGroups = computed<ParamGroup[]>(() => [{ key: 'report', label: '整份报告的筛选', hint: '这些设置会影响所有分析项使用的消息。',
  params: props.settings.filters.map(spec => control(spec, spec.field)) }])
const currentValues = computed(() => drafts.value[selected.value] ?? {})
const baseline = computed(() => props.settings.values[selected.value] ?? {})
const hidden = computed(() => props.settings.redactedParams.some(row => row.itemId === selected.value))
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b)
const changes = computed<ItemParams>(() => {
  const result: ItemParams = {}
  for (const [itemId, values] of Object.entries(drafts.value)) {
    for (const [key, value] of Object.entries(values)) {
      if (!same(value, props.settings.values[itemId]?.[key]) || forced.value[itemId]?.includes(key)) {
        (result[itemId] ??= {})[key] = value
      }
    }
  }
  return result
})
const inputChanges = computed<InputSettings>(() => {
  const result: InputSettings = {}
  for (const [key, value] of Object.entries(filters.value)) {
    if (!same(value, props.settings.inputSettings.filters?.[key])) (result.filters ??= {})[key] = value
  }
  if (start.value !== date(props.settings.inputSettings.startMs)) result.startMs = start.value ? Date.parse(start.value + 'T00:00:00+08:00') : 0
  if (end.value !== date(props.settings.inputSettings.endMs)) result.endMs = end.value ? Date.parse(end.value + 'T23:59:59.999+08:00') : 0
  return result
})
const dirty = computed(() => [...Object.entries(changes.value).flatMap(([id, values]) => Object.keys(values).map(key => id + '/' + key)),
  ...Object.keys(inputChanges.value).map(key => 'report/' + key)])
watch(dirty, value => emit('dirty', value), { immediate: true })
watch([drafts, filters, start, end], () => {
  if (props.createMode) emit('configuration', clone(drafts.value), { filters: clone(filters.value),
    startMs: start.value ? Date.parse(start.value + 'T00:00:00+08:00') : 0,
    endMs: end.value ? Date.parse(end.value + 'T23:59:59.999+08:00') : 0 })
}, { deep: true, immediate: true })

watch(selected, async id => {
  if (!id || specs.value[id]) return
  loading.value = true
  error.value = ''
  try {
    const data = await fetchItemParameters(props.settings.analysisId, id)
    specs.value = { ...specs.value, [id]: data.specs }
  } catch (cause) {
    if (selected.value === id) error.value = cause instanceof Error ? cause.message : String(cause)
  } finally {
    if (selected.value === id) loading.value = false
  }
}, { immediate: true })

function update(values: Record<string, unknown>) {
  drafts.value = { ...drafts.value, [selected.value]: values as Record<string, JsonValue> }
}
function undoGroup(group: string) {
  const next = { ...currentValues.value }
  const keys = (specs.value[selected.value] ?? []).filter(spec => (spec.group || 'algorithm') === group).map(spec => spec.key)
  for (const key of keys) next[key] = clone(baseline.value[key])
  forced.value = { ...forced.value, [selected.value]: (forced.value[selected.value] ?? []).filter(key => !keys.includes(key)) }
  update(next)
}
function defaults() {
  const values = Object.fromEntries((specs.value[selected.value] ?? []).map(spec => [spec.key, clone(spec.default)]))
  update(values)
  forced.value = { ...forced.value, [selected.value]: Object.keys(values) }
}
function undoAll() {
  drafts.value = clone(props.settings.values)
  forced.value = {}
  filters.value = clone(props.settings.inputSettings.filters ?? {})
  start.value = date(props.settings.inputSettings.startMs)
  end.value = date(props.settings.inputSettings.endMs)
}
function undoFilters() {
  filters.value = clone(props.settings.inputSettings.filters ?? {})
}
function updateFilters(values: Record<string, unknown>) {
  filters.value = values as typeof filters.value
}
async function run() {
  if (!dirty.value.length || busy.value || props.disabled) return
  busy.value = true
  error.value = ''
  try {
    const next = await reanalyzeItems(props.settings.analysisId, changes.value,
      Object.keys(inputChanges.value).length ? inputChanges.value : undefined)
    created.value = next.analysisId
    undoAll()
    emit('created', next.analysisId)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : String(cause)
  } finally {
    busy.value = false
  }
}
function expand() {
  open.value = true
  box.value?.scrollIntoView({ block: 'center', behavior: 'smooth' })
}
defineExpose({ expand })
</script>

<template>
  <details ref="box" class="item-params card" :open="open" @toggle="open = ($event.target as HTMLDetailsElement).open">
    <summary><strong>分析参数</strong><span class="tiny muted">{{ dirty.length ? dirty.length + ' 项改动尚未应用' : '每个分析项单独设置' }}</span></summary>
    <div v-show="open" class="item-body">
      <p class="tiny muted">算法和预处理参数只影响所选分析项；消息范围与成员筛选影响整份报告。{{ createMode ? '生成后也能继续逐项调整。' : '重新分析会保留当前版本。' }}</p>
      <label class="item-select">分析项 <select v-model="selected" aria-label="分析项" :disabled="busy || disabled"><option v-for="item in settings.items" :key="item.id" :value="item.id">{{ item.name }}</option></select></label>
      <p v-if="loading" class="tiny muted">正在读取参数…</p>
      <p v-if="hidden" class="tiny muted">部分词典位置已隐藏。不修改这些字段时，会沿用原设置；“使用默认参数”会明确重置它们。</p>
      <ParamPanel v-if="!loading || groups.length" :key="selected" :groups="groups" :values="currentValues" :defaults="baseline" :disabled="busy || disabled" reset-label="整组撤销" :baseline-label="createMode ? '初始设置' : '当前分析'" @update:values="update" @reset-group="undoGroup" />
      <button class="btn btn-sm btn-ghost" :disabled="busy || loading || disabled" @click="defaults">所选项使用默认参数</button>
      <details class="report-scope"><summary>整份报告的消息范围与成员筛选</summary>
        <div v-if="showDates !== false" class="date-fields"><label>开始日期 <input v-model="start" type="date" :disabled="busy || disabled"></label><label>结束日期 <input v-model="end" type="date" :disabled="busy || disabled"></label></div>
        <p v-if="settings.inputSettingsRedacted" class="tiny muted">精确范围或成员标识已隐藏。未修改的设置会沿用原值；匿名成员可使用报告中的“群友”标识。</p>
        <ParamPanel :groups="filterGroups" :values="filters" :defaults="settings.inputSettings.filters" :disabled="busy || disabled" reset-label="撤销筛选改动" baseline-label="当前分析" @update:values="updateFilters" @reset-group="undoFilters" />
      </details>
      <p v-if="error" class="item-error" role="alert">{{ error }}</p>
      <p v-if="created" class="tiny"><RouterLink :to="{ name: 'candidates', params: { id: created } }">打开新分析的候选</RouterLink></p>
      <div class="actions"><button class="btn btn-sm btn-ghost" :disabled="busy || disabled" @click="undoAll">撤销全部改动</button><button v-if="!createMode" class="btn btn-sm btn-primary" :disabled="busy || disabled || !dirty.length" @click="run">{{ busy ? '正在重新分析…' : '应用改动并生成新分析' }}</button></div>
    </div>
  </details>
</template>

<style scoped>
.item-params { padding: 0; }
summary { cursor: pointer; padding: 14px; display: flex; gap: 16px; align-items: center; }
.item-body { display: grid; gap: 14px; padding: 0 14px 14px; }
.item-select { display: flex; align-items: center; gap: 12px; }
select, input { border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--panel); color: inherit; padding: 7px; }
select { min-width: 180px; max-width: 100%; }
.report-scope { border-top: 1px solid var(--border); }
.date-fields, .actions { display: flex; gap: 12px; flex-wrap: wrap; }
.date-fields label { display: grid; gap: 6px; }
.item-error { color: var(--danger, #b53939); }
</style>
