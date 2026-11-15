import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import ts from 'typescript'
const source=readFileSync(new URL('../src/api/aiCopyQuality.ts',import.meta.url),'utf8')
const {outputText}=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}})
const {copyRepetition}=await import('data:text/javascript;base64,'+Buffer.from(outputText).toString('base64'))
assert.deepEqual(copyRepetition([{id:'a',text:''},{id:'b',text:'这几位，谁也没少说。'},{id:'c',text:'图不多，出场倒挺勤。'}]),{})
const duplicate=copyRepetition([{id:'a',text:'晚上这会儿，群里比较难安静。'},{id:'b',text:'晚上这会儿群里比较难安静！'}])
assert.deepEqual(Object.keys(duplicate).sort(),['a','b'])
const close=copyRepetition([{id:'a',text:'这几位的回复次数，差得倒是不多。'},{id:'b',text:'这几位的回复次数，看起来差得不多。'}])
assert.deepEqual(Object.keys(close).sort(),['a','b'])
assert.deepEqual(copyRepetition([{id:'a',text:'你有216天在群里发过消息。'},{id:'b',text:'共有216张图在聊天中出现。'}]),{})
console.log('AI copy checks passed: duplicates and near copies flagged; blanks and distinct facts preserved')
