<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import duo from '../assets/sample-duo.png'
import stickers from '../assets/sample-4.png'
import personal from '../assets/sample-person.png'
import { deleteAnalysis, fetchActiveAnalyses, fetchAllAnalyses, fetchReportCompatibility, recoverReport } from '../api/analysis'
import { qqGroupAvatar } from '../api/napcat'
import type { ActiveAnalysis } from '../api/analysis'
import AnalysisProgressCard from '../components/AnalysisProgressCard.vue'
import ChatSource from '../components/ChatSource.vue'
import DeleteListAction from '../components/DeleteListAction.vue'
import GroupAvatar from '../components/GroupAvatar.vue'
import WorkspaceIcon from '../components/WorkspaceIcon.vue'
import { bytes, dateRange } from '../lib/format'
import { forgetAnalysis, pendingAnalyses } from '../lib/report-workflow'
import type { AnalysisSummary, ReportCompatibility } from '../types/analysis'

const route = useRoute(), router = useRouter()
const reports = ref<AnalysisSummary[]>([])
const loading = ref(true)
const error = ref('')
const deleteNotice = ref('')
const deleting = ref('')
const checking = ref('')
const recovering = ref('')
const compatibility = ref<Record<string, ReportCompatibility>>({})
const query = ref('')
const sourceFilter = ref<'all' | string>('all')
const jobs = ref<ActiveAnalysis[]>(pendingAnalyses())
let taskPoll: number | undefined
let closed = false
let checkingJobs = false
const selectedId = computed(() => typeof route.query.analysis === 'string' ? route.query.analysis : '')

function rowProvider(row: AnalysisSummary): string {
  if (row.provider) return row.provider
  return row.group.id?.endsWith('@chatroom') || row.addressing === 'uid' ? 'wechat' : 'napcat'
}

function rowProviderLabel(row: AnalysisSummary): string {
  if (row.providerName) return row.providerName
  return rowProvider(row) === 'wechat' ? '微信' : 'QQ'
}

const sourceOptions = computed(() => {
  const counts = new Map<string, { id: string; label: string; count: number }>()
  for (const row of reports.value) {
    const id = rowProvider(row)
    const entry = counts.get(id)
    if (entry) entry.count += 1
    else counts.set(id, { id, label: rowProviderLabel(row), count: 1 })
  }
  return [...counts.values()]
})

const filtered = computed(() => {
  const needle = query.value.trim().toLowerCase()
  return reports.value.filter(row => {
    if (sourceFilter.value !== 'all' && rowProvider(row) !== sourceFilter.value) return false
    if (!needle) return true
    return [row.group.name, row.group.id, row.analysisId, rowProviderLabel(row)]
      .some(value => String(value ?? '').toLowerCase().includes(needle))
  })
})

const pageSize = 50
const page = ref(1)
const pageCount = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize)))
const visibleReports = computed(() => filtered.value.slice((page.value - 1) * pageSize, page.value * pageSize))
watch([query, sourceFilter], () => { page.value = 1 })
watch(pageCount, count => { page.value = Math.min(page.value, count) })
watch(sourceOptions, options => {
  if (!options.some(opt => opt.id === sourceFilter.value)) sourceFilter.value = 'all'
})

function groupAvatar(row: AnalysisSummary) {
  const id = row.group.id
  const hide = row.privacy?.hide ?? (row.privacy?.mode === 'public' ? ['avatar', 'group_id'] : [])
  if (hide.includes('avatar')) return undefined
  if (rowProvider(row) !== 'napcat') {
    return row.exists ? `/api/analysis/${encodeURIComponent(row.analysisId)}/group-avatar` : undefined
  }
  return /^[0-9]{5,12}$/.test(id) && !hide.includes('group_id') ? qqGroupAvatar(id) : undefined
}

function reportPeriod(row: AnalysisSummary) {
  const [start, end] = row.group.selectedRange ?? row.group.range ?? []
  return dateRange(start, start === end ? undefined : end)
}

function mergeJob(job: ActiveAnalysis) {
  const existing = jobs.value.findIndex(row => row.analysisId === job.analysisId)
  if (existing === -1) jobs.value.push(job)
  else jobs.value[existing] = { ...jobs.value[existing], ...job }
}

