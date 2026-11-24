<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { renderReportHtml, type ReportPreviewUsage } from '../api/templates'
import type { Plan } from '../types'
import type { Privacy } from '../types/analysis'

const props = defineProps<{ id: string; template: string; plan: Plan; privacy?: Privacy; title: string }>()
const emit = defineEmits<{ ready: [ready: boolean, usage: ReportPreviewUsage | null] }>()
const document = ref('')
const loading = ref(true)
const error = ref('')
let request: AbortController | undefined
let timer: ReturnType<typeof setTimeout> | undefined

function load(delay = 0) {
  clearTimeout(timer)
  request?.abort()
  document.value = ''
  error.value = ''
  loading.value = true
  emit('ready', false, null)
  const controller = new AbortController()
  request = controller
  timer = setTimeout(async () => {
    try {
      const { html, usage } = await renderReportHtml(props.id, props.template, props.plan, props.privacy, controller.signal)
      if (!html.trim()) throw new Error('服务返回了空白预览。')
      if (!controller.signal.aborted) { document.value = html; emit('ready', true, usage) }
    } catch (err) {
      if (!controller.signal.aborted) error.value = err instanceof Error ? err.message : String(err)
    } finally { if (!controller.signal.aborted) loading.value = false }
  }, delay)
}

watch(() => [props.id, props.template, props.plan, props.privacy], () => load(150), { immediate: true })
onBeforeUnmount(() => { clearTimeout(timer); request?.abort() })
</script>

<template>
  <div class="document-preview">
    <div class="document-heading">
      <strong>{{ title }}</strong>
    </div>
    <div class="document-canvas">
      <p v-if="loading" class="muted" role="status">正在渲染预览…</p>
      <div v-else-if="error" class="desk-alert" role="alert"><p>{{ error }}</p><button class="btn btn-sm" @click="load()">重试预览</button></div>
      <iframe v-else class="desk-frame" :title="title" sandbox="allow-scripts" :srcdoc="document" />
    </div>
  </div>
</template>

<style scoped>
.document-preview { min-width: 0; border: 1px solid var(--border); border-radius: var(--radius); }
.document-heading {
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  padding: 8px 12px; border-bottom: 1px solid var(--border);
}
.document-heading strong { display: flex; align-items: center; gap: 8px; }
.document-heading strong::before { content: ''; width: 6px; height: 6px; background: var(--accent); border-radius: 50%; }
.document-canvas {
  display: grid; place-items: center; min-height: 420px; padding: 20px;
  border-radius: 0 0 calc(var(--radius) - 1px) calc(var(--radius) - 1px);
  background: var(--bg-soft) var(--dot-grid) center / 12px 12px;
}
.document-canvas .desk-frame { max-width: 390px; border-radius: var(--radius-sm); box-shadow: 0 6px 18px #19191d15; }
.document-canvas .desk-alert .btn { margin-top: 8px; }
</style>
