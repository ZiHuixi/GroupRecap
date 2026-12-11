<script setup lang="ts">
import { ApiError } from '../api/http'
import DiagnosticCard from '../components/DiagnosticCard.vue'
import { localDiagnostic, readDiagnostic, surfaceDiagnostic, type Diagnostic } from '../lib/diagnostics'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  archiveWechat, cancelWechat, cancelWechatConnect, clearWechatKeys,
  clearWechatPlaintext, connectWechat, deleteWechatArchive, inspectWechat, prepareWechat, previewWechat, wechatAccounts,
  wechatArchives, wechatConnectJob, wechatJob, wechatPlaintext,
} from '../api/wechat'
import type {
  WechatAccount, WechatArchive, WechatConnected, WechatConnectJob, WechatJob, WechatPreview,
  WechatPrepared, WechatSource,
} from '../api/wechat'
import AnalysisPrivacy from '../components/AnalysisPrivacy.vue'
import ChatSource from '../components/ChatSource.vue'
import DeleteListAction from '../components/DeleteListAction.vue'
import GroupAvatar from '../components/GroupAvatar.vue'
import WechatRangeFields from '../components/WechatRangeFields.vue'
import WorkspaceIcon from '../components/WorkspaceIcon.vue'
import { historyDate } from '../api/napcat'
import { analyzeArchive, fetchProviders, type ProviderPrivacyLabels } from '../api/providers'
import { progressRoute } from '../lib/report-workflow'
import type { Privacy } from '../types/analysis'

const router = useRouter()
const accounts = ref<WechatAccount[]>([])
const clientVersion = ref('')
const folder = ref('')
const connectJobId = ref('')
const connectJob = ref<WechatConnectJob>()
const connected = ref<WechatConnected>()
const plaintext = ref({ bytes: 0, files: 0 })
const acknowledged = ref(localStorage.getItem('grouprecap.wechat-notice') === '1')

const group = ref('')
const groupQuery = ref('')
const today = historyDate(Date.now() / 1000)
const end = ref(today)
const start = ref(`${today.slice(0, 4)}-01-01`)

const autoPipeline = ref(false)
const prepared = ref<WechatPrepared>()
const manifest = ref('')
const source = ref<WechatSource>()
const coverage = ref<WechatPreview>()
const archives = ref<WechatArchive[]>([])
const selected = ref<WechatArchive>()
const job = ref<WechatJob>()
const jobId = ref('')
const busy = ref('')
const error = ref('')
const diagnostic = ref<Diagnostic>()
const pollIssue = ref<Diagnostic>()
const listDiagnostics = ref<Diagnostic[]>([])
const privacy = ref<Privacy>({ mode: 'share', hide: [] })
const privacyLabels = ref<ProviderPrivacyLabels>()

const active = computed(() => !!jobId.value && !job.value?.done)
const connecting = computed(() => !!connectJobId.value && !connectJob.value?.done)
const working = computed(() => connecting.value || active.value || !!busy.value)

const pendingKey = 'grouprecap.pending-wechat-archive'
const connectPendingKey = 'grouprecap.pending-wechat-connect'
const stage = ref<'connect' | 'prepare'>('connect')
let timer: number | undefined
let pollFailures = 0
type PrepareContext = { group: string; start: string; end: string }
let prepareContext: PrepareContext | undefined
let closed = false

const currentStep = computed(() => {
  if (selected.value && !working.value) return 3
  if (connected.value || active.value || (connecting.value && stage.value === 'prepare')) return 2
  return 1
})

const filteredGroups = computed(() => {
  const list = connected.value?.groups ?? []
  const needle = groupQuery.value.trim().toLowerCase()
  if (!needle) return list
  return list.filter(item => item.name.toLowerCase().includes(needle) || item.id.toLowerCase().includes(needle))
})

const selectedGroupName = computed(() =>
  connected.value?.groups.find(item => item.id === group.value)?.name || '',
)

const datePresets = computed(() => {
  const now = new Date()
  const year = now.getFullYear()
  const fmt = (d: Date) => historyDate(d.getTime() / 1000)
  const d90 = new Date(now.getTime() - 89 * 86400 * 1000)
  const d365 = new Date(now.getTime() - 364 * 86400 * 1000)
  return [
    { id: 'thisYear', label: '今年', start: `${year}-01-01`, end: fmt(now) },
    { id: 'lastYear', label: `${year - 1} 全年`, start: `${year - 1}-01-01`, end: `${year - 1}-12-31` },
    { id: 'yearRolling', label: '近一年', start: fmt(d365), end: fmt(now) },
    { id: '90d', label: '近 90 天', start: fmt(d90), end: fmt(now) },
  ]
})

