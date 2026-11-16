import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import ts from 'typescript'
import './check-expression-review.mjs'
const code=ts.transpileModule(readFileSync(new URL('../src/lib/text-audit.ts',import.meta.url),'utf8'),{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}}).outputText
const {parseRule,ruleRows,rulesFromRows,rulesKey,highlighted}=await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'))

const rules={joinedWords:['原神启动'],splitWords:{超级研究:['超级','研究']},mergedWords:{b站:'哔哩哔哩'},excludedWords:['无效词'],excludedMemes:['同名候选']}
assert.deepEqual(rulesFromRows(ruleRows(rules)),rules,'All four rule types must survive edit/save without losing semantics')
assert.deepEqual(parseRule({kind:'split',word:'原神启动',value:'原神 / 启动'}),{kind:'split',word:'原神启动',value:'原神 / 启动'})
for(const separator of [' ', ',', '，', '、', '|'])assert.deepEqual(rulesFromRows([{kind:'split',word:'原神启动',value:'原神'+separator+'启动'}]).splitWords['原神启动'],['原神','启动'])
assert.throws(()=>parseRule({kind:'split',word:'原神启动',value:'原神 开始'}),/拼接/,'Splitting cannot silently rewrite original characters')
assert.throws(()=>parseRule({kind:'split',word:'原神启动',value:'原神启动'}),/至少两个/)
assert.throws(()=>parseRule({kind:'merge',word:'b站',value:'b站'}),/不同/)
assert.throws(()=>rulesFromRows([{kind:'join',word:'原神启动',value:''},{kind:'split',word:'原神启动',value:'原神 启动'}]),/同时/)
assert.throws(()=>rulesFromRows([{kind:'merge',word:'b站',value:'哔哩哔哩'},{kind:'merge',word:'b站',value:'B站'}]),/重复/)
assert.throws(()=>rulesFromRows([{kind:'merge',word:'b站',value:'B站'},{kind:'merge',word:'B站',value:'哔哩哔哩'}]),/链式/)
assert.throws(()=>rulesFromRows([{kind:'merge',word:'b站',value:'B站'},{kind:'merge',word:'B站',value:'b站'}]),/循环/)
assert.throws(()=>rulesFromRows([{kind:'join',word:'原神启动',value:''},{kind:'merge',word:'原神启动',value:'启动'}]),/同时/)
assert.throws(()=>rulesFromRows([{kind:'split',word:'原神启动',value:'原神 启动'},{kind:'merge',word:'原神启动',value:'启动'}]),/同时/)
assert.equal(rulesKey({...rules,joinedWords:['原神启动','新词'],mergedWords:{b站:'哔哩哔哩',B站:'哔哩哔哩'}}),rulesKey({...rules,joinedWords:['新词','原神启动'],mergedWords:{B站:'哔哩哔哩',b站:'哔哩哔哩'}}),'Unchanged rules must not require recalculation because of object/list ordering')
assert.deepEqual(highlighted('😀原神启动！',[[1,5]]),[{text:'😀',match:false},{text:'原神启动',match:true},{text:'！',match:false}],'Python Unicode ranges must not be treated as UTF-16 offsets')
assert.deepEqual(highlighted('<script>x</script>',[[0,8]]),[{text:'<script>',match:true},{text:'x</script>',match:false}],'Highlight output stays text; the component renders without v-html')
const independent=rulesFromRows([{kind:'join',word:'笑死',value:''},{kind:'exclude',word:'笑死',value:''},{kind:'excludeMeme',word:'笑死',value:''}]);assert.deepEqual(independent.joinedWords,['笑死']);assert.deepEqual(independent.excludedWords,['笑死']);assert.deepEqual(independent.excludedMemes,['笑死']);assert.equal(ruleRows(independent).length,3)
assert.equal(parseRule({kind:'excludeMeme',word:'长'.repeat(1000),value:''}).word.length,1000)
assert.throws(()=>parseRule({kind:'excludeMeme',word:'长'.repeat(1001),value:''}),/1000/)
assert.throws(()=>parseRule({kind:'exclude',word:'长'.repeat(121),value:''}),/120/)
console.log('Text audit checks passed: four rule kinds, exact split validation, conflicts, stable change detection, Unicode highlights')

const streamCode=ts.transpileModule(readFileSync(new URL('../src/lib/context-stream.ts',import.meta.url),'utf8'),{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}}).outputText
const {readContextStream,contextProgressLabel}=await import('data:text/javascript;base64,'+Buffer.from(streamCode).toString('base64'))
function chunkedResponse(events){
 const bytes=new TextEncoder().encode(events)
 return new Response(new ReadableStream({start(controller){for(const byte of bytes)controller.enqueue(new Uint8Array([byte]));controller.close()}}))
}
const progress=[]
const streamed=await readContextStream(chunkedResponse('{"type":"progress","stage":"parse"}\n{"type":"progress","stage":"scan","scanned":512,"total":1024}\n{"type":"result","result":{"text":"😀猫猫"}}\n'),event=>progress.push(event))
assert.deepEqual(streamed,{text:'😀猫猫'},'NDJSON must preserve multibyte text across arbitrary transport chunks')
assert.deepEqual(progress.map(event=>event.stage),['parse','scan'])
assert.match(contextProgressLabel(progress[1]),/512.*1,024/)
assert.match(contextProgressLabel({stage:'scan',scanned:10,total:10,cached:true}),/复用/)
await assert.rejects(()=>readContextStream(chunkedResponse('{"type":"progress","stage":"parse"}\n'),()=>{}),/中断/,'A disconnected stream must not appear to complete')
await assert.rejects(()=>readContextStream(chunkedResponse('{"type":"error","message":"缺少本地配置"}\n'),()=>{}),/缺少本地配置/)
const abort=new AbortController(),cancelledProgress=[]
await assert.rejects(()=>readContextStream(chunkedResponse('{"type":"progress","stage":"parse"}\n{"type":"progress","stage":"scan"}\n{"type":"result","result":{}}\n'),event=>{cancelledProgress.push(event);abort.abort()},abort.signal),error=>error.name==='AbortError')
assert.equal(cancelledProgress.length,1,'Cancellation must suppress subsequent progress and results')
console.log('Context stream checks passed: split UTF-8, actual scan counts, explicit failure, truncation, cancellation')
