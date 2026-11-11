<script setup lang="ts">
// 上传页：拖入 QCE 导出（.json）+ 可选头像 zip。
// 原始 QCE 导出 → Analysis，订阅进度，再读取报告视图。
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { type PrivacyMode, type ProgressEvent } from '../api/progress'
import { cancelAnalysis, deleteAnalysis, fetchAnalyses, fetchAnalysisCatalog, startAnalysis, streamAnalysisProgress } from '../api/analysis'
import { fetchParamSchema } from '../api/params'
import ItemParametersBox from '../components/edit/ItemParametersBox.vue'
//: reportId 特意跟 store 里的同名 ref 区分开：本地这个只记「这次上传产生的 id」。
import { settings } from '../store'
import { bytes, num } from '../lib/format'
import type { AnalysisParameters, InputSettings, ItemParams, JsonValue, ParameterSpec } from '../types/analysis'

const router = useRouter()

const jsonFiles = ref<File[]>([])
const zipFile = ref<File | null>(null)
const dragging = ref(false)
const busy = ref(false)
const errorMsg = ref('')
const warnings = ref<string[]>([])

const progress = ref(0)
const stage = ref('')
const stageLog = ref<{ text: string; at: number }[]>([])
const reportId = ref('')

/* ---------------------------------------------------------------- 参数（§1.6） */
const initialSettings = ref<AnalysisParameters | null>(null)
const itemSpecs = ref<Record<string, ParameterSpec[]>>({})
const itemParams = ref<ItemParams>({})
const inputSettings = ref<InputSettings>({})
const paramsLoading = ref(false)
const paramsError = ref('')
//: 时间窗是「第二道闸门」：后端 AnalyzeOptions.start_ms/end_ms 早就支持，
//: 但 UI 一直没有入口（见 docs/audit/frontend-api-check.md 4.5）。留空 = 不限。
const startDate = ref('')
const endDate = ref('')

const dateRangeInvalid = computed(
  () => !!startDate.value && !!endDate.value && startDate.value > endDate.value
)

//: 隐私档在**生成时**生效：被隐藏的字段不会写进分析快照。
//: 所以这个是「一次性选择」，改它必须重新分析，不存在「切个开关看效果」。
const privacyMode = ref<PrivacyMode>('private')
const PRIVACY_OPTIONS: { value: PrivacyMode; label: string; hint: string }[] = [
  {
    value: 'private',
    label: '自己看',
    hint: '不做脱敏：群名、群号、QQ 号、头像都保留'
  },
  {
    value: 'share',
    label: '分享',
    hint: '隐藏群号、QQ 号、文件名'
  },
  {
    value: 'public',
    label: '公开',
    hint: '再隐藏群名、精确时间和头像'
  }
]

//: 历史分析列表：状态拆开，刷新失败时仍可单独重试
type HistoryItem = {
  id: string
  groupName: string
  totalMessages: number
  analyzedMessages: number
  jsonBytes: number
  generatedAt: string
  createdTs: number
  exists: boolean
}
const history = ref<HistoryItem[]>([])
const historyError = ref('')
const historyLoading = ref(false)
const historyTotal = ref(0)
const deletingId = ref('')
const HISTORY_LIMIT = 20

let cancelStream: (() => void) | null = null

const jsonSize = computed(() => bytes(jsonFiles.value.reduce((total,file)=>total+file.size,0)))
const inputLabel = computed(() => jsonFiles.value.length===1 ? jsonFiles.value[0]?.name : `已选择 ${jsonFiles.value.length} 个文件`)
const zipSize = computed(() => (zipFile.value ? bytes(zipFile.value.size) : ''))

const canStart = computed(() => !!jsonFiles.value.length && !busy.value && !dateRangeInvalid.value && !!initialSettings.value)

//: 头像包这一行只在设置里选了「头像包」或「自动」时才出现 —— 接口档下它没有意义，
//: 「不取头像」档下更不该诱导用户上传一个不会被用的文件。
const showZipRow = computed(() => settings.avatarSource === 'zip' || settings.avatarSource === 'auto')

