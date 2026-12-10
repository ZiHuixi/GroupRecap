import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'
import ts from 'typescript'
function compile(path){return ts.transpileModule(readFileSync(new URL(path,import.meta.url),'utf8'),{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}}).outputText}
const url=code=>'data:text/javascript;base64,'+Buffer.from(code).toString('base64')
const diagnostics=url(compile('../src/lib/diagnostics.ts').replace("from 'vue'",'from '+JSON.stringify(import.meta.resolve('vue'))))
const http=url(compile('../src/api/http.ts').replace("from '../lib/diagnostics'",'from '+JSON.stringify(diagnostics)))
const api=await import(url(compile('../src/api/templates.ts').replace("from './http'",'from '+JSON.stringify(http))))
const payload={prim:'rank',rows:[{key:'a',value:123,display:'123 条',rank:4}]}
const scene={theme:'standard',scope:'person',member:'a',mode:'default',viewport:'deck',plan:null,issues:[],capabilities:{},scenes:[{
 id:'story',index:0,no:'01',tier:'full',motion:{name:'cut',css:'none',params:{}},sectionIndex:0,group:'',groupBoundary:'cut',background:null,
 modules:[{module:'rank',name:'真实数据',source:'msg.count::main',prim:'rank',tier:'full',payload,inputs:{other:payload},slot:'body',slotIndex:0,
 options:{title:'</script><script>unsafe()</script>'},ops:{},outline:{slot:'rows',count:1,rows:[{key:'a',label:'A'}]}}]}]}
const documents=[]
const originalFetch=globalThis.fetch
globalThis.fetch=async(path,options)=>{
 if(path.endsWith('/html')){documents.push(JSON.parse(options.body));return new Response('<html><body><script>window.__REPORT_DATA__ = {};</script><script>\nwindow.__REPORT_LAYOUT__ = {};\n</script></body></html>')}
 return Response.json(scene)
}
try{
 const layout=await api.fetchLayout('report',null,'standard')
 assert.equal(layout.scope,'person');assert.equal(layout.member,'a')
 assert.deepEqual(layout.scenes[0].modules[0].payload,payload)
 assert.deepEqual(layout.scenes[0].modules[0].inputs,{other:payload})
 assert.equal(layout.scenes[0].modules[0].slotIndex,0)
 const context={scope:'person',member:'a'}
 for(let i=0;i<2;i++){
  const html=await api.previewHtml('report',null,'standard',undefined,context,layout)
  assert.equal((html.match(/<script>/g)||[]).length,2)
  const window={};for(const match of html.matchAll(/<script>([\s\S]*?)<\/script>/g))vm.runInNewContext(match[1],{window})
  assert.deepEqual(JSON.parse(JSON.stringify(window.__REPORT_LAYOUT__)),layout)
  assert.deepEqual(JSON.parse(JSON.stringify(window.__REPORT_DATA__.personalLayout)),layout)
 }
 assert.equal(documents.length,1,'Repeated previews of the same plan must reuse the document')
 const plan={theme:'standard',mode:'custom',items:[]}
 await api.previewHtml('report',plan,'standard',undefined,context,layout)
 assert.equal(documents.length,2,'A different plan needs its own media selection')
 assert.deepEqual(documents[1].plan,plan)
 api.clearPreviewDocuments()
 await api.previewHtml('report',plan,'standard',undefined,context,layout)
 assert.equal(documents.length,3,'Updating media must fetch a fresh document for the same plan')
 console.log('Preview checks passed: safe inline data, plan-based media and document invalidation')
}finally{globalThis.fetch=originalFetch}

const {previewDocument}=await import(url(compile('../src/lib/preview-frame.ts')))
for(const interactive of [false,true]){
 const html=previewDocument('<html><head><script>boot()</script></head><body></body></html>','ready-token',interactive)
 const document={documentElement:{dataset:{}},addEventListener:(name,fn)=>fn()}
 const messages=[]
 for(const match of html.matchAll(/<script>([\s\S]*?)<\/script>/g))vm.runInNewContext(match[1],{
  document,parent:{postMessage:message=>messages.push(message)},
  boot:()=>assert.equal(document.documentElement.dataset.editorMotion,interactive?'interactive':'static')
 })
 assert.equal(document.documentElement.dataset.editorPreview,'ready-token')
 assert.equal(messages[0].token,'ready-token')
}
console.log('Preview motion checks passed: mode is available before theme boot, readiness preserved')
