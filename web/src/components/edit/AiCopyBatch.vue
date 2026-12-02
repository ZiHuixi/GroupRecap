<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {fetchCopyMembers,fetchCopySlots,estimateBatchCopies,moneyRange,startCopyJob,latestCopyJob,fetchCopyJob,pauseCopyJob,resumeCopyJob,previewBatchCopies,
  type AiProfile,type CopyContext,type CopyMember,type CopyResult,type CostEstimate,type CopyJob,type BatchPreview} from '../../api/ai'
import {aiProfileLabel,savedCopyJobProfile,settings} from '../../store'
import AiUsage from './AiUsage.vue'
import AiCopyManual from './AiCopyManual.vue'
import AiJobBudget from './AiJobBudget.vue'
import {copyRepetition} from '../../api/aiCopyQuality'
import {duration} from '../../lib/format'

const props=defineProps<{context:CopyContext;profile?:AiProfile;applyCopies:(rows:CopyResult[])=>Promise<void>}>()
const emit=defineEmits<{(event:'busy',value:boolean):void;(event:'close'):void;(event:'job-profile',config:Record<string,unknown>):void;(event:'profile-lock',locked:boolean):void}>()
type Draft=CopyResult&{label:string;minChars:number;maxChars:number;targetChars?:number;notice?:string}
const members=ref<CopyMember[]>([]),selected=ref<string[]>([]),includeGroup=ref(true),onlyMissing=ref(true)
const loading=ref(true),submitting=ref(false),applying=ref(false),job=ref<CopyJob|null>(null)
const contentMode=ref(true),analyzeImages=ref(true),imageLimit=ref(20),batchMembers=ref(3),concurrency=ref(3)
const preview=ref<BatchPreview|null>(null),previewLoading=ref(false),previewIndex=ref(0)
const busy=computed(()=>submitting.value||job.value?.status==='running'||job.value?.status==='pausing')
watch(busy, locked => emit('profile-lock', locked))
const progressTitle=computed(()=>{
  const j=job.value
  return j?.status==='completed'?'任务已完成':j?.status==='paused'?'任务已暂停':j?.status==='pausing'?(j.error?'生成失败，正在等待在途请求结束':'正在暂停，等待在途请求结束'):'服务端正在生成'
})
const identifyingImages = computed(() => job.value?.eta?.phase === 'image')
const remainingTime = computed(() => {
  const eta = job.value?.eta
  if (job.value?.status !== 'running' || !eta) return ''
  const phase = identifyingImages.value ? '正在识图' : '正在生成文案'
  if (eta.remainingSeconds != null) return `${phase} · 预计还需 ${duration(eta.remainingSeconds)}`
  if (eta.phaseRemainingSeconds != null) return `${phase} · 本阶段预计还需 ${duration(eta.phaseRemainingSeconds)}`
  return `${phase} · 正在估算剩余时间…`
})
const originalProfile = computed(() => job.value ? savedCopyJobProfile(job.value.config) : undefined)
const usingOriginalProfile = computed(() => !!props.profile && originalProfile.value?.id === props.profile.id)
const progressHint=computed(()=>{
  const j=job.value
  if(j?.status==='pausing')return '已停止发送新请求，仍有 '+j.activeRequests+' 个请求等待返回或超时。完成结果会继续保存；全部结束后可点击“继续生成剩余”，只重试失败和未完成批次，无需清空草稿。'
  if(j?.status==='paused'&&!usingOriginalProfile.value)return '继续任务需选用原配置。使用其他配置开始生成会创建新任务，并沿用当前草稿。'
  if(j?.status==='paused')return '已完成结果保留。点击“继续生成剩余”重试失败和未完成批次；关闭工作台不会自动重试。'
  if(j?.status==='completed')return '结果已保存在本机，可按成员检查、修改后采用。'
  return '关闭工作台、刷新或关闭浏览器后继续运行；退出程序会暂停，重启后手动继续。任务记录不保存密钥。'
})
let pollTimer:ReturnType<typeof setTimeout>|undefined,cursor=0,savedJobId='',dismissedJob=''
const error=ref(''),message=ref(''),storageError=ref(''),query=ref(''),topN=ref(20)
const drafts=ref<Record<string,Draft>>({}),reviewOwner=ref(''),reviewLoading=ref(false)
const estimate=ref<CostEstimate|null>(null),estimating=ref(false),estimateError=ref('')
const usageRevision=ref(0)
let estimateTimer:ReturnType<typeof setTimeout>|undefined,estimateRevision=0,previewRevision=0,alive=true,reviewRevision=0
const checkpointKey='groupreport.ai-batch.'+props.context.report_id+'.'+props.context.template
const canEstimate = computed(() => settings.aiEnabled && !!props.profile?.aiModel.trim())
const ready = computed(() => canEstimate.value && !!props.profile?.apiKey.trim())
const jobProfileLabel = computed(() => {
  const config = job.value?.config
  if (!config) return ''
  const profile = originalProfile.value
  return profile ? aiProfileLabel(profile) : String(config.model || '')
})
const selectedMembers=computed(()=>{const set=new Set(selected.value);return members.value.filter(m=>set.has(m.pid))})
const filteredMembers=computed(()=>members.value.filter(m=>!query.value.trim()||m.name.toLocaleLowerCase().includes(query.value.trim().toLocaleLowerCase())))
const owners=computed(()=>[...(includeGroup.value?['']:[]),...selectedMembers.value.map(m=>m.pid)])
const completed=computed(()=>Object.fromEntries(Object.values(drafts.value).map(d=>[d.id,d.fingerprint])))
const name=(pid:string)=>pid?(members.value.find(m=>m.pid===pid)?.name||'成员'):'群聊 Recap'
const ownerDrafts=(pid:string)=>Object.values(drafts.value).filter(d=>d.member===pid)
const reviewRows=computed(()=>ownerDrafts(reviewOwner.value))
const repetition=computed(()=>copyRepetition(reviewRows.value.map(d=>({id:d.id,text:d.text}))))
const valid=(d:Draft)=>!d.text.trim()||(Array.from(d.text.trim()).length>=d.minChars&&Array.from(d.text.trim()).length<=d.maxChars)
const applicable=computed(()=>Object.values(drafts.value).filter(valid))
const rowStatus=(pid:string)=>{
  const count=ownerDrafts(pid).length,remaining=estimate.value?.owners?.find(r=>r.member===pid)
  if(count)return count+' 处草稿'+(remaining?.slots?' · 待生成 '+remaining.slots+' 处':'')
  return remaining?(remaining.slots?'待生成 '+remaining.slots+' 处':'无需生成'):'尚未生成'
}
const selection=()=>({members:selectedMembers.value.map(m=>m.pid),include_group:includeGroup.value,only_missing:onlyMissing.value,completed:completed.value,
  content_mode:contentMode.value,analyze_images:contentMode.value&&analyzeImages.value,image_limit:Number(imageLimit.value),batch_members:Number(batchMembers.value),concurrency:Number(concurrency.value)})
