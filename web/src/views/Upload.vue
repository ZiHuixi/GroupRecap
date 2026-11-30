<script setup lang="ts">
import WorkspaceIcon from '../components/WorkspaceIcon.vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { fetchAnalysisCatalog, startAnalysis } from '../api/analysis'
import { fetchParamSchema } from '../api/params'
import AnalysisPrivacy from '../components/AnalysisPrivacy.vue'
import SourceHeading from '../components/SourceHeading.vue'
import ItemParametersBox from '../components/edit/ItemParametersBox.vue'
import { bytes } from '../lib/format'
import { analysisDateRange, progressRoute } from '../lib/report-workflow'
import type { AnalysisParameters, InputSettings, ItemParams, JsonValue, ParameterSpec, Privacy } from '../types/analysis'

const router = useRouter()
let closed = false

const jsonFile = ref<File>()
const dragging = ref(false)
const busy = ref(false)
const errorMsg = ref('')

const initialSettings = ref<AnalysisParameters | null>(null)
const itemSpecs = ref<Record<string, ParameterSpec[]>>({})
const itemParams = ref<ItemParams>({})
const inputSettings = ref<InputSettings>({})
const paramsLoading = ref(false)
const paramsError = ref('')
// 留空时分析整份导出，日期按北京时间解释。
const startDate = ref('')
const endDate = ref('')

const dateRangeInvalid = computed(
  () => !!startDate.value && !!endDate.value && startDate.value > endDate.value
)

//: 隐私档在**生成时**生效：被隐藏的字段不会写进分析快照。
//: 所以这个是「一次性选择」，改它必须重新分析，不存在「切个开关看效果」。
const privacy = ref<Privacy>({mode:'share',hide:[]})

const canStart = computed(() => !!jsonFile.value && !busy.value && !dateRangeInvalid.value && !!initialSettings.value)

function pickJson() {
  const input = document.createElement('input')
  input.type = 'file'
  input.accept = '.json,application/json'
  input.onchange = () => {
    if (input.files?.length) acceptJson(Array.from(input.files))
  }
  input.click()
}

function acceptJson(files: File[]) {
  errorMsg.value = ''
  const file = files[0]
  if (!file || files.length !== 1 || !/\.json$/i.test(file.name)) {
    errorMsg.value = '请选择一个 .json 聊天记录文件'
    return
  }
  jsonFile.value = file
}

function onDrop(e: DragEvent) {
  dragging.value = false
  if (busy.value) return
  errorMsg.value = ''
  const files = Array.from(e.dataTransfer?.files ?? [])
  if (!files.length) return
  acceptJson(files)
}

async function loadParams() {
  if (paramsLoading.value || initialSettings.value) return
  paramsLoading.value = true
  paramsError.value = ''
  try {
    const [catalog, payload] = await Promise.all([fetchAnalysisCatalog(), fetchParamSchema()])
    const values: ItemParams = {}
    const specs: Record<string, ParameterSpec[]> = {}
    for (const item of catalog.items) {
      specs[item.id] = item.keys.map(key => catalog.params[key])
      values[item.id] = Object.fromEntries(item.keys.map(key => [key, (payload.saved[key] ?? catalog.params[key].default) as JsonValue]))
    }
    const filters = { ...catalog.inputSettings.filters }
    for (const spec of catalog.filters) {
      if (spec.key in payload.saved) filters[spec.field] = payload.saved[spec.key] as boolean | number | string[]
    }
    itemSpecs.value = specs
    initialSettings.value = { analysisId: '', values, items: catalog.items,
      inputSettings: { ...catalog.inputSettings, filters }, inputSettingsRedacted: false, redactedParams: [], filters: catalog.filters }
  } catch (err) {
    paramsError.value = err instanceof Error ? err.message : String(err)
  } finally {
    paramsLoading.value = false
  }
}

function configure(params: ItemParams, input: InputSettings) {
  itemParams.value = params
  inputSettings.value = input
}

