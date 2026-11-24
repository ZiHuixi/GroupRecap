import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import ts from 'typescript'
const source = readFileSync(new URL('../src/lib/plan.ts', import.meta.url), 'utf8')
const { outputText } = ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext } })
const plan = await import('data:text/javascript;base64,' + Buffer.from(outputText).toString('base64'))
const scene = { id: 'chapter/part/page', tier: 'half', group: 'part', groupBoundary: 'cut', motion: {name:'rise'},
  background: { module:'split', options:{color:'red'} }, modules: [
    {module:'', source:'', payload:null},
    {module:'rank', source:'msg.count::main', options:{title:'标题'}, ops:{drop:['a']}}
  ] }
const materialized = plan.materialize([scene])
assert.equal(materialized[0].id, 'chapter/part')
assert.equal(materialized[0].items[0].id, 'page')
assert.equal(materialized[0].items[0].modules[0].module, '')
assert.deepEqual(materialized[0].items[0].modules[1].data, {drop:['a']})
assert.equal(materialized[0].items[0].modules[1].source, 'msg.count::main')
assert.deepEqual(materialized[0].items[0].options, {color:'red'})
const normalized = plan.normalizePlan({theme:'standard',mode:'custom',items:materialized})
assert.equal(normalized.items[0].items[0].modules.length, 2)
assert.equal(normalized.items[0].items[0].modules[1].module, 'rank')
assert.deepEqual(plan.toCustom({theme:'standard',mode:'custom',items:[]}, [scene]).items, [])
const root = plan.materialize([{...scene,id:'page',group:''}])
assert.equal(root[0].id, '')
assert.equal(root[0].items[0].id, 'page')
assert.equal(plan.materialize([scene,{...scene,id:'second/page'}]).length,2)
console.log('Plan checks passed: stable identities, slot positions, options and empty pages')

const dual = plan.normalizePlan({theme:'standard',personal:{theme:'standard',mode:'custom',items:[{id:'story',module:'personal.opening'}]}})
assert.equal(dual.personal.items[0].module,'personal.opening')
assert.deepEqual(plan.setOverride(dual,'group/page',{options:{title:'Changed'}}).personal,dual.personal)

assert.deepEqual(plan.normalizePlan({mode:'custom',items:[{group:'chapter'}, {group:'chapter',items:[]}]}).items,
  [{group:'chapter'}, {group:'chapter',items:[]}])

const scopedEdits = plan.setOverride(dual, 'group/page', {options:{subtitle:''}})
assert.deepEqual(plan.normalizePlan(scopedEdits).overrides['group/page'].options, {subtitle:''})
assert.deepEqual(plan.setOverride(scopedEdits, 'group/page', {options:{subtitle:undefined}}).overrides, {})
