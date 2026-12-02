<script setup lang="ts">
import WorkspaceIcon from '../components/WorkspaceIcon.vue'
import { computed, onMounted, ref } from 'vue'
import { onBeforeRouteLeave, useRouter } from 'vue-router'
import { fetchPlanTemplate, saveAnalysisPlan } from '../api/plans'
import { fetchTemplates, type TemplateInfo } from '../api/templates'
import { emptyPlan } from '../lib/plan'

const { id } = defineProps<{ id: string }>()
const router = useRouter()
const templates = ref<TemplateInfo[]>([])
const fallback = ref('')
const currentTheme = ref<string | null>(null)
const requestedTheme = ref('')
const loadingTemplates = ref(true)
const loadingPlan = ref(true)
const saving = ref(false)
const listError = ref('')
const planError = ref('')
const saveError = ref('')
const failedImages = ref<string[]>([])

const selected = computed({
  get() {
    const preferred = [requestedTheme.value]
    if (!loadingPlan.value && !planError.value) {
      preferred.push(currentTheme.value || '', fallback.value, templates.value[0]?.id || '')
    }
    return preferred.find(theme => templates.value.some(row => row.id === theme)) || ''
  },
  set(theme: string) { requestedTheme.value = theme },
})
const template = computed(() => templates.value.find(row => row.id === selected.value))
const missingTheme = computed(() => !loadingTemplates.value && !listError.value && !loadingPlan.value
  && currentTheme.value && !templates.value.some(row => row.id === currentTheme.value))
const canContinue = computed(() => !!template.value && !loadingPlan.value && !planError.value && !saving.value)

async function loadTemplates() {
  loadingTemplates.value = true
  listError.value = ''
  failedImages.value = []
  try {
    const list = await fetchTemplates()
    templates.value = list.templates
    fallback.value = list.fallback
  } catch (err) {
    listError.value = err instanceof Error ? err.message : String(err)
  } finally {
    loadingTemplates.value = false
  }
}

async function loadPlan() {
  loadingPlan.value = true
  planError.value = ''
  try {
    currentTheme.value = (await fetchPlanTemplate(id)).theme
  } catch (err) {
    planError.value = err instanceof Error ? err.message : String(err)
  } finally {
    loadingPlan.value = false
  }
}

async function choose() {
  if (!canContinue.value) return
  const theme = selected.value
  if (currentTheme.value && currentTheme.value !== theme && !window.confirm('更换模板会重置群聊与个人版式，以及版式上已采用的文案。统计数据不会变化。确定更换？')) return
  saving.value = true
  saveError.value = ''
  try {
    if (currentTheme.value !== theme) {
      await saveAnalysisPlan(id, emptyPlan(theme))
      currentTheme.value = theme
    }
  } catch (err) {
    saveError.value = err instanceof Error ? err.message : String(err)
  } finally {
    saving.value = false
  }
  if (!saveError.value) await router.push({ name: 'editor', params: { id } })
}

onBeforeRouteLeave(() => !saving.value)
onMounted(() => {
  void loadTemplates()
  void loadPlan()
})
</script>

