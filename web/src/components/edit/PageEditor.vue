<script setup lang="ts">
// 主题真实预览：默认只显示当前屏，也可连续总览与交互试读。
// 使用 data-scene / data-mod / data-slot 读取主题几何，点击选中由父级
// 持久设置面板处理。拖放共用一个接收面，先确定目标，再交父级预览确认。
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { VueDraggable } from 'vue-draggable-plus'
import type { DraggableEvent, MoveEvent } from 'vue-draggable-plus'
import { previewHtml, fetchLayout } from '../../api/templates'
import { previewDocument } from '../../lib/preview-frame'
import type { LibraryDragPayload } from './LibraryPane.vue'
import type { BlockCatalog, LayoutResult, Plan, ThemeCatalog } from '../../types'
import { sourceRef } from '../../lib/output-ref'

/** 左栏拖出来的东西。结构由 LibraryPane 定义，这里只认字段。 */
export type DragPayload = LibraryDragPayload

const props = defineProps<{
  layout: LayoutResult | null
  selectedScene?: string
  selectedSlot?: number
  overview?: boolean
  interactive?: boolean
  /** 报告 id —— 预览接口按它找候选包 */
  context?: { scope?: 'group' | 'person'; member?: string }
  reportId: string
  /** 用哪个主题画；空 = 让后端按 plan / 默认主题挑 */
  template: string
  /** 界面上正在编辑的整份版式。预览渲染的就是这一份，不是盘上那份 */
  plan: Plan
  /** 主题素材库：判定兼容模块是否接受当前分析项 */
  catalog: ThemeCatalog | null
  blocks: BlockCatalog | null
  /** dragover 阶段浏览器不允许读取 dataTransfer 文本，因此由父组件传入当前载荷 */
  dragPayload: DragPayload | null
}>()

const emit = defineEmits<{
  (e: 'enlarge'): void
  (e: 'history', direction: 'undo' | 'redo'): void
  /** 打开齿轮面板。slot = -1 表示这一屏的背景模块 */
  (e: 'gear', sceneId: string, slot: number, anchor: { x: number; y: number }): void
  /** 删掉这一屏（slot = -1）或这一屏里的某个槽 */
  (e: 'remove', sceneId: string, slot: number): void
  /** 在第 index 屏之前插一屏；payload 不为空说明是拖进来的 */
  (e: 'insert', index: number, payload: DragPayload | null): void
  /** 把一个模块/分析项放到某一屏的某个槽里 */
  (e: 'assign', sceneId: string, slot: number, payload: DragPayload): void
  /** 拖到已有模块上：换模块（同档位内） */
  (e: 'swap', sceneId: string, slot: number, payload: DragPayload): void
}>()

/** Scene 已在父级防抖解析；轻量合并后直接更新主题运行时。 */
const PREVIEW_DEBOUNCE_MS = 60

/* --------------------------------------------------------- 预览（双缓冲） */
//
// 常规修改直接用新 Scene 更新已加载的舞台。换报告、主题、成员以及退出试读
// 时才重建文档，并在后方 iframe 就绪后切换，避免拆文档造成白屏。

type Side = 'a' | 'b'

const frameA = ref<HTMLIFrameElement | null>(null)
const frameB = ref<HTMLIFrameElement | null>(null)
const htmlA = ref('')
const htmlB = ref('')
/** 当前可见、且挂着监听的那一层。 */
const frontSide = ref<Side>('a')
/** 正在加载的那一层；它的 load 事件才代表「新画面好了」。 */
let pendingSide: Side | null = null
/** 两层各自已经装好的内容，用来判定「内容没变就别重画」。 */
const loadedText: Record<Side, string> = { a: '', b: '' }
const sourceText: Record<Side, string> = { a: '', b: '' }
let readyToken = ''
let runtimeKey=''
const runtimeKeys:Record<Side,string>={a:'',b:''}
let personalPlanKey=''
const personalPlanKeys:Record<Side,string>={a:'',b:''}
function onPreviewReady(event: MessageEvent) {
  const side=pendingSide
  if (side && event.source===sideFrame(side)?.contentWindow && event.data?.type==='groupreport-preview-ready' && event.data.token===readyToken) onFrameLoad(side)
}
window.addEventListener('message',onPreviewReady)
onBeforeUnmount(()=>window.removeEventListener('message',onPreviewReady))

const busy = ref(false)
const previewError = ref('')
/** 出错后停止自动重试，避免每次按键都再撞一次 503。 */
const previewBroken = ref(false)
/** 预览至少成功画出过屏 —— 没画过就别急着给人打「画不出来」的标。 */
const rendered = ref(false)
const hotFilled = ref(false)

let timer = 0
let leaveTimer = 0
let inflight: AbortController | null = null
/** 拖动期间不重画（画面正在被指着看），拖完补一次。 */
let needRepaint = false

function sideFrame(side: Side): HTMLIFrameElement | null {
  return side === 'a' ? frameA.value : frameB.value
}

function sideDoc(side: Side): Document | null {
  return sideFrame(side)?.contentWindow?.document ?? null
}

function docOf(): Document | null {
  return sideDoc(frontSide.value)
}

function cancelTimer() {
  if (timer) {
    window.clearTimeout(timer)
    timer = 0
  }
}

function abortInflight() {
  if (inflight) {
    inflight.abort()
    inflight = null
  }
}

function otherSide(side: Side): Side {
  return side === 'a' ? 'b' : 'a'
}

