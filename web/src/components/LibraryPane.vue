<script lang="ts">
// 左栏素材库的拖拽载荷。右栏的落点判定读的就是它（text/plain 里也是这串 JSON）。
// module 带 tier —— 档位决定它能落到哪种缝、哪种背景槽；item 只带分析项 id，
// 因为「这个模块能不能画那一项」由模块的 uses 判，载荷里多说一句都是冗余。
export type LibraryDragPayload =
  | { kind: 'module'; id: string; tier: 'full' | 'half' | 'third' }
  | { kind: 'item'; id: string }
</script>

<script setup lang="ts">
// 编辑器只有两栏（THEME-CONTRACT §5.4）：左栏是**素材库**，右栏是实时预览本身。
// 这个组件就是左栏的全部，它只回答两个问题：
//   1. 主题声明了哪些模块（catalog.modules，按 full / half / third 分三组）
//   2. 报告能算哪些分析项（blocks.items，按 domains 分组、可搜）
//
// 铁律：纯展示。不发请求、不碰 store、不改 props。用户的动作只有两个出口 ——
// 拖（dragstart，带载荷）和点（pick，给不支持拖拽的场景兜底）。
// 落点合不合法不在这里判：那取决于右栏目标槽的档位与模块的 uses，是预览的活。
import { computed, ref } from 'vue'
import type { BlockCatalog, BlockSpec, ThemeCatalog, ThemeModule } from '../types'

const props = defineProps<{
  /** 主题素材库（GET /api/templates/{id} 的 catalog）：模块库的唯一来源 */
  catalog: ThemeCatalog
  /** 分析项目录（GET /api/blocks）；还没加载完时是 null */
  blocks: BlockCatalog | null
  /** 父组件维护的「正在拖的那一项」；非空时对应项压暗 */
  dragging: string
}>()

const emit = defineEmits<{
  (e: 'dragstart', payload: LibraryDragPayload): void
  (e: 'pick', payload: LibraryDragPayload): void
}>()

/* ---------------------------------------------------------------- 折叠 */

const SECTION_MODULES = 'section:modules'
const SECTION_ITEMS = 'section:items'

//: 用数组而不是 Set：模板里要反复判，数组的 includes 语义更直白，换新数组也天然触发更新。
const collapsed = ref<string[]>([])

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
      .filter((module) => module.tier === tier)
      .sort((a, b) => a.id.localeCompare(b.id))
    if (items.length) groups.push({ tier, label: TIER_LABEL[tier], items })
  }
  return groups
})

const moduleCount = computed(() => props.catalog.modules.length)

/** uses 为空 = 这一块不承载数据，画出来只有样子；标出来免得白拖一趟。 */
function isDecorative(module: ThemeModule): boolean {
  return (module.uses ?? []).length === 0
}

function moduleLabel(module: ThemeModule): string {
  return module.label && module.label.trim() ? module.label : module.id
}

/* ---------------------------------------------------------------- 分析项库 */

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

/* ---------------------------------------------------------------- 拖 / 点 */

function modulePayload(module: ThemeModule): LibraryDragPayload {
  return { kind: 'module', id: module.id, tier: module.tier }
}

function itemPayload(spec: BlockSpec): LibraryDragPayload {
  return { kind: 'item', id: spec.key }
}