async function start() {
  if (!canStart.value || !jsonFile.value) return
  busy.value = true
  errorMsg.value = ''
  try {
    const handle = await startAnalysis(jsonFile.value, {
      privacy: privacy.value,
      params: itemParams.value,
      inputSettings: { ...inputSettings.value, ...analysisDateRange(startDate.value, endDate.value) },
    })
    const next = progressRoute(handle.analysisId, 'import')
    if (!closed) await router.push(next)
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err)
  } finally { busy.value = false }
}

onMounted(loadParams)
onBeforeUnmount(() => { closed = true })
</script>

<template>
  <div class="desk-page">
    <SourceHeading />
    <section class="desk-section">
      <h2>选择聊天记录文件</h2>
      <button class="dropzone" :class="{ dragging }" type="button" :disabled="busy" aria-label="选择导出文件" @click="pickJson()" @dragover.prevent="dragging = !busy" @dragleave.prevent="dragging = false" @drop.prevent="onDrop">
        <span class="desk-glyph"><WorkspaceIcon name="publish" :size="23" /></span>
        <span class="dz-title">{{ jsonFile?.name || '选择或拖入 JSON 文件' }}</span>
        <span class="dz-sub">{{ jsonFile ? bytes(jsonFile.size) : 'QQ Chat Exporter 群聊标准 JSON · 最大 512 MiB' }}</span>
      </button>
      <div class="row">
        <button v-if="jsonFile" class="btn btn-sm btn-ghost" :disabled="busy" @click="jsonFile=undefined">清除选择</button>
      </div>
      <!-- 时间窗：只统计这段时间内的消息（后端第二道闸门） -->
      <details class="desk-details">
        <summary>{{ startDate || endDate ? '导入日期 · 已设范围' : '导入日期 · 全部' }}</summary>
        <div class="date-row">
            <label class="date-field">
              <span>起始日期</span>
              <input v-model="startDate" class="input" type="date" :disabled="busy" />
            </label>
            <label class="date-field">
              <span>结束日期</span>
              <input v-model="endDate" class="input" type="date" :disabled="busy" />
            </label>
            <button
              v-if="startDate || endDate"
              class="btn btn-sm btn-ghost"
              type="button"
              :disabled="busy"
              @click="startDate = ''; endDate = ''"
            >
              清除
            </button>
            <span class="tiny muted">留空时导入全部日期。</span>
        </div>
        <p v-if="dateRangeInvalid" class="desk-alert" role="alert">起始日期晚于结束日期。</p>
      </details>

      <AnalysisPrivacy v-if="jsonFile" v-model="privacy" :disabled="busy" />

      <!-- 参数（§1.6）：分析之前就能摆旋钮，不用先跑一遍再改 -->
      <p v-if="paramsLoading" class="tiny muted">正在读取分析参数…</p>
      <p v-if="paramsError" class="desk-alert" role="alert">{{ paramsError }} <button class="btn btn-sm" @click="loadParams">重试</button></p>
      <ItemParametersBox v-if="initialSettings" :settings="initialSettings" :initial-specs="itemSpecs"
        create-mode :show-dates="false" :disabled="busy" @configuration="configure" />

      <p v-if="errorMsg" class="desk-alert" role="alert">{{ errorMsg }}</p>

      <div class="desk-actions">
        <button class="btn btn-primary" type="button" :disabled="!canStart" @click="start">{{ busy ? '正在上传…' : '开始分析' }}</button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.dropzone { width: 100%; min-height: 96px; display: grid; justify-items: center; align-content: center; gap: 4px; border: 1px dashed var(--border); border-radius: var(--radius-sm); background: var(--panel-2); color: var(--fg); text-align: center; }
.dropzone:is(.dragging, :hover:not(:disabled)) { background: var(--accent-soft); border-color: var(--accent); }
.dz-title { font-weight: 650; }
.dz-sub { color: var(--muted); font-size: 12px; }
.date-row { display: flex; align-items: end; gap: 10px; }
.date-field { display: grid; gap: 4px; }
.date-row + .desk-alert { margin-top: 10px; }
.date-row .tiny { align-self: center; }
</style>
