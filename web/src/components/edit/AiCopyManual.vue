<script setup lang="ts">
import {computed,nextTick,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import {createManualPackage,fetchManualPackage,latestManualPackage,downloadManualPackage,importManualCopies,
  type CopyContext,type ManualSelection,type ManualPackage,type BatchDraft} from '../../api/ai'
import {settings} from '../../store'

const props=defineProps<{context:CopyContext;selection:ManualSelection;disabled?:boolean;autoOpen?:boolean}>()
const emit=defineEmits<{(event:'imported',rows:BatchDraft[]):void}>()
const root=ref<HTMLElement|null>(null)
const open=ref(false),working=ref(false),pkg=ref<ManualPackage|null>(null),packageId=ref(''),result=ref('')
const message=ref(''),error=ref(''),issues=ref<string[]>([]),changed=ref(false),promptArea=ref<HTMLTextAreaElement|null>(null)
const batchInput=ref(1)
const mode=computed(()=>'members' in props.selection?'batch':'single')
let loaded=false,alive=true
function checkScope(value:ManualPackage){
  if(mode.value==='single'&&(value.mode!=='single'||value.scope!==props.context.scope||value.member!==(props.context.member||'')))throw new Error('这个包包含其他范围的结果，请在批量生成入口导入，或回到导出它的成员／群聊页面。')
  return value
}
function usePackage(value:ManualPackage){pkg.value=checkScope(value);packageId.value=value.id;batchInput.value=value.batchIndex+1;changed.value=false}
async function action(fn:()=>Promise<void>){if(working.value||props.disabled)return;working.value=true;error.value='';try{await fn()}catch(e){if(alive)error.value=e instanceof Error?e.message:String(e)}finally{working.value=false}}
async function toggle(){if(props.disabled||working.value)return;open.value=!open.value;if(!open.value||loaded)return;loaded=true
  await action(async()=>{const value=(await latestManualPackage(props.context,mode.value)).package;if(alive&&value)usePackage(value)})
}
async function prepare(){await action(async()=>{const value=await createManualPackage(props.context,settings,props.selection);if(alive){usePackage(value);message.value='提示词已准备好，不会调用模型。可以逐批复制，或导出全部提示词和图片附件。'}})}
async function ensure(){if(!pkg.value){const value=await createManualPackage(props.context,settings,props.selection);if(alive)usePackage(value)}return pkg.value}
async function copy(){await action(async()=>{const value=await ensure();if(!value||!alive)return
  try{if(!navigator.clipboard)throw new Error();await navigator.clipboard.writeText(value.prompt);message.value='已复制第 '+(value.batchIndex+1)+' 批提示词。网页 AI 可直接粘贴；图片需另行上传。'}
  catch{promptArea.value?.focus();promptArea.value?.select();message.value='浏览器未允许自动复制，已选中提示词，请按 Ctrl+C。'}
})}
async function download(){await action(async()=>{const value=await ensure();if(value){await downloadManualPackage(value.id);message.value='已导出 ZIP：含分批提示词、任务清单、使用说明及可用图片附件。'}})}
async function loadBatch(index:number){await action(async()=>{if(!pkg.value)return;const value=await fetchManualPackage(pkg.value.id,index);if(alive)usePackage(value)})}
async function restorePackage(){await action(async()=>{const value=await fetchManualPackage(packageId.value.trim());if(alive)usePackage(value)})}
async function importTexts(contents:string[]){await action(async()=>{if(!pkg.value)throw new Error('请先准备或恢复这份结果对应的提示词包。')
  const value=await importManualCopies(props.context,pkg.value.id,contents)
  if(!alive)return
  emit('imported',value.copies);issues.value=value.notices.map(n=>n.message)
  message.value='已导入 '+value.imported+' 处草稿'+(value.skipped?'，跳过 '+value.skipped+' 条问题结果':'')+'；本次未返回 '+value.missing+' 处。请在文案列表检查、修改，再点击采用。'
})}
async function readFiles(event:Event){const input=event.target as HTMLInputElement,files=Array.from(input.files||[]);input.value='';if(!files.length)return
  if(files.length>1000||files.reduce((n,f)=>n+f.size,0)>40_000_000){error.value='最多选择 1000 个文件、合计 40 MB，请分批导入。';return}
  try{await importTexts(await Promise.all(files.map(f=>f.text())))}catch(e){error.value=e instanceof Error?e.message:String(e)}
}
async function reveal(){if(!open.value)await toggle();await nextTick();root.value?.scrollIntoView({block:'start'})}
onMounted(()=>{if(props.autoOpen&&!props.disabled)reveal()})
watch(()=>[props.autoOpen,props.disabled],([auto,disabled])=>{if(auto&&!disabled&&!open.value)reveal()})
watch(()=>{const {completed,...rest}=props.selection as ManualSelection&{completed?:unknown};return JSON.stringify(rest)},()=>{if(pkg.value)changed.value=true})
onBeforeUnmount(()=>{alive=false})
</script>

<template>
  <section ref="root" class="manual-copy" aria-label="手动生成文案">
    <div class="manual-head"><div><strong>不用 API 也能生成</strong><p>复制提示词给网页 AI 或 Agent，再把结果导入这里。</p></div><button class="btn btn-sm" :disabled="disabled||working" :aria-expanded="open" @click="toggle">{{open?'收起手动生成':'复制提示词／导入结果'}}</button></div>
    <div v-if="open" class="manual-content">
      <p>使用上方选择的{{mode==='batch'?'成员、页面及内容模式':'槽位和内容模式'}}。不需要启用 AI、填写密钥或配置价格。结果先进入草稿，采用后才写入版面。</p>
      <div class="manual-actions"><button class="btn btn-sm" :disabled="disabled||working" @click="prepare">{{pkg?'按当前选择重新准备':'准备提示词'}}</button><button class="btn btn-sm" :disabled="disabled||working" @click="copy">复制本批提示词</button><button class="btn btn-sm" :disabled="disabled||working" @click="download">导出全部提示词 ZIP</button></div>
      <p v-if="changed" class="manual-warning">选择已变化，当前提示词包仍可用于导入原结果；要导出新的选择，请重新准备。</p>
      <div v-if="pkg" class="manual-package">
        <p>{{pkg.slots}} 处文案 · {{pkg.batchCount}} 批 · {{pkg.imageCount}} 张图片附件。复制文本不含图片；需要看图时，请导出 ZIP 并上传本批引用的图片。</p>
        <div class="manual-actions"><button class="btn btn-sm" :disabled="disabled||working||pkg.batchIndex===0" @click="loadBatch(pkg.batchIndex-1)">上一批提示词</button><label>第 <input v-model="batchInput" type="number" min="1" :max="pkg.batchCount" aria-label="手动提示词批次"> / {{pkg.batchCount}} 批</label><button class="btn btn-sm" :disabled="disabled||working" @click="loadBatch(Number(batchInput)-1)">查看该批</button><button class="btn btn-sm" :disabled="disabled||working||pkg.batchIndex+1>=pkg.batchCount" @click="loadBatch(pkg.batchIndex+1)">下一批提示词</button></div>
        <textarea ref="promptArea" class="input manual-prompt" :value="pkg.prompt" readonly rows="7" aria-label="可复制的完整提示词"></textarea>
      </div>
      <details><summary>恢复之前导出的提示词包</summary><div class="manual-actions"><input v-model="packageId" class="input manual-package-id" aria-label="提示词包 ID" placeholder="粘贴结果或 manifest.json 中的 packageId"><button class="btn btn-sm" :disabled="disabled||working||!packageId.trim()" @click="restorePackage">读取提示词包</button></div><small>需在导出它的本机数据目录中恢复，换浏览器也可以。</small></details>
      <strong class="manual-import-title">填入外部 AI 的结果</strong>
      <textarea v-model="result" class="input" rows="5" :disabled="disabled||working" aria-label="粘贴外部 AI 结果" placeholder='粘贴完整 JSON 或 JSON 代码块，例如 {"packageId":"…","items":[{"id":"…","text":"…"}]}'></textarea>
      <div class="manual-actions"><button class="btn btn-primary btn-sm" :disabled="disabled||working||!pkg||!result.trim()" @click="importTexts([result])">校验并导入草稿</button><label class="btn btn-sm manual-file" :class="{off:disabled||working||!pkg}">导入结果文件<input type="file" accept=".json,.txt,.md,application/json,text/plain,text/markdown" multiple :disabled="disabled||working||!pkg" aria-label="导入外部 AI 结果文件" @change="readFiles"></label><small>支持多选 JSON／TXT／Markdown，适合 Agent 分批生成。</small></div>
      <p v-if="working" role="status">正在处理，请稍等…</p><p v-if="message" role="status">{{message}}</p><p v-if="error" class="manual-error" role="alert">{{error}}</p>
      <details v-if="issues.length"><summary>查看未导入项目的原因（{{issues.length}}）</summary><p v-for="(issue,i) in issues" :key="i" class="manual-warning">{{issue}}</p></details>
    </div>
  </section>
</template>

<style scoped>
.manual-copy{border:1px solid var(--border);border-radius:10px;background:var(--panel,var(--bg));padding:16px;margin-bottom:16px;font-size:13px;line-height:1.7}.manual-head{display:flex;align-items:center;justify-content:space-between;gap:12px}.manual-head p{margin:3px 0 0;color:var(--muted);font-size:12px}.manual-content{margin-top:14px;border-top:1px solid var(--border);padding-top:8px}.manual-actions{display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin:10px 0}.manual-actions small,.manual-content>p,.manual-content>details{color:var(--muted);font-size:12px}.manual-content textarea{display:block;width:100%;font:inherit;line-height:1.7;resize:vertical;margin:8px 0}.manual-prompt{font-size:12px!important;max-height:260px}.manual-actions input[type=number]{width:62px;padding:4px;border:1px solid var(--border);border-radius:6px;background:var(--panel,var(--bg));color:var(--fg)}.manual-package-id{flex:1;min-width:180px;font-size:12px}.manual-import-title{display:block;margin-top:18px}.manual-file{position:relative;overflow:hidden;cursor:pointer}.manual-file input{position:absolute;inset:0;opacity:0;cursor:pointer;width:100%}.manual-file.off{opacity:.5;cursor:default}.manual-warning{color:#8a6828!important;overflow-wrap:anywhere}.manual-error{color:#c84444;white-space:pre-line;overflow-wrap:anywhere}summary{cursor:pointer}@media(max-width:650px){.manual-head{align-items:flex-start;flex-direction:column}.manual-copy{padding:12px}.manual-actions{align-items:flex-start}}
</style>
