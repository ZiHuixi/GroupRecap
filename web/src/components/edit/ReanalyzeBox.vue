<script setup lang="ts">
// 重新分析（§1.6 参数全开放的最后一块）。
//
// 页面已经有一份候选包了，这时改参数不用整条流水线重跑：
// 后端按注册表算出「这次脏了哪几层」，只重跑那几层（见 app/core/params.py 的 expand）。
// 比如只把榜单行数从 10 改成 20 = 只重跑 render（约 0.3 秒）；动过滤开关才会整条重来（约 15 秒）。
//
// 本组件只负责把「代价」讲清楚，不替用户判断要不要重跑：
// 改了什么 → 脏几层 → 大约几秒，都摆在按钮上。
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import ParamPanel from './ParamPanel.vue'
import ItemParametersBox from './ItemParametersBox.vue'
import { fetchParams, fetchAnalysisParameters, reanalyze, saveParamDefaults } from '../../api/params'
import { ApiError } from '../../api/http'
import type { AnalysisParameters } from '../../types/analysis'
import { streamProgress } from '../../api/reports'
import { changedKeys, describeLayers, estimateSeconds, layersFor, secondsText } from '../../lib/params'
import type { ParamGroup, ParamLayer, ParamSpec } from '../../types'

const props = defineProps<{ reportId: string; disabled?: boolean }>()
const emit = defineEmits<{
  (e: 'done', layers: string[]): void
  //: 「改了几个参数还没重跑」——取舍页导出前要拿它拦一下：参数改了但没重跑，
  //: 导出的仍是上一次分析的结果。判定只在这里做一次，父组件不重复算。
  (e: 'dirty', keys: string[]): void
  (e: 'created', id: string): void
}>()

const loading = ref(true)
const native = ref<AnalysisParameters | null>(null)
const nativeBox = ref<{ expand: () => void } | null>(null)
const error = ref('')
const groups = ref<ParamGroup[]>([])
const layers = ref<ParamLayer[]>([])
const values = ref<Record<string, unknown>>({})
//: 这份报告当前用的那一组（后端快照）。「改了没有」必须和它比 —— 拿默认值当
//: 基数的话，报告本身偏离默认的那几项一进页面就被算成「改动」，按钮亮着，
//: 点下去后端却回「参数没有变化」。
const reportValues = ref<Record<string, unknown>>({})
const defaults = ref<Record<string, unknown>>({})
const saved = ref<Record<string, unknown>>({})

const open = ref(false)
const busy = ref(false)
const message = ref('')
const progress = ref(0)
const stage = ref('')
const ranLayers = ref<string[]>([])
const saveMessage = ref('')

let cancelStream: (() => void) | null = null

/** 注册表顺序（也是「改了哪些参数」的显示顺序）。 */
const keyOrder = computed(() => {
  const out: string[] = []
  for (const group of groups.value) for (const spec of group.params) out.push(spec.key)
  return out
})

const specMap = computed(() => {
  const map = new Map<string, ParamSpec>()
  for (const group of groups.value) for (const spec of group.params) map.set(spec.key, spec)
  return map
})

const costMap = computed(() => {
  const map = new Map<string, number>()
  for (const layer of layers.value) map.set(layer.key, layer.cost)
  return map
})

/** 与报告当前那一组比，哪些参数变了（含数组逐项比较，与后端 changed_keys 同一口径）。 */
const changed = computed(() => changedKeys(values.value, reportValues.value, keyOrder.value))
/** 这次要重跑哪几层（前端按注册表镜像算，最终以后端返回的 layers 为准）。 */
const dirtyLayers = computed(() => layersFor(changed.value, specMap.value))
const estimate = computed(() => estimateSeconds(dirtyLayers.value, costMap.value))
const layerText = computed(() => describeLayers(dirtyLayers.value, layers.value))
const costText = computed(() => secondsText(estimate.value))

const canRun = computed(
  () => !busy.value && !props.disabled && changed.value.length > 0 && !!props.reportId
)

watch(changed, (keys) => emit('dirty', keys), { immediate: true })

