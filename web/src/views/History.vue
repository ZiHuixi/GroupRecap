<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchHistory, fetchTaskMembers, deleteHistoryTask, deleteUnreferencedArchive, fetchUnreferencedArchives, historyBusy, historyDate, historyReady, historyTaskPath, napcatAction, qqGroupAvatar, type HistoryTask, type UnreferencedArchive } from '../api/napcat'
import { analyzeArchive, fetchAllArchives, fetchArchiveMembers, fetchProviders, type ArchiveEntry, type ProviderMeta } from '../api/providers'
import { deleteWechatArchive } from '../api/wechat'
import DiagnosticCard from '../components/DiagnosticCard.vue'
import { readDiagnostic, type Diagnostic } from '../lib/diagnostics'
import { deleteAnalysis } from '../api/analysis'
import AnalysisPrivacy from '../components/AnalysisPrivacy.vue'
import ChatSource from '../components/ChatSource.vue'
import DeleteListAction from '../components/DeleteListAction.vue'
import GroupAvatar from '../components/GroupAvatar.vue'
import MemberFilterPanel from '../components/MemberFilterPanel.vue'
import WorkspaceIcon from '../components/WorkspaceIcon.vue'
import { bytes, duration } from '../lib/format'
import { analysisDateRange, analysisProgressLocation, forgetAnalysis, progressRoute } from '../lib/report-workflow'
import type { HistoryAnalysis } from '../api/napcat'
import type { InputSettings, MemberFilterCandidate, Privacy } from '../types/analysis'

const route = useRoute(), router = useRouter()
const tasks = ref<HistoryTask[]>([])
const archives = ref<UnreferencedArchive[]>([])
const providerList = ref<ProviderMeta[]>([])
const externalArchives = ref<ArchiveEntry[]>([])
const archiveDiagnostics = ref<Diagnostic[]>([])
const archiveError = ref('')
const sourceFilter = ref<'all' | string>('all')
const activeId = ref(String(route.query.task || ''))
const activeArchiveKey = ref(String(route.query.archive || ''))
const filteredTasks = computed(() =>
  sourceFilter.value === 'all' || sourceFilter.value === 'napcat' ? tasks.value : [],
)
const filteredExternal = computed(() =>
  externalArchives.value.filter(item => sourceFilter.value === 'all' || item.provider === sourceFilter.value),
)
const totalRecordCount = computed(() => tasks.value.length + externalArchives.value.length)
const historySources = computed(() => {
  const rows: { id: string; label: string; count: number }[] = []
  if (tasks.value.length) rows.push({ id: 'napcat', label: 'QQ', count: tasks.value.length })
  const extCounts = new Map<string, { id: string; label: string; count: number }>()
  for (const item of externalArchives.value) {
    const existing = extCounts.get(item.provider)
    if (existing) existing.count += 1
    else extCounts.set(item.provider, { id: item.provider, label: item.providerName || item.provider, count: 1 })
  }
  return [...rows, ...extCounts.values()]
})
const selectedArchive = computed(() => {
  if (activeArchiveKey.value) {
    return filteredExternal.value.find(item => `${item.provider}:${item.dataset.datasetId}` === activeArchiveKey.value)
  }
  if (!filteredTasks.value.length && filteredExternal.value.length) return filteredExternal.value[0]
  return undefined
})
const selected = computed(() => {
  if (selectedArchive.value) return undefined
  return filteredTasks.value.find(task => task.id === activeId.value) ?? filteredTasks.value[0]
})
const selectedProviderPrivacyLabels = computed(() => {
  const providerId = selectedArchive.value?.provider || 'napcat'
  return providerList.value.find(item => item.id === providerId)?.privacyLabels
})
const loaded = ref(false)
const loadError = ref('')
const actionError = ref('')
const storageError = ref('')
const storageNotice = ref('')
const archivesLoaded = ref(false)
const busy = ref(false)
const panel = ref<'analysis' | 'range' | ''>('')
const privacy = ref<Privacy>({ mode: 'share', hide: [] })
const startDate = ref(''), endDate = ref('')
const analysisStart = ref(''), analysisEnd = ref('')
const memberCandidates = ref<MemberFilterCandidate[]>([])
const memberAddressing = ref<'uin' | 'uid' | 'alias'>('uin')
const membersLoading = ref(false)
const membersError = ref('')
const membersLoadedKey = ref('')
const membersOpen = ref(false)
const excludeSelf = ref<string[]>([])
const excludeAll = ref<string[]>([])
let memberRequestId = 0
const now = ref(Date.now() / 1000)
const earliest = computed(() => selected.value ? historyDate(selected.value.spec.start) : '')
const latest = computed(() => selected.value ? historyDate(selected.value.spec.end) : '')
const analysisRangeValid = computed(() => {
  const start = analysisStart.value || earliest.value
  const end = analysisEnd.value || latest.value
  return start >= earliest.value && end <= latest.value && start <= end
})
const analysisSettings = computed(() => analysisDateRange(
  analysisStart.value === earliest.value ? '' : analysisStart.value,
  analysisEnd.value === latest.value ? '' : analysisEnd.value,
))
const memberFilterInput = computed<InputSettings | undefined>(() => {
  if (!excludeSelf.value.length && !excludeAll.value.length) return undefined
  return {
    filters: {
      exclude_uins: excludeSelf.value,
      exclude_interaction_uins: excludeAll.value,
    },
  }
})
const fullAnalysisSettings = computed<InputSettings>(() => ({
  ...analysisSettings.value,
  ...(memberFilterInput.value ?? {}),
}))
const shieldedMemberCount = computed(() => new Set([...excludeSelf.value, ...excludeAll.value]).size)
const capture = computed(() => selected.value?.captureProgress)
const corpusSize = computed(() => selected.value?.corpusDbBytes == null ? '暂不可用' : bytes(selected.value.corpusDbBytes))
const overall = computed(() => capture.value?.overallFraction)
const elapsed = computed(() => capture.value ? duration(now.value - capture.value.startedAt) : '')
function formatEstimate(seconds: number) {
  const interval = seconds < 60 ? 5 : seconds < 3600 ? 30 : 300
  return duration(Math.max(interval, Math.ceil(seconds / interval) * interval))
}
function currentEstimate(seconds?: number | null) {
  if (seconds == null) return null
  const age = selected.value?.status === 'waiting' || capture.value?.estimateAt == null
    ? 0 : Math.max(0, now.value - capture.value.estimateAt)
  return Math.max(0, seconds - age)
}
function displayEstimate(seconds?: number | null, range?: { minSeconds: number; maxSeconds: number } | null) {
  const current = currentEstimate(seconds)
  if (current == null) return null
  const low = currentEstimate(range?.minSeconds)
  const high = currentEstimate(range?.maxSeconds)
  if ((high ?? current) <= 0) return null
  if (low != null && high != null && high > low) {
    const lower = formatEstimate(low), upper = formatEstimate(high)
    if (lower !== upper) return `约 ${lower}–${upper}`
  }
  return `约 ${formatEstimate(current)}`
}
const remaining = computed(() => {
  if (selected.value?.status === 'waiting') return '等待 QQ 恢复后更新'
  const estimate = displayEstimate(capture.value?.remainingSeconds, capture.value?.remainingRange)
  return estimate ?? (capture.value?.remainingSeconds != null ? '正在更新估时' : '正在测算')
})
const hasActiveFetch = computed(() => tasks.value.some(task => historyBusy(task.status)))
const pending = computed(() => selected.value?.analyses?.some(analysis => !analysis.done && analysis.stage !== 'done'))
const diagnostics: Record<string, string> = {
  unresolvedReplies: '未能定位原消息的回复', unexpandedForwards: '未展开的合并转发', unknownElements: '暂未识别的消息元素',
}
let timer: ReturnType<typeof setTimeout> | undefined
let closed = false
let refreshId = 0

