<script setup lang="ts">
import { localDiagnostic, readDiagnostic, surfaceDiagnostic } from '../lib/diagnostics'
import WorkspaceIcon from '../components/WorkspaceIcon.vue'
import MemberFilterPanel from '../components/MemberFilterPanel.vue'
import WordChanges from '../components/WordChanges.vue'
import {computed,nextTick,onBeforeUnmount,watch,ref} from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRouter } from 'vue-router'
import { fetchAnalysisMembers } from '../api/analysis'
import {API_BASE,fetchLocal,readError,requestJSON} from '../api/http'
import {contextProgressLabel,readContextStream,type ContextProgress} from '../lib/context-stream'
import {expressionView,orderExpressions,type ExpressionView,type ExpressionOrder} from '../lib/expression-review'
import {expressionForms,highlighted,parseRule,ruleNames,ruleRows,ruleDomain,ruleValueLabel,rulesFromRows,rulesKey,type AuditDomain,type RuleKind,type RuleRow,type Rules} from '../lib/text-audit'
import type { MemberFilterResponse } from '../types/analysis'
type Evidence={source:string;kind:string;label:string;value:number|string;unit?:string;numerator?:number;denominator?:number}
type Candidate={supportScope?:string;domain:AuditDomain;word:string;count:number;counts?:Record<string,number>;wordFrequency?:number|null;deduplicatedWordFrequency?:number|null;sources:string[];reasons?:string[];warnings?:string[];evidence?:Evidence[];variants?:{text:string;count:number}[];expressionFamilies?:FamilyGroup[]}
type FamilyGroup={id:string;template:string;members:{text:string;count:number}[];count:number;senders:number;days:number;bursts:number;scope?:'group'|'subset';reviewStatus:string;evidence:Record<string,unknown>}
type Review=Rules&{hasParent?:boolean;total?:number;hasMore?:boolean;availableSources?:string[];analysisId:string;token:string;confirmed:boolean;candidates:Candidate[];familyGroups?:FamilyGroup[];excludedMemberCount?:number}
type Context={analysisId:string;word:string;available:boolean;reason:string|null;totalMatches:number;matchedMessages:number;independentMatches?:number;independentMessages?:number;embeddedMatches?:number;embeddedMessages?:number;exampleScope?:'independent-numeric'|'variant'|'counted-word';relatedExpressions?:{word:string;count:number;embeddedMatches:number;embeddedMessages:number}[];examples:{id:string;name:string;senderKey?:string;time:string;text:string;highlights:{start:number;end:number}[];tokens:string[];analysisText:string;truncated:boolean}[];hasMore:boolean}
type Preview={original:string;before:{text:string;tokens:string[]};after:{text:string;tokens:string[]};changed:boolean}
const catalogBusy=ref(false)
let catalogRequest=0,catalogTimer:ReturnType<typeof setTimeout>|undefined,catalogAbort:AbortController|undefined
const props=defineProps<{id:string}>(),router=useRouter()
const review=ref<Review|null>(null),error=ref(''),message=ref(''),busy=ref(false),operation=ref(''),query=ref(''),source=ref('all'),page=ref(0)
const rules=ref<RuleRow[]>([]),selected=ref<string[]>([]),active=ref(''),context=ref<Context|null>(null),contextBusy=ref(false),contextError=ref(''),preview=ref<Preview|null>(null),previewBusy=ref(false),previewError=ref('')
const editor=ref<RuleRow>({kind:'join',word:'',value:''}),processing=ref<RuleKind|'keep'>('keep'),ruleError=ref(''),sample=ref(''),contextVariantOnly=ref(false)
const locked=computed(()=>busy.value||previewBusy.value)
const candidateList=ref<HTMLElement|null>(null),detailBody=ref<HTMLElement|null>(null),exampleList=ref<HTMLElement|null>(null)
const rulePanel=ref<HTMLDetailsElement|null>(null),previewPanel=ref<HTMLDetailsElement|null>(null),ruleValue=ref<HTMLInputElement|null>(null)
const ruleFormOpen=ref(false),showTokens=ref(false),newExamplesFrom=ref(-1),exampleNotice=ref('')
const customOpen=ref(false),customWord=ref(''),customInput=ref<HTMLInputElement|null>(null)
const mergeIntoHere=ref(false),mergeQuery=ref(''),mergeSelections=ref<string[]>([]),mergeResults=ref<Candidate[]>([])
const mergeBusy=ref(false),mergeError=ref(''),splitSelections=ref<string[]>([])
const rememberedCandidate=ref<Candidate>()
const contextOffset=ref(0),evidenceWord=ref('')
const rawWordContext=ref(false)
const countedWordContext=computed(()=>domain.value==='word'&&!rawWordContext.value)
const contextCount=computed(()=>context.value?.examples.length||0)
const pageSize=40,catalogBatch=pageSize*5,examplePageSize=5,maxExamples=20
const domain=ref<AuditDomain>('word')
const wordOrder=ref<'cloud'|'count'>('cloud')
const memeView=ref<ExpressionView>('expression'),memeOrder=ref<ExpressionOrder>('recap')
const contextProgress=ref<ContextProgress>({stage:'source'}),contextElapsed=ref(0),contextStatus=ref('')
const memberModalOpen=ref(false),memberLoading=ref(false),memberError=ref(''),memberData=ref<MemberFilterResponse|null>(null)
const draftExcludeSelf=ref<string[]>([]),draftExcludeAll=ref<string[]>([]),focusMemberPid=ref('')
let memberRequest=0
let generation=0,contextRequest=0,previewRequest=0,loadAbort:AbortController|undefined,contextAbort:AbortController|undefined,previewAbort:AbortController|undefined
const sourceNames:Record<string,string>={'word.cloud':'常用词','word.abbrev':'缩写','word.kaomoji':'颜文字','word.pairs':'相邻词组','meme.hot':'热门表达候选','meme.numeric':'数字串','meme.stats':'表达候选'}
const allDomainCandidates=computed(()=>review.value?.candidates.filter(row=>row.domain===domain.value)||[])
const domainCandidates=computed(()=>allDomainCandidates.value.filter(row=>domain.value==='word'||expressionView(row.word)===memeView.value))
function matchesQuery(row:Candidate){const q=query.value.trim().toLocaleLowerCase();return [row.word,...(row.variants||[]).map(v=>v.text),...(row.expressionFamilies||[]).flatMap(f=>[f.template,...f.members.map(m=>m.text)])].some(text=>text.toLocaleLowerCase().includes(q))}
function wordKey(word:string){return word.replace(/[A-Z]/g,char=>char.toLowerCase())}
function sameWord(left:string,right:string,scope:AuditDomain=domain.value){return scope==='word'?wordKey(left)===wordKey(right):left===right}
function rulesForWord(word:string,scope:AuditDomain=domain.value){return rules.value.filter(row=>ruleDomain(row)===scope&&sameWord(row.word,word,scope))}
const independentNumeric=computed(()=>domain.value==='meme'&&context.value?.exampleScope==='independent-numeric')
const emptyContextMessage=computed(()=>independentNumeric.value&&context.value?.totalMatches?context.value.independentMatches===0?'这个数字的用法均已计入相关表达，在此不重复列例句。请点击相关表达查阅原文。':'当前没有可展示的独立数字例句，可以继续查阅相关表达。':'没有找到可展示的原文。可以换一个写法查询。')
const activeRules=computed(()=>rulesForWord(evidenceWord.value))
const activeRuleText=computed(()=>activeRules.value.map(row=>ruleNames[row.kind]+(row.value?' → '+ruleValueLabel(row):'')).join('、'))
const evidenceCandidate=computed(()=>allDomainCandidates.value.find(row=>sameWord(row.word,evidenceWord.value))
  ?? (rememberedCandidate.value?.domain===domain.value&&sameWord(rememberedCandidate.value.word,evidenceWord.value)?rememberedCandidate.value:undefined))
const wordObservations=computed(()=>{
 const row=evidenceCandidate.value
 if(!row||domain.value!=='word')return []
 return ['word.cloud::main','word.cloud::dedup','word.abbrev::main','word.kaomoji::main','word.pairs::main']
   .map(ref=>({ref,label:countLabel(ref),value:countFor(row,ref)})).filter(item=>item.value!==null)
})
const availableForms=computed(()=>[...new Map((evidenceCandidate.value?.variants||[])
  .filter(form=>!sameWord(form.text,evidenceWord.value)&&expressionView(form.text)==='expression')
  .map(form=>[form.text,form])).values()])
