<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { requestJSON } from '../../api/http'
import type { InputSettings } from '../../types/analysis'

type Output = {source:string;itemId:string;name:string;outputId:string;domain:string;subject:string;prim:string;status:string;count:number}
type Row = {key:string;label:string;display:string;rank?:number;state:string;hint?:string}
type Review = {outputs:Output[];checked:string[];parentAnalysisId?:string;inputSettings:InputSettings}
const props = defineProps<{ reportId:string; used:string[]; source?:string }>()
const emit = defineEmits<{(e:'close'):void;(e:'created',id:string):void;(e:'restore',id:string):void;(e:'rules',itemId:string):void}>()
const state = ref<Review|null>(null)
const selected = ref(props.source || '')
const section = ref('used')
const search = ref('')
const rowSearch = ref('')
const rows = ref<Row[]>([])
const total = ref(0)
const page = ref(0)
const payload = ref<Record<string,unknown>>({})
const picked = ref<string[]>([])
const excludedMembers = ref<string[]>([])
const excludedWords = ref<string[]>([])
const excludedMemes = ref<string[]>([])
const wordText = ref('')
const busy = ref(false)
const loading = ref(false)
const error = ref('')
const current = computed(() => state.value?.outputs.find(o => o.source === selected.value))
const outputs = computed(() => (state.value?.outputs || []).filter(o => {
  if (section.value === 'used' && !props.used.includes(o.source)) return false
  if (section.value === 'shared' && !(o.itemId.startsWith('word.') || o.itemId.startsWith('meme.') || o.domain === 'qa' || o.subject === 'person' && o.itemId === 'msg.count')) return false
  return (o.name + o.source).toLowerCase().includes(search.value.toLowerCase())
}))
const pending = computed(() => excludedMembers.value.length + excludedWords.value.length + excludedMemes.value.length)
const checkedCount = computed(() => (state.value?.checked || []).filter(s => props.used.includes(s)).length)
const memberAction = computed(() => current.value?.subject === 'person')
const wordAction = computed(() => current.value?.itemId === 'word.cloud')
const memeAction = computed(() => !!current.value && ['meme.hot','meme.numeric'].includes(current.value.itemId) && current.value.subject === 'group' && current.value.outputId === 'main')
let serial = 0
let reportSerial = 0
let timer: ReturnType<typeof setTimeout> | undefined
let alive = true
const base = () => '/analysis/' + encodeURIComponent(props.reportId) + '/review'
async function loadRows() {
  const id = ++serial
  if (!selected.value) return
  loading.value = true; error.value = ''
  try {
    const result = await requestJSON<{rows:Row[];total:number;payload:Record<string,unknown>;diagnostics:unknown[]}>(base() + '/rows?' + new URLSearchParams({source:selected.value,q:rowSearch.value,offset:String(page.value*100)}))
    if (!alive || id !== serial) return
    rows.value = result.rows; total.value = result.total; payload.value = result.payload
  } catch(cause) { if (alive && id === serial) error.value = String(cause) }
  finally { if (id === serial) loading.value = false }
}
watch([selected,rowSearch], () => { page.value = 0; rows.value = []; picked.value = []; clearTimeout(timer); timer = setTimeout(loadRows,180) })
watch(page, () => { void loadRows() })
watch(() => props.reportId, async () => {
  const version=++reportSerial
  serial++;state.value=null;rows.value=[];picked.value=[];excludedMembers.value=[];excludedWords.value=[];excludedMemes.value=[];wordText.value='';error.value=''
  try {
    const result = await requestJSON<Review>(base())
    if(!alive||version!==reportSerial)return
    state.value = result
    selected.value = props.source || state.value.outputs.find(o=>props.used.includes(o.source))?.source || state.value.outputs[0]?.source || ''
    if (props.source && !props.used.includes(props.source)) section.value = 'all'
    await loadRows()
  } catch(cause) { if(alive&&version===reportSerial)error.value = String(cause) }
}, {immediate:true})
function toggle(key:string) { picked.value = picked.value.includes(key) ? picked.value.filter(k=>k!==key) : [...picked.value,key] }
function queue() {
  if (memberAction.value) excludedMembers.value = [...new Set([...excludedMembers.value,...picked.value])]
  else if (wordAction.value) excludedWords.value = [...new Set([...excludedWords.value,...picked.value])]
  else if (memeAction.value) excludedMemes.value = [...new Set([...excludedMemes.value,...picked.value])]
  picked.value = []
}
function addWords() { const words=wordText.value.split(/[\n,，]/).map(w=>w.trim()).filter(Boolean);if(memeAction.value)excludedMemes.value=[...new Set([...excludedMemes.value,...words])];else excludedWords.value=[...new Set([...excludedWords.value,...words])];wordText.value = '' }
async function checked() {
  if (!state.value || busy.value) return
  const before = state.value.checked
  const next = before.includes(selected.value) ? before.filter(s=>s!==selected.value) : [...before,selected.value]
  busy.value = true; error.value = ''
  try { await requestJSON(base(), {method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({checked:next})}); state.value.checked = next }
  catch(cause) { error.value = String(cause) }
  finally { busy.value = false }
}
async function apply() {
  if (!pending.value || busy.value) return
  busy.value = true; error.value = ''
  try {
    const next = await requestJSON<{analysisId:string}>(base() + '/corrections', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({excludeMembers:excludedMembers.value,excludeWords:excludedWords.value,excludeMemes:excludedMemes.value})})
    // New statistics invalidate every previous review mark; the old snapshot
    // and its marks remain available for explicit restoration.
    emit('created',next.analysisId)
  } catch(cause) { error.value = cause instanceof Error ? cause.message : String(cause) }
  finally { busy.value = false }
}
function onEscape(event:KeyboardEvent) { if (event.key==='Escape' && !busy.value) emit('close') }
window.addEventListener('keydown',onEscape)
onBeforeUnmount(()=>{alive=false;serial++;clearTimeout(timer);window.removeEventListener('keydown',onEscape)})
</script>