function applyDatePreset(preset: { start: string; end: string }) {
  start.value = preset.start
  end.value = preset.end
}

const pipelineMessage = computed(() => {
  if (connecting.value) return connectJob.value?.message || (stage.value === 'prepare' ? '正在提取所选群聊记录…' : '正在连接本机微信…')
  if (active.value) return job.value?.message || '正在校验并归档到本机…'
  if (busy.value === 'preview') return '正在核对消息范围与头像…'
  if (busy.value === 'inspect') return '正在读取消息分片…'
  return ''
})

const pipelineProgress = computed(() => {
  if (connecting.value && stage.value === 'prepare') return (connectJob.value?.progress ?? 0) * 0.55
  if (busy.value === 'inspect' || busy.value === 'preview') return 0.6
  if (active.value) return 0.65 + (job.value?.progress ?? 0) * 0.35
  if (connecting.value) return connectJob.value?.progress ?? undefined
  return undefined
})

const diagnosticLabels: Record<string, string> = {
  unknownSenders: '发送者无法识别', unknownTypes: '未知类型', systemMessages: '系统消息',
  decodeFailures: '正文解码异常', parseFailures: '正文结构解析异常', sourceParseFailures: '来源字段解析异常',
  quotes: '引用', forwards: '转发', unexpandedForwards: '未展开的转发层', mentions: '结构化 @',
}
const mediaLabels: Record<string, string> = { image: '图片', video: '视频', sticker: '表情', audio: '语音', file: '文件' }
const mediaStates: Record<string, string> = {
  original: '原件可读', thumbnail: '缩略图可读', metadataOnly: '仅元数据', sourceMissing: '缺少可用来源',
  decodeFailed: '读取或解码失败', unbound: '缺少范围内的消息关联',
}

const archiveStats = computed(() => selected.value ? [
  ['本次来源读取', selected.value.read], ['新增消息', selected.value.added],
  ['去重命中', selected.value.duplicates], ['同 ID 冲突', selected.value.conflicts],
  ['日期无法确定', selected.value.unplaced], ['范围内去重归档', selected.value.archived],
  ['范围内与本次来源一致', selected.value.matchedInRange], ['历史已归档', selected.value.priorOnly],
  ['其中系统消息', selected.value.archivedSystem], ['无发送者记录', selected.value.excludedUnknownSender],
  ['默认分析排除', selected.value.excluded], ['默认分析纳入', selected.value.analyzed],
  ['稳定 ID 回执', selected.value.stableIdReceipts],
  ['可定位引用', selected.value.quotesResolvedInRange], ['范围外或缺失引用', selected.value.quotesOutsideOrMissing],
] : [])

function diagnosticLabel(key: string) {
  if (key.startsWith('media.')) {
    const [, kind, state] = key.split('.')
    return `${mediaLabels[kind] || kind} · ${mediaStates[state] || state}`
  }
  return diagnosticLabels[key] || key
}

function period(archive: WechatArchive) {
  return `${historyDate(archive.dataset.startMs / 1000)} 至 ${historyDate(archive.dataset.endMs / 1000)}`
}

function archiveAvatar(entry: WechatArchive) {
  return `/api/wechat/archives/${encodeURIComponent(entry.dataset.corpusId)}/${encodeURIComponent(entry.dataset.datasetId)}/group-avatar`
}

function avatarCount(entry: WechatArchive) {
  return entry.avatars?.original ?? 0
}

async function run(label: string, action: () => Promise<void>) {
  error.value = ''
  diagnostic.value = undefined
  busy.value = label
  try { await action() }
  catch (err) {
    error.value = (err as Error).message
    autoPipeline.value = false
  }
  finally { busy.value = '' }
}

async function refreshArchives() {
  const result = await wechatArchives()
  archives.value = result.archives
  listDiagnostics.value = (result.diagnostics || []).map(readDiagnostic).filter((row): row is Diagnostic => !!row)
}

async function refreshPlaintext() {
  plaintext.value = await wechatPlaintext()
}

function setPending(id: string) {
  if (id) sessionStorage.setItem(pendingKey, id)
  else sessionStorage.removeItem(pendingKey)
}

function connectionRecovered() {
  pollIssue.value = undefined
  pollFailures = 0
}

function retryPoll(poll: () => void, failure: unknown, operation?: string) {
  if (failure instanceof ApiError && failure.status === 404) {
    error.value = failure.message
    diagnostic.value = failure.diagnostic
    connectionRecovered()
    return false
  }
  const serverDiag = failure instanceof ApiError && failure.status >= 500 ? failure.diagnostic : undefined
  pollIssue.value = serverDiag ?? (pollIssue.value ?? localDiagnostic('client.progress_unreachable',
    failure instanceof ApiError ? failure.status : undefined, operation))
  timer = window.setTimeout(poll, Math.min(8000, 700 * 2 ** Math.min(++pollFailures, 4)))
  return true
}

