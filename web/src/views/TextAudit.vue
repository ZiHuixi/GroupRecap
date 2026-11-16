<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,watch,ref} from 'vue'
import {useRouter} from 'vue-router'
import {requestJSON} from '../api/http'
import {highlighted,parseRule,ruleNames,ruleRows,rulesFromRows,rulesKey,type RuleKind,type RuleRow,type Rules} from '../lib/text-audit'
type Evidence={source:string;kind:string;label:string;value:number|string;unit?:string;numerator?:number;denominator?:number}
type Suggestion={action:'join'|'split';word:string;parts:string[];support:'heuristic';priority:'high'|'medium'|'low';reasons:string[];evidence:Evidence[]}
type Candidate={word:string;count:number;counts?:Record<string,number>;wordFrequency?:number|null;deduplicatedWordFrequency?:number|null;sources:string[];classifications?:string[];reasons?:string[];warnings?:string[];evidence?:Evidence[];suggestions?:Suggestion[]}
type Review=Rules&{analysisId:string;token:string;confirmed:boolean;candidates:Candidate[]}
type Context={analysisId:string;word:string;available:boolean;reason:string|null;totalMatches:number;matchedMessages:number;examples:{id:string;name:string;time:string;text:string;highlights:{start:number;end:number}[];tokens:string[];analysisText:string;truncated:boolean}[];hasMore:boolean}
type Preview={original:string;before:{text:string;tokens:string[]};after:{text:string;tokens:string[]};changed:boolean}
const props=defineProps<{id:string}>(),router=useRouter()
const review=ref<Review|null>(null),error=ref(''),message=ref(''),busy=ref(false),operation=ref(''),query=ref(''),source=ref('all'),onlySuggestions=ref(false),page=ref(0)
const rules=ref<RuleRow[]>([]),selected=ref<string[]>([]),checked=ref(false),ignored=ref<string[]>([]),active=ref(''),context=ref<Context|null>(null),contextBusy=ref(false),contextError=ref(''),preview=ref<Preview|null>(null),previewBusy=ref(false),previewError=ref('')
const editor=ref<RuleRow>({kind:'join',word:'',value:''}),processing=ref<RuleKind|'keep'>('keep'),editing=ref<number|null>(null),ruleError=ref(''),sample=ref(''),contextCount=ref(5)
const inspectWord=ref(''),locked=computed(()=>busy.value||previewBusy.value)
let generation=0,contextRequest=0,previewRequest=0,loadAbort:AbortController|undefined,contextAbort:AbortController|undefined,previewAbort:AbortController|undefined
const sourceNames:Record<string,string>={'word.cloud':'常用词','word.abbrev':'缩写','word.kaomoji':'颜文字','word.pairs':'相邻词组','meme.hot':'热门短语候选','meme.numeric':'数字串','meme.stats':'梗候选'}
const priorityNames={high:'优先查看',medium:'值得查看',low:'谨慎判断'}
const currentCandidate=computed(()=>review.value?.candidates.find(row=>row.word===active.value))
const activeRules=computed(()=>rules.value.filter(row=>row.word===active.value))
const activeRuleText=computed(()=>activeRules.value.map(row=>ruleNames[row.kind]+(row.value?' → '+row.value:'')).join('；'))
const suggestions=computed(()=>review.value?.candidates.flatMap(row=>(row.suggestions||[]).map(suggestion=>({candidate:row,...suggestion})))||[])
function suggestionKey(s:Suggestion){return s.action+'\0'+s.word+'\0'+s.parts.join('\0')}
function hasRule(s:Suggestion){return rules.value.some(row=>row.kind===s.action&&row.word===s.word)}
const pending=computed(()=>suggestions.value.filter(s=>!ignored.value.includes(suggestionKey(s))&&!hasRule(s)))
const filtered=computed(()=>{const rows=review.value?.candidates.filter(row=>row.word.toLocaleLowerCase().includes(query.value.trim().toLocaleLowerCase())&&(source.value==='all'||row.sources.includes(source.value)||source.value in (row.counts||{}))&&(!onlySuggestions.value||(row.suggestions||[]).some(s=>!ignored.value.includes(suggestionKey(s))&&!hasRule(s))))||[];return rows.sort((a,b)=>{const av=countFor(a),bv=countFor(b);return (bv??-1)-(av??-1)||a.word.localeCompare(b.word,'zh-CN')})})
const visible=computed(()=>filtered.value.slice(page.value*40,(page.value+1)*40))
const sourceOptions=computed(()=>[...new Set(review.value?.candidates.flatMap(row=>[...row.sources,...Object.keys(row.counts||{})])||[])])
const draft=computed(()=>{try{return {value:rulesFromRows(rules.value),error:''}}catch(e){return {value:null,error:err(e)}}})
const changed=computed(()=>!!review.value&&(!draft.value.value||rulesKey(draft.value.value)!==rulesKey(review.value)))
function err(e:unknown){return e instanceof Error?e.message:String(e)}
function countLabel(ref:string){if(ref.startsWith('meme.stats::')&&ref.endsWith('::allCandidates'))return '全部梗候选池命中';if(ref.startsWith('meme.stats::')&&ref.endsWith('::suppressedCandidates'))return '被抑制候选池命中';if(ref==='word.cloud::main')return '最终词频';if(ref==='word.cloud::dedup')return '去复读词频';if(ref.startsWith('word.pairs::'))return '相邻候选';if(ref.startsWith('meme.hot::'))return '热门短语候选命中';if(ref.startsWith('meme.'))return (sourceNames[ref.split('::')[0]!]||ref)+'命中';return (sourceNames[ref.split('::')[0]!]||ref)+'命中'}
function countFor(row:Candidate,ref=source.value==='all'?'word.cloud::main':source.value){const value=row.counts?.[ref]??(ref==='word.cloud::main'?row.wordFrequency:ref==='word.cloud::dedup'?row.deduplicatedWordFrequency:null);return typeof value==='number'&&Number.isFinite(value)?value:null}
function sourceLabel(sources:string[]){return [...new Set(sources.map(countLabel))].join(' · ')}
function countRows(row:Candidate){const keys=[...new Set(['word.cloud::main',...row.sources,...Object.keys(row.counts||{})])];return keys.map(ref=>({ref,label:countLabel(ref),value:countFor(row,ref)}))}
function evidenceValue(item:Evidence){return String(item.value)+(item.unit||'')+(item.denominator!=null?'（'+item.numerator+' / '+item.denominator+'）':'')}
function abortRead(){contextAbort?.abort();previewAbort?.abort();contextRequest++;previewRequest++;contextBusy.value=false;previewBusy.value=false}
function invalidate(){checked.value=false;preview.value=null;previewError.value='';previewAbort?.abort();previewRequest++;previewBusy.value=false}
async function load(id:string){
 const version=++generation;loadAbort?.abort();abortRead();loadAbort=new AbortController();review.value=null;busy.value=true;operation.value='正在读取文字审计';error.value='';active.value='';context.value=null;contextError.value='';contextCount.value=5;previewError.value='';ruleError.value='';message.value='';inspectWord.value='';sample.value='';rules.value=[];selected.value=[];query.value='';source.value='all';onlySuggestions.value=false;ignored.value=[];checked.value=false;preview.value=null;editing.value=null;processing.value='keep';editor.value={kind:'join',word:'',value:''}
 try{const next=await requestJSON<Review>('/analysis/'+encodeURIComponent(id)+'/text-review',{signal:loadAbort.signal});if(version!==generation)return;review.value={...next,joinedWords:next.joinedWords||[],splitWords:next.splitWords||{}};rules.value=ruleRows(review.value);page.value=0}
 catch(e){if(version===generation&&!(e instanceof DOMException&&e.name==='AbortError'))error.value=err(e)}finally{if(version===generation){busy.value=false;operation.value=''}}
}
watch(()=>props.id,id=>void load(id),{immediate:true})
watch([query,source,onlySuggestions],()=>{page.value=0})
watch(rules,invalidate,{deep:true})
watch(sample,()=>{preview.value=null;previewError.value='';previewAbort?.abort();previewRequest++;previewBusy.value=false})
onBeforeUnmount(()=>{generation++;loadAbort?.abort();abortRead()})
async function inspect(word:string,limit=5){
 if(busy.value||!word.trim())return
 if(active.value!==word.trim()){syncEditor(word.trim());ruleError.value='';message.value=''}
 active.value=word.trim();inspectWord.value=word.trim();contextCount.value=limit;context.value=null;contextError.value='';contextBusy.value=true;contextAbort?.abort();contextAbort=new AbortController();const request=++contextRequest,version=generation,id=props.id
 try{const result=await requestJSON<Context>('/analysis/'+encodeURIComponent(id)+'/text-review/context?word='+encodeURIComponent(word.trim())+'&limit='+limit,{signal:contextAbort.signal});if(version===generation&&request===contextRequest){context.value=result;await nextTick();if(innerWidth<=900)document.querySelector('.audit-detail')?.scrollIntoView({behavior:'smooth',block:'start'})}}
 catch(e){if(version===generation&&request===contextRequest&&!(e instanceof DOMException&&e.name==='AbortError'))contextError.value=err(e)}finally{if(version===generation&&request===contextRequest)contextBusy.value=false}
}
function chooseProcessing(){if(processing.value!=='keep'){if(editor.value.kind!==processing.value)editor.value.value='';editor.value.kind=processing.value}editor.value.word=active.value;ruleError.value=''}
function syncEditor(word:string){let index=rules.value.findIndex(row=>row.word===word&&row.kind!=='exclude');if(index<0)index=rules.value.findIndex(row=>row.word===word);const row=rules.value[index];editing.value=row?index:null;processing.value=row?.kind||'keep';editor.value=row?{...row}:{kind:'join',word,value:''}}
function resetRules(){if(busy.value||!review.value)return;rules.value=ruleRows(review.value);syncEditor(active.value);ruleError.value='';message.value='已撤销全部未应用修改。'}
function prepare(kind:RuleKind,word=active.value,value=''){if(busy.value)return;editing.value=null;processing.value=kind;editor.value={kind,word,value};ruleError.value=''}
function saveRule(){
 if(busy.value)return;ruleError.value=''
 if(processing.value==='keep'){rules.value=rules.value.filter(row=>row.word!==active.value);syncEditor(active.value);message.value='已撤销本词规则，统一应用后恢复自动分析。';return}
 try{const row=parseRule(editor.value);const next=rules.value.filter(existing=>existing.word!==row.word||(row.kind==='exclude'?existing.kind!=='exclude':existing.kind==='exclude'));next.push(row);rulesFromRows(next);rules.value=next;syncEditor(row.word);if(active.value!==row.word)void inspect(row.word);message.value='已加入草稿。同词的合词、拆词和写法归一互相替换；完成后统一应用并重新分析。'}catch(e){ruleError.value=err(e)}
}
async function editRule(index:number){if(busy.value)return;const version=generation,original=rules.value[index],row={...original!};if(active.value!==row.word)await inspect(row.word);if(version!==generation||active.value!==row.word||rules.value[index]!==original)return;editing.value=index;processing.value=row.kind;editor.value=row;ruleError.value='';await nextTick();document.getElementById('audit-rule-editor')?.scrollIntoView({behavior:'smooth',block:'center'})}
function removeRule(index:number){if(busy.value)return;rules.value=rules.value.filter((_,i)=>i!==index);syncEditor(active.value)}
function excludeSelected(){if(busy.value)return;const next=[...rules.value];selected.value.forEach(word=>{if(!next.some(r=>r.kind==='exclude'&&r.word===word))next.push({kind:'exclude',word,value:''})});rules.value=next;selected.value=[]}
function useSuggestion(s:Suggestion){if(busy.value)return;prepare(s.action,s.word,s.action==='split'?s.parts.join(' / '):'');saveRule()}
function ignoreSuggestion(s:Suggestion){if(!busy.value)ignored.value=[...ignored.value,suggestionKey(s)]}
async function previewDraft(){
 if(busy.value||!review.value||!draft.value.value)return;previewBusy.value=true;previewError.value='';previewAbort?.abort();previewAbort=new AbortController();const request=++previewRequest,version=generation
 try{const result=await requestJSON<Preview>('/analysis/'+encodeURIComponent(props.id)+'/text-review/preview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:review.value.token,text:sample.value||undefined,...draft.value.value}),signal:previewAbort.signal});if(version===generation&&request===previewRequest)preview.value=result}
 catch(e){if(version===generation&&request===previewRequest&&!(e instanceof DOMException&&e.name==='AbortError'))previewError.value=err(e)}finally{if(version===generation&&request===previewRequest)previewBusy.value=false}
}
async function apply(){
 if(busy.value||!review.value||!draft.value.value||!changed.value)return;busy.value=true;operation.value='正在应用规则并重新分析';abortRead();error.value='';const version=generation,id=props.id
 try{const next=await requestJSON<{analysisId:string}>('/analysis/'+encodeURIComponent(id)+'/text-review',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:review.value.token,...draft.value.value})});if(version!==generation)return;if(next.analysisId===id)await load(id);else await router.replace('/audit/'+encodeURIComponent(next.analysisId))}
 catch(e){if(version===generation)error.value=err(e)}finally{if(version===generation){busy.value=false;operation.value=''}}
}
async function confirm(){
 if(busy.value||!review.value||changed.value||!checked.value)return;busy.value=true;operation.value='正在确认审计';abortRead();error.value='';const version=generation,id=props.id
 try{await requestJSON('/analysis/'+encodeURIComponent(id)+'/text-review/confirm',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:review.value.token})});if(version===generation)await router.push('/select/'+encodeURIComponent(id))}catch(e){if(version===generation)error.value=err(e)}finally{if(version===generation){busy.value=false;operation.value=''}}
}
</script>

