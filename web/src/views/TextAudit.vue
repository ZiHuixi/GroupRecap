<script setup lang="ts">
import WorkspaceIcon from '../components/WorkspaceIcon.vue'
import {computed,nextTick,onBeforeUnmount,watch,ref} from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRouter } from 'vue-router'
import {API_BASE,readError,requestJSON} from '../api/http'
import {contextProgressLabel,readContextStream,type ContextProgress} from '../lib/context-stream'
import {expressionView,orderExpressions,type ExpressionView,type ExpressionOrder} from '../lib/expression-review'
import {highlighted,parseRule,ruleNames,ruleRows,ruleDomain,rulesFromRows,rulesKey,type AuditDomain,type RuleKind,type RuleRow,type Rules} from '../lib/text-audit'
type Evidence={source:string;kind:string;label:string;value:number|string;unit?:string;numerator?:number;denominator?:number}
type Suggestion={action:'join'|'split';word:string;parts:string[];support:'heuristic';priority:'high'|'medium'|'low';reasons:string[];evidence:Evidence[]}
type Candidate={supportScope?:string;domain:AuditDomain;word:string;count:number;counts?:Record<string,number>;wordFrequency?:number|null;deduplicatedWordFrequency?:number|null;sources:string[];reasons?:string[];warnings?:string[];evidence?:Evidence[];suggestions?:Suggestion[];variants?:{text:string;count:number}[];expressionFamilies?:FamilyGroup[]}
type FamilyGroup={id:string;template:string;members:{text:string;count:number}[];count:number;senders:number;days:number;bursts:number;scope?:'group'|'subset';reviewStatus:string;evidence:Record<string,unknown>}
type Review=Rules&{total?:number;hasMore?:boolean;analysisId:string;token:string;confirmed:boolean;candidates:Candidate[];familyGroups?:FamilyGroup[]}
type Context={analysisId:string;word:string;available:boolean;reason:string|null;totalMatches:number;matchedMessages:number;independentMatches?:number;independentMessages?:number;embeddedMatches?:number;embeddedMessages?:number;exampleScope?:'independent-numeric'|'variant';relatedExpressions?:{word:string;count:number;embeddedMatches:number;embeddedMessages:number}[];examples:{id:string;name:string;time:string;text:string;highlights:{start:number;end:number}[];tokens:string[];analysisText:string;truncated:boolean}[];hasMore:boolean}
type Preview={original:string;before:{text:string;tokens:string[]};after:{text:string;tokens:string[]};changed:boolean}
const catalogBusy=ref(false)
let catalogRequest=0,catalogTimer:ReturnType<typeof setTimeout>|undefined,catalogAbort:AbortController|undefined
const props=defineProps<{id:string}>(),router=useRouter()
const review=ref<Review|null>(null),error=ref(''),message=ref(''),busy=ref(false),operation=ref(''),query=ref(''),source=ref('all'),onlySuggestions=ref(false),page=ref(0)
const rules=ref<RuleRow[]>([]),selected=ref<string[]>([]),checked=ref(false),ignored=ref<string[]>([]),active=ref(''),context=ref<Context|null>(null),contextBusy=ref(false),contextError=ref(''),preview=ref<Preview|null>(null),previewBusy=ref(false),previewError=ref('')
const editor=ref<RuleRow>({kind:'join',word:'',value:''}),processing=ref<RuleKind|'keep'>('keep'),ruleError=ref(''),sample=ref(''),contextVariantOnly=ref(false)
const locked=computed(()=>busy.value||previewBusy.value)
const candidateList=ref<HTMLElement|null>(null),detailBody=ref<HTMLElement|null>(null),exampleList=ref<HTMLElement|null>(null)
const rulePanel=ref<HTMLDetailsElement|null>(null),previewPanel=ref<HTMLDetailsElement|null>(null),ruleValue=ref<HTMLInputElement|null>(null)
const ruleFormOpen=ref(false),showTokens=ref(false),newExamplesFrom=ref(-1),exampleNotice=ref('')
const contextOffset=ref(0),evidenceWord=ref('')
const contextCount=computed(()=>context.value?.examples.length||0)
const pageSize=40,examplePageSize=5,maxExamples=20
const domain=ref<AuditDomain>('word')
const memeView=ref<ExpressionView>('expression'),memeOrder=ref<ExpressionOrder>('recap')
const contextProgress=ref<ContextProgress>({stage:'source'}),contextElapsed=ref(0),contextStatus=ref('')
let generation=0,contextRequest=0,previewRequest=0,loadAbort:AbortController|undefined,contextAbort:AbortController|undefined,previewAbort:AbortController|undefined
const sourceNames:Record<string,string>={'word.cloud':'常用词','word.abbrev':'缩写','word.kaomoji':'颜文字','word.pairs':'相邻词组','meme.hot':'热门表达候选','meme.numeric':'数字串','meme.stats':'表达候选'}
const priorityNames={high:'优先查看',medium:'值得查看',low:'谨慎判断'}
const allDomainCandidates=computed(()=>review.value?.candidates.filter(row=>row.domain===domain.value)||[])
const domainCandidates=computed(()=>allDomainCandidates.value.filter(row=>domain.value==='word'||expressionView(row.word)===memeView.value))
function matchesQuery(row:Candidate){const q=query.value.trim().toLocaleLowerCase();return [row.word,...(row.variants||[]).map(v=>v.text),...(row.expressionFamilies||[]).flatMap(f=>[f.template,...f.members.map(m=>m.text)])].some(text=>text.toLocaleLowerCase().includes(q))}
function wordKey(word:string){return word.replace(/[A-Z]/g,char=>char.toLowerCase())}
function sameWord(left:string,right:string,scope:AuditDomain=domain.value){return scope==='word'?wordKey(left)===wordKey(right):left===right}
function rulesForWord(word:string,scope:AuditDomain=domain.value){return rules.value.filter(row=>ruleDomain(row)===scope&&sameWord(row.word,word,scope))}
const currentCandidate=computed(()=>allDomainCandidates.value.find(row=>sameWord(row.word,active.value)))
const independentNumeric=computed(()=>domain.value==='meme'&&context.value?.exampleScope==='independent-numeric')
const emptyContextMessage=computed(()=>independentNumeric.value&&context.value?.totalMatches?context.value.independentMatches===0?'这个数字的用法均已计入相关表达，在此不重复列例句。请点击相关表达查阅原文。':'当前没有可展示的独立数字例句，可以继续查阅相关表达。':'没有找到可展示的原文。可以换一个写法查询。')
const activeRules=computed(()=>rulesForWord(active.value))
const activeRuleText=computed(()=>activeRules.value.map(row=>ruleNames[row.kind]+(row.value?' → '+row.value:'')).join('；'))
const evidenceCandidate=computed(()=>allDomainCandidates.value.find(row=>sameWord(row.word,evidenceWord.value)))
function suggestionKey(s:Suggestion){return s.action+'\0'+wordKey(s.word)+'\0'+s.parts.map(wordKey).join('\0')}
function hasRule(s:Suggestion){return rules.value.some(row=>row.kind===s.action&&sameWord(row.word,s.word,'word'))}
const filtered=computed(()=>{const rows=domainCandidates.value.filter(row=>matchesQuery(row)&&(source.value==='all'||row.sources.includes(source.value)||source.value in (row.counts||{}))&&(!onlySuggestions.value||(row.suggestions||[]).some(s=>!ignored.value.includes(suggestionKey(s))&&!hasRule(s))));return orderExpressions(rows,domain.value==='meme'&&memeView.value==='expression'?memeOrder.value:'count',countFor)})
const pageCount=computed(()=>Math.max(1,Math.ceil(filtered.value.length/pageSize)))
const visible=computed(()=>filtered.value.slice(page.value*pageSize,(page.value+1)*pageSize))
const sourceOptions=computed(()=>[...new Set(domainCandidates.value.flatMap(row=>[...row.sources,...Object.keys(row.counts||{})]))])
const draft=computed(()=>{try{return {value:rulesFromRows(rules.value),error:''}}catch(e){return {value:null,error:err(e)}}})
const changed=computed(()=>!!review.value&&(!draft.value.value||rulesKey(draft.value.value)!==rulesKey(review.value)))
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
function countSource(row?:Candidate){if(source.value!=='all')return source.value;if(domain.value==='word')return 'word.cloud::main';return ['meme.stats::main::allCandidates','meme.hot::main','meme.numeric::main',...Object.keys(row?.counts||{})].find(ref=>row?row.counts?.[ref]!=null:sourceOptions.value.includes(ref))||'meme.hot::main'}
function countFor(row:Candidate,ref=countSource(row)){const value=row.counts?.[ref]??(ref==='word.cloud::main'?row.wordFrequency:ref==='word.cloud::dedup'?row.deduplicatedWordFrequency:null);return typeof value==='number'&&Number.isFinite(value)?value:null}
function countRows(row:Candidate){const keys=[...new Set([...(domain.value==='word'?['word.cloud::main']:[]),...row.sources,...Object.keys(row.counts||{})])];return keys.map(ref=>({ref,label:countLabel(ref),value:countFor(row,ref)}))}
function usageSummary(row:Candidate){const ref=countSource(row),observed=(row.evidence||[]).filter(item=>item.source===ref);return ['senders','days','reuse_episodes'].flatMap(kind=>{const item=observed.find(value=>value.kind===kind);return item?[String(item.value)+({senders:' 人使用',days:' 天出现',reuse_episodes:' 个复用时段'}[kind]||'')]:[]}).join(' · ')}
function evidenceValue(item:Evidence){return String(item.value)+(item.unit||'')+(item.denominator!=null?'（'+item.numerator+' / '+item.denominator+'）':'')}
function abortRead(){contextAbort?.abort();previewAbort?.abort();contextRequest++;previewRequest++;contextBusy.value=false;previewBusy.value=false}
function invalidate(){checked.value=false;preview.value=null;previewError.value='';previewAbort?.abort();previewRequest++;previewBusy.value=false}
async function load(id:string){
 const version=++generation
 clearTimeout(catalogTimer);catalogAbort?.abort();catalogRequest++;catalogBusy.value=false
 loadAbort?.abort();abortRead();loadAbort=new AbortController();review.value=null;domain.value='word';memeView.value='expression';memeOrder.value='recap';busy.value=true;operation.value='正在读取文字审核';error.value='';active.value='';context.value=null;contextError.value='';exampleNotice.value='';evidenceWord.value='';ruleFormOpen.value=false;showTokens.value=false;contextVariantOnly.value=false;previewError.value='';ruleError.value='';message.value='';sample.value='';rules.value=[];selected.value=[];query.value='';source.value='all';onlySuggestions.value=false;ignored.value=[];checked.value=false;preview.value=null;processing.value='keep';editor.value={kind:'join',word:'',value:''}
 try{const next=await requestJSON<Review>('/analysis/'+encodeURIComponent(id)+'/text-review?domain=word&limit=200',{signal:loadAbort.signal});if(version!==generation)return;review.value={...next,joinedWords:next.joinedWords||[],splitWords:next.splitWords||{},excludedMemes:next.excludedMemes||[]};rules.value=ruleRows(review.value);page.value=0}
 catch(e){if(version===generation&&!(e instanceof DOMException&&e.name==='AbortError'))error.value=err(e)}finally{committedNavigation=false;if(version===generation){busy.value=false;operation.value=''}}
}
async function loadCatalog(more=false){
 if(!review.value)return
 const version=generation,request=++catalogRequest
 catalogAbort?.abort();catalogAbort=new AbortController();catalogBusy.value=true
 const queryParams=new URLSearchParams({domain:domain.value,q:query.value.trim(),limit:'200',offset:String(more?review.value.candidates.length:0)})
 try{const next=await requestJSON<Review>('/analysis/'+encodeURIComponent(props.id)+'/text-review?'+queryParams,{signal:catalogAbort.signal});if(version!==generation||request!==catalogRequest)return
 review.value={...review.value,candidates:more?[...review.value.candidates,...next.candidates]:next.candidates,total:next.total,hasMore:next.hasMore,familyGroups:next.familyGroups};if(!more)page.value=0
 }catch(e){if(request===catalogRequest&&!(e instanceof DOMException&&e.name==='AbortError'))error.value=err(e)}finally{if(request===catalogRequest)catalogBusy.value=false}
}
watch([query,domain],()=>{
 clearTimeout(catalogTimer);catalogAbort?.abort();catalogRequest++
 if(!review.value)return
 catalogBusy.value=true
 catalogTimer=setTimeout(()=>void loadCatalog(),250)
})
watch(()=>props.id,id=>void load(id),{immediate:true})
function resetListScroll(){if(candidateList.value)candidateList.value.scrollTop=0}
watch(page,resetListScroll,{flush:'post'})
watch([query,source,onlySuggestions,memeOrder],()=>{page.value=0;void nextTick(resetListScroll)})
watch(pageCount,count=>{if(page.value>=count)page.value=count-1})
async function nextPage(){
 if(page.value+1>=pageCount.value&&review.value?.hasMore)await loadCatalog(true)
 if(page.value+1<pageCount.value)page.value++
}
watch(memeView,()=>{if(domain.value!=='meme')return;contextVariantOnly.value=false;abortRead();context.value=null;contextError.value='';contextStatus.value='';active.value='';source.value='all';query.value='';selected.value=[];page.value=0;preview.value=null;message.value='';syncEditor('')})
watch(domain,()=>{contextVariantOnly.value=false;const word=domain.value==='word'||expressionView(active.value)===memeView.value?active.value:'';abortRead();context.value=null;contextError.value='';contextStatus.value='';source.value='all';query.value='';onlySuggestions.value=false;selected.value=[];page.value=0;preview.value=null;message.value='';active.value='';syncEditor(word);if(word&&!busy.value)void inspect(word)})
watch(rules,invalidate,{deep:true})
watch(sample,()=>{preview.value=null;previewError.value='';previewAbort?.abort();previewRequest++;previewBusy.value=false})
onBeforeUnmount(()=>{clearTimeout(catalogTimer);catalogAbort?.abort();generation++;loadAbort?.abort();abortRead()})
async function inspect(word:string,limit=examplePageSize,variantOnly=false,offset=0,preserveEvidence=false){
 const term=word.trim()
 if(busy.value||!term)return
 const append=offset>0
 if(active.value!==term){syncEditor(term);ruleError.value='';message.value=''}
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
 if(append)params.set('offset',String(offset))
 if(contextVariantOnly.value)params.set('variantOnly','true')
 try{
  const response=await fetch(API_BASE+'/analysis/'+encodeURIComponent(id)+'/text-review/context?'+params,{signal})
  if(!response.ok)throw new Error(await readError(response))
  const result=await readContextStream<Context>(response,progress=>{if(current())contextProgress.value=progress},signal)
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
function inspectVariant(word:string,row:Candidate){return inspect(word,examplePageSize,row.supportScope==='validated_bodies',0,true)}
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
function chooseProcessing(){if(processing.value!=='keep'){if(editor.value.kind!==processing.value)editor.value.value='';editor.value.kind=processing.value}editor.value.word=active.value;ruleError.value=''}
function syncEditor(word:string){
 ruleFormOpen.value=false
 const matching=rulesForWord(word)
 const row=matching.find(rule=>rule.kind!=='exclude')||matching[0]
 processing.value=row?.kind||'keep'
 editor.value=row?{...row}:{kind:'join',word,value:''}
}
function resetRules(){if(busy.value||!review.value)return;rules.value=ruleRows(review.value);syncEditor(active.value);ruleError.value='';message.value='已撤销全部未应用修改。'}
function prepare(kind:RuleKind,word=active.value,value=''){if(busy.value)return;processing.value=kind;editor.value={kind,word,value};ruleError.value=''}
function saveRule(){
 if(busy.value)return;ruleError.value=''
 if(processing.value==='keep'){rules.value=rules.value.filter(row=>!sameWord(row.word,active.value)||ruleDomain(row)!==domain.value);syncEditor(active.value);message.value='已撤销此项的规则。';return}
 try{if(domain.value==='meme'&&processing.value!=='excludeMeme')throw new Error('梗候选仅支持保留或排除，不调整分词。');const row=parseRule(editor.value);const next=rules.value.filter(existing=>!sameWord(existing.word,row.word)||ruleDomain(existing)!==domain.value||(row.kind==='exclude'?existing.kind!=='exclude':row.kind==='excludeMeme'?existing.kind!=='excludeMeme':existing.kind==='exclude'));if(!next.some(existing=>existing.kind===row.kind&&sameWord(existing.word,row.word)))next.push(row);rulesFromRows(next);rules.value=next;syncEditor(row.word);if(active.value!==row.word)void inspect(row.word);message.value='已保存到规则草稿。'}catch(e){ruleError.value=err(e)}
}
function chooseRule(kind:RuleKind|'keep'){
 processing.value=kind;chooseProcessing()
 ruleFormOpen.value=kind==='join'||kind==='split'||kind==='merge'
 if(kind==='split'||kind==='merge')void nextTick(()=>ruleValue.value?.focus())
 else if(kind!=='join')saveRule()
}
async function editRule(index:number){
 if(busy.value||!rules.value[index])return
 const version=generation,original=rules.value[index],row={...original}
 domain.value=ruleDomain(row)
 if(domain.value==='meme')memeView.value=expressionView(row.word)
 await nextTick()
 if(active.value!==row.word)void inspect(row.word)
 if(version!==generation||active.value!==row.word||rules.value[index]!==original)return
 processing.value=row.kind;editor.value=row;ruleError.value=''
 ruleFormOpen.value=row.kind==='join'||row.kind==='split'||row.kind==='merge'
 if(rulePanel.value)rulePanel.value.open=false
 await nextTick()
 document.getElementById('audit-rule-editor')?.scrollIntoView({behavior:'smooth',block:'nearest'})
 if(ruleFormOpen.value)ruleValue.value?.focus({preventScroll:true})
}
function removeRule(index:number){if(busy.value)return;rules.value=rules.value.filter((_,i)=>i!==index);syncEditor(active.value)}
function excludeSelected(){if(busy.value)return;const kind=domain.value==='meme'?'excludeMeme':'exclude',next=[...rules.value];selected.value.forEach(word=>{if(!next.some(r=>r.kind===kind&&sameWord(r.word,word)))next.push({kind,word,value:''})});rules.value=next;selected.value=[];syncEditor(active.value)}
function useSuggestion(s:Suggestion){if(busy.value)return;prepare(s.action,s.word,s.action==='split'?s.parts.join(' / '):'');saveRule()}
function ignoreSuggestion(s:Suggestion){if(!busy.value)ignored.value=[...ignored.value,suggestionKey(s)]}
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
 try{const next=await requestJSON<{analysisId:string}>('/analysis/'+encodeURIComponent(id)+'/text-review',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:review.value.token,...draft.value.value})});if(version!==generation)return;if(next.analysisId===id)await load(id);else { committedNavigation = true; await router.replace({ name: 'candidates', params: { id: next.analysisId } }) }}
 catch(e){if(version===generation)error.value=err(e)}finally{committedNavigation=false;if(version===generation){busy.value=false;operation.value=''}}
}
async function confirm(){
 if(busy.value||!review.value||changed.value||!checked.value)return;busy.value=true;operation.value='正在确认审核';abortRead();error.value='';const version=generation,id=props.id
 try{await requestJSON('/analysis/'+encodeURIComponent(id)+'/text-review/confirm',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:review.value.token})});if(version===generation) { review.value.confirmed = true; committedNavigation = true; await router.push({ name: 'editor', params: { id } }) }}catch(e){if(version===generation)error.value=err(e)}finally{committedNavigation=false;if(version===generation){busy.value=false;operation.value=''}}
}
</script>

