import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import ts from 'typescript'
const source=readFileSync(new URL('../src/api/ai.ts',import.meta.url),'utf8').split('export function moneyRange(')[1]
const {outputText}=ts.transpileModule('export function moneyRange('+source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}})
const {moneyRange}=await import('data:text/javascript;base64,'+Buffer.from(outputText).toString('base64'))
assert.equal(moneyRange({low:.201,high:.499}),'USD 0.20–0.50')
assert.equal(moneyRange({low:.004423858,high:.00531872}),'USD 0.0044–0.0054')
assert.equal(moneyRange({low:0,high:0}),'USD 0.00')
assert.equal(moneyRange({low:null,high:null}),'待校准')
assert.equal(moneyRange({low:1.101,high:2.221},'CNY'),'CNY 1.10–2.23')
console.log('AI budget checks passed: outward rounding, small prices, zeros and unknowns')
