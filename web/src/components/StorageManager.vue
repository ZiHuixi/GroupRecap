<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { deleteAnalysis, fetchAnalyses, fetchAnalysisStorage } from '../api/analysis'
import { deleteHistoryTask, deleteUnreferencedArchive, fetchHistory, fetchHistoryStorage, fetchUnreferencedArchives, historyBusy, historyDate } from '../api/napcat'
import { deleteStoredPlan } from '../api/plans'
import { deleteStoredExport, fetchDatabaseStorage, fetchStorage, fetchStorageFiles, maintainDatabaseStorage, removeNapCatStorage, revealStorage } from '../api/settings'
import type { DatabaseCleanup } from '../api/settings'
import { bytes, num } from '../lib/format'
import { forgetAnalysis } from '../lib/report-workflow'
import DeleteListAction from './DeleteListAction.vue'
import StorageCleanup from './StorageCleanup.vue'
import TaskStorage from './TaskStorage.vue'

const storage = ref<Awaited<ReturnType<typeof fetchStorage>>>()
const database = ref<Awaited<ReturnType<typeof fetchDatabaseStorage>>>()
const captures = ref<Awaited<ReturnType<typeof fetchHistory>>>([])
const reports = ref<Awaited<ReturnType<typeof fetchAnalyses>>['analyses']>([])
const archives = ref<Awaited<ReturnType<typeof fetchUnreferencedArchives>>>([])
const loading = ref(false)
const busy = ref(false)
const error = ref('')
const detailError = ref('')
const notice = ref('')
const locateError = ref('')
const category = ref('')
const row = computed(() => storage.value?.rows.find(item => item.key === category.value))
const hasActiveCapture = computed(() => captures.value.some(item => historyBusy(item.status)))
const filePage = ref<Awaited<ReturnType<typeof fetchStorageFiles>>>()
const fileError = ref('')
const fileLoading = ref(false)
const cursors = ref([''])
const blocked = computed(() => busy.value || loading.value || !!error.value)
let fileRequest = 0

const databaseActions: { key: Exclude<DatabaseCleanup, 'compact'>; label: string; impact: string }[] = [
  { key: 'aiImageCache', label: 'AI 识图缓存', impact: '后续任务可能重新识图并产生费用。已保存的文案会保留。' },
  { key: 'aiUsage', label: 'AI 用量记录', impact: '将丢失本机历史用量、费用统计和查询明细。服务商的计费记录仍保留。' },
]
const napCatImpact = '移除托管 NapCat、桥接配置、其中的登录状态和缓存。聊天归档与报告会保留。下次获取聊天前需重新准备运行环境并登录。'
const captureImpact = '删除获取记录和续传断点。最后一个引用移除时，关联本机消息也可能被删除，之后需要重新获取。'
const reportImpact = '删除分析、已保存的版式和文案、文本审核、导出和可确认归属的专属素材。仍在共用或无法确认归属的文件会保留。最后一个引用移除时，消息归档也可能被删除。'
const planImpact = '将丢失模板选择、排版和保存在版式里的文案。分析与导出文件会保留。'

async function fetchReports() {
  const all: typeof reports.value = []
  const limit = 500
  while (true) {
    const { analyses } = await fetchAnalyses(limit, all.length, true)
    all.push(...analyses)
    if (analyses.length < limit) return all
  }
}

function captureLabel(task: (typeof captures.value)[number]) {
  const { name, group, start, end } = task.spec
  return `${name || group} · ${historyDate(start)} 至 ${historyDate(end)}`
}

function resetFiles() {
  cursors.value = ['']
  return loadFiles()
}

async function loadFiles() {
  const request = ++fileRequest
  filePage.value = undefined
  fileError.value = ''
  fileLoading.value = !!category.value
  if (!category.value) return
  try {
    const result = await fetchStorageFiles(category.value, cursors.value.at(-1))
    if (request === fileRequest) filePage.value = result
  } catch (cause) {
    if (request === fileRequest) fileError.value = (cause as Error).message
  } finally {
    if (request === fileRequest) fileLoading.value = false
  }
}

