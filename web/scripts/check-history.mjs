import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import ts from 'typescript'
const source = readFileSync(new URL('../src/lib/history.ts', import.meta.url),'utf8')
const {outputText} = ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}})
const {DocumentHistory} = await import('data:text/javascript;base64,'+Buffer.from(outputText).toString('base64'))
const history = new DocumentHistory(4)
history.reset({group:0,personal:0})
history.record({group:1,personal:0},'title',1000)
history.record({group:2,personal:0},'title',1100)
assert.deepEqual(history.undo(),{group:0,personal:0})
assert.deepEqual(history.redo(),{group:2,personal:0})
history.record({group:2,personal:1},'',1200)
assert.deepEqual(history.undo(),{group:2,personal:0})
history.record({group:3,personal:0},'',1300)
assert.equal(history.canRedo,false)
for(let i=4;i<10;i++)history.record({group:i,personal:0})
let count=0;while(history.canUndo){history.undo();count++}
assert.equal(count,3)
console.log('History checks passed: grouped typing, branch preservation, redo invalidation and bounds')
