<script lang="ts">
// 左栏素材库的拖拽载荷。右栏的落点判定读的就是它（text/plain 里也是这串 JSON）。
// module 带 tier —— 档位决定它能落到哪种缝、哪种背景槽；item 只带分析项 id，
// 因为「这个模块能不能画那一项」由模块的 accepts 判，载荷里多说一句都是冗余。
export type LibraryDragPayload =
  | { kind: 'module'; id: string; tier: 'full' | 'half' | 'third'; source?: string }
  | { kind: 'slotModule'; id: string; tier: 'half' | 'third' }
  | { kind: 'group'; id: string }
</script>

<script setup lang="ts">
// 编辑器只有两栏（REPORT-TEMPLATE-EDITOR-STANDARD §5.4）：左栏是**素材库**，右栏是实时预览本身。
// 这个组件就是左栏的全部，它只回答两个问题：
//   1. 主题声明了哪些模块（catalog.modules，按 full / half / third 分三组）
//   2. 报告能算哪些分析项（blocks.items，按 domains 分组、可搜）
//
// 铁律：纯展示。不发请求、不碰 store、不改 props。用户的动作只有两个出口 ——
// 拖（dragstart，带载荷）和点（pick，给不支持拖拽的场景兜底）。
// 落点合不合法不在这里判：那取决于右栏目标槽的档位与模块的 accepts，是预览的活。
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import LibraryDragItem from './LibraryDragItem.vue'
import type { BlockCatalog, BlockSpec, MotionSpec, Plan, PlanNode, PlanSlot, ThemeCatalog, ThemeModule } from '../../types'
import TemplatePreview from './TemplatePreview.vue'
import { sourceKey, sourceRef } from '../../lib/native-plan'

const props = defineProps<{
  /** 主题素材库（GET /api/templates/{id} 的 catalog）：模块库的唯一来源 */
  catalog: ThemeCatalog
  reportId: string
  template: string
  /** 分析项目录（GET /api/blocks）；还没加载完时是 null */
  blocks: BlockCatalog | null
  availableItems: string[]
  /** 父组件维护的「正在拖的那一项」；非空时对应项压暗 */
  dragging: string
}>()

const emit = defineEmits<{
  (e: 'dragstart', payload: LibraryDragPayload): void
  (e: 'dragend'): void
  (e: 'pick', payload: LibraryDragPayload): void
}>()

/* ---------------------------------------------------------------- 折叠 */

const SECTION_MODULES = 'section:modules'
const SECTION_ITEMS = 'section:items'
const SECTION_GROUPS = 'section:groups'
const SECTION_SLOTS = 'section:slots'

//: 用数组而不是 Set：模板里要反复判，数组的 includes 语义更直白，换新数组也天然触发更新。
const collapsed = ref<string[]>([])
const previewCache = new Map<string, Plan | null>()
watch(() => [props.template, props.reportId, props.catalog], () => previewCache.clear())

function isCollapsed(key: string): boolean {
  return collapsed.value.includes(key)
}

function toggle(key: string) {
  collapsed.value = isCollapsed(key)
    ? collapsed.value.filter((item) => item !== key)
    : [...collapsed.value, key]
}

/* ---------------------------------------------------------------- 模块库 */

const TIER_ORDER = ['full', 'half', 'third'] as const

/** 档位的中文名。与契约里的说法对齐（§5.4.1 的「二分背景的槽」）。 */
const TIER_LABEL: Record<(typeof TIER_ORDER)[number], string> = {
  full: '整屏',
  half: '二分',
  third: '三分'
}

interface ModuleGroup {
  tier: (typeof TIER_ORDER)[number]
  label: string
  items: ThemeModule[]
}

/** 三档固定这个顺序（整屏 → 二分 → 三分，由宽到窄），组内按 id 排，空档不出现。 */
const moduleGroups = computed<ModuleGroup[]>(() => {
  const groups: ModuleGroup[] = []
  for (const tier of TIER_ORDER) {
    //: filter 出来的是新数组，后面 sort 不会动到 props.catalog.modules。
    const items = props.catalog.modules
      .filter((module) => module.kind === 'template')
      .filter((module) => module.tier === tier)
      .sort((a, b) => a.id.localeCompare(b.id))
    if (items.length) groups.push({ tier, label: TIER_LABEL[tier], items })
  }
  return groups
})

const moduleCount = computed(() => props.catalog.modules.filter((module) => module.kind === 'template').length)

const slotGroups = computed(() => (['half', 'third'] as const).map((tier) => ({
  tier,
  label: TIER_LABEL[tier],
  items: props.catalog.slotModules.filter((item) => item.tier === tier)
})).filter((group) => group.items.length))

const expandedItem = ref('')

/** accepts 为空 = 这一块不承载数据，画出来只有样子；标出来免得白拖一趟。 */
function isDecorative(module: ThemeModule): boolean {
  return module.kind === 'template' && Object.keys(module.inputs ?? {}).length === 0
}

function moduleLabel(module: ThemeModule): string {
  return module.label && module.label.trim() ? module.label : module.id
}

/* ---------------------------------------------------------------- 全局搜索 */

//: 顶部搜索框不是「分析项搜索」，而是四段共用的一把筛子：模块组名、模块 label/id、
//: 槽位模块、分析项 key/name/desc 都过它。分析项那套「域名命中就整域端出来」
//: 的老规则（itemGroups）继续吃同一个 keyword，行为不变。
const query = ref('')