async function loadJobs() {
  if (checkingJobs) return
  checkingJobs = true
  try {
    const { jobs: active } = await fetchActiveAnalyses()
    if (!closed) for (const job of active) mergeJob(job)
  } catch { /* A selected task still has its own status connection. */ }
  finally { checkingJobs = false }
}

watch(selectedId, id => {
  if (!id || jobs.value.some(row => row.analysisId === id)) return
  const source = route.query.source
  mergeJob({ analysisId: id, source: source === 'reanalyze' || source === 'wechat' || source === 'archive' ? source : 'history',
    task: typeof route.query.task === 'string' ? route.query.task : undefined })
}, { immediate: true })

function dismissJob(id: string) {
  forgetAnalysis(id)
  jobs.value = jobs.value.filter(job => job.analysisId !== id)
  if (selectedId.value === id) void router.replace({ name: 'reports' })
}

function jobFinished(id: string) {
  forgetAnalysis(id)
  void load()
}

let loadVersion = 0
async function load() {
  const version = ++loadVersion
  loading.value = true
  error.value = ''
  try {
    const rows = await fetchAllAnalyses()
    if (version === loadVersion) reports.value = rows
  } catch (err) {
    if (version === loadVersion) error.value = err instanceof Error ? err.message : String(err)
  } finally {
    if (version === loadVersion) loading.value = false
  }
}

async function inspect(row: AnalysisSummary) {
  checking.value = row.analysisId
  try {
    const result = await fetchReportCompatibility(row.analysisId)
    if (result.status === 'compatible') await router.push({ name: 'editor', params: { id: row.analysisId } })
    else compatibility.value[row.analysisId] = result
  } catch (err) { deleteNotice.value = (err as Error).message }
  finally { checking.value = '' }
}

async function recover(row: AnalysisSummary) {
  recovering.value = row.analysisId
  try {
    const job = await recoverReport(row.analysisId)
    mergeJob({ ...job, source: 'reanalyze' })
    await router.replace({ name: 'reports', query: { analysis: job.analysisId, source: 'reanalyze' } })
  } catch (err) { deleteNotice.value = (err as Error).message }
  finally { recovering.value = '' }
}

async function remove(row: AnalysisSummary) {
  deleting.value = row.analysisId
  deleteNotice.value = ''
  try {
    const result = await deleteAnalysis(row.analysisId)
    deleteNotice.value = result.archiveRemoved
      ? `分析已删除，消息归档同时释放约 ${bytes(result.reclaimedBytes)}。`
      : '分析及其专属文件已删除。'
    reports.value = reports.value.filter(item => item.analysisId !== row.analysisId)
    if (loading.value) void load()
    dismissJob(row.analysisId)
  } finally { deleting.value = '' }
}

onMounted(() => {
  void load()
  void loadJobs()
  taskPoll = window.setInterval(loadJobs, 5000)
})
onBeforeUnmount(() => {
  closed = true
  if (taskPoll !== undefined) window.clearInterval(taskPoll)
})
const highlights = [
  { image: duo, title: '谁和谁聊得最多？', detail: '大林和小满聊了 53 次' },
  { image: stickers, title: '谁在独占一张表情包？', detail: '第二名发了 25 次，全是同一个人' },
  { image: personal, title: '我是哪种群友？', detail: '看看自己的群聊行为字母卡' },
]
const activeHighlight = ref(highlights[0]!)
const lightbox = ref<HTMLDialogElement>()
</script>

