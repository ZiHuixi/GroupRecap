<script setup lang="ts">
import WorkspaceIcon from '../WorkspaceIcon.vue'
import { onMounted, onBeforeUnmount, ref } from 'vue'
import { requestJSON } from '../../api/http'
import type { Plan } from '../../types'
const props = defineProps<{reportId:string; template:string; plan:Plan}>()
const emit = defineEmits<{(e:'close'):void; (e:'updated'):void}>()
type Options = {limit:number; personalTop:number; edge:number; mediaBytes:number}
type Manifest = {activeJob:string|null; acquisitionSource?:string; options:Options; recommendedPersonalTop:number; recommendationComplete:boolean; requestedDistinct:number; selected:string[];
  groupDistinct:number; personalMembers:number; affectedMembers:number; omitted:number; ready:number; bytes:number;
  choices:{personalTop:number;distinct:number;fits:boolean}[];
  resources:{key:string;status:string;bytes?:number;animated?:boolean;evidence?:string;reason?:string}[]}
const manifest = ref<Manifest|null>(null), options = ref<Options>({limit:100, personalTop:10, edge:256, mediaBytes:60000000})
const error = ref(''), busy = ref(false), fetching = ref(false), status = ref(''), jobId = ref('')
let timer: ReturnType<typeof setTimeout>|undefined, disposed = false
const post = (path:string, body:unknown) => requestJSON<any>(path, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
function context() { return {template:props.template,plan:props.plan} }
async function refresh() {
  busy.value = true; error.value = ''
  try { manifest.value = await post('/analysis/'+props.reportId+'/media/manifest', context()); options.value = {...manifest.value!.options}; if(manifest.value!.activeJob && !fetching.value) { jobId.value=manifest.value!.activeJob;fetching.value=true;void poll() } }
  catch(e) { error.value = e instanceof Error ? e.message : String(e) } finally { busy.value = false }
}
async function apply(recommend = false) {
  if(recommend && manifest.value) options.value.personalTop = manifest.value.recommendedPersonalTop
  busy.value = true; error.value = ''
  try {
    await requestJSON('/analysis/'+props.reportId+'/media/options',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(options.value)})
    await refresh(); emit('updated')
  } catch(e) { error.value = e instanceof Error ? e.message : String(e) } finally { busy.value = false }
}
async function poll() {
  try {
    const job = await requestJSON<any>('/media/jobs/'+jobId.value)
    if(disposed)return
    status.value = job.message
    if(job.done) { fetching.value = false; if(job.error)error.value = job.error; await refresh(); emit('updated') }
    else timer=setTimeout(poll,1000)
  } catch(e) { if(!disposed){ fetching.value=false;error.value=String(e) } }
}
async function fetchImages() {
  if(!manifest.value)return
  error.value = ''; fetching.value = true
  try { const job = await post('/analysis/'+props.reportId+'/media/fetch',{...context(),keys:manifest.value.selected});jobId.value=job.jobId;await poll() }
  catch(e) { fetching.value=false;error.value=e instanceof Error?e.message:String(e) }
}
async function cancel() { await post('/media/jobs/'+jobId.value+'/cancel',{});status.value='正在取消；当前图片完成后停止' }
function downloadList() {
  if(!manifest.value)return
  const url=URL.createObjectURL(new Blob([JSON.stringify({analysisId:props.reportId,...manifest.value},null,2)],{type:'application/json'}))
  const a=document.createElement('a');a.href=url;a.download='report-media-manifest.json';a.click();URL.revokeObjectURL(url)
}
onMounted(refresh)
defineExpose({ running: fetching })
onBeforeUnmount(()=>{disposed=true;if(timer)clearTimeout(timer)})
const mb=(bytes=0)=>(bytes/1000000).toFixed(2)+' MB'
</script>
<template>
  <section class="media-panel" aria-labelledby="media-title">
      <header><div class="desk-title"><span class="desk-glyph"><WorkspaceIcon name="media" :size="22" /></span><h1 id="media-title">报告素材</h1></div><button class="btn btn-sm" :disabled="fetching" @click="emit('close')">返回版式编辑</button></header>
      <div class="media-body">
        <div v-if="error" class="warn" role="alert">{{error}}</div><p v-if="busy" role="status">正在计算需求…</p>
        <template v-if="manifest">
          <dl class="desk-overview">
            <div><dt>去重后需要</dt><dd>{{ manifest.requestedDistinct }} <small>张</small></dd></div>
            <div><dt>纳入本次清单</dt><dd>{{ manifest.selected.length }} <small>/ {{ manifest.options.limit }} 张</small></dd></div>
            <div><dt>已经获取</dt><dd>{{ manifest.ready }} <small>张 · {{ mb(manifest.bytes) }}</small></dd></div>
            <div><dt>个人页推荐</dt><dd>{{ manifest.recommendedPersonalTop }} <small>张 / 人</small></dd></div>
          </dl>
          <div class="media-options">
            <label>报告图片上限<input v-model.number="options.limit" class="input" type="number" min="1" max="100" :disabled="fetching" /></label>
            <label>每人最多几张<input v-model.number="options.personalTop" class="input" type="number" min="0" max="10" :disabled="fetching" /></label>
            <label>压缩长边<select v-model.number="options.edge" class="select" :disabled="fetching"><option :value="128">128 px</option><option :value="192">192 px</option><option :value="256">256 px</option><option :value="384">384 px</option><option :value="512">512 px</option></select></label>
            <button class="btn" :disabled="busy||fetching" @click="apply()">应用并重算</button><button class="btn" :disabled="busy||fetching" @click="apply(true)">采用推荐数量</button>
          </div>
          <details class="desk-details">
            <summary>图片分配与容量</summary>
            <p class="muted tiny">群聊 {{ manifest.groupDistinct }} 张，个人页涉及 {{ manifest.personalMembers }} 人。超过上限时优先保留群聊图片，再按个人榜单名次分配。每人 0 张时，个人页仅展示统计。</p>
            <p v-if="!manifest.recommendationComplete" class="muted tiny">目前的上限不足以为每人保留一张，推荐优先获取多人共用的图片。</p>
            <div class="media-choices"><span v-for="choice in manifest.choices" :key="choice.personalTop">每人 {{ choice.personalTop }} 张 → {{ choice.distinct }} 张{{ choice.fits ? ' ✓' : ' · 超预算' }}</span></div>
            <p class="muted tiny">素材最多 60 MB。导出时检查单文件 25 MB、总计 100 MB。共用图片只打包一份。</p>
          </details>
          <p v-if="manifest.omitted" class="warn">当前上限省略了 {{manifest.omitted}} 张图片，{{manifest.affectedMembers}} 位成员的图片列表会减少。统计数值不受影响。</p>
          <div class="media-actions"><button class="btn btn-primary" :disabled="busy||fetching||!manifest.selected.length" @click="fetchImages()">{{fetching?'正在获取…':'按此清单获取 / 重试缺失图片'}}</button><button v-if="fetching" class="btn" @click="cancel()">停止</button><button class="btn" @click="downloadList()">下载需求清单</button><button class="btn" :disabled="busy||fetching" @click="refresh()">刷新清单</button><span role="status">{{status}}</span></div>
          <p v-if="manifest.selected.length" class="desk-note"><WorkspaceIcon name="connection" :size="17" />{{ manifest.acquisitionSource === 'napcat' ? '获取时请保持原 QQ 账号在线。' : '获取前请在设置中连接本机 QCE。' }}</p>
          <div class="media-grid"><article v-for="row in manifest.resources" :key="row.key">
            <img v-if="row.status==='ready'" :src="'/api/analysis/'+reportId+'/media/image/'+encodeURIComponent(row.key)" alt="已获取的报告素材" loading="lazy" /><div v-else class="media-missing">待获取</div>
            <code :title="row.key">{{row.key.slice(0,12)}}</code><small>{{row.status==='ready'?(row.animated?'动图':'静态图')+' · '+mb(row.bytes):row.reason||'未获取'}}</small>
          </article></div>
          <p v-if="!manifest.selected.length" class="desk-state">这个版式无需获取表情包图片。</p>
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
</style>
