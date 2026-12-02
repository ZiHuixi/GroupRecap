<script setup lang="ts">
import { computed } from 'vue'
import { bytes } from '../lib/format'
import type { SiteBudget } from '../types/analysis'

const props = defineProps<{ budget: SiteBudget; zipBytes?: number }>()
const metrics = computed(() => {
  const info = props.budget
  const before = info.optimization?.before
  return [
    { label: '文件数', value: info.fileCount, cap: info.fileCountLimit, before: before?.fileCount, format: (n: number) => `${n} 个` },
    { label: '最大单文件', value: info.largestFileBytes, cap: info.fileLimit, before: before?.largestFileBytes, format: bytes },
    { label: '解压后站点', value: info.deployedBytes, cap: info.totalLimit, before: before?.deployedBytes, format: bytes },
    { label: 'ZIP', value: info.zipBytes ?? props.zipBytes, cap: info.zipLimit, before: before?.zipBytes, format: bytes },
  ]
})
const optimizations = computed(() => {
  const info = props.budget.optimization
  if (!info) return ''
  const steps = []
  if (info.mergedAssets) steps.push(`无损合并 ${info.mergedAssets} 个资源`)
  else if (info.before.fileCount > props.budget.fileCount && !info.compressedImages) steps.push('合并脚本分块')
  if (info.compressedImages) steps.push(`压缩 ${info.compressedImages} 张图片`)
  return steps.join(' · ')
})
</script>

<template>
  <div class="budget-usage">
    <small v-if="optimizations" class="muted">{{ optimizations }}</small>
    <dl aria-label="导出资源实测">
      <div v-for="row in metrics" :key="row.label">
        <dt>{{ row.label }}</dt>
        <dd :class="{ exceeded: row.cap !== undefined && row.value !== undefined && row.value >= row.cap }">
          <template v-if="row.value !== undefined">
            <span v-if="row.before !== undefined && row.before !== row.value" class="muted">{{ row.format(row.before) }} → </span>
            {{ row.format(row.value) }}
          </template>
          <template v-else>未生成</template>
          <span v-if="row.cap !== undefined" class="muted"> / &lt; {{ row.format(row.cap) }}</span>
        </dd>
      </div>
    </dl>
  </div>
</template>

<style scoped>
.budget-usage { text-align: left; }
dl { margin: 4px 0; font-size: var(--text-sm); }
dl > div { display: flex; flex-wrap: wrap; justify-content: space-between; column-gap: 10px; }
dd { margin: 0; font-variant-numeric: tabular-nums; }
.exceeded { color: var(--danger); }
</style>
