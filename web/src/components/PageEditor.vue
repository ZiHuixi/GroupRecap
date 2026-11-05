<script setup lang="ts">
// 模块化编辑器（PLAN-207 §5.3）：左半屏模块库、右半屏成品页预览。
//
// 三条铁律：
// ① pages 只描述**排版**（哪几屏 / 每屏放哪些块 / 几列 / 顺序），内容永远来自
//    候选包 + plan.blocks —— 这里不许改任何一项的开关或数值。
// ② 屏的顺序**以数组顺序为准**：引擎按 weight 降序排中间屏，所以每次改动都把
//    weight 重新编一遍，否则用户拖出来的顺序会被模板权重拽回去。
// ③ 手机端不能靠拖拽：点页面卡上的「＋」选中目标页，再点模块库里的模块即可加。
import { computed, ref } from 'vue'
import type { BlockSpec, DesignUnit, PlanPage } from '../types'

const props = defineProps<{
  pages: PlanPage[]
  modules: BlockSpec[]
  units: DesignUnit[]
  /** key -> true 表示这一项在分析项区被关掉了（放上去也会画不出来） */
  off: Record<string, boolean>
  /** 用户到底动过排版没有：false = 还在照模板排，界面要提示「改一下就接管」 */
  touched: boolean
}>()

const emit = defineEmits<{
  (e: 'change', pages: PlanPage[]): void
  (e: 'reset'): void
}>()

const MAX_PAGE_BLOCKS = 12
const MAX_PAGE_COLUMNS = 4
const MAX_PAGES = 60

/** 当前选中要往哪一页加模块（手机端点「＋」时用）。 */
const targetId = ref('')
const query = ref('')
/** 拖拽时高亮哪一页。 */
const overId = ref('')

const byKey = computed(() => {
  const map = new Map<string, BlockSpec>()
  for (const item of props.modules) map.set(item.key, item)
  return map
})

function unitOf(id: string): DesignUnit | undefined {
  return props.units.find((row) => row.id === id)
}

function moduleName(key: string): string {
  return byKey.value.get(key)?.name ?? key
}

/** 模块库的过滤结果（按域分组，搜索时只留命中）。 */
const groups = computed(() => {
  const q = query.value.trim().toLowerCase()
  const rows: { domain: string; name: string; items: BlockSpec[] }[] = []
  const at = new Map<string, number>()
  for (const item of props.modules) {
    if (q && !(item.name + ' ' + item.desc + ' ' + item.key).toLowerCase().includes(q)) continue
    const index = at.get(item.domain)
    if (index === undefined) {
      at.set(item.domain, rows.length)
      rows.push({ domain: item.domain, name: item.domainName || item.domain, items: [item] })
    } else {
      rows[index].items.push(item)
    }
  }
  return rows
})

/** 已经放到某一页上的模块（模块库里要标「已放」）。 */
const placed = computed(() => {
  const map = new Map<string, number>()
  for (const page of props.pages) {
    for (const key of page.blocks) map.set(key, (map.get(key) ?? 0) + 1)
  }
  return map
})

function emitPages(next: PlanPage[]) {
  // 顺序以数组为准：中间屏按 weight 降序排，所以每次改动重编一遍。
  // cover / end 由引擎强制首尾，权重给它们也没用，但一起编更省事。
  const out = next.slice(0, MAX_PAGES).map((page, index) => ({
    ...page,
    weight: next.length - index
  }))
  emit('change', out)
}

function addTo(pageId: string, key: string) {
  const page = props.pages.find((row) => row.id === pageId)
  if (!page) return
  if (page.blocks.includes(key)) return
  if (page.blocks.length >= MAX_PAGE_BLOCKS) return
  emitPages(
    props.pages.map((row) => (row.id === pageId ? { ...row, blocks: [...row.blocks, key] } : row))
  )
}

function removeFrom(pageId: string, key: string) {
  emitPages(
    props.pages.map((row) =>
      row.id === pageId ? { ...row, blocks: row.blocks.filter((item) => item !== key) } : row
    )
  )
}

function addPage() {
  if (props.pages.length >= MAX_PAGES) return
  let index = props.pages.length + 1
  const taken = new Set(props.pages.map((row) => row.id))
  while (taken.has('page-' + index)) index += 1
  emitPages([...props.pages, { id: 'page-' + index, blocks: [], columns: 1, label: '第 ' + index + ' 屏' }])
}

function removePage(pageId: string) {
  emitPages(props.pages.filter((row) => row.id !== pageId))
  if (targetId.value === pageId) targetId.value = ''
}

function movePage(index: number, delta: number) {
  const to = index + delta
  if (to < 0 || to >= props.pages.length) return
  const next = [...props.pages]
  const [row] = next.splice(index, 1)
  next.splice(to, 0, row)
  emitPages(next)
}

function setColumns(pageId: string, event: Event) {
  const target = event.target as HTMLSelectElement | null
  const value = target ? Number(target.value) : 1
  const columns = value >= 1 && value <= MAX_PAGE_COLUMNS ? Math.floor(value) : 1
  emitPages(props.pages.map((row) => (row.id === pageId ? { ...row, columns } : row)))
}

