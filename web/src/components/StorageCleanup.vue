<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { cleanStorage, type CleanupItem, type CleanupKey, type CleanupResult } from '../api/settings'
import { bytes, num } from '../lib/format'

const props = defineProps<{ items: CleanupItem[]; loading: boolean }>()
const emit = defineEmits<{ busy: [pending: boolean]; cleaned: [] }>()
const details: Record<CleanupKey, { label: string; description: string }> = {
  avatars: { label: '头像缓存', description: '下次使用时重新获取。' },
  jieba: { label: '分词缓存', description: '下次分词时重新生成。' },
  workerTemp: { label: '分析临时文件', description: '有分析进程运行时跳过。' },
  derived: { label: '分析中间数据', description: '下次分析需要重新计算，可能耗时更久。' },
  chatMedia: { label: '聊天媒体缓存', description: '下次需要时重新获取。部分过期图片可能无法重新下载。' },
  rotatedLogs: { label: '历史运行日志', description: '清理已轮转的诊断日志。' },
}

const keys = ref<CleanupKey[]>([])
const pending = ref(false)
const error = ref('')
const result = ref<CleanupResult>()
const confirmation = ref<HTMLDialogElement>()
const heading = ref<HTMLElement>()
const trigger = ref<HTMLButtonElement>()
const available = computed(() => props.items.filter(item => item.files > 0))
const totalBytes = computed(() => available.value.reduce((sum, item) => sum + item.bytes, 0))
const selected = computed(() => available.value.filter(item => keys.value.includes(item.key)))
const selectedBytes = computed(() => selected.value.reduce((sum, item) => sum + item.bytes, 0))
const issues = computed(() => result.value?.rows.filter(row => row.busy || row.errors) ?? [])

watch(available, (items, previous) => {
  const known = new Set(previous?.map(item => item.key))
  keys.value = items.filter(item => keys.value.includes(item.key) || (item.recommended && !known.has(item.key)))
    .map(item => item.key)
}, { immediate: true })

function chooseRecommended() {
  keys.value = available.value.filter(item => item.recommended).map(item => item.key)
}

function openConfirmation() {
  if (!selected.value.length || pending.value || props.loading) return
  error.value = ''
  confirmation.value?.showModal()
}

function closeConfirmation() {
  if (pending.value) return
  confirmation.value?.close()
  trigger.value?.focus()
}

async function confirmCleanup() {
  if (pending.value || !selected.value.length || props.loading) return
  pending.value = true
  emit('busy', true)
  error.value = ''
  try {
    result.value = await cleanStorage(selected.value.map(item => item.key))
    confirmation.value?.close()
    heading.value?.focus()
    emit('cleaned')
  } catch (cause) {
    error.value = (cause as Error).message
  } finally {
    pending.value = false
    emit('busy', false)
  }
}
</script>

