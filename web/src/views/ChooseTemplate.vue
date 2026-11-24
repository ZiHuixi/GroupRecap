<script setup lang="ts">
import WorkspaceIcon from '../components/WorkspaceIcon.vue'
import { computed, onMounted, ref } from 'vue'
import { onBeforeRouteLeave, useRouter } from 'vue-router'
import { fetchAnalysisPlan, saveAnalysisPlan } from '../api/plans'
import { fetchTemplates, type TemplateInfo } from '../api/templates'
import { emptyPlan } from '../lib/plan'
import type { Plan } from '../types'

const { id } = defineProps<{ id: string }>()
const router = useRouter()
const templates = ref<TemplateInfo[]>([])
const fallback = ref('')
const selected = ref('')
const saved = ref<Plan | null>(null)
const loading = ref(true)
const saving = ref(false)
const error = ref('')
const saveError = ref('')
const failedImages = ref<string[]>([])
const template = computed(() => templates.value.find(row => row.id === selected.value))
const missingTheme = computed(() => saved.value && !templates.value.some(row => row.id === saved.value?.theme) ? saved.value.theme : '')

async function load() {
  loading.value = true
  error.value = ''
  failedImages.value = []
  try {
    const [list, stored] = await Promise.all([fetchTemplates(), fetchAnalysisPlan(id)])
    templates.value = list.templates
    fallback.value = list.fallback
    saved.value = stored.plan
    selected.value = [stored.plan?.theme, list.fallback, list.templates[0]?.id].find(wanted => list.templates.some(row => row.id === wanted)) || ''
  } catch (err) { error.value = err instanceof Error ? err.message : String(err) }
  finally { loading.value = false }
}

async function choose() {
  if (saving.value || !selected.value) return
  const plan = emptyPlan(selected.value)
  if (saved.value?.theme && saved.value.theme !== selected.value && !window.confirm('更换模板会重置群聊与个人版式，以及版式上已采用的文案。统计数据不会变化。确定更换？')) return
  saving.value = true
  saveError.value = ''
  try {
    if (saved.value?.theme !== selected.value) {
      await saveAnalysisPlan(id, plan)
      saved.value = plan
    }
  } catch (err) { saveError.value = err instanceof Error ? err.message : String(err) }
  finally { saving.value = false }
  if (!saveError.value) await router.push({ name: 'editor', params: { id } })
}

onBeforeRouteLeave(() => !saving.value)
onMounted(load)
</script>

<template>
  <section class="desk-page">
    <header class="desk-heading"><div class="desk-title"><span class="desk-glyph"><WorkspaceIcon name="theme" :size="22" /></span><h1>选模板</h1></div></header>
    <div v-if="!loading && !error && missingTheme" class="desk-alert row" role="status">
      原模板「{{ missingTheme }}」当前不可用。恢复模板后可重新读取，或选择其他模板。
      <button class="btn btn-sm" @click="load">重新读取</button>
    </div>
    <p v-if="loading" class="desk-state" role="status">正在读取模板…</p>
    <div v-else-if="error" class="desk-alert row" role="alert">{{ error }} <button class="btn btn-sm" @click="load">重试</button></div>
    <div v-else-if="!templates.length" class="empty" role="status">没有可用模板 <button class="btn btn-sm" @click="load">重新读取</button></div>
    <template v-else>
      <section class="template-grid" aria-label="可用模板">
        <label v-for="item in templates" :key="item.id" class="template-card" :class="{ selected: item.id === selected }">
          <span class="template-cover" :style="{ '--template-ink': item.accent || 'var(--accent)' }">
            <img v-if="item.previewUrl && !failedImages.includes(item.id)" :src="item.previewUrl" alt="" loading="lazy" decoding="async" @error="failedImages.push(item.id)" />
            <span v-else>暂无预览图</span>
          </span>
          <span class="template-details">
            <span class="template-name"><strong>{{ item.name }}</strong><span v-if="item.id === fallback" class="pill">默认</span></span>
            <input v-model="selected" type="radio" name="template" :value="item.id" :aria-label="item.name" :disabled="saving" />
            <small v-if="item.tagline" class="muted">{{ item.tagline }}</small>
            <small class="muted num">{{ item.scenes }} 屏 · {{ item.modules }} 个内容模块</small>
          </span>
        </label>
      </section>
      <p v-if="saveError" class="desk-alert" role="alert">{{ saveError }}</p>
      <div class="template-actions">
        <button class="btn btn-primary" :disabled="saving || !template" @click="choose">{{ saving ? '正在保存…' : '使用此模板，进入编辑' }}</button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.template-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 272px)); gap: 18px; }
.template-card {
  display: flex; flex-direction: column; overflow: hidden;
  border: 1px solid var(--border); border-radius: var(--radius); background: var(--panel); cursor: pointer;
}
.template-card:hover, .template-card.selected { border-color: var(--accent); }
.template-card:focus-within { outline: 2px solid var(--accent); outline-offset: 2px; }
.template-cover {
  display: grid; place-items: center; height: 242px; padding: 14px;
  color: var(--muted); background: color-mix(in srgb, var(--template-ink) 9%, var(--panel));
}
.template-cover img { height: 100%; max-width: 100%; object-fit: contain; border-radius: 7px; box-shadow: 0 4px 14px #19191d24; }
.template-details { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 6px 8px; padding: 14px; flex: 1; }
.template-card.selected .template-details { background: var(--accent-soft); }
.template-name { display: flex; align-items: center; gap: 7px; }
.template-details input { margin: 0; }
.template-details small { grid-column: 1 / -1; }
.template-actions { display: flex; }
</style>
