<script setup lang="ts">
import DiagnosticCard from '../DiagnosticCard.vue'
import { readDiagnostic, surfaceDiagnostic, type Diagnostic } from '../../lib/diagnostics'
import WorkspaceIcon from '../WorkspaceIcon.vue'
import { computed, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { ApiError, requestJSON } from '../../api/http'
import { napcatAction } from '../../api/napcat'
import { duration } from '../../lib/format'
import type { Plan } from '../../types'
const props = defineProps<{reportId:string; template:string; plan:Plan}>()
const emit = defineEmits<{(e:'close'):void; (e:'updated'):void}>()
type MemberScope = 'all' | 'top' | 'minMessages'
type Options = {personalTop:number; edge:number; memberScope:MemberScope; memberValue:number; groupImages:boolean; maxTotal:number}
type Choice = {personalTop:number; distinct:number; selectedCount:number; estimatedBytes:number;
  unknown:number; coveredMembers:number; fits:boolean}
type Preset = Choice & {tier:number; memberScope:MemberScope; memberValue:number; groupImages:boolean; maxTotal?:number;
  risk?:string; riskLevel?:'light'|'strong'}
type MediaConnection = {required?:boolean; state:'unprepared'|'stopped'|'starting'|'login'|'wrongAccount'|'busy'|'ready'|'localSnapshot'; message:string; setupRoute?:string; setupLabel?:string}
type MediaProgress = {total:number; processed:number; ready:number; failed:number;
  phaseTotal:number; phaseCompleted:number; phaseRemainingSeconds:number|null}
type MediaJob = {message:string; done:boolean; error?:string; cancelling?:boolean; elapsedSeconds?:number; mediaProgress?:MediaProgress; diagnostic?:Diagnostic}
type Manifest = {activeJob:string|null; provider:string; providerName?:string; connectionRequired?:boolean; options:Options; recommendedOptions:Omit<Options,'edge'>; personalImageLimit:number; requestedDistinct:number; selected:string[];
  groupDistinct:number; personalMembers:number; omitted:number; ready:number; bytes:number; capacityExcluded:number;
  capacity:{bytes:number; files:number; fileBytes:number; baseline:{deployedBytes:number; zipBytes:number; fileCount:number}};
  choices:Choice[]; presets:Preset[];
  resources:{key:string;status:string;bytes?:number;animated?:boolean;evidence?:string;reason?:string;failed?:boolean}[]}
const manifest = ref<Manifest|null>(null), options = ref<Options>({personalTop:0, edge:256, memberScope:'all', memberValue:1, groupImages:true, maxTotal:0})
const scheme = ref<number | 'custom'>()
const edgeSizes = [128, 192, 256, 384, 512]
const tierNames = ['不获取', '仅群聊', '基础', '均衡', '丰富']
const error = ref(''), busy = ref(false), fetching = ref(false), status = ref(''), jobId = ref('')
const showCalculating = ref(false)
const resourceFilter = ref<'all'|'ready'|'missing'>('all')
const resourcePageSize = 100
const resourceLimit = ref(resourcePageSize)
const visibleResources = computed(() => (manifest.value?.resources ?? []).filter(row =>
  resourceFilter.value === 'all' || (row.status === 'ready') === (resourceFilter.value === 'ready')
))
function sameScope(a: Pick<Options,'memberScope'|'memberValue'>, b: Pick<Options,'memberScope'|'memberValue'>) {
  return a.memberScope === b.memberScope && (a.memberScope === 'all' || a.memberValue === b.memberValue)
}

type PlanLike = Omit<Options,'edge'|'maxTotal'> & {maxTotal?:number}
function samePlan(a: PlanLike, b: PlanLike) {
  return a.personalTop === b.personalTop && a.groupImages === b.groupImages && (a.maxTotal ?? 0) === (b.maxTotal ?? 0) && sameScope(a, b)
}

const personalLimit = computed(() => manifest.value?.personalImageLimit ?? 0)
const dirty = computed(() => !!manifest.value && (!samePlan(options.value, manifest.value.options) ||
  options.value.edge !== manifest.value.options.edge))
const validOptions = computed(() => Number.isInteger(options.value.personalTop) &&
  options.value.personalTop >= 0 && options.value.personalTop <= personalLimit.value && edgeSizes.includes(options.value.edge) &&
  Number.isSafeInteger(options.value.maxTotal) && options.value.maxTotal >= 0 &&
  (options.value.memberScope === 'all' || (Number.isSafeInteger(options.value.memberValue) && options.value.memberValue > 0)))
const customEstimate = computed(() => {
  const current = manifest.value
  if (!current || options.value.edge !== current.options.edge ||
      options.value.groupImages !== current.options.groupImages ||
      (options.value.maxTotal ?? 0) !== (current.options.maxTotal ?? 0) ||
      (options.value.personalTop > 0 && !sameScope(options.value, current.options))) return
  return current.choices.find(choice => choice.personalTop === options.value.personalTop)
})
const missingImages = computed(() => !!manifest.value?.resources.some(row => row.status === 'missing'))
const active = ref<MediaJob>(), cancelling = ref(false)
const qq = ref<MediaConnection>(), startingQQ = ref(false), qqError = ref('')
const qqStatusError = ref(false)
let timer: ReturnType<typeof setTimeout>|undefined, disposed = false
let connectionTimer: ReturnType<typeof setTimeout>|undefined
let calculationTimer: ReturnType<typeof setTimeout>|undefined
let connectionCheck = 0
let pollFailures = 0
const mediaPath = () => '/analysis/'+props.reportId+'/media'
// Providers that do not require an external bridge set connectionRequired = false.
const usesNapCat = computed(() => !!manifest.value?.resources.length && (manifest.value?.connectionRequired ?? manifest.value?.provider === 'napcat'))
const localOnly = computed(() => qq.value && !['ready', 'busy', 'localSnapshot'].includes(qq.value.state))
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
const post = <T,>(path:string, body:unknown) => requestJSON<T>(path, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
function context() { return {template:props.template,plan:props.plan} }

function choosePreset(preset:Preset) {
  if (!manifest.value) return
  scheme.value = preset.tier
  options.value = {edge:manifest.value.options.edge, personalTop:preset.personalTop,
    memberScope:preset.memberScope, memberValue:preset.memberValue, groupImages:preset.groupImages,
    maxTotal:preset.maxTotal ?? 0}
}

async function refresh(remeasure = false) {
  busy.value = true; error.value = ''
  calculationTimer = setTimeout(() => { showCalculating.value = true }, 900)
  try {
    const current = await post<Manifest>(mediaPath()+'/manifest', {...context(), remeasure})
    manifest.value = current
    options.value = {...current.options}
    if (scheme.value !== 'custom') {
      scheme.value = current.presets.find(preset => samePlan(preset, current.options))?.tier ?? 'custom'
    }
    if (current.activeJob && !fetching.value) {
      jobId.value = current.activeJob
      fetching.value = true
      void poll()
    }
  }
  catch(e) { error.value = e instanceof Error ? e.message : String(e) }
  finally {
    clearTimeout(calculationTimer)
    showCalculating.value = false
    busy.value = false
  }
}
async function apply() {
  if (!dirty.value || !validOptions.value) return
  busy.value = true; error.value = ''
  try {
    const chosen = !options.value.personalTop || options.value.memberScope === 'all'
      ? {...options.value, memberScope:'all', memberValue:1}
      : options.value
    await requestJSON(mediaPath()+'/options',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(chosen)})
    status.value = ''
    emit('updated')
    await refresh()
  } catch(e) { error.value = e instanceof Error ? e.message : String(e) } finally { busy.value = false }
}
async function poll() {
  try {
    const job = await requestJSON<MediaJob>('/media/jobs/'+jobId.value,
      { signal: AbortSignal.timeout(6000) }, false)
    if(disposed)return
    pollFailures = 0
    active.value = job
    status.value = job.message
    if (job.done) {
      emit('updated')
      await refresh()
      if (job.error) error.value = job.error
      cancelling.value = false
      fetching.value = false
    } else timer = setTimeout(poll, 1000)
  } catch(e) {
    if (disposed) return
    if (e instanceof ApiError && e.status >= 400 && e.status < 500) {
      surfaceDiagnostic(e.diagnostic)
      fetching.value = false
      cancelling.value = false
      error.value = e.message
      return
    }
    if (e instanceof ApiError && e.diagnostic) surfaceDiagnostic(e.diagnostic)
    status.value = '素材任务状态暂不可读，正在重新连接…'
    pollFailures += 1
    timer = setTimeout(poll, 1000 * 2 ** Math.min(pollFailures, 3))
  }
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
  if(!manifest.value || dirty.value || !missingImages.value)return
  error.value = ''; status.value = ''; active.value = undefined; fetching.value = true
  try { const job = await post<{jobId:string}>(mediaPath()+'/fetch',{...context(),keys:manifest.value.selected});jobId.value=job.jobId;await poll() }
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
onMounted(() => { void refresh() })
defineExpose({ running: fetching })
onBeforeUnmount(()=>{disposed=true;clearTimeout(timer);clearTimeout(connectionTimer);clearTimeout(calculationTimer)})
const mb=(bytes=0)=>(bytes/1000000).toFixed(2)+' MB'
</script>
<template>
  <section class="media-panel" aria-labelledby="media-title">
      <header><div class="desk-title"><span class="desk-glyph"><WorkspaceIcon name="media" :size="22" /></span><h1 id="media-title">报告素材</h1></div><button class="btn btn-sm" :disabled="fetching" @click="emit('close')">返回版式编辑</button></header>
      <div class="media-body">
        <div v-if="error" class="warn" role="alert">{{error}}</div><p v-if="showCalculating" role="status">正在计算素材方案…</p>
        <DiagnosticCard v-if="active?.diagnostic" :diagnostic="readDiagnostic(active.diagnostic) || active.diagnostic" />
        <template v-if="manifest">
          <fieldset class="media-schemes" :disabled="busy || fetching">
            <legend>素材方案</legend>
            <div class="scheme-grid">
              <label v-for="preset in manifest.presets" :key="preset.tier" class="scheme-card">
                <span class="scheme-title">
                  <input type="radio" name="media-scheme" :checked="scheme === preset.tier" :aria-label="tierNames[preset.tier]"
                         :aria-describedby="'media-scheme-'+preset.tier" @change="choosePreset(preset)" />
                  <strong>{{ tierNames[preset.tier] }}</strong>
                  <small v-if="samePlan(preset, manifest.recommendedOptions)" class="scheme-recommended">推荐</small>
                </span>
                <span :id="'media-scheme-'+preset.tier" class="scheme-details">
                  <span v-if="preset.memberScope === 'top'">发言前 {{ preset.memberValue }} 名，每人 1 张</span>
                  <span v-else-if="preset.personalTop">每人最多 {{ preset.personalTop }} 张</span>
                  <strong>{{ preset.selectedCount }} 张 · <span class="scheme-amount">{{ preset.unknown ? '约 ' : '' }}{{ mb(preset.estimatedBytes) }}</span></strong>
                  <span v-if="preset.personalTop">覆盖 {{ preset.coveredMembers }}<template v-if="preset.coveredMembers < manifest.personalMembers"> / {{ manifest.personalMembers }}</template> 人</span>
                  <span v-if="preset.risk" :class="preset.riskLevel === 'strong' ? 'scheme-risk' : 'scheme-note'">{{ preset.risk }}</span>
                </span>
              </label>
              <label class="scheme-card">
                <span class="scheme-title">
                  <input type="radio" name="media-scheme" :checked="scheme === 'custom'" aria-label="自定义"
                         aria-describedby="media-scheme-custom" @change="scheme = 'custom'" />
                  <strong>自定义</strong>
                </span>
                <span id="media-scheme-custom" class="scheme-details">自定义总上限、每人张数和压缩尺寸</span>
              </label>
            </div>
            <div v-if="scheme === 'custom'" class="media-options">
              <label class="media-check"><input v-model="options.groupImages" type="checkbox" />群聊页配图</label>
              <label>总张数上限（0 不限）<input v-model.number="options.maxTotal" class="input" type="number" min="0" step="1" /></label>
              <label v-if="personalLimit">每人最多几张<input v-model.number="options.personalTop" class="input" type="number" min="0" :max="personalLimit" step="1" /></label>
              <label v-if="personalLimit && options.personalTop > 0">个人页配图范围<select v-model="options.memberScope" class="select">
                <option value="all">所有成员</option><option value="top">按发言量取前几名</option><option value="minMessages">达到发言条数</option>
              </select></label>
              <label v-if="options.personalTop > 0 && options.memberScope !== 'all'">{{ options.memberScope === 'top' ? '前几名' : '至少发几条' }}<input v-model.number="options.memberValue" class="input" type="number" min="1" step="1" /></label>
              <label>图片最长边<select v-model.number="options.edge" class="select"><option v-for="edge in edgeSizes" :key="edge" :value="edge">{{ edge }} px</option></select></label>
              <p v-if="customEstimate" class="muted">
                {{ customEstimate.selectedCount }} 张 · {{ customEstimate.unknown ? '约 ' : '' }}{{ mb(customEstimate.estimatedBytes) }}
                <template v-if="customEstimate.personalTop"> · 个人页覆盖 {{ customEstimate.coveredMembers }} / {{ manifest.personalMembers }} 人</template>
                <template v-if="options.maxTotal > 0"> · 已按总上限 {{ options.maxTotal }} 张截断</template>
                <template v-else-if="!customEstimate.fits"> · 容量不足，少放 {{ customEstimate.distinct - customEstimate.selectedCount }} 张</template>
              </p>
              <p v-else class="muted">{{ validOptions ? '应用后计算张数和体积' : '请输入有效张数和成员范围' }}</p>
            </div>
            <div class="scheme-footer">
              <p class="muted">群聊需要 {{ manifest.groupDistinct }} 张<span v-if="scheme !== 'custom'"> · 图片最长边 {{ options.edge }} px</span></p>
              <button v-if="dirty" class="btn btn-primary" :disabled="!validOptions" @click="apply()">应用方案</button>
            </div>
          </fieldset>
          <section class="media-acquire" aria-labelledby="media-acquire-title">
          <div class="media-section-head">
            <h2 id="media-acquire-title">获取图片</h2>
            <p class="muted">已获取 {{ manifest.ready }} 张 · {{ mb(manifest.bytes) }}</p>
          </div>
          <p v-if="!dirty && manifest.capacityExcluded" class="warn">已有 {{ manifest.capacityExcluded }} 张图片因实际体积超出容量，无法纳入报告。</p>
          <p v-else-if="!dirty && manifest.omitted && !manifest.options.maxTotal" class="warn">受容量限制，当前方案预计少放 {{ manifest.omitted }} 张图。</p>
          <div v-if="usesNapCat" class="desk-note media-connection">
            <WorkspaceIcon name="connection" :size="17" />
            <div role="status">
              <strong>{{ startingQQ ? '正在启动 NapCat…' : qq?.message || (qqStatusError ? '暂时无法读取 NapCat 状态' : '正在检查 NapCat 连接') }}</strong>
              <p v-if="localOnly && missingImages" class="muted">可先获取已有原图，缺图时再连原 QQ 账号。</p>
            </div>
            <button v-if="startingQQ || qq?.state === 'stopped'" class="btn btn-sm" :disabled="startingQQ" @click="startQQ()">启动连接</button>
            <RouterLink v-else-if="qq?.state === 'unprepared'" class="btn btn-sm" :to="qq?.setupRoute || {name:'qq'}">前往 QQ 连接设置</RouterLink>
          </div>
          <p v-if="qqError" class="warn" role="alert">{{qqError}}</p>
          <div v-if="missingImages || fetching" class="media-actions">
            <button class="btn btn-primary" :disabled="busy || fetching || dirty" @click="fetchImages()">{{ fetching ? '正在获取…' : manifest.ready || failedCount ? '获取缺失图片' : '获取素材' }}</button>
            <button v-if="fetching" class="btn" :disabled="cancelling || active?.cancelling || !jobId" @click="cancel()">停止</button>
          </div>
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
          <details class="desk-details media-capacity">
            <summary>素材容量上限 {{ mb(manifest.capacity.bytes) }}</summary>
            <dl>
              <div><dt>可增加的站点文件</dt><dd>{{ manifest.capacity.files }} 个</dd></div>
              <div><dt>单个文件上限</dt><dd>{{ mb(manifest.capacity.fileBytes) }}</dd></div>
              <div><dt>不含聊天图片的站点</dt><dd>{{ mb(manifest.capacity.baseline.deployedBytes) }} · {{ manifest.capacity.baseline.fileCount }} 个文件</dd></div>
              <div><dt>不含聊天图片的 ZIP</dt><dd>{{ mb(manifest.capacity.baseline.zipBytes) }}</dd></div>
            </dl>
            <div class="media-actions">
              <button class="btn btn-sm" :disabled="busy || fetching || dirty" @click="refresh(true)">重新计算容量</button>
              <button v-if="!manifest.resources.length" class="btn btn-sm" :disabled="busy || fetching || dirty" @click="downloadList()">下载清单</button>
            </div>
          </details>
          <section v-if="manifest.resources.length" class="media-library" aria-labelledby="media-library-title">
            <div class="media-library-head">
              <h2 id="media-library-title">素材清单 <small class="muted num">{{ visibleResources.length }} / {{ manifest.resources.length }}</small></h2>
              <div class="media-actions"><select v-model="resourceFilter" class="select" aria-label="筛选素材状态">
                <option value="all">全部状态</option><option value="ready">已获取</option><option value="missing">待获取、失败或未纳入</option>
              </select><button class="btn btn-sm" :disabled="dirty || busy || fetching" @click="downloadList()">下载清单</button></div>
            </div>
            <p v-if="!visibleResources.length" class="desk-state">该状态下暂无素材。</p>
          <div class="media-grid"><article v-for="row in visibleResources.slice(0, resourceLimit)" :key="row.key" :title="row.key">
            <img v-if="row.status==='ready'" :src="'/api/analysis/'+reportId+'/media/image/'+encodeURIComponent(row.key)" alt="已获取的报告素材" loading="lazy" /><div v-else class="media-missing">{{ row.status==='excluded' ? '未纳入' : row.failed ? '获取失败' : '待获取' }}</div>
            <small v-if="row.status==='ready'">{{ row.animated ? '动图' : '静态图' }} · {{ mb(row.bytes) }}</small>
            <small v-else-if="row.failed || row.status==='excluded'">{{ row.reason }}</small>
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
.media-body { display: grid; align-content: start; min-width: 0; gap: 18px; padding: 20px 24px 24px; overflow: auto; }
.media-schemes { display: grid; gap: 12px; min-width: 0; margin: 0; padding: 0; border: 0; }
.media-schemes legend { margin-bottom: 12px; padding: 0; font-size: var(--text-section); font-weight: 650; }
.scheme-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(190px, 100%), 1fr)); gap: 10px; }
.scheme-card { display: flex; flex-direction: column; gap: 12px; min-width: 0; padding: 14px; border: 1px solid var(--border); border-radius: var(--radius); background: var(--panel-2); cursor: pointer; }
.scheme-card:hover { border-color: var(--accent); }
.scheme-card:has(input:checked) { background: var(--accent-soft); border-color: var(--accent); }
.scheme-card:has(input:disabled) { cursor: default; }
.scheme-title { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.scheme-title input { margin: 0; }
.scheme-recommended { border-radius: 4px; padding: 1px 5px; background: var(--panel); color: var(--accent); font-weight: 650; }
.scheme-risk { margin-top: 2px; padding: 6px 8px; border: 1px solid var(--danger); border-radius: var(--radius-sm); background: var(--danger-bg); color: var(--danger); font-size: var(--text-sm); line-height: 1.5; }
.scheme-note { margin-top: 2px; color: var(--muted); font-size: var(--text-sm); line-height: 1.5; }
.media-check { display: flex !important; flex-direction: row; align-items: center; gap: 6px; }
.media-check input { width: auto; }
.scheme-details { display: grid; gap: 4px; color: var(--muted); font-size: var(--text-sm); }
.scheme-details strong { color: var(--fg); font-size: var(--text-base, 15px); font-variant-numeric: tabular-nums; }
.scheme-amount { display: inline-block; }
.scheme-footer, .media-section-head { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px 12px; }
.scheme-footer p, .media-section-head p, .media-options p { margin: 0; font-size: var(--text-sm); }
.media-section-head h2 { margin: 0; font-size: var(--text-section); }
.media-options, .media-actions { display: flex; gap: 10px; align-items: end; flex-wrap: wrap; }
.media-options { padding: 12px; border: 1px solid var(--border); border-radius: var(--radius); }
.media-options p { padding-block: 7px; }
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
.media-acquire, .media-library { display: grid; gap: 12px; min-width: 0; }
.media-acquire { padding: 14px; border: 1px solid var(--border); border-radius: var(--radius); }
.media-acquire:empty { display: none; }
.media-acquire > p { margin: 0; }
.media-actions { align-items: center; }
.media-capacity dl { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(190px, 100%), 1fr)); gap: 8px; margin: 0 0 12px; font-size: var(--text-sm); }
.media-capacity dt { color: var(--muted); }
.media-capacity dd { margin: 2px 0 0; font-weight: 600; }
.media-library { padding-top: 14px; border-top: 1px solid var(--border); }
.media-library-head { display: flex; gap: 10px; justify-content: space-between; align-items: center; flex-wrap: wrap; }
.media-library-head h2 { margin: 0; font-size: 15px; }
.media-library-head small { margin-left: 5px; font-weight: 400; }
.media-library-head .select { width: auto; max-width: 100%; }
.media-grid article { min-width: 0; }
.media-grid img, .media-missing { border-radius: 6px; background: var(--panel); }
@media (max-width: 700px) {
  .media-body { padding: 12px; }
  header { padding: 12px; gap: 8px; }
  .scheme-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .scheme-card { padding: 12px; }
}
@media (max-width: 1024px) {
  :global(.app-shell:has(.media-panel)) { min-width: 0; }
}
</style>
