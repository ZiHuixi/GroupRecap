<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { fetchExportLimits, saveExportLimits, type ExportLimits } from '../api/settings'

const fields = [
  { key: 'fileLimitMb', label: '站点单文件上限', description: '解压后，每个网页或资源文件的大小。' },
  { key: 'totalLimitMb', label: '站点总大小上限', description: '解压后的全部文件大小之和。' },
  { key: 'zipLimitMb', label: '本地 ZIP 上限', description: '保存到本机的压缩包大小。' },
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
  if (fields.some(({ key }) => !Number.isInteger(limits[key]) || limits[key] < 1 || !Number.isSafeInteger(limits[key] * (1024 * 1024)))) {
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
    <h2 id="export-limits-heading">导出大小上限</h2>
    <p class="muted">默认采用花生壳 Drop 的大小要求：文件和站点总大小必须小于对应上限。保存后，新提交的导出使用以下设置。</p>
    <div v-if="loadError" class="desk-alert row" role="alert">{{ loadError }} <button class="btn btn-sm" @click="load">重试</button></div>
    <p v-else-if="!draft" class="muted" role="status">正在读取导出设置…</p>
    <template v-else>
      <div v-for="field in fields" :key="field.key" class="limit-field">
        <label :for="field.key">{{ field.label }}</label>
        <div class="row">
          <input :id="field.key" v-model.number="draft[field.key]" class="input" type="number" min="1" step="1" required :aria-describedby="`${field.key}-description`" />
          <span>MiB</span>
        </div>
        <small :id="`${field.key}-description`" class="muted">{{ field.description }}默认 {{ saved?.defaults[field.key] }} MiB。</small>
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
