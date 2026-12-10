<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { analyzeWechat, archiveWechat, cancelWechat, cancelWechatConnect, clearWechatKeys,
  clearWechatPlaintext, connectWechat, inspectWechat, prepareWechat, previewWechat, wechatAccounts,
  wechatArchives, wechatConnectJob, wechatJob, wechatPlaintext } from '../api/wechat'
import type { WechatAccount, WechatArchive, WechatConnected, WechatConnectJob, WechatJob, WechatPreview,
  WechatPrepared, WechatSource } from '../api/wechat'
import AnalysisPrivacy from '../components/AnalysisPrivacy.vue'
import WechatRangeFields from '../components/WechatRangeFields.vue'
import WorkspaceIcon from '../components/WorkspaceIcon.vue'
import { historyDate } from '../api/napcat'
import { fetchProviders, type ProviderPrivacyLabels } from '../api/providers'
import { progressRoute } from '../lib/report-workflow'
import type { Privacy } from '../types/analysis'

const router = useRouter()
const manifest = ref('')
const accounts = ref<WechatAccount[]>([])
const clientVersion = ref('')
const folder = ref('')
const connectJobId = ref('')
const connectJob = ref<WechatConnectJob>()
const connected = ref<WechatConnected>()
const plaintext = ref({ bytes: 0, files: 0 })
const acknowledged = ref(localStorage.getItem('grouprecap.wechat-notice') === '1')
const source = ref<WechatSource>()
const group = ref('')
const end = ref(historyDate(Date.now() / 1000))
const start = ref(`${end.value.slice(0, 4)}-01-01`)
const coverage = ref<WechatPreview>()
const archives = ref<WechatArchive[]>([])
const selected = ref<WechatArchive>()
const job = ref<WechatJob>()
const jobId = ref('')
const busy = ref('')
const error = ref('')
const privacy = ref<Privacy>({ mode: 'private', hide: [] })
const privacyLabels = ref<ProviderPrivacyLabels>()
const active = computed(() => !!jobId.value && !job.value?.done)
const connecting = computed(() => !!connectJobId.value && !connectJob.value?.done)
const pendingKey = 'grouprecap.pending-wechat-archive'
const connectPendingKey = 'grouprecap.pending-wechat-connect'
let timer: number | undefined
let closed = false

const diagnosticLabels: Record<string, string> = {
  unknownSenders: '发送者无法识别', unknownTypes: '未知类型', systemMessages: '系统消息',
  decodeFailures: '正文解码异常', parseFailures: '正文结构解析异常', sourceParseFailures: '来源字段解析异常',
  quotes: '引用', forwards: '转发', unexpandedForwards: '未展开的转发层', mentions: '结构化 @',
}
const mediaLabels: Record<string, string> = { image: '图片', video: '视频', sticker: '表情', audio: '语音', file: '文件' }
const mediaStates: Record<string, string> = {
  original: '原件可读', thumbnail: '缩略图可读', metadataOnly: '仅元数据', sourceMissing: '缺少可用来源',
  decodeFailed: '读取或解码失败',
  unbound: '缺少范围内的消息关联',
}
const archiveStats = computed(() => selected.value ? [
  ['本次来源读取', selected.value.read], ['新增消息', selected.value.added],
  ['去重命中', selected.value.duplicates], ['同 ID 冲突', selected.value.conflicts],
  ['日期无法确定', selected.value.unplaced], ['范围内去重归档', selected.value.archived],
  ['范围内与本次来源一致', selected.value.matchedInRange], ['本次来源未核对的历史归档', selected.value.priorOnly],
  ['其中系统消息', selected.value.archivedSystem], ['其中无发送者的非系统消息', selected.value.excludedUnknownSender],
  ['默认分析排除', selected.value.excluded], ['默认分析纳入', selected.value.analyzed],
  ['稳定 ID 逐条回执', selected.value.stableIdReceipts],
  ['本范围可定位的引用', selected.value.quotesResolvedInRange], ['目标缺失或在范围外的引用', selected.value.quotesOutsideOrMissing],
] : [])