//: 上传时真正告诉后端的口径：手里有 zip 就按 zip 走（用户刚选了文件，意图最明确），
//: 否则照设置来。这一步必须显式传，不能靠后端默认 auto —— 用户在设置里选了「不取头像」
//: 时后端默认 auto 会照样去取接口，等于设置没生效。
function avatarSourceForUpload(): string {
  if (zipFile.value) return 'zip'
  return settings.avatarSource
}
const pctText = computed(() => Math.round(progress.value * 100) + '%')

function pickJson(directory=false) {
  const input = document.createElement('input')
  input.type = 'file'
  input.accept = '.json,.jsonl,.zip'
  input.multiple = true
  if(directory)input.setAttribute('webkitdirectory','')
  input.onchange = () => {
    if(input.files?.length)acceptJson(Array.from(input.files),directory)
  }
  input.click()
}

function pickZip() {
  const input = document.createElement('input')
  input.type = 'file'
  input.accept = '.zip,application/zip'
  input.onchange = () => {
    const f = input.files?.[0]
    if (f) acceptZip(f)
  }
  input.click()
}

function acceptJson(files: File[],directory=false) {
  errorMsg.value = ''
  warnings.value = []
  const selected=files.filter(file=> {
    const path=file.webkitRelativePath || file.name
    return !path.split('/').some(part=>part.startsWith('.')) && /\.(json|jsonl|zip)$/i.test(file.name)
  })
  // Folder imports carry only declared export manifests and their message chunks.
  const manifests=selected.filter(file=>file.name==='manifest.json')
  const inputs=directory && manifests.length ? selected.filter(file=>file.name==='manifest.json' || /\.jsonl$/i.test(file.name)) : selected
  if (!inputs.length) {
    errorMsg.value = '请选择 QCE JSON 文件，或包含 manifest.json 和 chunks 的完整导出目录'
    return
  }
  jsonFiles.value = inputs
}

function acceptZip(file: File) {
  errorMsg.value = ''
  if (!/\.zip$/i.test(file.name)) {
    errorMsg.value = '头像包需要是 .zip 文件'
    return
  }
  zipFile.value = file
}

function onDrop(e: DragEvent) {
  dragging.value = false
  errorMsg.value = ''
  const files = Array.from(e.dataTransfer?.files ?? [])
  if (!files.length) return
  acceptJson(files)
}

function log(text: string) {
  stageLog.value = [...stageLog.value.slice(-6), { text, at: Date.now() }]
}

async function loadHistory() {
  historyLoading.value = true
  historyError.value = ''
  try {
    const result = await fetchAnalyses(HISTORY_LIMIT)
    history.value = result.analyses.map((item) => ({
      id: item.analysisId,
      groupName: item.name,
      totalMessages: item.totalMessages,
      analyzedMessages: item.analyzedMessages,
      jsonBytes: item.bytes,
      generatedAt: item.createdAt,
      createdTs: Date.parse(item.createdAt) / 1000 || 0,
      exists: item.exists
    }))
      .sort((a, b) => b.createdTs - a.createdTs)
    historyTotal.value = history.value.length
  } catch (err) {
    historyError.value = err instanceof Error ? err.message : String(err)
  } finally {
    historyLoading.value = false
  }
}

async function openHistory(item: HistoryItem) {
  if (busy.value) return
  if (!item.exists) {
    errorMsg.value = '这份分析快照已经不在了，请从列表移除'
    return
  }
  busy.value = true
  errorMsg.value = ''
  try {
    await router.push('/select/' + encodeURIComponent(item.id))
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err)
  } finally {
    busy.value = false
  }
}

async function removeHistory(item: HistoryItem) {
  const name = item.groupName || item.id
  const ok = window.confirm('删除「' + name + '」？\n\n分析快照、方案和导出文件会一起删除，不能恢复。')
  if (!ok) return
  deletingId.value = item.id
  errorMsg.value = ''
  try {
    await deleteAnalysis(item.id)
    history.value = history.value.filter((x) => x.id !== item.id)
    historyTotal.value = Math.max(0, historyTotal.value - 1)
    //: 删的正好是当前打开的那份：清掉「打开上次的报告」入口，避免点进去 404
    if (reportId.value === item.id) reportId.value = ''
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err)
  } finally {
    deletingId.value = ''
  }
}

function historyTitle(item: HistoryItem): string {
  return item.groupName || item.id
}