const keyword = computed(() => query.value.trim().toLowerCase())

interface ItemGroup {
  key: string
  name: string
  items: BlockSpec[]
}

/** 搜 id / name / desc，大小写不敏感。BlockSpec 的 id 字段名是 key。 */
function matches(spec: BlockSpec, kw: string): boolean {
  const hay = (spec.key + ' ' + spec.name + ' ' + (spec.desc ?? '')).toLowerCase()
  return hay.includes(kw)
}

/**
 * 按域分组。域的顺序以 catalog.domains 为准（后端的权威顺序，不自己排）；
 * domains 里没登记却出现在 items 里的域兜底接在末尾，免得那几项凭空消失。
 */
const itemGroups = computed<ItemGroup[]>(() => {
  const catalog = props.blocks
  if (!catalog) return []

  const kw = keyword.value
  const byDomain = new Map<string, BlockSpec[]>()
  const fallbackName = new Map<string, string>()

  for (const spec of catalog.items) {
    const list = byDomain.get(spec.domain)
    if (list) list.push(spec)
    else byDomain.set(spec.domain, [spec])
    if (!fallbackName.has(spec.domain)) {
      fallbackName.set(spec.domain, spec.domainName || spec.domain)
    }
  }

  const groups: ItemGroup[] = []
  const taken = new Set<string>()

  function take(key: string, name: string) {
    if (taken.has(key)) return
    taken.add(key)
    const specs = byDomain.get(key)
    if (!specs || !specs.length) return

    const domainName = name || key
    //: 域名命中就整域端出来 —— 搜「时间」时想看的是时间这一整坨，而不是零散几项。
    const wholeDomain = !!kw && domainName.toLowerCase().includes(kw)
    const picked = !kw || wholeDomain ? [...specs] : specs.filter((spec) => matches(spec, kw))
    if (!picked.length) return

    //: 域内按 order（后端给的域内序号），同号再按名字，保证顺序稳定。
    picked.sort((a, b) => (a.order ?? 0) - (b.order ?? 0) || a.name.localeCompare(b.name))
    groups.push({ key, name: domainName, items: picked })
  }

  for (const domain of catalog.domains) take(domain.key, domain.name)
  for (const key of byDomain.keys()) take(key, fallbackName.get(key) ?? key)

  return groups
})

const matchedCount = computed(() =>
  itemGroups.value.reduce((sum, group) => sum + group.items.length, 0)
)

const totalItemCount = computed(() => props.blocks?.items.length ?? 0)

/* ---------------------------------------------------------------- 全局筛四段 */

/** 空关键词一律算命中 —— 四段的过滤器共用这一个判断，规则才一致。 */
function hit(...parts: (string | undefined | null)[]): boolean {
  const kw = keyword.value
  if (!kw) return true
  return parts.some((part) => (part ?? '').toLowerCase().includes(kw))
}

const groupRows = computed(() => props.catalog.groups.filter((group) => hit(group.name, group.id)))

/** 模板模块：先按档位分组（顺序不动），再在组内过滤；空档整档消失。 */
const moduleRows = computed(() =>
  moduleGroups.value
    .map((group) => ({
      ...group,
      items: group.items.filter((module) => hit(moduleLabel(module), module.id))
    }))
    .filter((group) => group.items.length)
)

const slotRows = computed(() =>
  slotGroups.value
    .map((group) => ({
      ...group,
      items: group.items.filter((slot) => hit(slot.label, slot.id))
    }))
    .filter((group) => group.items.length)
)

const matchedModuleCount = computed(() =>
  moduleRows.value.reduce((sum, group) => sum + group.items.length, 0)
)

const matchedSlotCount = computed(() =>
  slotRows.value.reduce((sum, group) => sum + group.items.length, 0)
)

/** 有搜索词时才显示「命中/总数」；没搜索词就只显示总数，跟以前一样。 */
function countLabel(hits: number, total: number): string {
  return keyword.value ? hits + '/' + total : String(total)
}

/** 空段整段隐藏：只在搜索时才藏，没搜索词时保留「这个主题没有……」的说明。 */
function sectionShown(hits: number): boolean {
  return hits > 0 || !keyword.value
}

/* ---------------------------------------------------------------- 列表 / 卡片 */

const VIEW_KEY = 'report-editor:library-view'

type ViewMode = 'list' | 'card'

//: 默认列表模式：单行紧凑，悬停才出真预览。卡片模式保留给「想一直看见真实渲染」的场景。
const view = ref<ViewMode>('list')

const isCard = computed(() => view.value === 'card')

function setView(next: ViewMode) {
  if (view.value === next) return
  view.value = next
  closePeek()
  try {
    window.localStorage.setItem(VIEW_KEY, next)
  } catch {
    //: 无痕模式 / 存储被禁用时别让切模式失败，只是记不住而已。
  }
}

/* ---------------------------------------------------------------- 悬停真预览 */

interface PeekState {
  plan: Plan
  title: string
  left: number
  top: number
  width: number
  /** 浮层里预览的裁切高度（px）。 */
  crop: number
}

//: 全局只留一个：同一时刻最多 1 个 iframe，这是「53 个 iframe 常驻」的解法本身。
const peek = ref<PeekState | null>(null)

