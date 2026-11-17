<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { fetchAnalysisExecution, saveAnalysisExecution, type AnalysisExecution } from '../../api/settings'

const workers = ref<AnalysisExecution['maxWorkers']>(2)
const ready = ref(false)
const busy = ref(false)
const message = ref('')
onMounted(async () => {
  try {
    workers.value = (await fetchAnalysisExecution()).maxWorkers
    ready.value = true
  } catch (error) { message.value = String(error) }
})
async function save() {
  busy.value = true
  try {
    workers.value = (await saveAnalysisExecution(workers.value)).maxWorkers
    message.value = '已保存，从下一个分析任务开始生效。'
  } catch (error) { message.value = String(error) }
  finally { busy.value = false }
}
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
      <button class="btn btn-sm" :disabled="!ready || busy" @click="save">{{ busy ? '正在保存…' : '保存' }}</button>
    </div>
    <p class="muted">大数据集的文本、消息、关系等独立分析阶段可同时计算；依赖同一结果的阶段会等待它完成。系统会根据 CPU 数量和数据规模减少进程数，整个分析任务共用 3 GiB 工作内存预算。</p>
    <p class="muted">此设置保存在本机程序的数据目录，下一次排队时生效。统计结果与原文证据保持一致，已有分析缓存仍可复用。</p>
    <p v-if="message" role="status">{{ message }}</p>
  </article>
</template>

<style scoped>
.execution-settings{display:grid;gap:12px}.execution-settings h2{font-size:18px;margin:0}.execution-settings p{font-size:13px;line-height:1.7;margin:0}.execution-actions{display:flex;gap:10px;align-items:center}.execution-actions select{max-width:260px}
</style>