const manualSelection=computed(selection)
function importManual(rows:Draft[]){for(const row of rows)drafts.value[row.id]=row;persist();message.value='已接收外部 AI 文案，请按成员检查后采用。'}
const canResume=computed(()=>{
  const j=job.value
  if(!j||j.status!=='paused'||!usingOriginalProfile.value)return false
  const c=j.config,s=selection()
  return JSON.stringify(j.members)===JSON.stringify(s.members)&&j.include_group===s.include_group&&j.only_missing===s.only_missing&&
    ['content_mode','analyze_images','image_limit','batch_members'].every(k=>c[k]===(s as Record<string,unknown>)[k])
})
function chooseTop(){selected.value=members.value.slice(0,Math.max(0,Math.min(members.value.length,Math.floor(Number(topN.value)||0)))).map(m=>m.pid)}
function chooseAll(){selected.value=members.value.map(m=>m.pid);topN.value=members.value.length}
function toggle(pid:string){selected.value=selected.value.includes(pid)?selected.value.filter(p=>p!==pid):[...selected.value,pid]}
function persist(){
  if(loading.value)return
  try{localStorage.setItem(checkpointKey,JSON.stringify({version:1,selected:selected.value,includeGroup:includeGroup.value,onlyMissing:onlyMissing.value,topN:topN.value,drafts:drafts.value,contentMode:contentMode.value,analyzeImages:analyzeImages.value,imageLimit:imageLimit.value,batchMembers:batchMembers.value,concurrency:concurrency.value,jobId:job.value?.id||savedJobId,cursor,dismissedJob}));storageError.value=''}
  catch{storageError.value='浏览器草稿空间不足。服务端保留已完成结果；手动修改请及时采用。'}
}
function restore(){
  try{
    const saved=JSON.parse(localStorage.getItem(checkpointKey)||'null')
    if(saved?.version!==1)return false
    const roster=new Set(members.value.map(m=>m.pid))
    selected.value=Array.isArray(saved.selected)?saved.selected.filter((p:unknown)=>typeof p==='string'&&roster.has(p)):[]
    includeGroup.value=saved.includeGroup===true;onlyMissing.value=saved.onlyMissing!==false;topN.value=Number(saved.topN)||20
    contentMode.value=saved.contentMode!==false;analyzeImages.value=saved.analyzeImages!==false
    imageLimit.value=Math.max(0,Math.min(100,Number(saved.imageLimit??20)));batchMembers.value=Math.max(1,Math.min(4,Number(saved.batchMembers)||3));concurrency.value=Math.max(1,Math.min(6,Number(saved.concurrency)||3))
    savedJobId=typeof saved.jobId==='string'?saved.jobId:'';dismissedJob=typeof saved.dismissedJob==='string'?saved.dismissedJob:'';cursor=Number(saved.cursor)||0
    if(saved.drafts&&typeof saved.drafts==='object'){
      for(const d of Object.values(saved.drafts) as Draft[]){
        if(d&&typeof d.id==='string'&&typeof d.member==='string'&&(!d.member||roster.has(d.member))&&typeof d.text==='string'&&d.text.length<=600&&typeof d.fingerprint==='string'&&d.fingerprint.length===64&&typeof d.nodeId==='string'&&typeof d.slotId==='string'&&typeof d.label==='string'&&Number.isFinite(d.minChars)&&Number.isFinite(d.maxChars))drafts.value[d.id]=d
      }
    }
    if(Object.keys(drafts.value).length)message.value='已恢复本机批量草稿，继续生成会跳过仍然有效的已完成项。'
    return true
  }catch{return false}
}
async function load(){
  try{members.value=(await fetchCopyMembers(props.context)).members
    if(!restore()){includeGroup.value=props.context.scope==='group';chooseTop()}
    const latest=(await latestCopyJob(props.context)).job
    if(latest&&latest.id!==dismissedJob){
      selected.value=latest.members;includeGroup.value=latest.include_group;onlyMissing.value=latest.only_missing
      contentMode.value=latest.config.content_mode===true;analyzeImages.value=latest.config.analyze_images===true
      imageLimit.value=Number(latest.config.image_limit??20);batchMembers.value=Number(latest.config.batch_members??3);concurrency.value=Number(latest.config.concurrency??3)
      if (latest.status !== 'completed') emit('job-profile', latest.config)
      receive(latest,true);pollSoon()
    }
    reviewOwner.value=includeGroup.value?'':selected.value[0]||''
  }catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{loading.value=false;persist();scheduleEstimate()}
}
function scheduleEstimate(){
  clearTimeout(estimateTimer);const revision=++estimateRevision
  estimate.value=null;estimateError.value='';estimating.value=false
  const config = props.profile
  if(!config||!canEstimate.value||loading.value||busy.value||!owners.value.length)return
  estimating.value=true
  estimateTimer=setTimeout(async()=>{
    try{const result=await estimateBatchCopies(props.context,config,selection())
      if(alive&&revision===estimateRevision)estimate.value=result
    }catch(e){if(alive&&revision===estimateRevision)estimateError.value=e instanceof Error?e.message:String(e)}
    finally{if(alive&&revision===estimateRevision)estimating.value=false}
  },400)
}
function receive(result:CopyJob,initial=false){
  if(initial&&result.id===savedJobId){for(const row of result.copies)if(!drafts.value[row.id])drafts.value[row.id]=row}
  else for(const row of result.copies)drafts.value[row.id]=row
  const previous=job.value?.status
  if(result.status==='paused')concurrency.value=Number(result.config.concurrency??3)
  job.value=result;cursor=result.revision;savedJobId=result.id;error.value=result.error||'';persist()
  if(previous!==result.status){usageRevision.value++;scheduleEstimate()}
  message.value=result.status==='completed'?'批量生成完成。结果已保存在服务端，可按成员检查、修改并采用。':result.status==='paused'?'任务已暂停。已完成批次保留，继续仅处理未完成批次。':result.status==='pausing'?'已停止发送新请求，正在保存仍在途的请求结果；结束后即可继续剩余批次。':'任务在本机服务端运行，关闭工作台或浏览器后仍会继续；请保持程序运行。'
}
function pollSoon(){clearTimeout(pollTimer);if(!alive||!job.value||!['running','pausing'].includes(job.value.status))return
  pollTimer=setTimeout(async()=>{try{const result=await fetchCopyJob(job.value!.id,cursor);if(alive)receive(result)}catch(e){if(alive)error.value='读取进度失败，任务仍可能在运行：'+(e instanceof Error?e.message:String(e))}finally{pollSoon()}},1000)
}
async function showPreview() {
  const revision = ++previewRevision
  previewLoading.value = true
  error.value = ''
  try {
    const result = await previewBatchCopies(props.context, props.profile, selection(), Number(previewIndex.value) || 0)
    if (alive && revision === previewRevision) preview.value = result
  } catch (errorValue) {
    if (alive && revision === previewRevision) error.value = errorValue instanceof Error ? errorValue.message : String(errorValue)
  } finally {
    if (revision === previewRevision) previewLoading.value = false
  }
}
async function generate(skipImages=false){const config = props.profile
  if(!config||!ready.value||busy.value||!owners.value.length||(skipImages&&!canResume.value))return
  submitting.value=true;error.value='';message.value='';estimateRevision++;clearTimeout(estimateTimer);estimating.value=false
  try{const result=canResume.value?await resumeCopyJob(job.value!.id,config,skipImages,Number(concurrency.value)):await startCopyJob(props.context,config,selection());receive(result);pollSoon()}
  catch(e){error.value=e instanceof Error?e.message:String(e)}finally{submitting.value=false;scheduleEstimate()}
}
async function pause(){if(!job.value)return;try{receive(await pauseCopyJob(job.value.id));pollSoon()}catch(e){error.value=e instanceof Error?e.message:String(e)}}
async function inspect(owner:string){
  reviewOwner.value=owner;const revision=++reviewRevision;reviewLoading.value=true
  try{
    const result=await fetchCopySlots({...props.context,scope:owner?'person':'group',member:owner||undefined})
    if(!alive||revision!==reviewRevision)return
    const tasks=new Map(result.tasks.map(t=>[t.id,t]))
    for(const d of ownerDrafts(owner))if(tasks.get(d.id)?.fingerprint!==d.fingerprint)delete drafts.value[d.id]
    message.value='正在查看「'+name(owner)+'」的本次草稿。'
  }catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{if(revision===reviewRevision)reviewLoading.value=false}
}
async function apply(){
  if(applying.value||!applicable.value.length)return
  applying.value=true;emit('busy',true);error.value=''
  try{
    const rows=applicable.value.map(({id,nodeId,slotId,member,fingerprint,text})=>({id,nodeId,slotId,member,fingerprint,text:text.trim()}))
    await props.applyCopies(rows)
    for(const row of rows)delete drafts.value[row.id]
    if(job.value)dismissedJob=job.value.id
    persist();emit('close')
  }catch(e){error.value=e instanceof Error?e.message:String(e)}
  finally{applying.value=false;emit('busy',false)}
}
function clearDrafts(){if(job.value)dismissedJob=job.value.id;job.value=null;savedJobId='';cursor=0;drafts.value={};persist();message.value='本次草稿已清空，已采用的文案保持不变。'}
watch(()=>[selected.value,includeGroup.value,onlyMissing.value,contentMode.value,analyzeImages.value,imageLimit.value,batchMembers.value,concurrency.value,canEstimate.value,props.profile,completed.value],()=>{persist()
  previewRevision++
  previewLoading.value = false
  preview.value = null
  previewIndex.value = 0
  scheduleEstimate()},{deep:true})