async function pollArchive() {
  try {
    job.value = await wechatJob(jobId.value)
    if (closed) return
    connectionRecovered()
    if (job.value.done) {
      setPending('')
      autoPipeline.value = false
      if (job.value.result) {
        selected.value = job.value.result
        void refreshArchives().catch(() => {})
      }
      if (job.value.error) error.value = job.value.error
      diagnostic.value = readDiagnostic(job.value.diagnostic)
      surfaceDiagnostic(diagnostic.value)
    } else timer = window.setTimeout(pollArchive, 700)
  } catch (err) {
    if (closed) return
    if (retryPoll(pollArchive, err, job.value?.operationId)) return
    jobId.value = ''
    autoPipeline.value = false
    setPending('')
  }
}

async function pollConnect() {
  try {
    connectJob.value = await wechatConnectJob(connectJobId.value)
    if (closed) return
    connectionRecovered()
    if (connectJob.value.done) {
      sessionStorage.removeItem(connectPendingKey)
      connectJobId.value = ''
      const result = connectJob.value.result
      if (connectJob.value.error) {
        error.value = connectJob.value.error
        diagnostic.value = readDiagnostic(connectJob.value.diagnostic)
        surfaceDiagnostic(diagnostic.value)
        autoPipeline.value = false
      } else if (connectJob.value.cancelled) {
        autoPipeline.value = false
      } else if (result && 'groups' in result) {
        connected.value = result as WechatConnected
        group.value = result.groups.length === 1 ? result.groups[0].id : ''
        selected.value = undefined
      } else if (result && 'manifest' in result) {
        const context = prepareContext
        prepareContext = undefined
        const info = result as WechatPrepared
        manifest.value = info.manifest
        prepared.value = info
        await run('inspect', async () => {
          source.value = await inspectWechat(manifest.value)
        })
        if (autoPipeline.value && context && source.value && !error.value) {
          await run('preview', async () => {
            if (!source.value) return
            coverage.value = await previewWechat(source.value.sourceToken, context.group, context.start, context.end)
          })
          if (coverage.value && coverage.value.read > 0 && !error.value) {
            await archive()
          } else if (coverage.value && coverage.value.read === 0) {
            error.value = '所选日期范围内没有找到该群的聊天记录，请调整日期后重试。'
            autoPipeline.value = false
          }
        }
      }
      void refreshPlaintext().catch(() => {})
    } else timer = window.setTimeout(pollConnect, 700)
  } catch (err) {
    if (closed) return
    if (retryPoll(pollConnect, err, connectJob.value?.operationId)) return
    connectJobId.value = ''
    autoPipeline.value = false
    sessionStorage.removeItem(connectPendingKey)
  }
}

const connect = () => run('connect', async () => {
  if (!acknowledged.value) {
    acknowledged.value = true
    localStorage.setItem('grouprecap.wechat-notice', '1')
  }
  stage.value = 'connect'
  autoPipeline.value = false
  connected.value = undefined
  source.value = undefined
  coverage.value = undefined
  prepared.value = undefined
  selected.value = undefined
  connectJob.value = undefined
  connectJobId.value = (await connectWechat(folder.value.trim() || undefined)).jobId
  sessionStorage.setItem(connectPendingKey, JSON.stringify({ id: connectJobId.value, stage: stage.value }))
  void pollConnect()
})

const startOneClickFetch = () => run('prepare', async () => {
  if (!connected.value || !group.value || !start.value || !end.value || start.value > end.value) return
  stage.value = 'prepare'
  autoPipeline.value = true
  source.value = undefined
  coverage.value = undefined
  prepared.value = undefined
  selected.value = undefined
  connectJob.value = undefined
  prepareContext = { group: group.value, start: start.value, end: end.value }
  connectJobId.value = (await prepareWechat(prepareContext.group, prepareContext.start, prepareContext.end)).jobId
  sessionStorage.setItem(connectPendingKey, JSON.stringify({
    id: connectJobId.value, stage: stage.value, context: prepareContext,
  }))
  void pollConnect()
})

const inspectManual = () => run('inspect', async () => {
  autoPipeline.value = false
  source.value = await inspectWechat(manifest.value)
  prepared.value = undefined
  group.value = source.value.groups.length === 1 ? source.value.groups[0].id : ''
})

const previewManual = () => run('preview', async () => {
  if (source.value) coverage.value = await previewWechat(source.value.sourceToken, group.value, start.value, end.value)
})

