<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { requestJSON } from '../api/http'

type Change = { word: string; before: number | null; after: number | null; delta: number | null; rules: number[] }
type Comparison = { scope: string[]; rules: string[]; rows: Change[] }
const props = defineProps<{ id: string; disabled: boolean }>()
const dialog = ref<HTMLDialogElement>()
const data = ref<Comparison>()
const error = ref('')
const query = ref('')
const category = ref('全部')
const page = ref(0)
const size = 30
const categories = ['全部', '新收录', '不再收录', '次数变化']
const group = (row: Change) => row.before === null ? '新收录' : row.after === null ? '不再收录' : '次数变化'
const matches = computed(() => {
  const term = query.value.trim().toLowerCase()
  return data.value?.rows.filter(row => row.word.toLowerCase().includes(term)) ?? []
})
const filtered = computed(() => category.value === '全部' ? matches.value : matches.value.filter(row => group(row) === category.value))
watch([category, query], () => { page.value = 0 })
let pending: AbortController | undefined
onBeforeUnmount(() => pending?.abort())

async function open() {
  dialog.value?.showModal()
  pending?.abort()
  const controller = pending = new AbortController()
  error.value = ''
  data.value = undefined
  page.value = 0
  try {
    const result = await requestJSON<Comparison>('/analysis/' + encodeURIComponent(props.id) + '/text-review/word-changes', { signal: controller.signal })
    if (!controller.signal.aborted) data.value = result
  } catch (reason) {
    if (!controller.signal.aborted) error.value = reason instanceof Error ? reason.message : '读取对照失败'
  }
}
</script>

<template>
  <button type="button" class="btn btn-sm" :disabled="disabled" @click="open">对照上次词频</button>
  <dialog ref="dialog" aria-label="最终词频对照" @close="pending?.abort()">
    <header>
      <strong>最终词频对照</strong>
      <button type="button" class="btn btn-sm" @click="dialog?.close()">关闭</button>
    </header>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-else-if="!data" role="status">正在读取两份报告…</p>
    <template v-else>
      <p>仅比较上次和本次已生成的结果，不含草稿。「未收录」表示没有可核对的最终词频，不代表 0 次。</p>
      <p v-if="data.scope.length" class="desk-alert">同时改变了{{ data.scope.join('、') }}，差异不能只归因于改词。</p>
      <details v-if="data.rules.length">
        <summary>词语规则变动 · {{ data.rules.length }} 项</summary>
        <div v-for="rule in data.rules" :key="rule">{{ rule }}</div>
      </details>
      <p v-else>词语规则未变化。</p>
      <div class="filters">
        <input v-model="query" type="search" class="input" aria-label="搜索变化的词" placeholder="搜索变化的词" />
        <select v-model="category" class="input" aria-label="变化类型">
          <option v-for="name in categories" :key="name" :value="name">
            {{ name }} ({{ name === '全部' ? matches.length : matches.filter(row => group(row) === name).length }})
          </option>
        </select>
      </div>
      <table v-if="filtered.length">
        <thead><tr><th>词语与相关规则</th><th>上次</th><th>本次</th><th>变化</th></tr></thead>
        <tbody>
          <tr v-for="row in filtered.slice(page * size, (page + 1) * size)" :key="row.word">
            <td>{{ row.word }}<small v-for="index in row.rules" :key="index">{{ data.rules[index] }}</small></td>
            <td>{{ row.before ?? '未收录' }}</td><td>{{ row.after ?? '未收录' }}</td>
            <td>{{ row.delta === null ? group(row) : (row.delta > 0 ? '+' : '') + row.delta }}</td>
          </tr>
        </tbody>
      </table>
      <p v-else>{{ data.rows.length ? '没有符合条件的词语。' : '两次收录的最终词频一致。' }}</p>
      <footer v-if="filtered.length > size">
        <button class="btn btn-sm" :disabled="!page" @click="page--">上一页</button>
        {{ page + 1 }} / {{ Math.ceil(filtered.length / size) }}
        <button class="btn btn-sm" :disabled="(page + 1) * size >= filtered.length" @click="page++">下一页</button>
      </footer>
    </template>
  </dialog>
</template>

<style scoped>
dialog { width: min(700px, 94vw); max-height: 85vh; padding: 0 18px 16px; background: var(--panel); color: var(--fg); border: 1px solid var(--border); border-radius: var(--radius); font-size: 14px; overflow-wrap: anywhere; }
dialog::backdrop { background: rgb(0 0 0 / 40%); }
header, footer, .filters { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 12px 0; }
header, footer { position: sticky; background: var(--panel); }
header { top: 0; font-size: 17px; }
footer { bottom: 0; }
summary { cursor: pointer; }
details { max-height: 10em; overflow: auto; }
.filters > * { min-width: 0; flex: 1; }
table { width: 100%; table-layout: fixed; border-collapse: collapse; font-variant-numeric: tabular-nums; }
th, td { text-align: right; border-bottom: 1px solid var(--border); padding: 9px 0; }
th:first-child, td:first-child { text-align: left; width: 42%; padding-right: 8px; }
small { display: block; opacity: .8; }
</style>
