<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { fetchExportLimits, saveExportLimits, type ExportLimits } from '../api/settings'

const fields = [
  { key: 'fileLimitMb', label: '站点单文件上限', description: '解压后，每个网页或资源文件的大小。' },
  { key: 'totalLimitMb', label: '站点总大小上限', description: '解压后的全部文件大小之和。' },
  { key: 'zipLimitMb', label: '本地 ZIP 上限', description: '保存到本机的压缩包大小。' },
  { key: 'fileCountLimit', label: '站点文件总数上限', description: '解压后的网页、脚本、图片和说明等所有文件。' },
] as const
const saved = ref<Awaited<ReturnType<typeof fetchExportLimits>>>()
const draft = ref<ExportLimits>()
const loadError = ref('')
const dirty = computed(() => !!draft.value && fields.some(({ key }) => draft.value?.[key] !== saved.value?.limits[key]))

async function load() {
  loadError.value = ''
  try {
    saved.value = await fetchExportLimits()
    draft.value = { ...saved.value.limits }
  } catch (error) { loadError.value = (error as Error).message }
}

async function save() {
  const limits = draft.value
  if (!limits || !dirty.value) return
  if (!Number.isSafeInteger(limits.fileCountLimit) || limits.fileCountLimit < 2) {
    throw new Error('文件总数上限必须是至少为 2 的整数。')
  }
  if ([limits.fileLimitMb, limits.totalLimitMb, limits.zipLimitMb].some(limit =>
    !Number.isInteger(limit) || limit < 1 || !Number.isSafeInteger(limit * (1024 * 1024)),
  )) {
    throw new Error('请为每项上限填写有效的正整数 MiB。')
  }
  saved.value = await saveExportLimits(limits)
  draft.value = { ...saved.value.limits }
}

function reset() {
  if (saved.value) draft.value = { ...saved.value.defaults }
}

onMounted(load)
defineExpose({ dirty, save })
</script>

<template>
  <section class="desk-section limit-settings" aria-labelledby="export-limits-heading">
    <h2 id="export-limits-heading">导出限制</h2>
    <p class="muted">默认采用花生壳 Drop 的要求。文件大小、站点总大小和文件总数都必须小于对应上限。保存后对新提交的导出任务生效。</p>
    <div v-if="loadError" class="desk-alert row" role="alert">{{ loadError }} <button class="btn btn-sm" @click="load">重试</button></div>
    <p v-else-if="!draft" class="muted" role="status">正在读取导出设置…</p>
    <template v-else>
      <div v-for="field in fields" :key="field.key" class="limit-field">
        <label :for="field.key">{{ field.label }}</label>
        <div class="row">
          <input :id="field.key" v-model.number="draft[field.key]" class="input" type="number" :min="field.key === 'fileCountLimit' ? 2 : 1" step="1" required :aria-describedby="`${field.key}-description`" />
          <span>{{ field.key === 'fileCountLimit' ? '个' : 'MiB' }}</span>
        </div>
        <small :id="`${field.key}-description`" class="muted">{{ field.description }}默认小于 {{ saved?.defaults[field.key] }} {{ field.key === 'fileCountLimit' ? '个' : 'MiB' }}。</small>
      </div>
      <div><button class="btn btn-sm" @click="reset">恢复默认值</button></div>
    </template>
  </section>
</template>

<style scoped>
.limit-settings { display: grid; gap: 12px; }
.limit-settings h2, .limit-settings p { margin: 0; }
.limit-field { display: grid; gap: 4px; }
.limit-field input { width: 130px; }
</style>