const isMerge=computed(()=>processing.value==='merge'||processing.value==='mergeMeme')
const excludedRule=computed(()=>activeRules.value.find(row=>row.kind==='exclude'||row.kind==='excludeMeme'))
const typeLabel=computed(()=>domain.value==='word'?'词语':memeView.value==='numeric'?'数字':'表达')
const customAllowed=computed(()=>domain.value==='word'||memeView.value==='expression')
const customLabel=computed(()=>domain.value==='word'?'添加自定义词':'添加自定义表达')
const canSplit=computed(()=>domain.value==='word'||availableForms.value.length>0)
const customUnmatched=computed(()=>domain.value==='meme'&&context.value?.available&&context.value.matchedMessages===0
  &&activeRules.value.some(row=>row.kind==='addMeme'))
const recapOrder=computed(()=>domain.value==='meme'&&memeView.value==='expression'&&memeOrder.value==='recap')
const filtered=computed(()=>{
 const rows=domainCandidates.value.filter(row=>matchesQuery(row)&&(source.value==='all'||row.sources.includes(source.value)||source.value in (row.counts||{})))
 if(!recapOrder.value)return review.value?.availableSources ? rows : orderExpressions(rows,'count',countFor)
 // Diversify expressions within each fetched batch. Appending the next one
 // must never move unseen items back onto pages the user has already read.
 const ordered:Candidate[]=[]
 for(let i=0;i<rows.length;i+=catalogBatch)ordered.push(...orderExpressions(rows.slice(i,i+catalogBatch),'recap',countFor))
 return ordered
})
const totalCount=computed(()=>review.value?.total??filtered.value.length)
const pageCount=computed(()=>Math.max(1,Math.ceil(totalCount.value/pageSize)))
const visible=computed(()=>filtered.value.slice(page.value*pageSize,(page.value+1)*pageSize))
const sourceOptions=computed(()=>review.value?.availableSources??[...new Set(domainCandidates.value.flatMap(row=>[...row.sources,...Object.keys(row.counts||{})]))])
const draft=computed(()=>{try{return {value:rulesFromRows(rules.value),error:''}}catch(e){return {value:null,error:err(e)}}})
const changed=computed(()=>!!review.value&&(!draft.value.value||rulesKey(draft.value.value)!==rulesKey(review.value)))
const savedRules=computed(()=>review.value?ruleRows(review.value):[])
function ruleId(row:RuleRow){return JSON.stringify([row.kind,row.word,ruleValueLabel(row)])}
function ruleKey(row:RuleRow){return row.kind+'\0'+(ruleDomain(row)==='word'?wordKey(row.word):row.word)}
const pendingRemovals=computed(()=>savedRules.value.filter(saved=>!rules.value.some(row=>ruleKey(row)===ruleKey(saved))))
const pendingCount=computed(()=>{
  const saved=new Map(savedRules.value.map(row=>[ruleKey(row),ruleId(row)]))
  const next=new Map(rules.value.map(row=>[ruleKey(row),ruleId(row)]))
  return [...new Set([...saved.keys(),...next.keys()])].filter(key=>saved.get(key)!==next.get(key)).length
})
function sortedMemberKey(list:string[]){return [...new Set(list)].sort().join('\0')}
const memberChanged=computed(()=>{
  if(!memberData.value)return false
  return sortedMemberKey(draftExcludeSelf.value)!==sortedMemberKey(memberData.value.excludeUins||[])
    || sortedMemberKey(draftExcludeAll.value)!==sortedMemberKey(memberData.value.excludeInteractionUins||[])
})
const shieldedMemberCount=computed(()=>review.value?.excludedMemberCount??0)
const draftShieldedCount=computed(()=>new Set([...draftExcludeSelf.value,...draftExcludeAll.value]).size)
let resumeReview: {domain:AuditDomain;kind:ExpressionView;word:string}|undefined
let committedNavigation = false
function canLeave() {
  if (committedNavigation) return true
  if (busy.value && review.value) return false
  return !changed.value || window.confirm('审核规则有未应用的改动。放弃这些改动并离开？')
}
onBeforeRouteLeave(canLeave)
onBeforeRouteUpdate((to, from) => to.path === from.path || canLeave())
function err(e:unknown){return e instanceof Error?e.message:String(e)}
function countLabel(ref:string){if(ref.includes('::family::'))return '句式家族命中';if(ref.startsWith('meme.stats::')&&ref.endsWith('::allCandidates'))return '全部表达候选池命中';if(ref.startsWith('meme.stats::')&&ref.endsWith('::suppressedCandidates'))return '被抑制候选池命中';if(ref==='word.cloud::main')return '最终词频';if(ref==='word.cloud::dedup')return '去复读词频';if(ref.startsWith('word.pairs::'))return '相邻候选';if(ref.startsWith('meme.hot::'))return '热门表达候选命中';if(ref.startsWith('meme.'))return (sourceNames[ref.split('::')[0]!]||ref)+'命中';return (sourceNames[ref.split('::')[0]!]||ref)+'命中'}
function countSource(row?:Candidate){
 if(source.value!=='all')return source.value
 if(domain.value==='word')return ['word.cloud::main','word.cloud::dedup','word.abbrev::main','word.kaomoji::main'].find(ref=>row?.counts?.[ref]!=null)||'word.cloud::main'
 const hot='meme.hot::main',stats='meme.stats::main::allCandidates'
 const refs=row?.supportScope==='review_positions'?[hot,stats]:[stats,hot]
 return [...refs,'meme.numeric::main',...Object.keys(row?.counts||{})].find(ref=>row?row.counts?.[ref]!=null:sourceOptions.value.includes(ref))||hot
}
function countFor(row:Candidate,ref=countSource(row)){const value=row.counts?.[ref]??(ref==='word.cloud::main'?row.wordFrequency:ref==='word.cloud::dedup'?row.deduplicatedWordFrequency:null);return typeof value==='number'&&Number.isFinite(value)?value:null}
function countRows(row:Candidate){const keys=[...new Set([...(domain.value==='word'?['word.cloud::main']:[]),...row.sources,...Object.keys(row.counts||{})])];return keys.map(ref=>({ref,label:countLabel(ref),value:countFor(row,ref)}))}
function usageSummary(row:Candidate){const ref=countSource(row),observed=(row.evidence||[]).filter(item=>item.source===ref);return ['senders','days','reuse_episodes'].flatMap(kind=>{const item=observed.find(value=>value.kind===kind);return item?[String(item.value)+({senders:' 人使用',days:' 天出现',reuse_episodes:' 个复用时段'}[kind]||'')]:[]}).join(' · ')}
function evidenceValue(item:Evidence){return String(item.value)+(item.unit||'')+(item.denominator!=null?'（'+item.numerator+' / '+item.denominator+'）':'')}
function abortRead(){contextAbort?.abort();previewAbort?.abort();contextRequest++;previewRequest++;contextBusy.value=false;previewBusy.value=false}
function invalidate(){preview.value=null;previewError.value='';previewAbort?.abort();previewRequest++;previewBusy.value=false}
function catalogParams(offset=0){
 const order=domain.value==='word'&&source.value==='all'?wordOrder.value:'count'
 const params=new URLSearchParams({domain:domain.value,q:query.value.trim(),admitted:'true',limit:String(catalogBatch),offset:String(offset),order})
 if(domain.value==='meme')params.set('kind',memeView.value)
 if(source.value!=='all')params.set('source',source.value)
 return params
}
async function load(id:string){
 const version=++generation
 const resume=resumeReview
 resumeReview=undefined
 clearTimeout(catalogTimer);catalogAbort?.abort();catalogRequest++;catalogBusy.value=false
 loadAbort?.abort();abortRead();loadAbort=new AbortController();review.value=null;domain.value=resume?.domain??'word';memeView.value=resume?.kind??'expression';memeOrder.value='recap';busy.value=true;operation.value='正在读取文字审核';error.value='';active.value='';context.value=null;contextError.value='';exampleNotice.value='';evidenceWord.value='';ruleFormOpen.value=false;showTokens.value=false;contextVariantOnly.value=false;previewError.value='';ruleError.value='';message.value='';sample.value='';rules.value=[];selected.value=[];query.value='';source.value='all';rememberedCandidate.value=undefined;customOpen.value=false;preview.value=null;processing.value='keep';editor.value={kind:'join',word:'',value:''}
 memberModalOpen.value=false;memberLoading.value=false;memberError.value='';memberData.value=null;draftExcludeSelf.value=[];draftExcludeAll.value=[];focusMemberPid.value='';memberRequest++
 wordOrder.value='cloud'
 const params=catalogParams()
 try{const next=await requestJSON<Review>('/analysis/'+encodeURIComponent(id)+'/text-review?'+params,{signal:loadAbort.signal});if(version!==generation)return;review.value={...next,joinedWords:next.joinedWords||[],splitWords:next.splitWords||{},excludedMemes:next.excludedMemes||[]};rules.value=ruleRows(review.value);page.value=0}
 catch(e){if(version===generation&&!(e instanceof DOMException&&e.name==='AbortError'))error.value=err(e)}finally{committedNavigation=false;if(version===generation){busy.value=false;operation.value=''}}
 if(version===generation&&resume?.word&&domainCandidates.value.some(row=>sameWord(row.word,resume.word)))void inspect(resume.word)
}
async function loadCatalog(more=false){
 if(!review.value)return
 const version=generation,request=++catalogRequest
 catalogAbort?.abort();catalogAbort=new AbortController();catalogBusy.value=true
 const queryParams=catalogParams(more?review.value.candidates.length:0)
 try{const next=await requestJSON<Review>('/analysis/'+encodeURIComponent(props.id)+'/text-review?'+queryParams,{signal:catalogAbort.signal});if(version!==generation||request!==catalogRequest)return
 review.value={...review.value,candidates:more?[...review.value.candidates,...next.candidates]:next.candidates,
   availableSources:more?review.value.availableSources:next.availableSources,total:next.total,hasMore:next.hasMore,familyGroups:next.familyGroups}
 if(!more)page.value=0
 }catch(e){if(request===catalogRequest&&!(e instanceof DOMException&&e.name==='AbortError'))error.value=err(e)}finally{if(request===catalogRequest)catalogBusy.value=false}
}
watch([query,domain,memeView,source,wordOrder],([term],[previous])=>{
 clearTimeout(catalogTimer);catalogAbort?.abort();catalogRequest++
 if(!review.value)return
 catalogBusy.value=true
 catalogTimer=setTimeout(()=>void loadCatalog(),term===previous?0:250)
})
watch(()=>props.id,id=>void load(id),{immediate:true})
function resetListScroll(){if(candidateList.value)candidateList.value.scrollTop=0}
watch(page,resetListScroll,{flush:'post'})
watch([query,source,memeOrder,wordOrder],()=>{page.value=0;void nextTick(resetListScroll)})
watch(pageCount,count=>{if(page.value>=count)page.value=count-1})
async function nextPage(){
 const next=page.value+1
 if(next*pageSize>=filtered.value.length&&review.value?.hasMore){
  const pending=loadCatalog(true)
  const request=catalogRequest
  await pending
  if(request!==catalogRequest)return
 }
 if(next*pageSize<filtered.value.length)page.value=next
}
watch([domain,memeView],()=>{
 abortRead()
 active.value=''
 evidenceWord.value=''
 rememberedCandidate.value=undefined
 context.value=null
 contextVariantOnly.value=false
 contextError.value=''
 contextStatus.value=''
 exampleNotice.value=''
 query.value=''
 source.value='all'
 selected.value=[]
 page.value=0
 preview.value=null
 ruleError.value=''
 message.value=''
 syncEditor('')
})
watch(rules,invalidate,{deep:true})
watch(sample,()=>{preview.value=null;previewError.value='';previewAbort?.abort();previewRequest++;previewBusy.value=false})
function onWindowKeydown(event:KeyboardEvent){if(event.key==='Escape'&&memberModalOpen.value&&!busy.value)closeMemberModal()}
if(typeof window!=='undefined')window.addEventListener('keydown',onWindowKeydown)
onBeforeUnmount(()=>{if(typeof window!=='undefined')window.removeEventListener('keydown',onWindowKeydown);clearTimeout(catalogTimer);catalogAbort?.abort();generation++;loadAbort?.abort();abortRead()})
async function inspect(word:string,limit=examplePageSize,variantOnly=false,offset=0,preserveEvidence=false,rawWordSearch=false){
 const term=word.trim()
 if(busy.value||!term)return
 const append=offset>0
 if(!preserveEvidence&&!append)rawWordContext.value=rawWordSearch
 if(!preserveEvidence&&!append){
  rememberedCandidate.value=allDomainCandidates.value.find(row=>sameWord(row.word,term))
    ?? (sameWord(evidenceWord.value,term)&&rememberedCandidate.value?.domain===domain.value?rememberedCandidate.value:undefined)
  syncEditor(term);ruleError.value='';message.value=''
 }
 active.value=term
 if(!preserveEvidence&&!append)evidenceWord.value=term
 if(!append){context.value=null;if(detailBody.value)detailBody.value.scrollTop=0}
 contextOffset.value=offset
 contextVariantOnly.value=variantOnly&&domain.value==='meme'
 contextError.value='';contextStatus.value='';exampleNotice.value='';newExamplesFrom.value=-1
 contextProgress.value={stage:'source'};contextElapsed.value=0;contextBusy.value=true
 contextAbort?.abort();contextAbort=new AbortController()
 const request=++contextRequest,version=generation,id=props.id,requestedDomain=domain.value,signal=contextAbort.signal,started=Date.now()
 const current=()=>version===generation&&request===contextRequest&&requestedDomain===domain.value
 const timer=setInterval(()=>{if(current())contextElapsed.value=Math.floor((Date.now()-started)/1000)},1000)
 const params=new URLSearchParams({stream:'true',word:term,limit:String(limit),domain:requestedDomain})
 if(countedWordContext.value)params.set('counted','true')
 if(append)params.set('offset',String(offset))
 if(contextVariantOnly.value){
  params.set('variantOnly','true')
  if(evidenceCandidate.value?.supportScope==='review_positions')params.set('owner',evidenceWord.value)
 }
 try{
  const response=await fetchLocal(API_BASE+'/analysis/'+encodeURIComponent(id)+'/text-review/context?'+params,{signal})
  if(!response.ok)throw new Error(await readError(response))
  const result=await readContextStream<Context>(response,progress=>{if(current())contextProgress.value=progress},signal,
    value => {
      if (!current()) return
      const direct = readDiagnostic(value)
      if (direct) return surfaceDiagnostic(direct)
      if (value && typeof value === 'object' && (value as { localCode?: string }).localCode === 'client.invalid_response') {
        const meta = value as { status?: number; evidence?: Record<string, string | number> }
        surfaceDiagnostic(localDiagnostic('client.invalid_response', meta.status, undefined, meta.evidence))
      }
    })
  if(!current())return
  if(append&&context.value){
   newExamplesFrom.value=offset
   context.value={...result,examples:[...context.value.examples,...result.examples]}
   exampleNotice.value=result.examples.length?'新增 '+result.examples.length+' 条例句':'没有更多例句'
   await nextTick()
   if(!current())return
   exampleList.value?.querySelector('.new-examples-start')?.scrollIntoView({behavior:'smooth',block:'nearest'})
  }else context.value=result
 }catch(e){if(current()&&!(e instanceof DOMException&&e.name==='AbortError'))contextError.value=err(e)}
 finally{clearInterval(timer);if(current())contextBusy.value=false}
}
function inspectVariant(word:string,row:Candidate){return inspect(word,examplePageSize,row.supportScope==='validated_bodies'||row.supportScope==='review_positions',0,true)}
function loadMoreExamples(){
 if(!context.value?.hasMore||contextBusy.value)return
 const offset=context.value.examples.length
 if(offset<maxExamples)return inspect(active.value,Math.min(examplePageSize,maxExamples-offset),contextVariantOnly.value,offset,true)
}
function retryExamples(){
 const offset=contextOffset.value
 return inspect(active.value,Math.min(examplePageSize,maxExamples-offset),contextVariantOnly.value,offset,true)
}
function cancelContext(){contextAbort?.abort();contextRequest++;contextBusy.value=false;contextStatus.value='已取消查询。'}
async function inspectRelatedExpression(word:string){if(locked.value)return;const version=generation;abortRead();domain.value='meme';memeView.value='expression';await nextTick();if(version!==generation||domain.value!=='meme'||memeView.value!=='expression')return;await inspect(word)}
function syncEditor(word:string){
 ruleFormOpen.value=false
 customOpen.value=false
 processing.value='keep'
 editor.value={kind:'join',word,value:''}
}
function resetRules(){if(busy.value||!review.value)return;rules.value=ruleRows(review.value);syncEditor(evidenceWord.value);ruleError.value='';message.value='已撤销全部未应用修改。'}

