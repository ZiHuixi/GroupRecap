<script setup lang="ts">
// 右栏：实时预览，**它本身就是版式条**（THEME-CONTRACT §5.4）。
//
// 没有单独的「屏卡列表」——用户看到的就是成品画面，编辑入口浮在画面上：
//   · 鼠标移到某一屏 → 右上角出现 [⚙][✕]（作用于这一屏的背景模块）
//   · 移到某个内容模块 → 出现它自己的 [⚙][✕]
//   · 移到两屏之间 → 出现「＋ 在此插一屏」的缝
//
// 为什么这样实现：预览是 iframe 里的真渲染，屏的位置只有主题自己知道（它可能
// 用任意布局）。所以这里不猜坐标，而是**读 iframe 内部 DOM** —— 主题给每屏写了
// data-scene、每个模块写了 data-mod（THEME-CONTRACT §4.3），照着量就行。
// sandbox 开了 allow-same-origin 正是为了这条路。
//
// 拖放也走同一条路：dragover / drop 监听挂在 iframe 的 document 上，用
// elementFromPoint 找落点，所以「拖到槽里」与「拖到缝里」用的是同一套判定。
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { previewHtml } from '../api'
import type { Plan, ThemeCatalog } from '../types'

/** 左栏拖出来的东西。结构由 LibraryPane 定义，这里只认字段。 */
export interface DragPayload {
  kind: 'module' | 'item'
  id: string
  tier?: string
}

const props = defineProps<{
  /** 报告 id —— 预览接口按它找候选包 */
  reportId: string
  /** 用哪个主题画；空 = 让后端按 plan / 默认主题挑 */
  template: string
  /** 界面上正在编辑的整份版式。预览渲染的就是这一份，不是盘上那份 */
  plan: Plan
  /** 主题素材库：判定「这个分析项能不能放进这个模块」要用它的 uses */
  catalog: ThemeCatalog | null
}>()