async function refresh() {
  const requestId = ++refreshId
  try {
    const result = await fetchHistory()
    if (closed || requestId !== refreshId) return
    now.value = Date.now() / 1000
    tasks.value = result
    loaded.value = true
    loadError.value = ''
  } catch (error) {
    if (!closed && requestId === refreshId) loadError.value = (error as Error).message
  }
}

async function refreshArchives() {
  try {
    archives.value = await fetchUnreferencedArchives()
    storageError.value = ''
    archivesLoaded.value = true
  } catch (error) {
    storageError.value = (error as Error).message
  }
}

async function poll() {
  await refresh()
  if (!closed) timer = setTimeout(poll, 3000)
}

watch(() => route.query.task, task => {
  activeId.value = String(task || '')
  if (activeId.value) activeArchiveKey.value = ''
})
watch(() => route.query.archive, archive => {
  activeArchiveKey.value = String(archive || '')
  if (activeArchiveKey.value) activeId.value = ''
})
watch(() => selected.value?.id ?? selectedArchive.value?.dataset.datasetId, () => {
  panel.value = ''
  actionError.value = ''
  resetMembers()
})
watch([analysisStart, analysisEnd], () => {
  if (membersOpen.value && selected.value && analysisRangeValid.value) {
    void loadMembers()
  }
})

function select(task: HistoryTask) {
  activeArchiveKey.value = ''
  activeId.value = task.id
  void router.replace({ name: 'history', query: { task: task.id } })
}

function selectArchive(entry: ArchiveEntry) {
  const key = `${entry.provider}:${entry.dataset.datasetId}`
  activeId.value = ''
  activeArchiveKey.value = key
  void router.replace({ name: 'history', query: { archive: key } })
}

function archiveGroupAvatar(entry: ArchiveEntry) {
  if (entry.provider === 'wechat') {
    return `/api/wechat/archives/${encodeURIComponent(entry.dataset.corpusId)}/${encodeURIComponent(entry.dataset.datasetId)}/group-avatar`
  }
  return undefined
}

async function analyzeExternalArchive(entry: ArchiveEntry) {
  busy.value = true
  actionError.value = ''
  try {
    const result = await analyzeArchive(entry.dataset, privacy.value, memberFilterInput.value)
    if (!closed) await router.push(progressRoute(result.analysisId, 'archive'))
  } catch (error) {
    actionError.value = (error as Error).message
  } finally {
    busy.value = false
  }
}

