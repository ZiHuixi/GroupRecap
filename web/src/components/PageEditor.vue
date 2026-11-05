<script setup lang="ts">
// 排版编辑器（PLAN-207 §5.3 / PLAN-SELECT §P2）：屏卡 + 成品页预览。
//
// 三条铁律：
// ① pages 只描述**排版**（哪几屏 / 每屏放哪些块 / 几列 / 顺序），内容永远来自
//    候选包 + plan.blocks —— 这里不许改任何一项的开关或数值。
// ② 屏的顺序**以数组顺序为准**：引擎按 weight 降序排中间屏，所以每次改动都把
//    weight 重新编一遍，否则用户拖出来的顺序会被模板权重拽回去。
// ③ 手机端不能靠拖拽：点页面卡上的「＋」选中目标页，再点左边的模块即可加。
//    模块列表在 Select.vue 的合并左栏里（207 项 + 88 张榜共用一列），所以这里
//    用 defineExpose 把 addModule / targetId 交给父组件，点一下就走同一条路径。
//
// ④ 右栏是**真的**渲染一遍：把界面上这份取舍 POST 给 /preview/{id}/html，
//    拿回自包含 HTML 塞进 iframe。试排版的成本从此是「看一眼」，不是「导一次」。
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { previewHtml } from '../api'
import type { BlockSpec, PageSpec, Plan, PlanPage } from '../types'

const props = defineProps<{
  pages: PlanPage[]
  modules: BlockSpec[]
  /** key -> true 表示这一项在分析项区被关掉了（放上去也会画不出来） */
  off: Record<string, boolean>
  /** 用户到底动过排版没有：false = 还在照模板排，界面要提示「改一下就接管」 */
  touched: boolean
  /** 报告 id —— 预览接口按它找候选包 */
  reportId: string
  /** 想用哪个模板出图；空 = 让后端按 plan / 默认模板挑 */
  template: string
  /** 界面上正在编辑的整份取舍（含 pages）。预览渲染的就是这一份，不是盘上那份 */
  plan: Plan
}>()

const emit = defineEmits<{
  (e: 'change', pages: PlanPage[]): void
  (e: 'reset'): void
}>()

const MAX_PAGE_BLOCKS = 12
const MAX_PAGE_COLUMNS = 4
const MAX_PAGES = 60
/** 屏标题 / 引言的字数上限 —— 与后端 plans.py 的 `text[:80]` 同一口径。 */
const MAX_PAGE_TEXT = 80
/** 逐模块配置（单位）的字数上限 —— 与后端 templates.py 的 `MAX_SPEC_CHARS = 60` 同一口径。 */
const MAX_SPEC_TEXT = 60
/**
 * 哪些原语真的会画单位 —— 只有这几个开输入框。
 * 依据 templates/_shared/primitives.js：rank/pairs/dist/person 走 valueText、
 * series 的峰值注脚、stat 的数字后缀；record/compare/meta/graph/cloud/calendar
 * 一律不读 spec.unit，给它们开输入框等于让人白填。
 */
const UNIT_PRIMS = new Set(['rank', 'pairs', 'dist', 'series', 'stat', 'person'])

/** 当前选中要往哪一页加模块（点屏卡上的「＋」选中，再点左栏的模块）。
 *  默认选中第一屏：左栏的 ＋ 才有落点，不用先让人去右边找开关。 */
const targetId = ref(props.pages.length ? props.pages[0].id : '')
/** 拖拽时高亮哪一页。 */
const overId = ref('')
/** 正在改「这一屏的标题与引言」的那一屏；空串 = 都没打开。 */
const editId = ref('')

const byKey = computed(() => {
  const map = new Map<string, BlockSpec>()
  for (const item of props.modules) map.set(item.key, item)
  return map
})

function moduleName(key: string): string {
  return byKey.value.get(key)?.name ?? key
}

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

/** 这一屏有几列（没写 / 不合法都算 1 列）。 */
function columnsOf(page: PlanPage): number {
  const value = page.columns
  return typeof value === 'number' && value >= 1 && value <= MAX_PAGE_COLUMNS ? Math.floor(value) : 1
}

