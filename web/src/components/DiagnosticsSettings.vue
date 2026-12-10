<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { requestJSON } from '../api/http'
import { readDiagnostic, serializeDiagnostic, sessionDiagnostics, stages, type Diagnostic } from '../lib/diagnostics'
import DiagnosticCard from './DiagnosticCard.vue'

const route = useRoute()
const stored = ref<Diagnostic[]>([])
const chosen = ref('')
const lookup = ref('')
const error = ref('')
const loading = ref(false)
const finding = ref(false)
const rows = computed(() => Array.from(new Map([...sessionDiagnostics.value, ...stored.value]
  .map(row => [row.id, row])).values()).sort((a, b) => (b.createdAt || 0) - (a.createdAt || 0)))
const selected = computed(() => rows.value.find(row => row.id === chosen.value))

async function refresh() {
  if (loading.value) return
  error.value = ''
  loading.value = true
  try {
    const data = await requestJSON<{ diagnostics: unknown[] }>('/diagnostics', { signal: AbortSignal.timeout(6000) }, false)
    stored.value = data.diagnostics.map(readDiagnostic).filter((row): row is Diagnostic => !!row)
  } catch {
    stored.value = []
    error.value = '暂时无法读取本机诊断。当前页面收到的记录仍可预览和下载。'
  } finally {
    loading.value = false
  }
}

async function select(id: unknown) {
  chosen.value = typeof id === 'string' && /^[a-f0-9]{32}$/.test(id) ? id : ''
  const current = chosen.value
  finding.value = false
  if (!current || selected.value) return
  finding.value = true
  try {
    const data = await requestJSON<unknown>(`/diagnostics/${current}`, { signal: AbortSignal.timeout(6000) }, false)
    const value = readDiagnostic(data)
    if (value) stored.value = [value, ...stored.value]
  } catch { /* The empty selection explains expiry or unavailability. */ }
  finally { if (chosen.value === current) finding.value = false }
}

function download(value: Diagnostic) {
  const url = URL.createObjectURL(new Blob([serializeDiagnostic(value)], { type: 'application/json' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `diagnostic-${value.id}.json`
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

watch(() => route.query.diagnostic, id => { void select(id) }, { immediate: true })
void refresh()
</script>

<template>
  <section class="desk-section">
    <h2>诊断与反馈</h2>
    <p class="muted">预览后可复制或下载一份脱敏诊断，由你决定是否分享。本机诊断最多保留 14 天。</p>
    <div class="desk-actions">
      <button class="btn btn-sm" type="button" :disabled="loading" @click="refresh">刷新记录</button>
    </div>
    <form class="field" @submit.prevent="select(lookup.trim().toLowerCase())">
      <label for="diagnostic-lookup">按诊断编号查找</label>
      <input id="diagnostic-lookup" v-model="lookup" class="input" type="text" spellcheck="false" autocomplete="off">
      <div><button class="btn btn-sm" type="submit" :disabled="finding || !/^[a-f0-9]{32}$/i.test(lookup.trim())">查找</button></div>
    </form>
    <p v-if="error" class="desk-alert" role="status">{{ error }}</p>
    <div v-if="rows.length" class="field">
      <label for="diagnostic-select">近期故障</label>
      <select id="diagnostic-select" :value="chosen" class="input" @change="select(($event.target as HTMLSelectElement).value)">
        <option value="">选择诊断</option>
        <option v-if="chosen && !selected" :value="chosen">{{ chosen }}</option>
        <option v-for="row in rows" :key="row.id" :value="row.id">
          {{ row.createdAt ? new Date(row.createdAt * 1000).toLocaleString('zh-CN') : '' }}
          · {{ stages[row.stage] || row.stage }} · {{ row.message }} · {{ row.id.slice(0, 8) }}
        </option>
      </select>
    </div>
    <DiagnosticCard v-if="selected" :diagnostic="selected" preview>
      <button class="btn btn-sm" type="button" @click="download(selected)">下载诊断</button>
    </DiagnosticCard>
    <p v-else-if="finding" class="muted" role="status">正在查找诊断记录…</p>
    <p v-else-if="chosen && !loading" class="muted">找不到该编号。记录可能已过期或本机未保存。</p>
    <p v-else-if="!rows.length && !loading && !error" class="muted">暂无近期故障。</p>
  </section>
</template>