function stageRules(updates:RuleRow[]){
 let next=[...rules.value]
 for(const update of updates){
  const row=parseRule(update)
  const scope=ruleDomain(row)
  const exclusion=row.kind==='exclude'||row.kind==='excludeMeme'
  next=next.filter(existing=>!(ruleDomain(existing)===scope&&sameWord(existing.word,row.word,scope)
    && (existing.kind===row.kind||(!exclusion&&scope==='word'&&['join','split','merge'].includes(existing.kind)))))
  next.push(row)
  if(row.kind==='merge'||row.kind==='mergeMeme'){
   for(let i=0;i<next.length;i++){
    const alias=next[i]!
    if(alias.kind===row.kind&&sameWord(alias.value,row.word,scope)){
     if(sameWord(alias.word,row.value,scope))throw new Error('请选择另一项作为最终名称。')
     next[i]={...alias,value:row.value}
    }
   }
   if(row.kind==='mergeMeme'){
    next=next.flatMap(existing=>{
     if(existing.kind!=='splitMeme'||existing.word!==row.value)return [existing]
     const forms=expressionForms(existing.value).filter(form=>form!==row.word)
     return forms.length?[{...existing,value:JSON.stringify(forms)}]:[]
    })
   }
  }
 }
 rulesFromRows(next)
 rules.value=next
}
function openCustom(){
 if(locked.value)return
 syncEditor(evidenceWord.value)
 customOpen.value=true
 customWord.value=query.value.trim()
 ruleError.value=''
 void nextTick(()=>customInput.value?.focus())
}
function saveCustom(){
 if(locked.value||!customAllowed.value)return
 const word=customWord.value.trim()
 try{
  const kind=domain.value==='word'?'join':'addMeme'
  stageRules([{kind,word,value:''}])
  query.value=''
  void inspect(word)
  message.value=kind==='join'?'已加入待应用修改。重新统计时按一个词计数。':'已加入待应用修改。应用后按命中的消息统计。'
 }catch(e){ruleError.value=err(e)}
}
function chooseRule(kind:RuleKind,intoHere=false){
 const word=evidenceWord.value
 processing.value=kind
 editor.value={kind,word,value:rulesForWord(word).find(row=>row.kind===kind)?.value||''}
 ruleError.value=''
 if(kind==='exclude'||kind==='excludeMeme'){
  if(excludedRule.value){
   rules.value=rules.value.filter(row=>row!==excludedRule.value)
   syncEditor(word)
   message.value='已撤销移出统计。'
  }else saveRule()
  return
 }
 mergeIntoHere.value=intoHere
 mergeQuery.value=''
 mergeSelections.value=intoHere?selected.value.filter(value=>!sameWord(value,word)):[]
 if(!intoHere&&editor.value.value&&isMerge.value)mergeSelections.value=[editor.value.value]
 splitSelections.value=kind==='splitMeme'&&editor.value.value?expressionForms(editor.value.value):[]
 ruleFormOpen.value=true
 void nextTick(()=>ruleValue.value?.focus())
}
const splitForms=computed(()=>[...new Set([...availableForms.value.map(form=>form.text),...splitSelections.value])])
const mergeOptions=computed(()=>mergeResults.value.filter(row=>row.domain===domain.value
 && (domain.value==='word'||expressionView(row.word)==='expression')&&!sameWord(row.word,editor.value.word)
 && !rulesForWord(row.word).some(rule=>rule.kind==='exclude'||rule.kind==='excludeMeme'
   || ((rule.kind==='merge'||rule.kind==='mergeMeme')&&(!mergeIntoHere.value||rule.value!==editor.value.word)))))
