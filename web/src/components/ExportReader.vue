<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import { readExport } from '../api/export'
import { shareScope } from '../lib/share-scope'
import type { Privacy } from '../types/analysis'

const props = defineProps<{ id: string; privacy?: Privacy }>()
const dialog = ref<HTMLDialogElement>()
const documentText = ref('')
const error = ref('')
let pending: AbortController | undefined

// Run inside the sandbox. Both built-in themes provide the same group poster hook.
const showPoster = `<script>
window.addEventListener('load', () => {
  const launch = () => {
    const trigger = document.querySelector('#deck [data-poster="open"]')
    if (trigger) trigger.click()
    else {
      const note = document.createElement('button')
      note.textContent = '此版式没有群聊海报，可关闭此提示继续阅读'
      note.style = 'position:fixed;top:1em;left:5%;width:90%;padding:1em;z-index:9999'
      note.onclick = () => note.remove()
      document.body.append(note)
    }
  }
  const ready = () => document.querySelector('#deck [data-scene]')
  if (ready()) return launch()
  const observer = new MutationObserver(() => {
    if (ready()) { observer.disconnect(); launch() }
  })
  observer.observe(document.body, { childList: true, subtree: true })
})
<\/script>`

async function open(poster: boolean) {
  const request = pending = new AbortController()
  error.value = ''
  dialog.value?.showModal()
  try {
    const html = await readExport(props.id, request.signal)
    if (!request.signal.aborted) documentText.value = poster ? html + showPoster : html
  } catch (failure) {
    if (!request.signal.aborted) error.value = (failure as Error).message
  }
}
function reset() {
  pending?.abort()
  documentText.value = ''
}
onBeforeUnmount(reset)
</script>

<template>
  <div class="reader-actions">
    <button class="btn btn-sm" @click="open(false)">打开成品</button>
    <button class="btn btn-sm" @click="open(true)">保存群聊海报</button>
  </div>
  <Teleport to="body">
    <dialog ref="dialog" class="export-reader" aria-label="已导出成品" @close="reset">
      <header>
        <strong>{{ shareScope(privacy) }}</strong>
        <button class="btn btn-sm" @click="dialog?.close()">关闭成品</button>
      </header>
      <p v-if="error" class="desk-alert" role="alert">{{ error }}</p>
      <iframe v-else-if="documentText" title="已导出的群聊报告" sandbox="allow-scripts allow-downloads" :srcdoc="documentText" />
      <p v-else class="desk-state" role="status">正在读取已导出的 ZIP…</p>
    </dialog>
  </Teleport>
</template>

<style scoped>
.reader-actions { display: flex; flex-wrap: wrap; gap: 6px; }
.export-reader { margin: auto; padding: 0; background: var(--panel); color: var(--fg); border: 1px solid var(--border); border-radius: var(--radius); width: min(620px, 94vw); height: 94vh; }
.export-reader[open] { display: flex; flex-direction: column; }
.export-reader::backdrop { background: var(--veil); }
.export-reader header { padding: 10px 14px; display: flex; align-items: center; justify-content: space-between; gap: 8px; font-size: var(--text-sm); }
.export-reader iframe { width: 100%; flex: 1; border: none; }
</style>
