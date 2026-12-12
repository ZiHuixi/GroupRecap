<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  fetchExternalPluginSetup,
  fetchQQConnection,
  fetchQQGroups,
  historyDate,
  napcatAction,
  qqGroupAvatar,
  type ExternalPluginSetup,
  type HistoryTask,
  type MediaMapping,
  type QQConnection,
  type QQGroup,
} from '../api/napcat'
import SourceHeading from '../components/SourceHeading.vue'
import WorkspaceIcon from '../components/WorkspaceIcon.vue'

const router = useRouter()
const status = ref<QQConnection>()
const groups = ref<QQGroup[]>([])
const selected = ref('')
const search = ref('')
const start = ref('')
const end = ref('')
const refresh = ref(false)
const prefetchMedia = ref(true)
const framework = ref('')
const qq = ref('')
const externalHost = ref('127.0.0.1')
const externalPort = ref('18980')
const externalListenHost = ref('0.0.0.0')
const externalToken = ref('')
const mediaMappings = ref<MediaMapping[]>([])
const externalSetup = ref<ExternalPluginSetup | null>(null)
const copiedKey = ref('')
const busy = ref('')
const connectionError = ref('')
const groupsError = ref('')
const actionError = ref('')
let timer: ReturnType<typeof setTimeout> | undefined
let copyTimer: ReturnType<typeof setTimeout> | undefined
let closed = false
let loaded = false

const isExternal = computed(() => status.value?.mode === 'external')
const managedSupported = computed(() => status.value?.managedSupported !== false)
const selectedGroup = computed(() => groups.value.find(group => group.id === selected.value))
const visibleGroups = computed(() => {
  const needle = search.value.trim().toLowerCase()
  return groups.value.filter(group => `${group.name} ${group.id}`.toLowerCase().includes(needle))
})
const connectionLabel = computed(() => {
  if (!status.value) return connectionError.value ? '连接状态不可用' : '正在检查连接…'
  if (status.value.connected && Boolean(status.value.account?.uin) && status.value.account?.online !== false) {
    return isExternal.value ? '外部 QQ 已连接' : 'QQ 已连接'
  }
  if (status.value.injectionTimedOut) return 'NapCat 注入未生效'
  if (status.value.running) return '等待 QQ 登录'
  return isExternal.value ? '外部 QQ 未连接' : 'QQ 未连接'
})

function syncFieldsFromStatus(value: QQConnection) {
  framework.value = value.frameworkSource || ''
  qq.value = value.qqPath || ''
  if (value.external) {
    externalHost.value = value.external.host || '127.0.0.1'
    externalPort.value = String(value.external.port || 18980)
    externalListenHost.value = value.external.listenHost || '0.0.0.0'
    mediaMappings.value = value.external.mediaMappings.map(row => ({ ...row }))
  }
}

async function poll() {
  try {
    const value = await fetchQQConnection()
    if (closed) return
    status.value = value
    connectionError.value = ''
    if (!loaded) {
      syncFieldsFromStatus(value)
      loaded = true
    }
  } catch (err) { connectionError.value = (err as Error).message }
  finally { if (!closed) timer = setTimeout(poll, 3000) }
}

async function refreshConnection() {
  busy.value = 'refresh'
  actionError.value = ''
  try {
    const value = await fetchQQConnection()
    if (closed) return
    status.value = value
    connectionError.value = ''
  } catch (err) { connectionError.value = (err as Error).message }
  finally { busy.value = '' }
}

async function loadGroups(cached = false) {
  groupsError.value = ''
  busy.value = 'groups'
  try {
    groups.value = await fetchQQGroups(cached)
    if (!selectedGroup.value) selected.value = ''
  } catch (err) { groupsError.value = (err as Error).message }
  finally { busy.value = '' }
}

async function connection(path: string, body?: unknown) {
  busy.value = path
  actionError.value = ''
  try {
    const updated = await napcatAction<QQConnection>(path, body)
    status.value = updated && 'connected' in updated ? updated : await fetchQQConnection()
    if (updated?.externalSetup) externalSetup.value = updated.externalSetup
    connectionError.value = ''
  } catch (err) { actionError.value = (err as Error).message }
  finally { busy.value = '' }
}

async function switchMode(mode: 'managed' | 'external') {
  if (status.value?.mode === mode || busy.value) return
  if (mode === 'managed' && !managedSupported.value) return
  busy.value = 'mode'
  actionError.value = ''
  try {
    const updated = await napcatAction<QQConnection>('/bridge', { mode })
    status.value = updated
    syncFieldsFromStatus(updated)
    if (updated.externalSetup) externalSetup.value = updated.externalSetup
    connectionError.value = ''
  } catch (err) { actionError.value = (err as Error).message }
  finally { busy.value = '' }
}