watch(drafts,persist,{deep:true})
onMounted(load)
onBeforeUnmount(()=>{emit('profile-lock',false);alive=false;clearTimeout(pollTimer);reviewRevision++;estimateRevision++;clearTimeout(estimateTimer);persist()})
</script>

<template>
  <div class="batch-body">
    <div class="batch-scroll">
      <div v-if="job" class="batch-progress" role="status">
        <div class="batch-section-head"><strong>{{progressTitle}}</strong><span v-if="remainingTime" class="num">{{remainingTime}}</span></div>
        <p v-if="jobProfileLabel">任务配置 · {{jobProfileLabel}}</p>
        <p>文案请求 {{job.completedRequests}} / {{job.totalRequests}} 批 · 文案 {{job.completedSlots}} / {{job.totalSlots}} 处 · 并发 {{job.config.concurrency??3}} · 在途 {{job.activeRequests}} · 失败 {{job.failedRequests}} 批</p>
        <p v-if="job.images.new">新增识图 {{job.imageCompleted}} / {{job.images.new}} 张</p>
        <progress :value="identifyingImages ? job.imageCompleted : job.completedSlots" :max="Math.max(1, identifyingImages ? job.images.new : job.totalSlots)" :aria-label="identifyingImages ? '识图进度' : '文案进度'"></progress>
        <small>{{progressHint}}</small>
      </div>
      <div class="batch-setup">
      <section class="batch-selection batch-audience" aria-label="生成范围">
        <h2>生成范围</h2>
        <div class="batch-scope">
        <label><input v-model="includeGroup" type="checkbox" :disabled="busy||applying"> 一并生成群聊文案</label>
        <label><input v-model="onlyMissing" type="checkbox" :disabled="busy||applying"> 只补齐缺失或过期文案</label>
        </div>
        <div class="batch-section-head"><strong>个人报告</strong><span class="pill pill-accent num">已选 {{selected.length}} / {{members.length}} 人</span></div>
        <div class="batch-presets">
          <button v-for="n in [10,20,50]" :key="n" class="btn btn-sm" :disabled="loading||busy||applying" @click="topN=n;chooseTop()">前 {{n}} 人</button>
          <label>前 <input v-model="topN" aria-label="最活跃人数" type="number" min="0" :max="members.length" :disabled="busy||applying"> 人</label>
          <button class="btn btn-sm" :disabled="loading||busy||applying" @click="chooseTop">选定</button>
          <button class="btn btn-sm" :disabled="loading||busy||applying" @click="chooseAll">全选成员</button>
          <button class="btn btn-sm btn-ghost" :disabled="busy||applying" @click="selected=[]">清空成员</button>
        </div>
        <input v-model="query" class="input" aria-label="搜索批量成员" placeholder="搜索成员昵称">
        <div class="batch-roster" aria-label="批量成员名单">
          <p v-if="loading">正在读取成员…</p>
          <label v-for="m in filteredMembers" :key="m.pid"><input type="checkbox" :checked="selected.includes(m.pid)" :disabled="busy||applying" @change="toggle(m.pid)"><span class="batch-rank">{{m.activityRank}}</span><span class="batch-member-name">{{m.name}}</span><small>{{m.messages.toLocaleString()}} 条</small></label>
          <p v-if="!loading&&!filteredMembers.length">没有找到这个名字。</p>
        </div>
      </section>
      <section class="batch-selection batch-options" aria-label="生成内容与速度">
        <h2>发送内容</h2>
        <label><input v-model="contentMode" type="checkbox" :disabled="busy||applying"> 联动具体内容（词语、梗、复读原句节选）</label>
        <label><input v-model="analyzeImages" type="checkbox" :disabled="busy||applying||!contentMode"> 使用已获取的图片和表情包</label>
        <p v-if="contentMode" class="desk-note">包含聊天原文节选，过滤后仍可能含有可识别的信息。</p>
        <p v-else class="desk-note">仅发送统计数据。</p>
        <details class="desk-details">
          <summary>批次设置与发送详情</summary>
          <div class="batch-presets"><label>新增图片最多 <input v-model="imageLimit" aria-label="新增识图上限" type="number" min="0" max="100" :disabled="busy||applying||!contentMode||!analyzeImages"> 张</label><label>每批 <select v-model="batchMembers" aria-label="每批成员数" :disabled="busy||applying"><option v-for="n in [1,2,3,4]" :key="n" :value="n">{{n}} 人</option></select></label><label v-if="ready">并发 <select v-model="concurrency" aria-label="生成并发数" :disabled="busy||applying"><option v-for="n in [1,2,3,4,5,6]" :key="n" :value="n">{{n}}</option></select></label></div>
          <p>至多发送 8 项词语、4 条梗，起头和跟读各 3 段。每段至多 120 字符。会过滤可识别的昵称、账号、链接和提及。图片使用缩略图，不发送头像。</p>
          <p>群聊单独成批，较大任务会拆分。要重写已有文案，请关闭「只补齐」并清空本次草稿。</p>
        </details>
        <div v-if="ready" class="batch-presets"><button class="btn btn-sm" :disabled="loading||busy||previewLoading||!owners.length" @click="showPreview">{{previewLoading?'正在准备预览…':'预览将发送的内容'}}</button><label>批次索引 <input v-model="previewIndex" aria-label="预览批次索引" type="number" min="0" :max="Math.max(0,(preview?.batchCount||1)-1)"></label></div>
        <details v-if="preview" open><summary>第 {{preview.batchIndex+1}} / {{preview.batchCount}} 批 · 请求内容与图片</summary><p>{{preview.note}}</p><div v-if="preview.thumbnails.length" class="batch-thumbnails"><figure v-for="(pic,i) in preview.thumbnails" :key="pic.url"><img :src="pic.url" :alt="'待识别图片 '+(i+1)"><figcaption>{{pic.cached?'复用缓存':'单独识别一次'}}</figcaption></figure></div><div class="batch-evidence"><article v-for="(entry,i) in preview.entries.filter(e=>e.contentEvidence.length)" :key="i"><strong>{{name(entry.member)}} · {{entry.label}}</strong><pre>{{JSON.stringify(entry.contentEvidence,null,2)}}</pre></article><p>另有 {{preview.entries.filter(e=>!e.contentEvidence.length).length}} 处仅使用统计事实；没有内容证据时不编造梗或画面。</p></div><details><summary>展开完整请求（统计、内容及写作要求）</summary><pre class="batch-payload">{{JSON.stringify(preview.messages,null,2)}}</pre></details></details>
      </section>
      </div>
      <AiCopyManual :context="context" :connection="profile" :selection="manualSelection" :disabled="busy||applying||loading" @imported="importManual"/>
      <section v-if="canEstimate" class="batch-cost" aria-label="批量成本预估">
        <div class="batch-section-head"><h2>费用预估</h2><RouterLink to="/settings?section=copy">配置模型价格</RouterLink></div>
        <p v-if="estimating" role="status">正在按已选成员和实际可见页面计算…</p>
        <p v-if="estimateError" role="alert" class="batch-error">{{estimateError}}</p>
        <template v-if="estimate">
          <p>{{includeGroup?'群聊 + ':''}}{{estimate.members}} 位成员 · 待生成 {{estimate.slots}} 处文案 · {{estimate.requests}} 次请求 · 跳过 {{estimate.skipped}} 处</p>
          <div class="batch-cost-total"><strong>{{estimate.range.low==null&&estimate.textRange?.low!=null?'文案预计':'预计费用'}} {{moneyRange(estimate.range.low==null?estimate.textRange:estimate.range,estimate.currency)}}</strong></div>
          <details class="desk-details">
            <summary>用量和估算依据</summary>
            <small>输入 {{estimate.lowerTokens.input?.toLocaleString()}}–{{estimate.conservativeTokens.input?.toLocaleString()}} tokens · 输出（含推理）{{estimate.lowerTokens.output?.toLocaleString()}}–{{estimate.conservativeTokens.output?.toLocaleString()}} tokens</small>
            <small>近期相似请求 {{estimate.historySamples}} 次 · 缓存读取字段覆盖 {{(estimate.cacheCoverage*100).toFixed(0)}}%。样本不足时范围较宽，开始后随实际用量更新。</small>
            <small v-if="estimate.imageRange?.requests">新增识图预计 {{moneyRange(estimate.imageRange,estimate.currency)}}（{{estimate.imageRange.samples}} 次识图样本）<span v-if="estimate.imageRange.low==null">，当前文案区间未包含识图费用</span>。</small>
          </details>
          <p v-if="estimate.cost==null">当前模型缺少价格，可在设置填写后估算。</p>
          <small>实际费用以服务商账单为准。</small>
        </template>
        <p v-if="estimate?.images&&contentMode&&analyzeImages">图片：缓存 {{estimate.images.cached}} 张 · 新增识别 {{estimate.images.new}} 张 · 素材未获取 {{estimate.images.missing}} 张 · 超出上限 {{estimate.images.omitted}} 张。</p>
        <p v-for="note in estimate?.notesExtra||[]" :key="note" class="batch-quality">{{note}}</p>
        <AiUsage :report-id="context.report_id" :revision="usageRevision"/>
      </section>
      <AiJobBudget v-if="job" :job="job"/>
      <p v-for="(warning,i) in job?.warnings||[]" :key="i" class="batch-quality">{{warning}}</p>
      <p v-if="error" class="batch-error" role="alert">{{error}}</p><p v-if="message" role="status">{{message}}</p><p v-if="storageError" class="batch-error" role="alert">{{storageError}}</p>
      <section v-if="Object.keys(drafts).length||busy" class="batch-review">
        <div class="batch-section-head"><h2>文案草稿 <span class="pill num">{{Object.keys(drafts).length}} 处</span></h2><button class="btn btn-sm btn-ghost" :disabled="busy||applying" @click="clearDrafts">清空本次草稿</button></div>
        <div class="batch-owner-list"><button v-for="owner in [...new Set([...owners,...Object.values(drafts).map(d=>d.member)])]" :key="owner" class="batch-owner" :class="{on:reviewOwner===owner}" :disabled="busy||applying" @click="inspect(owner)"><span>{{name(owner)}}</span><small>{{rowStatus(owner)}}</small></button></div>
        <p v-if="reviewLoading">正在核对当前成员的草稿…</p>
        <p v-else-if="!reviewRows.length">「{{name(reviewOwner)}}」暂无本次草稿。</p>
        <article v-for="d in reviewRows" :key="d.id" class="batch-draft"><strong>{{name(d.member)}} · {{d.label}}</strong><textarea v-model="d.text" class="input" rows="2" :disabled="busy||applying" :aria-label="name(d.member)+'的'+d.label"></textarea><small :class="{'batch-error':!valid(d)}">{{Array.from(d.text).length}} / {{d.maxChars}} 字符<span v-if="d.targetChars"> · 建议 {{d.targetChars}} 字符内</span> · 留空沿用主题默认</small><p v-if="repetition[d.id]" class="batch-quality">{{repetition[d.id]}}</p><p v-if="d.notice" class="batch-quality">{{d.notice}}</p></article>
      </section>
    </div>
    <footer class="batch-footer"><div><small v-if="!ready">请配置 AI 接口，或用外部 AI 生成。</small><small v-else>{{ applicable.length }} 处草稿可采用</small></div><div class="batch-actions"><button v-if="busy&&job" class="btn btn-sm" :disabled="job.status==='pausing'" @click="pause">{{job.status==='pausing'?'在途完成后暂停':'暂停后续生成'}}</button><button v-else-if="ready" class="btn" :disabled="loading||submitting||applying||!ready||!owners.length||estimating||(!canResume&&estimate?.slots===0)" @click="generate()">{{canResume?'继续生成剩余':'开始批量生成'}}</button><button v-if="ready&&canResume&&job?.failedImages" class="btn btn-sm" :disabled="busy||applying" @click="generate(true)">跳过剩余识图，继续文案</button><button class="btn btn-primary" :disabled="busy||applying||!applicable.length" @click="apply">{{applying?'正在采用…':'采用 '+applicable.length+' 处文案'}}</button></div></footer>
  </div>
