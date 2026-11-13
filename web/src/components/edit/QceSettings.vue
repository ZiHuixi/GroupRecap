<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { requestJSON } from '../../api/http'
const config = ref({ bridgeUrl: 'http://127.0.0.1:40654', rawCache: '', cacheRoots: [] as string[], autoLocate: true, searchRoots: [] as string[], onlineAttempts: 12 })
type Discovery = { cacheRoots: {path:string; label:string; account:string; reason:string}[]; rawCaches:{path:string;reason:string}[]; bridges:{url:string;connected:boolean;account?:string}[]; issues:{path:string;message:string}[]; limited:boolean; message:string }
const roots = ref(''), search = ref(''), message = ref(''), busy = ref(false)
const detected = ref<Discovery | null>(null), chosenRoots = ref<string[]>([]), chosenRaw = ref(''), chosenBridge = ref('')
onMounted(async () => { try { config.value = await requestJSON('/settings/qce'); roots.value = config.value.cacheRoots.join('\n'); search.value = config.value.searchRoots.join('\n') } catch (e) { message.value = String(e) } })
function collect() {
  config.value.cacheRoots = roots.value.split('\n').map(p => p.trim()).filter(Boolean)
  config.value.searchRoots = search.value.split('\n').map(p => p.trim()).filter(Boolean)
}
async function discover() {
  busy.value = true; message.value = '正在检查常见目录、QQ/QCE 运行位置和本机桥接…'
  try {
    collect()
    const result = await requestJSON<Discovery>('/settings/qce/discover', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(config.value) })
    detected.value = result
    chosenRoots.value = result.cacheRoots.map(r => r.path)
    chosenRaw.value = result.rawCaches.some(r => r.path === config.value.rawCache) ? config.value.rawCache : result.rawCaches[0]?.path || ''
    chosenBridge.value = result.bridges.find(r => r.connected)?.url || ''
    message.value = `找到 ${result.cacheRoots.length} 个图片目录、${result.rawCaches.length} 份原消息缓存；${result.bridges.some(r => r.connected) ? 'QCE 桥接可用' : 'QCE 桥接未连接，仍可使用本地缓存'}`
  } catch (e) { message.value = e instanceof Error ? e.message : String(e) }
  finally { busy.value = false }
}
function adopt() {
  const selected = [...new Set([...config.value.cacheRoots, ...chosenRoots.value])]
  if (selected.length > 20) { message.value = '手动固定的目录最多 20 个，请减少勾选；自动定位仍会查找其他目录。'; return }
  config.value.cacheRoots = selected; roots.value = selected.join('\n')
  if (chosenRaw.value) config.value.rawCache = chosenRaw.value
  if (chosenBridge.value) config.value.bridgeUrl = chosenBridge.value
  message.value = '已填入所选位置，点击保存即可固定；自动定位也会在每次获取时重新查找。'
}
async function save(test = false) {
  busy.value = true; message.value = ''
  try {
    collect()
    await requestJSON('/settings/qce', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(config.value) })
    if (test) { const result = await requestJSON<{connected:boolean; account?:string; message?:string}>('/settings/qce/test', { method:'POST' }); message.value = result.connected ? '已连接 QCE 桥接' + (result.account ? ' · QQ ' + result.account : '') : result.message || '连接失败' }
    else message.value = '已保存到本机'
  } catch (e) { message.value = e instanceof Error ? e.message : String(e) }
  finally { busy.value = false }
}
</script>
<template>
  <article class="card card-lg qce-settings">
    <h2>QCE 表情包获取</h2>
    <p class="muted">在编辑器的“报告素材”查看清单，再定向获取图片。QQ、QCE / NapCat 与本程序需要在同一台电脑运行；请登录能访问原消息的 QQ 账号。</p>
    <label class="qce-toggle"><input v-model="config.autoLocate" type="checkbox" />获取前自动定位本机 QQ/QCE 目录与可用桥接</label>
    <p class="tiny muted">识别用户文档重定向、常见磁盘位置、运行位置与 QCE 导出配置；换账号或换盘后重新查找。仅检查指定和常见位置，不递归搜索整块硬盘。</p>
    <label>额外查找位置（可选，每行一个）<textarea v-model="search" class="input" rows="2" placeholder="例如 D:/Tencent Files 或保存分份导出的文件夹" /></label>
    <div><button class="btn" :disabled="busy" @click="discover">{{busy?'正在处理…':'自动查找目录与连接'}}</button></div>
    <section v-if="detected" class="qce-found">
      <strong>发现的位置</strong>
      <label v-for="row in detected.cacheRoots" :key="row.path" class="qce-choice"><input v-model="chosenRoots" type="checkbox" :value="row.path" /><span>{{row.label}}{{row.account ? ' · QQ ' + row.account : ''}}<small>{{row.path}}</small><small class="muted">{{row.reason}}</small></span></label>
      <label v-for="row in detected.rawCaches" :key="row.path" class="qce-choice"><input v-model="chosenRaw" type="radio" name="qce-raw" :value="row.path" /><span>固定原消息缓存<small>{{row.path}}</small></span></label>
      <p v-if="detected.rawCaches.length > 1" class="tiny muted">自动定位开启时，获取会联合使用找到的多份原消息缓存；此处选择手动固定的一份。</p>
      <label v-for="row in detected.bridges.filter(r => r.connected)" :key="row.url" class="qce-choice"><input v-model="chosenBridge" type="radio" name="qce-bridge" :value="row.url" /><span>已连接 {{row.account ? 'QQ ' + row.account : 'QCE'}}<small>{{row.url}}</small></span></label>
      <p v-for="issue in detected.issues" :key="issue.path" class="tiny muted">{{issue.message}}：{{issue.path}}</p>
      <p v-if="detected.limited" class="tiny muted">本轮查找达到目录或时间上限，可把更具体的目录加入额外查找位置再试。</p>
      <button class="btn" :disabled="busy" @click="adopt">填入所选位置</button>
    </section>
    <details>
      <summary>手动设置与补图强度</summary>
      <div class="qce-manual">
        <label>QCE 的 NapCat 桥接地址<input v-model="config.bridgeUrl" class="input" placeholder="http://127.0.0.1:40654" /></label>
        <p class="tiny muted">通常为 40654；普通 QCE API 的 40653 不提供取图能力。自动查找会读取 QCE 运行日志中的实际桥接端口，并验证连接。</p>
        <label>QQ / QCE 图片目录（每行一个）<textarea v-model="roots" class="input" rows="3" placeholder="nt_qq / nt_data / Emoji 或 QCE resources/image；无需复制图片" /></label>
        <label>QCE 原始消息缓存 SQLite 路径<input v-model="config.rawCache" class="input" placeholder="download-cache.sqlite3 的完整路径" /></label>
        <label>每张图最多尝试的原消息实例<input v-model.number="config.onlineAttempts" class="input" type="number" min="1" max="50" /></label>
        <p class="tiny muted">默认 12，最高 50；增大可尝试更多历史实例，也会更慢。每张图在线阶段约 90 秒预算，单次在途请求结束后可停止。过期或无权限的资源仍可能缺失。</p>
      </div>
    </details>
    <p class="tiny muted">旧路径会按原消息重新定位；改名缓存按文件大小与原图 MD5 核对。仍缺失时尝试 QQ/QCE 提供的腾讯图片地址，只接受 MD5 一致的网络原图。设置和本机路径不会写入报告。</p>
    <div class="qce-actions"><button class="btn" :disabled="busy" @click="save()">保存</button><button class="btn" :disabled="busy" @click="save(true)">保存并测试连接</button></div>
    <p role="status" aria-live="polite">{{message}}</p>
  </article>
</template>
<style scoped>
.qce-settings{display:grid;gap:14px;margin-top:20px}.qce-settings h2,.qce-settings p{margin:0}.qce-settings label{display:grid;gap:7px}.qce-settings .input{width:100%;box-sizing:border-box}.qce-actions{display:flex;align-items:center;gap:10px;flex-wrap:wrap}.qce-settings .qce-toggle,.qce-settings .qce-choice{display:flex;align-items:flex-start;gap:10px}.qce-toggle input,.qce-choice input{margin-top:4px}.qce-choice small{display:block;overflow-wrap:anywhere;margin-top:3px}.qce-found{display:grid;gap:12px;padding:16px;background:var(--surface-soft,#f6f7f9);border-radius:12px;max-height:440px;overflow:auto}.qce-found button{justify-self:start}.qce-manual{display:grid;gap:14px;margin-top:14px}summary{cursor:pointer;font-weight:600}
</style>