const archive = () => run('archive', async () => {
  if (!coverage.value) return
  jobId.value = (await archiveWechat(coverage.value.previewToken)).jobId
  job.value = undefined
  setPending(jobId.value)
  void pollArchive()
})

const cancelCurrent = () => run('cancel', async () => {
  autoPipeline.value = false
  if (connecting.value && connectJobId.value) connectJob.value = await cancelWechatConnect(connectJobId.value)
  if (active.value && jobId.value) job.value = await cancelWechat(jobId.value)
})

const clearPlaintext = () => run('clearPlaintext', async () => {
  await clearWechatPlaintext()
  await refreshPlaintext()
})

const forgetKeys = () => run('forgetKeys', async () => {
  await clearWechatKeys()
})

const analyze = () => run('analyze', async () => {
  if (!selected.value) return
  const { analysisId } = await analyzeArchive(selected.value.dataset, privacy.value)
  await router.push(progressRoute(analysisId, 'archive'))
})

async function removeWechatArchive(entry: WechatArchive) {
  busy.value = 'delete'
  error.value = ''
  try {
    await deleteWechatArchive(entry.dataset.corpusId, entry.dataset.datasetId)
    if (selected.value?.dataset.datasetId === entry.dataset.datasetId) {
      selected.value = undefined
    }
    archives.value = archives.value.filter(item => item.dataset.datasetId !== entry.dataset.datasetId)
    await refreshArchives()
  } finally {
    busy.value = ''
  }
}

function pickAnotherGroup() {
  selected.value = undefined
  coverage.value = undefined
}

watch([group, start, end], () => {
  if (!autoPipeline.value) coverage.value = undefined
})

onMounted(() => {
  void run('load', async () => {
    try {
      const meta = await fetchProviders()
      privacyLabels.value = meta.providers.find(item => item.id === 'wechat')?.privacyLabels
    } catch { /* fallback to defaults */ }
    const found = await wechatAccounts()
    accounts.value = found.accounts
    clientVersion.value = found.version
    if (found.accounts.length) folder.value = found.accounts[0].folder
    await refreshArchives()
    await refreshPlaintext()
  })
  jobId.value = sessionStorage.getItem(pendingKey) || ''
  if (jobId.value) void pollArchive()
  const saved = sessionStorage.getItem(connectPendingKey) || ''
  try {
    const value = JSON.parse(saved)
    if (typeof value.id === 'string') connectJobId.value = value.id
    if (value.stage === 'prepare') {
      stage.value = 'prepare'
      prepareContext = value.context
      if (prepareContext) {
        group.value = prepareContext.group
        start.value = prepareContext.start
        end.value = prepareContext.end
        autoPipeline.value = true
      }
    }
  } catch {
    if (/^[a-f0-9]{32}$/.test(saved)) connectJobId.value = saved
  }
  if (connectJobId.value) void pollConnect()
})
onBeforeUnmount(() => { closed = true; clearTimeout(timer) })
</script>