async function renderPreview(force = false) {
  if (!props.reportId) return
  if (previewBroken.value) return
  if (!props.layout || props.layout.scope!==(props.context?.scope || 'group') || props.layout.member!==(props.context?.member || null)) return
  //: 拖动时冻结画面 —— 否则指针底下的 DOM 被换掉，落点判定瞬间失效。
  if (props.dragPayload) {
    needRepaint = true
    return
  }
  abortInflight()
  const controller = new AbortController()
  inflight = controller
  busy.value = true
  previewError.value = ''
  try {
    const doc=docOf(), win=doc?.defaultView as (Window & {__REPORT_LAYOUT__?:unknown; __REPORT_DATA__?:{personalLayout?:unknown};QQ_STAGE?:{start:()=>void}})|null
    if (!force && !pendingSide && rendered.value && win?.QQ_STAGE && props.layout && runtimeKey===JSON.stringify([props.reportId,props.template,props.context?.scope,props.context?.member])) {
      const personalKey=JSON.stringify(props.plan.personal || null)
      if(props.context?.scope!=='person' && personalKey!==personalPlanKey && win.__REPORT_DATA__){
        const personal=await fetchLayout(props.reportId,props.plan,props.template,controller.signal,{scope:'person',member:props.context?.member})
        if(controller.signal.aborted)return
        win.__REPORT_DATA__.personalLayout=personal
        personalPlanKey=personalKey
        personalPlanKeys[frontSide.value]=personalKey
      }
      capturePreviewPosition()
      win.__REPORT_LAYOUT__=JSON.parse(JSON.stringify(props.layout))
      if(props.context?.scope==='person' && win.__REPORT_DATA__)win.__REPORT_DATA__.personalLayout=win.__REPORT_LAYOUT__
      win.QQ_STAGE.start()
      sourceText[frontSide.value]=''
      pendingSide=frontSide.value
      onFrameLoad(frontSide.value)
      return
    }
    const text = await previewHtml(props.reportId, props.plan, props.template, controller.signal, props.context, props.layout || undefined)
    if (controller.signal.aborted) return
    const target = otherSide(frontSide.value)
    //: 内容与隐藏层里已经装好的一模一样 —— 直接换层，零成本，也不闪。
    if (!force && loadedText[target] === text) {
      switchFront(target)
      return
    }
    personalPlanKeys[target]=JSON.stringify(props.plan.personal || null)
    runtimeKeys[target]=JSON.stringify([props.reportId,props.template,props.context?.scope,props.context?.member])
    capturePreviewPosition()
    pendingSide = target
    readyToken=crypto.randomUUID()
    sourceText[target]=text
    const document=previewDocument(text,readyToken)
    if (target === 'a') htmlA.value = document
    else htmlB.value = document
  } catch (err) {
    if (controller.signal.aborted) return
    if (err instanceof DOMException && err.name === 'AbortError') return
    previewBroken.value = true
    previewError.value = err instanceof Error ? err.message : '预览没能画出来'
  } finally {
    if (inflight === controller) {
      inflight = null
      busy.value = false
    }
  }
}

function schedulePreview() {
  cancelTimer()
  if (previewBroken.value) return
  if (props.dragPayload) {
    needRepaint = true
    return
  }
  timer = window.setTimeout(() => {
    timer = 0
    void renderPreview()
  }, PREVIEW_DEBOUNCE_MS)
}

function retryPreview() {
  previewBroken.value = false
  previewError.value = ''
  void renderPreview()
}

/** 把可见层切到 side，并把 iframe 内的监听搬过去。 */
function switchFront(side: Side) {
  if (frontSide.value === side) return
  frontSide.value = side
  const doc = sideDoc(side)
  if (doc) attachDoc(doc)
  hotEl = null
  hot.value = null
  hotFilled.value = false
  seam.value = null
}

/* --------------------------------------------------------------- 坐标换算 */

/**
 * 父文档指针坐标 → iframe 视口坐标。
 *
 * 手机框整体用 CSS zoom 缩过（见 .pe-phone），iframe 自己在框里是 page.width × page.height，
 * 所以指针的 clientX/clientY 必须除以实际缩放比才能拿去 elementFromPoint。
 * 缩放比现量：框的实测宽度 / phoneW —— 这样连浏览器页面缩放一起算进去。
 */
/**
 * 画布一页多大，取清单里的 `page.width` / `page.height`。
 *
 * 主题自己声明它一页多大，编辑器不该替它决定：写死 390×844 的话，一个 360×800
 * 或 414×896 的主题在编辑器里会被拉变形，落点坐标也跟着偏。缺省回落到 390×844
 * （标准 §6.2 的示例尺寸），这样清单没写 page 时也不会算错。
 */
const phoneW = computed(() => {
  const w = props.catalog?.page?.width
  return Number.isFinite(w) && (w as number) > 0 ? Math.round(w as number) : 390
})
const phoneH = computed(() => {
  const h = props.catalog?.page?.height
  return Number.isFinite(h) && (h as number) > 0 ? Math.round(h as number) : 844
})

const boxW = ref(0)
const boxH = ref(0)

const phoneScale = computed(() => {
  if (!boxW.value || !boxH.value) return 1
  const byW = (boxW.value - 40) / phoneW.value
  return Math.max(0.2, Math.min(1, byW))
})
const zoomPercent = ref(100)
const displayScale = computed(() => phoneScale.value * zoomPercent.value / 100)
const displayPercent = computed(() => Math.round(displayScale.value * 100))

const canvas = ref<HTMLElement | null>(null)

function toFramePoint(clientX: number, clientY: number): { x: number; y: number } | null {
  const el = canvas.value
  if (!el) return null
  const rect = el.getBoundingClientRect()
  const scale = rect.width / phoneW.value
  if (!scale) return null
  return { x: (clientX - rect.left) / scale, y: (clientY - rect.top) / scale }
}

/* ------------------------------------------------------- 画面上那几个浮标 */

/** 鼠标停在哪一处。sceneId + slot（slot = -1 表示整屏或背景模块）。 */
const hot = ref<{ sceneId: string; slot: number; remove: number; top: number; left: number } | null>(null)
/** 手指/鼠标离哪条缝最近。index = 插到第几屏之前。 */
const seam = ref<{ index: number; y: number } | null>(null)

let hotEl: HTMLElement | null = null
let hotSceneId = ''
let hotSlot = -1
/** 点 ✕ 时报给父组件的落点。整屏是 -1（删整页），槽位页是槽号。 */
let hotRemove = -1

const CHIP_W = 62
/** 离开 iframe 后多久才真的收起浮标 —— 够人把指针挪到按钮上。 */
const LEAVE_GRACE_MS = 260
/** 指针离屏边界多近算「想插在这里」。 */
const SEAM_PAD = 26
/**
 * 拖动时，指针落在两屏之间的空隙里、离最近的缝多远以内才算「要插屏」。
 * 空隙本身约 48px（.pe-bleed 上下各 24px），取 48 刚好覆盖整段空隙。
 */
const SEAM_REACH = 48
/** 指针贴到画布上下边缘多近开始自动滚动。 */
const EDGE_SCROLL = 56
const EDGE_SPEED = 18

let previewAnchor: { sceneId: string; offset: number; scrollTop: number } | null = null

function capturePreviewPosition() {
  const doc = docOf()
  const scroller = doc?.scrollingElement
  if (!doc || !scroller) return
  const scenes = Array.from(doc.querySelectorAll<HTMLElement>('[data-scene]'))
  const visible = scenes.find((scene) => scene.getBoundingClientRect().bottom > 0) ?? scenes[0]
  previewAnchor = visible
    ? { sceneId: visible.dataset.scene ?? '', offset: -visible.getBoundingClientRect().top, scrollTop: scroller.scrollTop }
    : { sceneId: '', offset: 0, scrollTop: scroller.scrollTop }
}

function restorePreviewPosition(doc: Document) {
  const anchor = previewAnchor
  previewAnchor = null
  const scroller = doc.scrollingElement
  if (!anchor || !scroller) return
  const scene = anchor.sceneId
    ? Array.from(doc.querySelectorAll<HTMLElement>('[data-scene]')).find((node) => node.dataset.scene === anchor.sceneId)
    : null
  const top = scene
    ? scene.getBoundingClientRect().top + scroller.scrollTop - anchor.offset
    : Math.min(anchor.scrollTop, scroller.scrollHeight - scroller.clientHeight)
  scroller.scrollTo({ top: Math.max(0, top), behavior: 'instant' })
}

