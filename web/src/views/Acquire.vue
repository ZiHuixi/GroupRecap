<script setup lang="ts">
import PrivacySettings from '../components/PrivacySettings.vue'
import type { Privacy } from '../types/analysis'

import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { useRouter } from 'vue-router'
import { requestJSON } from '../api/http'
import { fetchAnalysisStatus, streamAnalysisProgress } from '../api/analysis'

type Status = { prepared:boolean; running:boolean; connected:boolean; account:{uin:string;nick:string}|null; message:string; busy?:boolean; frameworkSource?:string; qqPath?:string; runtimeHome?:string; integrationVersion?:string }
type SavedAnalysis = {analysisId:string; stage:string; done?:boolean; message?:string; progress?:number; privacy?:string; snapshotSha256?:string}
type Task = { id:string; status:string; message:string; messages:number; sha256?:string; analyses?:SavedAnalysis[]; completedSegments?:number; totalSegments?:number; diagnostics?:Record<string,number>; spec:{name:string;group:string;start:number;end:number}; segments?:{id:number;status:string;error:string;start:number;end:number}[] }
type Group = {id:string;name:string;avatar:string;members:number}
const router=useRouter(), status=ref<Status|null>(null), tasks=ref<Task[]>([]), groups=ref<Group[]>([])
const source=ref(''), qq=ref(''), group=ref(''), start=ref(''), end=ref(''), error=ref(''), busy=ref(false)
const search=ref(''), notice=ref(''), extension=ref(''), extensionStart=ref(''), extensionEnd=ref('')
const filteredGroups=computed(()=>groups.value.filter(g=>(g.name+' '+g.id).toLowerCase().includes(search.value.toLowerCase())))
const analysisMessage=ref(''), analysisId=ref(''), privacy=ref<Privacy>({mode:'share',hide:[]})
let timer:ReturnType<typeof setTimeout>|undefined, closed=false, stopStream:(()=>void)|undefined
let environmentLoaded=false
const api='/napcat'
const running=(s:string)=>['queued','running','waiting','verifying'].includes(s)
const stamp=(v:number)=>new Date(v*1000).toLocaleDateString('zh-CN',{timeZone:'Asia/Shanghai'})
const day=(v:number)=>new Date(v*1000).toLocaleDateString('en-CA',{timeZone:'Asia/Shanghai'})
const avatar=(id:string)=>`https://p.qlogo.cn/gh/${id}/${id}/100`
const complete=(s:string)=>['complete','complete_with_warnings'].includes(s)
const reports=(t:Task)=>t.analyses?.filter(a=>a.stage==='done')||[]
const diagnosticNames:Record<string,string>={unresolvedReplies:'未能定位原消息的回复',unexpandedForwards:'未展开的合并转发',unknownElements:'暂未识别的消息元素'}
async function refresh(){
  try { const [s,t]=await Promise.all([requestJSON<Status>(api+'/status'),requestJSON<Task[]>(api+'/tasks')]);status.value=s;tasks.value=t
    if(!environmentLoaded){source.value=s.frameworkSource||'';qq.value=s.qqPath||'';environmentLoaded=true
      groups.value=await requestJSON<Group[]>(api+'/groups?cached=true')}
    if(analysisId.value){const a=t.flatMap(x=>x.analyses||[]).find(x=>x.analysisId===analysisId.value);if(a?.stage==='done')await openReport(a.analysisId)}
  }
  catch(e){error.value=String(e)}
}
async function poll(){await refresh();if(!closed)timer=setTimeout(poll,3000)}
async function action(path:string,body?:unknown){
  busy.value=true;error.value=''
  try{await requestJSON(api+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{})});await refresh()}
  catch(e){error.value=e instanceof Error?e.message:String(e)}finally{busy.value=false}
}
async function loadGroups(){
  busy.value=true;error.value=''
  try{groups.value=await requestJSON(api+'/groups')}catch(e){error.value=String(e)}finally{busy.value=false}
}
async function create(){
  busy.value=true;error.value='';notice.value=''
  try{const t=await requestJSON<Task&{reused?:boolean}>(api+'/tasks',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({group:group.value,name:groups.value.find(g=>g.id===group.value)?.name||group.value,start:start.value,end:end.value})});
    notice.value=t.reused?'已找到保存的任务，无需重复获取。可继续断点、打开报告或更新日期范围。':'任务已保存，正在获取聊天记录。';await refresh()
  }catch(e){error.value=String(e)}finally{busy.value=false}
}
function editRange(t:Task){extension.value=t.id;extensionStart.value=day(t.spec.start);extensionEnd.value=day(Math.max(Date.now()/1000,t.spec.end))}
async function extend(t:Task){await action('/tasks/'+t.id+'/extend',{start:extensionStart.value,end:extensionEnd.value});extension.value=''}
let navigating=false
async function openReport(id:string){
  if(navigating)return
  navigating=true
  try{const s=await fetchAnalysisStatus(id);if(!s.done||s.error||s.cancelled)throw new Error(s.error||'分析尚未完成');stopStream?.();await router.push('/select/'+encodeURIComponent(id))}
  catch(e){error.value=e instanceof Error?e.message:String(e)}finally{navigating=false;busy.value=false}
}
async function analyze(task:Task){
  busy.value=true;error.value='';analysisMessage.value='准备分析…'
  try{
    const r=await requestJSON<{analysisId:string}>(api+'/tasks/'+task.id+'/analyze',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({privacy:privacy.value})})
    analysisId.value=r.analysisId
    stopStream=streamAnalysisProgress(r.analysisId,e=>{
      analysisMessage.value=e.message||'正在分析'
      if(e.error||e.cancelled){error.value=e.error||'分析已取消';busy.value=false;analysisId.value=''}
      else if(e.done){busy.value=false;void openReport(r.analysisId)}
    },e=>{error.value=String(e);busy.value=false;analysisId.value=''})
  }catch(e){error.value=String(e);busy.value=false;analysisId.value=''}
}
onMounted(()=>{const now=new Date();end.value=now.toLocaleDateString('en-CA',{timeZone:'Asia/Shanghai'});start.value=end.value.slice(0,4)+'-01-01';void poll()})
onBeforeUnmount(()=>{closed=true;if(timer)clearTimeout(timer);stopStream?.()})
</script>
<template>
  <main class="wrap acquire-page">
    <div class="acquire-heading"><div><p class="eyebrow">聊天获取</p><h1>从 QQ 到群聊报告</h1><p class="muted">连接、选群、获取聊天记录，然后直接开始分析。</p></div><RouterLink class="btn" to="/">导入已有文件</RouterLink></div>
    <p v-if="error" role="alert" class="acquire-error">{{error}}</p><p v-if="notice" role="status" class="card">{{notice}}</p>
    <section class="card card-lg">
      <h2>QQ 连接</h2><p role="status">{{status?.message||'正在检查连接…'}}<span v-if="status?.account?.uin"> · {{status.account.nick}}（{{status.account.uin}}）</span></p>
      <p v-if="status?.integrationVersion" class="muted">集成版本 {{status.integrationVersion}}</p>
      <p class="muted">打开本项目不会自动启动 NapCat 或 QQ。需要获取聊天记录时，请点击“启动连接”；需要登录时，请在 QQ 窗口扫码或完成账号验证。</p>
      <div class="acquire-actions"><button class="btn" :disabled="busy||status?.connected" @click="action('/start')">启动连接</button><button class="btn" :disabled="busy||!status?.connected" @click="loadGroups">读取群列表</button><button class="btn" :disabled="busy||!status?.running" @click="action('/stop')">停止连接</button></div>
      <details :open="status?.prepared===false"><summary>首次准备 / 更换运行环境</summary>
        <p class="muted">完整包会自动填入自带的 NapCat Framework。也可以选择已有文件夹，软件会复制独立运行环境，不使用其中的 QCE，也不复制账号凭证。QQ 需要已安装；若 QQ 已在其他方式下运行，请先退出后启动连接。</p>
        <label>NapCat Framework 文件夹<input v-model="source" class="input" placeholder="包含 napcat.mjs 和 napimain.exe 的文件夹" /></label>
        <label>QQ.exe 路径（自动发现，也支持 QQ.exe 所在文件夹）<input v-model="qq" class="input" placeholder="可留空自动查找" /></label>
        <p v-if="status?.runtimeHome" class="muted">运行目录：{{status.runtimeHome}}</p>
        <button class="btn btn-primary" :disabled="busy||(!source&&!status?.frameworkSource)" @click="action('/prepare',{source,qq})">准备运行环境</button>
      </details>
    </section>
    <section class="card card-lg">
      <h2>选择群聊</h2><label>搜索群名或群号<input v-model="search" class="input" placeholder="连接 QQ 后读取群列表" /></label>
      <div class="group-grid" role="group" aria-label="选择群聊"><button v-for="g in filteredGroups" :key="g.id" class="group-choice" :class="{selected:group===g.id}" :aria-pressed="group===g.id" @click="group=g.id"><img :src="g.avatar||avatar(g.id)" alt="" loading="lazy" referrerpolicy="no-referrer" @error="($event.target as HTMLImageElement).style.visibility='hidden'" /><span><strong>{{g.name}}</strong><small>{{g.id}}<span v-if="g.members"> · {{g.members}} 人</span></small></span><span v-if="group===g.id" aria-hidden="true">✓</span></button></div>
      <p v-if="!groups.length" class="muted">尚无群列表，请登录 QQ 后点击“读取群列表”。已保存任务仍可直接使用。</p>
      <div class="acquire-fields"><label>已选群聊<input class="input" :value="groups.find(g=>g.id===group)?.name||'请选择上方群聊'" readonly /></label><label>开始日期<input v-model="start" type="date" class="input" /></label><label>结束日期<input v-model="end" type="date" class="input" /></label></div>
      <p class="muted">按北京时间包含起止日期；结束为今天时，只获取任务创建时刻之前的消息。消息先保存到本机，图片在报告需要时获取。</p>
      <button class="btn btn-primary" :disabled="busy||!group||!start||!end||start>end||tasks.some(t=>running(t.status))" @click="create">获取聊天记录</button>
    </section>
    <section class="card card-lg"><h2>保存的群聊任务</h2><p class="muted">记录和报告长期保存在本机。下次打开可继续断点、直接打开报告，或补取新增日期；已完成区间不会重复抓取。升级时保留原程序的 data 文件夹。</p>
      <article v-for="t in tasks" :key="t.id" class="acquire-task"><div class="task-heading"><img :src="avatar(t.spec.group)" alt="" loading="lazy" referrerpolicy="no-referrer" /><strong>{{t.spec.name||t.spec.group}}</strong><span class="muted">{{complete(t.status)?'已保存':running(t.status)?'正在获取':'可继续'}}</span></div><p>{{stamp(t.spec.start)}} — {{stamp(t.spec.end)}} · {{t.messages.toLocaleString()}} 条消息<span v-if="t.totalSegments"> · {{t.completedSegments}} / {{t.totalSegments}} 段</span></p><p role="status">{{t.message}}</p>
        <progress v-if="t.totalSegments" :value="t.completedSegments||0" :max="t.totalSegments" />
        <div v-for="a in reports(t)" :key="a.analysisId" class="saved-report"><span>已保存报告 · {{a.privacy==='share'?'分享':a.privacy==='public'?'公开':'自己看'}}<small v-if="a.snapshotSha256&&a.snapshotSha256!==t.sha256">（更新记录前的版本）</small></span><button class="btn btn-primary" @click="openReport(a.analysisId)">打开报告编辑器</button></div>
        <p v-for="a in (t.analyses||[]).filter(a=>a.stage!=='done')" :key="a.analysisId" role="status">{{a.message||'正在分析…'}}<progress v-if="!a.done" :value="a.progress||0" max="1" /></p>
        <button v-if="!running(t.status)" class="btn" :disabled="busy||tasks.some(x=>running(x.status))" @click="editRange(t)">更新到今天 / 扩展范围</button>
        <form v-if="extension===t.id" class="acquire-actions" @submit.prevent="extend(t)"><label>最早日期<input v-model="extensionStart" type="date" class="input" /></label><label>获取到<input v-model="extensionEnd" type="date" class="input" /></label><button class="btn" :disabled="busy||!extensionStart||!extensionEnd||extensionStart>extensionEnd">保存范围并继续获取</button><button type="button" class="btn" @click="extension=''">收起</button></form>
        <div class="acquire-actions"><button v-if="running(t.status)" class="btn" :disabled="busy" @click="action('/tasks/'+t.id+'/pause')">暂停并保存断点</button><button v-else-if="!['complete','complete_with_warnings'].includes(t.status)" class="btn" :disabled="busy||tasks.some(x=>running(x.status))" @click="action('/tasks/'+t.id+'/resume')">继续获取</button><template v-else><button v-if="t.status==='complete_with_warnings'" class="btn" :disabled="busy" @click="action('/tasks/'+t.id+'/resume')">重试未展开的转发</button><details><summary>分析数据隐私</summary><PrivacySettings v-model="privacy" :disabled="busy" /></details><button class="btn btn-primary" :disabled="busy||t.messages===0" @click="analyze(t)">开始分析</button><a class="btn" :href="'/api'+api+'/tasks/'+t.id+'/download'">保存聊天快照</a></template></div>
        <details v-if="t.segments?.some(s=>s.error)"><summary>查看未完成区间</summary><p v-for="s in t.segments.filter(s=>s.error)" :key="s.id">{{stamp(s.start)}} — {{stamp(s.end)}}：{{s.error}}</p></details>
        <details v-if="t.diagnostics&&Object.keys(t.diagnostics).length"><summary>消息解析提示</summary><p v-for="(count,key) in t.diagnostics" :key="key">{{diagnosticNames[key]||key}}：{{count}} 处。原始内容仍保存在本机聊天快照中。</p></details>
      </article><p v-if="analysisId" role="status">{{analysisMessage}}</p><p class="muted">核验确认已取得消息的落盘一致性；QQ 未返回或已不可访问的历史无法保证完整。合并转发、未知元素等解析诊断会随分析检查。</p>
    </section>
  </main>