function diagnosticLabel(key: string) {
  if (key.startsWith('media.')) {
    const [, kind, state] = key.split('.')
    return `${mediaLabels[kind] || kind} · ${mediaStates[state] || state}`
  }
  return diagnosticLabels[key] || key
}
function period(archive: WechatArchive) {
  return `${historyDate(archive.dataset.startMs / 1000)} 至 ${historyDate(archive.dataset.endMs / 1000)}`
}
async function run(label: string, action: () => Promise<void>) {
  error.value = ''
  busy.value = label
  try { await action() }
  catch (err) { error.value = (err as Error).message }
  finally { busy.value = '' }
}
async function refreshArchives() {
  archives.value = (await wechatArchives()).archives
}
function setPending(id: string) {
  if (id) sessionStorage.setItem(pendingKey, id)
  else sessionStorage.removeItem(pendingKey)
}
async function poll() {
  try {
    job.value = await wechatJob(jobId.value)
    if (closed) return
    if (job.value.done) {
      setPending('')
      if (job.value.result) {
        selected.value = job.value.result
        await refreshArchives()
      }
      if (job.value.error) error.value = job.value.error
    } else timer = window.setTimeout(poll, 700)
  } catch (err) {
    if (closed) return
    error.value = (err as Error).message
    jobId.value = ''
    setPending('')
  }
}
const inspect = () => run('inspect', async () => {
  source.value = await inspectWechat(manifest.value)
  prepared.value = undefined
  group.value = source.value.groups.length === 1 ? source.value.groups[0].id : ''
})
async function refreshPlaintext() {
  plaintext.value = await wechatPlaintext()
}
const stage = ref<'connect' | 'prepare'>('connect')
async function pollConnect() {
  try {
    connectJob.value = await wechatConnectJob(connectJobId.value)
    if (closed) return
    if (connectJob.value.done) {
      sessionStorage.removeItem(connectPendingKey)
      connectJobId.value = ''
      const result = connectJob.value.result
      if (stage.value === 'connect' && result && 'groups' in result) {
        connected.value = result as WechatConnected
        group.value = result.groups.length === 1 ? result.groups[0].id : ''
      } else if (stage.value === 'prepare' && result && 'manifest' in result) {
        const info = result as WechatPrepared
        manifest.value = info.manifest
        prepared.value = info
        await run('inspect', async () => {
          source.value = await inspectWechat(manifest.value)
        })
      }
      await refreshPlaintext()
      if (connectJob.value.error) error.value = connectJob.value.error
    } else timer = window.setTimeout(pollConnect, 700)
  } catch (err) {
    if (closed) return
    error.value = (err as Error).message
    connectJobId.value = ''
    sessionStorage.removeItem(connectPendingKey)
  }
}
const connect = () => run('connect', async () => {
  stage.value = 'connect'
  connected.value = undefined
  source.value = undefined
  coverage.value = undefined
  prepared.value = undefined
  connectJob.value = undefined
  connectJobId.value = (await connectWechat(folder.value.trim() || undefined)).jobId
  sessionStorage.setItem(connectPendingKey, connectJobId.value)
  void pollConnect()
})
const prepared = ref<WechatPrepared>()
const prepare = () => run('prepare', async () => {
  if (!connected.value || !group.value || !start.value || !end.value || start.value > end.value) return
  stage.value = 'prepare'
  source.value = undefined
  coverage.value = undefined
  prepared.value = undefined
  connectJob.value = undefined
  connectJobId.value = (await prepareWechat(group.value, start.value, end.value)).jobId
  sessionStorage.setItem(connectPendingKey, connectJobId.value)
  void pollConnect()
})
const clearPlaintext = () => run('clearPlaintext', async () => {
  await clearWechatPlaintext()
  await refreshPlaintext()
})
const forgetKeys = () => run('forgetKeys', async () => {
  await clearWechatKeys()
})
const acknowledge = () => {
  acknowledged.value = true
  localStorage.setItem('grouprecap.wechat-notice', '1')
}
const cancelConnect = () => run('cancelConnect', async () => {
  connectJob.value = await cancelWechatConnect(connectJobId.value)
})
const preview = () => run('preview', async () => {
  if (source.value) coverage.value = await previewWechat(source.value.sourceToken, group.value, start.value, end.value)
})
const archive = () => run('archive', async () => {
  if (!coverage.value) return
  jobId.value = (await archiveWechat(coverage.value.previewToken)).jobId
  job.value = undefined
  setPending(jobId.value)
  void poll()
})
const cancel = () => run('cancel', async () => { job.value = await cancelWechat(jobId.value) })
const analyze = () => run('analyze', async () => {
  if (!selected.value) return
  const { analysisId } = await analyzeWechat(selected.value.dataset, privacy.value)
  await router.push(progressRoute(analysisId, 'wechat'))
})
watch([group, start, end], () => { coverage.value = undefined })
onMounted(() => {
  void run('load', async () => {
    try {
      const meta = await fetchProviders()
      privacyLabels.value = meta.providers.find(item => item.id === 'wechat')?.privacyLabels
    } catch { /* fallback to defaults */ }
    const found = await wechatAccounts()
    accounts.value = found.accounts
    clientVersion.value = found.version
    if (found.accounts.length) folder.value = found.accounts[0].folder
    await refreshArchives()
    await refreshPlaintext()
  })
  jobId.value = sessionStorage.getItem(pendingKey) || ''
  if (jobId.value) void poll()
  connectJobId.value = sessionStorage.getItem(connectPendingKey) || ''
  if (connectJobId.value) void pollConnect()
})
onBeforeUnmount(() => { closed = true; clearTimeout(timer) })
</script>