const PEEK_DELAY = 220
const PEEK_LINGER = 200
const PEEK_GAP = 10

let peekTimer: number | undefined
let leaveTimer: number | undefined

function clearPeekTimer() {
  if (peekTimer !== undefined) {
    window.clearTimeout(peekTimer)
    peekTimer = undefined
  }
}

function clearLeaveTimer() {
  if (leaveTimer !== undefined) {
    window.clearTimeout(leaveTimer)
    leaveTimer = undefined
  }
}

/** 立刻收掉浮层（切模式、滚动、卸载都走这里，避免残留一个 iframe 在屏幕上）。 */
function closePeek() {
  clearPeekTimer()
  clearLeaveTimer()
  peek.value = null
}

function peekPlacement(rect: DOMRect) {
  const page = props.catalog.page
  //: 宽度贴着画布页面的实际显示宽度（标准 §5.4 的「视觉尺度可直接比较」），
  //: 页面窄就按页面宽，页面宽就封顶，免得浮层吃掉半个屏幕。
  const width = Math.round(Math.min(360, Math.max(240, Math.min(page.width, 360))))
  //: 固定裁切：浮层只负责「看清是什么样」，完整版点进卡片模式看。
  const crop = Math.round(Math.min(400, Math.max(200, width * 0.62)))
  let left = rect.right + PEEK_GAP
  if (left + width > window.innerWidth - 8) left = rect.left - width - PEEK_GAP
  left = Math.max(8, Math.min(left, Math.max(8, window.innerWidth - width - 8)))
  //: 底边留出标签行的高度（约 24px），别让标题被屏幕切掉。
  const fullHeight = crop + 30
  let top = rect.top - 6
  top = Math.max(8, Math.min(top, Math.max(8, window.innerHeight - fullHeight - 8)))
  return { left, top, width, crop }
}

/** 悬停 220ms 才真渲染；指针离开条目 200ms 后才销毁，中间可以移进浮层继续看。 */
function schedulePeek(event: MouseEvent, plan: Plan | null, title: string) {
  clearLeaveTimer()
  clearPeekTimer()
  if (isCard.value || !plan) {
    peek.value = null
    return
  }
  const el = event.currentTarget as HTMLElement | null
  if (!el) return
  //: 回到同一个条目（最常见的是「从浮层移回列表」）：浮层留着，只校正位置重开位置。
  //: 用计划对象同一性判断 —— modulePreview() 走 previewCache，同一条目拿到的是同一个引用。
  if (peek.value && peek.value.plan === plan && peek.value.title === title) {
    peek.value = { ...peek.value, ...peekPlacement(el.getBoundingClientRect()) }
    return
  }
  //: 换条目时先把上一条收掉：宁可短暂空白，也不让旧预览冒充新条目。
  peek.value = null
  peekTimer = window.setTimeout(() => {
    peekTimer = undefined
    if (!el.isConnected) return
    const place = peekPlacement(el.getBoundingClientRect())
    peek.value = { plan, title, ...place }
  }, PEEK_DELAY)
}

function scheduleHide() {
  clearLeaveTimer()
  leaveTimer = window.setTimeout(() => {
    leaveTimer = undefined
    peek.value = null
  }, PEEK_LINGER)
}

/** 指针移进浮层：取消待销毁，浮层留着，可以看清整张。 */
function keepPeek() {
  clearPeekTimer()
  clearLeaveTimer()
}

onMounted(() => {
  try {
    const saved = window.localStorage.getItem(VIEW_KEY)
    if (saved === 'card' || saved === 'list') view.value = saved
  } catch {
    //: 读不到就用默认的列表模式。
  }
  //: 页面整体一滚，fixed 浮层的位置就过期了，直接收掉比让它飘着对。
  window.addEventListener('scroll', closePeek, true)
  window.addEventListener('resize', closePeek)
})

onBeforeUnmount(() => {
  closePeek()
  window.removeEventListener('scroll', closePeek, true)
  window.removeEventListener('resize', closePeek)
})

/* ---------------------------------------------------------------- 拖 / 点 */

function modulePayload(module: ThemeModule): LibraryDragPayload {
  return { kind: 'module', id: module.id, tier: module.tier }
}

function hasData(spec: BlockSpec): boolean {
  return props.availableItems.includes(spec.key)
}

function acceptsSource(rule: string, spec: BlockSpec): boolean {
  if (rule === 'prim:' + spec.prim || rule === 'domain:' + spec.domain) {
    return !!spec.outputs?.main || !spec.outputs
  }
  const ref = sourceRef(rule)
  if (ref.itemId !== spec.key) return false
  return !spec.outputs || !!spec.outputs[ref.outputId]
}

function compatibleModules(spec: BlockSpec): ThemeModule[] {
  if (!hasData(spec)) return []
  return props.catalog.modules.filter((module) => module.kind === 'compatible' &&
    module.accepts.some((rule) => acceptsSource(rule, spec)))
}

function modulePayloadFor(module: ThemeModule, spec: BlockSpec): LibraryDragPayload {
  const source = spec.outputs ? sourceKey({ itemId: spec.key, outputId: 'main' }) : spec.key
  return { kind: 'module', id: module.id, tier: module.tier, source }
}

