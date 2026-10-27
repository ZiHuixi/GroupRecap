<script setup lang="ts">
// 上传页：拖入 QCE 导出（.json）+ 可选头像 zip。
// 两条路径：
//   1) 文件已经是 report.json（有 leaderboards）→ 本地直接解析，零后端，file:// 也能用；
//   2) 原始 QCE 导出 → POST /api/report，订阅 SSE 进度，完成后拉报告。
import { computed, onBeforeUnmount, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  fetchReport,
  looksLikeReport,
  readFileText,
  streamProgress,
  uploadExport,
  type ProgressEvent
} from '../api'
import { settings, setReport, groupName, dataSource, totalMessages } from '../store'
import { bytes, num } from '../lib/format'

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
//: 时间窗是「第二道闸门」：后端 AnalyzeOptions.start_ms/end_ms 早就支持，
//: 但 UI 一直没有入口（见 docs/audit/frontend-api-check.md 4.5）。留空 = 不限。
const startDate = ref('')
const endDate = ref('')

const dateRangeInvalid = computed(
  () => !!startDate.value && !!endDate.value && startDate.value > endDate.value
)

let cancelStream: (() => void) | null = null

const jsonSize = computed(() => (jsonFile.value ? bytes(jsonFile.value.size) : ''))
const zipSize = computed(() => (zipFile.value ? bytes(zipFile.value.size) : ''))

const canStart = computed(() => !!jsonFile.value && !busy.value && !dateRangeInvalid.value)
const pctText = computed(() => Math.round(progress.value * 100) + '%')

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

async function openReport(report: any, source: 'upload' | 'api' | 'local', id = '') {
  setReport(report, source, id)
  progress.value = 1
  stage.value = '完成'
  await router.push('/report')
}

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
      apiKey: settings.apiKey
    })
    id = handle.id
    reportId.value = id
    log('已上传，等待后端解析')
    progress.value = 0.08
    if (handle.report) {
      await openReport(handle.report, 'api', id)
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
          await openReport(report, 'api', id)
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

function cancel() {
  if (cancelStream) cancelStream()
  cancelStream = null
  busy.value = false
  stage.value = ''
  errorMsg.value = ''
  progress.value = 0
}

function openLast() {
  router.push('/report')
}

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
        把 QQ 群聊导出文件拖进来，本地生成一份可以翻阅、可以截图、可以打印的年度报告。
        <br class="pc" />所有分析都在你自己的电脑上完成。
      </p>
      <div class="hero-badges">
        <span class="pill pill-accent">离线可用</span>
        <span class="pill">20 个榜单</span>
        <span class="pill">4 套主题</span>
        <span class="pill">一键出长图</span>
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

      <!-- 头像包 -->
      <div class="zip-row">
        <div class="zip-info">
          <span class="zip-label">头像包（可选）</span>
          <span class="zip-value">{{ zipFile ? zipFile.name + ' · ' + zipSize : '不提供也能生成，只是头像会是首字占位' }}</span>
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
        <h4>3 · 挑一套主题</h4>
        <p>报告页右上角可以换主题、导出 PNG 长图或自包含 HTML，随时发给群友。</p>
      </div>
    </section>
  </div>
</template>

<style scoped>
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

@media (max-width: 560px) {
  .pc {
    display: none;
  }
}
</style>