function historyTime(item: HistoryItem): string {
  const raw = item.generatedAt || ''
  if (raw) return raw.replace('T', ' ').slice(0, 16)
  if (item.createdTs) {
    const d = new Date(item.createdTs * 1000)
    const pad = (n: number) => String(n).padStart(2, '0')
    return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()) +
      ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes())
  }
  return '未知时间'
}

function onProgress(evt: ProgressEvent) {
  if (typeof evt.progress === 'number' && Number.isFinite(evt.progress)) {
    progress.value = Math.max(progress.value, Math.min(1, evt.progress))
  }
  if (evt.message) stage.value = String(evt.message)
  if (evt.message) log(String(evt.message))
  if (evt.error) {
    errorMsg.value = String(evt.error)
    busy.value = false
  }
}

//: 历史列表里的「取舍」入口：不重新分析，直接进取舍页。
async function openSelect(item: HistoryItem) {
  if (busy.value) return
  if (!item.exists) {
    errorMsg.value = '这份报告的文件已经不在了（只剩索引），建议点右侧按钮移除'
    return
  }
  errorMsg.value = ''
  await router.push('/select/' + encodeURIComponent(item.id))
}

/** Seed every item independently, retaining the user's saved starting settings. */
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
  if (!jsonFiles.value.length || busy.value) return
  busy.value = true
  errorMsg.value = ''
  progress.value = 0.02
  stage.value = '读取文件'
  stageLog.value = []

  // 原始导出：走后端
  stage.value = '上传到后端'
  let id = ''
  try {
    const handle = await startAnalysis(jsonFiles.value, {
      avatarZip: zipFile.value,
      avatarSource: avatarSourceForUpload(),
      privacy: { mode: privacyMode.value },
      params: itemParams.value,
      inputSettings: { ...inputSettings.value,
        startMs: startDate.value ? Date.parse(startDate.value + 'T00:00:00+08:00') : 0,
        endMs: endDate.value ? Date.parse(endDate.value + 'T23:59:59.999+08:00') : 0 }
    })
    id = handle.analysisId
    reportId.value = id
    log('已上传，等待后端解析')
    progress.value = 0.08
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err)
    busy.value = false
    return
  }

  // 3) 订阅进度
  cancelStream = streamAnalysisProgress(
    id,
    async (evt) => {
      onProgress(evt)
      if (evt.cancelled) {
        //: 后端已确认停下：没有报告可拉，把 UI 复位并留一句提示
        cancelStream = null
        busy.value = false
        progress.value = 0
        stage.value = ''
        errorMsg.value = ''
        warnings.value = ['已取消这次分析（没有生成分析快照）']
        void loadHistory()
        return
      }
      if (evt.error) {
        cancelStream = null
        return
      }
      if (evt.done) {
        stage.value = '取回报告'
        progress.value = Math.max(progress.value, 0.98)
        try {
          cancelStream = null
          await router.push('/select/' + encodeURIComponent(id))
        } catch (err) {
          errorMsg.value = err instanceof Error ? err.message : String(err)
        } finally {
          busy.value = false
        }
      }
    },
    (err) => {
      errorMsg.value = err.message
      busy.value = false
      cancelStream = null
    }
  )
}

async function cancel() {
  const id = reportId.value
  if (id) {
    //: 先告诉后端（它会在段边界停下），再断开 SSE。反过来做的话，断了流
    //: 后台还在跑，下一次上传会和上一个任务抢同一份 64 MiB 导出的内存。
    try {
      await cancelAnalysis(id)
    } catch {
      //: 任务可能刚好跑完、或后端重启过（404）——都不该挡住用户关掉界面
    }
  }
  if (cancelStream) cancelStream()
  cancelStream = null
  busy.value = false
  stage.value = ''
  errorMsg.value = ''
  progress.value = 0
  warnings.value = ['已请求取消，后台会在当前阶段结束时停下']
  reportId.value = ''
}

function openLast() {
  const item=history.value.find(item=>item.exists)
  if(item)void openSelect(item)
}

onMounted(() => {
  void loadParams()
  void loadHistory()
})

onBeforeUnmount(() => {
  if (cancelStream) cancelStream()
})

const lastAnalysis=computed(()=>history.value.find(item=>item.exists))
const hasLast=computed(()=>!!lastAnalysis.value)
</script>