<template>
<main class="wrap audit-page" :aria-busy="busy">
 <header class="audit-header"><div><p class="audit-eyebrow">分析结果 <span>→</span> 文字审计 <span>→</span> 报告编辑器</p><h1>让这些词，读起来更准确。</h1><p class="muted">先选词看原文，再为这个词选择处理方式。全部检查完成后，统一应用规则并重新分析。</p></div><span v-if="review?.confirmed&&!changed" class="status-tag">本报告已确认</span></header>
 <div v-if="error" class="audit-alert" role="alert">{{error}} <button v-if="!review" class="btn btn-sm" :disabled="busy" @click="load(id)">重新读取</button></div>
 <div v-if="!review" class="audit-loading" role="status">{{busy?'正在读取词语、规则与审核建议…':'未能读取审计结果，请重试。'}}</div>
 <template v-else>
 <div class="audit-overview"><div><strong>{{review.candidates.length.toLocaleString()}}</strong><span>词语与梗候选</span></div><div><strong>{{pending.length}}</strong><span>待看建议</span></div><div><strong>{{rules.length}}</strong><span>当前规则 <b v-if="changed">· 有未应用修改</b></span></div><p>建议依据来自本报告的词频与相邻关系。<br/>优先级表示查看顺序，<strong>不代表分词准确率</strong>。</p></div>
 <fieldset :disabled="locked" class="audit-workspace">
 <section class="audit-main audit-panel"><div class="section-title"><div><p class="audit-kicker">01 / 检查结果</p><h2>从词语回到原文</h2></div><span class="muted">{{filtered.length}} 项</span></div>
 <div class="audit-filters"><label class="search-field"><span class="sr-only">搜索词语</span><input v-model="query" class="input" placeholder="搜索词语、梗或数字…"/></label><label><span class="sr-only">筛选来源</span><select v-model="source" class="input" aria-label="筛选来源"><option value="all">全部来源</option><option v-for="key in sourceOptions" :key="key" :value="key">{{countLabel(key)}}</option></select></label><label class="check-label"><input v-model="onlySuggestions" type="checkbox"/> 仅待看建议</label></div>
 <div v-if="selected.length" class="selection-bar"><span>已选 {{selected.length}} 项</span><button class="text-button" @click="excludeSelected">剔除所选</button><button class="text-button" @click="selected=[]">清空选择</button></div>
 <div class="candidate-list"><div class="candidate-head"><span>选择</span><span>词语 / 梗</span><span>{{source==='all'?'最终词频':countLabel(source)}}</span><span>操作</span></div><article v-for="row in visible" :key="row.word" class="candidate-row" :class="{'is-active':active===row.word}"><label class="row-checkbox"><input v-model="selected" type="checkbox" :value="row.word" :aria-label="'选择 '+row.word"/></label><div class="candidate-word"><button class="word-button" @click="inspect(row.word)">{{row.word}}</button><small>{{sourceLabel(row.sources)}}</small><div class="row-badges"><span v-for="verdict in row.classifications||[]" :key="verdict" class="verdict-tag">{{verdict}}</span><span v-if="row.suggestions?.some(s=>!ignored.includes(suggestionKey(s))&&!hasRule(s))" class="suggestion-tag">有审核建议</span><span v-for="rule in rules.filter(r=>r.word===row.word)" :key="rule.kind" class="rule-tag">{{ruleNames[rule.kind]}}</span></div></div><span class="candidate-count" :data-count-source="source==='all'?'word.cloud::main':source"><strong v-if="countFor(row)!==null">{{countFor(row)!.toLocaleString()}}</strong><small v-else>{{source==='all'||source==='word.cloud::main'?'词频榜未列出':'暂无该口径'}}</small></span><button class="text-button" @click="inspect(row.word)">{{active===row.word?'正在查看':'看原文 ↗'}}</button></article></div>
 <div v-if="!visible.length" class="empty-state"><strong>没有符合条件的候选</strong><p>调整筛选，或在右侧手动输入任意词语查看原文、添加规则。</p></div>
 <div class="audit-pagination"><button class="btn btn-sm" :disabled="page===0" @click="page--">上一页</button><span>第 {{page+1}} / {{Math.max(1,Math.ceil(filtered.length/40))}} 页</span><button class="btn btn-sm" :disabled="(page+1)*40>=filtered.length" @click="page++">下一页</button></div>
 </section>
 <aside class="audit-detail audit-panel">
 <div class="section-title"><div><p class="audit-kicker">02 / 看原文，决定怎么处理</p><h2>{{active||'选一个词开始'}}</h2></div><span v-if="contextBusy" class="muted" role="status">读取中…</span></div>
 <form class="inspect-form" @submit.prevent="inspect(inspectWord||active)"><input v-model="inspectWord" class="input" aria-label="要查看原文的词语" placeholder="也可以手动输入任意词语"/><button class="btn" :disabled="!inspectWord.trim()&&!active" type="submit">查原文</button></form>
 <p v-if="!active" class="empty-hint">在左侧选词，先看原文和当前分词，再决定是否调整。没有列出的词，也可以在上方输入。</p>
 <template v-if="active">
 <section v-if="currentCandidate" class="word-counts" aria-label="本词各口径统计"><div v-for="metric in countRows(currentCandidate)" :key="metric.ref" :data-source="metric.ref"><span>{{metric.label}}</span><strong v-if="metric.value!==null">{{metric.value.toLocaleString()}}</strong><small v-else>词频榜未列出</small></div><p>这些数字口径不同，不相加、不直接相减。词频榜未列出不等于 0，可能受榜单截断或过滤影响。</p></section>
 <div class="examples-title"><h3>原文与基础分词</h3><small v-if="context">原文命中 {{context.totalMatches}} 处 · {{context.matchedMessages}} 条消息</small></div>
 <p v-if="context" class="context-count-note">原文命中包含长词中的连续文本，不等于最终词频，不用于直接扣减。下方展示基础分词；分析还会自动发现和合并新词，最终词频以重算结果为准。</p>
 <p v-if="contextError" class="inline-error" role="alert">{{contextError}} <button class="text-button" @click="inspect(active,contextCount)">重试</button></p><p v-if="contextBusy" class="muted" role="status">正在查找“{{active}}”的原文…</p>
 <div class="example-list"><article v-for="(example,index) in context?.examples||[]" :key="index" class="example-card"><p><template v-for="(part,i) in highlighted(example.text,example.highlights.map(range=>[range.start,range.end]))" :key="i"><mark v-if="part.match">{{part.text}}</mark><span v-else>{{part.text}}</span></template></p><p v-if="example.truncated" class="small-copy muted">长消息已截取匹配位置附近内容。</p><div v-if="example.name||example.time" class="example-meta">{{[example.name,example.time].filter(Boolean).join(' · ')}}</div><div class="token-line"><span class="token-label">基础分词</span><span v-for="(token,i) in example.tokens" :key="i" class="token">{{token}}</span></div><p v-if="example.analysisText!==example.text" class="analysis-text">用于分词：{{example.analysisText}}</p><button class="text-button" @click="sample=example.text;preview=null">用这句试分词</button></article></div>
 <p v-if="context?.available&&!context.examples.length" class="empty-hint">没有找到可展示的原文。可以换一个写法查询。</p><p v-if="context?.reason" class="muted small-copy">{{context.reason}}</p><button v-if="context&&context.hasMore&&contextCount<20" class="text-button" @click="inspect(active,Math.min(20,contextCount+5))">再看几条例句 ↓</button>
 <section id="audit-rule-editor" class="word-treatment"><p v-if="activeRules.length" class="current-word-rules">本词已有规则：{{activeRuleText}}。改变处理方式会替换本词的互斥规则，其他词保持原样。</p><label class="treatment-select"><span>本词处理</span><select v-model="processing" class="input" aria-label="本词处理" @change="chooseProcessing"><option value="keep">不设规则，保持自动分析</option><option value="join">把连续文本计为一个完整词</option><option value="split">拆成多个词</option><option value="merge">与另一种写法统一</option><option value="exclude">从文字统计中剔除</option></select></label>
 <template v-if="processing!=='keep'"><p class="rule-explanation">{{processing==='join'?'重算时将这段连续文本识别为一个词；组成它的短词会按新的分词结果重新统计，不需要手动扣减。':processing==='split'?'用空格、逗号或 / 分隔。拆开的部分拼接后必须与原词完全相同。':processing==='merge'?'把这个写法的统计统一到目标写法；这与调整分词边界是两回事。':'精确剔除这个分析候选；原始消息保持完整。'}}</p>
 <div class="rule-fields"><label><span>{{processing==='join'?'连续原文':processing==='merge'?'原写法':'原词'}}</span><input v-model="editor.word" readonly class="input" aria-label="处理原词" :placeholder="processing==='join'?'例如：笑死':'输入要处理的词'"/></label><label v-if="processing==='split'||processing==='merge'"><span>{{processing==='split'?'拆分结果':'统一写法'}}</span><input v-model="editor.value" class="input" :aria-label="processing==='split'?'拆分结果':'统一写法'" :placeholder="processing==='split'?'例如：原神 / 启动':'例如：哔哩哔哩'"/></label></div><p class="source-lock-note">处理其他词，请先在上方查原文切换。</p><button class="btn" :disabled="!editor.word.trim()" @click="saveRule">{{editing===null?'加入待应用规则':'保存规则修改'}}</button><button v-if="editing!==null" class="text-button" @click="syncEditor(active);ruleError=''">取消编辑</button></template>
 <template v-else><p class="rule-explanation">{{activeRules.length?'保存后将撤销本词规则，统一应用后恢复自动分析。':'这个词合适，就继续看其他词。需要调整时，再选择处理方式。'}}</p><button v-if="activeRules.length" class="btn" @click="saveRule">撤销本词规则</button></template><p v-if="ruleError" class="inline-error" role="alert">{{ruleError}}</p><p v-if="message" class="small-copy" role="status">{{message}}</p></section>
 <details v-if="currentCandidate?.suggestions?.length" class="suggestion-details"><summary>还有 {{currentCandidate.suggestions.length}} 条统计建议，可辅助判断</summary><section v-for="suggestion in currentCandidate.suggestions" :key="suggestionKey(suggestion)" class="suggestion-box"><div class="suggestion-heading"><span class="priority" :data-priority="suggestion.priority">{{priorityNames[suggestion.priority]}}</span><strong>建议{{ruleNames[suggestion.action]}}</strong></div><p class="suggestion-expression">{{suggestion.action==='join'?suggestion.parts.join(' + ')+' → '+suggestion.word:suggestion.word+' → '+suggestion.parts.join(' / ')}}</p><p v-for="reason in suggestion.reasons" :key="reason" class="evidence-reason">{{reason}}</p><ul v-if="suggestion.evidence.length" class="evidence-list"><li v-for="(item,i) in suggestion.evidence" :key="i">{{item.label}} <strong>{{evidenceValue(item)}}</strong></li></ul><p class="suggestion-note">优先级表示查看顺序，不代表分词准确率。</p><div class="audit-actions"><button class="btn btn-sm" :disabled="hasRule(suggestion)" @click="useSuggestion(suggestion)">{{hasRule(suggestion)?'已加入待应用规则':'采用这条建议'}}</button><button class="text-button" :disabled="ignored.includes(suggestionKey(suggestion))" @click="ignoreSuggestion(suggestion)">{{ignored.includes(suggestionKey(suggestion))?'本次已略过':'暂不采用'}}</button></div></section></details>
 <p v-for="warning in currentCandidate?.warnings||[]" :key="warning" class="warning-note">{{warning}}</p><details v-if="currentCandidate?.reasons?.length||currentCandidate?.evidence?.length" class="source-details"><summary>查看统计口径与候选依据</summary><p v-for="reason in currentCandidate?.reasons" :key="reason">{{reason}}</p><ul class="evidence-list"><li v-for="(item,i) in currentCandidate?.evidence" :key="i">{{item.label}} <strong>{{evidenceValue(item)}}</strong></li></ul></details>
 </template>
 </aside>
 <section class="audit-rules audit-panel"><div class="section-title"><div><p class="audit-kicker">03 / 调整规则</p><h2>规则清单</h2></div><button v-if="changed" class="text-button" @click="resetRules">撤销全部未应用修改</button></div><p class="muted small-copy">在上方逐词处理，在这里检查规则；全部处理完成后，统一应用并重新分析。</p>
 <div v-if="rules.length" class="saved-rules"><article v-for="(rule,index) in rules" :key="rule.kind+'-'+rule.word+'-'+index" class="saved-rule"><span class="rule-type">{{ruleNames[rule.kind]}}</span><strong>{{rule.word}}</strong><span v-if="rule.value" class="rule-destination">→ {{rule.value}}</span><div><button class="text-button" @click="editRule(index)">编辑</button><button class="text-button" @click="removeRule(index)">撤销</button></div></article></div><p v-else class="empty-hint">还没有规则。结果合适时，可以直接检查并确认。</p><p v-if="draft.error" class="inline-error" role="alert">{{draft.error}}</p>
 <section class="draft-preview"><div><h3>用一句原文试试看</h3><p class="muted small-copy">只预览当前规则草稿的分词效果，不改变分析结果。</p></div><textarea v-model="sample" class="input" rows="2" placeholder="输入原文，或从上方例句选择一句" @input="preview=null"/><button class="btn" :disabled="!sample.trim()||!draft.value||previewBusy" @click="previewDraft">{{previewBusy?'正在试分词…':'预览草稿分词'}}</button><p v-if="previewError" class="inline-error" role="alert">{{previewError}}</p><template v-if="preview"><div v-if="preview.before" class="token-line"><span class="token-label">当前规则</span><span v-for="(token,index) in preview.before.tokens" :key="index" class="token">{{token}}</span></div><div class="token-line preview-result"><span class="token-label">规则草稿</span><span v-for="(token,index) in preview.after.tokens" :key="index" class="token">{{token}}</span></div><p v-if="preview.before.text!==preview.after.text" class="preview-analysis">草稿分析文本：{{preview.after.text}}</p><p class="muted small-copy">{{preview.changed?'草稿改变了这句的分词结果；应用并重算后才会更新统计。':'这句原文的分词结果没有变化。'}}</p></template></section>
 </section>
 </fieldset>
 <footer class="audit-confirm"><div><label class="check-label"><input v-model="checked" type="checkbox" :disabled="locked||changed"/> 我已对照原文检查词语与梗，确认可以继续</label><p class="muted">{{busy?operation:changed?'规则草稿尚未生效。先应用并重新分析，再检查新结果。':'有疑问的词可继续查看原文；审核建议由你决定是否采用。'}}</p></div><div class="audit-actions"><button v-if="changed" class="btn" :disabled="locked||!draft.value" @click="apply">{{busy?'处理中…':'应用规则并重新分析'}}</button><button class="btn btn-primary" :disabled="locked||changed||!checked" @click="confirm">确认审计，继续 →</button></div></footer>
 </template>
</main>
</template>
<style scoped src="../styles/text-audit.css"></style>