function setColumns(pageId: string, event: Event) {
  const target = event.target as HTMLSelectElement | null
  const value = target ? Number(target.value) : 1
  const columns = value >= 1 && value <= MAX_PAGE_COLUMNS ? Math.floor(value) : 1
  emitPages(
    props.pages.map((row) => {
      if (row.id !== pageId) return row
      const next: PlanPage = { ...row, columns }
      //: 列数调小以后，原来占 3 列的实现只剩 2 列 —— 越界的占比必须跟着丢，
      //: 否则会存进一份自相矛盾的 plan（后端裁形也会丢，但界面先自洽）。
      if (row.spans) {
        const spans: Record<string, number> = {}
        for (const [key, span] of Object.entries(row.spans)) {
          if (Number.isInteger(span) && span <= columns) spans[key] = span
        }
        if (Object.keys(spans).length) next.spans = spans
        else delete next.spans
      }
      return next
    })
  )
}

/** 有没有哪一屏是多列的：决定预览区要不要提示「这里看不出跨列」。 */
const hasMultiColumn = computed(() => props.pages.some((page) => columnsOf(page) > 1))

/** 这一屏里某块正在占几列（没写就是 1）。 */
function spanOf(page: PlanPage, key: string): number {
  const value = page.spans?.[key] ?? 1
  return Number.isInteger(value) && value >= 1 ? value : 1
}

/** 改某块占几列。改回 1 等于「没写」，把这个键删掉 —— 老 plan 逐字节不变。 */
function setSpan(pageId: string, key: string, event: Event) {
  const target = event.target as HTMLSelectElement | null
  const raw = target ? Number(target.value) : 1
  const page = props.pages.find((row) => row.id === pageId)
  if (!page) return
  const cols = columnsOf(page)
  const value = Number.isInteger(raw) && raw >= 1 && raw <= cols ? raw : 1
  if (value === spanOf(page, key)) return
  emitPages(
    props.pages.map((row) => {
      if (row.id !== pageId) return row
      const spans: Record<string, number> = { ...(row.spans ?? {}) }
      if (value > 1) spans[key] = value
      else delete spans[key]
      const next: PlanPage = { ...row }
      if (Object.keys(spans).length) next.spans = spans
      else delete next.spans
      return next
    })
  )
}

function toggleTarget(pageId: string) {
  targetId.value = targetId.value === pageId ? '' : pageId
}

function toggleEdit(pageId: string) {
  editId.value = editId.value === pageId ? '' : pageId
}

/** 这一屏现在的标题 —— 没改过就退回模板给的名字（与头部显示同一口径）。 */
function titleOfPage(page: PlanPage): string {
  return page.title || page.label || page.id
}

/**
 * 改这一屏的标题 / 引言（PLAN-SELECT §2.1：整屏文案也属于排版的一部分）。
 * 清空 = 退回模板默认：删掉这个键，不是存一个空串 —— 空串会被后端裁形丢掉，
 * 但界面上先自洽，免得「清空后刷新又变回来」看着像没生效。
 */
function setPageText(pageId: string, field: 'title' | 'lede', event: Event) {
  const target = event.target as HTMLInputElement | HTMLTextAreaElement | null
  const text = (target ? target.value : '').slice(0, MAX_PAGE_TEXT)
  emitPages(
    props.pages.map((row) => {
      if (row.id !== pageId) return row
      if ((row[field] ?? '') === text) return row
      const next: PlanPage = { ...row }
      if (text.trim()) next[field] = text
      else delete next[field]
      return next
    })
  )
}

/** 这一屏里能改单位的块：顺序跟 page.blocks 一致，只留真的会画单位的原语。 */
function unitRows(page: PlanPage): string[] {
  return page.blocks.filter((key) => {
    const item = byKey.value.get(key)
    return !!item && UNIT_PRIMS.has(item.prim)
  })
}

/** 这一屏里某块的逐模块配置（没配过就是空对象）。 */
function specOf(page: PlanPage, key: string): PageSpec {
  return page.specs?.[key] ?? {}
}