</template>

<style scoped>
.batch-selection > div:first-child { margin-bottom: 10px; }
.batch-options > .desk-details { margin-bottom: 10px; }
.batch-cost .desk-details { margin-block: 8px; }
.batch-cost .desk-details small { display: block; }
.batch-options>label{display:block;margin:8px 0}.batch-options select{padding:4px 8px;background:var(--panel,var(--bg));color:var(--fg);border:1px solid var(--border);border-radius:6px}.batch-evidence{max-height:300px;overflow:auto}.batch-evidence article{padding:8px 0;border-top:1px solid var(--border)}.batch-evidence pre{font:inherit;font-size:12px;white-space:pre-wrap;overflow-wrap:anywhere;margin:4px 0}.batch-payload{max-height:350px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere;font-size:11px}.batch-thumbnails{display:flex;gap:8px;max-height:160px;overflow:auto}.batch-thumbnails figure{margin:0;flex:none;font-size:10px}.batch-thumbnails img{width:90px;height:90px;object-fit:contain}.batch-body{display:flex;flex-direction:column;flex:1;min-height:0}.batch-scroll{flex:1;overflow:auto;padding:18px 24px;font-size:13px;line-height:1.7}.batch-scope,.batch-presets,.batch-section-head,.batch-cost-total,.batch-footer,.batch-actions{display:flex;align-items:center;flex-wrap:wrap;gap:12px}.batch-scope{padding-bottom:16px}.batch-selection,.batch-cost,.batch-review{border:1px solid var(--border);border-radius:10px;padding:16px;margin-bottom:16px}.batch-selection p{margin:4px 0 12px;color:var(--muted);font-size:12px}.batch-presets{gap:8px;margin-bottom:12px}.batch-presets input{width:64px;border:1px solid var(--border);border-radius:6px;padding:4px;background:var(--panel,var(--bg));color:var(--fg)}.batch-roster{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));max-height:180px;overflow:auto;margin-top:8px}.batch-roster>label{display:flex;align-items:center;gap:8px;padding:7px 8px;border-bottom:1px solid var(--border)}.batch-roster small{margin-left:auto;color:var(--muted);white-space:nowrap}.batch-member-name{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:65%}.batch-rank{color:var(--muted);font-size:11px;font-variant-numeric:tabular-nums;min-width:20px}.batch-section-head{justify-content:space-between}.batch-cost{background:var(--bg-soft,var(--bg))}.batch-cost-total strong{font-size:19px}.batch-cost-total span,.batch-cost small{color:var(--muted);font-size:12px}.batch-cost>small{display:block}.batch-error{color:#c84444;white-space:pre-line;overflow-wrap:anywhere}.batch-progress{padding:12px 16px;background:var(--bg-soft,var(--bg));border-radius:8px;margin-bottom:12px}.batch-progress p{margin:4px 0}.batch-progress progress{width:100%;accent-color:var(--accent,#4255ed)}.batch-owner-list{display:flex;gap:8px;max-height:150px;overflow:auto;flex-wrap:wrap;margin:12px 0}.batch-owner{padding:7px 12px;background:var(--panel,var(--bg));color:var(--fg);border:1px solid var(--border);border-radius:6px;display:flex;flex-direction:column;align-items:flex-start;cursor:pointer;max-width:220px}.batch-owner span{max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.batch-owner.on{border-color:var(--accent,#4255ed);background:var(--bg-soft)}.batch-owner small{color:var(--muted);font-size:11px}.batch-draft{padding:12px 0;border-top:1px solid var(--border)}.batch-draft textarea{display:block;width:100%;margin:8px 0;font:inherit;resize:vertical}.batch-quality{color:#8a6828;font-size:12px}.batch-footer{flex:none;justify-content:space-between;border-top:1px solid var(--border);padding:14px 24px;background:var(--panel,var(--bg))}.batch-footer small{display:block;color:var(--muted);font-size:11px}.batch-actions{gap:8px}@media(max-width:650px){.batch-scroll{padding:12px}.batch-roster{grid-template-columns:1fr}.batch-footer{padding:12px}.batch-presets{gap:6px}.batch-footer>div{width:100%}.batch-actions{justify-content:flex-end}}
.batch-setup { display: grid; grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr); gap: 14px; margin-bottom: 16px; align-items: start; }
.batch-setup .batch-selection { min-width: 0; margin: 0; }
.batch-scroll h2 { margin: 0 0 10px; font-size: 15px; color: var(--fg); }
.batch-section-head h2 { margin: 0; }
.batch-audience > .batch-section-head { margin-bottom: 10px; }
.batch-audience > .input { width: 100%; }
.batch-scope { gap: 6px 14px; padding-bottom: 12px; margin-bottom: 12px; border-bottom: 1px solid var(--border); }
.batch-roster { border: 1px solid var(--border); border-radius: 6px; }
.batch-options .desk-note { margin-block: 12px; }
.batch-options .desk-details .batch-presets { margin: 10px 0 6px; }
.batch-options > .batch-presets { margin-bottom: 0; }
@media (max-width: 820px) { .batch-setup { grid-template-columns: 1fr; } }
</style>
