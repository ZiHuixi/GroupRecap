<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { cancelExportJob, fetchExportHistory, type ExportJob } from '../api/export'
import ExportHistoryTable from '../components/ExportHistoryTable.vue'
import ExportJobProgress from '../components/ExportJobProgress.vue'
import WorkspaceIcon from '../components/WorkspaceIcon.vue'
import { exportActive, useExportJobs } from '../lib/export-jobs'
import { dateTime } from '../lib/format'
import type { AnalysisExport } from '../types/analysis'

const { jobs, loaded, error, completed, refresh } = useExportJobs()
const tasks = computed(() => jobs.value.filter(job => job.status !== 'done'))
const activeCount = computed(() => jobs.value.filter(exportActive).length)
const history = ref<AnalysisExport[]>([])
const loadingHistory = ref(true)
const historyError = ref('')
const actionError = ref('')
const cancelling = ref('')
let historyRequest = 0

async function loadHistory() {
  const request = ++historyRequest
  try {
    const result = await fetchExportHistory()
    if (request !== historyRequest) return
    history.value = result.exports
    historyError.value = ''
  } catch (failure) {
    if (request === historyRequest) historyError.value = (failure as Error).message
  } finally {
    if (request === historyRequest) loadingHistory.value = false
  }
}

async function cancel(job: ExportJob) {
  actionError.value = ''
  cancelling.value = job.id
  try { await cancelExportJob(job.id) }
  catch (failure) { actionError.value = (failure as Error).message }
  finally { await refresh(); cancelling.value = '' }
}

onMounted(loadHistory)
watch(completed, loadHistory)
</script>

<template>
  <div class="desk-page exports-page">
    <header class="desk-heading">
      <div class="desk-title"><span class="desk-glyph"><WorkspaceIcon name="publish" :size="22" /></span><h1>导出中心</h1></div>
      <RouterLink class="btn" :to="{ name: 'settings', query: { section: 'exports' } }"><WorkspaceIcon name="settings" :size="16" />导出设置</RouterLink>
    </header>
    <section class="desk-section" aria-labelledby="queue-heading">
      <div class="section-heading"><h2 id="queue-heading">导出任务</h2><span v-if="activeCount" class="muted">{{ activeCount }} 项待完成</span></div>
      <p v-if="error" class="desk-alert" role="alert">{{ error }}</p>
      <p v-if="actionError" class="desk-alert" role="alert">{{ actionError }}</p>
      <p v-if="!loaded && !error" class="desk-state" role="status">正在读取导出任务…</p>
      <p v-else-if="loaded && !tasks.length" class="desk-state">当前没有导出任务。可在报告编辑器中发起导出。</p>
      <ul v-else-if="tasks.length" class="task-list">
        <li v-for="job in tasks" :key="job.id" class="card export-task">
          <div class="task-header">
            <div class="task-title">
              <RouterLink :to="{ name: 'editor', params: { id: job.analysisId } }">{{ job.name }}</RouterLink>
              <small class="muted num">{{ dateTime(job.createdAt) }}</small>
            </div>
            <button v-if="job.canCancel" class="btn btn-sm cancel" :disabled="!!cancelling" @click="cancel(job)">
              {{ cancelling === job.id ? '正在取消…' : '取消导出' }}
            </button>
          </div>
          <ExportJobProgress :job="job" />
        </li>
      </ul>
    </section>
    <section class="desk-section" aria-labelledby="history-heading">
      <div class="section-heading"><h2 id="history-heading">导出记录</h2><button class="btn btn-sm" :disabled="loadingHistory" @click="loadHistory">刷新</button></div>
      <p v-if="historyError" class="desk-alert" role="alert">{{ historyError }}</p>
      <p v-if="loadingHistory" class="desk-state" role="status">正在读取导出记录…</p>
      <ExportHistoryTable v-else-if="history.length" :items="history" show-report />
      <p v-else-if="!historyError" class="desk-state">还没有导出文件。</p>
    </section>
  </div>
</template>

<style scoped>
.exports-page { display: grid; gap: var(--page-spacing); }
.section-heading { display: flex; align-items: center; gap: 10px; }
.section-heading h2 { margin: 0; }
.section-heading button { margin-inline-start: auto; }
.task-list { display: grid; gap: 12px; margin: 0; padding: 0; list-style: none; }
.export-task { display: grid; min-width: 0; gap: 12px; padding: 16px 20px; }
.task-header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px 16px; }
.task-title { flex: 1 1 160px; min-width: 0; overflow-wrap: anywhere; }
.task-title a { color: var(--fg); font-weight: 650; }
.task-title a:hover { color: var(--accent); }
.task-title small { display: block; }
.cancel { flex: 0 0 auto; }
@media (max-width: 640px) { .export-task { padding: 12px 14px; } }
</style>
