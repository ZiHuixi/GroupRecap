<script setup lang="ts">
import { computed } from 'vue'
import type { ExportJob } from '../api/export'
import { duration } from '../lib/format'
import { exportActive } from '../lib/export-jobs'
import ExportBudgetUsage from './ExportBudgetUsage.vue'

const props = defineProps<{ job: ExportJob }>()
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
</script>

<template>
  <div class="job-progress">
    <div class="progress-label" :class="{ failed: job.status === 'failed' }" role="status">
      <strong>{{ label }}</strong>
      <small v-if="job.status === 'queued' && job.queuePosition" class="muted">排队第 {{ job.queuePosition }} 位</small>
      <small v-else-if="job.status === 'running'" class="muted num">{{ job.progress }}%</small>
    </div>
    <progress v-if="exportActive(job)" :value="job.progress" max="100" aria-label="导出进度" />
    <small v-if="job.status === 'running' && !job.cancelRequested" class="muted">
      {{ job.etaSeconds === null ? '正在估算剩余时间…' : `预计还需 ${duration(job.etaSeconds)}` }}
    </small>
    <ExportBudgetUsage v-if="job.budget" :budget="job.budget" />
    <p v-if="job.error" class="failure-detail" role="alert">{{ job.error }}</p>
  </div>
</template>

<style scoped>
.job-progress { display: grid; gap: 5px; text-align: left; }
.progress-label { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; }
progress { width: 100%; height: 9px; accent-color: var(--accent); }
.failed { color: var(--danger); }
.failure-detail { margin: 0; overflow-wrap: anywhere; }
</style>