async function load() {
  const id = props.reportId
  if (!id) return
  loading.value = true
  error.value = ''
  native.value = null
  groups.value = []
  try {
    try {
      const parameters = await fetchAnalysisParameters(id)
      if (id !== props.reportId) return
      native.value = parameters
      return
    } catch (cause) {
      if (!(cause instanceof ApiError) || cause.status !== 404) throw cause
    }
    const payload = await fetchParams(id)
    if (id !== props.reportId) return
    groups.value = payload.groups
    layers.value = payload.layers
    values.value = { ...payload.values }
    reportValues.value = { ...payload.values }
    defaults.value = { ...payload.defaults }
    saved.value = { ...payload.saved }
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err)
  } finally {
    loading.value = false
  }
}

onMounted(load)
watch(() => props.reportId, load)
onBeforeUnmount(() => {
  if (cancelStream) cancelStream()
})

function onValues(next: Record<string, unknown>) {
  values.value = next
}

/** 外面（取舍页导出前拦下的那条路）把盒子展开并滚到眼前。 */
const boxRef = ref<HTMLDetailsElement | null>(null)
function expand() {
  if (native.value) {
    nativeBox.value?.expand()
    return
  }
  open.value = true
  boxRef.value?.scrollIntoView({ block: 'center', behavior: 'smooth' })
}
defineExpose({ expand })

/** 撤销某一组：把这一组的可写参数改回「这份报告当前用的值」。 */
function resetGroup(group: string) {
  const next = { ...values.value }
  for (const item of groups.value) {
    if (item.key !== group) continue
    for (const spec of item.params) if (!spec.derived) next[spec.key] = reportValues.value[spec.key]
  }
  values.value = next
}

/** 撤销全部改动，回到这份报告当前用的那一组。 */
function resetAll() {
  values.value = { ...reportValues.value }
  message.value = ''
}

/** 全部改回出厂默认 —— 「这份报告也按标准参数重来一遍」。 */
function toFactory() {
  values.value = { ...defaults.value }
  message.value = ''
}

async function storeAsDefault() {
  saveMessage.value = ''
  try {
    saved.value = await saveParamDefaults(values.value)
    saveMessage.value = '已存成我的默认，下次上传会自动带这一组'
  } catch (err) {
    saveMessage.value = err instanceof Error ? err.message : String(err)
  }
}

async function run() {
  if (!canRun.value) return
  busy.value = true
  error.value = ''
  message.value = ''
  ranLayers.value = []
  progress.value = 0
  stage.value = '提交参数'
  try {
    const result = await reanalyze(props.reportId, values.value)
    if (result.stage === 'unchanged') {
      message.value = result.message || '参数没有变化，不用重跑'
      busy.value = false
      return
    }
    ranLayers.value = result.layers
    stage.value = '等待后端开始'
    cancelStream = streamProgress(
      props.reportId,
      (evt) => {
        if (typeof evt.progress === 'number' && Number.isFinite(evt.progress)) {
          progress.value = Math.max(progress.value, Math.min(1, evt.progress))
        }
        if (evt.stage) stage.value = String(evt.stage)
        if (Array.isArray(evt.layers) && evt.layers.length) ranLayers.value = evt.layers
        if (evt.cancelled) {
          cancelStream = null
          busy.value = false
          message.value = '这次重新分析被取消了（报告还是上一版）'
          return
        }
        if (evt.error) {
          cancelStream = null
          busy.value = false
          error.value = String(evt.error)
          return
        }
        if (evt.done) {
          cancelStream = null
          busy.value = false
          progress.value = 1
          message.value = '重新分析完成，这一页已经是新结果'
          void load()
          emit('done', ranLayers.value)
        }
      },
      (err) => {
        cancelStream = null
        busy.value = false
        error.value = err.message
      }
    )
  } catch (err) {
    busy.value = false
    error.value = err instanceof Error ? err.message : String(err)
  }
}
</script>

