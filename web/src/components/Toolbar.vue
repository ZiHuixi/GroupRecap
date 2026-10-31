<script setup lang="ts">
// 报告页顶部工具条：主题下拉 / 报告模板下拉 / 导出 PNG / 导出 HTML / 导出单文件 / 打印
//
// 「主题」与「报告模板」是两件不同的东西，别混：
//   * 主题 = 这套 Vue 报告页自己的配色（store.ts 里的四套），只换颜色。
//   * 报告模板 = design/templates/<id>/ 那一整套独立页面（30 屏、可离线打开），
//     由后端 app/render/templates.py 拼成单文件 HTML。它不参与本页渲染，
//     只在点「导出单文件」时决定导出哪一套。
import { computed, onMounted, ref } from 'vue'
import { activeThemeId, applyTheme, loadThemes, themes, themesLoaded } from '../store'
import { fetchTemplates, fetchThemes } from '../api'
import type { TemplateInfo } from '../api'

const props = withDefaults(
  defineProps<{
    busyPng?: boolean
    busyHtml?: boolean
    busyTemplate?: boolean
    htmlEnabled?: boolean
  }>(),
  { busyPng: false, busyHtml: false, busyTemplate: false, htmlEnabled: true }
)

const emit = defineEmits<{
  (e: 'png'): void
  (e: 'html'): void
  (e: 'template', templateId: string): void
  (e: 'print'): void
}>()

const themeError = ref('')

const current = computed(() => themes.value.find((t) => t.id === activeThemeId.value))
const currentDesc = computed(() => current.value?.description ?? '内置主题')
// 主题接口挂了不影响用内置四套，只降级成一句后缀，不往工具条里塞异常
const statusText = computed(() => (themeError.value ? currentDesc.value + ' · 内置' : currentDesc.value))

//: 报告模板清单。后端读不出模板目录时这里是空数组 —— 那种情况下「导出单文件」
//: 按钮直接禁用，而不是让人点下去才收到 503。
const templates = ref<TemplateInfo[]>([])
const templateId = ref('')
const templateError = ref('')
const templateReady = computed(() => templates.value.length > 0)
const currentTemplate = computed(() => templates.value.find((t) => t.id === templateId.value))
const templateDesc = computed(() => {
  if (templateError.value) return templateError.value
  const t = currentTemplate.value
  if (!t) return '没有可用的报告模板'
  const bits = [t.tagline || '']
  if (t.scenes) bits.push(t.scenes + ' 屏')
  return bits.filter(Boolean).join(' · ')
})

onMounted(async () => {
  void loadTemplateList()
  if (themesLoaded.value) return
  const result = await loadThemes(fetchThemes)
  if (!result.ok) themeError.value = result.error ?? '主题接口不可用'
  applyTheme(activeThemeId.value)
})

async function loadTemplateList() {
  try {
    const result = await fetchTemplates()
    templates.value = result.templates
    templateId.value = result.fallback || result.templates[0]?.id || ''
    templateError.value = ''
  } catch (err) {
    templates.value = []
    templateId.value = ''
    //: 模板接口不可用不是错误页级别的故障：本页报告照看，只是导不出单文件
    templateError.value = '报告模板不可用：' + (err instanceof Error ? err.message : String(err))
  }
}

function onThemeChange(e: Event) {
  const id = (e.target as HTMLSelectElement).value
  applyTheme(id)
}

function onTemplateChange(e: Event) {
  templateId.value = (e.target as HTMLSelectElement).value
}
</script>

