import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import ts from 'typescript'
const read = path => readFileSync(new URL(path, import.meta.url), 'utf8')
const compile = source => 'data:text/javascript;base64,' + Buffer.from(ts.transpileModule(source, {
  compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext},
}).outputText).toString('base64')
const diagnostics = compile(read('../src/lib/diagnostics.ts').replace("from 'vue'",'from '+JSON.stringify(import.meta.resolve('vue'))))
const source = read('../src/api/progress.ts').replace("import { API_BASE } from './http'","const API_BASE='/api'")
  .replace("from '../lib/diagnostics'",'from '+JSON.stringify(diagnostics))
const {streamProgress}=await import(compile(source))
let interval,cleared=false,streamClosed=false
const listeners = new Map()
globalThis.window={setInterval(fn){interval=fn;return 1},clearInterval(){cleared=true}}
globalThis.EventSource=class{addEventListener(name,onEvent){listeners.set(name,onEvent)}close(){streamClosed=true}}
let state={stage:'measure',activeSteps:['消息分词'],revision:3,done:false}
globalThis.fetch=async()=>({ok:true,json:async()=>state})
const events=[]
const stop=streamProgress('persisted-analysis',e=>events.push(e),e=>{throw e})
await new Promise(resolve=>setTimeout(resolve,0))
assert.equal(events[0].done,false)
listeners.get('progress')({data:JSON.stringify({stage:'load',message:'正在读取数据',revision:2})})
assert.equal(events.length,1)
assert.equal(events[0].activeSteps[0],'消息分词')
// A saved terminal status still opens the next step if SSE stops sending updates.
state={stage:'done',progress:1,revision:4,done:true}
interval()
await new Promise(resolve=>setTimeout(resolve,0))
assert.equal(events.at(-1).done,true)
assert.ok(cleared&&streamClosed)
const count=events.length
interval();stop()
await new Promise(resolve=>setTimeout(resolve,0))
assert.equal(events.length,count)
state={stage:'measure',revision:1,done:false}
const stopped = streamProgress('failed-analysis', event => events.push(event), e => { throw e })
await new Promise(resolve => setTimeout(resolve, 0))
const id = 'ab'.repeat(16)
listeners.get('error')({data:JSON.stringify({error:'分析进程提前退出',revision:2,
  diagnostic:{id,code:'analysis.worker.exit_unconfirmed',stage:'measure',evidence:{raw:'秘密消息'}}})})
assert.equal(events.at(-1).diagnostic.id,id)
assert.deepEqual(events.at(-1).diagnostic.evidence,{})
const {readDiagnostic} = await import(diagnostics)
const pageDiag = readDiagnostic({
  id: 'cd'.repeat(16), code: 'acquire.page.time_out_of_range', stage: 'page',
  evidence: {
    field: 'msgTime', valueType: 'str', valueShape: 'zero', direction: 'after', queryMode: 'after_boundary',
    timeDeltaSeconds: 120, timeDigits: 13, invalidCount: 2, validCount: 998, msgType: 5, sendStatus: 3, raw: '秘密内容',
  },
})
assert.deepEqual(pageDiag?.evidence, {
  field: 'msgTime', valueType: 'str', valueShape: 'zero', direction: 'after', queryMode: 'after_boundary',
  timeDeltaSeconds: 120, timeDigits: 13, invalidCount: 2, validCount: 998, msgType: 5, sendStatus: 3,
})
const memDiag = readDiagnostic({id: 'ef'.repeat(16), code: 'analysis.worker.memory_allocation', stage: 'measure',
  evidence: {maxWorkers: 1, initialMaxWorkers: 4, fallbackAttempted: 'serial', memoryLimitHit: 'job',
    peakProcessCommitBytes: 2147483648, totalProcesses: 3, peakJobCommitBytes: 3221225472,
    jobMemoryLimitBytes: 3221225472, path: 'C:/private', memoryLimitHit2: 'job'}})
assert.deepEqual(memDiag?.evidence, {maxWorkers: 1, initialMaxWorkers: 4, fallbackAttempted: 'serial',
  memoryLimitHit: 'job', peakProcessCommitBytes: 2147483648, totalProcesses: 3,
  peakJobCommitBytes: 3221225472, jobMemoryLimitBytes: 3221225472})
const wxDiag = readDiagnostic({
  id: '12'.repeat(16), code: 'acquire.source.unavailable', stage: 'connect', providerId: 'wechat',
  evidence: {
    subReason: 'process_open_failed', failureStage: 'process_open', elevationState: 'denied',
    processCount: 3, openedCount: 0, needleCount: 0, blobCount: 0, candidateCount: 0,
    saltCount: 4, osError: 5, debugPrivilegeError: 1300, retryCount: 1, sourceColumn: 12,
    rawPath: 'C:/Users/secret/xwechat_files/wxid_secret_0001',
    unknownReason: 'secret_leak',
  },
})
assert.deepEqual(wxDiag?.evidence, {
  subReason: 'process_open_failed', failureStage: 'process_open', elevationState: 'denied',
  processCount: 3, openedCount: 0, needleCount: 0, blobCount: 0, candidateCount: 0,
  saltCount: 4, osError: 5, debugPrivilegeError: 1300, retryCount: 1, sourceColumn: 12,
})
stopped()
console.log('Progress checks passed: stale SSE does not overwrite status and polling finds a saved result')
