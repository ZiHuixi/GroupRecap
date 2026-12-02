<script setup lang="ts">
import WorkspaceIcon from '../WorkspaceIcon.vue'
import { computed, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { requestJSON } from '../../api/http'
import { napcatAction } from '../../api/napcat'
import { duration } from '../../lib/format'
import type { Plan } from '../../types'
const props = defineProps<{reportId:string; template:string; plan:Plan}>()
const emit = defineEmits<{(e:'close'):void; (e:'updated'):void}>()
type Options = {personalTop:number; edge:number}
type Choice = {personalTop:number; distinct:number; selectedCount:number; knownBytes:number; estimatedBytes:number;
  unknown:number; coveredMembers:number; fits:boolean}
type MediaConnection = {state:'unprepared'|'stopped'|'starting'|'login'|'wrongAccount'|'busy'|'ready'; message:string}
type MediaProgress = {total:number; processed:number; ready:number; failed:number;
  phaseTotal:number; phaseCompleted:number; phaseRemainingSeconds:number|null}
type MediaJob = {message:string; done:boolean; error?:string; cancelling?:boolean; elapsedSeconds?:number; mediaProgress?:MediaProgress}
type Manifest = {activeJob:string|null; options:Options; recommendedPersonalTop:number; requestedDistinct:number; selected:string[];
  groupDistinct:number; personalMembers:number; affectedMembers:number; omitted:number; ready:number; readyMembers:number; bytes:number; capacityExcluded:number;
  capacity:{bytes:number; files:number; fileBytes:number; baseline:{deployedBytes:number; zipBytes:number; fileCount:number}};
  choices:Choice[];
  resources:{key:string;status:string;bytes?:number;animated?:boolean;evidence?:string;reason?:string;failed?:boolean}[]}
const manifest = ref<Manifest|null>(null), options = ref<Options>({personalTop:10, edge:256})
const error = ref(''), busy = ref(false), fetching = ref(false), status = ref(''), jobId = ref('')
const resourceFilter = ref<'all'|'ready'|'missing'>('all')
const resourcePageSize = 100
const resourceLimit = ref(resourcePageSize)
const visibleResources = computed(() => (manifest.value?.resources ?? []).filter(row =>
  resourceFilter.value === 'all' || (row.status === 'ready') === (resourceFilter.value === 'ready')
))
const recommended = computed(() => manifest.value?.choices.find(choice => choice.personalTop === manifest.value?.recommendedPersonalTop))
const active = ref<MediaJob>(), cancelling = ref(false)
const qq = ref<MediaConnection>(), startingQQ = ref(false), qqError = ref('')
const qqStatusError = ref(false)
let timer: ReturnType<typeof setTimeout>|undefined, disposed = false
let connectionTimer: ReturnType<typeof setTimeout>|undefined
let connectionCheck = 0
const mediaPath = () => '/analysis/'+props.reportId+'/media'
const usesNapCat = computed(() => !!manifest.value?.resources.length)
const localOnly = computed(() => qq.value && qq.value.state !== 'ready' && qq.value.state !== 'busy')
const progress = computed(() => active.value?.mediaProgress)
const failures = computed(() => {
  const counts = new Map<string, number>()
  for (const row of manifest.value?.resources ?? []) {
    if (!row.failed) continue
    const reason = row.reason || '获取失败，可重试'
    counts.set(reason, (counts.get(reason) ?? 0) + 1)
  }
  return [...counts].sort((a, b) => b[1] - a[1])
})
const failedCount = computed(() => failures.value.reduce((total, [, count]) => total + count, 0))
const post = (path:string, body:unknown) => requestJSON<any>(path, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
function context() { return {template:props.template,plan:props.plan} }
async function refresh() {
  busy.value = true; error.value = ''
  try { manifest.value = await post('/analysis/'+props.reportId+'/media/manifest', context()); options.value = {...manifest.value!.options}; if(manifest.value!.activeJob && !fetching.value) { jobId.value=manifest.value!.activeJob;fetching.value=true;void poll() } }
  catch(e) { error.value = e instanceof Error ? e.message : String(e) } finally { busy.value = false }
}
async function apply(recommend = false) {
  if(recommend && manifest.value) {
    options.value = {...manifest.value.options, personalTop: manifest.value.recommendedPersonalTop}
  }
  busy.value = true; error.value = ''
  try {
    await requestJSON('/analysis/'+props.reportId+'/media/options',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(options.value)})
    emit('updated')
    await refresh()
  } catch(e) { error.value = e instanceof Error ? e.message : String(e) } finally { busy.value = false }
}
async function poll() {
  try {
    const job = await requestJSON<MediaJob>('/media/jobs/'+jobId.value)
    if(disposed)return
    active.value = job
    status.value = job.message
    if (job.done) {
      emit('updated')
      await refresh()
      if (job.error) error.value = job.error
      cancelling.value = false
      fetching.value = false
    } else timer = setTimeout(poll, 1000)
  } catch(e) { if(!disposed){ fetching.value=false;cancelling.value=false;error.value=String(e) } }
}
async function pollConnection() {
  if (disposed || !usesNapCat.value || startingQQ.value) return
  const check = ++connectionCheck
  try {
    const current = await requestJSON<MediaConnection>(mediaPath()+'/connection')
    if (!disposed && check === connectionCheck) {
      qq.value = current
      qqStatusError.value = false
    }
  } catch {
    if (!disposed && check === connectionCheck) {
      qq.value = undefined
      qqStatusError.value = true
    }
  } finally {
    if (!disposed && check === connectionCheck) connectionTimer = setTimeout(pollConnection, 3000)
  }
}
async function startQQ() {
  clearTimeout(connectionTimer)
  connectionCheck++
  startingQQ.value = true
  qqError.value = ''
  try { await napcatAction('/start') }
  catch (e) { if (!disposed) qqError.value = e instanceof Error ? e.message : String(e) }
  finally { startingQQ.value = false; void pollConnection() }
}
async function fetchImages() {
  if(!manifest.value)return
  error.value = ''; status.value = ''; active.value = undefined; fetching.value = true
  try { const job = await post('/analysis/'+props.reportId+'/media/fetch',{...context(),keys:manifest.value.selected});jobId.value=job.jobId;await poll() }
  catch(e) { fetching.value=false;error.value=e instanceof Error?e.message:String(e) }
}
async function cancel() {
  cancelling.value = true
  try { await post('/media/jobs/'+jobId.value+'/cancel',{}) }
  catch(e) { cancelling.value = false; error.value = e instanceof Error ? e.message : String(e) }
}
function downloadList() {
  if(!manifest.value)return
  const url=URL.createObjectURL(new Blob([JSON.stringify({analysisId:props.reportId,...manifest.value},null,2)],{type:'application/json'}))
  const a=document.createElement('a');a.href=url;a.download='report-media-manifest.json';a.click();URL.revokeObjectURL(url)
}
watch(usesNapCat, (enabled) => {
  clearTimeout(connectionTimer)
  connectionCheck++
  qq.value = undefined
  qqError.value = ''
  qqStatusError.value = false
  if (enabled) void pollConnection()
})
watch(resourceFilter, () => { resourceLimit.value = resourcePageSize })
onMounted(refresh)
defineExpose({ running: fetching })
onBeforeUnmount(()=>{disposed=true;clearTimeout(timer);clearTimeout(connectionTimer)})
const mb=(bytes=0)=>(bytes/1000000).toFixed(2)+' MB'
</script>
<template>
  <section class="media-panel" aria-labelledby="media-title">
      <header><div class="desk-title"><span class="desk-glyph"><WorkspaceIcon name="media" :size="22" /></span><h1 id="media-title">报告素材</h1></div><button class="btn btn-sm" :disabled="fetching" @click="emit('close')">返回版式编辑</button></header>
      <div class="media-body">
        <div v-if="error" class="warn" role="alert">{{error}}</div><p v-if="busy" role="status">正在测量站点并计算素材需求…</p>
        <template v-if="manifest">
          <dl class="desk-overview">
            <div><dt>去重后需要</dt><dd>{{ manifest.requestedDistinct }} <small>张</small></dd></div>
            <div><dt>纳入本次清单</dt><dd>{{ manifest.selected.length }} <small>张</small></dd></div>
            <div><dt>已经获取</dt><dd>{{ manifest.ready }} <small>张 · {{ mb(manifest.bytes) }}</small></dd></div>
            <div><dt>个人页推荐</dt><dd>{{ manifest.recommendedPersonalTop }} <small>张 / 人</small></dd></div>
            <div><dt>本报告素材容量上限</dt><dd>{{ mb(manifest.capacity.bytes) }}</dd></div>
          </dl>
          <section class="media-acquire" aria-label="获取素材">
          <div v-if="usesNapCat" class="desk-note media-connection">
            <WorkspaceIcon name="connection" :size="17" />
            <div role="status">
              <strong>{{ startingQQ ? '正在启动 NapCat…' : qq?.message || (qqStatusError ? '暂时无法读取 NapCat 状态' : '正在检查 NapCat 连接') }}</strong>
              <p v-if="localOnly" class="muted">仍可获取本地素材和能校验的腾讯原图。连接原 QQ 账号后，可重试其余图片。</p>
            </div>
            <button v-if="startingQQ || qq?.state === 'stopped'" class="btn btn-sm" :disabled="startingQQ" @click="startQQ()">启动连接</button>
            <RouterLink v-else-if="qq?.state === 'unprepared'" class="btn btn-sm" :to="{name:'new'}">前往 QQ 连接设置</RouterLink>
          </div>
          <p v-if="qqError" class="warn" role="alert">{{qqError}}</p>
          <div class="media-actions"><button class="btn btn-primary" :disabled="busy||fetching||!manifest.resources.length" @click="fetchImages()">{{fetching?'正在获取…':manifest.ready || failedCount ? '获取缺失图片' : '获取素材'}}</button><button v-if="fetching" class="btn" :disabled="cancelling||active?.cancelling||!jobId" @click="cancel()">停止</button><button class="btn" @click="downloadList()">下载需求清单</button><button class="btn" :disabled="busy||fetching" @click="refresh()">刷新清单</button></div>
          <section v-if="fetching" class="media-progress" aria-label="素材获取进度">
            <div class="media-progress-line" role="status">
              <strong>{{ cancelling || active?.cancelling ? '正在停止获取…' : status || '正在准备获取…' }}</strong>
              <span v-if="progress?.phaseTotal">{{ progress.phaseCompleted }} / {{ progress.phaseTotal }} 张</span>
            </div>
            <progress aria-label="已处理素材" :max="progress?.total || manifest.selected.length || 1" :value="progress?.processed" />
            <div class="media-progress-line muted">
              <span v-if="progress">已处理 {{ progress.processed }} / {{ progress.total }} 张 · 成功 {{ progress.ready }} 张 · 失败 {{ progress.failed }} 张</span>
              <span v-if="progress?.phaseRemainingSeconds != null">本阶段预计剩余 {{ duration(progress.phaseRemainingSeconds) }}</span>
              <span v-else-if="progress?.phaseTotal && progress.phaseCompleted < progress.phaseTotal">正在估算剩余时间</span>
              <span v-if="active?.elapsedSeconds != null">已用 {{ duration(active.elapsedSeconds) }}</span>
            </div>
          </section>
          <p v-else-if="status" role="status">{{ status }}</p>
          <section v-if="!fetching && failedCount" class="warn media-failures" aria-labelledby="media-failures-title">
            <strong id="media-failures-title">{{ failedCount }} 张获取失败</strong>
            <ul><li v-for="[reason, count] in failures" :key="reason">{{ count }} 张 · {{ reason }}</li></ul>
          </section>
          </section>
          <details class="desk-details media-settings">
            <summary>素材设置</summary>
          <div class="media-options">
            <label>每人最多几张<input v-model.number="options.personalTop" class="input" type="number" min="0" max="10" :disabled="fetching" /></label>
            <label>压缩长边<select v-model.number="options.edge" class="select" :disabled="fetching"><option :value="128">128 px</option><option :value="192">192 px</option><option :value="256">256 px</option><option :value="384">384 px</option><option :value="512">512 px</option></select></label>
            <button class="btn" :disabled="busy||fetching" @click="apply()">应用并重算</button><button class="btn" :disabled="busy||fetching||options.edge!==manifest.options.edge" @click="apply(true)">采用推荐数量</button>
          </div>
          <details class="desk-details">
            <summary>图片分配与容量</summary>
            <p class="muted tiny">群聊需要 {{ manifest.groupDistinct }} 张，{{ manifest.personalMembers }} 人有个人页图片候选。优先分配群聊图片，再按个人榜单名次分配。共用图片只计一次。</p>
            <p v-if="recommended" class="muted tiny">推荐共纳入 {{ recommended.selectedCount }} 张，覆盖 {{ recommended.coveredMembers }} / {{ manifest.personalMembers }} 人。已测 {{ mb(recommended.knownBytes) }}<template v-if="recommended.unknown">，{{ recommended.unknown }} 张大小待确认，预计合计 {{ mb(recommended.estimatedBytes) }}</template>。当前已获取并可纳入的图片覆盖 {{ manifest.readyMembers }} 人。</p>
            <div class="media-choices"><span v-for="choice in manifest.choices" :key="choice.personalTop">每人 {{ choice.personalTop }} 张：可纳入 {{ choice.selectedCount }} / {{ choice.distinct }} 张 · 覆盖 {{ choice.coveredMembers }} 人 · {{ choice.unknown ? '约 ' : '' }}{{ mb(choice.estimatedBytes) }}</span></div>
            <p class="muted tiny">其余站点文件实测 {{ mb(manifest.capacity.baseline.deployedBytes) }}，ZIP {{ mb(manifest.capacity.baseline.zipBytes) }}，共 {{ manifest.capacity.baseline.fileCount }} 个文件（头像使用本机缓存）。按导出设置还可增加最多 {{ manifest.capacity.files }} 个独立素材文件，单文件最多 {{ mb(manifest.capacity.fileBytes) }}。导出按最终文件重新校验。</p>
          </details>
          <p v-if="manifest.omitted" class="warn">按当前容量和估算，{{manifest.omitted}} 张图片暂未纳入，涉及 {{manifest.affectedMembers}} 位成员的个人页。</p>
          <p v-if="manifest.capacityExcluded" class="warn">按已获取图片的实际体积，{{ manifest.capacityExcluded }} 张无法纳入当前报告。</p>
          </details>
          <section v-if="manifest.resources.length" class="media-library" aria-labelledby="media-library-title">
            <div class="media-library-head">
              <h2 id="media-library-title">素材清单 <small class="muted num">{{ visibleResources.length }} / {{ manifest.resources.length }}</small></h2>
              <select v-model="resourceFilter" class="select" aria-label="筛选素材状态">
                <option value="all">全部状态</option><option value="ready">已获取</option><option value="missing">待获取、失败或未纳入</option>
              </select>
            </div>
            <p v-if="!visibleResources.length" class="desk-state">该状态下暂无素材。</p>
          <div class="media-grid"><article v-for="row in visibleResources.slice(0, resourceLimit)" :key="row.key">
            <img v-if="row.status==='ready'" :src="'/api/analysis/'+reportId+'/media/image/'+encodeURIComponent(row.key)" alt="已获取的报告素材" loading="lazy" /><div v-else class="media-missing">{{ row.status==='excluded' ? '未纳入' : row.failed ? '获取失败' : '待获取' }}</div>
            <code :title="row.key">{{row.key.slice(0,12)}}</code><small>{{row.status==='ready'?(row.animated?'动图':'静态图')+' · '+mb(row.bytes):row.reason||'未获取'}}</small>
          </article></div>
          <button v-if="visibleResources.length > resourceLimit" class="btn" @click="resourceLimit += resourcePageSize">显示更多素材</button>
          </section>
          <p v-if="!manifest.resources.length" class="desk-state">{{ manifest.requestedDistinct ? '当前容量不足以纳入候选素材。' : '这个版式无需获取表情包图片。' }}</p>
        </template>
      </div>
    </section>
</template>
<style scoped>
.media-panel { width: min(100%, 1120px); min-height: 0; margin-inline: auto; display: flex; flex-direction: column; background: var(--panel); border: 1px solid var(--border); border-radius: var(--radius); }
header { display: flex; justify-content: space-between; align-items: center; padding: 18px 24px; border-bottom: 1px solid var(--border); }
header h1 { font-size: var(--text-section); }
.media-body { display: grid; gap: 14px; padding: 20px 24px 24px; overflow: auto; }
.media-options, .media-actions { display: flex; gap: 10px; align-items: end; flex-wrap: wrap; }
.media-progress { display: grid; gap: 8px; padding: 12px; border: 1px solid var(--border); border-radius: var(--radius); }
.media-progress-line { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 5px 14px; }
.media-progress progress { width: 100%; height: 12px; accent-color: var(--accent); }
.media-failures ul { margin: 6px 0 0; padding-left: 20px; }
.media-connection { flex-wrap: wrap; }
.media-connection p { margin: 3px 0 0; }
.media-options label { display: grid; gap: 6px; }
.media-options input { width: 100px; }
.media-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(145px, 1fr)); gap: 12px; }
.media-grid:empty { display: none; }
.media-grid article { display: grid; gap: 6px; padding: 12px; background: var(--panel-2); border: 1px solid var(--border); border-radius: var(--radius); }
.media-grid img, .media-missing { height: 115px; width: 100%; object-fit: contain; }
.media-missing { display: grid; place-items: center; color: var(--muted); }
.media-grid small { color: var(--muted); }
.media-grid code { overflow: hidden; }
.media-choices { display: flex; flex-wrap: wrap; gap: 8px 14px; padding: 12px 0; }
.media-body { align-content: start; }
.media-acquire, .media-library { display: grid; gap: 12px; min-width: 0; }
.media-acquire { padding: 14px; border: 1px solid var(--border); border-radius: var(--radius); }
.media-acquire:empty { display: none; }
.media-acquire > p { margin: 0; }
.media-actions { align-items: center; }
.media-settings { margin: 0; }
.media-settings > summary { margin-bottom: 0; }
.media-settings[open] > summary { margin-bottom: 14px; }
.media-settings .desk-details { margin-top: 12px; }
.media-library { padding-top: 14px; border-top: 1px solid var(--border); }
.media-library-head { display: flex; gap: 10px; justify-content: space-between; align-items: center; flex-wrap: wrap; }
.media-library-head h2 { margin: 0; font-size: 15px; }
.media-library-head small { margin-left: 5px; font-weight: 400; }
.media-grid article { min-width: 0; }
.media-grid img, .media-missing { border-radius: 6px; background: var(--panel); }
@media (max-width: 700px) { .media-body { padding: 12px; } header { padding: 12px; } }
</style>