<template>
  <Teleport to="body">
<div class="review-backdrop" @click.self="!busy && emit('close')">
    <section class="review-window" role="dialog" aria-modal="true" aria-label="数据校对">
      <header>
<div>
<strong>数据校对</strong>
<p>先核对正文重点；附录与其他结果可在“全部”查看。已检查 {{ checkedCount }} / {{ used.length }} 项输出</p>
</div>
<button class="btn btn-sm" :disabled="busy" @click="emit('close')">关闭</button>
</header>
      <fieldset class="review-workspace" :disabled="busy">
        <aside>
<div class="review-tabs">
<button v-for="s in [{id:'used',name:'重点内容'},{id:'shared',name:'共用数据'},{id:'all',name:'全部'}]" :key="s.id" :class="{on:section===s.id}" @click="section=s.id">{{ s.name }}</button>
</div>
          <input v-model="search" class="input" type="search" placeholder="查找分析项" aria-label="查找校对分析项">
          <div class="review-sources">
<button v-for="o in outputs" :key="o.source" :class="{on:selected===o.source}" @click="selected=o.source">
<span>{{ state?.checked.includes(o.source) ? '✓ ' : '' }}{{ o.name }}</span>
<small>{{ o.subject==='person' ? '成员' : '全群' }} · {{ o.outputId==='main' ? '主要结果' : o.outputId }} · {{ o.count }} 条</small>
</button>
</div>
        </aside>
        <main>
<div class="review-title">
<div>
<h2>{{ current?.name || '选择分析项' }}</h2>
<p>这里列出完整候选，可查到当前榜单之后的记录。实际是否上榜仍遵循该项的样本与资格规则。</p>
</div>
<button class="btn btn-sm" :disabled="busy || !current" @click="checked">{{ state?.checked.includes(selected) ? '撤销已检查' : '标记已检查' }}</button>
</div>
          <div class="review-tools">