/** 某块现在用的显示单位（没改过就是空串 —— 交给原语自己决定）。 */
function unitOfBlock(page: PlanPage, key: string): string {
  return specOf(page, key).unit ?? ''
}

/**
 * 改某块的单位（PLAN-SELECT §2.3）。渲染端只消费 unit
 * （templates/_shared/primitives.js 的 unitOf），所以这里只开这一个口。
 * 清空 = 删键退回原语自带的单位，不存空串。
 */
function setBlockUnit(pageId: string, key: string, event: Event) {
  const target = event.target as HTMLInputElement | null
  const text = (target ? target.value : '').slice(0, MAX_SPEC_TEXT)
  emitPages(
    props.pages.map((row) => {
      if (row.id !== pageId) return row
      const current = specOf(row, key)
      if ((current.unit ?? '') === text) return row
      const specs: Record<string, PageSpec> = { ...(row.specs ?? {}) }
      const one: PageSpec = { ...current }
      if (text.trim()) one.unit = text
      else delete one.unit
      if (one.unit || one.title) specs[key] = one
      else delete specs[key]
      const next: PlanPage = { ...row }
      if (Object.keys(specs).length) next.specs = specs
      else delete next.specs
      return next
    })
  )
}

/**
 * 往「当前选中的那一屏」加一个模块。左栏（Select.vue 的合并列）点一下就调这里。
 * 返回是否真的加进去了 —— 父组件据此决定要不要提示「先选一屏」。
 */
function addModule(key: string): boolean {
  if (!targetId.value) return false
  const page = props.pages.find((row) => row.id === targetId.value)
  if (!page || page.blocks.includes(key) || page.blocks.length >= MAX_PAGE_BLOCKS) return false
  addTo(targetId.value, key)
  return true
}

/** 当前选中的那一屏叫什么 —— 左栏要显示「正在往「X」里加」。 */
const targetTitle = computed(() => {
  if (!targetId.value) return ''
  const page = props.pages.find((row) => row.id === targetId.value)
  return page ? page.title || page.label || page.id : ''
})

defineExpose({ addModule, targetTitle })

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

const pageCount = computed(() => props.pages.length)

/* ------------------------------------------------------------ 实时预览（iframe） */

/**
 * 预览的防抖间隔。
 *
 * 后端渲染实测 ~10ms，看起来可以直接「改一下就发一次」——但这不只是渲染成本：
 * 每次都要重新内联一遍头像、把 138 KB 的 HTML 走一趟 HTTP，再让浏览器重新
 * 排版整个 iframe。用户拖一次模块会连发两三个 change 事件，所以宁可等手停下。
 * 700ms 比保存的 500ms 慢一拍：先存再预览，请求里带的是最新那份 plan。
 */
const PREVIEW_DEBOUNCE_MS = 700

const frame = ref<HTMLIFrameElement | null>(null)
/** 塞进 srcdoc 的 HTML；空串 = 还没渲染出来 */
const html = ref('')
const previewError = ref('')
const previewing = ref(false)
/** 预览失败过一次就别再自动重试，等用户点「重试」——否则后端一挂就每 700ms 打一次 */
const previewBroken = ref(false)

let previewTimer: ReturnType<typeof setTimeout> | null = null
/** 在飞请求的取消器：新的一次改动要把上一次还没回来的掐掉 */
let inflight: AbortController | null = null

function cancelPreviewTimer() {
  if (previewTimer !== null) {
    clearTimeout(previewTimer)
    previewTimer = null
  }
}

function abortInflight() {
  if (inflight !== null) {
    inflight.abort()
    inflight = null
  }
}