/**
 * 重算当前浮标的坐标。滚动、载入、改版式之后都要来一次。
 *
 * 量值直接拿来用，**不用换算**：浮标层与 iframe 一起放在同一个手机框里，
 * 两者铺满同一个盒子，iframe 自己的坐标系就是浮标层的坐标系。
 */
function placeHot() {
  if (!hotEl || !hotEl.isConnected) {
    hot.value = null
    return
  }
  const rect = hotEl.getBoundingClientRect()
  const max = phoneW.value - CHIP_W - 8
  hot.value = {
    sceneId: hotSceneId,
    slot: hotSlot,
    remove: hotRemove,
    //: 顶到屏的上沿之外就收进来，免得按钮跑到画面外点不到
    top: Math.max(2, rect.top + 6),
    left: Math.max(2, Math.min(rect.right - CHIP_W - 6, max))
  }
}

/**
 * 这个节点是元素吗。
 *
 * 不能写 `node instanceof HTMLElement`：跨 realm 的 instanceof 判定为 false。
 * iframe 里的元素属于另一个 window，它身上的 HTMLElement 不是本文件的这个构造函数，
 * 于是 `hit instanceof HTMLElement` 恒假、pick() 永远返回 null —— 悬停浮标一次都不出现。
 * 这个坑 typecheck 与单测都测不出来，只有真浏览器里点才看得见（实测踩过）。
 */
function isEl(node: unknown): node is HTMLElement {
  return !!node && typeof node === 'object' && (node as HTMLElement).nodeType === 1
}

/** 主题给这一屏声明了几档。 */
function tierOf(scene: HTMLElement): string {
  return scene.getAttribute('data-tier') || 'full'
}

/** 屏列表缓存：DOM 只在 load 与结构操作后变，没必要每帧查一遍。 */
let sceneCache: { doc: Document; rows: HTMLElement[] } | null = null

function scenesOf(doc: Document): HTMLElement[] {
  if (sceneCache && sceneCache.doc === doc) return sceneCache.rows
  const rows = Array.from(doc.querySelectorAll<HTMLElement>('[data-scene]'))
  sceneCache = { doc, rows }
  return rows
}

function invalidateScenes() {
  sceneCache = null
}

/* ------------------------------------------------------------- 落点判定 */

/** 一个候选落点。kind = 'slot' 落在屏内某处，'seam' 落在两屏之间。 */
interface DropHit {
  kind: 'slot' | 'seam'
  /** 第几屏（0 基） */
  index: number
  sceneId: string
  slot: number
  tier: string
  /** 落点处已有的模块 id（空格子为空串） */
  moduleId: string
  top: number
  left: number
  width: number
  height: number
  filled: boolean
}

/**
 * 指针 → 唯一的落点。规则见文件头①②③。
 *
 * 之所以要「唯一」：旧实现里上百个容器各自判断自己要不要接，最终谁接取决于
 * DOM 顺序，用户因此根本没法建立肌肉记忆。这里一次算一个，说到做到。
 */
function resolveHit(doc: Document, x: number, y: number): DropHit | null {
  const rows = scenesOf(doc)
  if (!rows.length) return null
  const el = doc.elementFromPoint(x, y)
  const node = isEl(el) ? el : null

  const scene = node?.closest('[data-scene]') as HTMLElement | null
  if (isEl(scene) && rows.includes(scene)) {
    const index = rows.indexOf(scene)
    const tier = tierOf(scene)
    const sceneId = scene.getAttribute('data-scene') || ''

    //: ① 模块上 —— 替换它
    const mod = node?.closest('[data-mod]') as HTMLElement | null
    if (isEl(mod) && scene.contains(mod)) {
      const slotNode = mod.closest('[data-slot]') as HTMLElement | null
      const slot = isEl(slotNode) ? Number(slotNode.getAttribute('data-slot')) || 0 : slotOf(scene, mod)
      const rect = mod.getBoundingClientRect()
      return {
        kind: 'slot', index, sceneId, slot, tier,
        moduleId: mod.getAttribute('data-mod') || '',
        top: rect.top, left: rect.left, width: rect.width, height: rect.height,
        filled: true
      }
    }

    //: ② 空槽上 —— 填进去
    const slotEl = node?.closest('[data-slot]') as HTMLElement | null
    if (isEl(slotEl) && scene.contains(slotEl)) {
      const slot = Number(slotEl.getAttribute('data-slot')) || 0
      const rect = slotEl.getBoundingClientRect()
      const child = slotEl.querySelector('[data-mod]')
      return {
        kind: 'slot', index, sceneId, slot, tier,
        moduleId: isEl(child) ? child.getAttribute('data-mod') || '' : '',
        top: rect.top, left: rect.left, width: rect.width, height: rect.height,
        filled: isEl(child)
      }
    }

    //: ③ 屏内空白 —— 这一屏的背景模块
    const bg = scene.querySelector('[data-bg]')
    const anchor = isEl(bg) ? bg : scene
    const rect = anchor.getBoundingClientRect()
    return {
      kind: 'slot', index, sceneId, slot: -1, tier,
      moduleId: anchor.getAttribute('data-bg') || '',
      top: rect.top, left: rect.left, width: rect.width, height: rect.height,
      filled: true
    }
  }

  //: ④ 屏外（两屏之间的空隙）—— 才轮到缝
  let best: { index: number; y: number; dist: number } | null = null
  for (let i = 0; i < rows.length; i += 1) {
    const top = rows[i].getBoundingClientRect().top
    const dist = Math.abs(top - y)
    if (!best || dist < best.dist) best = { index: i, y: top, dist }
  }
  const lastBottom = rows[rows.length - 1].getBoundingClientRect().bottom
  const distEnd = Math.abs(lastBottom - y)
  if (!best || distEnd < best.dist) best = { index: rows.length, y: lastBottom, dist: distEnd }
  if (!best || best.dist > SEAM_REACH) return null
  return {
    kind: 'seam', index: best.index, sceneId: '', slot: -1, tier: '', moduleId: '',
    top: best.y - 9, left: 0, width: phoneW.value, height: 18, filled: false
  }
}

/** 这个元素属于第几槽。-1 = 背景模块。整屏没有槽，屏里那个模块按第 0 个实例算。 */
function slotOf(scene: HTMLElement, node: HTMLElement): number {
  if (node.hasAttribute('data-bg')) return -1
  const slotNode = node.closest('[data-slot]')
  if (isEl(slotNode) && scene.contains(slotNode)) return Number(slotNode.getAttribute('data-slot')) || 0
  const mods = scene.querySelectorAll('[data-mod]')
  for (let i = 0; i < mods.length; i += 1) {
    if (mods[i] === node) return i
  }
  return -1
}

