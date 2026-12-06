<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { deleteAnalysis, fetchActiveAnalyses, fetchAnalyses, fetchReportCompatibility, recoverReport } from '../api/analysis'
import { qqGroupAvatar } from '../api/napcat'
import type { ActiveAnalysis } from '../api/analysis'
import AnalysisProgressCard from '../components/AnalysisProgressCard.vue'
import DeleteListAction from '../components/DeleteListAction.vue'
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
const jobs = ref<ActiveAnalysis[]>(pendingAnalyses())
let taskPoll: number | undefined
let closed = false
let checkingJobs = false
const selectedId = computed(() => typeof route.query.analysis === 'string' ? route.query.analysis : '')
const filtered = computed(() => {
  const needle = query.value.trim().toLowerCase()
  return reports.value.filter(row => [row.group.name, row.group.id, row.analysisId].some(value => String(value ?? '').toLowerCase().includes(needle)))
})

const failedAvatars = ref(new Set<string>())

function groupAvatar(row: AnalysisSummary) {
  const id = row.group.id
  const hide = row.privacy?.hide ?? (row.privacy?.mode === 'public' ? ['avatar', 'group_id'] : [])
  return /^[0-9]{5,12}$/.test(id) && !hide.includes('avatar') && !hide.includes('group_id') && !failedAvatars.value.has(id)
    ? qqGroupAvatar(id) : undefined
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
  mergeJob({ analysisId: id, source: source === 'reanalyze' || source === 'wechat' ? source : 'history',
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

async function load() {
  loading.value = true
  error.value = ''
  try { reports.value = (await fetchAnalyses(100)).analyses }
  catch (err) { error.value = err instanceof Error ? err.message : String(err) }
  finally { loading.value = false }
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
</script>

<template>
  <section class="desk-page reports-page">
    <header class="desk-heading reports-heading">
      <div class="desk-title"><span class="desk-glyph"><WorkspaceIcon name="reports" :size="22" /></span><h1>报告列表</h1></div>
      <RouterLink class="btn btn-primary" :to="{ name: 'history' }">
        <WorkspaceIcon name="new" :size="18" /> 从聊天记录中新建报告
      </RouterLink>
    </header>

    <section v-if="jobs.length" class="analysis-jobs" aria-labelledby="analysis-jobs-title">
      <h2 id="analysis-jobs-title">分析任务</h2>
      <AnalysisProgressCard v-for="job in jobs" :key="job.analysisId" :job="job"
        @finished="jobFinished" @dismiss="dismissJob(job.analysisId)" @return-source="forgetAnalysis(job.analysisId)" />
    </section>

    <section class="report-library" aria-label="本机报告" :aria-busy="loading">
      <div class="reports-controls">
        <span class="report-count num" aria-live="polite">
          <template v-if="!loading && !error"><strong>{{ filtered.length }}</strong><template v-if="query.trim()"> / {{ reports.length }}</template> 份报告</template>
        </span>
        <div class="library-tools">
          <div class="report-search">
            <WorkspaceIcon name="search" :size="17" />
            <input v-model="query" class="input" type="search" placeholder="搜索群名、群号或报告编号" aria-label="搜索报告" />
          </div>
          <button class="btn" :disabled="loading || !!deleting" @click="load">刷新</button>
        </div>
      </div>

      <p v-if="error" class="desk-alert" role="alert">{{ error }}</p>
      <p v-if="deleteNotice" class="desk-note" role="status">{{ deleteNotice }}</p>
      <p v-if="loading" class="library-state muted" role="status">正在读取报告…</p>
      <div v-else-if="!error && !filtered.length" class="library-state" role="status">
        <span class="empty-symbol"><WorkspaceIcon :name="query.trim() ? 'search' : 'reports'" :size="25" /></span>
        <h2>{{ query.trim() ? '没有匹配的报告' : '还没有报告' }}</h2>
        <button v-if="query.trim()" class="btn" @click="query = ''">清除搜索</button>
      </div>
      <table v-else-if="filtered.length" class="desk-table report-table" aria-label="本机报告">
        <thead><tr><th scope="col">报告</th><th scope="col">统计时段</th><th scope="col">已分析消息</th><th scope="col">创建时间</th><th scope="col">操作</th></tr></thead>
        <tbody>
          <tr v-for="row in filtered" :key="row.analysisId">
            <td><div class="report-identity">
              <span class="report-avatar" aria-hidden="true">
                {{ row.group.name?.trim().match(/^./u)?.[0] || '群' }}
                <img v-if="groupAvatar(row)" :src="groupAvatar(row)" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" @error="failedAvatars.add(row.group.id)" />
              </span>
              <div class="report-name">
                <strong>{{ row.group.name || '群聊报告' }}</strong>
                <small class="muted num">
                  <span v-if="row.group.id">群 {{ row.group.id }}</span>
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
.analysis-jobs { display: grid; gap: 12px; }
.report-library { display: grid; min-width: 0; overflow: hidden; border: 1px solid var(--border); border-radius: var(--radius); background: var(--panel); }
.reports-controls, .library-tools { display: flex; align-items: center; gap: 10px; }
.reports-controls { justify-content: space-between; padding: 14px 16px; border-bottom: 1px solid var(--border); }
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
.report-table tbody tr:last-child td { border-bottom: 0; }
.report-library > .desk-alert { margin: 12px 16px; }
.report-identity { display: flex; align-items: center; gap: 11px; }
.report-avatar { position: relative; flex: none; display: grid; place-items: center; width: 40px; height: 40px; overflow: hidden; border-radius: 10px; background: var(--accent-soft); color: var(--accent); font-weight: 650; }
.report-avatar img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
.report-name { min-width: 0; overflow-wrap: anywhere; }
.report-name small { display: flex; flex-wrap: wrap; gap: 2px 9px; margin-top: 3px; }
.report-table td:nth-child(2), .report-table td:nth-child(4) { white-space: nowrap; }
.report-table td:last-child { width: 128px; }
.report-table td:last-child .desk-actions { gap: 4px; flex-wrap: nowrap; }
@media (max-width: 560px) { .reports-controls, .library-tools { flex-wrap: wrap; } .report-search { max-width: 100%; } }
</style>
