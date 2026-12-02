<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { fetchAnalysisExports, fetchExportPrivacy, queueAnalysisExport, saveExportPrivacy } from '../../api/export'
import { fetchExportLimits, type ExportLimits } from '../../api/settings'
import { useExportJobs } from '../../lib/export-jobs'
import ExportHistoryTable from '../ExportHistoryTable.vue'
import ExportJobProgress from '../ExportJobProgress.vue'
import PrivacySettings from '../PrivacySettings.vue'
import WorkspaceIcon from '../WorkspaceIcon.vue'
import type { Plan } from '../../types'
import type { AnalysisExport, Privacy } from '../../types/analysis'

const { id, plan, template } = defineProps<{ id: string; plan: Plan; template: string }>()
const emit = defineEmits<{ close: [] }>()
const dialog = ref<HTMLDialogElement>()
const privacy = ref<Privacy | null>(null)
const savedPrivacy = ref('')
const showHistory = ref(false)
const loading = ref(true)
const error = ref('')
const actionError = ref('')
const status = ref('')
const saving = ref(false)
const exporting = ref(false)
const compressImages = ref(true)
const limits = ref<ExportLimits>()
const historyLoading = ref(true)
const historyError = ref('')
const history = ref<AnalysisExport[]>([])
const { jobs, error: jobsError, completed, follow } = useExportJobs(id)
const submittedId = ref('')
const latestJob = computed(() => jobs.value.find(job => job.id === submittedId.value) ?? jobs.value[0])
const privacyDirty = computed(() => !!privacy.value && JSON.stringify(privacy.value) !== savedPrivacy.value)
const busy = computed(() => saving.value || exporting.value)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const policy = await fetchExportPrivacy(id)
    privacy.value = policy
    savedPrivacy.value = JSON.stringify(policy)
  } catch (err) { error.value = err instanceof Error ? err.message : String(err) }
  finally { loading.value = false }
}

async function loadLimits() {
  try { limits.value = (await fetchExportLimits()).limits }
  catch { limits.value = undefined }
}

async function loadHistory() {
  historyError.value = ''
  try { history.value = (await fetchAnalysisExports(id)).exports }
  catch (err) { historyError.value = err instanceof Error ? err.message : String(err) }
  finally { historyLoading.value = false }
}

async function savePrivacy() {
  if (!privacy.value || busy.value) return
  saving.value = true
  actionError.value = ''
  status.value = ''
  try {
    const value = await saveExportPrivacy(id, privacy.value)
    savedPrivacy.value = JSON.stringify(value)
    if (JSON.stringify(privacy.value) !== savedPrivacy.value) privacy.value = value
    status.value = '已保存隐私设置'
  } catch (err) { actionError.value = err instanceof Error ? err.message : String(err) }
  finally { saving.value = false }
}

async function publish() {
  if (!privacy.value || busy.value) return
  exporting.value = true
  actionError.value = ''
  status.value = ''
  try {
    const job = await queueAnalysisExport(id, { template, plan, privacy: privacy.value, compressImages: compressImages.value })
    submittedId.value = job.id
    follow(job)
  } catch (err) { actionError.value = err instanceof Error ? err.message : String(err) }
  finally { exporting.value = false }
}

watch(completed, () => { void loadHistory() })
watch(() => latestJob.value?.status, state => {
  if (state === 'done' && latestJob.value?.id === submittedId.value) showHistory.value = true
})

function close() {
  if (busy.value) return
  if (privacyDirty.value && !window.confirm('本次隐私调整尚未保存为下次导出的默认值。关闭导出窗口？')) return
  emit('close')
}
onMounted(() => {
  dialog.value?.showModal()
  void load()
  void loadHistory()
  void loadLimits()
})
</script>