<template>
  <section class="desk-page wechat-page">
    <header class="desk-heading">
      <div class="desk-title">
        <span class="desk-glyph wechat-glyph"><WorkspaceIcon name="connection" :size="22" /></span>
        <div>
          <div class="title-line"><h1>从微信获取聊天记录</h1><ChatSource provider="wechat" /></div>
          <p class="muted tiny">读取本机已登录 Windows 微信 4.x 的群聊记录，全程留在本地</p>
        </div>
      </div>
      <RouterLink class="btn" :to="{ name: 'history' }">返回聊天记录</RouterLink>
    </header>

    <ol class="wizard-steps" aria-label="获取步骤">
      <li :class="{ active: currentStep === 1, done: currentStep > 1 }"><span>1</span>连接微信</li>
      <li :class="{ active: currentStep === 2, done: currentStep > 2 }"><span>2</span>选择群聊与日期</li>
      <li :class="{ active: currentStep === 3 }"><span>3</span>生成报告分析</li>
    </ol>

    <p v-if="error" role="alert" class="desk-alert">{{ error }}</p>
    <DiagnosticCard v-if="diagnostic || pollIssue" :diagnostic="(diagnostic || pollIssue)!" />
    <DiagnosticCard v-for="item in listDiagnostics" :key="item.id" :diagnostic="item" />

    <div class="wechat-layout">
      <section class="card wechat-main">
        <!-- Step 1: Connect WeChat -->
        <template v-if="currentStep === 1">
          <div class="step-head">
            <h2>第 1 步：连接本机微信</h2>
            <span v-if="clientVersion" class="pill">已检测到微信 {{ clientVersion }}</span>
          </div>
          <p class="muted">请确保 Windows 微信已在本机登录。连接后只会列出群聊名称，不会读取任何聊天正文。</p>
          <form class="step-form" @submit.prevent="connect">
            <label v-if="accounts.length" class="field">本机已登录账号
              <select v-model="folder" class="input" :disabled="working">
                <option v-for="item in accounts" :key="item.folder" :value="item.folder">{{ item.wxid }}</option>
              </select>
            </label>
            <label v-else class="field">微信数据目录
              <input v-model="folder" class="input" placeholder="例如 D:\xwechat_files" :disabled="working" />
            </label>

            <div class="notice-box">
              <strong>使用说明</strong>
              <ul>
                <li>只读访问本机已登录账号的本地数据库，不修改客户端，也不上传聊天内容。</li>
                <li>首次读取会获取本机数据库密钥并加密缓存给当前 Windows 用户，避免后续重复读取；仅用于本人设备与本人账号。</li>
                <li>只提取你选中的群和日期范围，退出软件时自动清理临时明文副本。</li>
              </ul>
            </div>

            <div class="action-row">
              <button class="btn btn-primary" type="submit" :disabled="working">
                {{ connecting ? '正在连接微信…' : acknowledged ? '连接微信并读取群列表' : '我已知悉，连接微信' }}
              </button>
              <button v-if="connecting" class="btn" type="button" :disabled="connectJob?.cancelling" @click="cancelCurrent">
                {{ connectJob?.cancelling ? '正在取消…' : '取消' }}
              </button>
            </div>
          </form>

          <section v-if="connecting" class="progress-box" aria-label="连接进度">
            <p role="status">{{ connectJob?.message || '正在连接本机微信…' }}</p>
            <progress :value="connectJob?.progress" max="1" aria-label="连接进度" />
          </section>
        </template>

        <!-- Step 2: Pick Group & Date Range + One-Click Fetch & Archive -->
        <template v-else-if="currentStep === 2">
          <div class="step-head">
            <div>
              <h2>第 2 步：选择要分析的群聊与时段</h2>
              <p v-if="connected" class="muted tiny">微信 {{ connected.wechatVersion }} · 共找到 {{ connected.groups.length }} 个群聊</p>
            </div>
            <button class="btn btn-sm" type="button" :disabled="working" @click="connect">重新连接</button>
          </div>

          <section v-if="working && (stage === 'prepare' || active || busy === 'preview' || busy === 'inspect')" class="progress-box" aria-label="获取与归档进度">
            <div class="progress-head">
              <strong role="status">{{ pipelineMessage || '正在处理…' }}</strong>
              <span v-if="selectedGroupName" class="muted tiny">{{ selectedGroupName }} · {{ start }} 至 {{ end }}</span>
            </div>
            <progress :value="pipelineProgress" max="1" aria-label="获取进度" />
            <button class="btn btn-sm" type="button" :disabled="connectJob?.cancelling || job?.cancelling" @click="cancelCurrent">
              {{ connectJob?.cancelling || job?.cancelling ? '正在取消…' : '取消获取' }}
            </button>
          </section>

          <form v-else-if="connected" class="step-form" @submit.prevent="startOneClickFetch">
            <div class="group-picker">
              <div class="group-picker-head">
                <label class="field-label" for="wx-group-search">选择群聊</label>
                <span class="muted tiny num">{{ filteredGroups.length }} / {{ connected.groups.length }} 个群</span>
              </div>
              <div class="search-box">
                <WorkspaceIcon name="search" :size="16" />
                <input id="wx-group-search" v-model="groupQuery" class="input" type="search"
                  placeholder="输入群名称快速搜索…" :disabled="working" />
              </div>
              <div class="group-list" role="radiogroup" aria-label="微信群列表">
                <label v-for="item in filteredGroups" :key="item.id" class="group-option" :class="{ checked: group === item.id }">
                  <input v-model="group" type="radio" name="wx-group" :value="item.id" :disabled="working" />
                  <GroupAvatar :name="item.name" provider="wechat" />
                  <span class="group-option-name">{{ item.name }}</span>
                </label>
                <p v-if="!filteredGroups.length" class="muted tiny empty-filter">没有匹配的群聊</p>
              </div>
            </div>

            <div class="date-section">
              <div class="preset-row">
                <span class="field-label">快捷时段</span>
                <div class="preset-pills">
                  <button v-for="preset in datePresets" :key="preset.id" type="button" class="preset-pill"
                    :aria-pressed="start === preset.start && end === preset.end" :disabled="working"
                    @click="applyDatePreset(preset)">{{ preset.label }}</button>
                </div>
              </div>
              <WechatRangeFields v-model:start="start" v-model:end="end" :disabled="working"
                hint="只会提取这个时间段内的本群消息与头像，范围之外的数据不会写入磁盘。" />
            </div>

            <div class="action-row">
              <button class="btn btn-primary" type="submit" :disabled="working || !group || !start || !end || start > end">
                获取并归档该群记录
              </button>
              <span v-if="selectedGroupName" class="muted tiny">已选：{{ selectedGroupName }}</span>
            </div>
          </form>
        </template>

        <!-- Step 3: Ready to Analyze -->
        <template v-else-if="selected">
          <div class="step-head">
            <div class="selected-identity">
              <GroupAvatar :name="selected.groupName" :src="archiveAvatar(selected)" provider="wechat" eager />
              <div>
                <div class="title-line"><h2>{{ selected.groupName }}</h2><ChatSource provider="wechat" /></div>
                <p class="muted tiny num">{{ period(selected) }} · 微信 {{ selected.wechatVersion }}</p>
              </div>
            </div>
            <button v-if="connected" class="btn btn-sm" type="button" :disabled="working" @click="pickAnotherGroup">换一个群</button>
          </div>

          <dl class="desk-overview summary-metrics">
            <div><dt>已归档消息</dt><dd>{{ selected.archived.toLocaleString('zh-CN') }} <small>条</small></dd></div>
            <div><dt>参与分析</dt><dd>{{ selected.analyzed.toLocaleString('zh-CN') }} <small>条</small></dd></div>
            <div><dt>已获取头像</dt><dd>{{ avatarCount(selected).toLocaleString('zh-CN') }} <small>个</small></dd></div>
          </dl>

          <details class="desk-details">
            <summary>查看详细归档对账与诊断</summary>
            <dl class="counts detail-counts">
              <div v-for="[label, count] in archiveStats" :key="label"><dt>{{ label }}</dt><dd>{{ count }}</dd></div>
              <div v-for="(count, key) in selected.attachments" :key="key"><dt>附件 · {{ mediaStates[key] || key }}</dt><dd>{{ count }}</dd></div>
              <div v-for="(count, key) in selected.avatars" :key="key"><dt>头像 · {{ mediaStates[key] || key }}</dt><dd>{{ count }}</dd></div>
            </dl>
          </details>

          <div class="privacy-block">
            <h3>分析隐私设置</h3>
            <AnalysisPrivacy v-model="privacy" :disabled="working" :labels="privacyLabels" />
          </div>

          <div class="action-row">
            <button class="btn btn-primary" type="button" :disabled="working || !selected.archived" @click="analyze">
              {{ busy === 'analyze' ? '正在启动分析…' : '开始分析并生成报告' }}
            </button>
            <RouterLink class="btn" :to="{ name: 'history' }">稍后再分析</RouterLink>
          </div>
        </template>
      </section>

      <!-- Side panel: existing WeChat archives for 1-click re-analysis -->
      <aside class="card wechat-side" aria-labelledby="wechat-archives">
        <div class="side-head">
          <h2 id="wechat-archives">已归档的微信群</h2>
          <span class="muted tiny num">{{ archives.length }} 份</span>
        </div>
        <p v-if="!archives.length" class="muted tiny">获取完成后的微信群聊会保存在这里，之后可直接重新分析，无需再连接微信。</p>
        <div v-else class="archive-list" role="group" aria-label="已完成的微信归档">
          <div v-for="entry in archives" :key="entry.dataset.datasetId" class="archive-item-row"
            :class="{ selected: entry.dataset.datasetId === selected?.dataset.datasetId }">
            <button type="button" class="archive-item"
              :aria-pressed="entry.dataset.datasetId === selected?.dataset.datasetId" :disabled="working" @click="selected = entry">
              <GroupAvatar :name="entry.groupName" :src="archiveAvatar(entry)" provider="wechat" />
              <span class="archive-meta">
                <strong>{{ entry.groupName }}</strong>
                <small class="muted num">{{ period(entry) }} · {{ entry.archived.toLocaleString('zh-CN') }} 条</small>
              </span>
            </button>
            <DeleteListAction :item="`${entry.groupName} · ${period(entry)}`"
              label="删除聊天记录" description="将删除这条微信聊天记录。最后一条引用删除后，本机消息归档也会清理。"
              :remove="() => removeWechatArchive(entry)" :disabled="working" disabled-reason="请等待当前微信任务完成或取消后再删除" />
          </div>
        </div>
      </aside>
    </div>

    <!-- Advanced / Offline tools tucked cleanly out of normal users' way -->
    <details class="card advanced-drawer">
      <summary>高级选项：离线快照清单、临时明文与密钥管理</summary>
      <div class="advanced-body">
        <section class="advanced-section" aria-labelledby="wechat-manual">
          <h3 id="wechat-manual">使用已有离线快照清单</h3>
          <p class="muted tiny">适合零接触运行中客户端的场景：手动指定已准备好的本地 SQLite 快照清单路径（只读打开）。</p>
          <form class="inline-form" @submit.prevent="inspectManual">
            <input v-model="manifest" class="input" placeholder="C:\…\manifest.json" :disabled="working" required />
            <button class="btn" type="submit" :disabled="working || !manifest.trim()">读取清单</button>
          </form>
          <form v-if="source && !autoPipeline" class="step-form" @submit.prevent="previewManual">
            <p class="muted tiny">清单声明微信 {{ source.wechatVersion }} · {{ source.shardCount }} 个分片</p>
            <label v-if="source.groups.length > 1" class="field">选择群聊
              <select v-model="group" class="input" :disabled="working" required>
                <option value="" disabled>请选择群聊</option>
                <option v-for="item in source.groups" :key="item.id" :value="item.id">{{ item.name }}</option>
              </select>
            </label>
            <WechatRangeFields v-model:start="start" v-model:end="end" :disabled="working" />
            <button class="btn" type="submit" :disabled="working || !group || !start || !end || start > end">预览覆盖情况</button>
          </form>
          <section v-if="coverage && !autoPipeline" class="coverage-box">
            <dl class="counts detail-counts">
              <div><dt>可读记录</dt><dd>{{ coverage.read }}</dd></div>
              <div><dt>含服务端 ID</dt><dd>{{ coverage.stableIds }}</dd></div>
              <div><dt>可读群分片</dt><dd>{{ coverage.readableShards }}</dd></div>
              <div v-for="(count, key) in coverage.diagnostics" v-show="count" :key="key"><dt>{{ diagnosticLabel(key) }}</dt><dd>{{ count }}</dd></div>
            </dl>
            <button class="btn btn-primary" type="button" :disabled="working || !coverage.read" @click="archive">确认本地归档</button>
          </section>
        </section>

        <section class="advanced-section">
          <h3>本机临时明文与数据库密钥</h3>
          <div class="maintenance-row">
            <div>
              <strong>临时明文副本</strong>
              <p class="muted tiny">
                <template v-if="plaintext.files">{{ plaintext.files }} 个文件 · {{ (plaintext.bytes / 1048576).toFixed(1) }} MiB（退出应用时自动清理，删除不影响已归档记录）</template>
                <template v-else>当前没有残留的临时明文副本。</template>
              </p>
            </div>
            <button class="btn btn-sm" type="button" :disabled="working || !plaintext.files" @click="clearPlaintext">
              {{ busy === 'clearPlaintext' ? '正在删除…' : '立即清理' }}
            </button>
          </div>
          <div class="maintenance-row">
            <div>
              <strong>已缓存的数据库密钥</strong>
              <p class="muted tiny">由 Windows DPAPI 加密保存给当前系统用户；清除后下次连接会重新读取。</p>
            </div>
            <button class="btn btn-sm" type="button" :disabled="working" @click="forgetKeys">
              {{ busy === 'forgetKeys' ? '正在清除…' : '清除密钥缓存' }}
            </button>
          </div>
        </section>
      </div>
    </details>
  </section>