<template>
  <div class="wrap upload-page">
    <!-- Hero -->
    <section class="hero rise">
      <p class="eyebrow">QQ GROUP ANNUAL REPORT</p>
      <h1 class="hero-title">这一年的群聊，<br />值得被认真翻一遍。</h1>
      <p class="hero-sub">
        把 QQ 群聊导出文件拖进来，本地生成一份可以翻阅、可以取舍、可以导出的年度报告。
        <br class="pc" />所有分析都在你自己的电脑上完成。
      </p>
      <div class="hero-badges">
        <span class="pill pill-accent">离线可用</span>
        <span class="pill">一百多项分析</span>
        <span class="pill">多套报告模板</span>
        <span class="pill">一键导出</span>
      </div>
    </section>

    <!-- 上传区 -->
    <section class="panel card rise">
      <div
        class="dropzone"
        :class="{ dragging, filled: !!jsonFiles.length }"
        @dragover.prevent="dragging = true"
        @dragleave.prevent="dragging = false"
        @drop.prevent="onDrop"
        @click="!busy && pickJson()"
      >
        <svg class="dz-icon" viewBox="0 0 48 48" width="42" height="42" fill="none" aria-hidden="true">
          <path d="M24 32V12m0 0-7 7m7-7 7 7" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />
          <path d="M9 30v4.5A4.5 4.5 0 0 0 13.5 39h21a4.5 4.5 0 0 0 4.5-4.5V30" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" />
        </svg>

        <template v-if="!jsonFiles.length">
          <p class="dz-title">选择 QCE 导出，或同群的多份文件</p>
          <p class="dz-sub">支持 JSON、分片导出 ZIP；分份导出请使用下方“选择导出目录”</p>
        </template>
        <template v-else>
          <p class="dz-title">{{ inputLabel }}</p>
          <p class="dz-sub">{{ jsonSize }} · 点击可以重新选择</p>
        </template>

        <input
          class="sr-only"
          type="file"
          accept=".json,.jsonl,.zip"
          multiple
          aria-label="选择导出文件"
          @change="(e) => { const files = (e.target as HTMLInputElement).files; if (files?.length) acceptJson(Array.from(files)) }"
        />
      </div>
      <div class="row" style="margin:12px 0;gap:10px;flex-wrap:wrap">
        <button class="btn btn-sm" :disabled="busy" @click="pickJson(true)">选择导出目录</button>
        <button v-if="jsonFiles.length" class="btn btn-sm btn-ghost" :disabled="busy" @click="jsonFiles=[]">清除选择</button>
        <span class="tiny muted">同群各分段合为一份报告，按时间排序并去除重叠消息；不同群请分别分析。总量上限 512 MiB。</span>
      </div>

      <!-- 头像包：只在设置里选了「头像包」或「自动」时出现（见 showZipRow） -->
      <div v-if="showZipRow" class="zip-row">
        <div class="zip-info">
          <span class="zip-label">头像包（可选）</span>
          <span class="zip-value">{{ zipFile ? zipFile.name + ' · ' + zipSize : '不提供就走接口现取；接口取不到的用昵称首字' }}</span>
        </div>
        <div class="row">
          <button class="btn btn-sm" type="button" :disabled="busy" @click="pickZip">选择 zip</button>
          <button v-if="zipFile" class="btn btn-sm btn-ghost" type="button" :disabled="busy" @click="zipFile = null">移除</button>
        </div>
      </div>

      <!-- 选项 -->
      <div class="options">
        <span class="tiny muted">
          AI 文案：{{ settings.aiEnabled ? '可在编辑器主动生成' : '未开启（可在设置页打开）' }}
        </span>
      </div>

      <!-- 时间窗：只统计这段时间内的消息（后端第二道闸门） -->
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
        <span class="tiny muted">留空表示统计整份导出；填写后只保留这段时间内的消息。</span>
      </div>
      <p v-if="dateRangeInvalid" class="tiny muted">起始日期晚于结束日期，请调整后再开始分析。</p>

      <!-- 隐私档：生成时生效，不是渲染时打码 -->
      <div class="privacy-box">
        <div class="privacy-head">
          <span class="privacy-label">隐私档</span>
          <span class="tiny muted">隐藏的字段不会写入分析文件；后续导出也可进一步收紧隐私。</span>
        </div>
        <div class="privacy-options">
          <label
            v-for="opt in PRIVACY_OPTIONS"
            :key="opt.value"
            class="privacy-option"
            :class="{ active: privacyMode === opt.value }"
          >
            <input v-model="privacyMode" type="radio" :value="opt.value" :disabled="busy" />
            <span class="privacy-name">{{ opt.label }}</span>
            <span class="privacy-hint">{{ opt.hint }}</span>
          </label>
        </div>
        <p v-if="privacyMode !== 'private'" class="tiny muted privacy-warn">
          隐私在生成时就生效：被隐藏的字段不会写进报告文件，而不是渲染时再打码。
        </p>
      </div>

      <!-- 参数（§1.6）：分析之前就能摆旋钮，不用先跑一遍再改 -->
      <p v-if="paramsLoading" class="tiny muted">正在读取分析参数…</p>
      <p v-if="paramsError" class="alert" role="alert">{{ paramsError }} <button class="btn btn-sm" @click="loadParams">重试</button></p>
      <ItemParametersBox v-if="initialSettings" :settings="initialSettings" :initial-specs="itemSpecs"
        create-mode :show-dates="false" :disabled="busy" @configuration="configure" />

      <p v-if="errorMsg" class="alert" role="alert">{{ errorMsg }}</p>
      <p v-for="(w, i) in warnings" :key="i" class="notice">{{ w }}</p>

      <!-- 进度 -->
      <div v-if="busy || progress > 0" class="progress-block">
        <div class="progress-head">
          <span class="progress-stage">{{ stage || '准备中' }}</span>
          <span class="progress-pct num">{{ pctText }}</span>
        </div>
        <div class="progress-track">
          <i :style="{ width: Math.max(3, progress * 100) + '%' }"></i>
        </div>
        <ul v-if="stageLog.length" class="progress-log">
          <li v-for="(l, i) in stageLog" :key="i">{{ l.text }}</li>
        </ul>
      </div>

      <div class="actions">
        <button class="btn btn-primary" type="button" :disabled="!canStart" @click="start">
          {{ busy ? '正在分析…' : '开始分析' }}
        </button>
        <button v-if="busy" class="btn btn-ghost" type="button" @click="cancel">取消</button>
        <button v-if="hasLast && !busy" class="btn btn-ghost" type="button" @click="openLast">
          打开上次的报告
        </button>
        <span v-if="hasLast && !busy" class="tiny muted">
          当前：{{ lastAnalysis?.groupName }}<template v-if="lastAnalysis?.totalMessages"> · {{ num(lastAnalysis.totalMessages) }} 条</template>
        </span>
      </div>
    </section>

    <!-- 历史分析 -->
    <section class="card history-card rise">
      <div class="history-head">
        <h3>历史分析</h3>
        <div class="row">
          <span v-if="historyTotal > history.length" class="tiny muted">
            共 {{ historyTotal }} 份，只显示最近 {{ history.length }} 份
          </span>
          <button class="btn btn-sm btn-ghost" type="button" :disabled="historyLoading || busy" @click="loadHistory">
            {{ historyLoading ? '加载中…' : '刷新' }}
          </button>
        </div>
      </div>

      <p v-if="historyError" class="alert" role="alert">
        {{ historyError }}
        <button class="btn btn-sm btn-ghost" type="button" @click="loadHistory">重试</button>
      </p>

      <p v-else-if="historyLoading && !history.length" class="tiny muted">加载中…</p>
      <p v-else-if="!history.length" class="tiny muted">还没有生成过报告。</p>

      <ul v-else class="history-list">
        <li
          v-for="item in history"
          :key="item.id"
          class="history-item"
          :class="{ gone: !item.exists }"
        >
          <button
            class="history-main"
            type="button"
            :disabled="busy || !item.exists"
            :title="item.exists ? '打开这份分析' : '分析文件已经不在了'"
            @click="openHistory(item)"
          >
            <span class="history-name">{{ historyTitle(item) }}</span>
            <span class="history-meta">
              {{ historyTime(item) }}
              <template v-if="item.totalMessages"> · {{ num(item.totalMessages) }} 条</template>
              <template v-if="item.jsonBytes"> · {{ bytes(item.jsonBytes) }}</template>
              <template v-if="!item.exists"> · 文件已丢失</template>
            </span>
          </button>
          <button
            class="btn btn-sm btn-ghost history-select"
            type="button"
            :disabled="busy || !item.exists"
            title="不重新分析，直接选择要导出的内容"
            @click="openSelect(item)"
          >
            编辑
          </button>
          <button
            class="btn btn-sm btn-ghost history-del"
            type="button"
            :disabled="deletingId === item.id"
            @click="removeHistory(item)"
          >
            {{ deletingId === item.id ? '删除中…' : item.exists ? '删除' : '移除索引' }}
          </button>
        </li>
      </ul>
    </section>

    <!-- 说明 -->
    <section class="hints">
      <div class="hint card">
        <h4>1 · 导出聊天记录</h4>
        <p>使用 QCE 导出 JSON，或选择包含 manifest.json 与 chunks 的分份导出目录。多段同群记录可一起导入。</p>
      </div>
      <div class="hint card">
        <h4>2 · 等待解析</h4>
        <p>解析在本地后端进程里跑，大群通常十几秒；进度会实时显示在这里。</p>
      </div>
      <div class="hint card">
        <h4>3 · 取舍与导出</h4>
        <p>分析完成后进入编辑器编排群聊与个人报告、校对数据，导出可上传静态托管的站点包。</p>
      </div>
    </section>
  </div>
