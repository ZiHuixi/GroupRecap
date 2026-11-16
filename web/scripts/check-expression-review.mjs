import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createRequire} from 'node:module'
import {pathToFileURL} from 'node:url'
import ts from 'typescript'
import {parse,compileScript} from 'vue/compiler-sfc'
import {createRenderer,nextTick} from 'vue'

const moduleURL=source=>'data:text/javascript;base64,'+Buffer.from(source).toString('base64')
const transpile=source=>ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}}).outputText
const helperURL=moduleURL(transpile(readFileSync(new URL('../src/lib/expression-review.ts',import.meta.url),'utf8')))
const {expressionView,recapScore,orderExpressions}=await import(helperURL)
for(const word of ['325',' 666 ','１２３','١٢٣'])assert.equal(expressionView(word),'numeric')
for(const word of ['死亡搁浅2','325大学习','12.5','-12','12 34','第2',''])assert.equal(expressionView(word),'expression')
const evidence=(senders,days,episodes)=>[{source:'meme.hot::main',kind:'senders',value:senders},{source:'meme.hot::main',kind:'days',value:days},{source:'meme.hot::main',kind:'reuse_episodes',value:episodes}]
const burst={word:'今晚我们起飞',count:30,evidence:evidence(18,1,1)}
const mundane={word:'通用',count:1000,evidence:[...evidence(80,100,100),{source:'meme.hot::main',kind:'review_stopword',value:1}]}
assert.ok(recapScore(burst,30)>recapScore(mundane,1000),'A supported one-day burst can outrank a very frequent stopword; dates are never a gate')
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
 {domain:'meme',word:'325',count:20,counts:{'meme.numeric::main':20},sources:['meme.numeric::main']},
 {domain:'meme',word:'666',count:30,counts:{'meme.numeric::main':30},sources:['meme.numeric::main']},
]}
const pending=[]
const previousGlobals={innerWidth:globalThis.innerWidth,fetch:globalThis.fetch,document:globalThis.document}
globalThis.innerWidth=1440
globalThis.document={getElementById:()=>null}
globalThis.fetch=(url,{signal})=>new Promise(resolve=>pending.push({url,signal,resolve}))
globalThis.__auditFixture=fixture
const httpURL=moduleURL(`export const API_BASE='/api';export async function requestJSON(){return globalThis.__auditFixture};export async function readError(){return 'error'}`)
const routerURL=moduleURL(`export function useRouter(){return {replace:async()=>{},push:async()=>{}}}`)
const streamURL=moduleURL(transpile(readFileSync(new URL('../src/lib/context-stream.ts',import.meta.url),'utf8')))
const rulesURL=moduleURL(transpile(readFileSync(new URL('../src/lib/text-audit.ts',import.meta.url),'utf8')))
let source=readFileSync(new URL('../src/views/TextAudit.vue',import.meta.url),'utf8').replace('</script>',`defineExpose({domain,memeView,memeOrder,source,page,selected,filtered,visible,sourceOptions,currentCandidate,active,context,contextBusy,rules,inspect,excludeSelected,editRule,countSource,countFor,query,processing,chooseProcessing,saveRule,draft})\n</script>`)
const {descriptor}=parse(source)
const require=createRequire(import.meta.url),vueURL=pathToFileURL(require.resolve('vue/dist/vue.runtime.esm-bundler.js')).href
let compiled=transpile(compileScript(descriptor,{id:'audit-test'}).content)
for(const [from,to] of [['vue',vueURL],['vue-router',routerURL],['../api/http',httpURL],['../lib/context-stream',streamURL],['../lib/text-audit',rulesURL],['../lib/expression-review',helperURL]])compiled=compiled.replaceAll(`from '${from}'`,`from '${to}'`).replaceAll(`from "${from}"`,`from '${to}'`)
const component=(await import(moduleURL(compiled+'\n//# sourceURL=text-audit-check.js'))).default
component.render=()=>null
const renderer=createRenderer({createComment:()=>({}),insert(){},remove(){},parentNode:()=>null,nextSibling:()=>null})
const app=renderer.createApp(component,{id:'demo'}),vm=app.mount({})
await nextTick();await nextTick()
vm.domain='meme';await nextTick()
assert.equal(vm.filtered.length,47);assert.equal(vm.filtered.some(row=>row.word==='325'),false)
assert.equal(vm.sourceOptions.includes('meme.numeric::main'),false)
vm.memeOrder='count';vm.page=1;vm.selected=['表达44'];vm.source='meme.hot::main';await nextTick()
vm.page=1;await nextTick();assert.equal(vm.visible.length,7)
const inspection=vm.inspect('表达44');await nextTick();assert.equal(vm.contextBusy,true)
vm.memeView='numeric';await nextTick()
assert.equal(pending[0].signal.aborted,true,'Changing numeric/expression views aborts the in-flight context')
assert.equal(vm.contextBusy,false);assert.equal(vm.active,'');assert.equal(vm.context,null)
assert.equal(vm.page,0);assert.deepEqual(vm.selected,[]);assert.equal(vm.source,'all')
assert.deepEqual(vm.filtered.map(row=>row.word),['666','325'])
assert.deepEqual(vm.sourceOptions,['meme.numeric::main'])
pending[0].resolve(new Response(JSON.stringify({word:'表达44',examples:[],available:true})));await inspection
assert.equal(vm.context,null,'A late expression result cannot populate the numeric tab')
vm.selected=['325'];vm.excludeSelected();await nextTick()
assert.equal(vm.rules.filter(row=>row.word==='325').length,1)
vm.selected=['325'];vm.excludeSelected();await nextTick()
assert.equal(vm.rules.filter(row=>row.word==='325').length,1,'Repeated exclusion does not duplicate a rule')
vm.memeView='expression';await nextTick()
assert.ok(vm.rules.some(row=>row.word==='既有表达排除'));assert.ok(vm.rules.some(row=>row.word==='词语保留'))
const editing=vm.editRule(vm.rules.findIndex(row=>row.word==='325'));await nextTick();await nextTick()
assert.equal(vm.memeView,'numeric');assert.equal(vm.active,'325')
assert.equal(vm.currentCandidate.word,'325');assert.equal(vm.countSource(vm.currentCandidate),'meme.numeric::main')
pending.at(-1).resolve(new Response(JSON.stringify({word:'325',examples:[],available:true})));await editing
vm.memeView='expression';await nextTick()
const longWord='完整长表达'.repeat(31),longInspection=vm.inspect(longWord);await nextTick()
assert.equal(new URL('http://test'+pending.at(-1).url).searchParams.get('word'),longWord,'Long display previews must still query the complete expression')
pending.at(-1).resolve(new Response(JSON.stringify({word:longWord,examples:[],available:true})));await longInspection
vm.processing='excludeMeme';vm.chooseProcessing();vm.saveRule();await nextTick()
assert.ok(vm.draft.value.excludedMemes.includes(longWord),'Full long expression survives editing and rules serialization')
assert.ok(vm.draft.value.excludedMemes.includes('325'));assert.ok(vm.draft.value.excludedMemes.includes('既有表达排除'))
assert.deepEqual(vm.draft.value.excludedWords,['词语保留'])
app.unmount()
delete globalThis.__auditFixture
Object.assign(globalThis,previousGlobals)
console.log('Expression review checks passed: numeric separation, bounded ordering, diversity without deletion, tab cancellation, source/counts, pagination, selection, independent exclusion drafts')