function toggleTarget(pageId: string) {
  targetId.value = targetId.value === pageId ? '' : pageId
}

function pickModule(key: string) {
  if (!targetId.value) return
  addTo(targetId.value, key)
}

/* -------------------------------------------------------------- 拖拽（桌面端） */

function onDragStart(event: DragEvent, key: string) {
  if (!event.dataTransfer) return
  event.dataTransfer.setData('text/plain', key)
  event.dataTransfer.effectAllowed = 'move'
}

function onDragOver(event: DragEvent, pageId: string) {
  event.preventDefault()
  overId.value = pageId
}

function onDrop(event: DragEvent, pageId: string) {
  event.preventDefault()
  overId.value = ''
  const key = event.dataTransfer?.getData('text/plain') ?? ''
  if (!key) return
  // 从别的页拖过来：先从原页摘掉，再加到目标页
  const from = props.pages.find((row) => row.blocks.includes(key))
  if (from && from.id !== pageId) removeFrom(from.id, key)
  addTo(pageId, key)
}

function onQuery(event: Event) {
  const target = event.target as HTMLInputElement | null
  query.value = target ? target.value : ''
}

const pageCount = computed(() => props.pages.length)
</script>

<template>
  <section class="card page-card rise">
    <header class="section-title">
      <span class="dot"></span>
      <h2>排版</h2>
      <span class="pill">{{ pageCount }} 屏</span>
      <span v-if="!touched" class="pill">照模板排</span>
    </header>
    <p class="tiny muted">
      左边是模块库，右边是成品页。把一个分析项放进某一屏，它就出现在报告的那一屏里；
      没放进任何一屏的项不会出现在报告里（但仍然进候选包，随时能加回来）。
      <span v-if="!touched">现在用的是模板推荐的排版，动一下就由你接管。</span>
    </p>

    <div class="pe-grid">
      <!-- 左半屏：模块库 -->
      <aside class="pe-lib">
        <div class="pe-lib-head">
          <input
            class="input pe-search"
            type="search"
            :value="query"
            placeholder="搜模块"
            aria-label="搜索模块"
            @input="onQuery"
          />
        </div>
        <p v-if="targetId" class="pe-target tiny">
          正在往「{{ pages.find((row) => row.id === targetId)?.title || targetId }}」里加 —— 点模块即可
        </p>
        <p v-else class="tiny muted pe-target">点右边某一屏的「＋」，再点这里的模块。</p>

        <div v-for="group in groups" :key="group.domain" class="pe-group">
          <span class="pe-gname tiny muted">{{ group.name }}</span>
          <div class="pe-mods">
            <button
              v-for="item in group.items"
              :key="item.key"
              class="pe-mod"
              :class="{ 'pe-mod-off': off[item.key], 'pe-mod-used': placed.get(item.key) }"
              type="button"
              draggable="true"
              :title="item.desc || item.name"
              @dragstart="onDragStart($event, item.key)"
              @click="pickModule(item.key)"
            >
              <span class="pe-mod-name">{{ item.name }}</span>
              <span v-if="unitOf(item.designUnit)" class="pe-mod-unit">{{ unitOf(item.designUnit)?.name }}</span>
              <span v-if="placed.get(item.key)" class="pe-mod-badge">{{ placed.get(item.key) }}</span>
            </button>
          </div>
        </div>
        <p v-if="!groups.length" class="tiny muted">没有命中「{{ query }}」的模块。</p>
      </aside>

      <!-- 右半屏：成品页 -->
      <div class="pe-pages">
        <div class="pe-pages-tools">
          <button class="mini" type="button" :disabled="pages.length >= 60" @click="addPage">＋ 加一屏</button>
          <button v-if="touched" class="mini" type="button" title="丢掉自己排的版，回到模板推荐" @click="emit('reset')">
            回到模板排版
          </button>
        </div>

        <div
          v-for="(page, index) in pages"
          :key="page.id"
          class="pe-page"
          :class="{ 'pe-page-hot': overId === page.id, 'pe-page-target': targetId === page.id }"
          @dragover="onDragOver($event, page.id)"
          @dragleave="overId = ''"
          @drop="onDrop($event, page.id)"
        >
          <header class="pe-phead">
            <span class="pe-pno num">{{ index + 1 }}</span>
            <span class="pe-ptitle">{{ page.title || page.label || page.id }}</span>
            <span class="pe-pmove">
              <button class="mini" type="button" :disabled="index === 0" title="上移" @click="movePage(index, -1)">↑</button>
              <button
                class="mini"
                type="button"
                :disabled="index === pages.length - 1"
                title="下移"
                @click="movePage(index, 1)"
              >
                ↓
              </button>
            </span>
            <label class="pe-pcols tiny">
              列
              <select :value="page.columns ?? 1" @change="setColumns(page.id, $event)">
                <option v-for="n in 4" :key="n" :value="n">{{ n }}</option>
              </select>
            </label>
            <button
              class="mini pe-padd"
              type="button"
              :title="targetId === page.id ? '取消选中' : '往这一屏加模块'"
              :class="{ on: targetId === page.id }"
              @click="toggleTarget(page.id)"
            >
              ＋
            </button>
            <button class="mini pe-pdel" type="button" title="删掉这一屏" @click="removePage(page.id)">×</button>
          </header>

          <div class="pe-blocks">
            <span
              v-for="key in page.blocks"
              :key="key"
              class="pe-chip"
              :class="{ 'pe-chip-off': off[key] }"
              draggable="true"
              :title="off[key] ? '这一项在分析项区被关掉了，放上去也画不出来' : moduleName(key)"
              @dragstart="onDragStart($event, key)"
            >
              {{ moduleName(key) }}
              <button class="pe-chip-x" type="button" title="从这一屏拿掉" @click="removeFrom(page.id, key)">×</button>
            </span>
            <span v-if="!page.blocks.length" class="pe-empty tiny muted">
              空屏 —— 拖个模块进来，或者点「＋」再点左边的模块。
            </span>
          </div>
        </div>

        <p v-if="!pages.length" class="tiny muted pe-none">
          一屏都没有了。报告会只剩封面与结尾 —— 想恢复就点上面的「回到模板排版」。
        </p>
      </div>
    </div>
  </section>
