import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import ts from 'typescript'
const source=readFileSync(new URL('../src/api/progress.ts',import.meta.url),'utf8').replace("import { API_BASE } from './http'","const API_BASE='/api'")
const {outputText}=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}})
const {streamProgress}=await import('data:text/javascript;base64,'+Buffer.from(outputText).toString('base64'))
let interval,cleared=false,streamClosed=false
globalThis.window={setInterval(fn){interval=fn;return 1},clearInterval(){cleared=true}}
globalThis.EventSource=class{addEventListener(){}close(){streamClosed=true}}
let state={stage:'measure',progress:.5,done:false}
globalThis.fetch=async()=>({ok:true,json:async()=>state})
const events=[]
const stop=streamProgress('persisted-analysis',e=>events.push(e),e=>{throw e})
await new Promise(resolve=>setTimeout(resolve,0))
assert.equal(events[0].done,false)
// EventSource remains silent: a saved terminal status must still open the way
// to the editor and release the stream and timer exactly once.
state={stage:'done',progress:1,done:true}
interval()
await new Promise(resolve=>setTimeout(resolve,0))
assert.equal(events.at(-1).done,true)
assert.ok(cleared&&streamClosed)
const count=events.length
interval();stop()
await new Promise(resolve=>setTimeout(resolve,0))
assert.equal(events.length,count)
console.log('Progress checks passed: silent SSE falls back to saved status and cleans up')