</template>
<style scoped>
.group-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:10px;max-height:360px;overflow:auto}.group-choice{display:flex;align-items:center;gap:12px;text-align:left;padding:12px;border:1px solid var(--border,#ddd);border-radius:12px;background:transparent;color:inherit;cursor:pointer}.group-choice.selected{border-color:currentColor;background:var(--bg-soft,#f4f4ed)}.group-choice img,.task-heading img{width:44px;height:44px;border-radius:12px;object-fit:cover;background:#eee}.group-choice>span:first-of-type{flex:1;min-width:0}.group-choice strong{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.group-choice small{display:block;opacity:.65;margin-top:4px}.task-heading,.saved-report{display:flex;align-items:center;gap:12px;flex-wrap:wrap}.saved-report{justify-content:space-between;padding:12px;background:var(--bg-soft,#f4f4ed);border-radius:10px}

.acquire-page{display:grid;gap:24px;padding-top:40px;padding-bottom:60px}.acquire-heading{display:flex;justify-content:space-between;align-items:center;gap:24px}.card{display:grid;gap:14px}.card h2,.card p{margin:0}.acquire-fields{display:grid;grid-template-columns:2fr 1fr 1fr;gap:16px}label{display:grid;gap:6px}.acquire-actions{display:flex;align-items:end;gap:12px;flex-wrap:wrap}.acquire-actions label{max-width:320px}details{display:grid;padding-top:10px}details label{margin:12px 0}.acquire-task{border-top:1px solid var(--border,#ddd);padding:20px 0;display:grid;gap:12px}.acquire-error{color:#a33025;background:#fff2ed;padding:16px;border-radius:12px}progress{width:100%}.input{width:100%;box-sizing:border-box}@media(max-width:720px){.acquire-fields{grid-template-columns:1fr}.acquire-heading{align-items:start;flex-direction:column}}
</style>
