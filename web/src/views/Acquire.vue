<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { fetchQQConnection, fetchQQGroups, historyDate, napcatAction, qqGroupAvatar, type HistoryTask, type QQConnection, type QQGroup } from '../api/napcat'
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
const busy = ref('')
const connectionError = ref('')
const groupsError = ref('')
const actionError = ref('')
let timer: ReturnType<typeof setTimeout> | undefined
let closed = false
let loaded = false

const selectedGroup = computed(() => groups.value.find(group => group.id === selected.value))
const visibleGroups = computed(() => {
  const needle = search.value.trim().toLowerCase()
  return groups.value.filter(group => `${group.name} ${group.id}`.toLowerCase().includes(needle))
})
const connectionLabel = computed(() => {
  if (!status.value) return connectionError.value ? '连接状态不可用' : '正在检查连接…'
  if (status.value.connected && status.value.account?.uin !== '' && status.value.account?.online !== false) return 'QQ 已连接'
  if (status.value.running) return '等待 QQ 登录'
  return 'QQ 未连接'
})

async function poll() {
  try {
    const value = await fetchQQConnection()
    if (closed) return
    status.value = value
    connectionError.value = ''
    if (!loaded) {
      framework.value = value.frameworkSource || ''
      qq.value = value.qqPath || ''
      loaded = true
    }
  } catch (err) { connectionError.value = (err as Error).message }
  finally { if (!closed) timer = setTimeout(poll, 3000) }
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
    await napcatAction(path, body)
    status.value = await fetchQQConnection()
    connectionError.value = ''
  } catch (err) { actionError.value = (err as Error).message }
  finally { busy.value = '' }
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
onBeforeUnmount(() => { closed = true; clearTimeout(timer) })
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
          <p v-if="status?.account?.uin"><strong>{{ status.account.nick }}</strong> <span class="muted num">{{ status.account.uin }}</span></p>
          <p v-if="status?.message && status.message !== connectionLabel" class="muted">{{ status.message }}</p>
          <p v-if="connectionError" class="desk-alert" role="alert">{{ connectionError }}</p>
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
              <small v-if="status?.runtimeHome" class="muted" :title="status.runtimeHome">运行目录 {{ status.runtimeHome }}</small>
              <small v-if="status?.integrationVersion" class="muted">集成版本 {{ status.integrationVersion }}</small>
            </div>
          </details>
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
.acquire-workspace { display: grid; grid-template-columns: minmax(244px, 1fr) minmax(0, 2.4fr); align-items: start; gap: 18px; }
.connection-cap { display: grid; justify-items: start; gap: 8px; padding: 18px; border-radius: var(--radius) var(--radius) 0 0; color: var(--panel); background: var(--fg) var(--dot-grid) center / 10px 10px; --grid-ink: #ffffff20; }
.source-icon { display: grid; place-items: center; width: 40px; height: 40px; border: 1px solid #ffffff36; border-radius: var(--radius-sm); background: var(--fg); }
.connection-state { display: flex; align-items: center; gap: 7px; color: var(--rail-ink); padding: 2px 7px; border-radius: 4px; background: var(--fg); }
.connection-state::before { content: ''; width: 7px; height: 7px; border-radius: 50%; background: currentColor; }
.connection-state.online { color: #a9b4ff; }
.connection-content, .environment-fields, .group-content { display: grid; gap: 12px; padding: 16px; }
.connection-content details { border-top: 1px solid var(--border); padding-top: 10px; }
.environment-fields { padding: 10px 0 0; overflow-wrap: anywhere; }
.environment-fields small { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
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
