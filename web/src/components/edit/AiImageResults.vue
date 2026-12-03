<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { fetchCopyJobImages, saveCopyJobImage, type CopyJob, type ImageResult } from '../../api/ai'
import { API_BASE } from '../../api/http'

const props = defineProps<{ job: CopyJob; canRedo: boolean; redoImage: (index: number, feedback?: string) => Promise<void> }>()
const emit = defineEmits<{ editing: [boolean] }>()
const rows = ref<ImageResult[]>()
const error = ref('')
const retry = ref(0)
const missingThumbnails = ref(new Set<number>())
const editor = ref<{ index: number; mode: 'edit' | 'feedback'; text: string }>()
const saving = ref(false)
const actionError = ref<{ index: number; message: string }>()
const busy = computed(() => saving.value || !!editor.value)
watch(busy, value => emit('editing', value), { flush: 'sync' })
const labels: Record<ImageResult['status'], string> = {
  cached: '复用缓存', success: '本次识别', queued: '待识别', running: '正在识别',
  failed: '识图失败', skipped: '已跳过', uncertain: '结果未知', unavailable: '结果不可用',
}

watch([
  () => props.job.id,
  () => props.job.status,
  () => props.job.imageCompleted,
  () => props.job.failedImages,
  () => props.job.needsImageReview ? props.job.revision : 0,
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

function openEditor(row: ImageResult, mode: 'edit' | 'feedback') {
  actionError.value = undefined
  editor.value = { index: row.index, mode, text: mode === 'edit' ? row.description ?? '' : '' }
}

async function submit(index: number, action: 'edit' | 'restore' | 'redo', description?: string) {
  saving.value = true
  actionError.value = undefined
  try {
    if (action === 'redo') await props.redoImage(index, description)
    else await saveCopyJobImage(props.job.id, index, action, description)
    editor.value = undefined
    retry.value++
  } catch (cause) {
    actionError.value = { index, message: cause instanceof Error ? cause.message : String(cause) }
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <section class="image-results" aria-label="识图结果">
    <p class="result-note">缩略图与送给模型的图片一致，动图仅展示首帧。</p>
    <p v-if="job.needsImageReview" class="result-note">可以直接修改描述，也可以重新识图。每次重做会调用一次识图模型。</p>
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
          <small class="result-status">{{ row.status === 'success' || row.status === 'cached'
            ? (row.review === 'edited' ? '已人工修改' : row.review === 'redone' ? '已重新识图' : labels[row.status])
            : labels[row.status] }}</small>
          <p v-if="row.description">{{ row.description }}</p>
          <p v-if="row.error" class="result-error">{{ row.error }}</p>
          <p v-if="row.redoError" class="result-error">重做失败，已保留上次描述。{{ row.redoError }}</p>
          <p v-if="actionError?.index === row.index" class="result-error" role="alert">{{ actionError.message }}</p>
          <template v-if="job.needsImageReview && row.description">
            <form v-if="editor?.index === row.index" class="result-editor" @submit.prevent="submit(row.index, editor.mode === 'edit' ? 'edit' : 'redo', editor.text)">
              <div v-if="editor.mode === 'feedback' && row.originalDescription">
                <small class="result-status">首次识图结果</small>
                <p>{{ row.originalDescription }}</p>
              </div>
              <label>
                {{ editor.mode === 'edit' ? '识图描述' : '给模型的修改意见' }}
                <textarea v-model="editor.text" class="input" rows="3" :maxlength="editor.mode === 'edit' ? 180 : 500" :disabled="saving" />
              </label>
              <div class="result-actions">
                <button type="submit" class="btn btn-sm btn-primary" :disabled="saving || !editor.text.trim()">{{ editor.mode === 'edit' ? '保存描述' : '发送意见并重做' }}</button>
                <button type="button" class="btn btn-sm" :disabled="saving" @click="editor = undefined">取消</button>
              </div>
            </form>
            <div v-else class="result-actions">
              <button type="button" class="btn btn-sm btn-ghost" :disabled="busy" @click="openEditor(row, 'edit')">修改描述</button>
              <button type="button" class="btn btn-sm btn-ghost" :disabled="busy || !canRedo" @click="submit(row.index, 'redo')">打回重做</button>
              <button type="button" class="btn btn-sm btn-ghost" :disabled="busy || !canRedo" @click="openEditor(row, 'feedback')">补充意见重做</button>
              <button v-if="row.review" type="button" class="btn btn-sm btn-ghost" :disabled="busy" @click="submit(row.index, 'restore')">恢复首次结果</button>
            </div>
          </template>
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
.result-actions { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px; }
.result-editor { display: grid; gap: 4px; margin-top: 6px; }
.result-editor label { display: grid; gap: 3px; font-size: var(--text-sm); }
.result-editor textarea { width: 100%; resize: vertical; }
.result-thumbnail { display: grid; place-items: center; width: 62px; height: 62px; border-radius: var(--radius-sm); background: var(--panel-2); color: var(--muted); font-size: var(--text-xs); text-align: center; }
.result-thumbnail img { width: 100%; height: 100%; object-fit: contain; border-radius: inherit; }
</style>