function groupScreenCount(groupId: string, seen = new Set<string>()): number {
  if (seen.has(groupId)) return 0
  const group = props.catalog.groups.find((item) => item.id === groupId)
  if (!group) return 0
  const next = new Set(seen).add(groupId)
  return group.items.reduce((count, node) => {
    if (node.kind === 'group' && typeof node.group === 'string') {
      return count + groupScreenCount(node.group, next)
    }
    return count + 1
  }, 0)
}

function previewNode(raw: Record<string, unknown>): PlanNode | null {
  const kind = String(raw.kind ?? '')
  if (kind === 'group' || typeof raw.group === 'string' || (Array.isArray(raw.items) && !raw.module)) {
    const id = String(raw.group ?? '')
    const group = props.catalog.groups.find((item) => item.id === id)
    return group ? { group: id, items: group.items.map(previewNode).filter((item): item is PlanNode => !!item), motion: group.motion as MotionSpec | undefined } : null
  }
  if (kind === 'module' || (!raw.contents && !Array.isArray(raw.modules))) {
    const id = String(raw.module ?? '')
    const module = props.catalog.modules.find((item) => item.id === id)
    if (!module || module.tier !== 'full') return null
    return { tier: 'full', id: String(raw.id ?? ''), module: id,
      ...(typeof raw.source === 'string' ? { source: raw.source }
        : raw.source && typeof raw.source === 'object' && 'itemId' in raw.source && 'outputId' in raw.source
          ? { source: sourceKey(raw.source as { itemId: string; outputId: string }) } : {}),
      ...(raw.options && typeof raw.options === 'object' ? { options: raw.options as Record<string, unknown> } : {}) }
  }
  if (kind === 'slot-page' || raw.contents || Array.isArray(raw.modules)) {
    const slotId = String(raw.slotModule ?? '')
    const slot = props.catalog.slotModules.find((item) => item.id === slotId)
    if (!slot) return null
    const content = raw.contents && typeof raw.contents === 'object' ? raw.contents as Record<string, unknown> : {}
    const modules = slot.slots.map((key, index) => {
      const value = content[key] ?? (Array.isArray(raw.modules) ? raw.modules[index] : undefined)
      if (!value || typeof value !== 'object') return { module: '' }
      const entry = value as Record<string, unknown>
      return { module: String(entry.module ?? ''), ...(typeof entry.source === 'string' ? { source: entry.source }
        : entry.source && typeof entry.source === 'object' && 'itemId' in entry.source && 'outputId' in entry.source
          ? { source: sourceKey(entry.source as { itemId: string; outputId: string }) } : {}),
        ...((entry.data ?? entry.ops) && typeof (entry.data ?? entry.ops) === 'object' ? { data: (entry.data ?? entry.ops) as PlanSlot['data'] } : {}),
        ...(entry.options && typeof entry.options === 'object' ? { options: entry.options as Record<string, unknown> } : {}) }
    })
    return { tier: slot.tier, id: String(raw.id ?? ''), background: slotId, modules, slotNames: slot.slots } as PlanNode
  }
  return null
}

function previewPlan(node: PlanNode): Plan {
  return { version: 3, theme: props.template, mode: 'custom', overrides: {}, items: [node] }
}

function cachedPreview(key: string, make: () => Plan | null): Plan | null {
  const cacheKey = props.template + ':' + key
  if (!previewCache.has(cacheKey)) previewCache.set(cacheKey, make())
  return previewCache.get(cacheKey) ?? null
}

function modulePreview(module: ThemeModule, source = ''): Plan | null {
  return cachedPreview('module:' + module.id + ':' + source, () => makeModulePreview(module, source))
}

function makeModulePreview(module: ThemeModule, source = ''): Plan | null {
  if (module.tier === 'full') {
    return previewPlan({ tier: 'full', module: module.id, ...(source ? { source } : {}) })
  }
  const slot = props.catalog.slotModules.find((item) => item.tier === module.tier)
  if (!slot) return null
  const modules: PlanSlot[] = slot.slots.map((_, index) => index === 0
    ? { module: module.id, ...(source ? { source } : {}) }
    : { module: '' })
  return previewPlan({ tier: module.tier, background: slot.id, modules })
}

function slotPreview(id: string): Plan | null {
  return cachedPreview('slot:' + id, () => {
    const slot = props.catalog.slotModules.find((item) => item.id === id)
    return slot ? previewPlan({ tier: slot.tier, background: slot.id, modules: [] }) : null
  })
}

function groupPreview(id: string): Plan | null {
  return cachedPreview('group:' + id, () => {
    const group = props.catalog.groups.find((item) => item.id === id)
    if (!group) return null
    const node: PlanNode = { group: id, items: group.items.map(previewNode).filter((item): item is PlanNode => !!item), motion: group.motion as MotionSpec | undefined }
    return previewPlan(node)
  })
}

function startDrag(payload: LibraryDragPayload) {
  emit('dragstart', payload)
}

function pick(payload: LibraryDragPayload) {
  emit('pick', payload)
}

/**
 * dragging 按 id 匹配；同时容忍 `module:xxx` / `item:xxx` 这种带类型前缀的写法，
 * 父组件不必为了这个 prop 再把载荷拆一遍。
 */
function isDragging(kind: LibraryDragPayload['kind'], id: string): boolean {
  const raw = props.dragging
  if (!raw) return false
  if (raw === id) return true
  const sep = raw.indexOf(':')
  if (sep <= 0) return false
  return raw.slice(0, sep) === kind && raw.slice(sep + 1) === id
}
</script>

