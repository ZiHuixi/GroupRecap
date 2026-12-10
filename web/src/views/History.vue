<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { deleteHistoryTask, deleteUnreferencedArchive, fetchHistory, fetchUnreferencedArchives, historyBusy, historyDate, historyReady, historyTaskPath, napcatAction, qqGroupAvatar, type HistoryTask, type UnreferencedArchive } from '../api/napcat'
import { fetchAllArchives, fetchProviders, type ArchiveEntry, type ProviderMeta } from '../api/providers'
import { deleteAnalysis } from '../api/analysis'
import AnalysisPrivacy from '../components/AnalysisPrivacy.vue'
import DeleteListAction from '../components/DeleteListAction.vue'
import WorkspaceIcon from '../components/WorkspaceIcon.vue'
import { bytes, duration } from '../lib/format'
import { analysisDateRange, analysisProgressLocation, forgetAnalysis, progressRoute } from '../lib/report-workflow'
import type { HistoryAnalysis } from '../api/napcat'
import type { Privacy } from '../types/analysis'

const route = useRoute(), router = useRouter()
const tasks = ref<HistoryTask[]>([])
const archives = ref<UnreferencedArchive[]>([])
const providerList = ref<ProviderMeta[]>([])
const externalArchives = ref<ArchiveEntry[]>([])
const activeId = ref(String(route.query.task || ''))
const selected = computed(() => tasks.value.find(task => task.id === activeId.value) ?? tasks.value[0])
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

watch(() => route.query.task, task => { activeId.value = String(task || '') })
watch(() => selected.value?.id, () => { panel.value = ''; actionError.value = '' })