async function removeTask(task: HistoryTask) {
  busy.value = true
  actionError.value = ''
  try {
    const result = await deleteHistoryTask(task.id)
    storageNotice.value = result.archiveRemoved
      ? `已移除消息归档，释放约 ${bytes(result.reclaimedBytes)}。`
      : '聊天记录已删除。剩余消息归档可在本页查看。'
    ++refreshId
    const wasSelected = selected.value?.id === task.id
    tasks.value = tasks.value.filter(row => row.id !== task.id)
    if (sourceFilter.value !== 'all' && !historySources.value.some(opt => opt.id === sourceFilter.value)) {
      sourceFilter.value = 'all'
    }
    if (wasSelected) {
      const next = filteredTasks.value[0]
      const nextExt = filteredExternal.value[0]
      if (next) select(next)
      else if (nextExt) selectArchive(nextExt)
      else {
        activeId.value = ''
        await router.replace({ name: 'history' })
      }
    }
    await refresh()
    await refreshArchives()
  } finally { busy.value = false }
}

async function removeExternalArchive(entry: ArchiveEntry) {
  busy.value = true
  actionError.value = ''
  try {
    const result = await deleteWechatArchive(entry.dataset.corpusId, entry.dataset.datasetId)
    storageNotice.value = result.archiveRemoved
      ? `已移除消息归档，释放约 ${bytes(result.reclaimedBytes)}。`
      : '聊天记录已删除。剩余消息归档可在本页查看。'
    const deletedKey = `${entry.provider}:${entry.dataset.datasetId}`
    const wasSelected = selectedArchive.value
      ? `${selectedArchive.value.provider}:${selectedArchive.value.dataset.datasetId}` === deletedKey
      : false
    externalArchives.value = externalArchives.value.filter(
      item => `${item.provider}:${item.dataset.datasetId}` !== deletedKey,
    )
    if (sourceFilter.value !== 'all' && !historySources.value.some(opt => opt.id === sourceFilter.value)) {
      sourceFilter.value = 'all'
    }
    if (wasSelected) {
      const nextExt = filteredExternal.value[0]
      const nextTask = filteredTasks.value[0]
      if (nextExt) selectArchive(nextExt)
      else if (nextTask) select(nextTask)
      else {
        activeArchiveKey.value = ''
        await router.replace({ name: 'history' })
      }
    }
    await refreshProviderArchives()
    await refreshArchives()
  } finally { busy.value = false }
}

async function removeAnalysis(id: string) {
  busy.value = true
  actionError.value = ''
  try {
    const result = await deleteAnalysis(id)
    storageNotice.value = result.archiveRemoved
      ? `分析已删除，消息归档同时释放约 ${bytes(result.reclaimedBytes)}。`
      : '分析及其专属文件已删除。'
    ++refreshId
    forgetAnalysis(id)
    tasks.value = tasks.value.map(task => ({ ...task, analyses: task.analyses?.filter(analysis => analysis.analysisId !== id) }))
    await refresh()
    await refreshArchives()
  } finally { busy.value = false }
}

async function removeArchive(archive: UnreferencedArchive) {
  busy.value = true
  storageError.value = ''
  storageNotice.value = ''
  try {
    const result = await deleteUnreferencedArchive(archive.corpusId)
    archives.value = archives.value.filter(row => row.corpusId !== archive.corpusId)
    storageNotice.value = `已清理孤立消息归档，释放约 ${bytes(result.reclaimedBytes)}。`
  } finally { busy.value = false }
}

function analysisDateLabel(analysis: HistoryAnalysis) {
  return analysis.created ? new Date(analysis.created * 1000).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false }) : analysis.analysisId
}

function openRange(task: HistoryTask) {
  panel.value = 'range'
  startDate.value = historyDate(task.spec.start)
  endDate.value = historyDate(Math.max(Date.now() / 1000, task.spec.end))
}

function resetMembers() {
  memberRequestId++
  membersOpen.value = false
  membersLoading.value = false
  membersError.value = ''
  membersLoadedKey.value = ''
  memberCandidates.value = []
  excludeSelf.value = []
  excludeAll.value = []
}

async function loadMembers(force = false) {
  let key = ''
  if (selected.value) {
    if (!analysisRangeValid.value) return
    key = `task:${selected.value.id}:${analysisSettings.value.startMs || 0}:${analysisSettings.value.endMs || 0}`
  } else if (selectedArchive.value) {
    key = `archive:${selectedArchive.value.provider}:${selectedArchive.value.dataset.corpusId}:${selectedArchive.value.dataset.datasetId}`
  } else {
    return
  }
  if (!force && membersLoadedKey.value === key) return
  const requestId = ++memberRequestId
  membersLoading.value = true
  membersError.value = ''
  try {
    const result = selected.value
      ? await fetchTaskMembers(selected.value.id, {
          startMs: analysisSettings.value.startMs || undefined,
          endMs: analysisSettings.value.endMs || undefined,
        })
      : await fetchArchiveMembers(selectedArchive.value!.dataset)
    if (closed || requestId !== memberRequestId) return
    memberCandidates.value = result.members
    memberAddressing.value = result.addressing
    membersLoadedKey.value = key
  } catch (error) {
    if (!closed && requestId === memberRequestId) {
      membersError.value = (error as Error).message
    }
  } finally {
    if (!closed && requestId === memberRequestId) membersLoading.value = false
  }
}

function onMembersToggle(event: Event) {
  const open = (event.target as HTMLDetailsElement).open
  membersOpen.value = open
  if (open) void loadMembers()
}

watch(panel, async value => {
  if (value !== 'analysis') return
  await nextTick()
  document.querySelector('.analysis-config')?.scrollIntoView({ block: 'start' })
})