<template>
  <div class="toolbar card">
    <div class="toolbar-left">
      <label class="theme-select" title="页面主题：只影响报告页的配色与质感，不影响上传/取舍/设置页">
        <span class="theme-label">页面主题</span>
        <select class="select" :value="activeThemeId" aria-label="页面主题" @change="onThemeChange">
          <option v-for="t in themes" :key="t.id" :value="t.id">{{ t.name }}</option>
        </select>
      </label>
      <span class="theme-desc" :title="themeError || currentDesc">{{ statusText }}</span>

      <label class="theme-select" title="报告模板（导出单文件时用哪一套页面结构）">
        <span class="theme-label">报告模板</span>
        <select
          class="select"
          :value="templateId"
          aria-label="报告模板"
          :disabled="!templateReady"
          @change="onTemplateChange"
        >
          <option v-if="!templateReady" value="">（没有可用模板）</option>
          <option v-for="t in templates" :key="t.id" :value="t.id">{{ t.name }}</option>
        </select>
      </label>
      <span class="theme-desc" :title="templateDesc">{{ templateDesc }}</span>
    </div>

    <div class="toolbar-right">
      <button class="btn btn-sm" type="button" :disabled="props.busyPng" @click="emit('png')">
        <svg viewBox="0 0 24 24" width="15" height="15" fill="none" aria-hidden="true">
          <rect x="3.5" y="5" width="17" height="14" rx="2.5" stroke="currentColor" stroke-width="1.6" />
          <circle cx="9" cy="10" r="1.6" stroke="currentColor" stroke-width="1.4" />
          <path d="m4.6 17 4.6-4.4 3.3 3 2.6-2.3 4.3 3.7" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" />
        </svg>
        {{ props.busyPng ? '生成中…' : '导出 PNG' }}
      </button>
      <button
        class="btn btn-sm"
        type="button"
        :disabled="props.busyHtml || !props.htmlEnabled"
        :title="props.htmlEnabled ? '下载后端生成的自包含 HTML' : '本地文件模式无法调用后端'"
        @click="emit('html')"
      >
        <svg viewBox="0 0 24 24" width="15" height="15" fill="none" aria-hidden="true">
          <path d="M12 3.5v11m0 0 4-4m-4 4-4-4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" />
          <path d="M4.5 16v2.5a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2V16" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" />
        </svg>
        {{ props.busyHtml ? '导出中…' : '导出 HTML' }}
      </button>
      <button
        class="btn btn-sm"
        type="button"
        :disabled="props.busyTemplate || !props.htmlEnabled || !templateReady"
        :title="
          !templateReady
            ? '没有可用的报告模板'
            : props.htmlEnabled
              ? '按当前取舍导出选中的报告模板（单文件，可离线打开）'
              : '本地文件模式无法调用后端'
        "
        @click="emit('template', templateId)"
      >
        <svg viewBox="0 0 24 24" width="15" height="15" fill="none" aria-hidden="true">
          <rect x="4.5" y="3.5" width="15" height="17" rx="2.5" stroke="currentColor" stroke-width="1.6" />
          <path d="M8 8h8M8 12h8M8 16h5" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" />
        </svg>
        {{ props.busyTemplate ? '生成中…' : '导出单文件' }}
      </button>
      <button class="btn btn-sm btn-ghost" type="button" @click="emit('print')">
        <svg viewBox="0 0 24 24" width="15" height="15" fill="none" aria-hidden="true">
          <path d="M7 9V4.5h10V9" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" />
          <rect x="4" y="9" width="16" height="7" rx="2" stroke="currentColor" stroke-width="1.6" />
          <path d="M7 16h10v3.5H7z" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" />
        </svg>
        打印
      </button>
    </div>
  </div>
</template>

<style scoped>
.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 9px 12px;
  flex-wrap: wrap;
}

.toolbar-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.theme-select {
  display: flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
}

.theme-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--muted);
  letter-spacing: 0.04em;
  white-space: nowrap;
}

.theme-select .select {
  padding: 6px 30px 6px 12px;
  font-size: 13px;
  font-weight: 600;
}

.theme-desc {
  font-size: 12px;
  color: var(--muted);
  max-width: 34ch;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.toolbar-right {
  display: flex;
  align-items: center;
  gap: 7px;
  flex-wrap: wrap;
}

@media (max-width: 720px) {
  .theme-desc,
  .theme-label {
    display: none;
  }
}
</style>
