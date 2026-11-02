<script setup lang="ts">
// 报告页顶部工具条：报告模板下拉 + 导出报告（单文件 HTML）+ 导出图片（PNG 一批）。
//
// 「报告模板」= templates/<id>/ 那一整套独立页面（由后端 app/render/templates.py
// 拼成单文件 HTML）。它不参与本页渲染，只在点导出时决定导出哪一套。
//
// 两个交付动作各自独立，因为它们是两种东西：
//   * 导出报告 → 单文件 HTML，浏览器里看；
//   * 导出图片 → 模板自己声明的 imagePlan 出一批 PNG（几张、什么比例、每张取
//     哪些块由 manifest 定义，不是截图），分享用。
// 模板没声明 imagePlan（或声明是坏的）时后端会 503，所以这里直接把按钮禁用，
// 而不是让人点下去才收到错误。
//
// 这里曾经还有「页面主题」下拉与「打印」按钮，都按 §1.11 删掉了：
//   * 页面主题（四套配色）整体下架 —— 「主题」一词从此只指报告模板；
//   * 打印没人用，而报告页本身已经降级成「导出前最后校对一遍」的视图，
//     交付物只由模板产出（PNG / HTML 两个按钮也一并去掉）。
import { computed, onMounted, ref } from 'vue'
import { fetchTemplates } from '../api'
import type { TemplateInfo } from '../api'

const props = withDefaults(
  defineProps<{
    busyTemplate?: boolean
    htmlEnabled?: boolean
  }>(),
  { busyTemplate: false, htmlEnabled: true }
)

const emit = defineEmits<{
  (e: 'template', templateId: string): void
  (e: 'images', templateId: string): void
}>()

//: 报告模板清单。后端读不出模板目录时这里是空数组 —— 那种情况下「导出单文件」
//: 按钮直接禁用，而不是让人点下去才收到 503。
const templates = ref<TemplateInfo[]>([])
const templateId = ref('')
const templateError = ref('')
const templateReady = computed(() => templates.value.length > 0)
const currentTemplate = computed(() => templates.value.find((t) => t.id === templateId.value))
//: 模板自己声明的出图方案。null = 这个模板不出图（按钮禁用）。
const imagePlan = computed(() => currentTemplate.value?.images ?? null)
const imagesReady = computed(() => !!imagePlan.value)
const templateDesc = computed(() => {
  if (templateError.value) return templateError.value
  const t = currentTemplate.value
  if (!t) return '没有可用的报告模板'
  const bits = [t.tagline || '']
  if (t.scenes) bits.push(t.scenes + ' 屏')
  const plan = t.images
  if (plan) bits.push(plan.count + ' 张图 ' + plan.ratio)
  return bits.filter(Boolean).join(' · ')
})

onMounted(() => {
  void loadTemplateList()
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

function onTemplateChange(e: Event) {
  templateId.value = (e.target as HTMLSelectElement).value
}
</script>

<template>
  <div class="toolbar card">
    <div class="toolbar-left">
      <label class="tpl-select" title="报告模板（导出单文件时用哪一套页面结构）">
        <span class="tpl-label">报告模板</span>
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
      <span class="tpl-desc" :title="templateDesc">{{ templateDesc }}</span>
    </div>

    <div class="toolbar-right">
      <button
        class="btn btn-sm btn-primary"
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
        {{ props.busyTemplate ? '生成中…' : '导出报告' }}
      </button>
      <button
        class="btn btn-sm"
        type="button"
        :disabled="props.busyTemplate || !props.htmlEnabled || !imagesReady"
        :title="
          !templateReady
            ? '没有可用的报告模板'
            : !imagesReady
              ? '这个模板没有声明出图方案（imagePlan）'
              : !props.htmlEnabled
                ? '本地文件模式无法调用后端'
                : '按这个模板的版式出一批 PNG（' +
                  (imagePlan?.count ?? 0) +
                  ' 张，' +
                  (imagePlan?.ratio ?? '') +
                  '）'
        "
        @click="emit('images', templateId)"
      >
        <svg viewBox="0 0 24 24" width="15" height="15" fill="none" aria-hidden="true">
          <rect x="3.5" y="5.5" width="17" height="13" rx="2.5" stroke="currentColor" stroke-width="1.6" />
          <circle cx="9" cy="10" r="1.6" fill="currentColor" />
          <path d="M5 17l4.5-4.5 3 3 2.5-2.5L20 16" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" />
        </svg>
        {{ props.busyTemplate ? '生成中…' : '导出图片' }}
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

.tpl-select {
  display: flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
}

.tpl-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--muted);
  letter-spacing: 0.04em;
  white-space: nowrap;
}

.tpl-select .select {
  padding: 6px 30px 6px 12px;
  font-size: 13px;
  font-weight: 600;
}

.tpl-desc {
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
  .tpl-desc,
  .tpl-label {
    display: none;
  }
}
</style>