<template>
  <section class="storage-cleanup" aria-labelledby="cleanup-heading">
    <div class="cleanup-header">
      <div>
        <h3 id="cleanup-heading" ref="heading" tabindex="-1">清理本机存储</h3>
        <p class="muted">聊天记录、已保存的报告及素材、导出文件和设置都会保留。</p>
      </div>
      <span class="num muted">可清理 {{ bytes(totalBytes) }}</span>
    </div>
    <p v-if="!available.length" class="cleanup-empty muted">暂无可清理文件。</p>
    <template v-else>
      <div class="cleanup-select">
        <button class="btn btn-sm" type="button" :disabled="pending || loading || !available.some(item => item.recommended)" @click="chooseRecommended">选择推荐项</button>
        <button class="btn btn-sm" type="button" :disabled="pending || loading || !selected.length" @click="keys = []">取消选择</button>
      </div>
      <fieldset class="cleanup-items" aria-label="可清理项目" :disabled="pending || loading">
        <label v-for="item in available" :key="item.key" class="cleanup-item">
          <input v-model="keys" type="checkbox" :value="item.key" :aria-label="details[item.key].label" :aria-describedby="'cleanup-item-' + item.key">
          <span><strong>{{ details[item.key].label }}</strong><small :id="'cleanup-item-' + item.key" class="muted">{{ details[item.key].description }}</small></span>
          <span class="num">{{ bytes(item.bytes) }}<small class="muted">{{ num(item.files) }} 个文件</small></span>
        </label>
      </fieldset>
      <div class="cleanup-footer">
        <span class="muted">已选 {{ selected.length }} 项 · 预计释放 {{ bytes(selectedBytes) }}</span>
        <button ref="trigger" class="btn btn-primary" type="button" :disabled="pending || loading || !selected.length" @click="openConfirmation">清理所选</button>
      </div>
    </template>
    <div v-if="result" class="cleanup-result" role="status">
      <strong v-if="result.removedFiles">已清理 {{ num(result.removedFiles) }} 个文件，释放 {{ bytes(result.reclaimedBytes) }}。</strong>
      <strong v-else-if="issues.length">本次未释放空间。</strong>
      <strong v-else>所选项目已没有可清理文件。</strong>
      <ul v-if="issues.length" class="muted">
        <li v-for="row in issues" :key="row.key">
          {{ details[row.key].label }}<template v-if="row.busy">正在使用，任务结束后可重试。</template>
          <template v-else>有 {{ num(row.errors) }} 处未能清理，可检查文件是否被占用后重试。</template>
        </li>
      </ul>
    </div>
    <Teleport to="body">
      <dialog ref="confirmation" class="cleanup-dialog" aria-labelledby="cleanup-confirm-heading" aria-describedby="cleanup-confirm-description" @cancel.prevent="closeConfirmation">
        <form @submit.prevent="confirmCleanup">
          <h2 id="cleanup-confirm-heading">清理所选文件？</h2>
          <p id="cleanup-confirm-description" class="muted">这些文件将从磁盘删除，预计释放 {{ bytes(selectedBytes) }}。</p>
          <ul>
            <li v-for="item in selected" :key="item.key">
              <strong>{{ details[item.key].label }}</strong> · {{ bytes(item.bytes) }}
              <small class="muted">{{ details[item.key].description }}</small>
            </li>
          </ul>
          <p v-if="error" class="desk-alert" role="alert">{{ error }}</p>
          <div class="confirm-actions">
            <button class="btn" type="button" autofocus :disabled="pending" @click="closeConfirmation">取消</button>
            <button class="btn confirm-cleanup" type="submit" :disabled="pending">{{ pending ? '正在清理…' : '确认清理' }}</button>
          </div>
        </form>
      </dialog>
    </Teleport>
  </section>
</template>

<style scoped>
.storage-cleanup { display: grid; gap: 12px; border: 1px solid var(--border); border-radius: var(--radius); padding: 16px; }
.cleanup-header, .cleanup-footer { display: flex; justify-content: space-between; align-items: center; gap: 8px 16px; flex-wrap: wrap; }
.cleanup-header h3, .cleanup-header p, .cleanup-empty, .cleanup-result ul { margin: 0; }
.cleanup-header p { margin-top: 4px; }
.cleanup-select { display: flex; flex-wrap: wrap; gap: 8px; }
.cleanup-items { border: 0; padding: 0; margin: 0; min-width: 0; }
.cleanup-item { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; align-items: start; gap: 10px; padding: 10px 0; border-bottom: 1px solid var(--border); cursor: pointer; }
.cleanup-item:first-child { border-top: 1px solid var(--border); }
.cleanup-item input { accent-color: var(--accent); margin: 3px 0 0; inline-size: 16px; block-size: 16px; }
.cleanup-item small, .cleanup-dialog li small { display: block; margin-top: 2px; }
.cleanup-item .num { text-align: right; white-space: nowrap; }
.cleanup-result { background: var(--panel-2); border-radius: var(--radius-sm); padding: 10px 12px; overflow-wrap: anywhere; }
.cleanup-result ul { padding-left: 20px; margin-top: 4px; }
.cleanup-dialog { width: min(460px, calc(100vw - 32px)); max-height: calc(100dvh - 32px); padding: 0; background: var(--panel); color: var(--fg); border: 1px solid var(--border); border-radius: var(--radius); box-shadow: var(--shadow); }
.cleanup-dialog::backdrop { background: var(--veil); }
.cleanup-dialog form { display: grid; gap: 12px; padding: 24px; }
.cleanup-dialog ul { margin: 0; padding-left: 20px; display: grid; gap: 8px; }
.cleanup-dialog h2, .cleanup-dialog p { margin: 0; }
.confirm-actions { display: flex; justify-content: flex-end; gap: 8px; }
.confirm-cleanup { background: var(--danger); border-color: var(--danger); color: #fff; }
.confirm-cleanup:hover:not(:disabled) { background: color-mix(in srgb, var(--danger) 88%, #000); }
</style>
