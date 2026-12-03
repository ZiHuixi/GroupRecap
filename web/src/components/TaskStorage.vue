<script setup lang="ts">
import { ref } from 'vue'
import type { StorageRow } from '../api/settings'
import { bytes } from '../lib/format'

const props = defineProps<{
  load: () => Promise<{ rows: StorageRow[] }>
  label?: string
}>()
const rows = ref<StorageRow[]>([])
const loading = ref(false)
const error = ref('')

async function refresh() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try { rows.value = (await props.load()).rows }
  catch (cause) { error.value = (cause as Error).message }
  finally { loading.value = false }
}

function toggle(event: Event) {
  if ((event.currentTarget as HTMLDetailsElement).open) void refresh()
}
</script>

<template>
  <details class="task-storage" @toggle="toggle">
    <summary>{{ label || '磁盘占用' }}</summary>
    <p v-if="loading" class="muted" role="status">正在统计…</p>
    <p v-else-if="error" class="muted" role="alert">{{ error }}</p>
    <dl v-else-if="rows.length" class="storage-rows">
      <div v-for="row in rows" :key="row.key">
        <dt>{{ row.label }} <small v-if="row.shared" class="muted">共用</small></dt>
        <dd><span class="num">{{ bytes(row.bytes) }}</span><slot name="action" :row="row" :refresh="refresh" /></dd>
      </div>
    </dl>
    <p v-else class="muted">暂无本机文件。</p>
    <button v-if="!loading" class="btn btn-sm" type="button" @click="refresh">刷新</button>
  </details>
</template>

<style scoped>
.task-storage { font-size: 13px; }
.task-storage summary { width: fit-content; cursor: pointer; }
.task-storage p, .storage-rows { margin: 6px 0; }
.storage-rows > div { display: flex; justify-content: space-between; gap: 8px; padding: 3px 0; }
.storage-rows small { display: inline; white-space: nowrap; }
.storage-rows dd { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 6px; margin: 0; white-space: nowrap; }
</style>