</template>

<style scoped>
.params-box {
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--panel-2);
  padding: 0 14px;
}

.params-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  flex-wrap: wrap;
  padding: 11px 0;
  cursor: pointer;
  list-style: none;
}

.params-head::-webkit-details-marker {
  display: none;
}

.params-head::before {
  content: '▸';
  opacity: 0.6;
  transition: transform 0.16s var(--ease);
}

.params-box[open] .params-head::before {
  transform: rotate(90deg);
}

.params-title {
  font-weight: 700;
  font-size: 13.5px;
}

.params-body {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 4px 0 14px;
}

.params-note {
  font-size: 12px;
  line-height: 1.6;
  margin: 0;
}

.upload-page {
  display: flex;
  flex-direction: column;
  gap: 26px;
}

.hero {
  padding: 24px 4px 4px;
  max-width: 760px;
}

.hero-title {
  margin: 12px 0 14px;
  font-size: clamp(30px, 5.4vw, 50px);
  line-height: 1.14;
  font-weight: 800;
  letter-spacing: -0.035em;
}

.hero-sub {
  color: var(--muted);
  font-size: 15px;
  line-height: 1.75;
}

.hero-badges {
  display: flex;
  gap: 7px;
  flex-wrap: wrap;
  margin-top: 18px;
}