function openAnalysis() {
  panel.value = 'analysis'
  analysisStart.value = earliest.value
  analysisEnd.value = latest.value
  privacy.value = { mode: 'share', hide: [] }
  resetMembers()
}

async function run(task: HistoryTask, action: string, body?: unknown) {
  busy.value = true
  actionError.value = ''
  try {
    const result = await napcatAction<{analysisId: string}>(`${historyTaskPath(task.id)}/${action}`, body)
    if (!closed && action === 'analyze') {
      await router.push(progressRoute(result.analysisId, 'history', task.id))
    } else {
      panel.value = ''
      await refresh()
    }
  } catch (error) { actionError.value = (error as Error).message }
  finally { busy.value = false }
}

function statusText(task: HistoryTask) {
  if (task.status === 'complete_with_warnings') return '已保存 · 有提示'
  if (historyReady(task.status)) return '已保存'
  if (task.status === 'queued') return '准备获取'
  if (task.status === 'waiting') return '等待恢复'
  if (task.status === 'verifying') return '核验与保存'
  if (historyBusy(task.status)) return '正在获取'
  return '可继续获取'
}

function privacyLabel(mode?: Privacy['mode']) {
  return mode === 'public' ? '公开' : mode === 'share' ? '群内分享' : '仅自己'
}

async function refreshProviderArchives() {
  try {
    const res = await fetchAllArchives()
    if (closed) return
    externalArchives.value = res.archives.filter(item => item.provider !== 'napcat')
    archiveDiagnostics.value = (res.diagnostics || []).map(readDiagnostic).filter((row): row is Diagnostic => !!row)
    archiveError.value = ''
  } catch (error) { if (!closed) archiveError.value = (error as Error).message }
}

onMounted(() => {
  void refreshArchives()
  void poll()
  void fetchProviders().then(meta => { providerList.value = meta.providers }).catch(() => {})
  void refreshProviderArchives()
})
onBeforeUnmount(() => { closed = true; clearTimeout(timer) })
</script>

