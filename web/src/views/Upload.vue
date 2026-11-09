<script setup lang="ts">
// 上传页：拖入 QCE 导出（.json）+ 可选头像 zip。
// 两条路径：
//   1) 文件已经是 report.json（有 meta 与 senders）→ 本地直接解析，零后端，file:// 也能用；
//   2) 原始 QCE 导出 → POST /api/report，订阅 SSE 进度，完成后拉报告。
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { cancelReport, deleteReport, fetchReport, fetchReports, looksLikeReport, readFileText, streamProgress, uploadExport, type PrivacyMode, type ProgressEvent, type ReportSummary } from '../api/reports'
import { fetchParamSchema } from '../api/params'
import ParamPanel from '../components/edit/ParamPanel.vue'
//: reportId 特意跟本地的同名 ref 区分开：本地那个只记「这次上传产生的 id」，
//: 而「打开上次的报告」要看 store 里当前真正载入的那份（可能来自历史列表 / 本地文件）。
import { settings, setReport, groupName, dataSource, totalMessages, reportId as storeReportId } from '../store'
import { bytes, num } from '../lib/format'
import type { ParamGroup, ParamLayer } from '../types'

const router = useRouter()

const jsonFile = ref<File | null>(null)
const zipFile = ref<File | null>(null)
const dragging = ref(false)
const busy = ref(false)
const errorMsg = ref('')
const warnings = ref<string[]>([])

const progress = ref(0)
const stage = ref('')
const stageLog = ref<{ text: string; at: number }[]>([])
const reportId = ref('')

const autoSelect = ref(true)
const useStopwords = ref(false)

/* ---------------------------------------------------------------- 参数（§1.6） */
// 注册表由后端出：126 个参数、每个自带重跑层。上传页只做一件事 ——
// 分析**之前**就把这些旋钮摆出来，不用先跑一遍再改。
const paramGroups = ref<ParamGroup[]>([])
const paramValues = ref<Record<string, unknown>>({})
const paramDefaults = ref<Record<string, unknown>>({})
const paramLayers = ref<ParamLayer[]>([])
const paramsLoading = ref(false)
const paramsError = ref('')
const showParams = ref(false)
//: 时间窗是「第二道闸门」：后端 AnalyzeOptions.start_ms/end_ms 早就支持，
//: 但 UI 一直没有入口（见 docs/audit/frontend-api-check.md 4.5）。留空 = 不限。
const startDate = ref('')
const endDate = ref('')

const dateRangeInvalid = computed(
  () => !!startDate.value && !!endDate.value && startDate.value > endDate.value
)

//: 隐私档在**生成时**生效：被隐藏的字段根本不会写进 report.json。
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

//: 历史报告：索引读不出来也要让用户能手动刷新，所以状态拆三份
const history = ref<ReportSummary[]>([])
const historyError = ref('')
const historyLoading = ref(false)
const historyTotal = ref(0)
const deletingId = ref('')
const HISTORY_LIMIT = 20

let cancelStream: (() => void) | null = null

const jsonSize = computed(() => (jsonFile.value ? bytes(jsonFile.value.size) : ''))
const zipSize = computed(() => (zipFile.value ? bytes(zipFile.value.size) : ''))

const canStart = computed(() => !!jsonFile.value && !busy.value && !dateRangeInvalid.value)

//: 头像包这一行只在设置里选了「头像包」或「自动」时才出现 —— 接口档下它没有意义，
//: 「不取头像」档下更不该诱导用户上传一个不会被用的文件。
const showZipRow = computed(() => settings.avatarSource === 'zip' || settings.avatarSource === 'auto')

//: 上传时真正告诉后端的口径：手里有 zip 就按 zip 走（用户刚选了文件，意图最明确），
//: 否则照设置来。这一步必须显式传，不能靠后端默认 auto —— 用户在设置里选了「不取头像」
//: 时后端默认 auto 会照样去取接口，等于设置没生效。
function avatarSourceForUpload(): string {
  if (zipFile.value) return 'zip'
  return settings.avatarSource
}const pctText = computed(() => Math.round(progress.value * 100) + '%')

