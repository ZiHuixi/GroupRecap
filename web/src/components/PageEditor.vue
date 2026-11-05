<script setup lang="ts">
// 模块化编辑器（PLAN-207 §5.3）：左半屏模块库、右半屏成品页预览。
//
// 三条铁律：
// ① pages 只描述**排版**（哪几屏 / 每屏放哪些块 / 几列 / 顺序），内容永远来自
//    候选包 + plan.blocks —— 这里不许改任何一项的开关或数值。
// ② 屏的顺序**以数组顺序为准**：引擎按 weight 降序排中间屏，所以每次改动都把
//    weight 重新编一遍，否则用户拖出来的顺序会被模板权重拽回去。
// ③ 手机端不能靠拖拽：点页面卡上的「＋」选中目标页，再点模块库里的模块即可加。
//
// ④ 右栏是**真的**渲染一遍：把界面上这份取舍 POST 给 /preview/{id}/html，
//    拿回自包含 HTML 塞进 iframe。试排版的成本从此是「看一眼」，不是「导一次」。
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { previewHtml } from '../api'
import type { BlockSpec, DesignUnit, Plan, PlanPage } from '../types'

const props = defineProps<{
  pages: PlanPage[]
  modules: BlockSpec[]
  units: DesignUnit[]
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

      <!-- 中栏：成品页（编辑入口） -->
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
            <span class="pe-ptitle">{{ page.title || page.label || page.id }}</span>
            <!-- 引擎会把「整屏的块都没数据」的屏去掉，所以左边的屏数常多于预览。
                 不标出来，用户点这一屏的标题会以为点了没反应。 -->
            <span
              v-if="previewMissing(page.id)"
              class="pe-pmiss tiny"
              title="这一屏的模块在本群没有数据（或全被关掉了），导出时同样不会出现"
            >
              预览里没有
            </span>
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
  /* 三栏：左模块库（固定窄列）、中屏卡（自适应）、右预览（手机宽度 390）。
     窄屏在文件末尾的 @media 里退成单栏 —— 那里顺手把预览藏掉，
     因为一屏放不下「模块库 + 屏卡 + 手机宽预览」三样。 */
  grid-template-columns: minmax(200px, 260px) minmax(0, 1fr) minmax(280px, 390px);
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

  /* 单栏下再塞一份手机宽预览，只是把页面拉得更长 —— 帮不上排版。 */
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