<template>
  <section class="desk-page" :aria-busy="busy">
    <header class="desk-heading">
      <div class="desk-title"><span class="desk-glyph"><WorkspaceIcon name="candidates" :size="22" /></span><h1>文字审核</h1></div>
      <span v-if="review?.confirmed && !changed" class="pill pill-accent">已确认</span>
    </header>
    <div v-if="error" class="desk-alert" role="alert">
      {{ error }}
      <button v-if="!review" class="btn btn-sm" :disabled="busy" @click="load(id)">重新读取</button>
    </div>
    <div v-if="!review" class="desk-state" role="status">{{ busy ? '正在读取文字审核…' : '读取失败，请重试。' }}</div>
    <template v-else>
      <div class="desk-segments" role="group" aria-label="审核类型">
        <button :aria-pressed="domain==='word'" :disabled="locked" @click="domain='word'">词语</button>
        <button :aria-pressed="domain==='meme'&&memeView==='expression'" :disabled="locked" @click="domain='meme';memeView='expression'">表达</button>
        <button :aria-pressed="domain==='meme'&&memeView==='numeric'" :disabled="locked" @click="domain='meme';memeView='numeric'">数字</button>
      </div>

      <fieldset :disabled="locked" class="audit-workspace">
        <section class="audit-panel audit-main" aria-label="审核列表">
          <form class="audit-search" @submit.prevent="inspect(query)">
            <input v-model="query" type="search" class="input" aria-label="搜索词语、表达或数字" placeholder="搜索词语、表达或数字"/>
            <button class="btn btn-sm" :disabled="!query.trim()" type="submit">查原文</button>
          </form>
          <details class="audit-filters">
            <summary>筛选与排序 <span v-if="source!=='all'||onlySuggestions||memeOrder!=='recap'" class="rule-tag">已设置</span></summary>
            <div class="audit-filter-options">
              <select v-model="source" class="input" aria-label="筛选来源">
                <option value="all">全部来源</option>
                <option v-for="key in sourceOptions" :key="key" :value="key">{{ countLabel(key) }}</option>
              </select>
              <select v-if="domain==='meme'&&memeView==='expression'" v-model="memeOrder" class="input" aria-label="表达排序">
                <option value="recap">优先回顾</option><option value="count">消息数</option>
              </select>
              <label v-if="domain==='word'" class="check-label"><input v-model="onlySuggestions" type="checkbox"/> 仅列出有待看建议的词</label>
            </div>
          </details>
          <div v-if="selected.length" class="selection-bar">
            <span>已选 {{ selected.length }} 项</span>
            <button class="text-button" @click="excludeSelected">排除所选</button>
            <button class="text-button" @click="selected=[]">清空选择</button>
          </div>
          <div ref="candidateList" class="candidate-list">
            <div class="candidate-head">
              <span>序号</span><span class="sr-only">选择</span>
              <span>{{ domain==='word' ? '词语' : memeView==='numeric' ? '数字' : '表达' }}</span>
              <span>{{ domain==='word'&&source==='all' ? '最终词频' : source==='all' ? '命中消息数' : countLabel(source) }}</span>
            </div>
            <article v-for="(row,index) in visible" :key="row.domain+'-'+row.word" :data-domain="row.domain"
                     class="candidate-row" :class="{'is-active':sameWord(active,row.word)}">
              <span class="candidate-index">{{ page*pageSize+index+1 }}</span>
              <label class="row-checkbox"><input v-model="selected" type="checkbox" :value="row.word" :aria-label="'选择 '+row.word"/></label>
              <div class="candidate-word">
                <button class="word-button" :title="row.word" :aria-current="sameWord(active,row.word) ? 'true' : undefined" @click="inspect(row.word)">{{ row.word }}</button>
                <div class="row-badges">
                  <span v-if="row.suggestions?.some(s=>!ignored.includes(suggestionKey(s))&&!hasRule(s))" class="suggestion-tag">有审核建议</span>
                  <span v-for="rule in rulesForWord(row.word)" :key="rule.kind" class="rule-tag">{{ ruleNames[rule.kind] }}</span>
                </div>
              </div>
              <span class="candidate-count" :data-count-source="countSource(row)">
                {{ countFor(row)?.toLocaleString() ?? '—' }}
              </span>
            </article>
            <p v-if="!visible.length" class="empty-state">{{ catalogBusy ? '正在搜索…' : '没有符合条件的结果' }}</p>
          </div>
          <div class="audit-pagination">
            <button class="btn btn-sm" :disabled="page===0||catalogBusy" @click="page--">上一页</button>
            <span aria-live="polite">第 {{ page+1 }} / {{ pageCount }} 页<span v-if="review.hasMore">（已载入）</span></span>
            <button class="btn btn-sm" :disabled="catalogBusy||(page+1>=pageCount&&!review.hasMore)" @click="nextPage">下一页</button>
          </div>
        </section>

        <section ref="detailBody" class="audit-panel audit-detail" aria-label="原文与处理">
          <div v-if="!active" class="audit-empty">
            <strong>选择一项查看原文</strong>
            <p>也可以在左侧输入内容后点击「查原文」。</p>
          </div>
          <template v-else>
            <header class="audit-detail-heading"><span class="desk-glyph"><WorkspaceIcon name="search" :size="18" /></span><h2>{{ active }}</h2></header>
            <section id="audit-rule-editor" class="word-treatment" aria-label="文字处理">
              <div class="rule-actions">
                <template v-if="domain==='word'">
                  <button class="btn btn-sm" :aria-expanded="ruleFormOpen && processing==='join'" @click="chooseRule('join')">整段算一个词</button>
                  <button class="btn btn-sm" :aria-expanded="ruleFormOpen && processing==='split'" @click="chooseRule('split')">拆为多个词</button>
                  <button class="btn btn-sm" :aria-expanded="ruleFormOpen && processing==='merge'" @click="chooseRule('merge')">和另一个词合计</button>
                  <button class="btn btn-sm" @click="chooseRule('exclude')">排除词语</button>
                </template>
                <button v-else class="btn btn-sm" @click="chooseRule('excludeMeme')">{{ memeView==='numeric' ? '排除数字' : '排除表达' }}</button>
                <button v-if="activeRules.length" class="text-button" @click="chooseRule('keep')">恢复自动</button>
              </div>
              <form v-if="ruleFormOpen" class="rule-fields" @submit.prevent="saveRule">
                <label v-if="processing==='split' || processing==='merge'">
                  <span>{{ processing==='split' ? '拆分结果' : '合计到哪个词' }}</span>
                  <input ref="ruleValue" v-model="editor.value" class="input" :placeholder="processing==='split' ? '例如：原神 / 启动' : '输入希望在词频里显示的写法'" />
                </label>
                <p v-if="processing==='join'" class="rule-effect">
                  原文出现 <strong>{{ active }}</strong><span aria-hidden="true">→</span><span>整段记为一个词</span>
                </p>
                <p v-else-if="processing==='merge'" class="rule-effect" aria-live="polite">
                  <strong>{{ active }}</strong><span aria-hidden="true">→</span><span>词频计入 <strong>{{ editor.value.trim() || '你填写的词' }}</strong></span>
                </p>
                <small v-else class="muted rule-hint">用空格、逗号或 / 分隔，拼接后须等于原词。</small>
                <button type="submit" class="btn btn-primary btn-sm" :disabled="processing!=='join' && !editor.value.trim()">保存规则</button>
                <button type="button" class="text-button" @click="syncEditor(active);ruleError=''">取消</button>
              </form>
              <div v-if="activeRules.length" class="current-word-rules">
                <span>当前规则 {{ activeRuleText }}</span>
                <button v-if="activeRules.some(row=>row.kind==='join')" class="text-button" :disabled="locked" @click="rememberWord">加入本群词库</button>
              </div>
              <p v-if="ruleError" class="inline-error" role="alert">{{ ruleError }}</p>
              <p v-if="message" class="rule-feedback" role="status">{{ message }}</p>
            </section>

            <section class="context-section" aria-label="原文例句">
              <header class="examples-title">
                <h3>{{ independentNumeric ? '独立数字例句' : '原文例句' }}</h3>
                <small v-if="context&&!independentNumeric">命中 {{ context.totalMatches.toLocaleString() }} 处 · {{ context.matchedMessages.toLocaleString() }} 条消息</small>
                <small v-else-if="context">独立出现 {{ context.independentMatches?.toLocaleString() }} 处 · {{ context.independentMessages?.toLocaleString() }} 条消息</small>
              </header>
              <p v-if="context?.exampleScope==='variant'" class="context-count-note">仅展示当前写法的例句。</p>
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
                      <button v-if="domain==='word'&&showTokens" class="text-button" @click="tryExample(example.text)">用这句试分词</button>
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

            <details v-if="domain==='word'&&currentCandidate?.suggestions?.length" :key="'suggestions-'+active" class="audit-disclosure">
              <summary>审核建议 <span class="muted">{{ currentCandidate.suggestions.length }} 条</span></summary>
              <section v-for="suggestion in currentCandidate.suggestions" :key="suggestionKey(suggestion)" class="suggestion-box">
                <div class="suggestion-heading"><strong>建议{{ ruleNames[suggestion.action] }}</strong><span class="priority" :data-priority="suggestion.priority">{{ priorityNames[suggestion.priority] }}</span></div>
                <p class="suggestion-expression">{{ suggestion.action==='join' ? suggestion.parts.join(' + ')+' → '+suggestion.word : suggestion.word+' → '+suggestion.parts.join(' / ') }}</p>
                <p v-for="reason in suggestion.reasons" :key="reason" class="evidence-reason">{{ reason }}</p>
                <ul v-if="suggestion.evidence.length" class="evidence-list"><li v-for="(item,i) in suggestion.evidence" :key="i">{{ item.label }} <strong>{{ evidenceValue(item) }}</strong></li></ul>
                <div class="audit-actions">
                  <button class="btn btn-sm" :disabled="hasRule(suggestion)" @click="useSuggestion(suggestion)">{{ hasRule(suggestion) ? '已采用' : '采用建议' }}</button>
                  <button class="text-button" :disabled="ignored.includes(suggestionKey(suggestion))" @click="ignoreSuggestion(suggestion)">{{ ignored.includes(suggestionKey(suggestion)) ? '已略过' : '略过' }}</button>
                </div>
              </section>
            </details>
            <details v-if="evidenceCandidate||context" :key="'evidence-'+evidenceWord" class="audit-disclosure">
              <summary>统计依据与写法</summary>
              <template v-if="evidenceCandidate">
                <section class="word-counts" aria-label="各口径统计">
                  <div v-for="metric in countRows(evidenceCandidate)" :key="metric.ref" :data-source="metric.ref"><span>{{ metric.label }}</span><strong>{{ metric.value?.toLocaleString() ?? '未列出' }}</strong></div>
                </section>
                <p v-if="domain==='meme'&&usageSummary(evidenceCandidate)" class="small-copy muted">{{ usageSummary(evidenceCandidate) }}</p>
                <div v-if="evidenceCandidate.variants&&evidenceCandidate.variants.length>1" class="candidate-variants">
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
                <p>{{ domain==='word' ? '命中包含长词中的连续文本。最终词频以分析结果为准。未列出表示该项未上词频榜。' : '各类命中数单独统计。同一条消息可能包含多种写法或多个表达。' }}</p>
              </details>
            </details>
          </template>
        </section>

        <details ref="rulePanel" class="audit-panel audit-drawer">
          <summary>已设规则 <span class="muted">{{ rules.length }} 条{{ changed ? ' · 有待应用修改' : '' }}</span></summary>
          <button v-if="changed" class="text-button" @click="resetRules">撤销全部未应用修改</button>
          <div v-if="rules.length" class="saved-rules">
            <article v-for="(rule,index) in rules" :key="rule.kind+'-'+rule.word+'-'+index" class="saved-rule">
              <span class="rule-type"><small>{{ ruleDomain(rule)==='word' ? '词语规则' : '表达候选规则' }}</small>{{ ruleNames[rule.kind] }}</span>
              <strong>{{ rule.word }}</strong><span v-if="rule.value" class="rule-destination">→ {{ rule.value }}</span>
              <div>
                <button v-if="rule.kind==='split'||rule.kind==='merge'" class="text-button" @click="editRule(index)">编辑</button>
                <button v-else class="text-button" @click="editRule(index)">查看</button>
                <button class="text-button" @click="removeRule(index)">撤销</button>
              </div>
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
          <label class="check-label"><input v-model="checked" type="checkbox" :disabled="locked||changed"/>已检查词语、表达和数字</label>
          <p v-if="busy||changed" class="muted">{{ busy ? operation : '修改已暂存。应用规则后需要重新检查结果。' }}</p>
        </div>
        <div class="audit-actions">
          <button v-if="changed" class="btn" :disabled="locked||!draft.value" @click="apply">应用规则并重新分析</button>
          <button class="btn btn-primary" :disabled="locked||changed||!checked" @click="confirm">确认审核，去选模板</button>
        </div>
      </footer>
    </template>
  </section>
</template>
<style scoped src="../styles/text-audit.css"></style>