/**
 * 点 ✕ 时该报给父组件的落点。
 *
 * 与 `slotOf` 分开是因为两者问的不是一件事：齿轮面板要的是「第几个实例」
 * （整屏那一页就是第 0 个），删除要的是「删什么」（整屏只能删整页）。
 * 以前删除直接复用实例号，于是整屏页得到 slot=0，父组件走「清空第 0 槽」那条
 * 分支 —— 而整屏的 plan 里根本没有 modules 数组，分支静默 return，点了没反应（实测踩过）。
 */
function removalSlotOf(scene: HTMLElement, node: HTMLElement): number {
  if (tierOf(scene) === 'full') return -1
  return slotOf(scene, node)
}

/** 兼容范围只由 accepts 声明；模板模块不接受替换数据源。 */
function acceptsModule(moduleId: string, source: string): boolean {
  const catalog = props.catalog
  if (!catalog) return true
  const mod = catalog.modules.find((row) => row.id === moduleId)
  if (!mod) return true
  if (!mod.accepts.length) return false
  const ref = sourceRef(source)
  const item = props.blocks?.items.find((row) => row.key === ref.itemId)
  return mod.accepts.some((rule) => {
    if (rule.startsWith('prim:') || rule.startsWith('domain:')) {
      if (ref.outputId !== 'main' || !item) return false
      return rule === 'prim:' + item.prim || rule === 'domain:' + item.domain
    }
    const accepted = sourceRef(rule)
    return accepted.itemId === ref.itemId && accepted.outputId === ref.outputId
  })
}

function canDrop(hit: DropHit, payload: DragPayload): { allowed: boolean; reason: string } {
  if (hit.kind === 'seam') {
    if (payload.kind === 'group' || payload.kind === 'slotModule') return { allowed: true, reason: '' }
    if (payload.kind === 'module' && payload.tier === 'full') return { allowed: true, reason: '' }
    return { allowed: false, reason: '半屏或三分模块要先放进对应的槽位模块' }
  }
  if (payload.kind !== 'module') return { allowed: false, reason: '模块组和槽位模块只能放在两屏之间' }
  if (payload.tier !== hit.tier) {
    return { allowed: false, reason: tierName(hit.tier) + '屏放不下' + tierName(payload.tier) + '模块' }
  }
  if (payload.source && !acceptsModule(payload.id, payload.source)) {
    return { allowed: false, reason: '这个兼容模块不接受这项分析数据' }
  }
  return { allowed: true, reason: '' }
}

const TIER_TEXT: Record<string, string> = { full: '整屏', half: '二分', third: '三分' }

function tierName(tier: string): string {
  return TIER_TEXT[tier] ?? tier
}

function moduleLabel(id: string): string {
  if (!id) return ''
  const mod = props.catalog?.modules.find((row) => row.id === id)
  return mod?.label || id
}

/** 落点说明：拖的时候跟着指针走的那句话。 */
function describeHit(hit: DropHit, payload: DragPayload, allowed: boolean, reason: string): string {
  if (!allowed) return reason
  if (hit.kind === 'seam') {
    return '在第 ' + (hit.index + 1) + ' 屏之前插入'
  }
  //: 整屏没有「槽」这个概念：一页就是一个模块。别说成「第 1 槽」——
  //: 用户会以为自己漏掉了一个可以填内容的位置。
  const where = hit.tier === 'full'
    ? '第 ' + (hit.index + 1) + ' 屏'
    : '第 ' + (hit.index + 1) + ' 屏' + (hit.slot >= 0 ? ' · 第 ' + (hit.slot + 1) + ' 槽' : ' · 背景')
  if (payload.kind === 'module' && hit.filled) {
    return where + ' · 替换 ' + (moduleLabel(hit.moduleId) || '当前模块')
  }
  if (payload.kind === 'module') return where + ' · 放入 ' + (moduleLabel(payload.id) || '模块')
  return where
}

/* ----------------------------------------------------------- 拖动中的状态 */

/** 当前命中的落点 + 判定结果。null = 指针不在任何可放位置。 */
const dropHint = ref<{
  hit: DropHit
  allowed: boolean
  reason: string
  label: string
} | null>(null)
/** 指针在手机框坐标系里的位置，用来把标签挂在指针旁边。 */
const pointer = ref<{ x: number; y: number } | null>(null)

let autoScrollTimer = 0

function stopAutoScroll() {
  if (autoScrollTimer) {
    window.clearInterval(autoScrollTimer)
    autoScrollTimer = 0
  }
}

/** 指针贴住画布上下边缘时自动滚预览 —— 不然拖不到下面的屏。 */
function updateAutoScroll(clientY: number) {
  const el = canvas.value
  if (!el) return
  const rect = el.getBoundingClientRect()
  const doc = docOf()
  const scroller = doc?.scrollingElement
  if (!scroller) return
  let delta = 0
  if (clientY < rect.top + EDGE_SCROLL) delta = -EDGE_SPEED
  else if (clientY > rect.bottom - EDGE_SCROLL) delta = EDGE_SPEED
  if (!delta) {
    stopAutoScroll()
    return
  }
  if (autoScrollTimer) return
  autoScrollTimer = window.setInterval(() => {
    const d = docOf()?.scrollingElement
    if (!d) {
      stopAutoScroll()
      return
    }
    d.scrollTop += delta
  }, 30)
}

/** 拖动中：算唯一落点、更新高亮与文案。父文档坐标，因为拖拽事件在父文档上。 */
function trackDrag(clientX: number, clientY: number) {
  const payload = props.dragPayload
  if (!payload) return
  const doc = docOf()
  if (!doc) return
  const p = toFramePoint(clientX, clientY)
  if (!p) {
    //: 指针已经不在这块画布上（比如又拖回左边内容库）—— 必须把上一次的落点清掉，
    //: 否则放手时会拿一个过期的落点去提交，用户只是把条目拖回去，画布却自己多了一屏。
    dropHint.value = null
    pointer.value = null
    stopAutoScroll()
    return
  }
  pointer.value = p
  updateAutoScroll(clientY)
  const hit = resolveHit(doc, p.x, p.y)
  if (!hit) {
    dropHint.value = null
    return
  }
  const verdict = canDrop(hit, payload)
  dropHint.value = {
    hit,
    allowed: verdict.allowed,
    reason: verdict.reason,
    label: describeHit(hit, payload, verdict.allowed, verdict.reason)
  }
}

function onDragMove(event: MouseEvent | TouchEvent) {
  const point = 'touches' in event ? event.touches[0] : event
  if (!point) return
  trackDrag(point.clientX, point.clientY)
}