async function renderPreview() {
  cancelPreviewTimer()
  const id = props.reportId
  if (!id) return
  abortInflight()
  const ctrl = new AbortController()
  inflight = ctrl
  previewing.value = true
  previewError.value = ''
  try {
    //: 传 plan 的**拷贝**：这个对象在请求飞着的时候还会被用户改动，
    //: 直接引用会让 JSON.stringify 拍到一个改了一半的快照。
    const body = JSON.parse(JSON.stringify(props.plan)) as Plan
    const out = await previewHtml(id, body, props.template, ctrl.signal)
    html.value = out
    previewBroken.value = false
  } catch (err) {
    //: 被自己取消掉的那一次不算错 —— 后一次请求会给出结果
    if (err instanceof DOMException && err.name === 'AbortError') return
    previewError.value = err instanceof Error ? err.message : String(err)
    previewBroken.value = true
  } finally {
    if (inflight === ctrl) {
      inflight = null
      previewing.value = false
    }
  }
}

function schedulePreview() {
  if (previewBroken.value) return
  cancelPreviewTimer()
  previewTimer = setTimeout(() => {
    previewTimer = null
    void renderPreview()
  }, PREVIEW_DEBOUNCE_MS)
}

/** 用户点「重试」：清掉坏掉的标记再跑一次。 */
function retryPreview() {
  previewBroken.value = false
  previewError.value = ''
  void renderPreview()
}

/**
 * 点屏联动：把预览滚到对应那一屏。
 *
 * 引擎给每屏的 <section> 同时写了 id="sc-<id>" 与 data-scene="<id>"
 * （templates/_shared/engine.js:278-279），所以按 data-scene 找元素即可 ——
 * 不用碰 id，也不用担心 id 里的字符进 CSS 选择器要不要转义。
 */
function scrollPreviewTo(pageId: string) {
  const doc = frame.value?.contentWindow?.document
  if (!doc) return
  const hit = doc.querySelector('[data-scene="' + pageId + '"]')
  if (!hit) return
  //: 模板每屏都是 min-height:100dvh + scroll-snap-align:start（style.css:45-59），
  //: 所以滚到元素顶就等于翻到那一屏，不用算内部偏移。
  hit.scrollIntoView({ block: 'start', behavior: 'smooth' })
}

/** 预览里滚到哪一屏了（左边高亮用）。只看最后一屏跨过视口中线的。 */
const seenPageId = ref('')

/**
 * 预览**真的画出来了**哪些屏。
 *
 * 引擎排屏序时会把「一屏里的块全都没有数据」的屏整屏去掉
 * （templates/_shared/manifest.js:408-411 的 kept 过滤 + engine.js:31 blockAvailable），
 * 所以左边的屏卡数量通常会多于预览里的屏数。不标出来的话，用户点那一屏的标题
 * 会「点了没反应」，看起来像坏了。
 */
const renderedIds = ref<Set<string>>(new Set())
/** 预览至少成功载入过一次 —— 没载入过就别急着给人打「画不出来」的标。 */
const previewReady = ref(false)

function syncSeen() {
  const doc = frame.value?.contentWindow?.document
  if (!doc) return
  const rows = doc.querySelectorAll('[data-scene]')
  let current = ''
  for (const row of rows) {
    const top = (row as HTMLElement).getBoundingClientRect().top
    //: 顶边越过视口中线就算「看到这一屏了」；满屏翻页下相邻两屏不会同时满足。
    if (top <= doc.documentElement.clientHeight * 0.5) current = row.getAttribute('data-scene') || ''
  }
  seenPageId.value = current
}

/** 预览当前停在哪一屏的**人话**名字。引擎会跳过空屏，所以这一屏可能在左侧找不到。 */
const seenLabel = computed(() => {
  const id = seenPageId.value
  if (!id) return ''
  const index = props.pages.findIndex((row) => row.id === id)
  if (index < 0) return '第 ' + id + ' 屏'
  const page = props.pages[index]
  return '第 ' + (index + 1) + ' 屏 · ' + (page.title || page.label || page.id)
})

/**
 * iframe 载入完成后挂滚动监听。
 *
 * srcdoc 每次赋值都会重建内部文档，所以监听要在 load 里重挂 —— 挂在父页面的
 * document 上是收不到 iframe 内部滚动的。能拿到 contentWindow 是靠 sandbox 里
 * 的 allow-same-origin（这是这一版**特意选**的：联动只需要读一下内部 DOM）。
 */