async function saveExternal(regenerateToken = false) {
  busy.value = regenerateToken ? 'regen' : 'external'
  actionError.value = ''
  try {
    const updated = await napcatAction<QQConnection>('/bridge', {
      mode: 'external',
      host: externalHost.value,
      port: externalPort.value,
      listenHost: externalListenHost.value,
      token: regenerateToken ? '' : externalToken.value,
      regenerateToken,
      mediaMappings: mediaMappings.value,
    })
    status.value = updated
    syncFieldsFromStatus(updated)
    externalToken.value = ''
    if (updated.externalSetup) externalSetup.value = updated.externalSetup
    connectionError.value = ''
  } catch (err) { actionError.value = (err as Error).message }
  finally { busy.value = '' }
}

async function loadPluginSetup() {
  busy.value = 'plugin-setup'
  actionError.value = ''
  try {
    externalSetup.value = await fetchExternalPluginSetup()
  } catch (err) { actionError.value = (err as Error).message }
  finally { busy.value = '' }
}

function addMapping() {
  mediaMappings.value.push({
    container: mediaMappings.value.length === 0 ? '/app/.config/QQ' : '',
    host: '',
  })
}

function removeMapping(index: number) {
  mediaMappings.value.splice(index, 1)
}

async function copyText(key: string, text: string) {
  try {
    await navigator.clipboard.writeText(text)
    copiedKey.value = key
    clearTimeout(copyTimer)
    copyTimer = setTimeout(() => { copiedKey.value = '' }, 1800)
  } catch {
    actionError.value = '剪贴板不可用，请手动复制内容'
  }
}

async function create() {
  if (!selectedGroup.value) return
  busy.value = 'create'
  actionError.value = ''
  try {
    const task = await napcatAction<HistoryTask>('/tasks', {
      group: selected.value, name: selectedGroup.value.name, start: start.value, end: end.value,
      refresh: refresh.value, prefetchMedia: prefetchMedia.value,
    })
    if (!closed) await router.push({ name: 'history', query: { task: task.id } })
  } catch (err) { actionError.value = (err as Error).message }
  finally { busy.value = '' }
}

onMounted(() => {
  end.value = historyDate(Date.now() / 1000)
  start.value = `${end.value.slice(0, 4)}-01-01`
  void poll()
  void loadGroups(true)
})
onBeforeUnmount(() => { closed = true; clearTimeout(timer); clearTimeout(copyTimer) })
</script>

