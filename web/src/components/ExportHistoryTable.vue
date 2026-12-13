<script setup lang="ts">
import { ref } from 'vue'
import { shareScope } from '../lib/share-scope'
import { revealExport } from '../api/export'
import { bytes, dateTime } from '../lib/format'
import ExportReader from './ExportReader.vue'
import ExportBudgetUsage from './ExportBudgetUsage.vue'
import type { AnalysisExport } from '../types/analysis'

defineProps<{ items: AnalysisExport[]; showReport?: boolean }>()
const revealing = ref('')
const error = ref('')

async function reveal(item: AnalysisExport) {
  revealing.value = item.exportId
  error.value = ''
  try { await revealExport(item.path) }
  catch (failure) { error.value = (failure as Error).message }
  finally { revealing.value = '' }
}
</script>

<template>
  <p v-if="error" class="desk-alert" role="alert">{{ error }}</p>
  <div class="history-table">
    <table class="desk-table" aria-label="导出记录">
      <thead><tr><th scope="col">文件</th><th scope="col">大小</th><th scope="col">导出时间</th><th scope="col">操作</th></tr></thead>
      <tbody><tr v-for="item in items" :key="item.exportId">
        <td>
          <strong>{{ item.name }}</strong>
          <small class="export-path">{{ shareScope(item.privacy) }}</small>
          <small class="muted export-path">{{ item.path }}</small>
          <RouterLink v-if="showReport" class="export-report" :to="{ name: 'editor', params: { id: item.analysisId } }">{{ item.reportName || '打开报告' }}</RouterLink>
        </td>
        <td class="num">
          <span class="size-label">ZIP {{ bytes(item.bytes) }}</span>
          <details v-if="item.site" class="budget-details">
            <summary class="muted size-label">解压后 {{ bytes(item.site.deployedBytes) }} · {{ item.site.fileCount }} 个文件</summary>
            <ExportBudgetUsage :budget="item.site" :zip-bytes="item.bytes" />
          </details>
        </td>
        <td class="num date">{{ dateTime(item.createdAt) }}</td>
        <td>
          <span v-if="item.exists === false" class="muted">文件已移除</span>
          <div v-else class="history-actions">
            <ExportReader :id="item.exportId" :privacy="item.privacy" />
            <button class="btn btn-sm" :aria-label="`显示文件 ${item.name}`" :disabled="!!revealing" @click="reveal(item)">在文件夹中显示</button>
          </div>
        </td>
      </tr></tbody>
    </table>
  </div>
</template>

<style scoped>
.history-actions { display: flex; flex-wrap: wrap; gap: 6px; }
.history-table { overflow: auto; }
.desk-table { min-width: 470px; }
.export-path, .export-report, .size-label { display: block; margin-top: 3px; }
.export-report { font-size: var(--text-sm); }
.size-label, .date { white-space: nowrap; }
.budget-details summary { display: list-item; cursor: pointer; }
</style>
