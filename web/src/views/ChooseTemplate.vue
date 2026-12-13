<script setup lang="ts">
import WorkspaceIcon from '../components/WorkspaceIcon.vue'
import { computed, onMounted, ref } from 'vue'
import { onBeforeRouteLeave, useRouter } from 'vue-router'
import { fetchPlanTemplate, saveAnalysisPlan } from '../api/plans'
import { fetchTemplates, type TemplateInfo } from '../api/templates'
import { emptyPlan } from '../lib/plan'
import { updateStatus } from '../lib/updates'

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
const templateUpdates = computed(() => updateStatus.value?.templates ?? {})
const hasTemplateUpdates = computed(() => templates.value.some(item => templateUpdates.value[item.id]))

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
      <RouterLink v-if="hasTemplateUpdates" class="btn btn-sm" :to="{ name: 'settings', query: { section: 'about' } }">查看可用更新</RouterLink>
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
        <div v-for="(item, index) in templates" :key="item.id" class="template-card" :class="{ selected: item.id === selected }">
          <input v-model="selected" class="template-radio" type="radio" name="template" :value="item.id" :aria-label="item.name" :disabled="saving" />
          <span class="template-preview">
            <span class="template-cover">
              <img v-if="item.previewUrl && !failedImages.includes(item.id)" :src="item.previewUrl" alt="" :loading="index < 2 ? 'eager' : 'lazy'" decoding="async" @error="failedImages.push(item.id)" />
              <span v-else class="template-no-cover"><WorkspaceIcon name="theme" :size="28" />暂无预览图</span>
            </span>
          </span>
          <span class="template-indicator" aria-hidden="true"></span>
          <div class="template-details">
            <span class="template-heading">
              <strong class="template-name">{{ item.name }}</strong>
              <span v-if="item.id === currentTheme" class="pill pill-accent">当前使用</span>
              <span v-if="templateUpdates[item.id]" class="pill pill-accent template-update">有更新 · {{ templateUpdates[item.id]?.version }}</span>
            </span>
            <span v-if="item.description || item.tagline" class="template-description">{{ item.description || item.tagline }}</span>
            <details class="template-specs">
              <summary>版本、模块和分析覆盖详情</summary>
            <span class="template-meta">
              <span>
                <span class="muted">作者</span>
                <a v-if="item.authorUrl" class="template-author" :href="item.authorUrl" target="_blank" rel="noopener noreferrer">{{ item.author }}</a>
                <strong v-else>{{ item.author }}</strong>
              </span>
              <span><span class="muted">版本</span><strong class="num">{{ item.version }}</strong></span>
              <span><span class="muted">更新日期</span><time v-if="item.updatedAt" class="num" :datetime="item.updatedAt">{{ item.updatedAt }}</time><span v-else>未提供</span></span>
            </span>
            <span v-if="item.scenes || item.personalScenes || item.modules" class="template-metrics">
              <span v-if="item.scenes" class="template-metric"><span class="muted">群聊默认</span><strong class="num">{{ item.scenes }}<small> 屏</small></strong></span>
              <span v-if="item.personalScenes" class="template-metric"><span class="muted">个人默认</span><strong class="num">{{ item.personalScenes }}<small> 屏</small></strong></span>
              <span v-if="item.modules" class="template-metric"><span class="muted">模块库</span><strong class="num">{{ item.modules }}<small> 个</small></strong></span>
            </span>
            <span v-if="item.coverage" class="template-coverage">
              <span class="template-coverage-heading">
                <strong>分析输出覆盖</strong>
                <span class="num"><strong>{{ Math.round(100 * item.coverage.covered / item.coverage.total) }}%</strong><span class="muted">{{ item.coverage.covered }} / {{ item.coverage.total }}</span></span>
              </span>
              <meter :value="item.coverage.covered" :max="item.coverage.total" aria-label="分析输出覆盖"></meter>
              <span v-if="item.coverage.extra !== null" class="template-caption num">默认版式覆盖 {{ item.coverage.covered - item.coverage.extra }} 项 · 模块库额外覆盖 {{ item.coverage.extra }} 项</span>
            </span>
            </details>
            <span v-if="item.contentExamples.length" class="template-examples">
              <span class="template-caption">内容举例</span>
              <span class="template-topics"><span v-for="example in item.contentExamples" :key="example">{{ example }}</span></span>
            </span>
            <span v-if="item.posterScopes.length" class="template-posters">
              <WorkspaceIcon name="media" :size="16" />
              {{ item.posterScopes.length > 1 ? '群聊及个人海报' : item.posterScopes.includes('group') ? '群聊海报' : '个人海报' }}
            </span>
          </div>
        </div>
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
  --page-width: 1260px;
  --page-gutter: clamp(24px, 3.6vw, 52px);
  --page-spacing: 22px;
  padding-block: clamp(24px, 4vw, 44px) 34px;
}
.template-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px; }
.template-card {
  position: relative; min-width: 0;
  display: grid; align-items: start; grid-template-columns: minmax(0, 35%) minmax(0, 1fr); gap: clamp(14px, 1.65vw, 24px);
  padding: clamp(9px, 1.1vw, 14px);
  border: 1px solid var(--border); border-radius: 16px; background: var(--panel); cursor: pointer;
}
.template-card:hover, .template-card.selected { border-color: var(--accent); }
.template-card.selected { background: color-mix(in srgb, var(--accent-soft) 39%, var(--panel)); }
.template-card:has(input:focus-visible) { outline: 2px solid var(--accent); outline-offset: 3px; }
.template-radio {
  position: absolute; inset: 0; z-index: 1;
  width: 100%; height: 100%; margin: 0; opacity: 0; cursor: inherit;
}
.template-preview { min-width: 0; display: grid; align-content: start; gap: 12px; }
.template-update { font-weight: 650; }
.template-cover {
  position: relative; display: grid; place-items: center; overflow: hidden;
  width: 100%; aspect-ratio: 390 / 844; border-radius: 10px;
  color: var(--muted); background: var(--panel-2); box-shadow: inset 0 0 0 1px var(--border);
}
.template-cover img {
  position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain;
}
.template-no-cover { display: grid; justify-items: center; gap: 8px; padding: 6px; text-align: center; font-size: var(--text-sm); }
.template-indicator {
  position: absolute; top: 17px; right: 16px;
  display: grid; place-items: center; width: 22px; height: 22px;
  border: 1px solid color-mix(in srgb, var(--muted) 35%, var(--border));
  border-radius: 50%; background: var(--panel); color: var(--accent-contrast);
}
.selected .template-indicator { background: var(--accent); border-color: var(--accent); }
.selected .template-indicator::after {
  content: ''; width: 10px; height: 6px;
  border-left: 2px solid; border-bottom: 2px solid; transform: translateY(-1px) rotate(-45deg);
}
.template-details { min-width: 0; display: grid; align-content: start; gap: 14px; padding: 6px 2px 9px 0; }
.template-heading { display: flex; flex-wrap: wrap; align-items: center; gap: 5px 8px; padding-right: 24px; }
.template-name { font-size: clamp(17px, 2vw, 24px); line-height: 1.2; overflow-wrap: anywhere; }
.template-specs { position: relative; z-index: 2; order: 1; font-size: var(--text-sm); }
.template-specs summary { color: var(--accent); cursor: pointer; }
.template-specs > span { margin-top: 12px; }
.template-meta { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)) minmax(84px, 1.15fr); gap: 7px; }
.template-meta > span { display: grid; align-content: start; gap: 2px; overflow-wrap: anywhere; font-size: var(--text-xs); }
.template-meta :is(strong, time, a) { font-weight: 600; font-size: var(--text-sm); }
.template-author { position: relative; z-index: 2; justify-self: start; text-decoration: underline; }
.template-description { min-height: 3.1em; color: var(--muted); line-height: 1.55; overflow-wrap: anywhere; }
.template-metrics {
  display: flex; flex-wrap: wrap; gap: 9px 13px; padding-block: 12px;
  border-block: 1px solid var(--border);
}
.template-metric { flex: 1 0 auto; display: grid; gap: 1px; font-size: var(--text-xs); }
.template-metric strong { font-size: 24px; line-height: 1.2; }
.template-metric small { color: var(--muted); font-size: var(--text-xs); font-weight: 500; }
.template-coverage { display: grid; gap: 7px; padding-bottom: 13px; border-bottom: 1px solid var(--border); }
.template-coverage-heading { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 4px 9px; }
.template-coverage-heading > span { display: flex; align-items: baseline; gap: 7px; font-size: var(--text-xs); }
.template-coverage-heading > span strong { font-size: var(--text-label); color: var(--accent); }
.template-coverage meter { appearance: none; display: block; width: 100%; height: 6px; }
.template-coverage meter::-webkit-meter-bar { height: 6px; border: 0; border-radius: 4px; background: var(--border); }
.template-coverage meter::-webkit-meter-optimum-value { border-radius: 4px; background: var(--accent); }
.template-coverage meter::-moz-meter-bar { border-radius: 4px; background: var(--accent); }
.template-examples { display: grid; gap: 6px; }
.template-caption { color: var(--muted); font-size: var(--text-xs); }
.template-topics { display: flex; align-items: flex-start; flex-wrap: wrap; gap: 5px; }
.template-topics > span {
  max-width: 100%; padding: 3px 7px; border: 1px solid var(--border); border-radius: 6px;
  background: var(--panel); font-size: var(--text-xs); overflow-wrap: anywhere;
}
.template-posters { display: flex; align-items: center; gap: 6px; color: var(--muted); font-size: var(--text-sm); }
.template-posters svg { flex: none; }
.template-placeholder { cursor: default; }
.template-placeholder .template-cover, .template-placeholder .template-details span { background: var(--bg-soft); }
.template-placeholder .template-details span { width: 60%; height: 16px; border-radius: 4px; }
.template-placeholder .template-details span + span { width: 90%; }
.template-actions {
  position: sticky; bottom: 10px; z-index: 1;
  display: flex; flex-wrap: wrap; justify-content: flex-end; align-items: center; gap: 8px 16px;
  padding: 10px 12px; border: 1px solid var(--border); border-radius: var(--radius);
  background: var(--panel); box-shadow: 0 4px 18px #19191d0c;
}
.template-actions strong { margin-right: auto; padding-left: 5px; overflow-wrap: anywhere; }
</style>
