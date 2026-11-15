<script setup lang="ts">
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
onBeforeUnmount(()=>{disposed=true;if(timer)clearTimeout(timer)})
const mb=(bytes=0)=>(bytes/1000000).toFixed(2)+' MB'
</script>
<template>
  <Teleport to="body"><div class="media-overlay" @click.self="!fetching&&emit('close')">
    <section class="media-panel" role="dialog" aria-modal="true" aria-label="报告素材">
      <header><div><small>当前群聊与个人版式 · 共用一份素材</small><h2>报告素材</h2></div><button class="btn" @click="emit('close')">关闭</button></header>
      <div class="media-body">
        <p>只获取版式会展示的图片。全群榜单与所有个人页先按资源身份去重，共享同一张图片；动图保留动画。</p>
        <p v-if="manifest?.acquisitionSource==='napcat'" class="muted">图片通过本项目管理的 QQ 连接获取。请保持原账号登录；缺失项会保留统计和原因，支持重试。</p>
        <p v-else class="muted">在设置页配置本机 QCE 桥接后，点击下方获取。历史原消息或资源已失效时可能仍无法获取；缺失项会保留统计和原因，支持重试。</p>
        <div v-if="error" class="warn" role="alert">{{error}}</div><p v-if="busy" role="status">正在计算需求…</p>
        <template v-if="manifest">
          <div class="media-summary"><span><b>{{manifest.requestedDistinct}}</b> 张去重需求</span><span><b>{{manifest.selected.length}} / {{manifest.options.limit}}</b> 张纳入</span><span><b>{{manifest.ready}}</b> 张已获取 · {{mb(manifest.bytes)}}</span></div>
          <p>群聊版式涉及 {{manifest.groupDistinct}} 张；个人版式涉及 {{manifest.personalMembers}} 人。按当前数据，推荐每人最多 <b>{{manifest.recommendedPersonalTop}}</b> 张。</p>
          <p v-if="!manifest.recommendationComplete" class="warn">即使每人只取 1 张，也无法在上限内覆盖所有人。推荐先取每人的第 1 名，并优先纳入多人共用的图片；下面会列出省略数量和受影响人数。也可设为 0，仅展示个人统计。</p>
          <div class="media-options">
            <label>报告图片上限<input v-model.number="options.limit" class="input" type="number" min="1" max="100" :disabled="fetching" /></label>
            <label>每人最多几张<input v-model.number="options.personalTop" class="input" type="number" min="0" max="10" :disabled="fetching" /></label>
            <label>压缩长边<select v-model.number="options.edge" class="select" :disabled="fetching"><option :value="128">128 px</option><option :value="192">192 px</option><option :value="256">256 px</option><option :value="384">384 px</option><option :value="512">512 px</option></select></label>
            <button class="btn" :disabled="busy||fetching" @click="apply()">应用并重算</button><button class="btn" :disabled="busy||fetching" @click="apply(true)">采用推荐数量</button>
          </div>
          <p class="tiny muted">0 表示个人页仅展示统计。即使人数很多，只要去重后不超过上限，就可以保持每人 10 张。超过上限时优先群聊所用图片，再按个人名次逐层分配，优先覆盖更多人。</p>
          <details><summary>查看每人 0–10 张的实际去重结果</summary><div class="media-choices"><span v-for="choice in manifest.choices" :key="choice.personalTop">每人 {{choice.personalTop}} 张 → {{choice.distinct}} 张{{choice.fits?' ✓':' · 超预算'}}</span></div></details>
          <p v-if="manifest.omitted" class="warn">当前上限省略了 {{manifest.omitted}} 张图片，{{manifest.affectedMembers}} 位成员的图片列表会减少。统计数值不受影响。</p>
          <div class="media-actions"><button class="btn btn-primary" :disabled="busy||fetching||!manifest.selected.length" @click="fetchImages()">{{fetching?'正在获取…':'按此清单获取 / 重试缺失图片'}}</button><button v-if="fetching" class="btn" @click="cancel()">停止</button><button class="btn" @click="downloadList()">下载需求清单</button><button class="btn" :disabled="busy||fetching" @click="refresh()">刷新清单</button><span role="status">{{status}}</span></div>
          <p class="tiny muted">素材预算最多 60 MB，为主题和数据预留空间。导出站点包仍会检查单文件 25 MB、总计 100 MB；图片只存一份，不会随个人页数量重复打包。</p>
          <div class="media-grid"><article v-for="row in manifest.resources" :key="row.key">
            <img v-if="row.status==='ready'" :src="'/api/analysis/'+reportId+'/media/image/'+encodeURIComponent(row.key)" alt="已获取的报告素材" loading="lazy" /><div v-else class="media-missing">待获取</div>
            <code :title="row.key">{{row.key.slice(0,12)}}</code><small>{{row.status==='ready'?(row.animated?'动图':'静态图')+' · '+mb(row.bytes):row.reason||'未获取'}}</small>
          </article></div>
          <p v-if="!manifest.selected.length">当前版式未使用表情包图片，无需获取。可以插入“最热表情包”或个人表情章节。</p>
        </template>
      </div>
    </section>
  </div></Teleport>
</template>
<style scoped>
.media-overlay{position:fixed;inset:0;z-index:400;background:#17203380;display:grid;place-items:center;padding:30px}.media-panel{width:min(1100px,96vw);max-height:90vh;border-radius:18px;background:var(--panel,#fff);box-shadow:0 24px 90px #0003;display:flex;flex-direction:column;color:var(--ink,#172033)}header{display:flex;justify-content:space-between;align-items:center;padding:22px 28px;border-bottom:1px solid var(--line,#e5e7eb)}h2{margin:5px 0 0}.media-body{padding:8px 28px 28px;overflow:auto}.media-summary{display:flex;gap:36px;padding:20px;background:var(--bg-soft,#f5f6f8);border-radius:12px}.media-summary b{font-size:24px}.media-options,.media-actions{display:flex;gap:12px;align-items:end;flex-wrap:wrap;margin:18px 0}.media-options label{display:grid;gap:6px}.media-options input{width:100px}.media-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(145px,1fr));gap:14px}.media-grid article{display:grid;gap:6px;padding:12px;background:var(--bg-soft,#f5f6f8);border-radius:12px}.media-grid img,.media-missing{height:115px;width:100%;object-fit:contain}.media-missing{display:grid;place-items:center;color:var(--muted)}small{color:var(--muted);line-height:1.6}.media-grid code{overflow:hidden}.media-choices{display:flex;flex-wrap:wrap;gap:14px;padding:16px 0}
</style>