watch([mergeQuery,ruleFormOpen,isMerge,domain,()=>props.id],(_values,_old,onCleanup)=>{
 mergeResults.value=[];mergeError.value='';mergeBusy.value=false
 if(!ruleFormOpen.value||!isMerge.value)return
 const controller=new AbortController()
 const params=new URLSearchParams({domain:domain.value,q:mergeQuery.value.trim(),admitted:'true',limit:'40'})
 if(domain.value==='meme')params.set('kind','expression')
 mergeBusy.value=true
 const timer=setTimeout(async()=>{
  try{
   const result=await requestJSON<Review>('/analysis/'+encodeURIComponent(props.id)+'/text-review?'+params,{signal:controller.signal})
   if(!controller.signal.aborted)mergeResults.value=result.candidates
  }catch(e){if(!controller.signal.aborted)mergeError.value=err(e)}
  finally{if(!controller.signal.aborted)mergeBusy.value=false}
 },mergeQuery.value?200:0)
 onCleanup(()=>{clearTimeout(timer);controller.abort()})
})
function selectMerge(word:string){
 if(mergeIntoHere.value){
  mergeSelections.value=mergeSelections.value.includes(word)?mergeSelections.value.filter(value=>value!==word):[...mergeSelections.value,word]
 }else mergeSelections.value=[word]
}
const mergeTarget=computed(()=>mergeIntoHere.value?editor.value.word:mergeSelections.value[0])
const mergeSources=computed(()=>mergeIntoHere.value?mergeSelections.value:[editor.value.word])
function saveRule(){
 if(busy.value)return
 ruleError.value=''
 const row={...editor.value}
 try{
  if(isMerge.value){
   const target=mergeTarget.value
   if(!target||!mergeSources.value.length)throw new Error('请选择要合并的条目。')
   stageRules(mergeSources.value.map(word=>({kind:row.kind,word,value:target})))
   selected.value=[]
  }else{
   if(row.kind==='splitMeme')row.value=JSON.stringify(splitSelections.value)
   stageRules([row])
  }
  syncEditor(evidenceWord.value)
  message.value='已加入待应用修改。'
 }catch(e){ruleError.value=err(e)}
}
async function editRule(index:number){
 const rule=rules.value[index]
 if(busy.value||!rule)return
 const version=generation
 domain.value=ruleDomain(rule)
 if(domain.value==='meme')memeView.value=expressionView(rule.word)
 await nextTick()
 if(version!==generation)return
 void inspect(rule.word)
 if(['split','merge','splitMeme','mergeMeme'].includes(rule.kind))chooseRule(rule.kind)
 if(rulePanel.value)rulePanel.value.open=false
 await nextTick()
 document.getElementById('audit-rule-editor')?.scrollIntoView({behavior:'smooth',block:'nearest'})
}
function removeRule(index:number){
 const row=rules.value[index]
 if(busy.value||!row)return
 const saved=savedRules.value.find(item=>ruleKey(item)===ruleKey(row))
 rules.value=rules.value.flatMap((item,i)=>i!==index?[item]:saved&&ruleId(saved)!==ruleId(row)?[saved]:[])
 syncEditor(evidenceWord.value)
}
function restoreRule(row:RuleRow){
 try{
  const next=[...rules.value,row]
  rulesFromRows(next)
  rules.value=next
  ruleError.value=''
 }catch(e){ruleError.value=err(e)}
}
function excludeSelected(){
 if(busy.value)return
 const kind=domain.value==='meme'?'excludeMeme':'exclude'
 try{
  stageRules(selected.value.map(word=>({kind,word,value:''})))
  selected.value=[]
  syncEditor(evidenceWord.value)
  message.value='已将所选项加入待应用修改。'
 }catch(e){ruleError.value=err(e)}
}
async function rememberWord() {
  const joined = activeRules.value.find(row => row.kind === 'join')
  if (locked.value || !joined) return
  const word = joined.word.trim()
  const version = generation
  busy.value = true
  operation.value = '正在保存到本群词库'
  ruleError.value = ''
  message.value = ''
  try {
    await requestJSON('/analysis/' + encodeURIComponent(props.id) + '/text-review/remember-word', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ word }),
    })
    if (version === generation) message.value = '已加入本群词库，下次为这个群新建报告时会使用。'
  } catch (e) {
    if (version === generation) ruleError.value = err(e)
  } finally {
    if (version === generation) {
      busy.value = false
      operation.value = ''
    }
  }
}
async function tryExample(original:string){
 sample.value=original;preview.value=null
 if(rulePanel.value)rulePanel.value.open=true
 if(previewPanel.value)previewPanel.value.open=true
 await nextTick()
 previewPanel.value?.scrollIntoView({behavior:'smooth',block:'nearest'})
}
async function previewDraft(){
 if(busy.value||domain.value!=='word'||!review.value||!draft.value.value)return;previewBusy.value=true;previewError.value='';previewAbort?.abort();previewAbort=new AbortController();const request=++previewRequest,version=generation
 try{const result=await requestJSON<Preview>('/analysis/'+encodeURIComponent(props.id)+'/text-review/preview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:review.value.token,text:sample.value||undefined,joinedWords:draft.value.value.joinedWords,splitWords:draft.value.value.splitWords,mergedWords:draft.value.value.mergedWords,excludedWords:draft.value.value.excludedWords}),signal:previewAbort.signal});if(version===generation&&request===previewRequest)preview.value=result}
 catch(e){if(version===generation&&request===previewRequest&&!(e instanceof DOMException&&e.name==='AbortError'))previewError.value=err(e)}finally{if(version===generation&&request===previewRequest)previewBusy.value=false}
}
async function apply(){
 if(busy.value||!review.value||!draft.value.value||!changed.value)return;busy.value=true;operation.value='正在应用规则并重新分析';abortRead();error.value='';const version=generation,id=props.id
 const merged=activeRules.value.find(row=>row.kind==='merge'||row.kind==='mergeMeme')
 try{const next=await requestJSON<{analysisId:string}>('/analysis/'+encodeURIComponent(id)+'/text-review',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:review.value.token,mergedMemes:{},splitMemes:{},addedMemes:[],...draft.value.value})});if(version!==generation)return;resumeReview={domain:domain.value,kind:memeView.value,word:merged?.value??evidenceWord.value};if(next.analysisId===id)await load(id);else { committedNavigation = true; await router.replace({ name: 'candidates', params: { id: next.analysisId } }) }}
 catch(e){if(version===generation)error.value=err(e)}finally{committedNavigation=false;if(version===generation){busy.value=false;operation.value=''}}
}
async function confirm(){
 if(busy.value||!review.value||changed.value)return;busy.value=true;operation.value='正在确认审核';abortRead();error.value='';const version=generation,id=props.id
 try{await requestJSON('/analysis/'+encodeURIComponent(id)+'/text-review/confirm',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:review.value.token})});if(version===generation) { review.value.confirmed = true; committedNavigation = true; await router.push({ name: 'editor', params: { id } }) }}catch(e){if(version===generation)error.value=err(e)}finally{committedNavigation=false;if(version===generation){busy.value=false;operation.value=''}}
}
async function loadMembers(force=false){
 if(memberData.value&&!force)return
 const version=generation,req=++memberRequest
 memberLoading.value=true;memberError.value=''
 try{
  const res=await fetchAnalysisMembers(props.id)
  if(version!==generation||req!==memberRequest)return
  memberData.value=res
  draftExcludeSelf.value=[...(res.excludeUins||[])]
  draftExcludeAll.value=[...(res.excludeInteractionUins||[])]
 }catch(e){
  if(version===generation&&req===memberRequest)memberError.value=err(e)
 }finally{
  if(version===generation&&req===memberRequest)memberLoading.value=false
 }
}
async function openMemberFilter(focusPid=''){
 focusMemberPid.value=focusPid
 memberError.value=''
 memberModalOpen.value=true
 await loadMembers()
 if(focusPid&&memberData.value){
  const inSelf=draftExcludeSelf.value.includes(focusPid)
  const inAll=draftExcludeAll.value.includes(focusPid)
  if(!inSelf&&!inAll){
   draftExcludeAll.value=[...draftExcludeAll.value,focusPid]
  }
 }
}
function closeMemberModal(){
 if(busy.value)return
 memberModalOpen.value=false
 focusMemberPid.value=''
}
async function applyMemberFilters(){
 if(busy.value||!review.value||!memberChanged.value)return
 if(changed.value&&!draft.value.value){
  memberError.value=draft.value.error||'当前文字审核规则存在冲突，请先修正后再应用'
  return
 }
 busy.value=true;operation.value='正在应用成员屏蔽并重新分析';abortRead();error.value='';memberError.value=''
 const version=generation,id=props.id
 const merged=activeRules.value.find(row=>row.kind==='merge'||row.kind==='mergeMeme')
 const payload:Record<string,unknown>={
  token:review.value.token,
  filters:{exclude_uins:draftExcludeSelf.value,exclude_interaction_uins:draftExcludeAll.value},
  ...(changed.value&&draft.value.value?{mergedMemes:{},splitMemes:{},addedMemes:[],...draft.value.value}:{}),
 }
 try{
  const next=await requestJSON<{analysisId:string}>('/analysis/'+encodeURIComponent(id)+'/text-review',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)})
  if(version!==generation)return
  memberModalOpen.value=false
  resumeReview={domain:domain.value,kind:memeView.value,word:merged?.value??evidenceWord.value}
  if(next.analysisId===id)await load(id)
  else{committedNavigation=true;await router.replace({name:'candidates',params:{id:next.analysisId}})}
 }catch(e){
  if(version===generation)memberError.value=err(e)
 }finally{
  committedNavigation=false
  if(version===generation){busy.value=false;operation.value=''}
 }
}
</script>