<template>
  <div class="library-pane">
    <!-- 工具条：全局搜索 + 视图切换。两者都不随滚动消失。 -->
    <div class="lib-tools">
      <input
        v-model="query"
        class="input lib-search-input"
        type="search"
        placeholder="搜组 / 模块 / 槽位 / 分析项"
        aria-label="搜索内容库"
      />
      <div class="lib-viewswitch" role="group" aria-label="内容库显示方式">
        <button
          class="lib-viewbtn"
          type="button"
          :class="{ 'is-on': !isCard }"
          :aria-pressed="!isCard"
          title="列表：单行文字，悬停看真实预览"
          @click="setView('list')"
        >列表</button>
        <button
          class="lib-viewbtn"
          type="button"
          :class="{ 'is-on': isCard }"
          :aria-pressed="isCard"
          title="卡片：常驻真实渲染预览"
          @click="setView('card')"
        >卡片</button>
      </div>
    </div>

    <!-- 唯一的滚动容器：四段共用它，所以左栏不会再被切成四个小窗各自滚。 -->
    <div class="lib-scroll">
      <section v-show="sectionShown(groupRows.length)" class="lib-section lib-section--groups">
        <button class="lib-head" type="button" :aria-expanded="!isCollapsed(SECTION_GROUPS)" @click="toggle(SECTION_GROUPS)">
          <span class="lib-caret" :class="{ open: !isCollapsed(SECTION_GROUPS) }">▸</span>
          <span class="lib-name">模块组</span><span class="lib-count num">{{ countLabel(groupRows.length, catalog.groups.length) }}</span>
        </button>
        <div v-show="!isCollapsed(SECTION_GROUPS)" class="lib-body">
          <p v-if="!groupRows.length" class="lib-empty tiny muted">没有匹配的模块组。</p>
          <template v-for="group in groupRows" :key="group.id">
            <LibraryDragItem
              :payload="{ kind: 'group', id: group.id }"
              @start="startDrag"
              @end="emit('dragend')"
            >
              <!-- 列表模式：单行。 -->
              <button
                v-if="!isCard"
                class="lib-item lib-row"
                :class="{ 'is-dragging': isDragging('group', group.id) }"
                type="button"
                :title="group.id + ' · ' + groupScreenCount(group.id) + ' 屏'"
                @click="pick({ kind: 'group', id: group.id })"
                @mouseenter="schedulePeek($event, groupPreview(group.id), group.name || group.id)"
                @mouseleave="scheduleHide"
              >
                <span class="lib-label">{{ group.name || group.id }}</span>
                <span class="lib-prim">{{ groupScreenCount(group.id) }} 屏</span>
              </button>
              <!-- 卡片模式：真实渲染常驻（标准 §4 的预览要求）。 -->
              <button
                v-else
                class="lib-item lib-item--preview"
                :class="{ 'is-dragging': isDragging('group', group.id) }"
                type="button"
                :title="group.id"
                @click="pick({ kind: 'group', id: group.id })"
              >
                <TemplatePreview
                  v-if="groupPreview(group.id)"
                  :report-id="reportId"
                  :template="template"
                  :plan="groupPreview(group.id)!"
                  :width="catalog.page.width"
                  :height="catalog.page.height"
                />
                <span class="lib-label">{{ group.name || group.id }}</span>
                <span class="lib-prim">{{ groupScreenCount(group.id) }} 屏</span>
              </button>
            </LibraryDragItem>
          </template>
        </div>
      </section>

      <section v-show="sectionShown(matchedModuleCount)" class="lib-section lib-section--modules">
        <button
          class="lib-head"
          type="button"
          :aria-expanded="!isCollapsed(SECTION_MODULES)"
          @click="toggle(SECTION_MODULES)"
        >
          <span class="lib-caret" :class="{ open: !isCollapsed(SECTION_MODULES) }">▸</span>
          <span class="lib-name">模板模块</span>
          <span class="lib-count num">{{ countLabel(matchedModuleCount, moduleCount) }}</span>
        </button>

        <div v-show="!isCollapsed(SECTION_MODULES)" class="lib-body">
          <p v-if="!moduleRows.length" class="lib-empty tiny muted">
            {{ keyword ? '没有匹配的模板模块。' : '这个主题没有模板模块。' }}
          </p>

          <div v-for="group in moduleRows" :key="group.tier" class="lib-group">
            <button
              class="lib-subhead"
              type="button"
              :aria-expanded="!isCollapsed('tier:' + group.tier)"
              @click="toggle('tier:' + group.tier)"
            >
              <span class="lib-caret" :class="{ open: !isCollapsed('tier:' + group.tier) }">▸</span>
              <span class="lib-name">{{ group.label }}</span>
              <span class="lib-count num">{{ group.items.length }}</span>
            </button>

            <div v-show="!isCollapsed('tier:' + group.tier)" class="lib-list">
              <LibraryDragItem
                v-for="module in group.items"
                :key="module.id"
                :payload="modulePayload(module)"
                @start="startDrag"
                @end="emit('dragend')"
              >
                <button
                  v-if="!isCard"
                  class="lib-item lib-row"
                  :class="{ 'is-dragging': isDragging('module', module.id) }"
                  type="button"
                  :title="module.id + (isDecorative(module) ? ' · 装饰模块，不承载数据' : '')"
                  @click="pick(modulePayload(module))"
                  @mouseenter="schedulePeek($event, modulePreview(module), moduleLabel(module))"
                  @mouseleave="scheduleHide"
                >
                  <span class="lib-tier">{{ TIER_LABEL[module.tier] }}</span>
                  <span class="lib-label">{{ moduleLabel(module) }}</span>
                  <span v-if="isDecorative(module)" class="lib-flag">装饰</span>
                </button>
                <button
                  v-else
                  class="lib-item lib-item--preview"
                  :class="{ 'is-dragging': isDragging('module', module.id) }"
                  type="button"
                  :title="module.id + (isDecorative(module) ? ' · 装饰模块，不承载数据' : '')"
                  @click="pick(modulePayload(module))"
                >
                  <TemplatePreview
                    v-if="modulePreview(module)"
                    :report-id="reportId"
                    :template="template"
                    :plan="modulePreview(module)!"
                    :width="catalog.page.width"
                    :height="catalog.page.height"
                  />
                  <span class="lib-label">{{ moduleLabel(module) }}</span>
                  <span v-if="isDecorative(module)" class="lib-flag">装饰</span>
                </button>
              </LibraryDragItem>
            </div>
          </div>
        </div>
      </section>

      <section v-show="sectionShown(matchedSlotCount)" class="lib-section lib-section--slots">
        <button class="lib-head" type="button" :aria-expanded="!isCollapsed(SECTION_SLOTS)" @click="toggle(SECTION_SLOTS)">
          <span class="lib-caret" :class="{ open: !isCollapsed(SECTION_SLOTS) }">▸</span>
          <span class="lib-name">槽位模块</span>
          <span class="lib-count num">{{ countLabel(matchedSlotCount, catalog.slotModules.length) }}</span>
        </button>
        <div v-show="!isCollapsed(SECTION_SLOTS)" class="lib-body">
          <p v-if="!slotRows.length" class="lib-empty tiny muted">
            {{ keyword ? '没有匹配的槽位模块。' : '这个主题没有槽位模块。' }}
          </p>
          <div v-for="group in slotRows" :key="group.tier" class="lib-group">
            <div class="lib-subhead">
              <span class="lib-name">{{ group.label }}</span>
              <span class="lib-count num">{{ group.items.length }}</span>
            </div>
            <LibraryDragItem
              v-for="slot in group.items"
              :key="slot.id"
              :payload="{ kind: 'slotModule', id: slot.id, tier: slot.tier }"
              @start="startDrag"
              @end="emit('dragend')"
            >
              <button
                v-if="!isCard"
                class="lib-item lib-row"
                :class="{ 'is-dragging': isDragging('slotModule', slot.id) }"
                type="button"
                :title="slot.id + ' · ' + slot.slots.length + ' 个上下行槽'"
                @click="pick({ kind: 'slotModule', id: slot.id, tier: slot.tier })"
                @mouseenter="schedulePeek($event, slotPreview(slot.id), slot.label || slot.id)"
                @mouseleave="scheduleHide"
              >
                <span class="lib-tier">{{ TIER_LABEL[slot.tier] }}</span>
                <span class="lib-label">{{ slot.label || slot.id }}</span>
                <span class="lib-prim">{{ slot.slots.length }} 行</span>
              </button>
              <button
                v-else
                class="lib-item lib-item--preview"
                :class="{ 'is-dragging': isDragging('slotModule', slot.id) }"
                type="button"
                :title="slot.id + ' · ' + slot.slots.length + ' 个上下行槽'"
                @click="pick({ kind: 'slotModule', id: slot.id, tier: slot.tier })"
              >
                <TemplatePreview
                  v-if="slotPreview(slot.id)"
                  :report-id="reportId"
                  :template="template"
                  :plan="slotPreview(slot.id)!"
                  :width="catalog.page.width"
                  :height="catalog.page.height"
                />
                <span class="lib-label">{{ slot.label || slot.id }}</span>
                <span class="lib-prim">{{ slot.slots.length }} 行</span>
              </button>
            </LibraryDragItem>
          </div>
        </div>
      </section>

      <!-- 可用分析项进入二级列表，只显示模板明确接受该项的兼容模块。 -->
      <section v-show="sectionShown(matchedCount)" class="lib-section lib-section--items">
        <button
          class="lib-head"
          type="button"
          :aria-expanded="!isCollapsed(SECTION_ITEMS)"
          @click="toggle(SECTION_ITEMS)"
        >
          <span class="lib-caret" :class="{ open: !isCollapsed(SECTION_ITEMS) }">▸</span>
          <span class="lib-name">可用分析项</span>
          <span class="lib-count num">{{ countLabel(matchedCount, totalItemCount) }}</span>
        </button>

        <div v-show="!isCollapsed(SECTION_ITEMS)" class="lib-body">
          <p v-if="!blocks" class="lib-empty tiny muted">分析项目录还没加载。</p>
          <p v-else-if="!itemGroups.length" class="lib-empty tiny muted">没有匹配的分析项。</p>

          <div v-for="group in itemGroups" :key="group.key" class="lib-group">
            <button
              class="lib-subhead"
              type="button"
              :aria-expanded="!isCollapsed('domain:' + group.key)"
              @click="toggle('domain:' + group.key)"
            >
              <span class="lib-caret" :class="{ open: !isCollapsed('domain:' + group.key) }">▸</span>
              <span class="lib-name">{{ group.name }}</span>
              <span class="lib-count num">{{ group.items.length }}</span>
            </button>

            <div v-show="!isCollapsed('domain:' + group.key)" class="lib-list">
              <template v-for="spec in group.items" :key="spec.key">
                <button
                  class="lib-item lib-row"
                  type="button"
                  :disabled="!compatibleModules(spec).length"
                  :title="spec.key + (spec.desc ? ' · ' + spec.desc : '')"
                  :aria-expanded="expandedItem === spec.key"
                  @click="expandedItem = expandedItem === spec.key ? '' : spec.key"
                >
                  <span class="lib-caret" :class="{ open: expandedItem === spec.key }">▸</span>
                  <span class="lib-label">{{ spec.name }}</span>
                  <span class="lib-prim">{{ spec.prim }}</span>
                  <span v-if="!hasData(spec) || !compatibleModules(spec).length" class="lib-flag">不用</span>
                </button>
                <div v-if="expandedItem === spec.key && compatibleModules(spec).length" class="lib-list lib-nested">
                  <LibraryDragItem
                    v-for="module in compatibleModules(spec)"
                    :key="module.id"
                    :payload="modulePayloadFor(module, spec)"
                    @start="startDrag"
                    @end="emit('dragend')"
                  >
                    <button
                      v-if="!isCard"
                      class="lib-item lib-row"
                      type="button"
                      :title="module.id + ' · ' + TIER_LABEL[module.tier]"
                      @click="pick(modulePayloadFor(module, spec))"
                      @mouseenter="schedulePeek($event, modulePreview(module, spec.key), moduleLabel(module) + ' · ' + spec.name)"
                      @mouseleave="scheduleHide"
                    >
                      <span class="lib-tier">{{ TIER_LABEL[module.tier] }}</span>
                      <span class="lib-label">{{ moduleLabel(module) }}</span>
                    </button>
                    <button
                      v-else
                      class="lib-item lib-item--preview"
                      type="button"
                      :title="module.id + ' · ' + TIER_LABEL[module.tier]"
                      @click="pick(modulePayloadFor(module, spec))"
                    >
                      <TemplatePreview
                        v-if="modulePreview(module, spec.key)"
                        :report-id="reportId"
                        :template="template"
                        :plan="modulePreview(module, spec.key)!"
                        :width="catalog.page.width"
                        :height="catalog.page.height"
                      />
                      <span class="lib-label">{{ moduleLabel(module) }}</span>
                      <span class="lib-prim">{{ TIER_LABEL[module.tier] }}</span>
                    </button>
                  </LibraryDragItem>
                </div>
              </template>
            </div>
          </div>
        </div>
      </section>

      <!-- 全库无命中：顶部搜索给出出路，而不是留四个空壳。 -->
      <p
        v-if="keyword && !groupRows.length && !matchedModuleCount && !matchedSlotCount && !matchedCount"
        class="lib-empty tiny muted lib-empty--all"
      >
        没有匹配「{{ query.trim() }}」的内容。
      </p>
    </div>

    <!-- 悬停浮层：fixed + 计算坐标，所以不受滚动容器裁切；内含唯一个真渲染 iframe。 -->
    <div
      v-if="peek"
      class="lib-peek"
      :style="{ left: peek.left + 'px', top: peek.top + 'px', width: peek.width + 'px' }"
      @mouseenter="keepPeek"
      @mouseleave="scheduleHide"
    >
      <TemplatePreview
        :report-id="reportId"
        :template="template"
        :plan="peek.plan"
        :width="catalog.page.width"
        :height="catalog.page.height"
        :crop="peek.crop"
      />
      <span class="lib-peek-label">{{ peek.title }}</span>
    </div>
  </div>