function changePage(next?: string) {
  if (next) cursors.value.push(next)
  else cursors.value.pop()
  void loadFiles()
}

async function refresh() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    const [size, history, analyses, orphaned, db] = await Promise.allSettled([
      fetchStorage(), fetchHistory(), fetchReports(), fetchUnreferencedArchives(), fetchDatabaseStorage(),
    ] as const)
    if (size.status === 'fulfilled') storage.value = size.value
    else error.value = (size.reason as Error).message
    captures.value = history.status === 'fulfilled' ? history.value : []
    reports.value = analyses.status === 'fulfilled' ? analyses.value : []
    archives.value = orphaned.status === 'fulfilled' ? orphaned.value : []
    database.value = db.status === 'fulfilled' ? db.value : undefined
    const failed = [history, analyses, orphaned, db].flatMap((result, index) => result.status === 'rejected'
      ? [['聊天获取记录', '报告', '孤立归档', '数据库维护'][index]] : [])
    detailError.value = failed.length ? `${failed.join('、')}暂不可用。` : ''
    if (row.value) await resetFiles()
    else category.value = ''
  } finally { loading.value = false }
}

async function locate(path = '') {
  locateError.value = ''
  try { await revealStorage(path) }
  catch (cause) { locateError.value = (cause as Error).message }
}

async function manage(action: () => Promise<string>) {
  busy.value = true
  notice.value = ''
  try {
    notice.value = await action()
    await refresh()
  } finally { busy.value = false }
}

async function cleanDatabase(action: DatabaseCleanup) {
  await manage(async () => {
    const result = await maintainDatabaseStorage(action)
    return action === 'compact' ? '数据库已压缩。' : `已清除 ${num(result.removedRecords)} 条。可压缩数据库以回收空闲空间。`
  })
}

function storedReportFile(path: string) {
  return /^(analyses|plans)\/([A-Za-z0-9][A-Za-z0-9_-]{0,95})\.json$/.exec(path)
}

async function removeStoredReportFile(path: string) {
  const match = storedReportFile(path)
  if (!match) return
  const [, folder, id] = match
  if (folder === 'plans') await removePlan(id)
  else await removeReport(id)
}

async function removeReport(id: string) {
  await manage(async () => {
    const result = await deleteAnalysis(id)
    forgetAnalysis(id)
    if (result.referencesUnknown) return '报告已删除。部分素材或消息归档的引用信息缺失，应用保留了这些文件。'
    return result.archiveRemoved ? '报告和消息归档已删除。' : '报告已删除。'
  })
}

async function removePlan(id: string, refreshTask?: () => Promise<void>) {
  await manage(async () => {
    await deleteStoredPlan(id)
    await refreshTask?.()
    return '版式已删除。'
  })
}

watch(category, resetFiles)
onMounted(refresh)
</script>

