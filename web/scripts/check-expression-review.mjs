import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {pathToFileURL} from 'node:url'
import ts from 'typescript'
import {parse,compileScript,compileTemplate} from 'vue/compiler-sfc'
import {createRenderer,nextTick} from 'vue'

const moduleURL=source=>'data:text/javascript;base64,'+Buffer.from(source).toString('base64')
const transpile=source=>ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}}).outputText
const helperURL=moduleURL(transpile(readFileSync(new URL('../src/lib/expression-review.ts',import.meta.url),'utf8')))
const {expressionView,recapScore,orderExpressions}=await import(helperURL)
for(const word of ['742',' 666 ','１２３','١٢٣'])assert.equal(expressionView(word),'numeric')
for(const word of ['死亡搁浅2','742研习社','12.5','-12','12 34','第2',''])assert.equal(expressionView(word),'expression')
const evidence=(senders,days,episodes)=>[{source:'meme.hot::main',kind:'senders',value:senders},{source:'meme.hot::main',kind:'days',value:days},{source:'meme.hot::main',kind:'reuse_episodes',value:episodes}]
const burst={word:'今晚我们起飞',count:30,evidence:evidence(18,1,1)}
const mundane={word:'通用',count:1000,evidence:[...evidence(80,100,100),{source:'meme.hot::main',kind:'review_stopword',value:1}]}
assert.ok(recapScore({...burst,evidence:evidence(64,1,1)},512)>recapScore(mundane,1000),'A large one-day burst can still outrank a frequent stopword without a cross-day gate')
for(const [kind,low,high] of [['count',64,256],['senders',16,48],['days',14,120],['reuse_episodes',12,120]]){
 const sample=value=>({...burst,evidence:[{source:'meme.hot::main',kind,value}]})
 assert.ok(recapScore(sample(high),kind==='count'?high:30)>recapScore(sample(low),kind==='count'?low:30),kind+' must retain ordering information beyond the previous cap')
}
const variantRow={...burst,variants:Array.from({length:4},(_,i)=>({text:'写法'+i,count:1}))}
assert.equal(recapScore(variantRow,30),recapScore({...variantRow,variants:Array.from({length:200},(_,i)=>({text:'写法'+i,count:1}))},30),'Variant contribution must saturate')
const rows=[{...burst,word:'今天一起去看海边星空',count:64,evidence:evidence(16,14,12)},{...burst,word:'一起去看海边星空',count:63,evidence:evidence(16,14,12)},{...burst,word:'火锅研究正式启动',count:50,evidence:evidence(16,14,12)},mundane]
const before=structuredClone(rows),ordered=orderExpressions(rows,'recap',row=>row.count)
assert.deepEqual(ordered.slice(0,2).map(row=>row.word),[rows[0].word,rows[2].word],'Similar strings can move down without being merged or hidden')
assert.equal(new Set(ordered).size,rows.length);assert.deepEqual(rows,before)
assert.equal(orderExpressions(rows,'count',row=>row.count)[0],mundane)
assert.deepEqual(orderExpressions(rows,'count',row=>row.word===mundane.word?null:row.count).at(-1),mundane,'Missing selected-source counts cannot fall back to another unit')
const overlapRows=[{...burst,word:'海风吹过窗台',variants:[{text:'共同保存的完整写法',count:1}]},{...burst,word:'今天阳光很好',variants:[{text:'共同保存的完整写法',count:1}]},{...burst,word:'山谷重新开放',count:29}]
const overlapOrder=orderExpressions(overlapRows,'recap',row=>row.count)
assert.equal(overlapOrder[1],overlapRows[2],'An exact saved variant shared across two candidates can gently separate their positions')
assert.equal(overlapOrder.length,3)