<template>
  <section class="desk-page">
    <header class="desk-heading">
      <div class="desk-title"><span class="desk-glyph"><WorkspaceIcon name="history" :size="22" /></span><h1>聊天记录</h1></div>
      <div class="desk-actions">
        <template v-if="providerList.length">
          <RouterLink v-for="p in providerList" :key="p.id" class="btn" :to="p.acquireRoute">
            <WorkspaceIcon name="new" :size="17" /> {{ p.acquireLabel }}
          </RouterLink>
        </template>
        <template v-else>
          <RouterLink class="btn" :to="{ name: 'wechat' }"><WorkspaceIcon name="new" :size="17" /> 从微信获取</RouterLink>
          <RouterLink class="btn" :to="{ name: 'qq' }"><WorkspaceIcon name="new" :size="17" /> 从 QQ 获取</RouterLink>
        </template>
      </div>
    </header>
    <div v-if="archiveError || archiveDiagnostics.length" class="desk-alert" role="status">
      <p>{{ archiveError || '部分消息来源的归档读取失败，已显示可读结果。' }}</p>
      <DiagnosticCard v-for="item in archiveDiagnostics" :key="item.id" :diagnostic="item">
        <span v-if="item.providerId" class="tiny muted">{{ providerList.find(row => row.id === item.providerId)?.displayName || item.providerId }}</span>
      </DiagnosticCard>
      <button class="btn btn-sm" type="button" @click="refreshProviderArchives">重试归档读取</button>
    </div>
    <div v-if="loadError" class="desk-alert row" role="alert">{{ loadError }} <button class="btn btn-sm" @click="refresh">重试</button></div>
    <p v-if="!loaded && !loadError" class="desk-state" role="status">正在读取聊天记录…</p>
    <div v-else-if="loaded && !tasks.length && !externalArchives.length" class="empty" role="status">
      <span class="desk-glyph"><WorkspaceIcon name="history" /></span><strong>选择上方的来源，获取一份群聊记录</strong>
      <p class="muted">QQ 需要连接 NapCat，微信需要本机 Windows 微信。想先看看效果？</p>
      <a class="btn" href="/api/sample/report" target="_blank" rel="noopener">免登录查看示例报告</a>
    </div>

    <div v-if="historySources.length > 1" class="source-tabs" role="group" aria-label="按来源筛选聊天记录">
      <button type="button" class="source-tab" :aria-pressed="sourceFilter === 'all'" @click="sourceFilter = 'all'">
        全部来源 <span class="num">{{ totalRecordCount }}</span>
      </button>
      <button v-for="opt in historySources" :key="opt.id" type="button" class="source-tab" :data-provider="opt.id"
        :aria-pressed="sourceFilter === opt.id" @click="sourceFilter = opt.id">
        {{ opt.label }} <span class="num">{{ opt.count }}</span>
      </button>
    </div>

    <div v-if="selected || selectedArchive" class="history-layout">
      <div class="history-list" role="group" aria-label="已获取的聊天记录">
        <div v-for="task in filteredTasks" :key="'napcat:' + task.id" class="history-list-row"
          data-provider="napcat" :class="{ selected: selected?.id === task.id }">
          <button class="history-entry" :aria-pressed="selected?.id === task.id" :disabled="busy" @click="select(task)">
            <GroupAvatar :name="task.spec.name || task.spec.group" :src="qqGroupAvatar(task.spec.group)" provider="napcat" />
            <span>
              <span class="entry-title-row"><strong>{{ task.spec.name || task.spec.group }}</strong><ChatSource provider="napcat" /></span>
              <small class="muted num">{{ historyDate(task.spec.start) }} — {{ historyDate(task.spec.end) }}</small>
            </span>
          </button>
          <DeleteListAction :item="`${task.spec.name || task.spec.group} · ${historyDate(task.spec.start)} 至 ${historyDate(task.spec.end)}`"
            label="删除聊天记录" description="将删除这条记录和续传断点。最后一条引用删除后，消息归档也会清理。"
            :remove="() => removeTask(task)" :disabled="busy || hasActiveFetch" disabled-reason="请先暂停聊天获取" />
        </div>
        <div v-for="entry in filteredExternal" :key="entry.provider + ':' + entry.dataset.datasetId" class="history-list-row"
          :data-provider="entry.provider" :class="{ selected: selectedArchive?.dataset.datasetId === entry.dataset.datasetId }">
          <button class="history-entry" :aria-pressed="selectedArchive?.dataset.datasetId === entry.dataset.datasetId" :disabled="busy" @click="selectArchive(entry)">
            <GroupAvatar :name="entry.groupName || entry.dataset.corpusId.slice(0, 8)" :src="archiveGroupAvatar(entry)" :provider="entry.provider" />
            <span>
              <span class="entry-title-row"><strong>{{ entry.groupName || entry.dataset.corpusId.slice(0, 8) }}</strong><ChatSource :provider="entry.provider" :label="entry.providerName" /></span>
              <small class="muted num">{{ historyDate(entry.dataset.startMs / 1000) }} — {{ historyDate(entry.dataset.endMs / 1000) }} · {{ entry.archived.toLocaleString('zh-CN') }} 条</small>
            </span>
          </button>
          <DeleteListAction v-if="entry.provider === 'wechat'"
            :item="`${entry.groupName || entry.dataset.corpusId.slice(0, 8)} · ${historyDate(entry.dataset.startMs / 1000)} 至 ${historyDate(entry.dataset.endMs / 1000)}`"
            label="删除聊天记录" description="将删除这条微信聊天记录。最后一条引用删除后，本机消息归档也会清理。"
            :remove="() => removeExternalArchive(entry)" :disabled="busy" />
        </div>
      </div>
      <section v-if="selectedArchive" class="card history-detail">
        <div class="history-content">
          <header class="history-head">
            <div class="history-identity">
              <GroupAvatar :name="selectedArchive.groupName || '微信群聊'" :src="archiveGroupAvatar(selectedArchive)" :provider="selectedArchive.provider" eager />
              <div>
                <div class="entry-title-row">
                  <h2>{{ selectedArchive.groupName || selectedArchive.dataset.corpusId.slice(0, 8) }}</h2>
                  <ChatSource :provider="selectedArchive.provider" :label="selectedArchive.providerName" />
                </div>
                <p class="muted num">{{ historyDate(selectedArchive.dataset.startMs / 1000) }} — {{ historyDate(selectedArchive.dataset.endMs / 1000) }}<template v-if="selectedArchive.wechatVersion"> · 微信 {{ selectedArchive.wechatVersion }}</template></p>
              </div>
            </div>
            <span class="pill pill-accent">已归档</span>
          </header>
          <dl class="desk-overview">
            <div><dt>已归档消息</dt><dd>{{ (selectedArchive.archived ?? 0).toLocaleString('zh-CN') }} <small>条</small></dd></div>
            <div><dt>参与分析消息</dt><dd>{{ (selectedArchive.analyzed ?? 0).toLocaleString('zh-CN') }} <small>条</small></dd></div>
          </dl>
          <form v-if="panel === 'analysis'" id="external-analysis" class="analysis-config" @submit.prevent="analyzeExternalArchive(selectedArchive)">
            <details class="analysis-dates analysis-members" :open="membersOpen" @toggle="onMembersToggle">
              <summary>
                屏蔽群成员 / 机器人
                <span v-if="shieldedMemberCount" class="pill pill-accent">已屏蔽 {{ shieldedMemberCount }} 人</span>
              </summary>
              <div class="analysis-members-body">
                <MemberFilterPanel
                  v-model:exclude-self="excludeSelf"
                  v-model:exclude-all="excludeAll"
                  :members="memberCandidates"
                  :addressing="memberAddressing"
                  :loading="membersLoading"
                  :error="membersError"
                  :disabled="busy"
                  compact
                  @retry="loadMembers(true)"
                />
              </div>
            </details>
            <h3>分析隐私设置</h3>
            <AnalysisPrivacy v-model="privacy" :disabled="busy" :labels="selectedProviderPrivacyLabels" />
          </form>
          <p v-if="actionError" class="desk-alert" role="alert">{{ actionError }}</p>
        </div>
        <footer class="panel-actions history-actions">
          <template v-if="panel === 'analysis'">
            <button class="btn" :disabled="busy" @click="panel = ''">取消</button>
            <button class="btn btn-primary" form="external-analysis" type="submit" :disabled="busy || !selectedArchive.archived">{{ busy ? '正在提交…' : '开始分析此归档' }}</button>
          </template>
          <template v-else>
            <RouterLink class="btn" :to="providerList.find(p => p.id === selectedArchive?.provider)?.acquireRoute || '/wechat'">补充或重新获取</RouterLink>
            <div class="desk-actions">
              <button class="btn btn-primary" :disabled="busy || !selectedArchive.archived" @click="panel = 'analysis'; privacy = { mode: 'share', hide: [] }; resetMembers()">开始分析</button>
            </div>
          </template>
        </footer>
      </section>
      <section v-else-if="selected" class="card history-detail">
        <div class="history-content">
          <header class="history-head">
            <div class="history-identity">
              <GroupAvatar :name="selected.spec.name || selected.spec.group" :src="qqGroupAvatar(selected.spec.group)" provider="napcat" eager />
              <div>
                <div class="entry-title-row"><h2>{{ selected.spec.name || selected.spec.group }}</h2><ChatSource provider="napcat" /></div>
                <p class="muted num">群 {{ selected.spec.group }} · {{ historyDate(selected.spec.start) }} — {{ historyDate(selected.spec.end) }}</p>
              </div>
            </div>
            <span class="pill" :class="{ 'pill-accent': historyReady(selected.status) }">{{ statusText(selected) }}</span>
          </header>
          <section v-if="historyBusy(selected.status)" class="capture-card" aria-label="获取进度">
            <header class="capture-heading">
              <div>
                <h3 role="status">{{ selected.message || statusText(selected) }}</h3>
                <p v-if="capture?.activeRange" class="muted tiny num">当前区间 {{ historyDate(capture.activeRange.start) }} — {{ historyDate(capture.activeRange.end) }}</p>
              </div>
              <small v-if="elapsed" class="muted num">已用 {{ elapsed }}</small>
            </header>
            <dl class="desk-overview capture-metrics">
              <div><dt>已获取消息</dt><dd>{{ selected.messages.toLocaleString('zh-CN') }} <small>条</small></dd></div>
              <div><dt>总体进度</dt><dd>{{ overall == null ? '准备中' : `${Math.floor(overall * 100)}%` }}</dd></div>
              <div><dt>预计总剩余</dt><dd>{{ remaining }}</dd></div>
            </dl>
            <small class="muted num">群消息库大小 {{ corpusSize }}</small>
            <progress :value="overall ?? undefined" :max="1" aria-label="获取任务总体进度" />
          </section>
          <template v-else>
            <dl class="desk-overview">
              <div><dt>已保存消息</dt><dd>{{ selected.messages.toLocaleString('zh-CN') }} <small>条</small></dd></div>
              <div><dt>群消息库大小</dt><dd>{{ corpusSize }}</dd></div>
            </dl>
            <p v-if="selected.message" class="desk-note" role="status"><WorkspaceIcon name="info" :size="16" />{{ selected.message }}</p>
            <DiagnosticCard v-if="selected.diagnostic" :diagnostic="selected.diagnostic" />
          </template>
          <small v-if="selected.corpusDbBytes != null" class="muted">同一账号下同一群的记录共用此消息库。</small>
          <small v-if="selected.avatars?.total" class="muted num">
            成员头像 {{ selected.avatars.ready.toLocaleString('zh-CN') }} / {{ selected.avatars.total.toLocaleString('zh-CN') }} 张
            <template v-if="selected.avatars.failed"> · {{ selected.avatars.failed.toLocaleString('zh-CN') }} 张暂未获取</template>
            <template v-if="!historyBusy(selected.status) && selected.avatars.pending"> · {{ selected.avatars.pending.toLocaleString('zh-CN') }} 张待补取</template>
          </small>
          <small v-if="selected.mediaPrefetch?.target" class="muted num">已预取 {{ selected.mediaPrefetch.ready }} 张报告素材，可在编辑器补取。</small>
          <small v-if="selected.coverage?.reusedSegments" class="muted num">复用 {{ selected.coverage.reusedSegments }} 个已核验区间</small>
          <details class="desk-details" v-if="selected.coverage?.samples.length">
            <summary>查看疑似缺口</summary>
            <p v-for="(sample, index) in selected.coverage.samples" :key="index" class="muted">{{ historyDate(sample.start) }} — {{ historyDate(sample.end) }} · 跳过 {{ sample.span }} 个序号</p>
          </details>
          <details class="desk-details" v-if="selected.segments?.some(segment => segment.error)">
            <summary>查看未完成区间</summary>
            <p v-for="segment in selected.segments.filter(segment => segment.error)" :key="segment.id" class="muted">{{ historyDate(segment.start) }} — {{ historyDate(segment.end) }} · {{ segment.error }}</p>
          </details>
          <details class="desk-details" v-if="selected.diagnostics && Object.keys(selected.diagnostics).length">
            <summary>消息解析提示</summary>
            <p v-for="(count, key) in selected.diagnostics" :key="key" class="muted">{{ diagnostics[key] || key }} · {{ count }} 处</p>
          </details>
          <section class="analysis-list" aria-labelledby="analysis-list-title">
            <h3 id="analysis-list-title">这份记录的分析</h3>
            <p v-if="!selected.analyses?.length" class="muted">还没有分析。</p>
            <div v-for="analysis in selected.analyses" :key="analysis.analysisId" class="history-analysis">
              <div>
                <strong>{{ analysis.stage === 'done' ? `分析 · ${privacyLabel(analysis.privacy)}` : analysis.message || '正在分析…' }}</strong>
                <small class="muted num">{{ analysisDateLabel(analysis) }}<template v-if="analysis.dataset && selected.dataset && analysis.dataset.datasetId !== selected.dataset.datasetId"> · 更新记录前的版本</template><template v-if="analysis.bytes != null"> · 分析文件 {{ bytes(analysis.bytes) }}</template></small>
              </div>
              <div v-if="analysis.stage === 'done'" class="desk-actions history-analysis-actions">
                <RouterLink class="btn btn-sm" :to="{ name: 'editor', params: { id: analysis.analysisId } }">打开报告</RouterLink>
                <DeleteListAction :item="`${selected.spec.name || selected.spec.group} · ${analysisDateLabel(analysis)}`"
                  label="删除分析" description="将删除这份分析和专属文件。其他任务使用的消息归档会保留。"
                  :remove="() => removeAnalysis(analysis.analysisId)" :disabled="busy" />
              </div>
              <RouterLink v-else-if="!analysis.done" class="btn btn-sm" :to="analysisProgressLocation(analysis.analysisId, 'history', selected.id)">查看进度</RouterLink>
            </div>
          </section>
          <form v-if="panel === 'range'" id="history-range" class="history-range" @submit.prevent="run(selected, 'extend', { start: startDate, end: endDate })">
            <label class="field">最早日期<input v-model="startDate" class="input" type="date" required /></label>
            <label class="field">获取到<input v-model="endDate" class="input" type="date" required /></label>
          </form>
          <form v-if="panel === 'analysis'" id="history-analysis" class="analysis-config" @submit.prevent="run(selected, 'analyze', { privacy, inputSettings: fullAnalysisSettings })">
            <h3>分析设置</h3>
            <p class="muted">统计范围 <strong class="num">{{ analysisStart || earliest }} — {{ analysisEnd || latest }}</strong></p>
            <details class="analysis-dates">
              <summary>只分析其中一段日期</summary>
              <div class="history-range">
                <label class="field">统计起始日期<input v-model="analysisStart" class="input" type="date" :min="earliest" :max="latest" :disabled="busy" /></label>
                <label class="field">统计结束日期<input v-model="analysisEnd" class="input" type="date" :min="earliest" :max="latest" :disabled="busy" /></label>
              </div>
            </details>
            <details class="analysis-dates analysis-members" :open="membersOpen" @toggle="onMembersToggle">
              <summary>
                屏蔽群成员 / 机器人
                <span v-if="shieldedMemberCount" class="pill pill-accent">已屏蔽 {{ shieldedMemberCount }} 人</span>
              </summary>
              <div class="analysis-members-body">
                <MemberFilterPanel
                  v-model:exclude-self="excludeSelf"
                  v-model:exclude-all="excludeAll"
                  :members="memberCandidates"
                  :addressing="memberAddressing"
                  :loading="membersLoading"
                  :error="membersError"
                  :disabled="busy"
                  compact
                  @retry="loadMembers(true)"
                />
              </div>
            </details>
            <p v-if="!analysisRangeValid" class="desk-alert" role="alert">请选择记录范围内的日期，起始日期应早于或等于结束日期。</p>
            <AnalysisPrivacy v-model="privacy" :disabled="busy" />
          </form>
          <p v-if="actionError" class="desk-alert" role="alert">{{ actionError }}</p>
        </div>
        <footer class="panel-actions history-actions">
          <template v-if="panel">
            <button class="btn" :disabled="busy" @click="panel = ''">取消</button>
            <button v-if="panel === 'range'" class="btn btn-primary" form="history-range" type="submit" :disabled="busy || hasActiveFetch || !startDate || !endDate || startDate > endDate">保存范围并继续获取</button>
            <button v-else class="btn btn-primary" form="history-analysis" type="submit" :disabled="busy || pending || !analysisRangeValid || !historyReady(selected.status) || !selected.messages">{{ busy ? '正在提交…' : '开始分析此记录' }}</button>
          </template>
          <template v-else>
            <a v-if="historyReady(selected.status)" :href="`/api/napcat${historyTaskPath(selected.id)}/download`" class="btn">保存聊天快照</a>
            <div class="desk-actions">
              <button v-if="historyBusy(selected.status)" class="btn" :disabled="busy" @click="run(selected, 'pause')">暂停并保存断点</button>
              <template v-else>
                <button class="btn" :disabled="busy || hasActiveFetch" @click="openRange(selected)">更新日期范围</button>
                <button v-if="!historyReady(selected.status)" class="btn btn-primary" :disabled="busy || hasActiveFetch" @click="run(selected, 'resume')">继续获取</button>
                <button v-if="selected.status === 'complete_with_warnings' && (selected.forwardFailures ?? 1) > 0" class="btn" :disabled="busy || hasActiveFetch" @click="run(selected, 'resume')">重试未展开的转发</button>
                <button v-if="historyReady(selected.status)" class="btn btn-primary" :disabled="busy || pending || selected.messages === 0" @click="openAnalysis">开始分析</button>
              </template>
            </div>
          </template>
        </footer>
      </section>
    </div>
    <section v-if="(archivesLoaded && (archives.length || tasks.length || externalArchives.length)) || storageNotice || storageError" class="archive-cleanup" aria-label="本机消息归档">
      <header class="archive-heading">
        <div><h2>本机消息归档</h2><p class="muted">只有不再被聊天记录或报告引用的归档可以清理。</p></div>
        <button class="btn btn-sm" :disabled="busy" @click="refreshArchives">刷新</button>
      </header>
      <p v-if="storageNotice" class="desk-note" role="status">{{ storageNotice }}</p>
      <p v-if="storageError" class="desk-alert" role="alert">{{ storageError }}</p>
      <div v-if="archives.length" class="archive-list">
        <div v-for="archive in archives" :key="archive.corpusId" class="archive-row">
          <div><strong>{{ archive.name || `群 ${archive.group}` }}</strong>
            <small class="muted num">{{ archive.messages.toLocaleString('zh-CN') }} 条消息 · 可回收 {{ bytes(archive.bytes) }}</small></div>
          <DeleteListAction :item="`${archive.name || `群 ${archive.group}`} · ${archive.messages.toLocaleString('zh-CN')} 条消息 · ${bytes(archive.bytes)}`"
            label="清理消息归档" :description="`此归档已没有聊天记录或报告引用。删除后将永久移除约 ${bytes(archive.bytes)} 本机文件。`"
            :remove="() => removeArchive(archive)" :disabled="busy" />
        </div>
      </div>
      <p v-else-if="!storageError" class="muted tiny">当前没有可清理的孤立归档。</p>
    </section>
  </section>