function onFrameLoad() {
  syncSeen()
  const doc = frame.value?.contentWindow?.document
  if (!doc) return
  const rows = doc.querySelectorAll('[data-scene]')
  //: 只有真画出过屏才算「载入成功」：空 HTML / 骨架还没跑脚本时会查出 0 个，
  //: 那时候给整页打标是错的。
  if (rows.length) {
    const next = new Set<string>()
    for (const row of rows) {
      const id = row.getAttribute('data-scene')
      if (id) next.add(id)
    }
    renderedIds.value = next
    previewReady.value = true
  }
  //: passive：这个监听器只读不拦，别拖慢预览里的滚动
  doc.addEventListener('scroll', syncSeen, { passive: true })
}

/**
 * 这一屏在预览里画不出来吗？
 *
 * 判据只有一条：预览里没有这一屏。原因通常是这一屏的分析项**在本群没有数据**
 * （引擎的 blockAvailable 查 report.blocks.items），也可能是这些项在分析项区被关掉了。
 * 封面与结尾恒在，所以它们不会命中。
 */
function previewMissing(pageId: string): boolean {
  if (!previewReady.value) return false
  return !renderedIds.value.has(pageId)
}

onMounted(() => {
  void renderPreview()
})

onBeforeUnmount(() => {
  cancelPreviewTimer()
  abortInflight()
  const doc = frame.value?.contentWindow?.document
  if (doc) doc.removeEventListener('scroll', syncSeen)
})

//: plan 里已经含了 pages（buildPlan 把 pages 一起拼进去），所以只监听 plan，
//: 不再单独监听 props.pages —— 那会让同一次改动跑两遍预览。
watch(
  () => [props.plan, props.template, props.reportId],
  () => schedulePreview(),
  { deep: true }
)

//: 预览滚到新的一屏时，把左边的屏卡也滚进视野，用户才跟得上「现在看的是哪一屏」。
watch(seenPageId, (id) => {
  if (!id) return
  const row = document.querySelector('[data-pe-page="' + id + '"]')
  if (row instanceof HTMLElement) row.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
})

//: 点左边屏卡的「＋」是想往那一屏加东西，顺手把预览滚过去看看加在哪。
// 候选包是异步来的，第一次渲染时 pages 还是空的 —— 等它到齐再补一个默认目标。
watch(
  () => props.pages.length,
  (n) => {
    if (!targetId.value && n) targetId.value = props.pages[0].id
  }
)