<template>
  <section class="desk-page wechat-page">
    <header class="desk-heading">
      <div class="desk-title"><span class="desk-glyph"><WorkspaceIcon name="connection" :size="22" /></span><h1>从微信获取聊天记录</h1></div>
      <RouterLink class="btn" :to="{ name: 'history' }">返回聊天记录</RouterLink>
    </header>
    <p v-if="error" role="alert" class="desk-alert">{{ error }}</p>
    <div class="wechat-layout">
      <section class="card wechat-panel" aria-labelledby="wechat-source">
        <h2 id="wechat-source">从运行中的微信读取</h2>
        <section v-if="!acknowledged" class="wechat-notice" aria-labelledby="wechat-notice-title">
          <h3 id="wechat-notice-title">开始前请知悉</h3>
          <ul>
            <li>GroupRecap 只读取<strong>本机已登录微信</strong>的本地数据库，不注入、不修改客户端，也不上传任何数据。请勿用于他人设备或他人账号。</li>
            <li>首次读取数据库密钥需要<strong>只读访问微信进程内存</strong>（随后会通过 Windows DPAPI 加密缓存在本机，避免重复扫描）。内存扫描可能触发安全软件提醒，或与登录环境异常叠加引起微信安全验证；如需零接触运行中客户端，可使用下方「已有快照清单」离线入口。</li>
            <li>只提取<strong>所选群聊、所选日期范围</strong>的消息，其余群和范围之外的数据不会落到磁盘，应用退出时自动清理明文副本。</li>
            <li>生成报告后若选择获取表情包，会按需串行向腾讯服务器请求原图（默认「仅群聊」档仅取少量配图，也可选「不获取」做到全程零联网）。</li>
          </ul>
          <button class="btn btn-primary" type="button" @click="acknowledge">我已知悉</button>
        </section>
        <template v-else>
          <p class="muted">先读取群列表，此时不解密任何聊天记录。选定群聊和日期范围后，只提取该群在该范围内的数据。</p>
          <form @submit.prevent="connect">
            <label v-if="accounts.length" class="field">已登录账号
              <select v-model="folder" class="input" :disabled="connecting || active || !!busy">
                <option v-for="item in accounts" :key="item.folder" :value="item.folder">{{ item.wxid }}</option>
              </select>
            </label>
            <label v-else class="field">微信数据目录<input v-model="folder" class="input" placeholder="D:\xwechat_files" :disabled="connecting || active || !!busy" /></label>
            <p v-if="clientVersion" class="muted">本机微信 {{ clientVersion }}</p>
            <button class="btn btn-primary" type="submit" :disabled="connecting || active || !!busy">{{ busy === 'connect' ? '正在连接…' : '连接微信并读取群列表' }}</button>
          </form>
          <section v-if="connecting || connectJob" class="wechat-step" aria-label="读取进度">
            <p role="status">{{ connectJob?.cancelled ? '已取消。' : connectJob?.message || '正在连接微信…' }}</p>
            <progress :value="connectJob?.progress" max="1" aria-label="读取进度" />
            <button v-if="connecting" class="btn btn-sm" :disabled="!!busy || connectJob?.cancelling" @click="cancelConnect">{{ connectJob?.cancelling ? '正在取消…' : '取消' }}</button>
          </section>
          <form v-if="connected" @submit.prevent="prepare">
            <p class="muted">微信 {{ connected.wechatVersion }} · 共 {{ connected.groups.length }} 个群聊</p>
            <label class="field">选择群聊
              <select v-model="group" class="input" :disabled="connecting || active || !!busy" required>
                <option value="" disabled>请选择群聊</option>
                <option v-for="item in connected.groups" :key="item.id" :value="item.id">{{ item.name }}</option>
              </select>
            </label>
            <WechatRangeFields v-model:start="start" v-model:end="end" :disabled="connecting || active || !!busy"
              hint="只提取这个范围内的消息，范围之外的本群记录不会落到磁盘。" />
            <button class="btn" type="submit" :disabled="connecting || active || !!busy || !group || !start || !end || start > end">{{ busy === 'prepare' ? '正在提取…' : '提取该群数据' }}</button>
          </form>
          <p v-if="prepared && source" class="muted">已提取 {{ prepared.decryptedShards }} 个分片、{{ prepared.avatars }} 个头像。只保留 {{ start }} 至 {{ end }} 的本群消息。</p>
          <section v-if="plaintext.files" class="wechat-step" aria-labelledby="wechat-plaintext">
            <h3 id="wechat-plaintext">本机明文副本</h3>
            <p class="muted">{{ plaintext.files }} 个文件 · {{ (plaintext.bytes / 1048576).toFixed(1) }} MiB。归档完成后可以删除；已归档的记录不受影响。</p>
            <button class="btn btn-sm" :disabled="!!busy || active" @click="clearPlaintext">{{ busy === 'clearPlaintext' ? '正在删除…' : '删除明文副本' }}</button>
          </section>
          <section class="wechat-step" aria-labelledby="wechat-keys">
            <h3 id="wechat-keys">数据库密钥</h3>
            <p class="muted">密钥用 Windows 凭据加密后保存在本机，只有当前登录用户能读取。换机器或重装系统后会自动重新获取。</p>
            <button class="btn btn-sm" :disabled="!!busy || active || connecting" @click="forgetKeys">{{ busy === 'forgetKeys' ? '正在清除…' : '清除已保存的密钥' }}</button>
          </section>
        </template>
        <h2 id="wechat-manual">或使用已有快照清单</h2>
        <p class="muted">选择已授权、可读的本地 SQLite 消息分片清单。清单和分片以只读方式打开。</p>
        <form @submit.prevent="inspect">
          <label class="field">快照清单路径<input v-model="manifest" class="input" placeholder="C:\…\wechat-snapshot.json" :disabled="active || !!busy" required /></label>
          <button class="btn" type="submit" :disabled="active || !!busy || !manifest.trim()">{{ busy === 'inspect' ? '正在读取…' : '读取群列表' }}</button>
        </form>
        <form v-if="source" @submit.prevent="preview">
          <p class="muted">清单声明微信 {{ source.wechatVersion }} · {{ source.shardCount }} 个分片</p>
          <p v-if="source.groups.length > 1" class="muted">该清单包含 {{ source.groups.length }} 个群聊。</p>
          <label v-if="source.groups.length > 1" class="field">选择群聊
            <select v-model="group" class="input" :disabled="active || !!busy" required>
              <option value="" disabled>请选择群聊</option>
              <option v-for="item in source.groups" :key="item.id" :value="item.id">{{ item.name }}</option>
            </select>
          </label>
          <WechatRangeFields v-model:start="start" v-model:end="end" :disabled="active || !!busy"
            :hint="prepared ? `明文副本只覆盖 ${start} 至 ${end}，超出这个范围需要重新提取。` : ''" />
          <button class="btn" type="submit" :disabled="active || !!busy || !group || !start || !end || start > end">{{ busy === 'preview' ? '正在预览…' : '预览覆盖情况' }}</button>
        </form>
        <section v-if="coverage" aria-labelledby="wechat-coverage" class="wechat-step">
          <h3 id="wechat-coverage">覆盖预览</h3>
          <dl class="counts">
            <div><dt>可读记录</dt><dd>{{ coverage.read }}</dd></div>
            <div><dt>含服务端 ID</dt><dd>{{ coverage.stableIds }}</dd></div>
            <div><dt>可读群分片</dt><dd>{{ coverage.readableShards }}</dd></div>
            <div><dt>无本群表的分片</dt><dd>{{ coverage.absentShards }}</dd></div>
            <div v-if="coverage.unplaced"><dt>日期无法确定</dt><dd>{{ coverage.unplaced }}</dd></div>
            <div v-for="(count, key) in coverage.diagnostics" v-show="count" :key="key"><dt>{{ diagnosticLabel(key) }}</dt><dd>{{ count }}</dd></div>
            <div v-for="(count, key) in coverage.attachments" :key="key"><dt>授权附件 · {{ mediaStates[key] }}</dt><dd>{{ count }}</dd></div>
            <div v-for="(count, key) in coverage.avatars" :key="key"><dt>授权头像 · {{ mediaStates[key] }}</dt><dd>{{ count }}</dd></div>
          </dl>
          <p v-if="coverage.first !== null && coverage.last !== null" class="muted">来源实际日期 {{ historyDate(coverage.first) }} 至 {{ historyDate(coverage.last) }}</p>
          <p class="muted">覆盖情况以清单列出的分片为准。确认后，原始记录和归一化结果存入本机。</p>
          <button class="btn btn-primary" :disabled="active || !!busy || !coverage.read" @click="archive">确认本地归档</button>
        </section>
        <section v-if="job || active" class="wechat-step" aria-label="归档进度">
          <p role="status">{{ job?.cancelled ? '已取消。重新归档会复用已提交的记录。' : job?.message || '准备归档…' }}</p>
          <progress :value="job?.progress" max="1" aria-label="归档进度" />
          <button v-if="active" class="btn btn-sm" :disabled="!!busy || job?.cancelling" @click="cancel">{{ job?.cancelling ? '正在取消…' : '取消归档' }}</button>
        </section>
      </section>
      <section class="card wechat-panel" aria-labelledby="wechat-archives">
        <h2 id="wechat-archives">微信归档</h2>
        <p v-if="!archives.length && !selected" class="muted">完成本地归档后，可在这里核对记录并生成报告。</p>
        <div v-if="archives.length" class="archive-list" role="group" aria-label="已完成的微信归档">
          <button v-for="entry in archives" :key="entry.dataset.datasetId" class="btn"
            :aria-pressed="entry.dataset.datasetId === selected?.dataset.datasetId" @click="selected = entry">
            {{ entry.groupName }} · {{ period(entry) }}
          </button>
        </div>
        <section v-if="selected" class="wechat-step" aria-labelledby="wechat-reconciliation">
          <h3 id="wechat-reconciliation">归档对账</h3>
          <p class="muted">{{ selected.groupName }} · {{ period(selected) }} · 清单声明微信 {{ selected.wechatVersion }}</p>
          <dl class="counts">
            <div v-for="[label, count] in archiveStats" :key="label"><dt>{{ label }}</dt><dd>{{ count }}</dd></div>
            <div v-for="(count, key) in selected.attachments" :key="key"><dt>授权附件 · {{ mediaStates[key] }}</dt><dd>{{ count }}</dd></div>
            <div v-for="(count, key) in selected.avatars" :key="key"><dt>授权头像 · {{ mediaStates[key] }}</dt><dd>{{ count }}</dd></div>
          </dl>
          <p class="muted">范围内归档数包含此前保存的记录。冲突原文保存在本机，分析沿用首次归档版本。</p>
          <AnalysisPrivacy v-model="privacy" :disabled="!!busy" :labels="privacyLabels" />
          <button class="btn btn-primary" :disabled="!!busy || !selected.archived" @click="analyze">生成分析</button>
        </section>
      </section>
    </div>
  </section>
