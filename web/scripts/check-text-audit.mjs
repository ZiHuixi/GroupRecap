import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import ts from 'typescript'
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
console.log('Text audit checks passed: four rule kinds, exact split validation, conflicts, stable change detection, Unicode highlights')
