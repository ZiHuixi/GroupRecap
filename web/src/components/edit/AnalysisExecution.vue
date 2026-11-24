<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { fetchAnalysisExecution, saveAnalysisExecution, type AnalysisExecution } from '../../api/settings'

const workers = ref<AnalysisExecution['maxWorkers']>(2)
const memoryGiB = ref<AnalysisExecution['maxMemoryGiB']>(3)
const ready = ref(false)
const busy = ref(false)
const loadError = ref('')
const saved = ref<AnalysisExecution>()
const dirty = computed(() => ready.value && (workers.value !== saved.value?.maxWorkers || memoryGiB.value !== saved.value?.maxMemoryGiB))
async function load() {
  loadError.value = ''
  try {
    saved.value = await fetchAnalysisExecution()
    workers.value = saved.value.maxWorkers
    memoryGiB.value = saved.value.maxMemoryGiB
    ready.value = true
  } catch (error) { loadError.value = (error as Error).message }
}
onMounted(load)
async function save() {
  if (!dirty.value) return
  busy.value = true
  try {
    saved.value = await saveAnalysisExecution({ maxWorkers: workers.value, maxMemoryGiB: memoryGiB.value })
    workers.value = saved.value.maxWorkers
    memoryGiB.value = saved.value.maxMemoryGiB
  } finally { busy.value = false }
}
defineExpose({ dirty, save })
</script>

<template>
  <article class="card card-lg execution-settings">
    <h2>分析性能</h2>
    <p class="muted">选择分析时可使用的计算进程数。默认 2 个；需要同时处理其他工作时可选 1 个，性能较好的电脑可选 4 个或 8 个。</p>
    <label for="analysis-workers">计算进程上限</label>
    <div class="execution-actions">
      <select id="analysis-workers" v-model.number="workers" class="input" :disabled="!ready || busy">
        <option :value="1">1 个 · 单进程</option>
        <option :value="2">2 个 · 默认</option>
        <option :value="4">4 个 · 更多 CPU</option>
        <option :value="8">8 个 · 充分使用多核 CPU</option>
      </select>
    </div>
    <label for="analysis-memory">工作内存上限</label>
    <div class="execution-actions">
      <select id="analysis-memory" v-model.number="memoryGiB" class="input" :disabled="!ready || busy">
        <option :value="3">3 GiB · 默认</option>
        <option :value="4">4 GiB · 更多并行空间</option>
        <option :value="6">6 GiB · 需要充足可用内存</option>
      </select>
    </div>
    <p class="muted">大数据集的文本、消息、关系等独立分析阶段可同时计算；依赖同一结果的阶段会等待它完成。系统根据 CPU 数量和工作内存预算安排并行计算，所有分析进程共用上述内存上限。</p>
    <p class="muted">提高上限可能让更多阶段同时运行。请选择电脑可承担的预算，为系统、QQ、NapCat 和其他应用保留内存；可用内存不足时，磁盘换页反而会降低速度。上限不会预先占用对应内存，也不保证缩短每个计算阶段。</p>
    <p class="muted">此设置保存在本机程序的数据目录，下一次排队时生效。统计结果与原文证据保持一致，已有分析缓存仍可复用。</p>
    <div v-if="loadError" class="desk-alert row" role="alert">{{ loadError }} <button class="btn btn-sm" @click="load">重试</button></div>
  </article>
</template>

<style scoped>
.execution-settings{display:grid;gap:12px}.execution-settings h2{font-size:18px;margin:0}.execution-settings p{font-size:13px;line-height:1.7;margin:0}.execution-actions{display:flex;gap:10px;align-items:center}.execution-actions select{max-width:260px}
</style>