function commitDrop(payload: DragPayload) {
  const hint = dropHint.value
  dropHint.value = null
  pointer.value = null
  stopAutoScroll()
  if (!hint || !hint.allowed) return
  if (hint.hit.kind === 'seam') {
    emit('insert', hint.hit.index, payload)
    return
  }
  if (payload.kind !== 'module') return
  if (payload.source) emit('assign', hint.hit.sceneId, hint.hit.slot, payload)
  else emit('swap', hint.hit.sceneId, hint.hit.slot, payload)
}

/* --------------------------------------------------------- iframe 内监听 */

let moveRaf = 0
let pendingMove: { x: number; y: number } | null = null

function onFrameMove(event: MouseEvent) {
  //: 拖动时指针事件被接收面接管，这里不参与
  if (props.dragPayload) return
  if (leaveTimer) {
    window.clearTimeout(leaveTimer)
    leaveTimer = 0
  }
  pendingMove = { x: event.clientX, y: event.clientY }
  //: 每帧最多算一次 —— 原来每次 mousemove 都全量查 DOM，二十几屏就是几十次强制布局
  if (!moveRaf) moveRaf = window.requestAnimationFrame(applyMove)
}

function applyMove() {
  moveRaf = 0
  const point = pendingMove
  pendingMove = null
  const doc = docOf()
  if (!point || !doc) return
  const el = doc.elementFromPoint(point.x, point.y)
  const node = isEl(el) ? el : null
  const scene = node?.closest('[data-scene]') as HTMLElement | null
  if (!isEl(scene)) {
    hotEl = null
    hot.value = null
    hotFilled.value = false
    seam.value = nearestSeam(point.y)
    return
  }
  const owner = node?.closest('[data-mod],[data-bg],[data-slot]') as HTMLElement | null
  if (isEl(owner) && scene.contains(owner)) {
    hotEl = owner
    hotSceneId = scene.getAttribute('data-scene') || ''
    hotSlot = slotOf(scene, owner)
    hotRemove = removalSlotOf(scene, owner)
    hotFilled.value = owner.hasAttribute('data-mod') || !!owner.querySelector('[data-mod]')
  } else {
    const bg = scene.querySelector('[data-bg]')
    hotEl = isEl(bg) ? bg : scene
    hotSceneId = scene.getAttribute('data-scene') || ''
    hotSlot = bg ? -1 : 0
    hotRemove = -1
    hotFilled.value = true
  }
  placeHot()
  seam.value = nearestSeam(point.y)
}

function nearestSeam(y: number): { index: number; y: number } | null {
  const doc = docOf()
  if (!doc) return null
  const rows = scenesOf(doc)
  if (!rows.length) return null
  let best: { index: number; y: number; dist: number } | null = null
  for (let i = 0; i < rows.length; i += 1) {
    const top = rows[i].getBoundingClientRect().top
    const dist = Math.abs(top - y)
    if (dist <= SEAM_PAD && (!best || dist < best.dist)) best = { index: i, y: top, dist }
  }
  const lastBottom = rows[rows.length - 1].getBoundingClientRect().bottom
  if (Math.abs(lastBottom - y) <= SEAM_PAD && (!best || Math.abs(lastBottom - y) < best.dist)) {
    best = { index: rows.length, y: lastBottom, dist: Math.abs(lastBottom - y) }
  }
  return best ? { index: best.index, y: best.y } : null
}

/**
 * 指针离开 iframe。
 *
 * **不能立刻收起浮标**：浮标画在父文档、压在 iframe 上面，指针朝它移过去的**那一刻**
 * iframe 自己先收到 mouseleave —— 按钮于是从 DOM 里被删掉，人根本没机会点到它。
 * （无头 Chrome 实测：日志恰好是 mousemove → mouseleave，而指针正压在按钮上。）
 *
 * 所以先等一拍：真移到浮标上，pe-chips 的 mouseenter 会取消这次收起；
 * 真的离开了，这一拍之后才收。onStageLeave 仍是离开整个区块的兜底。
 */
function onFrameLeave() {
  if (leaveTimer) window.clearTimeout(leaveTimer)
  leaveTimer = window.setTimeout(() => {
    leaveTimer = 0
    hotEl = null
    hot.value = null
    seam.value = null
  }, LEAVE_GRACE_MS)
}

/** 指针落在浮标上 —— 撤销刚才那次「要收起」。 */
function onChipEnter() {
  if (leaveTimer) {
    window.clearTimeout(leaveTimer)
    leaveTimer = 0
  }
}

let scrollRaf = 0

function onFrameScroll() {
  if (scrollRaf) return
  scrollRaf = window.requestAnimationFrame(() => {
    scrollRaf = 0
    placeHot()
    const doc = docOf()
    if (doc && seam.value) seam.value = nearestSeam(seam.value.y) ?? seam.value
  })
}

let attachedDoc: Document | null = null

function applySelection(doc: Document) {
  for (const scene of doc.querySelectorAll<HTMLElement>('[data-scene]')) {
    const active = !props.selectedScene || scene.dataset.scene === props.selectedScene
    const wrapper = scene.parentElement?.classList.contains('pe-bleed') ? scene.parentElement : scene
    wrapper.style.display = props.overview || active ? '' : 'none'
    scene.querySelectorAll('[data-mod]').forEach((node,index) => node.classList.toggle('pe-selected',active && index === (props.selectedSlot ?? 0) && !props.interactive))
  }
  doc.documentElement.classList.toggle('pe-interactive',!!props.interactive)
  doc.documentElement.classList.toggle('pe-single',!props.overview)
  invalidateScenes()
  if (!props.overview) doc.scrollingElement?.scrollTo({top:0,behavior:'instant'})
  doc.defaultView?.dispatchEvent(new Event('resize'))
}
function onFrameClick(event: MouseEvent) {
  if (props.interactive) return
  event.preventDefault(); event.stopPropagation()
  const node = event.target as HTMLElement | null
  const scene = node?.closest<HTMLElement>('[data-scene]')
  if (!scene) return
  const module = node?.closest('[data-mod]')
  const modules = [...scene.querySelectorAll('[data-mod]')]
  const slotNode = node?.closest<HTMLElement>('[data-slot]')
  const slot = slotNode ? Number(slotNode.dataset.slot) : Math.max(0,modules.indexOf(module!))
  emit('gear',scene.dataset.scene || '',slot,{x:0,y:0})
}
function onFrameKey(event: KeyboardEvent) {
  const target=event.target as HTMLElement|null
  if(target?.closest('input,textarea,select,[contenteditable=true]'))return
  if((event.ctrlKey || event.metaKey) && ['z','y'].includes(event.key.toLowerCase())){
    event.preventDefault();emit('history',event.shiftKey || event.key.toLowerCase()==='y'?'redo':'undo')
  }
}

