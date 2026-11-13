<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { requestJSON } from '../../api/http'
const config = ref({ bridgeUrl: 'http://127.0.0.1:40654', rawCache: '', cacheRoots: [] as string[] })
const roots = ref(''), message = ref(''), busy = ref(false)
onMounted(async () => { try { config.value = await requestJSON('/settings/qce'); roots.value = config.value.cacheRoots.join('\n') } catch (e) { message.value = String(e) } })
async function save(test = false) {
  busy.value = true; message.value = ''
  try {
    config.value.cacheRoots = roots.value.split('\n').map(p => p.trim()).filter(Boolean)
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
    <p class="muted">先在编辑器的“报告素材”查看清单，再获取其中的图片。QQ、QCE / NapCat 与本程序需要在同一台电脑运行；请登录能访问原消息的 QQ 账号。</p>
    <label>QCE 的 NapCat 桥接地址<input v-model="config.bridgeUrl" class="input" placeholder="http://127.0.0.1:40654" /></label>
    <p class="tiny muted">这里填桥接端口，通常为 40654；不是普通 QCE API 的 40653。QCE 可能自动改用其他空闲端口，请以其实际配置为准。</p>
    <label>QQ 原图缓存目录（可选，每行一个）<textarea v-model="roots" class="input" rows="3" placeholder="自己的 nt_qq / nt_data / Emoji 缓存目录；无需复制图片" /></label>
    <label>QCE 原始消息缓存 SQLite 路径（可选）<input v-model="config.rawCache" class="input" placeholder="download-cache.sqlite3 的完整路径" /></label>
    <p class="tiny muted">缓存只用于补充覆盖。文件名命中需校验 MD5，或匹配原消息里的图片记录。设置和本地路径不会写入报告。</p>
    <div class="qce-actions"><button class="btn" :disabled="busy" @click="save()">保存</button><button class="btn" :disabled="busy" @click="save(true)">{{busy?'正在处理…':'保存并测试连接'}}</button><span role="status">{{message}}</span></div>
  </article>
</template>
<style scoped>
.qce-settings{display:grid;gap:14px;margin-top:20px}.qce-settings h2,.qce-settings p{margin:0}.qce-settings label{display:grid;gap:7px}.qce-settings .input{width:100%;box-sizing:border-box}.qce-actions{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
</style>
