<script setup lang="ts">
import { ref, watch } from 'vue'
import { fetchCopyJobImages, type CopyJob, type ImageResult } from '../../api/ai'
import { API_BASE } from '../../api/http'

const props = defineProps<{ job: CopyJob }>()
const rows = ref<ImageResult[]>()
const error = ref('')
const retry = ref(0)
const missingThumbnails = ref(new Set<number>())
const labels: Record<ImageResult['status'], string> = {
  cached: '复用缓存', success: '本次识别', queued: '待识别', running: '正在识别',
  failed: '识图失败', skipped: '已跳过', uncertain: '结果未知', unavailable: '结果不可用',
}

watch([
  () => props.job.id,
  () => props.job.status,
  () => props.job.imageCompleted,
  () => props.job.failedImages,
  () => props.job.eta?.phase === 'image' ? props.job.activeRequests : 0,
  retry,
], async ([id], _, onCleanup) => {
  const controller = new AbortController()
  onCleanup(() => controller.abort())
  error.value = ''
  try {
    const result = await fetchCopyJobImages(id, controller.signal)
    if (!controller.signal.aborted) rows.value = result.images
  } catch (cause) {
    if (!controller.signal.aborted) error.value = cause instanceof Error ? cause.message : String(cause)
  }
}, { immediate: true })

function thumbnailUrl(index: number) {
  return `${API_BASE}/ai/jobs/${encodeURIComponent(props.job.id)}/images/${index}/thumbnail`
}
</script>

<template>
  <section class="image-results" aria-label="识图结果">
    <p class="result-note">缩略图与送给模型的图片一致，动图仅展示首帧。</p>
    <p v-if="job.images.missing || job.images.omitted" class="result-note">
      <span v-if="job.images.missing">{{ job.images.missing }} 张素材缺失</span>
      <span v-if="job.images.missing && job.images.omitted"> · </span>
      <span v-if="job.images.omitted">{{ job.images.omitted }} 张超出识图上限</span>
    </p>
    <div v-if="error" class="result-error" role="alert">
      <span>读取识图结果失败。{{ error }}</span>
      <button type="button" class="btn btn-sm" @click="retry++">重新读取</button>
    </div>
    <p v-else-if="!rows" class="result-note" role="status">正在读取识图结果…</p>
    <p v-else-if="!rows.length" class="result-note">本次没有可查看的图片。</p>
    <ul v-if="rows?.length" class="result-list">
      <li v-for="row in rows" :key="row.index" class="image-result">
        <div class="result-thumbnail">
          <span v-if="missingThumbnails.has(row.index)">缩略图缺失</span>
          <img v-else :src="thumbnailUrl(row.index)" alt="识图缩略图" loading="lazy" @error="missingThumbnails.add(row.index)">
        </div>
        <div>
          <small class="result-status">{{ labels[row.status] }}</small>
          <p v-if="row.description">{{ row.description }}</p>
          <p v-else-if="row.error" class="result-error">{{ row.error }}</p>
        </div>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.image-results { display: grid; gap: 5px; min-width: 0; }
.result-note, .result-status { color: var(--muted); font-size: var(--text-xs); }
.result-error { color: var(--danger); overflow-wrap: anywhere; }
.result-list { display: grid; padding: 0; margin: 0; list-style: none; }
.image-result { display: grid; grid-template-columns: 62px minmax(0, 1fr); gap: 10px; align-items: center; padding: 8px 0; border-top: 1px solid var(--border); }
.image-result p { font-size: var(--text-sm); line-height: 1.5; overflow-wrap: anywhere; }
.result-thumbnail { display: grid; place-items: center; width: 62px; height: 62px; border-radius: var(--radius-sm); background: var(--panel-2); color: var(--muted); font-size: var(--text-xs); text-align: center; }
.result-thumbnail img { width: 100%; height: 100%; object-fit: contain; border-radius: inherit; }
</style>