const emit = defineEmits<{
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

/** 与保存的 500ms 错开一拍：打字时先存盘，慢一点再重画，避免每次都排队等渲染。 */
const PREVIEW_DEBOUNCE_MS = 700

const frame = ref<HTMLIFrameElement | null>(null)
/** 画布：390×844 的手机框，iframe 与浮标层都在它里面。 */
const canvas = ref<HTMLElement | null>(null)
const html = ref('')
const busy = ref(false)
const previewError = ref('')
/** 出错后停止自动重试，避免每次按键都再撞一次 503。 */
const previewBroken = ref(false)
/** 预览至少成功画出过屏 —— 没画过就别急着给人打「画不出来」的标。 */
const rendered = ref(false)

let timer = 0
let leaveTimer = 0
let inflight: AbortController | null = null

function docOf(): Document | null {
  return frame.value?.contentWindow?.document ?? null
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

async function renderPreview() {
  if (!props.reportId) return
  if (previewBroken.value) return
  abortInflight()
  const controller = new AbortController()
  inflight = controller
  busy.value = true
  previewError.value = ''
  try {
    const text = await previewHtml(props.reportId, props.plan, props.template, controller.signal)
    if (controller.signal.aborted) return
    html.value = text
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

/* ------------------------------------------------------- 画面上那几个浮标 */

/** 鼠标停在哪一处。sceneId + slot（slot = -1 表示整屏的背景模块）。 */
const hot = ref<{ sceneId: string; slot: number; top: number; left: number } | null>(null)
/** 手指/鼠标离哪条缝最近。index = 插到第几屏之前。 */
const seam = ref<{ index: number; y: number } | null>(null)
/** 拖动时的落点提示。kind 决定画一条高亮框还是一条缝。 */
const hint = ref<{ kind: 'slot' | 'seam'; top: number; left: number; width: number; height: number; ok: boolean; why: string } | null>(null)

let hotEl: HTMLElement | null = null
let hotSceneId = ''
let hotSlot = -1

const CHIP_W = 62
/** 离开 iframe 后多久才真的收起浮标 —— 够人把指针挪到按钮上。 */
const LEAVE_GRACE_MS = 260
/**
 * 画布按手机竖屏渲染：390×844（REQ-SELECT-V2 R-203 / R-204）。
 *
 * 主题的每一屏都是 height:100svh —— svh 在 iframe 里等于 iframe 的高度，
 * 所以画布不定尺寸时，屏会被拉成「右栏宽 × 右栏高」这种任意比例，
 * 跟手机上看到的完全是两回事。定成 390×844 才量得准。
 */
const PHONE_W = 390
const PHONE_H = 844

/** 画布容器实测尺寸 —— 决定手机框缩到几分。 */
const boxW = ref(0)
const boxH = ref(0)
/**
 * 手机框的缩放。
 *
 * 右栏通常比 390 窄、或比 844 矮，于是整框等比缩到放得下为止。**只有显示被缩**：
 * iframe 内部依旧是 390×844 的视口，所以量出来的坐标、拖放判定、屏内排版全按真机走。
 * 用 zoom 而不是 transform —— transform 不参与布局，父容器的滚动范围会算错。
 */
const phoneScale = computed(() => {
  if (!boxW.value || !boxH.value) return 1
  const byW = (boxW.value - 20) / PHONE_W
  const byH = (boxH.value - 20) / PHONE_H
  return Math.max(0.2, Math.min(1, byW, byH))
})
/** 指针离屏边界多近算「想插在这里」。 */
const SEAM_PAD = 26

/**
 * 重算当前浮标的坐标。滚动、载入、改版式之后都要来一次。
 *
 * 量值直接拿来用，**不用换算**：浮标层与 iframe 一起放在 390×844 的手机框里，
 * 两者铺满同一个盒子，iframe 自己的坐标系就是浮标层的坐标系。
 * （画布整体等比缩小时，手机框上的 transform 会同时缩放这两层，不需要在这里补。）
 */
function placeHot() {
  if (!hotEl || !hotEl.isConnected) {
    hot.value = null
    return
  }
  const rect = hotEl.getBoundingClientRect()
  const max = PHONE_W - CHIP_W - 8
  hot.value = {
    sceneId: hotSceneId,
    slot: hotSlot,
    //: 顶到屏的上沿之外就收进来，免得按钮跑到画面外点不到
    top: Math.max(2, rect.top + 6),
    left: Math.max(2, Math.min(rect.right - CHIP_W - 6, max))
  }
}

/** 这个元素属于第几槽。-1 = 背景模块。 */
function slotOf(scene: HTMLElement, node: HTMLElement): number {
  if (node.hasAttribute('data-bg')) return -1
  const mods = scene.querySelectorAll('[data-mod]')
  for (let i = 0; i < mods.length; i += 1) {
    if (mods[i] === node) return i
  }
  return -1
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

/** 从指针位置反查「哪一屏的哪一处」。 */
function pick(doc: Document, x: number, y: number): { scene: HTMLElement; node: HTMLElement } | null {
  const hit = doc.elementFromPoint(x, y)
  if (!isEl(hit)) return null
  const scene = hit.closest('[data-scene]')
  if (!isEl(scene)) return null
  const owner = hit.closest('[data-mod],[data-bg]')
  if (isEl(owner) && scene.contains(owner)) return { scene, node: owner }
  return { scene, node: scene }
}

/** 离指针最近的缝（两屏之间 / 首屏之前 / 末屏之后）。 */
function pickSeam(doc: Document, y: number): number {
  const rows = Array.from(doc.querySelectorAll('[data-scene]')).filter(isEl)
  if (!rows.length) return -1
  let best = -1
  let gap = SEAM_PAD
  for (let i = 0; i < rows.length; i += 1) {
    const rect = rows[i].getBoundingClientRect()
    const distance = Math.abs(rect.top - y)
    if (distance <= gap) {
      gap = distance
      best = i
    }
  }
  const last = rows[rows.length - 1].getBoundingClientRect()
  if (Math.abs(last.bottom - y) <= gap) best = rows.length
  return best
}

/** 缝的纵坐标（手机框坐标系，与 iframe 内一致）。 */
function seamY(doc: Document, index: number): number {
  const rows = Array.from(doc.querySelectorAll('[data-scene]')).filter(isEl)
  if (!rows.length) return 0
  if (index <= 0) return Math.max(0, rows[0].getBoundingClientRect().top)
  if (index >= rows.length) return rows[rows.length - 1].getBoundingClientRect().bottom
  return rows[index].getBoundingClientRect().top
}

/** 主题给这一屏声明了几档。 */
function tierOf(scene: HTMLElement): string {
  return scene.getAttribute('data-tier') || 'full'
}

/** 放得下吗？返回空串表示可以，否则是一句人话原因。 */
function whyNot(target: HTMLElement, payload: DragPayload): string {
  if (payload.kind === 'item') return ''
  const want = payload.tier || ''
  const here = tierOf(target)
  if (want && here && want !== here) {
    return here + ' 屏只放得下 ' + here + ' 档模块，这个是 ' + want + ' 档'
  }
  return ''
}

/** 这个分析项能不能被这一处承接（模块没声明 uses 就不接受数据）。 */
function acceptsModule(moduleId: string, itemId: string): boolean {
  const catalog = props.catalog
  if (!catalog) return true
  const mod = catalog.modules.find((row) => row.id === moduleId)
  if (!mod) return true
  if (!mod.uses.length) return false
  if (mod.uses.includes(itemId)) return true
  return mod.uses.some((use) => use.startsWith('prim:'))
}

/* --------------------------------------------------------- iframe 内监听 */

function onFrameMove(event: MouseEvent) {
  const doc = docOf()
  if (!doc) return
  //: 指针回到画面里，之前那次「要收起」就作废
  if (leaveTimer) {
    window.clearTimeout(leaveTimer)
    leaveTimer = 0
  }
  const found = pick(doc, event.clientX, event.clientY)
  if (!found) {
    hotEl = null
    hot.value = null
    seam.value = null
    return
  }
  const node = found.node
  if (node === found.scene) {
    //: 落在屏的空白处 = 这一屏本身（背景模块）
    const bg = found.scene.querySelector('[data-bg]')
    hotEl = isEl(bg) ? bg : found.scene
    hotSceneId = found.scene.getAttribute('data-scene') || ''
    hotSlot = bg ? -1 : 0
  } else {
    hotEl = node
    hotSceneId = found.scene.getAttribute('data-scene') || ''
    hotSlot = slotOf(found.scene, node)
  }
  placeHot()

  const index = pickSeam(doc, event.clientY)
  seam.value = index < 0 ? null : { index, y: seamY(doc, index) }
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

function onFrameDragOver(event: DragEvent) {
  const doc = docOf()
  if (!doc) return
  const raw = event.dataTransfer?.getData('text/plain') || ''
  let payload: DragPayload | null = null
  try {
    const parsed = JSON.parse(raw)
    if (parsed && typeof parsed.id === 'string') payload = parsed as DragPayload
  } catch {
    payload = null
  }
  const found = pick(doc, event.clientX, event.clientY)
  const index = pickSeam(doc, event.clientY)
  if (!payload) {
    hint.value = null
    return
  }
  event.preventDefault()
  if (found && found.node !== found.scene) {
    const rect = found.node.getBoundingClientRect()
    const why = whyNot(found.scene, payload)
    hint.value = { kind: 'slot', top: rect.top, left: rect.left, width: rect.width, height: rect.height, ok: !why, why }
    return
  }
  if (index >= 0) {
    const y = seamY(doc, index)
    hint.value = { kind: 'seam', top: y - 3, left: 0, width: PHONE_W, height: 6, ok: true, why: '' }
    return
  }
  hint.value = null
}

function onFrameDrop(event: DragEvent) {
  const doc = docOf()
  if (!doc || !hint.value) return
  event.preventDefault()
  const raw = event.dataTransfer?.getData('text/plain') || ''
  let payload: DragPayload | null = null
  try {
    const parsed = JSON.parse(raw)
    if (parsed && typeof parsed.id === 'string') payload = parsed as DragPayload
  } catch {
    payload = null
  }
  const at = hint.value
  hint.value = null
  if (!payload) return
  if (at.kind === 'seam') {
    const index = pickSeam(doc, event.clientY)
    if (index >= 0) emit('insert', index, payload)
    return
  }
  const found = pick(doc, event.clientX, event.clientY)
  if (!found || found.node === found.scene) return
  const sceneId = found.scene.getAttribute('data-scene') || ''
  const slot = slotOf(found.scene, found.node)
  const why = whyNot(found.scene, payload)
  if (why) return
  if (payload.kind === 'item') {
    const moduleId = found.node.getAttribute('data-mod') || ''
    if (!acceptsModule(moduleId, payload.id)) return
    emit('assign', sceneId, slot, payload)
    return
  }
  emit('swap', sceneId, slot, payload)
}

/** srcdoc 每次赋值都会重建内部文档，所以监听要在 load 里重新挂。 */
function onFrameLoad() {
  const doc = docOf()
  if (!doc) return
  const rows = doc.querySelectorAll('[data-scene]')
  if (rows.length) rendered.value = true

  doc.addEventListener('mousemove', onFrameMove, { passive: true })
  doc.addEventListener('mouseleave', onFrameLeave, { passive: true })
  doc.addEventListener('dragover', onFrameDragOver, { passive: false })
  doc.addEventListener('drop', onFrameDrop, { passive: false })
  //: 滚动时浮标要跟着走，不然会停在原地
  doc.addEventListener(
    'scroll',
    () => {
      placeHot()
      const now = docOf()
      if (now && seam.value) seam.value = { index: seam.value.index, y: seamY(now, seam.value.index) }
    },
    { passive: true }
  )
  hotEl = null
  hot.value = null
  seam.value = null
  hint.value = null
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
  emit('remove', at.sceneId, at.slot)
}

function insertAtEnd() {
  const doc = docOf()
  const n = doc ? doc.querySelectorAll('[data-scene]').length : 0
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
  seam.value = null
}

onBeforeUnmount(() => {
  cancelTimer()
  if (leaveTimer) window.clearTimeout(leaveTimer)
  if (boxWatch) boxWatch.disconnect()
  abortInflight()
  const doc = docOf()
  if (doc) {
    doc.removeEventListener('mousemove', onFrameMove)
    doc.removeEventListener('mouseleave', onFrameLeave)
    doc.removeEventListener('dragover', onFrameDragOver)
    doc.removeEventListener('drop', onFrameDrop)
  }
})

/**
 * 首次挂载立刻画一次。没有这一句，html 一直是空串 —— watch 只在**变化**时触发，
 * 而挂载那一刻 plan 已经就位、之后不再变，于是预览永远是白板（实测踩过）。
 * 这里不走 schedulePreview：进页面就该看到东西，不该先白 700 毫秒。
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
  () => [props.plan, props.template, props.reportId],
  () => schedulePreview(),
  { deep: true }
)

defineExpose({ reload: renderPreview })
</script>

<template>
  <section class="pe-stage" @mouseleave="onStageLeave">
    <div class="pe-bar">
      <span class="pe-bar-title">实时预览</span>
      <span class="pe-bar-hint">拖模块到画面上；悬停某一屏出现齿轮与删除</span>
      <span v-if="busy" class="pe-bar-busy">正在画…</span>
      <button class="pe-bar-add" type="button" @click="insertAtEnd">＋ 末尾加一屏</button>
    </div>

    <div class="pe-canvas">
      <!-- 手机框：iframe 与浮标层共处其中，于是两套坐标天然一致。
           整体等比缩到能放下为止（zoom 见样式），但内部永远按 390 宽排版。 -->
      <div
        class="pe-phone"
        ref="canvas"
        :style="{ width: PHONE_W + 'px', height: PHONE_H + 'px', zoom: phoneScale }"
      >
        <iframe
          ref="frame"
          class="pe-frame"
          :srcdoc="html"
          sandbox="allow-scripts allow-same-origin"
          title="预览"
          @load="onFrameLoad"
        ></iframe>

      <!-- 浮标层：默认不吃鼠标事件，只有按钮本体可点，所以预览里的滚动不受影响 -->
      <div class="pe-veil">
        <div
          v-if="hot"
          class="pe-chips"
          :style="{ top: hot.top + 'px', left: hot.left + 'px' }"
          @mouseenter="onChipEnter"
        >
          <button class="pe-chip" type="button" title="这一处的数据与外观" @click="openGear">⚙</button>
          <button class="pe-chip pe-chip-del" type="button" :title="hot.slot < 0 ? '删掉这一屏' : '移出这个槽'" @click="removeHot">✕</button>
        </div>

        <div
          v-if="seam"
          class="pe-seam"
          :style="{ top: seam.y + 'px' }"
          @mouseenter="onChipEnter"
          @click="emit('insert', seam.index, null)"
        >
          <span class="pe-seam-text">＋ 在此插一屏</span>
        </div>

        <div
          v-if="hint && hint.kind === 'slot'"
          class="pe-drop"
          :class="{ 'is-bad': !hint.ok }"
          :style="{ top: hint.top + 'px', left: hint.left + 'px', width: hint.width + 'px', height: hint.height + 'px' }"
        >
          <span v-if="hint.why" class="pe-drop-why">{{ hint.why }}</span>
        </div>
        <div
          v-if="hint && hint.kind === 'seam'"
          class="pe-seam pe-seam-live"
          :style="{ top: hint.top + 'px' }"
        >
          <span class="pe-seam-text">放在这里</span>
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

/* 手机框：画布的真正尺寸，375×812 到 430×932 之间取 390×844 作代表
   （REQ-SELECT-V2 :360-366 的验收判据，:569-572 点名的教训）。 */
.pe-phone {
  position: relative;
  flex: none;
  overflow: hidden;
  background: #fff;
  border-radius: 14px;
  box-shadow: 0 2px 14px rgba(0, 0, 0, 0.12);
}
.pe-frame {
  display: block;
  width: 100%;
  height: 100%;
  border: 0;
}
.pe-veil {
  position: absolute;
  inset: 0;
  pointer-events: none;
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
.pe-seam-live {
  pointer-events: none;
  border-top-style: solid;
}
.pe-drop {
  position: absolute;
  border: 2px dashed var(--accent);
  border-radius: 8px;
  pointer-events: none;
  z-index: 4;
}
.pe-drop.is-bad {
  border-color: #c0392b;
}
.pe-drop-why {
  position: absolute;
  left: 6px;
  top: 6px;
  padding: 2px 7px;
  border-radius: 6px;
  background: #c0392b;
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