function attachDoc(doc: Document) {
  if (attachedDoc === doc) return
  detachDoc()
  doc.addEventListener('mousemove', onFrameMove, { passive: true })
  doc.addEventListener('mouseleave', onFrameLeave, { passive: true })
  doc.addEventListener('scroll', onFrameScroll, { passive: true })
  doc.addEventListener('click',onFrameClick,true)
  doc.addEventListener('keydown',onFrameKey,true)
  attachedDoc = doc
}

function detachDoc() {
  const doc = attachedDoc
  attachedDoc = null
  if (!doc) return
  doc.removeEventListener('mousemove', onFrameMove)
  doc.removeEventListener('mouseleave', onFrameLeave)
  doc.removeEventListener('scroll', onFrameScroll)
  doc.removeEventListener('click',onFrameClick,true)
  doc.removeEventListener('keydown',onFrameKey,true)
}

/**
 * 新文档画好了。srcdoc 每次赋值都会重建内部文档，所以监听要在这里重挂。
 *
 * 只处理「我等的就是这一层」的那次 load —— 另一层有自己的 load，不该插手。
 */
function onFrameLoad(side: Side) {
  if (pendingSide !== side) return
  const doc = sideDoc(side)
  if (!doc || doc.documentElement.dataset.editorPreview!==readyToken) return
  pendingSide = null
  runtimeKey=runtimeKeys[side]
  personalPlanKey=personalPlanKeys[side]

  //: 屏与屏之间留出可见的空隙：拖放到缝里时才有个明确的目标
  doc.getElementById('editor-preview-style')?.remove()
  const bleedStyle = doc.createElement('style')
  bleedStyle.id='editor-preview-style'
  bleedStyle.textContent = `
    html, body { background: #e8eaed !important; }
    .pe-bleed { position: relative; padding: 24px 0; }
    .pe-bleed::before, .pe-bleed::after {
      content: ""; position: absolute; left: 0; right: 0;
      border-top: 1px dashed rgba(75, 85, 99, .65); pointer-events: none;
    }
    .pe-bleed::before { top: 0; }
    .pe-bleed::after { bottom: 0; }
    /* 拖动时把「能放的地方」铺出来：屏有描边、槽有底色，一眼看得见边界。
       用 CSS 做而不是逐个算坐标，代价是零。 */
    html.pe-dragging [data-scene] { outline: 2px dashed rgba(37, 99, 235, .55); outline-offset: -2px; }
    html.pe-dragging [data-slot] { background: rgba(37, 99, 235, .10); }
    html.pe-dragging [data-mod] { cursor: grabbing; }
    .pe-selected { outline: 2px solid #6c8ac0 !important; outline-offset: -2px; }
    html:not(.pe-interactive) [data-mod] { cursor: pointer; }
    html.pe-single .pe-bleed { padding: 0; }
    html.pe-single .pe-bleed::before, html.pe-single .pe-bleed::after { display:none; }
  `
  doc.head?.append(bleedStyle)
  Array.from(doc.querySelectorAll<HTMLElement>('[data-scene]')).forEach((scene) => {
    if (scene.parentElement?.classList.contains('pe-bleed')) return
    const wrapper = doc.createElement('div')
    wrapper.className = 'pe-bleed'
    scene.before(wrapper)
    wrapper.append(scene)
  })

  invalidateScenes()
  const rows = doc.querySelectorAll('[data-scene]')
  if (rows.length) rendered.value = true
  restorePreviewPosition(doc)
  applySelection(doc)

  loadedText[side] = sourceText[side]
  switchFront(side)
  //: 拖动还没结束就切了层（例如拖到一半松手触发重画），把描边补上
  if (props.dragPayload) doc.documentElement.classList.add('pe-dragging')

  hotEl = null
  hot.value = null
  hotFilled.value = false
  seam.value = null
}

function openGear(event: MouseEvent) {
  const at = hot.value
  if (!at) return
  event.stopPropagation()
  const box = (event.currentTarget as HTMLElement).getBoundingClientRect()
  emit('gear', at.sceneId, at.slot, { x: box.left, y: box.bottom + 6 })
}

function removeHot(event: MouseEvent) {
  const at = hot.value
  if (!at) return
  event.stopPropagation()
  emit('remove', at.sceneId, at.remove)
}

function insertAtEnd() {
  const doc = docOf()
  const n = doc ? scenesOf(doc).length : 0
  emit('insert', n, null)
}

/** 鼠标离开整个区块才收起浮标 —— 移到按钮上时不能收起，否则点不到。 */
function onStageLeave() {
  if (leaveTimer) {
    window.clearTimeout(leaveTimer)
    leaveTimer = 0
  }
  hotEl = null
  hot.value = null
  hotFilled.value = false
  seam.value = null
}

/** 单接收面：整块手机框就是一个投放区，落点由 trackDrag 算，这里只负责「接住」。 */
const dropEntries = ref([{ id: 'surface' }])
const dropGroup = { name: 'report-editor', pull: false, put: true }

/**
 * 一次拖动只提交一次。
 *
 * 提交路径有两条：SortableJS 的 add 回调（正常路径），以及我们自己听 mouseup
 * （兜底）。forceFallback 模式下 add 并不总会触发 —— 实测拖动提示、命中框全都
 * 正常，放手却什么也没发生，用户会以为编辑器坏了。所以放手这件事不能只赌
 * 库的内部分发，自己算出来的那个落点才是唯一的真相。
 */
let dropCommitted = false

function onSurfaceMove(_event: MoveEvent, originalEvent: Event): boolean {
  //: 原始指针事件由第二个参数给出（MoveEvent 自己只有 to/from/dragged）。
  if (originalEvent instanceof MouseEvent || originalEvent instanceof TouchEvent) onDragMove(originalEvent)
  //: 返回 false 会让 SortableJS 认为「放不下」并画禁止光标 ——
  //: 但拒绝时我们要自己给理由，所以一律放行，由 commitDrop 决定落不落。
  return true
}

function onSurfaceAdd(event: DraggableEvent<DragPayload>) {
  const payload = event.clonedData ?? event.data
  dropEntries.value = [{ id: 'surface' }]
  if (!isPayload(payload) || dropCommitted) return
  dropCommitted = true
  commitDrop(payload)
}

/** 放手：用自己算出的落点提交，不依赖 SortableJS 是否赏脸触发 add。 */
function onDragRelease() {
  const payload = props.dragPayload
  if (!isPayload(payload) || dropCommitted) return
  dropCommitted = true
  commitDrop(payload)
}

/**
 * forceFallback 下 SortableJS 的 add 交回来的是被拖的那个 DOM 节点，不是我们的
 * payload —— 直接当成载荷用会一路静默 return（拖放提示全对，松手却什么也不发生）。
 * 所以凡是从库里递进来的东西，先过一遍形状检查。
 */