<template>
  <section class="desk-page reports-page">
    <header class="desk-heading reports-heading">
      <div class="desk-title"><span class="desk-glyph"><WorkspaceIcon name="reports" :size="22" /></span><h1>报告列表</h1></div>
      <RouterLink class="btn btn-primary" :to="{ name: 'history' }">
        <WorkspaceIcon name="new" :size="18" /> 从聊天记录中新建报告
      </RouterLink>
    </header>

    <section v-if="!loading && !error" class="sample-strip" aria-label="示例报告">
      <div class="sample-info">
        <span class="sample-label">示例群</span>
        <div>
          <strong>今晚谁带球 🏸</strong>
          <p v-if="!reports.length">从第一场约球到老球馆告别赛，看看球友们的群聊和个人回顾。使用虚构数据，无需登录。</p>
        </div>
      </div>
      <div class="desk-actions">
        <a class="btn btn-sm" href="/api/sample/report" target="_blank" rel="noopener">查看示例报告 <WorkspaceIcon name="arrow" :size="15" /></a>
        <a class="sample-download" href="/api/sample/report?download=true" download="GroupRecap-sample.zip">下载示例 ZIP</a>
      </div>
    </section>

    <section v-if="!loading && !error && !reports.length && !jobs.length" class="sample-gallery" aria-label="示例群精彩片段">
      <button v-for="item in highlights" :key="item.image" class="sample-card" aria-haspopup="dialog"
        @click="activeHighlight = item; lightbox?.showModal()">
        <strong>{{ item.title }}</strong>
        <span>{{ item.detail }}</span>
        <img :src="item.image" alt="" />
      </button>
      <dialog ref="lightbox" class="sample-lightbox" :aria-label="activeHighlight.title">
        <div class="desk-actions">
          <a class="btn btn-primary" href="/api/sample/report" target="_blank" rel="noopener">打开完整示例</a>
          <button class="btn" autofocus @click="lightbox?.close()">关闭</button>
        </div>
        <img :src="activeHighlight.image" :alt="activeHighlight.detail" />
      </dialog>
    </section>

    <section v-if="jobs.length" class="analysis-jobs" aria-labelledby="analysis-jobs-title">
      <h2 id="analysis-jobs-title">分析任务</h2>
      <AnalysisProgressCard v-for="job in jobs" :key="job.analysisId" :job="job"
        @finished="jobFinished" @dismiss="dismissJob(job.analysisId)" @return-source="forgetAnalysis(job.analysisId)" />
    </section>

    <section class="report-library" aria-label="本机报告" :aria-busy="loading">
      <div v-if="reports.length || loading || error" class="reports-controls">
        <div class="source-bar">
          <span class="report-count num" aria-live="polite">
            <template v-if="!loading && !error"><strong>{{ filtered.length }}</strong><template v-if="query.trim() || sourceFilter !== 'all'"> / {{ reports.length }}</template> 份报告</template>
          </span>
          <div v-if="!error && sourceOptions.length > 1" class="source-tabs" role="group" aria-label="按来源筛选报告">
            <button type="button" class="source-tab" :aria-pressed="sourceFilter === 'all'" @click="sourceFilter = 'all'">全部 <span class="num">{{ reports.length }}</span></button>
            <button v-for="opt in sourceOptions" :key="opt.id" type="button" class="source-tab" :data-provider="opt.id"
              :aria-pressed="sourceFilter === opt.id" @click="sourceFilter = opt.id">{{ opt.label }} <span class="num">{{ opt.count }}</span></button>
          </div>
        </div>
        <div class="library-tools">
          <nav v-if="!loading && !error && pageCount > 1" class="desk-actions" aria-label="报告分页">
            <button class="btn btn-sm" :disabled="page === 1" @click="page--">上一页</button>
            <span class="num" aria-live="polite">{{ page }} / {{ pageCount }}</span>
            <button class="btn btn-sm" :disabled="page === pageCount" @click="page++">下一页</button>
          </nav>
          <div class="report-search">
            <WorkspaceIcon name="search" :size="17" />
            <input v-model="query" class="input" type="search" placeholder="搜索群名、群号、来源或报告编号" aria-label="搜索报告" />
          </div>
          <button class="btn" :disabled="loading || !!deleting" @click="load">刷新</button>
        </div>
      </div>

      <p v-if="error" class="desk-alert" role="alert">{{ error }}</p>
      <p v-if="deleteNotice" class="desk-note" role="status">{{ deleteNotice }}</p>
      <p v-if="loading" class="library-state muted" role="status">正在读取报告…</p>
      <div v-else-if="!error && !reports.length" class="empty-library">
        <span>还没有自己的报告</span>
        <button class="btn btn-sm" :disabled="!!deleting" @click="load">刷新</button>
      </div>
      <div v-else-if="!error && !filtered.length" class="library-state" role="status">
        <span class="empty-symbol"><WorkspaceIcon name="search" :size="25" /></span>
        <h2>没有匹配的报告</h2>
        <button v-if="query.trim() || sourceFilter !== 'all'" class="btn" @click="query = ''; sourceFilter = 'all'">显示全部报告</button>
      </div>
      <table v-else-if="!error" class="desk-table report-table" aria-label="本机报告">
        <thead><tr><th scope="col">报告</th><th scope="col">统计时段</th><th scope="col">已分析消息</th><th scope="col">创建时间</th><th scope="col">操作</th></tr></thead>
        <tbody>
          <tr v-for="row in visibleReports" :key="row.analysisId" :data-provider="rowProvider(row)">
            <td><div class="report-identity">
              <GroupAvatar :name="row.group.name || ''" :src="groupAvatar(row)" :provider="rowProvider(row)" />
              <div class="report-name">
                <div class="report-title-line">
                  <strong>{{ row.group.name || '群聊报告' }}</strong>
                  <ChatSource :provider="rowProvider(row)" :label="rowProviderLabel(row)" />
                </div>
                <small class="muted num">
                  <span v-if="row.group.id && rowProvider(row) === 'napcat'">群 {{ row.group.id }}</span>
                  <span :title="row.analysisId">编号 {{ row.analysisId.slice(-6) }}</span>
                  <span v-if="row.versions?.appVersion">创建于 v{{ row.versions.appVersion }}</span>
                  <span v-if="row.versions?.plan">模板 v{{ row.versions.plan.templateVersion }}</span>
                  <span v-if="row.exists && row.bytes != null">分析文件 {{ bytes(row.bytes) }}</span>
                </small>
                <small v-if="compatibility[row.analysisId]" role="status">{{ compatibility[row.analysisId]?.message }}</small>
                <small v-else-if="row.compatibility === 'newer'">需升级后打开</small>
                <small v-else-if="row.compatibility === 'reanalyze'">分析格式需要检查</small>
              </div>
            </div></td>
            <td class="num">{{ reportPeriod(row) }}</td>
            <td class="num">{{ row.group.analyzedMessages?.toLocaleString('zh-CN') ?? '—' }}</td>
            <td class="num muted"><time :datetime="row.createdAt">{{ row.createdAt.replace('T', ' ').slice(0, 19) }}</time></td>
            <td><div class="desk-actions">
              <button v-if="compatibility[row.analysisId]?.canRecover" class="btn btn-sm" :disabled="!!recovering" @click="recover(row)">重算副本</button>
              <RouterLink v-else-if="row.compatibility === 'newer' || compatibility[row.analysisId]?.status === 'newer'" class="btn btn-sm" :to="{ name: 'settings', query: { section: 'about' } }">查看更新</RouterLink>
              <RouterLink v-else-if="compatibility[row.analysisId]" class="btn btn-sm" :to="{ name: 'exports' }">已有导出</RouterLink>
              <button v-else-if="row.exists" class="btn btn-sm" :disabled="!!checking" @click="inspect(row)">{{ checking === row.analysisId ? '检查中…' : '打开' }}</button>
              <span v-else class="muted">文件已移除</span>
              <DeleteListAction :item="`${row.group.name || '群聊报告'} · ${row.createdAt.replace('T', ' ').slice(0, 19)}`"
                label="删除分析" description="将删除这份分析和专属文件。其他任务使用的消息归档会保留。"
                :remove="() => remove(row)" :disabled="!!deleting" />
            </div></td>
          </tr>
        </tbody>
      </table>
    </section>
  </section>