.panel {
  padding: 18px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.dropzone {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  min-height: 190px;
  padding: 26px 18px;
  border-radius: var(--radius);
  border: 1.5px dashed color-mix(in srgb, var(--fg) 18%, transparent);
  background: var(--bg-soft);
  color: var(--muted);
  cursor: pointer;
  text-align: center;
  transition: border-color 0.18s var(--ease), background 0.18s var(--ease), color 0.18s var(--ease);
}

.dropzone:hover {
  border-color: color-mix(in srgb, var(--accent) 55%, transparent);
  color: var(--fg);
}

.dropzone.dragging {
  border-color: var(--accent);
  background: var(--accent-soft);
  color: var(--fg);
}

.dropzone.filled {
  border-style: solid;
  border-color: color-mix(in srgb, var(--accent) 40%, transparent);
}

.dz-icon {
  color: var(--accent);
  margin-bottom: 6px;
  opacity: 0.9;
}

.dz-title {
  font-size: 16px;
  font-weight: 650;
  color: var(--fg);
  word-break: break-all;
}

.dz-title b {
  color: var(--accent);
}

.dz-sub {
  font-size: 12.5px;
  color: var(--muted);
}

.zip-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 10px 12px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: var(--bg-soft);
}

.zip-info {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.zip-label {
  font-size: 12px;
  font-weight: 650;
  color: var(--muted);
}

.zip-value {
  font-size: 12.5px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.options {
  display: flex;
  align-items: center;
  gap: 18px;
  flex-wrap: wrap;
  font-size: 13px;
}

.check {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  cursor: pointer;
  color: var(--muted);
}

.check input {
  accent-color: var(--accent);
  width: 15px;
  height: 15px;
}

.date-row {
  display: flex;
  align-items: flex-end;
  gap: 12px;
  flex-wrap: wrap;
  font-size: 13px;
}

.date-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
  color: var(--muted);
  font-size: 12px;
}

.date-field .input {
  width: 168px;
}

.alert {
  padding: 10px 13px;
  border-radius: var(--radius-sm);
  border: 1px solid color-mix(in srgb, #f0616d 45%, transparent);
  background: color-mix(in srgb, #f0616d 12%, transparent);
  color: #ff9aa2;
  font-size: 13px;
}

.notice {
  padding: 9px 13px;
  border-radius: var(--radius-sm);
  border: 1px solid color-mix(in srgb, var(--accent) 32%, transparent);
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 12.5px;
}

.progress-block {
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.progress-head {
  display: flex;
  justify-content: space-between;
  font-size: 12.5px;
}

.progress-stage {
  color: var(--fg);
  font-weight: 600;
}

.progress-pct {
  color: var(--accent);
  font-weight: 700;
}

.progress-track {
  height: 6px;
  border-radius: 99px;
  background: color-mix(in srgb, var(--fg) 10%, transparent);
  overflow: hidden;
}

.progress-track i {
  display: block;
  height: 100%;
  border-radius: 99px;
  background: linear-gradient(90deg, var(--accent), var(--accent-2));
  transition: width 0.35s var(--ease);
}

.progress-log {
  margin: 0;
  padding: 0;
  list-style: none;
  font-size: 11.5px;
  color: var(--muted);
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding-top: 2px;
}

.hints {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
  gap: 12px;
}

.hint {
  padding: 16px 18px;
}

.hint h4 {
  font-size: 13.5px;
  font-weight: 700;
  margin-bottom: 5px;
}

.hint p {
  font-size: 12.5px;
  color: var(--muted);
  line-height: 1.65;
}

.privacy-box {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 13px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: var(--bg-soft);
}

.privacy-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  flex-wrap: wrap;
}

.privacy-label {
  font-size: 12px;
  font-weight: 650;
  color: var(--muted);
}

.privacy-options {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
  gap: 8px;
}

.privacy-option {
  display: grid;
  grid-template-columns: auto 1fr;
  grid-template-areas: 'dot name' 'dot hint';
  align-items: center;
  gap: 0 8px;
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  cursor: pointer;
  transition: border-color 0.16s var(--ease), background 0.16s var(--ease);
}

.privacy-option:hover {
  border-color: color-mix(in srgb, var(--accent) 45%, transparent);
}

.privacy-option.active {
  border-color: color-mix(in srgb, var(--accent) 65%, transparent);
  background: var(--accent-soft);
}

.privacy-option input {
  grid-area: dot;
  accent-color: var(--accent);
  width: 15px;
  height: 15px;
}

.privacy-name {
  grid-area: name;
  font-size: 13px;
  font-weight: 650;
  color: var(--fg);
}

.privacy-hint {
  grid-area: hint;
  font-size: 11.5px;
  color: var(--muted);
  line-height: 1.5;
}

.privacy-warn {
  color: var(--accent);
}

.history-card {
  padding: 16px 18px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.history-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.history-head h3 {
  font-size: 14px;
  font-weight: 700;
}

.history-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.history-item {
  display: flex;
  align-items: center;
  gap: 8px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: var(--bg-soft);
  padding: 2px 6px 2px 2px;
}

.history-item.gone {
  opacity: 0.62;
}

.history-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
  align-items: flex-start;
  text-align: left;
  padding: 8px 10px;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: inherit;
  cursor: pointer;
  font: inherit;
}

.history-main:hover:not(:disabled) {
  background: color-mix(in srgb, var(--accent) 10%, transparent);
}

.history-main:disabled {
  cursor: default;
}

.history-name {
  font-size: 13px;
  font-weight: 650;
  color: var(--fg);
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.history-meta {
  font-size: 11.5px;
  color: var(--muted);
}

.history-del {
  flex: none;
}

@media (max-width: 560px) {
  .pc {
    display: none;
  }
}
</style>