function isPayload(value: unknown): value is DragPayload {
  if (!value || typeof value !== 'object') return false
  const kind = (value as { kind?: unknown }).kind
  if (kind !== 'module' && kind !== 'slotModule' && kind !== 'group') return false
  return typeof (value as { id?: unknown }).id === 'string'
}

onBeforeUnmount(() => {
  cancelTimer()
  if (leaveTimer) window.clearTimeout(leaveTimer)
  if (moveRaf) window.cancelAnimationFrame(moveRaf)
  if (scrollRaf) window.cancelAnimationFrame(scrollRaf)
  if (boxWatch) boxWatch.disconnect()
  document.removeEventListener('mouseup', onDragRelease, true)
  document.removeEventListener('touchend', onDragRelease, true)
  stopAutoScroll()
  detachDoc()
  abortInflight()
})

/**
 * 首次挂载立刻画一次。没有这一句，html 一直是空串 —— watch 只在**变化**时触发，
 * 而挂载那一刻 plan 已经就位、之后不再变，于是预览永远是白板（实测踩过）。
 * 这里不走 schedulePreview：进页面就该看到东西，不该额外等待防抖。
 */
let boxWatch: ResizeObserver | null = null

onMounted(() => {
  void renderPreview()
  const el = canvas.value?.parentElement
  if (el) {
    boxW.value = el.clientWidth
    boxH.value = el.clientHeight
    boxWatch = new ResizeObserver(() => {
      boxW.value = el.clientWidth
      boxH.value = el.clientHeight
      placeHot()
    })
    boxWatch.observe(el)
  }
})

watch(
  () => [props.layout, props.template, props.reportId, props.context],
  () => schedulePreview()
)

/** 拖动开始/结束：铺 / 收那一层提示，并决定要不要补一次重画。 */
watch(() => props.dragPayload, (payload) => {
  const doc = docOf()
  dropHint.value = null
  pointer.value = null
  if (payload) {
    onStageLeave()
    dropCommitted = false
    doc?.documentElement.classList.add('pe-dragging')
    invalidateScenes()
    document.addEventListener('mousemove', onDragMove, { passive: true })
    document.addEventListener('touchmove', onDragMove, { passive: true })
    //: 捕获阶段：抢在 SortableJS 与父组件的收尾之前拿到「放手」这件事，
    //: 此时 props.dragPayload 还没被清掉，自己算的落点也还在。
    document.addEventListener('mouseup', onDragRelease, true)
    document.addEventListener('touchend', onDragRelease, true)
  } else {
    doc?.documentElement.classList.remove('pe-dragging')
    document.removeEventListener('mousemove', onDragMove)
    document.removeEventListener('touchmove', onDragMove)
    document.removeEventListener('mouseup', onDragRelease, true)
    document.removeEventListener('touchend', onDragRelease, true)
    stopAutoScroll()
    if (needRepaint) {
      needRepaint = false
      schedulePreview()
    }
  }
})

defineExpose({ reload: renderPreview })
watch(() => [props.selectedScene,props.selectedSlot,props.overview,props.interactive], () => {
  const doc = docOf(); if (doc) applySelection(doc)
})
watch(()=>props.interactive,(active,previous)=>{
  // A theme can navigate within its exported report during trial reading.
  // Re-enter editing with a clean theme document and the same selected scene.
  if(previous && !active)void renderPreview(true)
})
</script>

<template>
  <section class="pe-stage" @mouseleave="onStageLeave">
    <div class="pe-bar">
      <span class="pe-bar-title">实时预览</span>
      <span class="pe-bar-hint">把左边的模块拖到画面上，落点会亮起来并标出位置</span>
      <span v-if="busy" class="pe-bar-busy">正在画…</span>
      <label class="pe-zoom">
        <span>缩放</span>
        <input v-model.number="zoomPercent" type="range" min="50" max="250" step="5" aria-label="画布缩放" />
        <output>{{ displayPercent }}%</output>
      </label>
      <button class="pe-fit" type="button" title="适应宽度" @click="zoomPercent = 100">适应宽度</button>
      <button class="pe-fit" type="button" title="按报告原始像素查看，可滚动阅读" @click="zoomPercent = Math.round(100 / phoneScale)">1:1</button>
      <button class="pe-fit" type="button" @click="emit('enlarge')">放大预览</button>
      <button class="pe-bar-add" type="button" @click="insertAtEnd">＋ 末尾加一屏</button>
    </div>

    <div class="pe-canvas">
      <!-- 手机框：iframe 与浮标层共处其中，于是两套坐标天然一致。
           整体等比缩到能放下为止（zoom 见样式），但内部永远按清单声明的页宽排版。
           两层 iframe 叠着：新内容先在背面画好，load 完再淡入，消掉重建那一下的白闪。 -->
      <div
        class="pe-phone"
        ref="canvas"
        :style="{ width: phoneW + 'px', height: phoneH + 'px', zoom: displayScale }"
      >
        <iframe
          ref="frameA"
          class="pe-frame"
          :class="{ 'is-front': frontSide === 'a' }"
          :srcdoc="htmlA"
          sandbox="allow-scripts allow-same-origin"
          title="预览"
          @load="onFrameLoad('a')"
        ></iframe>
        <iframe
          ref="frameB"
          class="pe-frame"
          :class="{ 'is-front': frontSide === 'b' }"
          :srcdoc="htmlB"
          sandbox="allow-scripts allow-same-origin"
          title="预览"
          @load="onFrameLoad('b')"
        ></iframe>

      <!-- 浮标层：默认不吃鼠标事件，只有按钮本体可点，所以预览里的滚动不受影响 -->
      <div class="pe-veil" :class="{ 'is-dragging': !!dragPayload }">
        <!-- 唯一的投放接收面：整块手机框。落点由 resolveHit 算，不再是一屏一个容器。 -->
        <VueDraggable
          v-model="dropEntries"
          class="pe-drop-surface"
          :group="dropGroup"
          :sort="false"
          :force-fallback="true"
          :fallback-on-body="true"
          :draggable="'.pe-drop-surface-item'"
          :empty-insert-threshold="8"
          :animation="0"
          @move="onSurfaceMove"
          @add="onSurfaceAdd"
        >
          <div class="pe-drop-surface-item"></div>
        </VueDraggable>

        <!-- 命中的落点：一个框 + 一句说明，跟着指针走 -->
        <div
          v-if="dropHint"
          class="pe-drophit"
          :class="{ 'is-invalid': !dropHint.allowed }"
          :style="{
            top: dropHint.hit.top + 'px',
            left: dropHint.hit.left + 'px',
            width: dropHint.hit.width + 'px',
            height: dropHint.hit.height + 'px'
          }"
        ></div>
        <div
          v-if="dropHint && pointer"
          class="pe-droptag"
          :class="{ 'is-invalid': !dropHint.allowed }"
          :style="{
            top: Math.min(phoneH - 34, pointer.y + 14) + 'px',
            left: Math.max(6, Math.min(phoneW - 200, pointer.x + 14)) + 'px'
          }"
        >{{ dropHint.label }}</div>

        <div
          v-if="hot"
          class="pe-chips"
          :style="{ top: hot.top + 'px', left: hot.left + 'px' }"
          @mouseenter="onChipEnter"
        >
          <button v-if="hotFilled" class="pe-chip" type="button" title="这一处的数据与外观" @click="openGear">⚙</button>
          <button v-if="hot.remove < 0 || hotFilled" class="pe-chip pe-chip-del" type="button" :title="hot.remove < 0 ? '移除这一页' : '移出这个槽内的模块'" @click="removeHot">✕</button>
        </div>

        <div
          v-if="seam && !dragPayload"
          class="pe-seam"
          :style="{ top: seam.y + 'px' }"
          @mouseenter="onChipEnter"
          @click="emit('insert', seam.index, null)"
        >
          <span class="pe-seam-text">＋ 在此插一屏</span>
        </div>

      </div>
      </div>

      <div v-if="!rendered && !previewError" class="pe-mask">
        <p class="pe-mask-text">正在画出第一屏…</p>
      </div>
      <div v-if="previewError" class="pe-mask">
        <p class="pe-mask-text">{{ previewError }}</p>
        <button class="btn" type="button" @click="retryPreview">重试</button>
      </div>
    </div>
  </section>
