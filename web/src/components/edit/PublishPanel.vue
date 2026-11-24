<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { exportAnalysisReport, fetchAnalysisExports, fetchExportPrivacy, revealExport, saveExportPrivacy } from '../../api/export'
import PrivacySettings from '../PrivacySettings.vue'
import ReportDocument from '../ReportDocument.vue'
import WorkspaceIcon from '../WorkspaceIcon.vue'
import type { ReportPreviewUsage } from '../../api/templates'
import { bytes } from '../../lib/format'
import type { Plan } from '../../types'
import type { AnalysisExport, Privacy } from '../../types/analysis'

const { id, plan, template } = defineProps<{ id: string; plan: Plan; template: string }>()
const emit = defineEmits<{ close: [work?: 'copy' | 'media'] }>()
const dialog = ref<HTMLDialogElement>()
const privacy = ref<Privacy | null>(null)
const savedPrivacy = ref('')
const previewed = ref<Privacy | null>(null)
const usage = ref<ReportPreviewUsage | null>(null)
const missingCopy = computed(() => usage.value?.copy === false)
const missingMedia = computed(() => usage.value?.media === 0)
const showHistory = ref(false)
function previewReady(ready: boolean, previewUsage: ReportPreviewUsage | null) {
  previewed.value = ready ? privacy.value : null
  usage.value = previewUsage
}
const loading = ref(true)
const error = ref('')
const actionError = ref('')
const status = ref('')
const saving = ref(false)
const exporting = ref(false)
const historyLoading = ref(true)
const historyError = ref('')
const history = ref<AnalysisExport[]>([])
const revealing = ref('')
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

async function loadHistory() {
  historyLoading.value = true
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
  if (!privacy.value || previewed.value !== privacy.value || busy.value) return
  exporting.value = true
  actionError.value = ''
  status.value = ''
  try {
    const item = await exportAnalysisReport(id, { template, plan, privacy: privacy.value })
    showHistory.value = true
    status.value = `已导出 ${item.name}（${bytes(item.bytes)}）`
    await loadHistory()
    if (!history.value.some(row => row.exportId === item.exportId)) history.value = [item, ...history.value]
  } catch (err) { actionError.value = err instanceof Error ? err.message : String(err) }
  finally { exporting.value = false }
}

async function reveal(item: AnalysisExport) {
  revealing.value = item.exportId
  actionError.value = ''
  try { await revealExport(item.path) }
  catch (err) { actionError.value = err instanceof Error ? err.message : String(err) }
  finally { revealing.value = '' }
}

function close(work?: 'copy' | 'media') {
  if (busy.value) return
  if (privacyDirty.value && !window.confirm('本次隐私调整尚未保存为下次导出的默认值。关闭导出窗口？')) return
  emit('close', work)
}
onMounted(() => {
  dialog.value?.showModal()
  void load()
  void loadHistory()
})
</script>