<template>
  <section class="desk-page acquire-page">
    <SourceHeading />
    <p v-if="actionError" class="desk-alert" role="alert">{{ actionError }}</p>
    <div class="acquire-workspace">
      <aside class="connection-panel card">
        <header class="connection-cap">
          <span class="source-icon"><WorkspaceIcon name="connection" :size="23" /></span>
          <h2>QQ 连接</h2>
          <p class="connection-state" :class="{ online: status?.connected }" role="status">{{ connectionLabel }}</p>
        </header>
        <div class="connection-content">
          <div class="mode-switch" role="group" aria-label="NapCat 连接模式">
            <button
              type="button"
              class="mode-tab"
              :aria-pressed="!isExternal"
              :disabled="!!busy || !managedSupported"
              :title="managedSupported ? '由本程序启动托管的 Windows NapCat' : '托管启动仅支持 Windows，macOS/Linux 请使用外部桥接'"
              @click="switchMode('managed')"
            >托管启动</button>
            <button
              type="button"
              class="mode-tab"
              :aria-pressed="isExternal"
              :disabled="!!busy"
              @click="switchMode('external')"
            >外部 NapCat</button>
          </div>
          <p v-if="!managedSupported" class="muted tiny">当前系统为非 Windows 环境，已自动切换为外部 NapCat 桥接模式（可配合 Docker 使用）。</p>
          <p v-if="status?.account?.uin"><strong>{{ status.account.nick }}</strong> <span class="muted num">{{ status.account.uin }}</span></p>
          <p v-if="status?.message && status.message !== connectionLabel" class="muted">{{ status.message }}</p>
          <p v-if="connectionError" class="desk-alert" role="alert">{{ connectionError }}</p>

          <template v-if="!isExternal">
            <p v-if="status?.qqVersionWarning" class="desk-note tiny" role="status">{{ status.qqVersionWarning }}</p>
            <p v-if="status?.prepared === false" class="muted">请先在下方准备运行环境。</p>
            <p v-else-if="status && !status.connected" class="muted">启动连接后，在 QQ 窗口完成登录。</p>
            <button v-if="!status?.running && !status?.connected" class="btn btn-primary" :disabled="!!busy || !status?.prepared" @click="connection('/start')">{{ busy === '/start' ? '正在启动…' : '启动连接' }}</button>
            <button v-else class="btn" :disabled="!!busy" @click="connection('/stop')">停止连接</button>
            <details :open="status?.prepared === false">
              <summary>NapCat 运行环境</summary>
              <div class="environment-fields">
                <p class="muted">完整包自带 NapCat。也可指定已有 Framework，应用会为它准备独立运行目录。QQ 已运行时，请先退出 QQ 再启动连接。</p>
                <label class="field">NapCat Framework 文件夹<input v-model="framework" class="input" placeholder="含 napcat.mjs 和 napimain.exe" /></label>
                <label class="field">QQ.exe 路径<input v-model="qq" class="input" placeholder="留空自动发现" /></label>
                <button class="btn" :disabled="!!busy || !framework.trim()" @click="connection('/prepare', { source: framework, qq })">准备运行环境</button>
                <small v-if="status?.qqVersion" class="muted">QQ 版本 {{ status.qqVersion }}</small>
                <small v-if="status?.runtimeHome" class="muted" :title="status.runtimeHome">运行目录 {{ status.runtimeHome }}</small>
                <small v-if="status?.integrationVersion" class="muted">集成版本 {{ status.integrationVersion }}</small>
              </div>
            </details>
          </template>

          <template v-else>
            <button class="btn btn-primary" :disabled="!!busy" @click="refreshConnection">{{ busy === 'refresh' ? '正在检查…' : '检查外部连接' }}</button>
            <p v-if="status?.external && !status.external.isLoopback" class="desk-note tiny">当前指向局域网地址，请求为明文 HTTP，请仅在可信内网使用。</p>
            <details :open="!status?.connected">
              <summary>外部 NapCat 桥接配置</summary>
              <div class="environment-fields">
                <p class="muted tiny">连接已在 Docker 或其他进程中运行的 NapCat（需加载 GroupRecap 只读插件）。</p>
                <div class="bridge-pair">
                  <label class="field">连接地址<input v-model="externalHost" class="input" placeholder="127.0.0.1" /></label>
                  <label class="field">端口<input v-model="externalPort" class="input" inputmode="numeric" placeholder="18980" /></label>
                </div>
                <label class="field">插件监听地址（写入 bridge.json）<input v-model="externalListenHost" class="input" placeholder="0.0.0.0" /></label>
                <label class="field">
                  访问令牌（64 位十六进制）
                  <input
                    v-model="externalToken"
                    class="input"
                    :placeholder="status?.external?.tokenConfigured ? `已保存 ${status.external.tokenPreview}（留空保持不变）` : '留空将自动生成安全令牌'"
                  />
                </label>

                <div class="mapping-section">
                  <div class="mapping-head">
                    <span class="mapping-title">QQ 媒体目录映射（可选）</span>
                    <button type="button" class="btn btn-sm" :disabled="!!busy" @click="addMapping">添加映射</button>
                  </div>
                  <p class="muted tiny">将容器内 QQ 数据目录映射到宿主机挂载路径，便于直接读取缓存与下载原图。</p>
                  <div v-for="(row, index) in mediaMappings" :key="index" class="mapping-row">
                    <input v-model="row.container" class="input" placeholder="容器路径，如 /app/.config/QQ" aria-label="容器内路径" />
                    <input v-model="row.host" class="input" placeholder="宿主机路径，如 /Users/you/napcat/qq" aria-label="宿主机路径" />
                    <button type="button" class="btn btn-sm" :disabled="!!busy" @click="removeMapping(index)">移除</button>
                  </div>
                </div>

                <div class="bridge-actions">
                  <button type="button" class="btn btn-primary" :disabled="!!busy" @click="saveExternal(false)">{{ busy === 'external' ? '正在保存…' : '保存并导出插件' }}</button>
                  <button v-if="status?.external?.tokenConfigured" type="button" class="btn" :disabled="!!busy" @click="saveExternal(true)">{{ busy === 'regen' ? '正在重置…' : '重置令牌' }}</button>
                </div>

                <div v-if="status?.external?.pluginExported" class="plugin-export-box">
                  <small class="muted" :title="status.external.pluginDir">插件目录 {{ status.external.pluginDir }}</small>
                  <button v-if="!externalSetup" type="button" class="btn btn-sm" :disabled="!!busy" @click="loadPluginSetup">{{ busy === 'plugin-setup' ? '正在读取…' : '查看 Docker 挂载示例与 bridge.json' }}</button>
                  <template v-else>
                    <div class="snippet-block">
                      <div class="snippet-head">
                        <span class="tiny">docker-compose.yml 示例</span>
                        <button type="button" class="btn btn-sm" @click="copyText('compose', externalSetup.dockerComposeExample)">{{ copiedKey === 'compose' ? '已复制' : '复制' }}</button>
                      </div>
                      <pre class="code-box">{{ externalSetup.dockerComposeExample }}</pre>
                    </div>
                    <div class="snippet-block">
                      <div class="snippet-head">
                        <span class="tiny">bridge.json</span>
                        <button type="button" class="btn btn-sm" @click="copyText('bridge', JSON.stringify(externalSetup.bridgeJson, null, 2))">{{ copiedKey === 'bridge' ? '已复制' : '复制' }}</button>
                      </div>
                      <pre class="code-box">{{ JSON.stringify(externalSetup.bridgeJson, null, 2) }}</pre>
                    </div>
                  </template>
                </div>
                <small v-if="status?.integrationVersion" class="muted">集成版本 {{ status.integrationVersion }}</small>
              </div>
            </details>
          </template>
        </div>
      </aside>

      <section class="group-panel card" aria-labelledby="group-heading">
        <div class="group-content">
          <header class="group-head"><h2 id="group-heading">选择群聊</h2><button class="btn btn-sm" :disabled="!!busy || !status?.connected" @click="loadGroups()">{{ busy === 'groups' ? '正在读取…' : '读取群列表' }}</button></header>
          <label class="group-search"><WorkspaceIcon name="search" :size="17" /><input v-model="search" type="search" class="input" aria-label="搜索群名或群号" placeholder="搜索群名或群号" :disabled="!groups.length" /></label>
          <p v-if="groupsError" class="desk-alert" role="alert">{{ groupsError }}</p>
          <div v-if="visibleGroups.length" class="group-list" role="group" aria-label="群聊">
            <button v-for="group in visibleGroups" :key="group.id" class="group-choice" :aria-pressed="selected === group.id" @click="selected = group.id">
              <span class="group-avatar" aria-hidden="true">{{ (group.name || group.id).slice(0, 1) }}<img :src="group.avatar || qqGroupAvatar(group.id)" alt="" loading="lazy" referrerpolicy="no-referrer" @error="($event.target as HTMLImageElement).hidden = true" /></span>
              <span class="group-name"><strong>{{ group.name || group.id }}</strong><small class="num muted">{{ group.id }}<template v-if="group.members"> · {{ group.members }} 人</template></small></span>
              <span v-if="selected === group.id" class="group-check" aria-hidden="true">✓</span>
            </button>
          </div>
          <div v-else class="group-empty" role="status">
            <WorkspaceIcon name="history" :size="25" />
            <p>{{ busy === 'groups' ? '正在读取群列表…' : search.trim() && groups.length ? '没有匹配的群聊' : groupsError ? '未能读取群列表' : status?.connected ? '点击「读取群列表」加载可选群聊' : '连接 QQ 后可读取群列表' }}</p>
          </div>
          <fieldset class="date-fields" :disabled="!selectedGroup || busy === 'create'">
            <legend>获取范围</legend>
            <label class="field">开始日期<input v-model="start" type="date" class="input" /></label>
            <label class="field">结束日期<input v-model="end" type="date" class="input" /></label>
          </fieldset>
          <p class="muted tiny">按北京时间包含起止日期。QQ 未返回的历史消息可能不完整。</p>
          <aside class="acquire-expectation">
            <p class="desk-note"><WorkspaceIcon name="progress" :size="18" /><span>大量消息可能需要数分钟或更久，可在「聊天记录」查看进度、暂停和继续。</span></p>
          </aside>
          <label class="muted tiny"><input v-model="refresh" type="checkbox" :disabled="!selectedGroup || busy === 'create'" /> 重新向 QQ 查询已获取的日期</label>
          <label class="muted tiny"><input v-model="prefetchMedia" type="checkbox" :disabled="!selectedGroup || busy === 'create'" /> 同时预取报告素材</label>
          <p v-if="start > end" class="desk-alert" role="alert">开始日期应早于或等于结束日期。</p>
        </div>
        <footer class="panel-actions">
          <RouterLink :to="{ name: 'history' }">查看已获取的记录</RouterLink>
          <button class="btn btn-primary" :disabled="!!busy || !status?.connected || status?.account?.online === false || !selectedGroup || !start || !end || start > end" @click="create">{{ busy === 'create' ? '正在创建…' : '获取聊天记录' }} <WorkspaceIcon name="arrow" :size="16" /></button>
        </footer>
      </section>
    </div>
  </section>