<template>
  <ItemParametersBox v-if="native" :key="native.analysisId" ref="nativeBox" :settings="native" :disabled="disabled" @dirty="emit('dirty', $event)" @created="emit('created', $event)" />
  <details v-else ref="boxRef" class="re-box" :open="open" @toggle="(e) => { open = (e.target as HTMLDetailsElement).open }">
    <summary class="re-head">
      <span class="re-title">分析参数</span>
      <span class="tiny muted">
        {{ changed.length ? changed.length + ' 项改动还没重跑' : '与这份报告一致' }}
      </span>
      <span v-if="loading" class="tiny muted">正在读…</span>
      <span v-else-if="changed.length" class="pill pill-accent2">要重跑 {{ layerText }}</span>
    </summary>

    <div v-show="open" class="re-body">
      <p v-if="error" class="re-alert" role="alert">{{ error }}</p>
      <p v-else-if="loading" class="tiny muted">正在读参数注册表…</p>

      <template v-else>
        <ParamPanel
          :groups="groups"
          :values="values"
          :defaults="reportValues"
          :layers="layers"
          :disabled="busy || disabled"
          reset-label="整组撤销"
          @update:values="onValues"
          @reset-group="resetGroup"
        />

        <div class="re-actions">
          <button class="btn btn-sm btn-ghost" type="button" :disabled="busy" @click="resetAll">
            撤销全部改动
          </button>
          <button class="btn btn-sm btn-ghost" type="button" :disabled="busy" @click="toFactory">
            全部改回出厂默认
          </button>
          <button class="btn btn-sm btn-ghost" type="button" :disabled="busy" @click="storeAsDefault">
            存成我的默认
          </button>
          <span v-if="saveMessage" class="tiny muted">{{ saveMessage }}</span>
          <span class="re-spacer"></span>
          <span class="tiny muted re-cost">
            <template v-if="changed.length">
              这次会重跑：<b>{{ layerText }}</b>（约 {{ costText }}）
            </template>
            <template v-else>还没改过参数</template>
          </span>
          <button class="btn btn-primary btn-sm" type="button" :disabled="!canRun" @click="run">
            {{ busy ? '正在重跑…' : changed.length ? '重新分析（约 ' + costText + '）' : '重新分析' }}
          </button>
        </div>

        <div v-if="busy || progress > 0" class="re-progress">
          <div class="re-progress-head">
            <span class="tiny">{{ stage || '准备中' }}</span>
            <span class="tiny muted num">{{ Math.round(progress * 100) }}%</span>
          </div>
          <div class="re-track"><i :style="{ width: Math.max(2, progress * 100) + '%' }"></i></div>
          <p v-if="ranLayers.length" class="tiny muted">
            实际重跑：{{ describeLayers(ranLayers, layers) }}
          </p>
        </div>

        <p v-if="message" class="re-ok">{{ message }}</p>
      </template>
    </div>
  </details>
</template>

<style scoped>
.re-box {
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--panel-2);
  padding: 0 14px;
}

.re-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  flex-wrap: wrap;
  padding: 11px 0;
  cursor: pointer;
  list-style: none;
}

.re-head::-webkit-details-marker {
  display: none;
}

.re-head::before {
  content: '▸';
  opacity: 0.6;
  transition: transform 0.16s var(--ease);
}

.re-box[open] .re-head::before {
  transform: rotate(90deg);
}

.re-title {
  font-weight: 700;
  font-size: 13.5px;
}

.re-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 4px 0 14px;
}

.re-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.re-spacer {
  flex: 1;
  min-width: 12px;
}

.re-cost b {
  font-weight: 600;
}

.re-alert {
  padding: 10px 14px;
  border-radius: var(--radius-sm);
  border: 1px solid color-mix(in srgb, #ff6b6b 45%, var(--border));
  background: color-mix(in srgb, #ff6b6b 12%, var(--panel));
  font-size: 13.5px;
  margin: 0;
}

.re-ok {
  margin: 0;
  font-size: 13px;
  color: var(--accent);
}

.re-progress {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.re-progress-head {
  display: flex;
  justify-content: space-between;
  gap: 10px;
}

.re-track {
  height: 6px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--fg) 10%, transparent);
  overflow: hidden;
}

.re-track i {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: linear-gradient(90deg, var(--accent), var(--accent-2));
  transition: width 0.25s var(--ease);
}
</style>