</template>

<style scoped>
/* .input / .num / .tiny / .muted 都在 themes/base.css 的全局层，这里不重复定义。
   配色只用已有的变量（--panel / --panel-2 / --border / --fg / --muted / --accent / --ring），
   不发明新名字。 */

/* 左栏整体：工具条 + 一个滚动区，高度吃满父级；宽度由父级给，这里不写死。 */
.library-pane {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  min-width: 0;
}

/* 工具条不滚：搜索和模式切换随时可达。 */
.lib-tools {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: none;
  padding: 8px 8px 6px;
  border-bottom: 1px solid var(--border);
}

.lib-search-input {
  flex: 1 1 auto;
  min-width: 0;
  padding: 6px 9px;
  font-size: 12.5px;
}

.lib-search-input:focus {
  border-color: color-mix(in srgb, var(--accent) 60%, var(--border));
}

.lib-viewswitch {
  display: flex;
  flex: none;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  overflow: hidden;
}

.lib-viewbtn {
  padding: 5px 8px;
  border: 0;
  background: var(--panel);
  color: var(--muted);
  font-size: 11.5px;
  font-weight: 600;
  cursor: pointer;
}

.lib-viewbtn + .lib-viewbtn {
  border-left: 1px solid var(--border);
}

.lib-viewbtn.is-on {
  background: var(--panel-2);
  color: var(--fg);
}