<template>
  <dialog ref="dialog" class="publish-dialog" aria-labelledby="publish-title" @cancel.prevent="close()">
    <header class="publish-heading">
      <h2 id="publish-title">导出报告</h2>
      <button class="btn btn-sm" :disabled="busy" @click="close()">关闭</button>
    </header>
    <div class="publish-content">
    <p v-if="loading" class="desk-state" role="status">正在读取版式和隐私设置…</p>
    <div v-else-if="error" class="desk-alert row" role="alert">{{ error }} <button class="btn btn-sm" @click="load">重试</button></div>
    <div v-else-if="privacy" class="publish-columns">
      <ReportDocument :id="id" :template="template" :plan="plan" :privacy="privacy" title="分享预览" @ready="previewReady" />
      <div class="publish-options">
        <section v-if="missingCopy || missingMedia" class="publish-reminders" aria-label="导出前提醒">
          <div v-if="missingCopy">
            <span class="desk-glyph"><WorkspaceIcon name="copy" :size="18" /></span>
            <span><strong>未采用 AI 文案</strong><small>导出会使用版式原有的文案。</small></span>
            <button class="btn btn-sm btn-ghost" :disabled="busy" @click="close('copy')">去文案</button>
          </div>
          <div v-if="missingMedia">
            <span class="desk-glyph"><WorkspaceIcon name="media" :size="18" /></span>
            <span>
              <strong>{{ usage?.mediaSelected ? '报告素材尚未获取' : '没有要导出的报告素材' }}</strong>
              <small>{{ usage?.mediaSelected ? '现在导出会缺少选中的图片。' : '当前版式没有选中需获取的图片。' }}</small>
            </span>
            <button class="btn btn-sm btn-ghost" :disabled="busy" @click="close('media')">去素材</button>
          </div>
        </section>
        <details class="export-privacy">
          <summary>导出时额外隐藏字段</summary>
          <div class="desk-section">
            <PrivacySettings v-model="privacy" :disabled="busy" />
            <button class="btn" :disabled="busy || !privacyDirty" @click="savePrivacy">保存为下次发布的默认值</button>
          </div>
        </details>
        <div class="export-action">
          <button class="btn btn-primary" :disabled="busy || previewed !== privacy" @click="publish"><WorkspaceIcon name="publish" :size="18" />{{ exporting ? '正在导出…' : '导出站点 ZIP' }}</button>
          <small class="muted">解压后打开 index.html</small>
        </div>
      </div>
    </div>
    <p v-if="actionError" class="desk-alert" role="alert">{{ actionError }}</p>
    <p v-if="status" class="desk-state" role="status">{{ status }}</p>
    <details class="export-history" :open="showHistory" @toggle="showHistory = ($event.currentTarget as HTMLDetailsElement).open">
      <summary>导出记录 <span v-if="history.length" class="muted">{{ history.length }}</span></summary>
      <div class="history-heading"><button class="btn btn-sm" :disabled="historyLoading" @click="loadHistory">刷新</button></div>
      <p v-if="historyError" class="desk-alert" role="alert">{{ historyError }}</p>
      <p v-if="historyLoading" class="desk-state" role="status">正在读取导出记录…</p>
      <p v-else-if="!history.length && !historyError" class="desk-state">这份报告还没有导出文件。</p>
      <table v-else-if="history.length" class="desk-table" aria-label="导出记录">
        <thead><tr><th scope="col">文件</th><th scope="col">大小</th><th scope="col">导出时间</th><th scope="col">操作</th></tr></thead>
        <tbody><tr v-for="item in history" :key="item.exportId">
          <td><strong>{{ item.name }}</strong> <span class="pill">站点 ZIP</span><small class="export-path muted">{{ item.path }}</small></td>
          <td class="num">{{ bytes(item.bytes) }}</td><td class="num">{{ item.createdAt.replace('T', ' ').slice(0, 16) }}</td>
          <td><span v-if="item.exists === false" class="muted">文件已移除</span><button v-else class="btn btn-sm" :aria-label="`显示文件 ${item.name}`" :disabled="!!revealing" @click="reveal(item)">在文件夹中显示</button></td>
        </tr></tbody>
      </table>
    </details>
    </div>
  </dialog>
</template>

<style scoped>
.publish-dialog { box-sizing: border-box; width: min(960px, calc(100vw - 36px)); max-height: 92vh; margin: auto; padding: 0; border: 1px solid var(--border); border-radius: var(--radius); background: var(--panel); color: var(--fg); box-shadow: var(--shadow); }
.publish-dialog::backdrop { background: var(--veil); }
.publish-heading { position: sticky; top: 0; z-index: 1; display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 13px 20px; border-bottom: 1px solid var(--border); background: var(--panel); }
.publish-content { display: grid; gap: 14px; padding: 16px 20px 24px; }
.publish-columns { display: grid; grid-template-columns: minmax(0, 1fr) 315px; gap: 20px; align-items: start; }
.publish-options { display: grid; gap: 14px; }
.export-privacy summary { padding-block: 6px; font-weight: 600; }
.export-privacy .desk-section { padding-top: 8px; }
.history-heading { display: flex; justify-content: flex-end; margin: 8px 0; }
.publish-reminders { display: grid; gap: 0; background: var(--accent-soft); border-radius: var(--radius); padding: 4px 10px; }
.publish-reminders > div { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 9px; align-items: center; padding: 9px 0; }
.publish-reminders > div + div { border-top: 1px solid var(--border); }
.publish-reminders strong, .publish-reminders small { display: block; }
.publish-reminders small { color: var(--muted); }
.export-action { display: grid; gap: 4px; text-align: center; }
.export-history { border-top: 1px solid var(--border); padding-top: 10px; }
.export-history summary { font-weight: 650; }
.export-history summary span { margin-left: 5px; font-size: var(--text-sm); }
.export-path { display: block; margin-top: 3px; }
@media (max-width: 680px) { .publish-columns { grid-template-columns: minmax(0, 1fr); } .export-path { overflow-wrap: anywhere; } }
</style>
