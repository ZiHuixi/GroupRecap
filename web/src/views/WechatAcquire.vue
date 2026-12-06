<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { analyzeWechat, archiveWechat, cancelWechat, inspectWechat, previewWechat, wechatArchives, wechatJob } from '../api/wechat'
import type { WechatArchive, WechatJob, WechatPreview, WechatSource } from '../api/wechat'
import AnalysisPrivacy from '../components/AnalysisPrivacy.vue'
import WorkspaceIcon from '../components/WorkspaceIcon.vue'
import { historyDate } from '../api/napcat'
import { progressRoute } from '../lib/report-workflow'
import type { Privacy } from '../types/analysis'

const router = useRouter()
const manifest = ref('')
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
const active = computed(() => !!jobId.value && !job.value?.done)
const pendingKey = 'grouprecap.pending-wechat-archive'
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
  group.value = source.value.groups.length === 1 ? source.value.groups[0].id : ''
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
watch(manifest, () => { source.value = undefined; group.value = ''; coverage.value = undefined })
watch([group, start, end], () => { coverage.value = undefined })
onMounted(() => {
  void run('load', refreshArchives)
  jobId.value = sessionStorage.getItem(pendingKey) || ''
  if (jobId.value) void poll()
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
        <h2 id="wechat-source">Windows 微信 4.x 快照</h2>
        <p class="muted">选择已授权、可读的本地 SQLite 消息分片清单。清单和分片以只读方式打开。微信客户端和官方备份暂未接入。</p>
        <form @submit.prevent="inspect">
          <label class="field">快照清单路径<input v-model="manifest" class="input" placeholder="C:\…\wechat-snapshot.json" :disabled="active || !!busy" required /></label>
          <button class="btn" type="submit" :disabled="active || !!busy || !manifest.trim()">{{ busy === 'inspect' ? '正在读取…' : '读取群列表' }}</button>
        </form>
        <form v-if="source" @submit.prevent="preview">
          <p class="muted">清单声明微信 {{ source.wechatVersion }} · {{ source.shardCount }} 个分片</p>
          <label class="field">选择群聊
            <select v-model="group" class="input" :disabled="active || !!busy" required>
              <option value="" disabled>请选择群聊</option>
              <option v-for="item in source.groups" :key="item.id" :value="item.id">{{ item.name }}</option>
            </select>
          </label>
          <fieldset class="date-fields" :disabled="active || !!busy">
            <legend>获取范围（北京时间）</legend>
            <label class="field">开始日期<input v-model="start" class="input" type="date" required /></label>
            <label class="field">结束日期<input v-model="end" class="input" type="date" required /></label>
          </fieldset>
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
          <AnalysisPrivacy v-model="privacy" :disabled="!!busy" wechat />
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
@media (max-width: 950px) { .wechat-layout { grid-template-columns: 1fr; } }
</style>