</template>

<style scoped>
.pe-stage {
  display: flex;
  flex-direction: column;
  min-width: 0;
  height: 100%;
  border: 1px solid var(--border);
  border-radius: 12px;
  overflow: hidden;
  background: var(--panel-2);
}

.pe-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 12px;
  border-bottom: 1px solid var(--border);
  font-size: 12px;
  color: var(--muted);
}
.pe-bar-title {
  font-weight: 600;
  color: var(--fg);
}
.pe-bar-hint {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.pe-bar-busy {
  color: var(--accent);
}
.pe-zoom {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: none;
  color: var(--muted);
  font-size: 11px;
}
.pe-zoom input { width: 92px; }
.pe-zoom output { width: 36px; color: var(--fg); font-variant-numeric: tabular-nums; }
.pe-fit {
  flex: none;
  padding: 3px 7px;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: transparent;
  color: var(--muted);
  font-size: 11px;
  cursor: pointer;
}
.pe-bar-add {
  border: 1px solid var(--border);
  background: transparent;
  color: var(--muted);
  border-radius: 6px;
  padding: 3px 8px;
  font-size: 12px;
  cursor: pointer;
}
.pe-bar-add:hover {
  border-color: var(--accent);
  color: var(--accent);
}

.pe-canvas {
  position: relative;
  flex: 1;
  min-height: 0;
  overflow: auto;
  /* 手机框在量不下时居中；缩放下用 zoom 而不是 transform，
     因为 zoom 会连布局一起缩，浮标的 top/left 不必再换算一遍。 */
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding: 10px;
  background: var(--bg);
}

/* 手机框：尺寸取清单的 page.width / page.height（见 phoneW / phoneH），
   内部永远按清单声明的宽度排版，整体等比缩到能放下为止。 */
.pe-phone {
  position: relative;
  flex: none;
  overflow: hidden;
  background: #fff;
  border-radius: 14px;
  box-shadow: 0 2px 14px rgba(0, 0, 0, 0.12);
}
/* 两层叠着：只有 front 那层可见且吃指针。透明度过渡就是「淡入」。 */
.pe-frame {
  position: absolute;
  inset: 0;
  display: block;
  width: 100%;
  height: 100%;
  border: 0;
  opacity: 0;
  transition: opacity 140ms ease;
  pointer-events: none;
}
.pe-frame.is-front {
  opacity: 1;
  pointer-events: auto;
}
.pe-veil {
  position: absolute;
  inset: 0;
  pointer-events: none;
}

/* 唯一的投放接收面：铺满手机框，默认不接管指针，拖动时才打开。 */
.pe-drop-surface {
  position: absolute;
  inset: 0;
  z-index: 6;
  pointer-events: none;
}
/*: 只有拖动期间才让接收面吃指针事件。fallback 模式下 SortableJS 靠指针命中
 *: 目标容器才触发 add —— 常驻 pointer-events:none 会让放手被静默丢弃
 *:（落点提示一切正常，但永远落不下去）。 */
.pe-veil.is-dragging .pe-drop-surface {
  pointer-events: auto;
}
.pe-drop-surface-item {
  width: 100%;
  height: 100%;
  pointer-events: none;
}
/*: 接收面自己被命中就够了；里面那格只作占位，不吃指针。 */
.pe-veil.is-dragging .pe-drop-surface-item {
  pointer-events: auto;
}

/* 命中的落点 */
.pe-drophit {
  position: absolute;
  z-index: 7;
  box-sizing: border-box;
  border: 2px solid var(--accent);
  border-radius: 4px;
  background: color-mix(in srgb, var(--accent) 14%, transparent);
  pointer-events: none;
  transition: top 60ms linear, left 60ms linear, width 60ms linear, height 60ms linear;
}
.pe-drophit.is-invalid {
  border-color: #c0392b;
  background: color-mix(in srgb, #c0392b 14%, transparent);
}
.pe-droptag {
  position: absolute;
  z-index: 8;
  max-width: 194px;
  padding: 3px 7px;
  border-radius: 6px;
  background: var(--accent);
  color: #fff;
  font-size: 11px;
  line-height: 1.35;
  pointer-events: none;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.22);
}
.pe-droptag.is-invalid {
  background: #c0392b;
}
.pe-chips {
  position: absolute;
  display: flex;
  gap: 4px;
  pointer-events: auto;
  z-index: 5;
}
.pe-chip {
  width: 26px;
  height: 26px;
  border-radius: 13px;
  border: 1px solid rgba(0, 0, 0, 0.14);
  background: rgba(255, 255, 255, 0.94);
  color: #333;
  font-size: 13px;
  line-height: 1;
  cursor: pointer;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.16);
}
.pe-chip:hover {
  border-color: var(--accent);
  color: var(--accent);
}
.pe-chip-del:hover {
  border-color: #c0392b;
  color: #c0392b;
}
.pe-seam {
  position: absolute;
  left: 0;
  right: 0;
  height: 0;
  border-top: 2px dashed var(--accent);
  pointer-events: auto;
  cursor: pointer;
  z-index: 4;
}
.pe-seam-text {
  position: absolute;
  left: 50%;
  top: -11px;
  transform: translateX(-50%);
  padding: 1px 8px;
  border-radius: 9px;
  background: var(--accent);
  color: #fff;
  font-size: 11px;
  white-space: nowrap;
}
.pe-mask {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  background: rgba(255, 255, 255, 0.92);
}
.pe-mask-text {
  margin: 0;
  font-size: 13px;
  color: var(--muted);
}
</style>