</template>

<style scoped>
.source-tabs { display: flex; gap: 8px; flex-wrap: wrap; }
.source-tab { display: inline-flex; align-items: center; gap: 6px; padding: 6px 12px; border: 1px solid var(--border); border-radius: 999px; background: var(--panel); color: var(--muted); font-size: var(--text-sm); font-weight: 550; }
.source-tab:hover { border-color: var(--accent); color: var(--fg); }
.source-tab[aria-pressed='true'] { border-color: var(--accent); background: var(--accent-soft); color: var(--accent); }
.source-tab[data-provider='wechat'][aria-pressed='true'] { border-color: var(--wechat-color); background: color-mix(in srgb, var(--wechat-color) 11%, var(--panel)); color: var(--wechat-color); }
.history-layout { display: grid; grid-template-columns: minmax(250px, 1fr) minmax(0, 2.5fr); gap: 18px; align-items: start; }
.history-list { display: grid; gap: 7px; max-height: 68vh; overflow: auto; padding: 3px; }
.history-list-row { --row-tint: var(--accent); display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; padding-right: 5px; border: 1px solid var(--border); border-inline-start: 4px solid var(--row-tint); border-radius: var(--radius-sm); background: var(--panel); }
.history-list-row[data-provider='wechat'] { --row-tint: var(--wechat-color); }
.history-list-row:hover { background: var(--panel-2); }
.history-list-row.selected { border-color: var(--row-tint); background: color-mix(in srgb, var(--row-tint) 8%, var(--panel)); }
.history-entry { display: flex; gap: 10px; align-items: center; min-width: 0; padding: 9px 8px 9px 11px; text-align: left; border: 0; border-radius: var(--radius-sm); background: transparent; --group-avatar-size: 38px; }
.entry-title-row { display: flex; align-items: center; gap: 6px; min-width: 0; }
.entry-title-row strong { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.history-identity { --group-avatar-size: 50px; display: flex; align-items: center; gap: 12px; min-width: 0; }
.history-identity p { margin-top: 3px; }
.desk-heading .desk-actions { flex-wrap: wrap; }
.history-entry > span { min-width: 0; }
.history-entry strong, .history-entry small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.history-content { display: grid; gap: 16px; padding: 22px; }
.history-head { display: flex; justify-content: space-between; align-items: start; gap: 10px; }
.history-head h2 { overflow-wrap: anywhere; }
.history-head .pill { flex: none; }
.capture-card { display: grid; gap: 12px; padding: 15px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--panel-2); }
.capture-heading { display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: 5px 12px; }
.capture-heading h3 { font-size: var(--text-body); }
.capture-metrics { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.capture-metrics > div { background: var(--panel); }
.capture-card progress { width: 100%; height: 8px; accent-color: var(--accent); }
.analysis-list { display: grid; gap: 9px; padding-top: 12px; border-top: 1px solid var(--border); }
.history-analysis { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 10px; padding: 8px 10px; background: var(--panel-2); border: 1px solid var(--border); border-radius: var(--radius-sm); }
.history-analysis > div > small { display: block; }
.history-analysis-actions { flex: none; gap: 4px; justify-content: flex-end; }
.archive-cleanup { display: grid; gap: 12px; padding-top: 16px; border-top: 1px solid var(--border); }
.archive-heading { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.archive-heading p { margin-top: 3px; font-size: var(--text-sm); }
.archive-list { display: grid; }
.archive-row { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 10px 12px; border-top: 1px solid var(--border); }
.archive-row > div { min-width: 0; }
.archive-row small { display: block; }
.analysis-config { display: grid; gap: 10px; }
.analysis-dates { padding: 9px 11px; border: 1px solid var(--border); border-radius: var(--radius-sm); }
.analysis-dates .history-range { margin-top: 10px; }
.analysis-members > summary { display: flex; align-items: center; gap: 8px; }
.analysis-members-body { margin-top: 10px; }
.history-range { display: grid; gap: 12px; grid-template-columns: 1fr 1fr; }
.history-actions { flex-wrap: wrap; }
.history-actions > .desk-actions { margin-left: auto; }
@media (max-width: 720px) {
  .history-layout { grid-template-columns: minmax(0, 1fr); }
  .history-list { max-height: 200px; }
}
@media (max-width: 430px) {
  .capture-metrics { grid-template-columns: minmax(0, 1fr); }
}
</style>