</template>

<style scoped>
.page-card {
  display: grid;
  gap: 10px;
}

.pe-grid {
  display: grid;
  grid-template-columns: minmax(200px, 260px) minmax(0, 1fr);
  gap: 14px;
  align-items: start;
}

.pe-lib {
  display: grid;
  gap: 8px;
  align-content: start;
  max-height: 560px;
  overflow: auto;
  padding: 10px;
  border: 1px solid var(--line, #d8dde6);
  border-radius: 12px;
  background: var(--surface-2, #f6f8fb);
}

.pe-search {
  width: 100%;
}

.pe-target {
  margin: 0;
}

.pe-group {
  display: grid;
  gap: 4px;
}

.pe-mods {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.pe-mod {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  max-width: 100%;
  padding: 3px 8px;
  border: 1px solid var(--line, #d8dde6);
  border-radius: 999px;
  background: var(--surface-1, #fff);
  color: inherit;
  font: inherit;
  font-size: 12px;
  cursor: grab;
}

.pe-mod:hover {
  border-color: var(--accent, #4c8bf5);
}

.pe-mod-off {
  opacity: 0.45;
}

.pe-mod-used {
  border-color: color-mix(in srgb, #3ddc97 55%, var(--line, #d8dde6));
  background: color-mix(in srgb, #3ddc97 10%, var(--surface-1, #fff));
}

.pe-mod-name {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.pe-mod-unit {
  font-size: 10px;
  opacity: 0.55;
  white-space: nowrap;
}

.pe-mod-badge {
  font-size: 10px;
  padding: 0 4px;
  border-radius: 999px;
  background: color-mix(in srgb, #3ddc97 25%, transparent);
}

.pe-pages {
  display: grid;
  gap: 8px;
  align-content: start;
}

.pe-pages-tools {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}

.pe-page {
  display: grid;
  gap: 6px;
  padding: 8px 10px;
  border: 1px dashed var(--line, #d8dde6);
  border-radius: 10px;
  background: var(--surface-1, #fff);
  transition: border-color 0.15s ease, background 0.15s ease;
}

.pe-page-hot {
  border-color: var(--accent, #4c8bf5);
  background: color-mix(in srgb, #4c8bf5 8%, var(--surface-1, #fff));
}

.pe-page-target {
  border-style: solid;
  border-color: color-mix(in srgb, #f0b429 60%, var(--line, #d8dde6));
}

.pe-phead {
  display: flex;
  align-items: center;
  gap: 6px;
}

.pe-pno {
  font-size: 12px;
  opacity: 0.6;
}

.pe-ptitle {
  font-weight: 600;
  font-size: 13px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.pe-pmove,
.pe-pcols {
  margin-left: auto;
}

.pe-pcols {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 11px;
}

.pe-pcols select {
  font: inherit;
  padding: 1px 2px;
}

.pe-padd.on {
  border-color: color-mix(in srgb, #f0b429 60%, var(--line, #d8dde6));
  background: color-mix(in srgb, #f0b429 16%, var(--surface-1, #fff));
}

.pe-blocks {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  min-height: 26px;
}

.pe-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 6px 2px 8px;
  border-radius: 999px;
  border: 1px solid var(--line, #d8dde6);
  background: var(--surface-2, #f6f8fb);
  font-size: 12px;
  cursor: grab;
}

.pe-chip-off {
  opacity: 0.45;
  text-decoration: line-through;
}

.pe-chip-x {
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  line-height: 1;
  opacity: 0.5;
  cursor: pointer;
  padding: 0 2px;
}

.pe-chip-x:hover {
  opacity: 1;
}

.pe-empty,
.pe-none {
  margin: 0;
}

@media (max-width: 900px) {
  .pe-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .pe-lib {
    max-height: 260px;
    order: 2;
  }
}
</style>