function startDrag(event: DragEvent, payload: LibraryDragPayload) {
  const transfer = event.dataTransfer
  //: 拿不到 dataTransfer 也照样 emit —— 右栏还能靠父组件的 dragging 状态接住。
  if (transfer) {
    transfer.setData('text/plain', JSON.stringify(payload))
    transfer.effectAllowed = 'copy'
  }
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
    <!-- 模块库：主题声明的内容模块，按档位分三组。
         档位本身就是提示 —— 整屏占一屏，二分 / 三分是背景里的槽。 -->
    <section class="lib-section lib-section--modules">
      <button
        class="lib-head"
        type="button"
        :aria-expanded="!isCollapsed(SECTION_MODULES)"
        @click="toggle(SECTION_MODULES)"
      >
        <span class="lib-caret" :class="{ open: !isCollapsed(SECTION_MODULES) }">▸</span>
        <span class="lib-name">模块库</span>
        <span class="lib-count num">{{ moduleCount }}</span>
      </button>

      <div v-show="!isCollapsed(SECTION_MODULES)" class="lib-body">
        <p v-if="!moduleGroups.length" class="lib-empty tiny muted">这个主题没有声明任何模块。</p>

        <div v-for="group in moduleGroups" :key="group.tier" class="lib-group">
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
            <button
              v-for="module in group.items"
              :key="module.id"
              class="lib-item"
              :class="{ 'is-dragging': isDragging('module', module.id) }"
              type="button"
              draggable="true"
              :title="module.id + (isDecorative(module) ? ' · 装饰模块，不承载数据' : '')"
              @dragstart="startDrag($event, modulePayload(module))"
              @click="pick(modulePayload(module))"
            >
              <span class="lib-label">{{ moduleLabel(module) }}</span>
              <span v-if="isDecorative(module)" class="lib-flag">装饰</span>
            </button>
          </div>
        </div>
      </div>
    </section>

    <!-- 分析项库：207 项按 23 个域分组，收着看；顶部搜索同时过域名与项名。 -->
    <section class="lib-section lib-section--items">
      <button
        class="lib-head"
        type="button"
        :aria-expanded="!isCollapsed(SECTION_ITEMS)"
        @click="toggle(SECTION_ITEMS)"
      >
        <span class="lib-caret" :class="{ open: !isCollapsed(SECTION_ITEMS) }">▸</span>
        <span class="lib-name">分析项库</span>
        <span class="lib-count num">{{ matchedCount }}</span>
      </button>

      <div class="lib-search">
        <input
          v-model="query"
          class="input lib-search-input"
          type="search"
          placeholder="搜域 / 项名 / id"
          aria-label="搜分析项"
        />
      </div>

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
            <button
              v-for="spec in group.items"
              :key="spec.key"
              class="lib-item"
              :class="{ 'is-dragging': isDragging('item', spec.key) }"
              type="button"
              draggable="true"
              :title="spec.key + (spec.desc ? ' · ' + spec.desc : '')"
              @dragstart="startDrag($event, itemPayload(spec))"
              @click="pick(itemPayload(spec))"
            >
              <span class="lib-label">{{ spec.name }}</span>
              <span class="lib-prim">{{ spec.prim }}</span>
            </button>
          </div>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
/* .input / .num / .tiny / .muted 都在 themes/base.css 的全局层，这里不重复定义。
   配色只用已有的变量（--panel / --panel-2 / --border / --fg / --muted / --accent / --ring），
   不发明新名字。 */

/* 左栏整体：纵向两段，高度吃满父级；宽度由父级给（约 260px），这里不写死。 */
.library-pane {
  display: flex;
  flex-direction: column;
  gap: 8px;
  height: 100%;
  min-height: 0;
  min-width: 0;
}

.lib-section {
  display: flex;
  flex-direction: column;
  min-height: 0;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--panel);
  overflow: hidden;
}

/* 模块库通常只有十来个，给个上限就够；剩下的高度全让给分析项库 —— 207 项才是要滚的那个。
   父级高度不确定时 45% 会被忽略，此时 flex-basis:auto 让这段按内容收，正好。 */
.lib-section--modules {
  flex: 0 1 auto;
  max-height: 45%;
}

.lib-section--items {
  flex: 1 1 auto;
}

.lib-head {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  padding: 8px 10px;
  border: 0;
  border-bottom: 1px solid var(--border);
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

/* 两个分节各自滚动：这里是唯一出现滚动条的地方。 */
.lib-body {
  display: flex;
  flex-direction: column;
  gap: 6px;
  flex: 1 1 auto;
  min-height: 0;
  padding: 6px;
  overflow-y: auto;
}

.lib-group {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.lib-subhead {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  padding: 4px 6px;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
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

.lib-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.lib-item {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  padding: 6px 8px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--fg);
  font-size: 12.5px;
  text-align: left;
  cursor: grab;
  transition: background 0.16s var(--ease), border-color 0.16s var(--ease);
}

.lib-item:hover {
  background: var(--panel-2);
  border-color: var(--border);
}

.lib-item:active {
  cursor: grabbing;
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
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.lib-prim {
  flex: none;
  color: var(--muted);
  font-size: 10.5px;
}

/* 「装饰」小标：不承载数据的模块。 */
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

/* 搜索框常驻：折叠着也能搜，展开就看到结果。 */
.lib-search {
  padding: 6px;
  border-bottom: 1px solid var(--border);
}

.lib-search-input {
  padding: 6px 9px;
  font-size: 12.5px;
}

.lib-search-input:focus {
  border-color: color-mix(in srgb, var(--accent) 60%, var(--border));
}

.lib-empty {
  margin: 6px 8px;
}

.lib-head:focus-visible,
.lib-subhead:focus-visible,
.lib-item:focus-visible {
  outline: 2px solid var(--ring);
  outline-offset: -2px;
}
</style>