function pickJson() {
  const input = document.createElement('input')
  input.type = 'file'
  input.accept = '.json,application/json'
  input.onchange = () => {
    const f = input.files?.[0]
    if (f) acceptJson(f)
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

function acceptJson(file: File) {
  errorMsg.value = ''
  warnings.value = []
  if (!/\.json$/i.test(file.name)) {
    errorMsg.value = '请选择 .json 文件（群聊导出或已生成的 report.json）'
    return
  }
  jsonFile.value = file
  // 已经是报告就立刻给个提示，用户就不用等后端了
  readFileText(file)
    .then((text) => {
      const data = JSON.parse(text)
      if (looksLikeReport(data)) warnings.value = ['这个文件已经是 report.json，点击「开始分析」会直接本地打开（不经过后端）']
    })
    .catch(() => {
      /* 解析失败留给正式流程报错 */
    })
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
  for (const f of files) {
    if (/\.json$/i.test(f.name)) acceptJson(f)
    else if (/\.zip$/i.test(f.name)) acceptZip(f)
    else errorMsg.value = `不支持的文件类型：${f.name}`
  }
}

function log(text: string) {
  stageLog.value = [...stageLog.value.slice(-6), { text, at: Date.now() }]
}

async function loadHistory() {
  historyLoading.value = true
  historyError.value = ''
  try {
    const data = await fetchReports(HISTORY_LIMIT)
    history.value = data.reports
    //: 用两个数的较大者做「共 N 份」：索引与磁盘会漂移，只报其中一个都会让用户
    //: 数不上账（比如索引写失败的那次，磁盘上有、索引里没有）
    historyTotal.value = Math.max(data.indexed, data.onDisk)
  } catch (err) {
    historyError.value = err instanceof Error ? err.message : String(err)
  } finally {
    historyLoading.value = false
  }
}

async function openHistory(item: ReportSummary) {
  if (busy.value) return
  if (!item.exists) {
    errorMsg.value = '这份报告的文件已经不在了（只剩索引），建议点右侧按钮移除'
    return
  }
  busy.value = true
  errorMsg.value = ''
  try {
    const report = await fetchReport(item.id)
    await openReport(report, 'api', item.id)
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err)
  } finally {
    busy.value = false
  }
}

async function removeHistory(item: ReportSummary) {
  const name = item.groupName || item.title || item.id
  const ok = window.confirm('删除「' + name + '」？\n\n报告文件会一起删掉，不能恢复。')
  if (!ok) return
  deletingId.value = item.id
  errorMsg.value = ''
  try {
    await deleteReport(item.id)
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

function historyTitle(item: ReportSummary): string {
  return item.groupName || item.title || item.id
}

function historyTime(item: ReportSummary): string {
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
  if (evt.stage) stage.value = String(evt.stage)
  if (evt.message) log(String(evt.message))
  if (evt.error) {
    errorMsg.value = String(evt.error)
    busy.value = false
  }
}

type Destination = 'report' | 'analyze'

//: dest 决定分析完之后落到哪一页：
//: 「analyze」= 刚跑完分析的这次（去看这一轮全量算出了什么，然后去取舍）；
//: 「report」= 打开一份既有报告（历史列表 / 本地 report.json），直接看成品。
async function openReport(
  report: any,
  source: 'upload' | 'api' | 'local',
  id = '',
  dest: Destination = 'report'
) {
  setReport(report, source, id)
  progress.value = 1
  stage.value = '完成'
  //: 有 id 就把 id 带进地址：刷新后能凭这一个 id 直接回后端取。
  //: 没有 id 的是用户直接拖进来的本地 report.json（后端从没参与过），
  //: 只能保持不带 id，交给 Report.vue 用内存态渲染。
  if (!id) {
    await router.push('/report')
    return
  }
  const encoded = encodeURIComponent(id)
  await router.push((dest === 'analyze' ? '/analyze/' : '/report/') + encoded)
}

//: 历史列表里的「取舍」入口：不重新分析，直接进取舍页。
async function openSelect(item: ReportSummary) {
  if (busy.value) return
  if (!item.exists) {
    errorMsg.value = '这份报告的文件已经不在了（只剩索引），建议点右侧按钮移除'
    return
  }
  errorMsg.value = ''
  await router.push('/select/' + encodeURIComponent(item.id))
}

/** 拉注册表 + 我的默认。失败不挡上传：只是没有面板，分析照旧用后端默认。 */
async function loadParams() {
  if (paramsLoading.value || paramGroups.value.length) return
  paramsLoading.value = true
  paramsError.value = ''
  try {
    const payload = await fetchParamSchema()
    paramGroups.value = payload.groups
    paramValues.value = { ...payload.defaults, ...payload.saved }
    paramDefaults.value = { ...payload.defaults }
    paramLayers.value = payload.layers
  } catch (err) {
    paramsError.value = err instanceof Error ? err.message : String(err)
  } finally {
    paramsLoading.value = false
  }
}

function onParams(next: Record<string, unknown>) {
  paramValues.value = next
  showParams.value = true
}

/** 「恢复默认」按组：把这一组里所有可写参数改回默认值。 */
function resetGroup(group: string) {
  const keys = new Set<string>()
  for (const item of paramGroups.value) {
    if (item.key !== group) continue
    for (const spec of item.params) if (!spec.derived) keys.add(spec.key)
  }
  if (!keys.size) return
  const next = { ...paramValues.value }
  for (const key of keys) next[key] = paramDefaults.value[key]
  onParams(next)
}

/** 只提交与默认不同的项：后端按注册表校验，没提到的项沿用默认。 */
function paramOverrides(): Record<string, unknown> {
  const out: Record<string, unknown> = {}
  const defaults = paramDefaults.value
  for (const [key, value] of Object.entries(paramValues.value)) {
    const base = defaults[key]
    if (Array.isArray(value) || Array.isArray(base)) {
      const left = Array.isArray(value) ? value.map(String) : []
      const right = Array.isArray(base) ? base.map(String) : []
      const same = left.length === right.length && left.every((item, i) => item === right[i])
      if (!same) out[key] = value
    } else if (typeof value === 'number' || typeof base === 'number') {
      if (Number(value ?? 0) !== Number(base ?? 0)) out[key] = value
    } else if ((value ?? '') !== (base ?? '')) {
      out[key] = value
    }
  }
  return out
}

const paramCount = computed(() => Object.keys(paramOverrides()).length)

async function start() {
  if (!jsonFile.value || busy.value) return
  busy.value = true
  errorMsg.value = ''
  progress.value = 0.02
  stage.value = '读取文件'
  stageLog.value = []

  // 1) 已经是 report.json：本地渲染
  try {
    const text = await readFileText(jsonFile.value)
    let parsed: unknown = null
    try {
      parsed = JSON.parse(text)
    } catch {
      errorMsg.value = '这个 .json 不是合法的 JSON，可能导出不完整'
      busy.value = false
      return
    }
    if (looksLikeReport(parsed)) {
      log('识别为 report.json，直接本地渲染')
      await openReport(parsed, 'local')
      busy.value = false
      return
    }
  } catch {
    errorMsg.value = '读取文件失败'
    busy.value = false
    return
  }

  // 2) 原始导出：走后端
  stage.value = '上传到后端'
  let id = ''
  try {
    const handle = await uploadExport(jsonFile.value, {
      avatarZip: zipFile.value,
      autoSelect: autoSelect.value,
      useStopwords: useStopwords.value,
      startDate: startDate.value,
      endDate: endDate.value,
      aiEnabled: settings.aiEnabled,
      apiKey: settings.apiKey,
      privacyMode: privacyMode.value,
      params: { ...paramOverrides(), 'analyze.avatar_source': avatarSourceForUpload() }
    })
    id = handle.id
    reportId.value = id
    log('已上传，等待后端解析')
    progress.value = 0.08
    if (handle.report) {
      await openReport(handle.report, 'api', id, 'analyze')
      busy.value = false
      return
    }
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err)
    busy.value = false
    return
  }

  // 3) 订阅进度
  cancelStream = streamProgress(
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
        warnings.value = ['已取消这次分析（没有生成报告文件）']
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
          const report = await fetchReport(id)
          cancelStream = null
          await openReport(report, 'api', id, 'analyze')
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
      await cancelReport(id)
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
  //: 内存里那份报告如果来自后端就带上 id（刷新后退回同一份），本地文件则不带
  const id = dataSource.value === 'api' ? storeReportId.value : ''
  void router.push(id ? '/report/' + encodeURIComponent(id) : '/report')
}

//: Report.vue 三级降级全失败时会 replace('/') 回来，并在 sessionStorage 里留一句话；
//: 由上传页接手显示（前端只有 hash 路由，不往地址里拼 query）。
const NOTICE_KEY = 'groupreport.notice.v1'

function takeNotice() {
  try {
    const text = sessionStorage.getItem(NOTICE_KEY)
    if (!text) return
    sessionStorage.removeItem(NOTICE_KEY)
    warnings.value = [text]
  } catch {
    /* 隐私模式禁用了存储：没有提示可读，忽略即可 */
  }
}

onMounted(() => {
  void loadParams()
  takeNotice()
  void loadHistory()
})

onBeforeUnmount(() => {
  if (cancelStream) cancelStream()
})

const hasLast = computed(() => dataSource.value !== 'none')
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
        :class="{ dragging, filled: !!jsonFile }"
        @dragover.prevent="dragging = true"
        @dragleave.prevent="dragging = false"
        @drop.prevent="onDrop"
        @click="!busy && pickJson()"
      >
        <svg class="dz-icon" viewBox="0 0 48 48" width="42" height="42" fill="none" aria-hidden="true">
          <path d="M24 32V12m0 0-7 7m7-7 7 7" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />
          <path d="M9 30v4.5A4.5 4.5 0 0 0 13.5 39h21a4.5 4.5 0 0 0 4.5-4.5V30" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" />
        </svg>

        <template v-if="!jsonFile">
          <p class="dz-title">把 <b>.json</b> 导出文件拖到这里</p>
          <p class="dz-sub">或者点击选择文件 · 支持 QCE 导出与已生成的 report.json</p>
        </template>
        <template v-else>
          <p class="dz-title">{{ jsonFile.name }}</p>
          <p class="dz-sub">{{ jsonSize }} · 点击可以重新选择</p>
        </template>

        <input
          class="sr-only"
          type="file"
          accept=".json,application/json"
          aria-label="选择 JSON 导出文件"
          @change="(e) => { const f = (e.target as HTMLInputElement).files?.[0]; if (f) acceptJson(f) }"
        />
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
        <label class="check">
          <input v-model="autoSelect" type="checkbox" :disabled="busy" />
          <span>自动选择时间范围</span>
        </label>
        <label class="check">
          <input v-model="useStopwords" type="checkbox" :disabled="busy" />
          <span>使用停用词表过滤热词</span>
        </label>
        <span class="tiny muted">
          AI 文案：{{ settings.aiEnabled ? '已开启' : '未开启（可在设置页打开）' }}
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
      <p v-if="dateRangeInvalid" class="tiny muted">起始日期晚于结束日期，已自动交换后再提交。</p>

      <!-- 隐私档：生成时生效，不是渲染时打码 -->
      <div class="privacy-box">
        <div class="privacy-head">
          <span class="privacy-label">隐私档</span>
          <span class="tiny muted">选它就决定了 report.json 里有没有原始数据，改它要重新分析</span>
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
      <details class="params-box" :open="showParams" @toggle="(e) => { showParams = (e.target as HTMLDetailsElement).open; void loadParams() }">
        <summary class="params-head">
          <span class="params-title">分析参数</span>
          <span class="tiny muted">
            {{ paramCount ? paramCount + ' 项与默认不同' : '默认设置就够用；想调梗/热词/接龙的口径再来' }}
          </span>
          <span v-if="paramsLoading" class="tiny muted">正在读注册表…</span>
        </summary>
        <div class="params-body">
          <p v-if="paramsError" class="alert" role="alert">{{ paramsError }}</p>
          <p v-else-if="!paramGroups.length && !paramsLoading" class="tiny muted">还没有读到参数注册表。</p>
          <ParamPanel
            v-else
            :groups="paramGroups"
            :values="paramValues"
            :defaults="paramDefaults"
            :layers="paramLayers"
            :disabled="busy"
            @update:values="onParams"
            @reset-group="resetGroup"
          />
          <p class="tiny muted params-note">
            这些参数只影响<strong>这一次分析</strong>；报告生成后也能在取舍页改（那里只重跑受影响的那几层）。
          </p>
        </div>
      </details>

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
          当前：{{ groupName }}<template v-if="totalMessages"> · {{ num(totalMessages) }} 条</template>
        </span>
      </div>
    </section>

    <!-- 历史报告 -->
    <section class="card history-card rise">
      <div class="history-head">
        <h3>历史报告</h3>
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
            :title="item.exists ? '打开这份报告' : '文件已经不在了'"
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
            title="不重新分析，直接去挑这次要放进报告的东西"
            @click="openSelect(item)"
          >
            取舍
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
        <p>QQ 客户端 → 群设置 → 聊天记录 → 导出为 txt/JSON（QCE 工具），得到 .json 文件。</p>
      </div>
      <div class="hint card">
        <h4>2 · 等待解析</h4>
        <p>解析在本地后端进程里跑，大群通常十几秒；进度会实时显示在这里。</p>
      </div>
      <div class="hint card">
        <h4>3 · 取舍与导出</h4>
        <p>分析完先进取舍页挑要哪些分析项，再选一套报告模板导出单文件，随时发给群友。</p>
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