<template>
  <section class="desk-page" :aria-busy="busy">
    <header class="desk-heading">
      <div class="desk-title"><span class="desk-glyph"><WorkspaceIcon name="candidates" :size="22" /></span><h1>文字审核</h1></div>
      <span v-if="review?.confirmed && !changed" class="pill pill-accent">已确认</span>
      <span v-else-if="review && !changed" class="muted">校对可选，无需逐条审核。确认后就能继续制作报告。</span>
    </header>
    <div v-if="error" class="desk-alert" role="alert">
      {{ error }}
      <button v-if="!review" class="btn btn-sm" :disabled="busy" @click="load(id)">重新读取</button>
    </div>
    <div v-if="!review" class="desk-state" role="status">{{ busy ? '正在读取文字审核…' : '读取失败，请重试。' }}</div>
    <template v-else>
      <div class="audit-toolbar"><div class="desk-segments" role="group" aria-label="审核类型">
        <button :aria-pressed="domain==='word'" :disabled="locked" @click="domain='word'">词语</button>
        <button :aria-pressed="domain==='meme'&&memeView==='expression'" :disabled="locked" @click="domain='meme';memeView='expression'">表达</button>
        <button :aria-pressed="domain==='meme'&&memeView==='numeric'" :disabled="locked" @click="domain='meme';memeView='numeric'">数字</button>
      </div>
        <div class="audit-toolbar-actions">
          <WordChanges v-if="review.hasParent" :key="id" :id="id" :disabled="locked" />
          <button type="button" class="btn btn-sm" :disabled="locked" @click="openMemberFilter()">
            成员屏蔽<span v-if="shieldedMemberCount" class="pill pill-accent">{{ shieldedMemberCount }}</span>
          </button>
          <button v-if="customAllowed" type="button" class="btn btn-sm audit-add" :disabled="locked" @click="openCustom">
            <WorkspaceIcon name="new" :size="16" />{{ customLabel }}
          </button>
        </div>
      </div>

      <fieldset :disabled="locked" class="audit-workspace">
        <section class="audit-panel audit-main" aria-label="审核列表">
          <form class="audit-search" @submit.prevent="inspect(query,examplePageSize,false,0,false,true)">
            <input v-model="query" type="search" class="input" :aria-label="'搜索'+typeLabel+'结果'" :placeholder="'搜索'+typeLabel+'结果'"/>
            <button class="btn btn-sm" :disabled="!query.trim()" type="submit">查原文</button>
          </form>
          <div class="audit-filter-options">
              <select v-model="source" class="input" aria-label="筛选来源">
                <option value="all">全部来源</option>
                <option v-for="key in sourceOptions" :key="key" :value="key">{{ countLabel(key) }}</option>
              </select>
              <select v-if="domain==='word'&&source==='all'" v-model="wordOrder" class="input" aria-label="词语排序">
                <option value="cloud">最终词频优先</option><option value="count">按次数排序</option>
              </select>
              <select v-else-if="domain==='meme'&&memeView==='expression'" v-model="memeOrder" class="input" aria-label="表达排序">
                <option value="recap">优先回顾</option><option value="count">消息数</option>
              </select>
          </div>
          <div v-if="selected.length" class="selection-bar">
            <span>已选 {{ selected.length }} 项</span>
            <button class="text-button" @click="excludeSelected">移除所选</button>
            <button class="text-button" @click="selected=[]">清空选择</button>
          </div>
          <div ref="candidateList" class="candidate-list">
            <div class="candidate-head">
              <span>序号</span><span class="sr-only">选择</span>
              <span>{{ domain==='word' ? '词语' : memeView==='numeric' ? '数字' : '表达' }}</span>
              <span>{{ source==='all' ? (domain==='word' ? '次数' : '命中消息数') : countLabel(source) }}</span>
            </div>
            <article v-for="(row,index) in visible" :key="row.domain+'-'+row.word" :data-domain="row.domain"
                     class="candidate-row" :class="{'is-active':sameWord(evidenceWord,row.word)}">
              <span class="candidate-index">{{ page*pageSize+index+1 }}</span>
              <label class="row-checkbox"><input v-model="selected" type="checkbox" :value="row.word" :aria-label="'选择 '+row.word"/></label>
              <div class="candidate-word">
                <button class="word-button" :title="row.word" :aria-current="sameWord(evidenceWord,row.word) ? 'true' : undefined" @click="inspect(row.word)">{{ row.word }}</button>
                <div class="row-badges">
                  <span v-if="domain==='word'&&source==='all'&&countSource(row)!=='word.cloud::main'" class="rule-tag">{{ countLabel(countSource(row)) }}</span>
                  <span v-if="(countFor(row)??5)<5" class="rule-tag">样本较少</span>
                  <span v-for="rule in rulesForWord(row.word)" :key="rule.kind" class="rule-tag">{{ savedRules.some(saved=>ruleId(saved)===ruleId(rule)) ? '' : '待应用 · ' }}{{ ruleNames[rule.kind] }}</span>
                </div>
              </div>
              <span class="candidate-count" :data-count-source="countSource(row)">
                {{ countFor(row)?.toLocaleString() ?? '—' }}
              </span>
            </article>
            <p v-if="!visible.length" class="empty-state">{{ catalogBusy ? '正在搜索…' : query.trim() ? '结果里没有匹配项，可以查原文。' : '没有符合条件的结果' }}</p>
          </div>
          <div class="audit-pagination">
            <button class="btn btn-sm" :disabled="page===0||catalogBusy" @click="page--">上一页</button>
            <span aria-live="polite">{{ catalogBusy ? '正在读取…' : totalCount.toLocaleString()+' 项 · '+(page+1)+' / '+pageCount+' 页' }}</span>
            <button class="btn btn-sm" :disabled="catalogBusy||page+1>=pageCount" @click="nextPage">下一页</button>
          </div>
        </section>

        <section ref="detailBody" class="audit-panel audit-detail" aria-label="原文与处理">
          <section v-if="customOpen" class="word-treatment" :aria-label="customLabel">
            <header class="audit-detail-heading">
              <span class="desk-glyph"><WorkspaceIcon name="new" :size="18" /></span>
              <h2>{{ customLabel }}</h2>
            </header>
            <form class="rule-fields" @submit.prevent="saveCustom">
              <label>{{ domain==='word' ? '按一个词统计的文字' : '要统计的表达原文' }}
                <input ref="customInput" v-model="customWord" class="input" :maxlength="domain==='word'?120:1000"
                  :placeholder="domain==='word'?'例如：原神启动':'例如：今天也要准点下线'" required />
              </label>
              <p class="muted rule-hint">{{ domain==='word' ? '重新统计时，原文中匹配的文字会按一个词计数。' : '按这段连续文字查找本报告的消息。同一条消息里出现多次，只计一条。' }}</p>
              <p v-if="ruleError" class="inline-error" role="alert">{{ ruleError }}</p>
              <button type="submit" class="btn btn-primary btn-sm" :disabled="!customWord.trim()">加入待应用修改</button>
              <button type="button" class="text-button" @click="syncEditor(evidenceWord)">取消</button>
            </form>
          </section>
          <div v-else-if="!active" class="audit-empty">
            <strong>选择一项查看原文</strong>
            <p>也可以在左侧输入内容后点击「查原文」。</p>
          </div>
          <template v-else>
            <header class="audit-detail-heading"><span class="desk-glyph"><WorkspaceIcon name="search" :size="18" /></span><h2>{{ active }}</h2></header>
            <div v-if="wordObservations.length" class="audit-observations" aria-label="词语计数">
              <span v-for="item in wordObservations" :key="item.ref">{{ item.label }} <strong>{{ item.value?.toLocaleString() }}</strong></span>
              <small v-if="wordObservations.length>1">各项分别统计，不能相加。</small>
            </div>
            <section id="audit-rule-editor" class="word-treatment" aria-label="文字处理">
              <div v-if="evidenceCandidate||excludedRule||(customAllowed&&!activeRules.length)" class="audit-item-actions">
                <button v-if="evidenceCandidate&&customAllowed" type="button" class="audit-item-action"
                  :aria-expanded="ruleFormOpen&&isMerge&&!mergeIntoHere" @click="chooseRule(domain==='word'?'merge':'mergeMeme')">
                  <span class="audit-action-glyph"><WorkspaceIcon name="merge-out" :size="18" /></span>
                  <span>合并到其他项</span>
                </button>
                <button v-if="evidenceCandidate&&customAllowed" type="button" class="audit-item-action"
                  :aria-expanded="ruleFormOpen&&isMerge&&mergeIntoHere" @click="chooseRule(domain==='word'?'merge':'mergeMeme',true)">
                  <span class="audit-action-glyph"><WorkspaceIcon name="merge-in" :size="18" /></span>
                  <span>将其他项合并到这里</span>
                </button>
                <button v-if="evidenceCandidate&&customAllowed&&canSplit" type="button" class="audit-item-action"
                  :aria-expanded="ruleFormOpen&&!isMerge" @click="chooseRule(domain==='word'?'split':'splitMeme')">
                  <span class="audit-action-glyph audit-split-glyph"><WorkspaceIcon name="split" :size="18" /></span>
                  <span>拆分</span>
                </button>
                <button v-if="excludedRule" type="button" class="audit-item-action" @click="chooseRule(excludedRule.kind)">
                  <span class="audit-action-glyph audit-split-glyph"><WorkspaceIcon name="undo" :size="18" /></span>
                  <span>撤销移出</span>
                </button>
                <button v-else-if="evidenceCandidate" type="button" class="audit-item-action" @click="chooseRule(domain==='word'?'exclude':'excludeMeme')">
                  <span class="audit-action-glyph audit-remove-glyph"><WorkspaceIcon name="trash" :size="18" /></span>
                  <span>移出统计</span>
                </button>
                <button v-else-if="customAllowed&&!activeRules.length" type="button" class="audit-item-action" @click="openCustom();customWord=active">
                  <span class="audit-action-glyph"><WorkspaceIcon name="new" :size="18" /></span>
                  <span>{{ domain==='word' ? '按一个词统计' : '按表达统计' }}</span>
                </button>
              </div>
              <form v-if="ruleFormOpen" class="rule-fields" @submit.prevent="saveRule">
                <template v-if="processing==='split'">
                  <label>拆分「{{ editor.word }}」
                    <input ref="ruleValue" v-model="editor.value" class="input" placeholder="例如：原神 / 启动" />
                  </label>
                  <p class="muted rule-hint">用 / 分隔，拆开的词拼起来要等于原词。</p>
                </template>
                <template v-else-if="processing==='splitMeme'">
                  <p class="rule-hint">选择要从「{{ editor.word }}」拆出去单独统计的写法。</p>
                  <div class="audit-choice-list">
                    <label v-for="form in splitForms" :key="form" class="check-label">
                      <input v-model="splitSelections" type="checkbox" :value="form" />{{ form }}
                    </label>
                  </div>
                </template>
                <template v-else-if="isMerge">
                  <label>{{ mergeIntoHere ? '搜索要并入的'+typeLabel : '搜索合并目标' }}
                    <input ref="ruleValue" v-model="mergeQuery" type="search" class="input" :maxlength="domain==='word'?120:1000" :placeholder="'搜索'+typeLabel+'结果'" />
                  </label>
                  <div v-if="mergeOptions.length" class="audit-choice-list" :aria-label="mergeIntoHere?'可并入的条目':'可用合并目标'">
                    <button v-for="row in mergeOptions" :key="row.word" type="button" class="btn btn-sm" :aria-pressed="mergeSelections.includes(row.word)" @click="selectMerge(row.word)">{{ row.word }}</button>
                  </div>
                  <p v-else class="muted rule-hint" role="status">{{ mergeError || (mergeBusy ? '正在搜索…' : '没有符合条件的条目') }}</p>
                  <p v-if="mergeTarget&&mergeSources.length" class="rule-effect" aria-live="polite">
                    <span>将「{{ mergeSources.join('」、「') }}」合并到</span><strong>「{{ mergeTarget }}」</strong>
                  </p>
                  <p class="muted rule-hint">{{ domain==='word' ? '按合并后的名称重新统计词频。' : '使用目标名称，同一条命中消息只计一次。可展开查看原始写法。' }}</p>
                </template>
                <button type="submit" class="btn btn-primary btn-sm"
                  :disabled="isMerge ? !mergeSelections.length : processing==='splitMeme' ? !splitSelections.length : !editor.value.trim()">加入待应用修改</button>
                <button type="button" class="text-button" @click="syncEditor(evidenceWord);ruleError=''">取消</button>
              </form>
              <div v-if="activeRules.length" class="current-word-rules">
                <span>{{ activeRuleText }}</span>
                <button v-if="activeRules.some(row=>row.kind==='join')" class="text-button" :disabled="locked" @click="rememberWord">下次分析本群也使用</button>
              </div>
              <p v-if="ruleError" class="inline-error" role="alert">{{ ruleError }}</p>
              <p v-if="message" class="rule-feedback" role="status">{{ message }}</p>
              <p v-if="customUnmatched" class="muted rule-hint">当前报告里没有找到这段原文。</p>
            </section>

            <section class="context-section" aria-label="原文例句">
              <header class="examples-title">
                <h3>{{ independentNumeric ? '独立数字例句' : countedWordContext ? '计入词频的例句' : domain==='word' ? '原文包含此写法' : '原文例句' }}</h3>
                <small v-if="context&&!independentNumeric">{{ countedWordContext ? '计入词频' : domain==='word' ? '原文匹配' : '命中' }} {{ context.totalMatches.toLocaleString() }} 处 · {{ context.matchedMessages.toLocaleString() }} 条消息</small>
                <small v-else-if="context">独立出现 {{ context.independentMatches?.toLocaleString() }} 处 · {{ context.independentMessages?.toLocaleString() }} 条消息</small>
              </header>
              <p v-if="active!==evidenceWord||context?.exampleScope==='variant'" class="context-count-note">查看「{{ evidenceWord }}」的写法
                <button type="button" class="text-button" @click="inspect(evidenceWord)">查看整项</button>
              </p>
              <p v-if="context?.available&&domain==='word'&&rawWordContext" class="context-count-note">原文匹配包含出现在更长词语中的片段。点击列表中的词条可以核对词频出处。</p>
              <div v-if="context?.examples.length&&domain==='word'" class="example-tools">
                <label class="check-label"><input v-model="showTokens" type="checkbox"/> 显示基础分词</label>
              </div>
              <p v-if="exampleNotice" class="sr-only" role="status">{{ exampleNotice }}</p>
              <div ref="exampleList" class="example-list">
                <template v-for="(example,index) in context?.examples||[]" :key="index">
                  <p v-if="index===newExamplesFrom" class="new-examples-start">{{ exampleNotice }}</p>
                  <article class="example-card" :class="{'is-new':newExamplesFrom>=0&&index>=newExamplesFrom}">
                    <p class="example-text"><template v-for="(part,i) in highlighted(example.text,example.highlights.map(range=>[range.start,range.end]))" :key="i"><mark v-if="part.match">{{ part.text }}</mark><span v-else>{{ part.text }}</span></template></p>
                    <p v-if="example.truncated" class="example-meta">仅显示匹配位置附近的内容。</p>
                    <div class="example-footer">
                      <span v-if="example.name||example.time" class="example-meta">{{ [example.name,example.time].filter(Boolean).join(' · ') }}</span>
                      <div class="example-footer-actions">
                        <button v-if="example.senderKey" type="button" class="text-button" :disabled="locked" @click="openMemberFilter(example.senderKey!)">屏蔽此人</button>
                        <button v-if="domain==='word'&&showTokens" class="text-button" @click="tryExample(example.text)">用这句试分词</button>
                      </div>
                    </div>
                    <template v-if="domain==='word'&&showTokens">
                      <div class="token-line"><span class="token-label">基础分词</span><span v-for="(token,i) in example.tokens" :key="i" class="token">{{ token }}</span></div>
                      <p v-if="example.analysisText!==example.text" class="analysis-text">分词使用的文本 {{ example.analysisText }}</p>
                    </template>
                  </article>
                </template>
              </div>
              <p v-if="contextError" class="inline-error" role="alert">{{ contextError }} <button class="text-button" @click="retryExamples">重试</button></p>
              <div v-if="contextBusy" class="context-progress" role="status">
                <div>
                  <strong>{{ contextOffset ? '正在加载更多例句' : contextProgressLabel(contextProgress) }}</strong>
                  <small>已用 {{ contextElapsed }} 秒</small>
                  <progress v-if="contextProgress.stage==='scan'&&contextProgress.total" :value="contextProgress.scanned||0" :max="contextProgress.total" aria-label="已扫描消息数"/>
                </div>
                <button class="text-button" @click="cancelContext">取消查询</button>
              </div>
              <p v-else-if="contextStatus" class="muted small-copy" role="status">{{ contextStatus }}</p>
              <p v-if="context?.available&&!context.examples.length" class="empty-hint">{{ emptyContextMessage }}</p>
              <p v-if="context?.reason" class="muted small-copy">{{ context.reason }}</p>
              <div v-if="context?.examples.length" class="example-pagination">
                <small>已显示 {{ contextCount }} 条</small>
                <button v-if="context.hasMore&&contextCount<maxExamples" class="btn btn-sm" :disabled="contextBusy" @click="loadMoreExamples">加载更多例句</button>
              </div>
              <section v-if="independentNumeric&&context?.relatedExpressions?.length" class="numeric-related-expressions" aria-label="包含数字的相关表达">
                <h3>相关表达</h3>
                <button v-for="related in context.relatedExpressions" :key="related.word" class="family-member" @click="inspectRelatedExpression(related.word)">{{ related.word }} <small>表达 {{ related.count }} 条消息 · 数字 {{ related.embeddedMatches }} 处 / {{ related.embeddedMessages }} 条消息</small></button>
              </section>
            </section>

            <details v-if="evidenceCandidate||context" :key="'evidence-'+evidenceWord" class="audit-disclosure">
              <summary>统计依据与写法</summary>
              <template v-if="evidenceCandidate">
                <section class="word-counts" aria-label="各口径统计">
                  <div v-for="metric in countRows(evidenceCandidate)" :key="metric.ref" :data-source="metric.ref"><span>{{ metric.label }}</span><strong>{{ metric.value?.toLocaleString() ?? '未列出' }}</strong></div>
                </section>
                <p v-if="domain==='meme'&&usageSummary(evidenceCandidate)" class="small-copy muted">{{ usageSummary(evidenceCandidate) }}</p>
                <div v-if="evidenceCandidate.variants?.length&&domain==='meme'" class="candidate-variants">
                  <h3>{{ evidenceCandidate.variants.length }} 种写法</h3>
                  <button v-for="variant in evidenceCandidate.variants" :key="variant.text" class="family-member" @click="inspectVariant(variant.text,evidenceCandidate)">{{ variant.text }} <small>{{ variant.count }} 条消息</small></button>
                </div>
                <div v-if="evidenceCandidate.expressionFamilies?.length" class="candidate-family-patterns">
                  <h3>共同句式 · {{ evidenceCandidate.expressionFamilies.length }} 组</h3>
                  <section v-for="family in evidenceCandidate.expressionFamilies" :key="family.id">
                    <strong>{{ family.template }}</strong>
                    <small>{{ family.count }} 条消息 · {{ family.senders }} 人 · {{ family.days }} 天 · {{ family.bursts }} 个复用时段</small>
                    <p v-if="family.scope==='subset'">这个句式只覆盖部分写法，已计入整组。</p>
                    <div><button v-for="member in family.members" :key="member.text" class="family-member" @click="inspectVariant(member.text,evidenceCandidate)">{{ member.text }} <small>{{ member.count }} 条消息</small></button></div>
                  </section>
                </div>
                <p v-for="warning in evidenceCandidate.warnings||[]" :key="warning" class="warning-note">{{ warning }}</p>
                <p v-for="reason in evidenceCandidate.reasons||[]" :key="reason" class="small-copy muted">{{ reason }}</p>
                <ul class="evidence-list"><li v-for="(item,i) in evidenceCandidate.evidence" :key="i">{{ item.label }} <strong>{{ evidenceValue(item) }}</strong></li></ul>
              </template>
              <section v-if="independentNumeric&&context" class="word-counts numeric-context-counts" aria-label="数字使用语境统计">
                <div><span>数字总命中</span><strong>{{ context.totalMatches.toLocaleString() }} 处 · {{ context.matchedMessages.toLocaleString() }} 条消息</strong></div>
                <div><span>表达内出现</span><strong>{{ context.embeddedMatches?.toLocaleString()??'—' }} 处 · {{ context.embeddedMessages?.toLocaleString()??'—' }} 条消息</strong></div>
                <div><span>独立出现</span><strong>{{ context.independentMatches?.toLocaleString()??'—' }} 处 · {{ context.independentMessages?.toLocaleString()??'—' }} 条消息</strong></div>
                <p>同一条消息可能计入两类。仅在原文列表里展示独立出现的例句。</p>
              </section>
              <details class="desk-details context-count-note">
                <summary>原文命中如何计数</summary>
                <p>{{ domain==='word' ? '词条例句的高亮位置计入最终词频。已识别的新词可在此查询，即使未进入词云。' : '各类命中数单独统计。同一条消息可能包含多种写法或多个表达。' }}</p>
              </details>
            </details>
          </template>
        </section>

        <details ref="rulePanel" class="audit-panel audit-drawer">
          <summary>查看修改 <span class="muted">{{ pendingCount ? pendingCount + ' 项待应用' : rules.length + ' 项已应用' }}</span></summary>
          <button v-if="changed" class="text-button" @click="resetRules">撤销全部未应用修改</button>
          <div v-if="rules.length||pendingRemovals.length" class="saved-rules">
            <article v-for="(rule,index) in rules" :key="rule.kind+'-'+rule.word+'-'+index" class="saved-rule">
              <span class="rule-type"><small>{{ ruleDomain(rule)==='word' ? '词语规则' : '表达候选规则' }}</small>{{ ruleNames[rule.kind] }}</span>
              <strong>{{ rule.word }}</strong><span v-if="rule.value" class="rule-destination">→ {{ ruleValueLabel(rule) }}</span>
              <div>
                <button class="text-button" @click="editRule(index)">{{ ['split','merge','splitMeme','mergeMeme'].includes(rule.kind) ? '编辑' : '查看' }}</button>
                <button class="text-button" @click="removeRule(index)">撤销</button>
              </div>
            </article>
            <article v-for="rule in pendingRemovals" :key="'removed-'+ruleKey(rule)" class="saved-rule">
              <span class="rule-type"><small>待应用</small>撤销{{ ruleNames[rule.kind] }}</span>
              <strong>{{ rule.word }}</strong>
              <button class="text-button" @click="restoreRule(rule)">恢复规则</button>
            </article>
          </div>
          <p v-else class="empty-hint">还没有添加规则。</p>
          <p v-if="draft.error" class="inline-error" role="alert">{{ draft.error }}</p>
          <details v-if="domain==='word'" ref="previewPanel" class="draft-preview">
            <summary>分词预览</summary>
            <div class="draft-preview-body">
              <textarea v-model="sample" class="input" aria-label="要预览的原文" rows="2" placeholder="输入原文，或从例句选择一句"/>
              <button class="btn btn-sm" :disabled="!sample.trim()||!draft.value||previewBusy" @click="previewDraft">{{ previewBusy ? '正在预览…' : '预览草稿分词' }}</button>
              <p v-if="previewError" class="inline-error" role="alert">{{ previewError }}</p>
              <template v-if="preview">
                <div class="token-line"><span class="token-label">当前规则</span><span v-for="(token,index) in preview.before.tokens" :key="index" class="token">{{ token }}</span></div>
                <div class="token-line preview-result"><span class="token-label">规则草稿</span><span v-for="(token,index) in preview.after.tokens" :key="index" class="token">{{ token }}</span></div>
                <p v-if="preview.before.text!==preview.after.text" class="small-copy muted">草稿分析文本 {{ preview.after.text }}</p>
                <p class="small-copy muted">{{ preview.changed ? '应用草稿后会根据新分词重新统计。' : '这句的分词结果无变化。' }}</p>
              </template>
            </div>
          </details>
        </details>
      </fieldset>
      <footer class="audit-confirm">
        <div>
          <p class="muted" role="status">{{ busy ? operation : changed ? pendingCount + ' 项修改待应用' : review.confirmed ? '没有待应用的修改' : '可以直接使用当前分析结果' }}</p>
        </div>
        <div class="audit-actions">
          <button v-if="changed" class="btn btn-primary" :disabled="locked||!draft.value" @click="apply">应用 {{ pendingCount }} 项修改并重新统计</button>
          <button v-else class="btn btn-primary" :disabled="locked" @click="confirm">确认文字结果，继续</button>
        </div>
      </footer>
      <Teleport to="body">
        <div v-if="memberModalOpen" class="member-modal-backdrop" @click.self="closeMemberModal">
          <section class="member-modal" role="dialog" aria-modal="true" aria-label="成员屏蔽设置">
            <header>
              <div>
                <strong>成员精细屏蔽</strong>
                <p class="tiny muted">支持区分「仅屏蔽本人」与「屏蔽本人及互动（@、引用回复、拍一拍）」。</p>
              </div>
              <button type="button" class="btn btn-sm" :disabled="busy" @click="closeMemberModal">关闭</button>
            </header>
            <div class="member-modal-body">
              <MemberFilterPanel
                v-model:exclude-self="draftExcludeSelf"
                v-model:exclude-all="draftExcludeAll"
                :members="memberData?.members||[]"
                :addressing="memberData?.addressing"
                :drop-bots="memberData?.dropBots"
                :privacy-redacted="memberData?.privacyRedacted"
                :redacted-excluded-count="memberData?.redactedExcludedCount"
                :focus-pid="focusMemberPid"
                :loading="memberLoading"
                :error="memberError"
                :disabled="busy"
                @retry="loadMembers(true)"
              />
            </div>
            <footer>
              <span class="tiny muted">
                <template v-if="memberChanged">
                  已选 {{ draftShieldedCount }} 人<template v-if="changed"> · 将同时应用 {{ pendingCount }} 项待应用文字规则</template>
                </template>
                <template v-else>调整任意成员屏蔽状态后可重新统计。</template>
              </span>
              <div class="audit-actions">
                <button type="button" class="btn btn-sm" :disabled="busy" @click="closeMemberModal">取消</button>
                <button type="button" class="btn btn-primary btn-sm" :disabled="busy||memberLoading||!memberChanged" @click="applyMemberFilters">
                  {{ busy ? '正在重新分析…' : '应用屏蔽并重新分析' }}
                </button>
              </div>
            </footer>
          </section>
        </div>
      </Teleport>
    </template>
  </section>
</template>
<style scoped src="../styles/text-audit.css"></style>