// Mount the actual script with a tiny renderer to exercise asynchronous tab,
// source, pagination, selection, and exclusion transitions without a browser.
const fixture={analysisId:'demo',token:'token',joinedWords:[],splitWords:{},mergedWords:{},excludedWords:['词语保留'],excludedMemes:['既有表达排除'],candidates:[
 {domain:'word',word:'独立词',count:3,counts:{'word.cloud::main':3},sources:['word.cloud::main']},
 ...Array.from({length:45},(_,i)=>({domain:'meme',word:'表达'+i,count:i+1,counts:{'meme.hot::main':i+1},sources:['meme.hot::main']})),
 {domain:'meme',word:'死亡搁浅2',count:5,counts:{'meme.hot::main':5},sources:['meme.hot::main']},
 {domain:'meme',word:'完整长表达'.repeat(31),count:7,counts:{'meme.hot::main':7},sources:['meme.hot::main']},
 {domain:'meme',word:'742研习社',count:26,counts:{'meme.hot::main':26},sources:['meme.hot::main'],supportScope:'validated_bodies',variants:[{text:'742研习社',count:4},{text:'今天742研习社正式开课',count:22}]},
 {domain:'meme',word:'742',count:20,counts:{'meme.numeric::main':20},sources:['meme.numeric::main']},
 {domain:'meme',word:'666',count:30,counts:{'meme.numeric::main':30},sources:['meme.numeric::main']},
]}
const contextResponse=value=>new Response(JSON.stringify({type:'result',result:value})+'\n')
const pending=[]
const previousGlobals={innerWidth:globalThis.innerWidth,fetch:globalThis.fetch,document:globalThis.document}
globalThis.innerWidth=1440
globalThis.document={getElementById:()=>null}
globalThis.fetch=(url,{signal})=>new Promise(resolve=>pending.push({url,signal,resolve}))
globalThis.__auditFixture=fixture
const httpURL=moduleURL(`export const API_BASE='/api';export async function requestJSON(){return globalThis.__auditFixture};export async function readError(){return 'error'}`)
const routerURL=moduleURL(`export function onBeforeRouteLeave(){};export function onBeforeRouteUpdate(){};export function useRouter(){return {replace:async()=>{},push:async()=>{}}}`)
const streamURL=moduleURL(transpile(readFileSync(new URL('../src/lib/context-stream.ts',import.meta.url),'utf8')))
const rulesURL=moduleURL(transpile(readFileSync(new URL('../src/lib/text-audit.ts',import.meta.url),'utf8')))
const {ruleNames}=await import(rulesURL)
let source=readFileSync(new URL('../src/views/TextAudit.vue',import.meta.url),'utf8').replace('</script>',`defineExpose({domain,memeView,memeOrder,source,page,selected,filtered,visible,sourceOptions,currentCandidate,active,context,contextBusy,contextError,contextCount,contextVariantOnly,exampleNotice,maxExamples,rules,inspect,inspectVariant,loadMoreExamples,retryExamples,excludeSelected,editRule,countSource,countFor,query,processing,chooseProcessing,saveRule,draft,inspectRelatedExpression,independentNumeric,emptyContextMessage,sameWord,rulesForWord,syncEditor,activeRules,editor,hasRule,suggestionKey})\n</script>`)
const {descriptor}=parse(source)
const require=createRequire(import.meta.url),vueURL=pathToFileURL(require.resolve('vue/dist/vue.runtime.esm-bundler.js')).href
let compiled=transpile(compileScript(descriptor,{id:'audit-test'}).content)
for(const [from,to] of [['vue',vueURL],['vue-router',routerURL],['../api/http',httpURL],['../lib/context-stream',streamURL],['../lib/text-audit',rulesURL],['../lib/expression-review',helperURL]])compiled=compiled.replaceAll(`from '${from}'`,`from '${to}'`).replaceAll(`from "${from}"`,`from '${to}'`)
const component=(await import(moduleURL(compiled+'\n//# sourceURL=text-audit-check.js'))).default
async function templateRenderer(template){const compiled=compileTemplate({source:template,id:'audit-variant-check'});assert.deepEqual(compiled.errors,[]);return (await import(moduleURL(compiled.code.replaceAll('from "vue"', "from '"+vueURL+"'")))).render}
const numericTemplate=descriptor.template.content.match(/<section v-if="independentNumeric&&context"[\s\S]*?<\/section>/)[0]
const relatedTemplate=descriptor.template.content.match(/<section v-if="independentNumeric&&context\?\.relatedExpressions\?\.length"[\s\S]*?<\/section>/)[0]
const renderNumericContext=await templateRenderer('<div>'+numericTemplate+relatedTemplate+'</div>')
const variantsTemplate=descriptor.template.content.match(/<div v-if="evidenceCandidate.variants[\s\S]*?<\/div>/)[0]
const renderVariants=await templateRenderer(variantsTemplate)
const renderMainButton=await templateRenderer(descriptor.template.content.match(/<button class="word-button"[\s\S]*?<\/button>/)[0])
const renderMore=await templateRenderer(descriptor.template.content.match(/<button v-if="context.hasMore[\s\S]*?<\/button>/)[0])
const renderRetry=await templateRenderer(descriptor.template.content.match(/<p v-if="contextError"[\s\S]*?<\/p>/)[0])
const renderVariantNote=await templateRenderer(descriptor.template.content.match(/<p v-if="context\?\.exampleScope==='variant'"[\s\S]*?<\/p>/)[0])
const renderRuleBadge=await templateRenderer(descriptor.template.content.match(/<span v-for="rule in rulesForWord\(row.word\)"[\s\S]*?<\/span>/)[0])
assert.doesNotMatch(descriptor.template.content,/class="family-review-list"/,'Family evidence must not create a second list above the ordered candidates')
const familiesTemplate=descriptor.template.content.match(/<div v-if="evidenceCandidate.expressionFamilies[\s\S]*?<\/section>\s*<\/div>/)[0]
const renderFamilies=await templateRenderer(familiesTemplate)
const vnodeText=node=>node==null?'':Array.isArray(node)?node.map(vnodeText).join(''):typeof node==='object'?vnodeText(node.children):String(node)
const vnodeButtons=node=>node==null||typeof node!=='object'?[]:Array.isArray(node)?node.flatMap(vnodeButtons):[...(node.type==='button'?[node]:[]),...vnodeButtons(node.children)]
component.render=()=>null
const renderer=createRenderer({createComment:()=>({}),insert(){},remove(){},parentNode:()=>null,nextSibling:()=>null})
const app=renderer.createApp(component,{id:'demo'}),vm=app.mount({})
await nextTick();await nextTick()
vm.domain='meme';await nextTick()
assert.equal(vm.filtered.length,48);assert.equal(vm.filtered.some(row=>row.word==='742'),false)
assert.equal(vm.sourceOptions.includes('meme.numeric::main'),false)
vm.memeOrder='count';vm.page=1;vm.selected=['表达44'];vm.source='meme.hot::main';await nextTick()
vm.page=1;await nextTick();assert.equal(vm.visible.length,8)
const inspection=vm.inspect('表达44');await nextTick();assert.equal(vm.contextBusy,true)
vm.memeView='numeric';await nextTick()
assert.equal(pending[0].signal.aborted,true,'Changing numeric/expression views aborts the in-flight context')
assert.equal(vm.contextBusy,false);assert.equal(vm.active,'');assert.equal(vm.context,null)
assert.equal(vm.page,0);assert.deepEqual(vm.selected,[]);assert.equal(vm.source,'all')
assert.deepEqual(vm.filtered.map(row=>row.word),['666','742'])
assert.deepEqual(vm.sourceOptions,['meme.numeric::main'])
pending[0].resolve(contextResponse({word:'表达44',examples:[],available:true}));await inspection
assert.equal(vm.context,null,'A late expression result cannot populate the numeric tab')
vm.selected=['742'];vm.excludeSelected();await nextTick()
assert.equal(vm.rules.filter(row=>row.word==='742').length,1)
vm.selected=['742'];vm.excludeSelected();await nextTick()
assert.equal(vm.rules.filter(row=>row.word==='742').length,1,'Repeated exclusion does not duplicate a rule')
vm.memeView='expression';await nextTick()
assert.ok(vm.rules.some(row=>row.word==='既有表达排除'));assert.ok(vm.rules.some(row=>row.word==='词语保留'))
const editing=vm.editRule(vm.rules.findIndex(row=>row.word==='742'));await nextTick();await nextTick()
assert.equal(vm.memeView,'numeric');assert.equal(vm.active,'742')
assert.equal(vm.currentCandidate.word,'742');assert.equal(vm.countSource(vm.currentCandidate),'meme.numeric::main')
pending.at(-1).resolve(contextResponse({word:'742',examples:[],available:true}));await editing
vm.memeView='expression';await nextTick()
const longWord='完整长表达'.repeat(31),longInspection=vm.inspect(longWord);await nextTick()
assert.equal(new URL('http://test'+pending.at(-1).url).searchParams.get('word'),longWord,'Long display previews must still query the complete expression')
pending.at(-1).resolve(contextResponse({word:longWord,examples:[],available:true}));await longInspection
vm.processing='excludeMeme';vm.chooseProcessing();vm.saveRule();await nextTick()
assert.ok(vm.draft.value.excludedMemes.includes(longWord),'Full long expression survives editing and rules serialization')
assert.ok(vm.draft.value.excludedMemes.includes('742'));assert.ok(vm.draft.value.excludedMemes.includes('既有表达排除'))
assert.deepEqual(vm.draft.value.excludedWords,['词语保留'])
// Numeric total observations and expression-internal observations remain separate;
// examples are already scoped by the server to independent numeric positions.
vm.memeView='numeric';await nextTick()
const numericInspection=vm.inspect('742');await nextTick()
const numericContext={analysisId:'demo',word:'742',available:true,reason:null,totalMatches:44,matchedMessages:40,independentMatches:12,independentMessages:11,embeddedMatches:32,embeddedMessages:31,exampleScope:'independent-numeric',relatedExpressions:[{word:'742研习社',count:26,embeddedMatches:32,embeddedMessages:31}],examples:[{id:'mixed',name:'群友',time:'',text:'742，欢迎来到742研习社',highlights:[{start:0,end:3}],tokens:[],analysisText:'',truncated:false}],hasMore:true}
pending.at(-1).resolve(contextResponse(numericContext));await numericInspection
assert.equal(vm.independentNumeric,true)
assert.equal(vm.context.totalMatches,44);assert.equal(vm.context.matchedMessages,40)
assert.equal(vm.context.independentMessages+vm.context.embeddedMessages,42,'The two message populations can overlap and must not overwrite total matched messages')
assert.deepEqual(vm.context.examples[0].highlights,[{start:0,end:3}],'Only independent positions are highlighted in a mixed message')
assert.equal(vm.context.relatedExpressions[0].count,26,'Expression support remains distinct from its numeric observations')
const numericMarkup=renderNumericContext(vm,[]),numericText=vnodeText(numericMarkup)
assert.match(numericText,/数字总命中44 处 · 40 条消息/)
assert.match(numericText,/表达内出现32 处 · 31 条消息/)
assert.match(numericText,/独立出现12 处 · 11 条消息/)
assert.match(numericText,/同一条消息可能计入两类/);assert.match(numericText,/展示独立出现的例句/)
assert.match(numericText,/表达 26 条消息 · 数字 32 处 \/ 31 条消息/)
const numericMore=vm.inspect('742',10);await nextTick()
assert.equal(new URL('http://test'+pending.at(-1).url).searchParams.get('limit'),'10')
pending.at(-1).resolve(contextResponse({...numericContext,examples:[],independentMatches:0,independentMessages:0,embeddedMatches:44,embeddedMessages:40,hasMore:false}));await numericMore
assert.match(vm.emptyContextMessage,/均已计入相关表达/);assert.doesNotMatch(vm.emptyContextMessage,/没有找到/)
const rulesBeforeRelated=structuredClone(vm.draft.value)
const lateNumeric=vm.inspect('742');await nextTick();const staleNumericRequest=pending.at(-1)
const relatedInspection=vnodeButtons(numericMarkup)[0].props.onClick();await nextTick();await nextTick()
assert.equal(staleNumericRequest.signal.aborted,true,'Opening a related expression cancels the numeric request')
assert.equal(vm.memeView,'expression');assert.equal(vm.active,'742研习社')
const relatedRequest=pending.at(-1)
assert.equal(new URL('http://test'+relatedRequest.url).searchParams.get('word'),'742研习社')
assert.equal(new URL('http://test'+relatedRequest.url).searchParams.get('domain'),'meme')
assert.equal(relatedRequest.signal.aborted,false,'The view watcher must finish before the related-expression inspection starts')
staleNumericRequest.resolve(contextResponse(numericContext));await lateNumeric
assert.equal(vm.context,null,'Late numeric context cannot populate the related-expression view')
relatedRequest.resolve(contextResponse({word:'742研习社',available:true,reason:null,totalMatches:26,matchedMessages:26,examples:[],hasMore:false}));await relatedInspection
assert.equal(vm.active,'742研习社');assert.equal(vm.context.word,'742研习社');assert.equal(vm.independentNumeric,false)
assert.deepEqual(vm.draft.value,rulesBeforeRelated,'Opening a related expression preserves all expression and word rule drafts')
assert.equal(new URL('http://test'+relatedRequest.url).searchParams.has('variantOnly'),false,'Related-expression navigation always opens the complete group')
const group=fixture.candidates.find(row=>row.word==='742研习社')
const groupContext={word:group.word,available:true,reason:null,totalMatches:26,matchedMessages:26,examples:[],hasMore:false}
const variantExample={id:'first',name:'群友',time:'',text:'742研习社',highlights:[],tokens:[],analysisText:'',truncated:false}
const variantContext={...groupContext,totalMatches:4,matchedMessages:4,exampleScope:'variant',examples:[variantExample],hasMore:true}
const variantInspection=vnodeButtons(renderVariants({evidenceCandidate:group,inspectVariant:vm.inspectVariant},[]))[0].props.onClick();await nextTick()
assert.equal(vm.contextVariantOnly,true)
assert.equal(new URL('http://test'+pending.at(-1).url).searchParams.get('variantOnly'),'true','The representative spelling button must request its four-message body rather than its 26-message group')
pending.at(-1).resolve(contextResponse(variantContext));await variantInspection
assert.equal(vm.context.totalMatches,4);assert.equal(vm.currentCandidate.count,26)
assert.match(vnodeText(renderVariantNote(vm,[])),/仅展示当前写法的例句/)
const variantMore=vnodeButtons(renderMore(vm,[]))[0].props.onClick();await nextTick()
assert.equal(new URL('http://test'+pending.at(-1).url).searchParams.get('variantOnly'),'true')
assert.equal(new URL('http://test'+pending.at(-1).url).searchParams.get('limit'),'5')
assert.equal(new URL('http://test'+pending.at(-1).url).searchParams.get('offset'),'1','More examples skip the messages already shown')
pending.at(-1).resolve(new Response('',{status:500}));await variantMore
assert.deepEqual(vm.context.examples,[variantExample]);assert.equal(vm.contextVariantOnly,true)
const successfulRetry=vnodeButtons(renderRetry(vm,[]))[0].props.onClick();await nextTick()
const newExample={...variantExample,id:'second',text:'又见742研习社'}
pending.at(-1).resolve(contextResponse({...variantContext,examples:[newExample]}));await successfulRetry
assert.deepEqual(vm.context.examples,[variantExample,newExample]);assert.equal(vm.exampleNotice,'新增 1 条例句')
const laterMore=vnodeButtons(renderMore(vm,[]))[0].props.onClick();await nextTick()
pending.at(-1).resolve(new Response('',{status:500}));await laterMore
const variantRetry=vnodeButtons(renderRetry(vm,[]))[0].props.onClick();await nextTick()
assert.equal(new URL('http://test'+pending.at(-1).url).searchParams.get('variantOnly'),'true','Retry preserves the spelling scope when the next page fails')
const staleVariantRequest=pending.at(-1)
const mainInspection=vnodeButtons(renderMainButton({row:group,inspect:vm.inspect,active:vm.active,sameWord:vm.sameWord},[]))[0].props.onClick();await nextTick()
assert.equal(staleVariantRequest.signal.aborted,true)
assert.equal(vm.contextVariantOnly,false)
assert.equal(new URL('http://test'+pending.at(-1).url).searchParams.has('variantOnly'),false,'The main representative button returns to group scope')
staleVariantRequest.resolve(contextResponse(variantContext));await variantRetry
assert.equal(vm.context,null,'A late variant result cannot replace the group view for the same spelling')
pending.at(-1).resolve(contextResponse(groupContext));await mainInspection
assert.equal(vm.context.totalMatches,26);assert.equal(vm.context.exampleScope,undefined)
assert.deepEqual(vm.draft.value,rulesBeforeRelated,'Switching between same-text variant and group contexts never alters rules')
const familyMarkup=renderFamilies({evidenceCandidate:{...group,expressionFamilies:[{id:'subset',template:'今天【槽位】正式开课',scope:'subset',count:6,senders:5,days:3,bursts:3,members:[{text:'今天742研习社正式开课',count:6}]}]},inspectVariant:vm.inspectVariant},[])
assert.match(vnodeText(familyMarkup),/6 条消息/)
assert.match(vnodeText(familyMarkup),/只覆盖部分写法/)
assert.doesNotMatch(vnodeText(familyMarkup),/26 条消息/,'Subset template support must not borrow its full owner count')
vm.query='今天742';await nextTick()
assert.ok(vm.filtered.some(row=>row.word===group.word),'Searching saved spellings finds their unified expression row')
vm.query='';await nextTick()
const variantBeforeSwitch=vm.inspect(group.word,5,true);await nextTick();const switchRequest=pending.at(-1)
vm.memeView='numeric';await nextTick();assert.equal(vm.contextVariantOnly,false);assert.equal(switchRequest.signal.aborted,true)
switchRequest.resolve(contextResponse(variantContext));await variantBeforeSwitch
assert.equal(vm.context,null)
// Word identity folds ASCII case throughout the saved-rule UI; expression
// rules still retain their original exact spelling and separate domain.
fixture.candidates.push({domain:'word',word:'ai',count:9,counts:{'word.cloud::main':9},sources:['word.cloud::main']})
vm.domain='word';await nextTick()
vm.rules=[{kind:'join',word:'AI',value:''},{kind:'join',word:'aI',value:''},{kind:'exclude',word:'Ai',value:''},
          {kind:'excludeMeme',word:'AI',value:''},{kind:'excludeMeme',word:'ai',value:''}]
const inspectCase=vm.inspect('ai');await nextTick()
pending.at(-1).resolve(contextResponse({word:'ai',available:true,totalMatches:9,matchedMessages:9,examples:[],hasMore:false}));await inspectCase
assert.equal(vm.currentCandidate.word,'ai')
assert.equal(vm.processing,'join','The representative ai must find its saved uppercase AI join rule')
assert.equal(vm.editor.word,'AI');assert.equal(vm.activeRules.length,3)
assert.match(vnodeText(renderRuleBadge({rulesForWord:vm.rulesForWord,ruleNames,row:{word:'ai'}},[])),/合为一个词/)
assert.equal(vm.hasRule({action:'join',word:'ai',parts:['a','i']}),true)
assert.equal(vm.suggestionKey({action:'join',word:'AI',parts:['A','I']}),vm.suggestionKey({action:'join',word:'ai',parts:['a','i']}))
assert.equal(vm.sameWord('I','ı'),false,'ASCII identity must not fold Unicode dotless i')
const editingCase=vm.editRule(0);await nextTick();await nextTick()
pending.at(-1).resolve(contextResponse({word:'AI',available:true,totalMatches:9,matchedMessages:9,examples:[],hasMore:false}));await editingCase
assert.equal(vm.processing,'join');assert.equal(vm.editor.word,'AI');assert.equal(vm.currentCandidate.word,'ai')
vm.active='ai';vm.processing='join';vm.chooseProcessing();vm.saveRule();await nextTick()
assert.equal(vm.rules.filter(row=>row.kind==='join'&&vm.sameWord(row.word,'ai','word')).length,1,'Replacing a saved rule removes older casing duplicates')
assert.equal(vm.rulesForWord('AI').filter(row=>row.kind==='exclude').length,1,'Word exclusion remains compatible with a join rule')
assert.equal(vm.rules.filter(row=>row.kind==='excludeMeme').length,2,'Word edits preserve both exact expression exclusions')
vm.selected=['AI','ai','Ai'];vm.excludeSelected();await nextTick()
assert.equal(vm.rulesForWord('ai').filter(row=>row.kind==='exclude').length,1,'Bulk exclusion cannot add case-only duplicates')
vm.processing='keep';vm.saveRule();await nextTick()
assert.equal(vm.rulesForWord('AI').length,0,'Keep removes every word rule for the canonical spelling')
assert.equal(vm.rules.filter(row=>row.kind==='excludeMeme').length,2)
vm.domain='meme';await nextTick()
assert.equal(vm.sameWord('AI','ai'),false)
assert.equal(vm.rulesForWord('AI').length,1);assert.equal(vm.rulesForWord('ai').length,1)
vm.active='AI';vm.syncEditor('AI');assert.equal(vm.processing,'excludeMeme')
vm.processing='keep';vm.saveRule();await nextTick()
assert.equal(vm.rulesForWord('AI').length,0);assert.equal(vm.rulesForWord('ai').length,1,'Expression keep removes only its exact spelling')
const groupedCandidate={domain:'meme',word:'状态第一版',count:6,counts:{'meme.stats::main::allCandidates':6},sources:['meme.stats::main::allCandidates'],supportScope:'validated_bodies',variants:[{text:'状态第一版',count:4},{text:'状态第二版',count:2}]}
fixture.candidates.push(groupedCandidate)
vm.active='';vm.domain='word';await nextTick();vm.domain='meme';await nextTick()
vm.selected=[groupedCandidate.word];vm.excludeSelected();await nextTick()
assert.ok(vm.draft.value.excludedMemes.includes(groupedCandidate.word)&&!vm.draft.value.excludedMemes.includes('状态第二版'),'A grouped candidate writes one rule for its representative')
vm.active=groupedCandidate.word;vm.processing='keep';vm.saveRule();await nextTick()
assert.ok(!vm.draft.value.excludedMemes.includes(groupedCandidate.word))
vm.processing='excludeMeme';vm.chooseProcessing();vm.saveRule();await nextTick()
assert.ok(vm.draft.value.excludedMemes.includes(groupedCandidate.word)&&!vm.draft.value.excludedMemes.includes('状态第二版'))
const groupVariantInspection=vnodeButtons(renderVariants({evidenceCandidate:groupedCandidate,inspectVariant:vm.inspectVariant},[]))[0].props.onClick();await nextTick()
assert.equal(new URL('http://test'+pending.at(-1).url).searchParams.get('variantOnly'),'true')
pending.at(-1).resolve(contextResponse({word:groupedCandidate.word,available:true,totalMatches:4,matchedMessages:4,exampleScope:'variant',examples:[],hasMore:false}));await groupVariantInspection
app.unmount()
delete globalThis.__auditFixture
Object.assign(globalThis,previousGlobals)
console.log('Expression review checks passed: numeric separation, bounded ordering, diversity without deletion, tab cancellation, source/counts, pagination, selection, independent exclusion drafts')