</template>

<style scoped>
.wechat-layout { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 20px; align-items: start; }
.wechat-panel { padding: 24px; min-width: 0; }
.wechat-panel h2, .wechat-panel h3 { margin: 0; }
.wechat-panel form, .wechat-step { display: grid; gap: 12px; margin-top: 16px; }
.wechat-panel :is(form, .wechat-step) > .btn { justify-self: start; }
.wechat-step { border-top: 1px solid var(--border); padding-top: 16px; }
.wechat-step p, form p { margin: 0; }
.counts { display: grid; grid-template-columns: repeat(auto-fit, minmax(110px, 1fr)); gap: 8px 16px; margin: 0; }
.counts dt { color: var(--muted); font-size: var(--text-small); }
.counts dd { margin: 0; font-size: 1.2rem; font-variant-numeric: tabular-nums; }
.archive-list { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
.archive-list button { white-space: normal; text-align: left; }
.archive-list button[aria-pressed='true'] { border-color: var(--accent); }
.wechat-notice { display: grid; gap: 12px; margin-top: 16px; padding: 16px; border: 1px solid var(--border); border-radius: 8px; }
.wechat-notice h3 { margin: 0; font-size: var(--text-body); }
.wechat-notice ul { margin: 0; padding-left: 20px; display: grid; gap: 6px; }
.wechat-notice .btn { justify-self: start; }
@media (max-width: 950px) { .wechat-layout { grid-template-columns: 1fr; } }
</style>