/* 唯一的滚动容器：四段共用它，左栏不再被切成四个各自滚动的小窗。
   注意这里不能 overflow:hidden —— 里面的 sticky 表头要靠它做滚动参照。
   padding-top 故意留给首个子元素当 margin：滚动容器一旦有上内边距，
   sticky 的 top:0 会停在 padding 内侧，滚动的内容就从头顶那条缝里露出来了。 */
.lib-scroll {
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex: 1 1 auto;
  min-height: 0;
  padding: 0 8px 8px;
  overflow-y: auto;
  overscroll-behavior: contain;
}

.lib-scroll > :first-child {
  margin-top: 8px;
}

/* 段落不再有自己的高度上限，也不裁剪：整段跟着滚动区走。 */
.lib-section {
  display: flex;
  flex-direction: column;
  flex: none;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--panel);
}

.lib-head {
  position: sticky;
  top: 0;
  z-index: 3;
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  /* 行高写死：下面的二级表头要靠它算 sticky 偏移，不能随字体浮动。 */
  padding: 7px 10px;
  line-height: 18px;
  border: 0;
  border-bottom: 1px solid var(--border);
  border-radius: var(--radius-sm) var(--radius-sm) 0 0;
  background: var(--panel-2);
  color: var(--fg);
  font-size: 12.5px;
  font-weight: 700;
  text-align: left;
  cursor: pointer;
}

