<script setup lang="ts">
import { shareScope } from '../lib/share-scope'
import DiagnosticCard from './DiagnosticCard.vue'
import { computed, ref } from 'vue'
import { revealExport, type ExportJob } from '../api/export'
import { bytes, duration } from '../lib/format'
import ExportReader from './ExportReader.vue'
import ExportBudgetUsage from './ExportBudgetUsage.vue'

const props = defineProps<{ job: ExportJob }>()
const revealing = ref(false)
const revealError = ref('')
const stages: Record<ExportJob['stage'], string> = {
  queued: '等待导出', prepare: '准备报告', assets: '加载素材', render: '渲染报告',
  package: '整理站点文件', compress: '打包并测量 ZIP', optimize: '优化资源并复核上限', saving: '保存 ZIP',
}
const label = computed(() => {
  const job = props.job
  if (job.status === 'done') return '已导出'
  if (job.status === 'failed') return '导出失败'
  if (job.status === 'cancelled') return '已取消'
  return job.cancelRequested ? '正在取消' : stages[job.stage]
})

async function reveal(path: string) {
  revealing.value = true
  revealError.value = ''
  try { await revealExport(path) }
  catch (failure) { revealError.value = (failure as Error).message }
  finally { revealing.value = false }
}
</script>

<template>
  <div class="job-progress">
    <div class="progress-label" :class="{ failed: job.status === 'failed' }" role="status">
      <strong>{{ label }}</strong>
      <small v-if="job.status === 'queued' && job.queuePosition" class="muted">排队第 {{ job.queuePosition }} 位</small>
      <small v-else-if="job.status === 'running'" class="muted num">{{ job.progress }}%</small>
    </div>
    <progress v-if="job.status === 'running'" :value="job.progress" max="100" aria-label="导出进度" />
    <small v-if="job.status === 'running' && !job.cancelRequested" class="muted">
      {{ job.etaSeconds === null ? '正在估算剩余时间…' : `预计还需 ${duration(job.etaSeconds)}` }}
    </small>
    <p v-if="job.error" class="desk-alert failure-detail" role="alert">{{ job.error }}</p>
    <DiagnosticCard v-if="job.diagnostic" :diagnostic="job.diagnostic" />
    <div v-if="job.result" class="job-result">
      <div class="result-file">
        <strong>{{ job.result.name }}</strong>
        <small>{{ shareScope(job.result.privacy) }}</small>
        <small class="muted">{{ bytes(job.result.bytes) }}</small>
      </div>
      <ExportReader :id="job.id" :privacy="job.result.privacy" />
      <button class="btn btn-sm" :disabled="revealing" :aria-label="`在文件夹中显示 ${job.result.name}`" @click="reveal(job.result.path)">在文件夹中显示</button>
    </div>
    <p v-if="revealError" class="desk-alert failure-detail" role="alert">{{ revealError }}</p>
    <ExportBudgetUsage v-if="job.budget" :budget="job.budget" />
  </div>
</template>

<style scoped>
.job-progress { display: grid; min-width: 0; gap: 6px; text-align: left; }
.progress-label { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 4px 8px; }
progress { display: block; width: 100%; height: 8px; appearance: none; border: 0; border-radius: 999px; overflow: hidden; background: var(--bg-soft); accent-color: var(--accent); }
progress::-webkit-progress-bar { background: var(--bg-soft); }
progress::-webkit-progress-value { background: var(--accent); border-radius: 999px; }
progress::-moz-progress-bar { background: var(--accent); border-radius: 999px; }
@media (forced-colors: active) { progress { appearance: auto; } }
.failed { color: var(--danger); }
.failure-detail { margin: 0; overflow-wrap: anywhere; }
.job-result { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; }
.result-file { display: grid; flex: 1 1 160px; min-width: 0; gap: 2px; overflow-wrap: anywhere; }
</style>