</template>

<style scoped>
.acquire-workspace { display: grid; grid-template-columns: minmax(280px, 1.15fr) minmax(0, 2.25fr); align-items: start; gap: 18px; }
.connection-cap { display: grid; justify-items: start; gap: 8px; padding: 18px; border-radius: var(--radius) var(--radius) 0 0; color: var(--panel); background: var(--fg) var(--dot-grid) center / 10px 10px; --grid-ink: #ffffff20; }
.source-icon { display: grid; place-items: center; width: 40px; height: 40px; border: 1px solid #ffffff36; border-radius: var(--radius-sm); background: var(--fg); }
.connection-state { display: flex; align-items: center; gap: 7px; color: var(--rail-ink); padding: 2px 7px; border-radius: 4px; background: var(--fg); }
.connection-state::before { content: ''; width: 7px; height: 7px; border-radius: 50%; background: currentColor; }
.connection-state.online { color: #a9b4ff; }
.connection-content, .environment-fields, .group-content { display: grid; gap: 12px; padding: 16px; }
.connection-content details { border-top: 1px solid var(--border); padding-top: 10px; }
.environment-fields { padding: 10px 0 0; overflow-wrap: anywhere; }
.environment-fields small { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.mode-switch { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; padding: 4px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--panel-2); }
.mode-tab { padding: 6px 8px; border: 1px solid transparent; border-radius: calc(var(--radius-sm) - 2px); background: transparent; color: var(--muted); font-size: 13px; }
.mode-tab[aria-pressed=true] { border-color: var(--border); background: var(--panel); color: var(--fg); font-weight: 600; }
.mode-tab:disabled { opacity: 0.5; cursor: not-allowed; }
.bridge-pair { display: grid; grid-template-columns: minmax(0, 1.5fr) minmax(88px, 1fr); gap: 8px; }
.bridge-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.mapping-section { display: grid; gap: 8px; padding-top: 8px; border-top: 1px dashed var(--border); }
.mapping-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.mapping-title { font-size: 13px; font-weight: 600; }
.mapping-row { display: grid; gap: 6px; padding: 8px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--panel-2); }
.plugin-export-box { display: grid; gap: 8px; padding-top: 8px; border-top: 1px dashed var(--border); }
.snippet-block { display: grid; gap: 4px; }
.snippet-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.code-box { margin: 0; padding: 8px 10px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--panel-2); font-size: 11px; line-height: 1.45; overflow-x: auto; white-space: pre; }
.group-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.group-search { position: relative; }
.group-search svg { position: absolute; top: 50%; left: 12px; translate: 0 -50%; color: var(--muted); pointer-events: none; }
.group-search input { padding-left: 36px; }
.group-list { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); align-content: start; gap: 8px; max-height: 232px; overflow: auto; padding: 3px; }
.group-choice { display: flex; align-items: center; gap: 10px; min-width: 0; padding: 7px 9px; text-align: left; border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--panel); }
.group-choice:hover { background: var(--panel-2); }
.group-choice[aria-pressed=true] { border-color: var(--accent); background: var(--accent-soft); }
.group-avatar { position: relative; display: grid; place-items: center; flex: 0 0 34px; height: 34px; color: var(--accent); background: var(--accent-soft); border-radius: var(--radius-sm); overflow: hidden; }
.group-avatar img:not([hidden]) { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
.group-name { flex: 1; min-width: 0; }
.group-name strong, .group-name small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.group-check { color: var(--accent); }
.group-empty { display: grid; gap: 8px; justify-items: center; place-content: center; min-height: 124px; padding: 12px; text-align: center; color: var(--muted); border-radius: var(--radius-sm); background: var(--panel-2) var(--dot-grid) center / 12px 12px; }
.date-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin: 0; padding: 10px 0 0; border: 0; border-top: 1px solid var(--border); }
.date-fields legend { padding-right: 9px; font-weight: 600; }
.acquire-expectation { display: grid; gap: 3px; padding: 9px 12px; border-left: 3px solid var(--accent); border-radius: var(--radius-sm); background: var(--panel-2); }
</style>