<template>
  <section class="desk-page template-page">
    <header class="desk-heading">
      <div class="desk-title"><span class="desk-glyph"><WorkspaceIcon name="theme" :size="22" /></span><h1>选模板</h1></div>
    </header>
    <div v-if="missingTheme" class="desk-alert row" role="status">
      原模板「{{ currentTheme }}」当前不可用，可恢复后重新读取，或选择其他模板。
      <button class="btn btn-sm" @click="loadTemplates">重新读取</button>
    </div>
    <div v-if="listError" class="desk-alert row" role="alert">{{ listError }} <button class="btn btn-sm" @click="loadTemplates">重试</button></div>
    <template v-else-if="loadingTemplates">
      <p class="sr-only" role="status">正在读取模板…</p>
      <div class="template-grid" aria-hidden="true">
        <div v-for="placeholder in 2" :key="placeholder" class="template-card template-placeholder">
          <div class="template-cover"></div>
          <div class="template-details"><span></span><span></span></div>
        </div>
      </div>
    </template>
    <div v-else-if="!templates.length" class="empty" role="status">没有可用模板 <button class="btn btn-sm" @click="loadTemplates">重新读取</button></div>
    <template v-else>
      <section class="template-grid" role="radiogroup" aria-label="可用模板">
        <label v-for="(item, index) in templates" :key="item.id" class="template-card" :class="{ selected: item.id === selected }">
          <input v-model="selected" class="template-radio" type="radio" name="template" :value="item.id" :aria-label="item.name" :disabled="saving" />
          <span class="template-cover" :style="{ '--template-ink': item.accent || 'var(--accent)' }">
            <img v-if="item.previewUrl && !failedImages.includes(item.id)" :src="item.previewUrl" alt="" :loading="index < 2 ? 'eager' : 'lazy'" decoding="async" @error="failedImages.push(item.id)" />
            <span v-else class="template-no-cover"><WorkspaceIcon name="theme" :size="28" />暂无预览图</span>
            <span class="template-indicator" aria-hidden="true"></span>
          </span>
          <span class="template-details">
            <span class="template-name">
              <strong>{{ item.name }}</strong>
              <span v-if="item.id === currentTheme" class="pill pill-accent">当前使用</span>
              <span v-if="item.id === fallback" class="pill">默认</span>
            </span>
            <span v-if="item.tagline" class="muted template-tagline">{{ item.tagline }}</span>
            <small v-if="item.scenes" class="muted num">{{ item.scenes }} 屏</small>
          </span>
        </label>
      </section>
      <div v-if="planError" class="desk-alert row" role="alert">当前模板读取失败。{{ planError }} <button class="btn btn-sm" @click="loadPlan">重试</button></div>
      <p v-if="saveError" class="desk-alert" role="alert">{{ saveError }}</p>
      <div class="template-actions">
        <span v-if="loadingPlan" class="muted" role="status">正在确认当前模板…</span>
        <strong v-else-if="template">{{ template.name }}</strong>
        <button class="btn btn-primary" :disabled="!canContinue" @click="choose">
          {{ saving ? '正在保存…' : '使用此模板，进入编辑' }}<WorkspaceIcon v-if="!saving" name="arrow" :size="16" />
        </button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.template-page {
  --page-width: 860px;
  --page-gutter: clamp(16px, 4.5vw, 56px);
  --page-spacing: 22px;
  padding-block: clamp(24px, 4vw, 44px) 34px;
}
.template-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 20px; }
.template-card {
  position: relative; min-width: 0;
  display: grid; grid-template-rows: auto 1fr; overflow: hidden;
  border: 1px solid var(--border); border-radius: 16px; background: var(--panel); cursor: pointer;
}
.template-card:hover, .template-card.selected { border-color: var(--accent); }
.template-card:has(input:focus-visible) { outline: 2px solid var(--accent); outline-offset: 3px; }
.template-radio {
  position: absolute; inset: 0; z-index: 1;
  width: 100%; height: 100%; margin: 0; opacity: 0; cursor: inherit;
}
.template-cover {
  display: grid; grid-template: minmax(0, 1fr) / minmax(0, 1fr); place-items: center;
  position: relative; overflow: hidden;
  height: clamp(230px, 39vw, 352px); padding: 16px;
  color: var(--muted);
  background: radial-gradient(ellipse at 50% 27%, var(--panel), transparent 75%),
    color-mix(in srgb, var(--template-ink, var(--accent)) 15%, var(--panel));
}
.template-cover img {
  display: block; width: auto; height: auto; max-width: 100%; max-height: 100%;
  border-radius: 7px; box-shadow: 0 8px 24px #19191d26;
}
.template-no-cover { display: grid; justify-items: center; gap: 8px; }
.template-indicator {
  position: absolute; top: 14px; right: 14px;
  display: grid; place-items: center; width: 24px; height: 24px;
  border: 1px solid color-mix(in srgb, var(--muted) 35%, var(--border));
  border-radius: 50%; background: var(--panel); color: var(--accent-contrast);
}
.selected .template-indicator { background: var(--accent); border-color: var(--accent); }
.selected .template-indicator::after {
  content: ''; width: 10px; height: 6px;
  border-left: 2px solid; border-bottom: 2px solid; transform: translateY(-1px) rotate(-45deg);
}
.template-details { display: grid; align-content: start; gap: 6px; min-height: 106px; padding: 15px 18px 16px; }
.selected .template-details { background: var(--accent-soft); }
.template-name { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 8px; }
.template-name strong { font-size: var(--text-section); overflow-wrap: anywhere; }
.template-tagline { overflow-wrap: anywhere; }
.template-placeholder { cursor: default; }
.template-placeholder .template-cover, .template-placeholder .template-details span { background: var(--bg-soft); }
.template-placeholder .template-details span { width: 40%; height: 13px; margin: 4px 0; border-radius: 4px; }
.template-placeholder .template-details span + span { width: 65%; }
.template-actions {
  position: sticky; bottom: 10px; z-index: 1;
  display: flex; flex-wrap: wrap; justify-content: flex-end; align-items: center; gap: 8px 16px;
  padding: 10px 12px; border: 1px solid var(--border); border-radius: var(--radius);
  background: var(--panel); box-shadow: 0 4px 18px #19191d0c;
}
.template-actions strong { margin-right: auto; padding-left: 5px; overflow-wrap: anywhere; }
@media (max-width: 720px) {
  .template-grid { grid-template-columns: minmax(0, 1fr); gap: 14px; }
  .template-cover { height: clamp(230px, 60vw, 318px); }
}
@media (max-width: 440px) {
  .template-actions .btn { flex: 1 0 100%; }
}
</style>