watch(targetId, async (id) => {
  if (!id) return
  await nextTick()
  scrollPreviewTo(id)
})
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
      左边一栏是分析项与榜，这里是成品排版。把一个模块放进某一屏，它就出现在报告的那一屏里；
      没放进任何一屏的项不会出现在报告里（但仍然进候选包，随时能加回来）。
      <span v-if="!touched">现在用的是模板推荐的排版，动一下就由你接管。</span>
    </p>

    <div class="pe-grid">
      <!-- 左列：成品页（编辑入口）。模块列表在 Select.vue 的合并左栏里。 -->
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
          :class="{
            'pe-page-hot': overId === page.id,
            'pe-page-target': targetId === page.id,
            'pe-page-seen': seenPageId === page.id,
            'pe-page-miss': previewMissing(page.id)
          }"
          :data-pe-page="page.id"
          @dragover="onDragOver($event, page.id)"
          @dragleave="overId = ''"
          @drop="onDrop($event, page.id)"
        >
          <header class="pe-phead" @click="scrollPreviewTo(page.id)">
            <span class="pe-pno num">{{ index + 1 }}</span>
            <span class="pe-ptitle" :title="titleOfPage(page)">{{ titleOfPage(page) }}</span>
            <!-- 引擎会把「整屏的块都没数据」的屏去掉，所以左边的屏数常多于预览。
                 不标出来，用户点这一屏的标题会以为点了没反应。 -->
            <span
              v-if="previewMissing(page.id)"
              class="pe-pmiss tiny"
              title="这一屏的模块在本群没有数据（或全被关掉了），导出时同样不会出现"
            >
              预览里没有
            </span>
            <!-- 四个控件裹成一组：屏卡只有 260px 宽，散着放会各自折行，
                 现在它们要么整组留在标题同行，要么整组折到第二行并靠右。 -->
            <span class="pe-pctl">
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
                class="mini pe-pedit"
                type="button"
                :title="editId === page.id ? '收起标题与引言' : '改这一屏的标题与引言'"
                :class="{ on: editId === page.id, dirty: !!(page.title || page.lede) }"
                @click="toggleEdit(page.id)"
              >
                ✎
              </button>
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
            </span>
          </header>

          <!-- 整屏文案：标题显示在屏头上，引言在屏里。两处都属于排版，
               所以清空 = 删键退回模板默认，而不是存一个空串。 -->
          <div v-if="editId === page.id" class="pe-pedit-box">
            <label class="pe-field">
              <span class="tiny muted">这一屏的标题</span>
              <input
                class="input"
                type="text"
                :value="page.title ?? ''"
                :placeholder="page.label || page.id"
                :maxlength="MAX_PAGE_TEXT"
                @input="setPageText(page.id, 'title', $event)"
              />
            </label>
            <label class="pe-field">
              <span class="tiny muted">引言（标题下面那一句，留空就没有）</span>
              <input
                class="input"
                type="text"
                :value="page.lede ?? ''"
                placeholder="不写就沿用模板给的引言"
                :maxlength="MAX_PAGE_TEXT"
                @input="setPageText(page.id, 'lede', $event)"
              />
            </label>
            <!-- 逐模块的单位（PLAN-SELECT §2.3）：只有放上去的块才谈得上「换个单位说」。
                 渲染端只消费 unit，所以这里只开这一个口，不铺一屏输入框。 -->
            <div v-if="unitRows(page).length" class="pe-units">
              <span class="tiny muted">数字后面那个单位（留空 = 用它自带的）</span>
              <label v-for="key in unitRows(page)" :key="key" class="pe-unit-row">
                <span class="pe-unit-name" :title="moduleName(key)">{{ moduleName(key) }}</span>
                <input
                  class="input"
                  type="text"
                  :value="unitOfBlock(page, key)"
                  placeholder="默认"
                  :maxlength="MAX_SPEC_TEXT"
                  @input="setBlockUnit(page.id, key, $event)"
                />
              </label>
            </div>
            <p class="tiny muted pe-field-note">
              模板给的名字是「{{ page.label || page.id }}」。清空就退回它，不会存空标题。
            </p>
          </div>

          <div class="pe-blocks">
            <span
              v-for="key in page.blocks"
              :key="key"
              class="pe-chip"
              :class="{ 'pe-chip-off': off[key], 'pe-chip-wide': spanOf(page, key) > 1 }"
              draggable="true"
              :title="off[key] ? '这一项在分析项区被关掉了，放上去也画不出来' : moduleName(key)"
              @dragstart="onDragStart($event, key)"
            >
              {{ moduleName(key) }}
              <!-- 只有多列屏才谈得上「占几列」：1 列屏写它恒等于没写。 -->
              <select
                v-if="columnsOf(page) > 1"
                class="pe-chip-span"
                :value="spanOf(page, key)"
                :title="'这一块在这 ' + columnsOf(page) + ' 列的屏里横跨几列'"
                @change="setSpan(page.id, key, $event)"
                @click.stop
              >
                <option v-for="n in columnsOf(page)" :key="n" :value="n">{{ n }}列</option>
              </select>
              <button class="pe-chip-x" type="button" title="从这一屏拿掉" @click="removeFrom(page.id, key)">×</button>
            </span>
            <span v-if="!page.blocks.length" class="pe-empty tiny muted">
              空屏 —— 从左栏拖个模块进来，或者点「＋」再点左栏的模块。
            </span>
          </div>
        </div>

        <p v-if="!pages.length" class="tiny muted pe-none">
          一屏都没有了。报告会只剩封面与结尾 —— 想恢复就点上面的「回到模板排版」。
        </p>
      </div>

      <!-- 右栏：真的渲染一遍。取舍改了就重画，不用先导出才知道长什么样。
           sandbox 只给 allow-scripts + allow-same-origin：预览里的脚本本来就要跑
           （图表是 canvas 画的），同源权用来做点屏联动（读内部 DOM 的 data-scene）。
           这份 HTML 是后端从候选包渲染出来的自有内容，不引外部输入。 -->
      <aside class="pe-view">
        <div class="pe-view-tools">
          <span class="pe-view-tab on">预览</span>
          <span v-if="previewing" class="tiny muted pe-view-hint">正在重画…</span>
          <span v-else-if="html" class="tiny muted pe-view-hint">{{ seenLabel }}</span>
          <button class="mini" type="button" title="重新渲染一次" @click="retryPreview">重画</button>
        </div>

        <p v-if="previewError" class="tiny warn pe-view-err">
          预览没画出来：{{ previewError }}
          <button class="mini" type="button" @click="retryPreview">重试</button>
        </p>

        <!-- 390×844 = 手机竖屏。模板每屏都是 min-height:100dvh，所以在这么宽的
             iframe 里看到的断点与手机上完全一致；宽度放不下时整体等比缩小。 -->
        <div class="pe-view-frame">
          <iframe
            ref="frame"
            class="pe-view-iframe"
            title="报告预览"
            sandbox="allow-scripts allow-same-origin"
            :srcdoc="html"
            @load="onFrameLoad"
          ></iframe>
        </div>
        <p class="tiny muted pe-view-tip">
          这是拿当前取舍真画出来的一份报告，与导出走同一套渲染。点屏卡标题可以跳过去看。
          左边屏数常多于这里的屏数：整屏模块都没数据的屏会被引擎跳过，导出时也不会出现，
          它们标了「预览里没有」。
        </p>
        <!-- 预览框是手机宽度（390），而模板的多列规则写在 min-width:640px 断点里：
             设了 2–4 列 + 跨列，预览里看不出任何变化。不说明一句，用户会以为没生效。 -->
        <p v-if="hasMultiColumn" class="tiny muted pe-view-tip">
          有屏设成了多列。预览框是手机宽度，模板的多列规则写在 640px 以上——这里看不出跨列，
          导出的单文件在桌面/平板上才是多列。想确认就「导出单文件」看一眼。
        </p>
      </aside>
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
  /* 两栏：屏卡（自适应）+ 预览（手机宽度 390）。
     模块列表已经搬到 Select.vue 的合并左栏（PLAN-SELECT §P2），这里不再有模块库。
     窄屏在文件末尾的 @media 里退成单栏。 */
  grid-template-columns: minmax(0, 1fr) minmax(280px, 390px);
  gap: 14px;
  align-items: start;
}