<input v-model="rowSearch" class="input" type="search" placeholder="搜索成员、账号或词语" aria-label="搜索完整候选">
<button class="btn btn-sm" :disabled="!current || busy" @click="emit('rules',current!.itemId)">调整本项统计规则</button>
</div>
          <p v-if="memberAction" class="review-explain">账号识别有误？选中后加入“整份报告排除”。其消息将退出所有统计，群聊总量、榜单及个人结果一起重算。</p>
          <p v-else-if="wordAction" class="review-explain">排除词语按完整词匹配，只影响词语分析和词频；同名梗与数字候选不受影响，原消息保持完整。</p>
          <p v-else-if="memeAction" class="review-explain">只排除这个梗或数字候选，不改变同名词语的分词与词频，也不删除原消息。</p>
          <p v-else class="review-explain">此项可检查结果、调整算法。仅想省略成品中的某条记录，请使用右侧“展示内容”。</p>
          <p v-if="payload.note">{{ payload.note }}</p>
          <div class="review-table-wrap">
<table v-if="rows.length">
<thead>
<tr>
<th v-if="memberAction || wordAction || memeAction">
<input type="checkbox" aria-label="选择当前页" :checked="rows.every(r=>picked.includes(r.key))" @change="picked=rows.every(r=>picked.includes(r.key))?[]:[...new Set([...picked,...rows.map(r=>r.key)])]">
</th>
<th>原名次</th>
<th>成员 / 记录</th>
<th>结果</th>
</tr>
</thead>
<tbody>
<tr v-for="r in rows" :key="r.key">
<td v-if="memberAction || wordAction || memeAction">
<input type="checkbox" :aria-label="'选择 '+r.label" :checked="picked.includes(r.key)" @change="toggle(r.key)">
</td>
<td>{{ r.rank || '—' }}</td>
<td>{{ r.label }}<small v-if="memberAction && r.label!==r.key">{{ r.key }}</small>
</td>
<td>{{ r.display }}<small v-if="r.hint">{{ r.hint }}</small>
<small v-if="r.state!=='ok'">{{ {check:'需要留意',insufficient:'样本不足',not_applicable:'不适用',not_ranked:'不参与排名'}[r.state] || r.state }}</small>
</td>
</tr>
</tbody>
</table>
            <p v-else-if="loading">正在读取完整结果…</p>
<pre v-else-if="Object.keys(payload).length">{{ JSON.stringify(payload,null,2) }}</pre>
<p v-else>本项暂无符合条件的结果，可检查统计规则或选择其他项。</p>
</div>
          <div class="review-pagination">
<button class="btn btn-sm" :disabled="!page || loading" @click="page--">上一页</button>
<span>{{ total }} 条 · 第 {{ page+1 }} 页</span>
<button class="btn btn-sm" :disabled="(page+1)*100>=total || loading" @click="page++">下一页</button>
<button v-if="memberAction || wordAction || memeAction" class="btn btn-sm" :disabled="!picked.length || busy" @click="queue">加入{{ memberAction?'账号':memeAction?'梗候选':'词语' }}排除（{{ picked.length }}）</button>
</div>
        </main>
        <aside class="review-changes">
<h3>本次校对</h3>
<p>修改先暂存于此，应用后生成新结果，并保留当前排版。重新计算后需再次检查结果。</p>
<div v-for="key in excludedMembers" :key="'m'+key" class="review-chip">排除账号 {{ key }}<button :disabled="busy" @click="excludedMembers=excludedMembers.filter(k=>k!==key)">×</button>
</div>
<div v-for="key in excludedWords" :key="'w'+key" class="review-chip">排除词 {{ key }}<button :disabled="busy" @click="excludedWords=excludedWords.filter(k=>k!==key)">×</button>
</div>
<div v-for="key in excludedMemes" :key="'meme'+key" class="review-chip">排除梗候选 {{ key }}<button :disabled="busy" @click="excludedMemes=excludedMemes.filter(k=>k!==key)">×</button></div>
          <label>批量排除{{memeAction?'梗或数字候选':'词语'}}<textarea v-model="wordText" class="input" rows="4" placeholder="每行一个词，也可用逗号分隔">