</template>

<style scoped>
.wechat-glyph { color: var(--wechat-color); background: color-mix(in srgb, var(--wechat-color) 11%, var(--panel)); }
.title-line { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }

.wizard-steps {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  list-style: none;
  margin: 0;
  padding: 0;
}
.wizard-steps li {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 10px 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--panel);
  color: var(--muted);
  font-weight: 550;
}
.wizard-steps li span {
  display: grid;
  place-items: center;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: var(--panel-2);
  font-size: var(--text-xs);
  font-weight: 700;
}
.wizard-steps li.active {
  border-color: var(--wechat-color);
  background: color-mix(in srgb, var(--wechat-color) 8%, var(--panel));
  color: var(--fg);
}
.wizard-steps li.active span,
.wizard-steps li.done span {
  background: var(--wechat-color);
  color: #fff;
}
.wizard-steps li.done { color: var(--fg); }

.wechat-layout { display: grid; grid-template-columns: minmax(0, 1.8fr) minmax(260px, 1fr); gap: 20px; align-items: start; }
.wechat-main, .wechat-side { padding: 22px; min-width: 0; display: grid; gap: 16px; }
.step-head, .side-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
.step-form { display: grid; gap: 16px; }

.notice-box {
  display: grid;
  gap: 6px;
  padding: 13px 15px;
  border: 1px solid color-mix(in srgb, var(--wechat-color) 28%, var(--border));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--wechat-color) 5%, var(--panel));
  font-size: var(--text-sm);
}
.notice-box ul { margin: 0; padding-left: 18px; display: grid; gap: 4px; color: var(--muted); }

