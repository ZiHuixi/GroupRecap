<script setup lang="ts">
import DiagnosticCard from '../DiagnosticCard.vue'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { downloadDesktopUpdate, fetchDesktopUpdate, fetchVersionInfo, installDesktopUpdate, type DesktopUpdate, type VersionInfo } from '../../api/settings'
import { checkUpdates, updateStatus } from '../../lib/updates'

const info = ref<VersionInfo>()
const infoError = ref('')
const checking = ref(false)
const checkError = ref('')
const result = updateStatus
const installer = ref<DesktopUpdate>()
const installError = ref('')
const busy = ref(false)
let poll: number | undefined
let disposed = false
let statusRevision = 0
const progress = computed(() => installer.value?.total
  ? Math.floor(100 * (installer.value.bytes ?? 0) / installer.value.total) : 0)

function schedule() {
  window.clearTimeout(poll)
  if (!disposed && installer.value?.phase === 'downloading') poll = window.setTimeout(refreshInstaller, 1000)
}

async function refreshInstaller() {
  if (busy.value) return
  const revision = ++statusRevision
  try {
    const status = await fetchDesktopUpdate()
    if (revision === statusRevision) installer.value = status
  } catch { /* Unavailable while the service restarts. */ }
  finally { schedule() }
}

async function update(action: 'download' | 'install') {
  if (busy.value || (action === 'install' && !window.confirm('现在重启 GroupRecap 并安装更新？'))) return
  busy.value = true
  statusRevision += 1
  installError.value = ''
  try { installer.value = await (action === 'download' ? downloadDesktopUpdate() : installDesktopUpdate()) }
  catch (error) { installError.value = (error as Error).message }
  finally { busy.value = false; schedule() }
}

watch(() => result.value?.attemptedAt, refreshInstaller)
onUnmounted(() => { disposed = true; window.clearTimeout(poll) })
const lastChecked = computed(() => {
  const seconds = result.value?.checkedAt
  return seconds ? new Date(seconds * 1000) : undefined
})

onMounted(async () => {
  void refreshInstaller()
  try { info.value = await fetchVersionInfo() }
  catch (error) { infoError.value = (error as Error).message }
})

async function check() {
  if (checking.value) return
  checking.value = true
  checkError.value = ''
  try { await checkUpdates() }
  catch (error) { checkError.value = (error as Error).message }
  finally { checking.value = false }
}
</script>

<template>
  <div>
    <section class="desk-section" aria-labelledby="app-version-heading">
      <div class="row version-heading">
        <h2 id="app-version-heading">应用版本</h2>
        <button class="btn btn-sm" type="button" :disabled="checking" @click="check">
          {{ checking ? '正在检查…' : '检查更新' }}
        </button>
      </div>
      <p v-if="info" class="muted">当前版本 <code>{{ info.version }}</code></p>
      <p v-else-if="infoError" class="desk-alert" role="alert">{{ infoError }}</p>
      <p v-else class="muted" role="status">正在读取版本…</p>
      <p v-if="lastChecked" class="muted">上次成功检查 <time :datetime="lastChecked.toISOString()">{{ lastChecked.toLocaleString() }}</time></p>
      <p v-if="checking || result?.checking" class="muted" role="status">正在查询 GitHub 发布列表…</p>
      <div v-else-if="checkError || result?.error">
        <p class="desk-alert" role="status">{{ checkError || result?.error }}{{ lastChecked ? '，以下为上次成功检查的结果。' : '' }}</p>
        <a v-if="info" :href="info.releasesPage" target="_blank" rel="noopener noreferrer">前往 GitHub 发布页</a>
      </div>
      <div v-if="result?.available && result.latest" role="status">
        <p>发现{{ result.latest.prerelease ? '预发布版本' : '新版本' }} <code>{{ result.latest.version }}</code></p>
        <div class="row">
          <button v-if="installer?.phase === 'ready' && installer.version === installer.targetVersion" class="btn btn-primary" :disabled="busy" @click="update('install')">重启并更新</button>
          <button v-else-if="installer?.available && ['idle', 'error', 'ready'].includes(installer.phase)" class="btn btn-primary" :disabled="busy" @click="update('download')">下载更新</button>
          <a :href="result.latest.url" target="_blank" rel="noopener noreferrer">查看发行说明与手动下载</a>
        </div>
        <p v-if="installer?.phase === 'downloading'" role="status">{{ progress === 100 ? '正在校验并解压更新包…' : `正在下载 ${progress}%` }}</p>
        <p v-else-if="installer?.phase === 'installing'" role="status">正在安装更新。请等待程序重新启动。</p>
        <p v-if="installError || installer?.message" class="desk-alert" role="alert">{{ installError || installer?.message }}</p>
      </div>
      <p v-else-if="lastChecked && !result?.checking && !checking && !result?.error" class="muted" role="status">{{ result?.latest ? '当前已是最新版本' : '暂未找到可用的发布版本' }}</p>
      <p v-if="installer?.outcome" class="desk-alert" role="status">{{ installer.outcome }}</p>
      <DiagnosticCard v-if="installer?.outcomeDiagnostic" :diagnostic="installer.outcomeDiagnostic" />
      <DiagnosticCard v-if="installer?.diagnostic" :diagnostic="installer.diagnostic" />
    </section>
    <section v-if="info" class="desk-section" aria-labelledby="template-versions-heading">
      <h2 id="template-versions-heading">已安装模板</h2>
      <table v-if="info.templates.length" class="desk-table" aria-labelledby="template-versions-heading">
        <thead><tr><th scope="col">模板</th><th scope="col">已安装版本</th><th scope="col">更新</th></tr></thead>
        <tbody>
          <tr v-for="template in info.templates" :key="template.id">
            <th scope="row">{{ template.name }}</th>
            <td><code>{{ template.version }}</code></td>
            <td>
              <a v-if="result?.templates[template.id]" :href="result.templates[template.id]?.url" target="_blank" rel="noopener noreferrer">有更新 · {{ result.templates[template.id]?.version }}</a>
              <span v-else-if="result?.templateIndexAvailable" class="muted">—</span>
              <span v-else class="muted">{{ lastChecked ? '发布版未提供模板清单' : '待检查' }}</span>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-else class="muted">没有已安装的模板</p>
    </section>
  </div>
</template>

<style scoped>
.version-heading { justify-content: space-between; flex-wrap: wrap; }
</style>