.lib-head:hover {
  background: color-mix(in srgb, var(--accent) 8%, var(--panel-2));
}

.lib-caret {
  flex: none;
  color: var(--muted);
  font-size: 11px;
  transition: transform 0.16s var(--ease);
}

.lib-caret.open {
  transform: rotate(90deg);
}

.lib-name {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.lib-count {
  flex: none;
  color: var(--muted);
  font-size: 11.5px;
  font-weight: 600;
}

/* 段体不再是滚动容器，只是个纵向栈；高度由内容决定。 */
.lib-body {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 4px 6px 6px;
}

.lib-group {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

/* 二级表头吸在段头下面：段头 = 18px 行高 + 上下 7px padding + 1px 下边框 = 33px。 */
.lib-subhead {
  position: sticky;
  top: 33px;
  z-index: 2;
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  padding: 4px 6px;
  border: 0;
  border-radius: var(--radius-sm);
  background: var(--panel);
  color: var(--muted);
  font-size: 11.5px;
  font-weight: 600;
  text-align: left;
  cursor: pointer;
}

.lib-subhead:hover {
  background: var(--panel-2);
  color: var(--fg);
}

/* 无折叠箭头的二级表头（槽位模块）不需要指针手势。 */
div.lib-subhead {
  cursor: default;
}

.lib-list {
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.lib-item {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--fg);
  font-size: 12.5px;
  text-align: left;
  cursor: grab;
  transition: background 0.16s var(--ease), border-color 0.16s var(--ease);
}

/* 列表模式的一行：约 30px 高，单行不换行，长名字省略号。 */
.lib-row {
  min-height: 30px;
  padding: 3px 8px;
  white-space: nowrap;
  overflow: hidden;
}

.lib-row .lib-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 卡片模式：竖排大卡 + 常驻真实渲染预览。 */
.lib-item--preview {
  align-items: stretch;
  flex-direction: column;
  gap: 5px;
  padding: 6px 8px;
  white-space: normal;
}

.lib-item:hover:not(:disabled) {
  background: var(--panel-2);
  border-color: var(--border);
}

.lib-item:active:not(:disabled) {
  cursor: grabbing;
}

.lib-item:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

/* 正在拖的那一项：压暗 + 虚线框。真正的落点提示在右栏，由预览画。 */
.lib-item.is-dragging {
  opacity: 0.5;
  border-style: dashed;
  border-color: color-mix(in srgb, var(--accent) 45%, var(--border));
}

.lib-label {
  flex: 1 1 auto;
  min-width: 0;
  overflow-wrap: anywhere;
}

/* 档位徽标：整屏 / 二分 / 三分，列表模式下替代一整个缩略图。 */
.lib-tier {
  flex: none;
  min-width: 28px;
  padding: 1px 4px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  color: var(--muted);
  font-size: 10px;
  font-weight: 700;
  text-align: center;
}

.lib-prim {
  flex: none;
  color: var(--muted);
  font-size: 10.5px;
}

/* 「装饰」「不用」小标。 */
.lib-flag {
  flex: none;
  padding: 1px 6px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--panel-2);
  color: var(--muted);
  font-size: 10.5px;
  font-weight: 600;
}

.lib-nested {
  margin-left: 14px;
  padding-left: 6px;
  border-left: 2px solid var(--border);
}

.lib-empty {
  margin: 4px 8px;
}

.lib-empty--all {
  margin: 12px 8px 16px;
  text-align: center;
}

/* 悬停浮层：fixed 定位，所以滚动容器裁不到它。同一时刻只挂一个。 */
.lib-peek {
  position: fixed;
  z-index: 800;
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 6px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--panel);
  box-shadow: var(--shadow);
  pointer-events: auto;
}

.lib-peek-label {
  padding: 0 2px;
  overflow: hidden;
  color: var(--muted);
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.lib-head:focus-visible,
.lib-subhead:focus-visible,
.lib-item:focus-visible,
.lib-viewbtn:focus-visible {
  outline: 2px solid var(--ring);
  outline-offset: -2px;
}
</style>