.group-picker { display: grid; gap: 8px; }
.group-picker-head { display: flex; justify-content: space-between; align-items: baseline; }
.field-label { font-size: var(--text-sm); font-weight: 600; }
.search-box { position: relative; }
.search-box svg { position: absolute; left: 11px; top: 50%; translate: 0 -50%; color: var(--muted); pointer-events: none; }
.search-box .input { padding-left: 34px; width: 100%; }
.group-list {
  display: grid;
  gap: 5px;
  max-height: 260px;
  overflow: auto;
  padding: 6px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--panel-2);
}
.group-option {
  --group-avatar-size: 32px;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 7px 10px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: var(--panel);
  cursor: pointer;
}
.group-option:hover { border-color: color-mix(in srgb, var(--wechat-color) 45%, var(--border)); }
.group-option.checked {
  border-color: var(--wechat-color);
  background: color-mix(in srgb, var(--wechat-color) 9%, var(--panel));
}
.group-option input { margin: 0; accent-color: var(--wechat-color); }
.group-option-name { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 550; }
.empty-filter { text-align: center; padding: 18px 8px; }

.date-section { display: grid; gap: 10px; }
.preset-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.preset-pills { display: flex; gap: 6px; flex-wrap: wrap; }
.preset-pill {
  padding: 4px 10px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--panel-2);
  color: var(--muted);
  font-size: var(--text-xs);
  font-weight: 550;
}
.preset-pill[aria-pressed='true'] {
  border-color: var(--wechat-color);
  background: color-mix(in srgb, var(--wechat-color) 11%, var(--panel));
  color: var(--wechat-color);
}