</textarea>
</label>
<button class="btn btn-sm" :disabled="!wordText.trim() || busy" @click="addWords">加入待排除{{memeAction?'梗候选':'词语'}}</button>
          <details>
<summary>已生效的校对</summary>
<p>账号：{{ (state?.inputSettings.filters?.exclude_uins as string[] || []).join('、') || '无' }}</p>
<p>词语：{{ state?.inputSettings.excludedWords?.join('、') || '无' }}</p><p>梗候选：{{ state?.inputSettings.excludedMemes?.join('、') || '无' }}</p>
</details>
          <p v-if="state?.parentAnalysisId">当前结果来自一次重新分析。<button class="btn btn-sm" :disabled="busy" @click="emit('restore',state!.parentAnalysisId!)">恢复上次结果，保留当前排版</button>
</p>
        </aside>
      </fieldset>
      <footer>
<p v-if="error" role="alert">{{ error }}</p>
<span v-else>校对记录与排版独立保存；恢复主题版式不会撤销统计修正。</span>
<button class="btn btn-primary" :disabled="!pending || busy" @click="apply">{{ busy?'正在处理…':'应用 '+pending+' 项修正并重新计算' }}</button>
</footer>
    </section>
  </div>
</Teleport>
</template>

<style scoped>
.review-backdrop{position:fixed;inset:0;z-index:1000;background:#15233377;display:grid;place-items:center;padding:22px}
.review-window{width:min(1500px,98vw);height:min(900px,94vh);background:var(--panel);color:var(--fg);border-radius:14px;display:flex;flex-direction:column;box-shadow:0 20px 80px #15233344;overflow:hidden}
.review-window header,.review-window footer{display:flex;align-items:center;justify-content:space-between;padding:16px 22px;gap:16px;border-bottom:1px solid var(--border)}
header strong{font-size:20px}
.review-window p{font-size:12px;line-height:1.7;color:var(--muted);margin:6px 0}
.review-workspace{display:grid;grid-template-columns:240px minmax(400px,1fr) 255px;min-height:0;flex:1;border:0;margin:0;padding:0;min-width:0}
.review-workspace aside{padding:16px;border-right:1px solid var(--border);display:flex;flex-direction:column;gap:12px;min-height:0;overflow:auto}
.review-tabs{display:flex;gap:3px}
.review-tabs button,.review-sources button{border:0;background:transparent;color:inherit;cursor:pointer;padding:8px;border-radius:6px;text-align:left}
.review-tabs .on,.review-sources .on{background:var(--accent-soft,#e5eee9);color:var(--accent)}
.review-sources{overflow:auto;min-height:0}
.review-sources button{width:100%;display:flex;flex-direction:column;gap:5px;margin:3px 0}
.review-sources small,td small{display:block;color:var(--muted);font-size:11px}
.review-workspace main{padding:20px;min-width:0;min-height:0;display:flex;flex-direction:column;gap:12px}
.review-title{display:flex;align-items:start;justify-content:space-between;gap:12px}
.review-title h2{margin:0;font-size:22px}
.review-tools,.review-pagination{display:flex;align-items:center;gap:10px}
.review-tools input{flex:1}
.review-table-wrap{overflow:auto;flex:1;min-height:0}
table{width:100%;border-collapse:collapse;font-size:13px}
td,th{text-align:left;padding:12px 10px;border-bottom:1px solid var(--border)}
thead{position:sticky;top:0;background:var(--panel)}
.review-changes{background:var(--bg)}
.review-changes h3{margin:0}
.review-changes label{font-size:12px;display:grid;gap:8px}
.review-chip{font-size:12px;padding:8px;background:var(--panel);border:1px solid var(--border);border-radius:6px;display:flex;justify-content:space-between;overflow-wrap:anywhere}
.review-chip button{background:none;border:0;cursor:pointer}
footer{border-top:1px solid var(--border);border-bottom:0!important;font-size:12px}
pre{white-space:pre-wrap;font-size:12px;overflow-wrap:anywhere}

</style>