<template>
  <section class="settings-body desk-section storage-manager" aria-labelledby="storage-heading">
    <div class="storage-line">
      <h2 id="storage-heading">本机存储</h2>
      <div class="desk-actions">
        <button v-if="storage" class="btn btn-sm" type="button" @click="locate()">打开数据目录</button>
        <button class="btn btn-sm" type="button" :disabled="busy || loading" @click="refresh">刷新</button>
      </div>
    </div>
    <p v-if="loading" class="muted" role="status">正在统计数据目录…</p>
    <p v-if="error || locateError" class="desk-alert" role="alert">{{ error || locateError }}</p>
    <p v-if="notice" role="status">{{ notice }}</p>
    <template v-if="storage">
      <dl class="desk-overview"><div><dt>数据目录内文件大小</dt><dd>{{ bytes(storage.bytes) }}</dd></div></dl>
      <code class="storage-path muted">{{ storage.root }}</code>
      <StorageCleanup :items="storage.cleanup" :loading="blocked" @busy="busy = $event" @cleaned="refresh" />

      <section class="storage-group" aria-labelledby="storage-files-heading">
        <h3 id="storage-files-heading">按类别查看文件</h3>
        <p class="muted">选择类别查看路径、大小和删除后果。需要手动处理配置、锁或其他内部文件时，请先退出应用。</p>
        <label class="field">文件类别
          <select v-model="category" class="input" :disabled="loading || busy">
            <option value="">选择类别</option>
            <option v-for="item in storage.rows" :key="item.key" :value="item.key">{{ item.label }} · {{ bytes(item.bytes) }}</option>
          </select>
        </label>
        <template v-if="row">
          <p>{{ row.impact }}</p>
          <p v-if="fileLoading" class="muted" role="status">正在读取文件明细…</p>
          <p v-else-if="fileError" class="desk-alert" role="alert">{{ fileError }}</p>
          <template v-else-if="filePage">
            <p v-if="!filePage.files.length" class="muted">此页已没有文件。</p>
            <ul v-else class="storage-list">
              <li v-for="file in filePage.files" :key="file.path" class="storage-line">
                <code class="storage-path">{{ file.path }}</code>
                <div class="desk-actions">
                  <span class="num">{{ bytes(file.bytes) }}</span>
                  <button class="btn btn-sm" type="button" :aria-label="`定位 · ${file.path}`" @click="locate(file.path)">定位</button>
                  <DeleteListAction v-if="category === 'exports'" direct label="删除" :item="file.path"
                    :description="`${row.impact} 预计释放 ${bytes(file.bytes)}。`" :disabled="blocked"
                    :remove="() => manage(async () => `已清理导出，释放 ${bytes((await deleteStoredExport(file.path)).reclaimedBytes)}。`)" />
                  <DeleteListAction v-else-if="storedReportFile(file.path)" direct :label="category === 'plans' ? '删除版式' : '删除报告'"
                    :item="file.path" :description="category === 'plans' ? planImpact : reportImpact" :disabled="blocked"
                    :remove="() => removeStoredReportFile(file.path)" />
                </div>
              </li>
            </ul>
            <div v-if="filePage.next || cursors.length > 1" class="desk-actions">
              <button class="btn btn-sm" type="button" :disabled="cursors.length === 1" @click="changePage()">上一页</button>
              <span class="muted">第 {{ cursors.length }} 页</span>
              <button class="btn btn-sm" type="button" :disabled="!filePage.next" @click="changePage(filePage.next || undefined)">下一页</button>
            </div>
          </template>
        </template>
      </section>

      <section class="storage-group" aria-labelledby="storage-tasks-heading">
        <h3 id="storage-tasks-heading">聊天记录、报告与归档</h3>
        <p v-if="detailError" class="muted" role="status">{{ detailError }}</p>
        <p v-if="!captures.length && !reports.length && !archives.length && !detailError" class="muted">暂无已保存的记录。</p>
        <h4 v-if="captures.length">聊天获取记录</h4>
        <div v-for="task in captures" :key="task.id" class="storage-line task-line">
          <TaskStorage :label="captureLabel(task)" :load="() => fetchHistoryStorage(task.id)" />
          <DeleteListAction direct label="删除记录" :item="captureLabel(task)" :description="captureImpact"
            :disabled="blocked || hasActiveCapture" :disabled-reason="hasActiveCapture ? '请先暂停正在获取的聊天' : undefined"
            :remove="() => manage(async () => (await deleteHistoryTask(task.id)).archiveRemoved ? '获取记录和消息归档已删除。' : '获取记录已删除。')" />
        </div>
        <h4 v-if="reports.length">分析报告</h4>
        <div v-for="task in reports" :key="task.analysisId" class="storage-line task-line">
          <TaskStorage :label="`${task.group.name || '群聊报告'} · ${task.createdAt.replace('T', ' ').slice(0, 19)} · ${task.analysisId.slice(-6)}`"
            :load="() => fetchAnalysisStorage(task.analysisId)">
            <template #action="{ row: part, refresh: refreshTask }">
              <DeleteListAction v-if="part.key === 'plan'" direct label="删除版式" :item="task.group.name || task.analysisId"
                :description="planImpact" :disabled="blocked" :remove="() => removePlan(task.analysisId, refreshTask)" />
            </template>
          </TaskStorage>
          <span v-if="!task.exists" class="muted">分析文件已缺失</span>
          <DeleteListAction direct label="删除报告" :item="`${task.group.name || '群聊报告'} · ${task.analysisId.slice(-6)}`"
            :description="reportImpact" :disabled="blocked" :remove="() => removeReport(task.analysisId)" />
        </div>
        <h4 v-if="archives.length">孤立消息归档</h4>
        <div v-for="archive in archives" :key="archive.corpusId" class="storage-line task-line">
          <span>{{ archive.name || `群 ${archive.group}` }} · {{ num(archive.messages) }} 条消息 · {{ bytes(archive.bytes) }}</span>
          <DeleteListAction direct label="删除归档" :item="archive.name || archive.group"
            :description="`没有报告或获取记录引用此归档。将永久删除本机消息及辅助文件，预计释放 ${bytes(archive.bytes)}。`"
            :disabled="blocked" :remove="() => manage(async () => `归档已删除，释放 ${bytes((await deleteUnreferencedArchive(archive.corpusId)).reclaimedBytes)}。`)" />
        </div>
      </section>

      <section class="storage-group" aria-labelledby="storage-maintenance-heading">
        <h3 id="storage-maintenance-heading">数据库与运行环境</h3>
        <template v-if="database">
          <div v-for="action in databaseActions" :key="action.key" class="storage-line task-line">
            <span>{{ action.label }} · {{ num(database.records[action.key]) }} 条</span>
            <DeleteListAction direct :label="`清除${action.label}`" :item="`${num(database.records[action.key])} 条记录`" :description="action.impact"
              :disabled="blocked || !database.records[action.key]" :remove="() => cleanDatabase(action.key)" />
          </div>
          <div class="storage-line task-line">
            <span>数据库空闲页 · {{ bytes(database.freeBytes) }}</span>
            <DeleteListAction direct label="压缩数据库" pending-label="正在压缩…" item="本机应用数据库"
              description="回收 SQLite 空闲页和写入日志所占空间，保留现有记录。压缩期间需要临时磁盘空间。"
              :disabled="blocked" :remove="() => cleanDatabase('compact')" />
          </div>
        </template>
        <div v-if="storage.napcatRuntime.files" class="storage-line task-line">
          <span>托管 NapCat · {{ bytes(storage.napcatRuntime.bytes) }}</span>
          <DeleteListAction direct label="移除运行环境" item="本机托管 NapCat" :description="napCatImpact" :disabled="blocked"
            :remove="() => manage(async () => { await removeNapCatStorage(); return 'NapCat 运行环境已移除。' })" />
        </div>
      </section>
    </template>
  </section>
</template>

<style scoped>
.storage-manager, .storage-group { display: grid; gap: 10px; }
.storage-manager h2, .storage-group h3, .storage-group h4, .storage-manager p { margin: 0; }
.storage-group { padding-top: 14px; border-top: 1px solid var(--border); }
.storage-group .input { max-width: 100%; }
.storage-line { display: flex; justify-content: space-between; align-items: start; flex-wrap: wrap; gap: 8px 16px; }
.task-line, .storage-list li { padding: 7px 0; border-block-end: 1px solid var(--border); }
.task-line .task-storage { flex: 1 1 260px; min-width: 0; overflow-wrap: anywhere; }
.storage-path { overflow-wrap: anywhere; }
.storage-list { padding: 0; margin: 0; list-style: none; }
.storage-list code { flex: 1 1 240px; min-width: 0; }
.storage-list .desk-actions { align-items: center; }
</style>