.progress-box {
  display: grid;
  gap: 10px;
  padding: 16px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--panel-2);
}
.progress-head { display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: 6px 12px; }
.progress-box progress { width: 100%; height: 10px; accent-color: var(--wechat-color); }
.progress-box > .btn { justify-self: start; }

.selected-identity { --group-avatar-size: 46px; display: flex; align-items: center; gap: 12px; min-width: 0; }
.summary-metrics { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.privacy-block { display: grid; gap: 8px; }
.privacy-block h3 { font-size: var(--text-body); }
.action-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }

.archive-list { display: grid; gap: 7px; max-height: 52vh; overflow: auto; }
.archive-item-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  padding-right: 5px;
  border: 1px solid var(--border);
  border-inline-start: 4px solid var(--wechat-color);
  border-radius: var(--radius-sm);
  background: var(--panel);
}
.archive-item-row:hover { background: var(--panel-2); }
.archive-item-row.selected {
  border-color: var(--wechat-color);
  background: color-mix(in srgb, var(--wechat-color) 8%, var(--panel));
}
.archive-item {
  --group-avatar-size: 36px;
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  padding: 9px 8px 9px 10px;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  text-align: left;
}
.archive-meta { min-width: 0; display: grid; gap: 2px; }
.archive-meta strong, .archive-meta small { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

.counts { display: grid; grid-template-columns: repeat(auto-fit, minmax(110px, 1fr)); gap: 8px 14px; margin: 0; }
.detail-counts { margin-top: 10px; }
.counts dt { color: var(--muted); font-size: var(--text-xs); }
.counts dd { margin: 0; font-size: 1.05rem; font-weight: 600; font-variant-numeric: tabular-nums; }

.advanced-drawer { padding: 14px 18px; }
.advanced-drawer > summary { font-weight: 600; color: var(--muted); font-size: var(--text-sm); }
.advanced-body { display: grid; gap: 18px; margin-top: 14px; padding-top: 14px; border-top: 1px solid var(--border); }
.advanced-section { display: grid; gap: 10px; }
.advanced-section h3 { font-size: var(--text-body); }
.inline-form { display: flex; gap: 8px; flex-wrap: wrap; }
.inline-form .input { flex: 1; min-width: 240px; }
.coverage-box { display: grid; gap: 10px; padding: 12px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--panel-2); }
.coverage-box > .btn { justify-self: start; }
.maintenance-row { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 10px 12px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--panel-2); }
.maintenance-row p { margin-top: 2px; }

@media (max-width: 900px) {
  .wechat-layout { grid-template-columns: 1fr; }
  .wizard-steps { grid-template-columns: 1fr; }
}
@media (max-width: 520px) {
  .summary-metrics { grid-template-columns: 1fr; }
}
</style>