<template>
  <dialog ref="dialog" class="publish-dialog" aria-labelledby="publish-title" @cancel.prevent="close()">
    <header class="publish-heading">
      <h2 id="publish-title">导出报告</h2>
      <button class="btn btn-sm" :disabled="busy" @click="close()">关闭</button>
    </header>
    <div class="publish-content">
      <p v-if="loading" class="desk-state" role="status">正在读取导出隐私设置…</p>
      <div v-else-if="error" class="desk-alert row" role="alert">{{ error }} <button class="btn btn-sm" @click="load">重试</button></div>
      <template v-else-if="privacy">
        <section class="resource-controls" aria-label="导出资源控制">
          <strong>导出资源预算</strong>
          <small v-if="limits" class="muted">
            文件数 &lt; {{ limits.fileCountLimit }} · 单文件 &lt; {{ limits.fileLimitMb }} MiB<br />
            解压后 &lt; {{ limits.totalLimitMb }} MiB · ZIP &lt; {{ limits.zipLimitMb }} MiB
          </small>
          <small class="muted">文件数超限时自动无损合并资源。</small>
          <label><input v-model="compressImages" type="checkbox" :disabled="busy" /> 体积超限时允许压缩图片</label>
        </section>
        <details class="export-privacy">
          <summary>导出时额外隐藏字段</summary>
          <div class="privacy-options">
            <PrivacySettings v-model="privacy" :disabled="busy" />
            <button class="btn" :disabled="busy || !privacyDirty" @click="savePrivacy">保存为下次发布的默认值</button>
          </div>
        </details>
        <div class="export-action">
          <button class="btn btn-primary" :disabled="busy" @click="publish"><WorkspaceIcon name="publish" :size="18" />{{ exporting ? '正在提交…' : '导出站点 ZIP' }}</button>
          <small class="muted">解压后打开 index.html</small>
        </div>
        <div v-if="latestJob || jobsError" class="card publish-job">
          <ExportJobProgress v-if="latestJob" :job="latestJob" />
          <small v-if="jobsError" class="muted">{{ jobsError }}</small>
        </div>
        <RouterLink :to="{ name: 'exports' }">查看导出中心</RouterLink>
      </template>
      <p v-if="actionError" class="desk-alert" role="alert">{{ actionError }}</p>
      <p v-if="status" class="desk-state" role="status">{{ status }}</p>
      <details class="export-history" :open="showHistory" @toggle="showHistory = ($event.currentTarget as HTMLDetailsElement).open">
        <summary>导出记录 <span v-if="history.length" class="muted">{{ history.length }}</span></summary>
        <div class="history-heading"><button class="btn btn-sm" :disabled="historyLoading" @click="loadHistory">刷新</button></div>
        <p v-if="historyError" class="desk-alert" role="alert">{{ historyError }}</p>
        <p v-if="historyLoading" class="desk-state" role="status">正在读取导出记录…</p>
        <p v-else-if="!history.length && !historyError" class="desk-state">这份报告还没有导出文件。</p>
        <ExportHistoryTable v-else-if="history.length" :items="history" />
      </details>
    </div>
  </dialog>
</template>

<style scoped>
.publish-dialog { box-sizing: border-box; width: min(560px, calc(100vw - 36px)); max-height: 92vh; margin: auto; padding: 0; border: 1px solid var(--border); border-radius: var(--radius); background: var(--panel); color: var(--fg); box-shadow: var(--shadow); }
.publish-dialog::backdrop { background: var(--veil); }
.publish-heading { position: sticky; top: 0; z-index: 1; display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 13px 20px; border-bottom: 1px solid var(--border); background: var(--panel); }
.publish-content { display: grid; gap: 14px; padding: 16px 20px 24px; }
.export-privacy summary { padding-block: 6px; font-weight: 600; cursor: pointer; }
.privacy-options { display: grid; justify-items: start; gap: 12px; padding-top: 8px; }
.history-heading { display: flex; justify-content: flex-end; margin: 8px 0; }
.resource-controls { display: grid; gap: 5px; padding: 12px 14px; background: var(--panel-2); border-radius: var(--radius-sm); }
.resource-controls label { display: flex; align-items: center; gap: 8px; margin-top: 3px; font-size: var(--text-sm); }
.export-action { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; }
.publish-job { display: grid; gap: 8px; padding: 12px 14px; }
.export-history { border-top: 1px solid var(--border); padding-top: 10px; }
.export-history summary { font-weight: 650; }
.export-history summary span { margin-left: 5px; font-size: var(--text-sm); }
</style>