</template>

<style scoped>
.reports-heading { align-items: center; border: 0; padding-bottom: 0; }
.sample-strip, .sample-info { display: flex; align-items: center; gap: 12px; }
.sample-strip { justify-content: space-between; flex-wrap: wrap; padding: 12px 16px; background: var(--accent-soft); border-radius: var(--radius); }
.sample-info { flex: 1 1 260px; }
.sample-label { flex: none; padding: 3px 7px; border: 1px solid currentColor; border-radius: var(--radius-sm); font-size: var(--text-xs); color: var(--accent); }
.sample-info p { margin: 4px 0 0; color: var(--muted); font-size: var(--text-sm); }
.sample-download { padding: 6px; color: var(--accent); font-size: var(--text-sm); text-underline-offset: 3px; }
.sample-gallery { display: grid; grid-template-columns: repeat(3,minmax(0,1fr)); gap: 16px; }
.sample-card { display: grid; justify-items: center; gap: 6px; min-width: 0; padding: 20px 12px 0; border: 1px solid var(--border); border-radius: var(--radius); background: var(--panel-2); color: var(--fg); overflow: hidden; cursor: zoom-in; }
.sample-card:hover { border-color: var(--accent); }
.sample-card strong { font-size: clamp(16px,1.5vw,22px); }
.sample-card span, .empty-library { color: var(--muted); font-size: var(--text-sm); }
.sample-card img { display: block; width: min(100%, 242px); height: clamp(210px, 39vh, 382px); object-fit: cover; object-position: top; margin-top: 10px; box-shadow: var(--shadow); border-radius: 12px 12px 0 0; }
.sample-lightbox { max-width: 94vw; max-height: 96vh; margin: auto; padding: 12px; border: 1px solid var(--border); border-radius: var(--radius); background: var(--panel); }
.sample-lightbox::backdrop { background: var(--veil); }
.sample-lightbox .desk-actions, .empty-library { display: flex; align-items: center; justify-content: space-between; }
.sample-lightbox img { display: block; margin: 10px auto 0; max-height: 81vh; max-width: 100%; }
.empty-library { padding: 10px 16px; }
@media (max-width: 720px) { .sample-gallery { grid-template-columns: 1fr; } }
.analysis-jobs { display: grid; gap: 12px; }
.report-library { display: grid; min-width: 0; overflow: hidden; border: 1px solid var(--border); border-radius: var(--radius); background: var(--panel); }
.reports-controls, .library-tools, .source-bar { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.reports-controls { justify-content: space-between; padding: 14px 16px; border-bottom: 1px solid var(--border); }
.source-tabs { display: inline-flex; gap: 6px; flex-wrap: wrap; }
.source-tab { display: inline-flex; align-items: center; gap: 5px; padding: 5px 10px; border: 1px solid var(--border); border-radius: 999px; background: var(--panel-2); color: var(--muted); font-size: var(--text-sm); font-weight: 550; }
.source-tab:hover { border-color: var(--accent); color: var(--fg); }
.source-tab[aria-pressed='true'] { border-color: var(--accent); background: var(--accent-soft); color: var(--accent); }
.source-tab[data-provider='wechat'][aria-pressed='true'] { border-color: var(--wechat-color); background: color-mix(in srgb, var(--wechat-color) 11%, var(--panel)); color: var(--wechat-color); }
.report-count { font-size: var(--text-sm); color: var(--muted); }
.report-count strong { font-size: var(--text-label); color: var(--fg); margin-right: 2px; }
.report-search { position: relative; width: 270px; }
.report-search svg { position: absolute; left: 11px; top: 50%; translate: 0 -50%; color: var(--muted); pointer-events: none; }
.report-search .input { padding-left: 35px; }
.library-state {
  display: grid; justify-items: center; gap: 10px; padding: 54px 20px;
  text-align: center;
}
.empty-symbol { display: grid; place-items: center; width: 48px; height: 48px; background: var(--accent-soft); color: var(--accent); border-radius: var(--radius); }
.report-table td { padding-block: 13px; }
.report-table tbody tr { --row-tint: var(--accent); }
.report-table tbody tr[data-provider='wechat'] { --row-tint: var(--wechat-color); }
.report-table tbody td:first-child { border-inline-start: 4px solid var(--row-tint); }
.report-table tbody tr:last-child td { border-bottom: 0; }
.report-library > .desk-alert { margin: 12px 16px; }
.report-identity { display: flex; align-items: center; gap: 12px; }
.report-title-line { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.report-name { min-width: 0; overflow-wrap: anywhere; }
.report-name small { display: flex; flex-wrap: wrap; gap: 2px 9px; margin-top: 3px; }
.report-table td:nth-child(2), .report-table td:nth-child(4) { white-space: nowrap; }
.report-table td:last-child { width: 128px; }
.report-table td:last-child .desk-actions { gap: 4px; flex-wrap: nowrap; }
@media (max-width: 560px) { .reports-controls, .library-tools { flex-wrap: wrap; } .report-search { max-width: 100%; } }
</style>