.pe-pages {
  display: grid;
  gap: 8px;
  min-width: 0;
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
  /* 屏卡是 grid 容器，子项默认 min-width:auto —— 标题行里的 nowrap 元素会把整张卡
     撑到超出左列宽度，压到右边的预览栏底下。这条链上每一层都得能收缩。 */
  min-width: 0;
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

.pe-page-seen {
  border-style: solid;
  border-color: color-mix(in srgb, #4c8bf5 55%, var(--line, #d8dde6));
}

/* 预览里没有这一屏：引擎把整屏无数据的屏去掉了，这一行屏卡只是「留个位置」。 */
.pe-page-miss .pe-ptitle {
  opacity: 0.62;
}

.pe-pmiss {
  flex: none;
  padding: 1px 6px;
  border-radius: 999px;
  border: 1px dashed var(--line, #d8dde6);
  color: var(--muted, #7b8494);
  white-space: nowrap;
  font-size: 11px;
  cursor: help;
}

/* 屏卡标题行：序号 + 标题 + 动作。控件多、列又窄，所以允许换行 ——
   标题先占满第一行剩余宽度，控件到不下就折到第二行，不要把标题压成「1 年度表…」。 */
.pe-phead {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 6px;
  min-width: 0;
}

.pe-pno {
  font-size: 12px;
  opacity: 0.6;
}

.pe-ptitle {
  flex: 1 1 120px;
  min-width: 0;
  font-weight: 600;
  font-size: 13px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* 控件组整组靠右；放不下时整组折行，不会把标题挤没。 */
.pe-pctl {
  display: inline-flex;
  align-items: center;
  gap: 4px;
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

/* ✎ 开着时用实心边框；改过标题/引言的屏常驻一个小圆点，扫一眼能找出自己动过的屏。 */
.pe-pedit.on {
  border-color: var(--accent, #4c8bf5);
}

.pe-pedit.dirty:not(.on)::after {
  content: '';
  display: inline-block;
  width: 4px;
  height: 4px;
  margin-left: 2px;
  border-radius: 50%;
  background: var(--accent, #4c8bf5);
  vertical-align: middle;
}

/* 标题与引言的两个输入框：屏卡本来就窄，所以纵向排，标签在上。 */
.pe-pedit-box {
  display: grid;
  gap: 6px;
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid var(--line, #d8dde6);
  background: var(--surface-2, #f6f8fb);
}

.pe-field {
  display: grid;
  gap: 2px;
  min-width: 0;
}

.pe-field .input {
  width: 100%;
  min-width: 0;
  font-size: 12px;
}

.pe-field-note {
  margin: 0;
}

/* 逐模块单位：一行一块，名字在左、输入框在右。屏卡才 260px 宽，不能并排铺两列。 */
.pe-units {
  display: grid;
  gap: 3px;
  padding-top: 4px;
  border-top: 1px dashed var(--line, #d8dde6);
}

.pe-unit-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 84px;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.pe-unit-name {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  font-size: 12px;
}

.pe-unit-row .input {
  width: 100%;
  min-width: 0;
  font-size: 12px;
}

.pe-blocks {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  min-width: 0;
  min-height: 26px;
}

.pe-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  max-width: 100%;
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

/* 横跨多列的块：给个视觉区别，扫一眼能看出哪些不是单列。 */
.pe-chip-wide {
  border-color: var(--accent, #6b8cff);
  background: color-mix(in srgb, var(--accent, #6b8cff) 10%, var(--surface-2, #f6f8fb));
}

.pe-chip-span {
  border: 0;
  border-radius: 6px;
  background: color-mix(in srgb, currentColor 10%, transparent);
  color: inherit;
  font: inherit;
  font-size: 11px;
  padding: 0 2px;
  cursor: pointer;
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

  /* 单栏下再塞一份手机宽预览，只是把页面拉得更长 —— 帮不上排版。
     窄屏想看图就点导出，或者把窗口拉宽。 */
  .pe-view {
    display: none;
  }
}

/* ---------------------------------------------------------------- 右栏预览 */

.pe-view {
  display: grid;
  gap: 8px;
  align-content: start;
  position: sticky;
  /* 顶住视口顶部，滚屏卡时预览一直在旁边 */
  top: 12px;
}

.pe-view-tools {
  display: flex;
  align-items: center;
  gap: 6px;
}

.pe-view-tab {
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 12px;
  border: 1px solid var(--line, #d8dde6);
}

.pe-view-tab.on {
  border-color: var(--accent, #4c8bf5);
  color: var(--accent, #4c8bf5);
}

.pe-view-hint {
  margin: 0;
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pe-view-err {
  margin: 0;
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.pe-view-frame {
  border: 1px solid var(--line, #d8dde6);
  border-radius: 14px;
  overflow: hidden;
  background: #12141a;
  /* 390:844 ≈ 0.462 —— 手机上打开时看到的比例。 */
  aspect-ratio: 390 / 844;
  max-height: 72vh;
  /* 窄列时按宽度收缩，高度跟着比例走，不要撑破卡片 */
  width: 100%;
  margin-inline: auto;
}

.pe-view-iframe {
  display: block;
  width: 100%;
  height: 100%;
  border: 0;
}

.pe-view-tip {
  margin: 0;
}
</style>