function select(task: HistoryTask) {
  activeId.value = task.id
  void router.replace({ name: 'history', query: { task: task.id } })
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
    if (wasSelected) {
      const next = tasks.value[0]
      if (next) select(next)
      else {
        activeId.value = ''
        await router.replace({ name: 'history' })
      }
    }
    await refresh()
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

function openAnalysis() {
  panel.value = 'analysis'
  analysisStart.value = earliest.value
  analysisEnd.value = latest.value
  privacy.value = { mode: 'share', hide: [] }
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

onMounted(() => {
  void refreshArchives()
  void poll()
  void fetchProviders().then(meta => { providerList.value = meta.providers }).catch(() => {})
  void fetchAllArchives().then(res => {
    externalArchives.value = res.archives.filter(item => item.provider !== 'napcat')
  }).catch(() => {})
})
onBeforeUnmount(() => { closed = true; clearTimeout(timer) })
</script>

<template>
  <section class="desk-page">
    <header class="desk-heading">
      <div class="desk-title"><span class="desk-glyph"><WorkspaceIcon name="history" :size="22" /></span><h1>聊天记录</h1></div>
      <div class="desk-actions">
        <template v-if="providerList.length">
          <RouterLink v-for="p in providerList" :key="p.id" class="btn" :class="{ 'btn-primary': p.id === 'napcat' }" :to="p.acquireRoute">
            <WorkspaceIcon name="new" :size="17" /> {{ p.acquireLabel }}
          </RouterLink>
        </template>
        <template v-else>
          <RouterLink class="btn" :to="{ name: 'wechat' }"><WorkspaceIcon name="new" :size="17" /> 从微信获取</RouterLink>
          <RouterLink class="btn btn-primary" :to="{ name: 'new' }"><WorkspaceIcon name="new" :size="17" /> 从 QQ 获取</RouterLink>
        </template>
      </div>
    </header>
    <div v-if="loadError" class="desk-alert row" role="alert">{{ loadError }} <button class="btn btn-sm" @click="refresh">重试</button></div>
    <p v-if="!loaded && !loadError" class="desk-state" role="status">正在读取聊天记录…</p>
    <div v-else-if="loaded && !selected && !externalArchives.length" class="empty" role="status">
      <span class="desk-glyph"><WorkspaceIcon name="history" /></span><strong>还没有聊天记录</strong>
    </div>
    <section v-if="externalArchives.length" class="card" aria-label="其他来源归档" style="margin-bottom: 16px; padding: 16px;">
      <header class="row" style="justify-content: space-between; margin-bottom: 10px;">
        <h2 style="margin: 0; font-size: var(--text-body);">其他信息源归档</h2>
        <span class="muted tiny">{{ externalArchives.length }} 份</span>
      </header>
      <div class="history-list" style="max-height: none;">
        <div v-for="entry in externalArchives" :key="entry.provider + ':' + entry.dataset.datasetId" class="history-list-row">
          <RouterLink class="history-entry" :to="providerList.find(p => p.id === entry.provider)?.acquireRoute || '/' + entry.provider">
            <span class="pill">{{ entry.providerName }}</span>
            <span><strong>{{ entry.groupName || entry.dataset.corpusId.slice(0, 8) }}</strong>
              <small class="muted num">{{ historyDate(entry.dataset.startMs / 1000) }} — {{ historyDate(entry.dataset.endMs / 1000) }} · {{ entry.archived }} 条</small></span>
          </RouterLink>
        </div>
      </div>
    </section>

    <div v-if="selected" class="history-layout">
      <div class="history-list" role="group" aria-label="已获取的聊天记录">
        <div v-for="task in tasks" :key="task.id" class="history-list-row" :class="{ selected: task.id === selected.id }">
          <button class="history-entry" :aria-pressed="task.id === selected.id" :disabled="busy" @click="select(task)">
            <span class="history-avatar" aria-hidden="true">{{ (task.spec.name || task.spec.group).slice(0, 1) }}<img :src="qqGroupAvatar(task.spec.group)" :key="task.spec.group" alt="" loading="lazy" referrerpolicy="no-referrer" @error="($event.target as HTMLImageElement).hidden = true" /></span>
            <span><strong>{{ task.spec.name || task.spec.group }}</strong><small class="muted num">{{ historyDate(task.spec.start) }} — {{ historyDate(task.spec.end) }}</small></span>
          </button>
          <DeleteListAction :item="`${task.spec.name || task.spec.group} · ${historyDate(task.spec.start)} 至 ${historyDate(task.spec.end)}`"
            label="删除聊天记录" description="将删除这条记录和续传断点。最后一条引用删除后，消息归档也会清理。"
            :remove="() => removeTask(task)" :disabled="busy || hasActiveFetch" disabled-reason="请先暂停聊天获取" />
        </div>
      </div>
      <section class="card history-detail">
        <div class="history-content">
          <header class="history-head">
            <div class="history-identity">
              <span class="history-avatar" aria-hidden="true">{{ (selected.spec.name || selected.spec.group).slice(0, 1) }}<img :src="qqGroupAvatar(selected.spec.group)" :key="selected.spec.group" alt="" referrerpolicy="no-referrer" @error="($event.target as HTMLImageElement).hidden = true" /></span>
              <div><h2>{{ selected.spec.name || selected.spec.group }}</h2><p class="muted num">群 {{ selected.spec.group }} · {{ historyDate(selected.spec.start) }} — {{ historyDate(selected.spec.end) }}</p></div>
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
          <form v-if="panel === 'analysis'" id="history-analysis" class="analysis-config" @submit.prevent="run(selected, 'analyze', { privacy, inputSettings: analysisSettings })">
            <h3>分析设置</h3>
            <p class="muted">统计范围 <strong class="num">{{ analysisStart || earliest }} — {{ analysisEnd || latest }}</strong></p>
            <details class="analysis-dates">
              <summary>只分析其中一段日期</summary>
              <div class="history-range">
                <label class="field">统计起始日期<input v-model="analysisStart" class="input" type="date" :min="earliest" :max="latest" :disabled="busy" /></label>
                <label class="field">统计结束日期<input v-model="analysisEnd" class="input" type="date" :min="earliest" :max="latest" :disabled="busy" /></label>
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
    <section v-if="archivesLoaded || storageNotice || storageError" class="archive-cleanup" aria-label="本机消息归档">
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
.history-layout { display: grid; grid-template-columns: minmax(220px, 1fr) minmax(0, 2.6fr); gap: 18px; align-items: start; }
.history-list { display: grid; gap: 7px; max-height: 68vh; overflow: auto; padding: 3px; }
.history-list-row { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; padding-right: 5px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--panel); }
.history-list-row:hover { background: var(--panel-2); }
.history-list-row.selected { border-color: var(--accent); background: var(--accent-soft); }
.history-entry { display: flex; gap: 10px; align-items: center; min-width: 0; padding: 9px 8px 9px 11px; text-align: left; border: 0; border-radius: var(--radius-sm); background: transparent; }
.history-avatar { width: 38px; height: 38px; flex: none; position: relative; display: grid; place-items: center; border-radius: 12px; overflow: hidden; font-weight: 700; background: var(--accent-soft); color: var(--accent); }
.history-avatar img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
.history-identity { display: flex; align-items: center; gap: 12px; min-width: 0; }
.history-identity .history-avatar { width: 50px; height: 50px; }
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
