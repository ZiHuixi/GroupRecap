<script lang="ts">
// 渲染结果缓存必须放在**模块级**：<script setup> 里的代码是按组件实例跑的，
// 里面的 Map 每个实例一份 —— 而本组件会随浮层每次悬停卸载重建，那份缓存等于没做。
// 键里带 reportId + template + plan 的 JSON，所以任何参数变化都自然失效。

const HTML_CACHE_LIMIT = 32
const htmlCache = new Map<string, string>()
export function clearPreviewCache() { htmlCache.clear() }

export function cachedHtml(key: string): string | undefined {
  const hit = htmlCache.get(key)
  if (hit === undefined) return undefined
  //: 命中就挪到队尾，保持 Map 的插入序 = 使用序（LRU）。
  htmlCache.delete(key)
  htmlCache.set(key, hit)
  return hit
}

export function rememberHtml(key: string, value: string) {
  htmlCache.set(key, value)
  while (htmlCache.size > HTML_CACHE_LIMIT) {
    const oldest = htmlCache.keys().next().value
    if (oldest === undefined) break
    htmlCache.delete(oldest)
  }
}
</script>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { previewHtml } from '../../api/templates'
import { previewDocument } from '../../lib/preview-frame'
import type { Plan } from '../../types'

const props = defineProps<{
  context?: { scope?: 'group' | 'person'; member?: string }
  reportId: string
  template: string
  plan: Plan
  width: number
  height: number
  /** 覆盖默认的裁切高度（px）。悬停浮层要比卡片缩略图高，才看得清一屏长什么样。 */
  crop?: number
  full?: boolean
  sceneIndex?: number
}>()
const emit = defineEmits<{(e:'sceneCount',count:number):void}>()
const frame = ref<HTMLIFrameElement|null>(null)
const readyToken=crypto.randomUUID()
function onPreviewReady(event:MessageEvent){if(event.source===frame.value?.contentWindow && event.data?.type==='groupreport-preview-ready' && event.data.token===readyToken)selectScene()}
window.addEventListener('message',onPreviewReady)
onBeforeUnmount(()=>window.removeEventListener('message',onPreviewReady))
function selectScene() {
  const doc=frame.value?.contentDocument
  const scenes=doc?.querySelectorAll<HTMLElement>('[data-scene]')
  if (!scenes) return
  emit('sceneCount',scenes.length)
  scenes.forEach((scene,index)=>scene.style.setProperty('display',index===(props.sceneIndex || 0)?'':'none','important'))
  doc?.scrollingElement?.scrollTo({top:0,behavior:'instant'})
  doc?.defaultView?.dispatchEvent(new Event('resize'))
}
watch(()=>props.sceneIndex,selectScene)

const host = ref<HTMLElement | null>(null)
const html = ref('')
const scale = ref(1)
const failed = ref(false)
let observer: IntersectionObserver | null = null
let resizeObserver: ResizeObserver | null = null
let measureRaf = 0
let inflight: AbortController | null = null
let destroyed = false
/** 是否在视野内。不在视野时一律不发请求 —— 卸载之后属性变了也不该偷偷加载。 */
let visible = false

/** 默认裁切高度：卡片缩略图那一套。 */
const cropHeight = computed(() => props.full ? props.height * scale.value : props.crop ?? Math.min(156, Math.max(96, props.height * 0.185)))

/** 当前参数对应的缓存键。模块级缓存的键（见顶部 <script>），任何参数变化都自然失效。 */
function cacheKey(): string {
  return props.reportId + '\u0000' + props.template + '\u0000' + JSON.stringify([props.plan ?? null, props.context])
}

const source = computed(() => html.value ? previewDocument(html.value.replace(
  '</head>',
  '<style>html,body,#deck{margin:0!important;overflow:auto!important}#navigation,.personal-entry,.stage-overlay{display:none!important}html{scroll-behavior:auto!important}</style></head>'
),readyToken) : '')

async function load() {
  if (destroyed || !visible || html.value || failed.value || !props.reportId) return
  const key = cacheKey()
  const cached = cachedHtml(key)
  if (cached !== undefined) {
    //: 缓存命中也要再确认一次 —— await 之外没有任何等待，但语义上仍属于「可能已离开视野」。
    if (visible && !destroyed) html.value = cached
    return
  }
  inflight?.abort()
  inflight = new AbortController()
  const signal = inflight.signal
  try {
    const next = await previewHtml(props.reportId, props.plan, props.template, signal, props.context)
    //: 请求回来时可能已经滚出视野被卸载了，那一份就别再塞回 DOM（但仍值得缓存，下次能秒开）。
    if (!signal.aborted && !destroyed) {
      rememberHtml(key, next)
      if (visible) html.value = next
    }
  } catch {
    if (!signal.aborted && !destroyed) failed.value = true
  }
}

/**
 * 离开视野就真卸载：清掉 html 并中止在飞请求，DOM 里那个 iframe 随之消失。
 * 重新进入视野时 load() 的早退条件自然成立（html 已空），于是再次加载。
 * 这是「53 个条目 = 53 个常驻 iframe」的解法：不是延迟加载，是双向的装卸。
 */
function unload() {
  inflight?.abort()
  inflight = null
  html.value = ''
  failed.value = false
}

/** 让测试与父级能确认此刻是否真的没有 iframe（卸载而非隐藏）。 */
defineExpose({ unload, isLoaded: () => !!html.value })

function measure() {
  const width = host.value?.clientWidth ?? 0
  if (width > 0) scale.value = Math.min(1, width / props.width)
}

onMounted(() => {
  measure()
  if (host.value) {
    resizeObserver = new ResizeObserver(() => {
      if (measureRaf) window.cancelAnimationFrame(measureRaf)
      measureRaf = window.requestAnimationFrame(() => {
        measureRaf = 0
        measure()
      })
    })
    resizeObserver.observe(host.value)
  }
  //: rootMargin 是「缓冲」不是「常驻」：离视野还有 160px 就开始装，走出去 240px 才卸，
  //: 这样来回轻滚不会反复装卸，真滚远了才把 iframe 收掉。
  observer = new IntersectionObserver((entries) => {
    const entry = entries[entries.length - 1]
    if (!entry) return
    visible = entry.isIntersecting
    if (visible) void load()
    else unload()
  }, { rootMargin: '240px 0px 240px 0px' })
  if (host.value) observer.observe(host.value)
})

watch(() => [props.reportId, props.template, props.plan, props.context], () => {
  html.value = ''
  failed.value = false
  inflight?.abort()
  void load()
}, { deep: true })

onBeforeUnmount(() => {
  destroyed = true
  if (measureRaf) window.cancelAnimationFrame(measureRaf)
  observer?.disconnect()
  resizeObserver?.disconnect()
  inflight?.abort()
})
</script>

<template>
  <div ref="host" class="theme-preview" :style="{ height: cropHeight + 'px' }">
    <iframe v-if="source" ref="frame" :srcdoc="source" @load="selectScene" title="模板真实渲染预览" sandbox="allow-scripts allow-same-origin"
      :style="{ width: width + 'px', height: height + 'px', zoom: scale }"></iframe>
    <span v-else-if="failed" class="theme-preview-status">预览不可用</span>
    <span v-else class="theme-preview-status">正在渲染</span>
  </div>
</template>

<style scoped>
.theme-preview {
  width: 100%;
  overflow: hidden;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: #fff;
}

iframe {
  display: block;
  transform-origin: top left;
  border: 0;
  pointer-events: none;
}

.theme-preview-status {
  display: block;
  padding: 30px 8px;
  color: var(--muted);
  font-size: 11px;
  text-align: center;
}
</style>
