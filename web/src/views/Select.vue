<script setup lang="ts">
// 取舍页（Phase B）：在主题的版式上把候选包挑一遍，然后导出成正式报告。
//
// 这一版按 THEME-CONTRACT.md v3 重写，与旧实现的区别只有一件事：
// **不再有「模式」这个概念**。旧版把项集合交给模板的 standard_items / unsupported
// 两张白名单算，于是每加一项分析都得同时改模板；现在「画什么、怎么画」整个归主题，
//   · 主题声明版式（manifest.layout → groups → screens），
//   · 主题声明模块（哪些模块、什么档位、承接哪些分析项、有哪些选项），
//   · 主题声明过渡，
// 编辑器只做三件事：改某个实例的数据与外观、把模块挪到别的位置、插屏删屏。
// 用户什么都不动时 plan 是空的，导出就是主题原本的样子。
//
// 三条铁律（与 app/render/layout.py + values.py 一致）：
// ① default 模式只存 overrides（按实例 id 定位），主题升级后新屏自动出现；
// ② 只有插屏 / 删屏 / 拖排序才切 custom，其余改动一律留在 default；
// ③ 值级（行里的数字）永远不许碰 —— 接口根本不回数值，只回 outline（key + label）。
//
// 每次改动 500ms 后自动存一次 plan，导出前再强存一次 —— 用户关掉页面也不至于丢。
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import GearPanel from '../components/GearPanel.vue'
import type { GearPatch, GearSource } from '../components/GearPanel.vue'
import LibraryPane from '../components/LibraryPane.vue'
import PageEditor from '../components/PageEditor.vue'
import ReanalyzeBox from '../components/ReanalyzeBox.vue'
import {
  exportPlan, exportTemplateHtml, fetchBlocks, fetchCandidates, fetchLayout, fetchPlan,
  fetchReport, fetchTemplateDetail, fetchTemplates, savePlan
} from '../api'
import type { TemplateInfo } from '../api'
import { setReport } from '../store'
import { emptyPlan, normalizePlan, setOverride, toCustom } from '../lib/plan'
import type { DragPayload } from '../components/PageEditor.vue'
import { dateRange, num } from '../lib/format'
import type {
  BlockCatalog, LayoutInstance, LayoutResult, LayoutScene, Plan, PlanNode, PlanScreen,
  PrimCapability, Report, ThemeCatalog, ThemeModule
} from '../types'

const props = defineProps<{ id: string }>()
const router = useRouter()

const reportId = computed(() => String(props.id || ''))

const loading = ref(true)
const error = ref('')
const candidates = ref<Report | null>(null)

/* ---------------------------------------------------------------- 主题与素材库 */

/** 主题清单（GET /api/templates）。只有一个时也要照常列 —— 用户看得见「用的是哪个」。 */
const templates = ref<TemplateInfo[]>([])
const templateId = ref('')
const templateError = ref('')
/** 主题素材库（GET /api/templates/{id} 的 catalog）：模块库的唯一来源。 */
const catalog = ref<ThemeCatalog | null>(null)
const catalogError = ref('')
const busyTemplate = ref(false)
const templateOk = ref('')
const templateReady = computed(() => templates.value.length > 0)
/** 当前主题名（底部条只报一句用哪个）。 */
const templateName = computed(() => templates.value.find((t) => t.id === templateId.value)?.name ?? '')

/** 分析项目录（GET /api/blocks）。左栏「分析项库」与齿轮面板都用它。 */
const blocks = ref<BlockCatalog | null>(null)
const blocksError = ref('')

/* ---------------------------------------------------------------- 版式 */

/** 界面上正在编辑的整份版式。预览渲染的就是这一份，不是盘上那份。 */
const plan = ref<Plan>(emptyPlan())
/** 后端解出来的屏树（POST /api/layout）。null = 还没解出来 / 解不出来。 */
const layout = ref<LayoutResult | null>(null)
const layoutError = ref('')
const layoutBusy = ref(false)

/** 用户动过版式没有。没动过就不存盘 —— 空 plan 等价于「照主题原本的样子」。 */
const touched = computed(() => {
  if (plan.value.mode === 'custom') return (plan.value.items ?? []).length > 0
  return Object.keys(plan.value.overrides ?? {}).length > 0
})

/** 屏数 / 模块数：底部条与顶栏的一句话统计。 */
const sceneCount = computed(() => layout.value?.scenes.length ?? 0)
const moduleCount = computed(
  () => (layout.value?.scenes ?? []).reduce((sum, scene) => sum + scene.modules.length, 0)
)
/** 解版式时后端记下的问题（模块引用不到、override 合不上…）。只在有内容时露一行。 */
const issues = computed(() => layout.value?.issues ?? [])
const issueCount = computed(() => issues.value.length)
/** 能力表：几何原语 → 开放了哪些操作。齿轮面板按它渲染「数据」页。 */
const capabilities = computed(() => layout.value?.capabilities ?? {})

async function loadLayout() {
  const id = reportId.value
  if (!id) return
  layoutBusy.value = true
  layoutError.value = ''
  try {
    //: 把界面这一份 plan 送过去 —— 预览与版式条必须是同一份，否则拖完屏对不上。
    layout.value = await fetchLayout(id, plan.value, templateId.value)
  } catch (err) {
    layout.value = null
    layoutError.value = '版式没解出来：' + (err instanceof Error ? err.message : String(err))
  } finally {
    layoutBusy.value = false
  }
}

/* ---------------------------------------------------------------- 改一个实例 */

/**
 * 实例在 overrides 里的地址（与 layout.py 的 _apply_overrides 逐字一致）：
 *   单模块屏 → screenId（后端也接受 screenId.0）
 *   多槽屏   → screenId.slot
 * 齿轮面板只知道「哪一屏、第几个槽」，地址在这里算 —— 它不必懂后端规则。
 */
function instanceIdOf(scene: LayoutScene, slot: number): string {
  return scene.modules.length === 1 ? scene.id : scene.id + '.' + slot
}

/** 当前打开的齿轮面板：哪一屏的哪个槽，面板浮在哪个坐标。 */
const gear = ref<{ sceneId: string; slot: number; anchor: { x: number; y: number } } | null>(null)

/** 齿轮面板编辑中的实例（从屏树里现查，保证与预览是同一份数据）。 */
const gearScene = computed<LayoutScene | null>(() => {
  const hit = gear.value
  if (!hit) return null
  return (layout.value?.scenes ?? []).find((scene) => scene.id === hit.sceneId) ?? null
})
/** slot = -1 是背景模块，它不是 LayoutInstance（没有 source / outline），面板不认它。 */
const gearInstance = computed<LayoutInstance | null>(() => {
  const scene = gearScene.value
  const hit = gear.value
  if (!scene || !hit || hit.slot < 0) return null
  return scene.modules[hit.slot] ?? null
})
const gearCapability = computed<PrimCapability | null>(() => {
  const instance = gearInstance.value
  if (!instance) return null
  return capabilities.value[instance.prim] ?? null
})
const gearModule = computed<ThemeModule | null>(() => {
  const instance = gearInstance.value
  if (!instance || !catalog.value) return null
  return catalog.value.modules.find((module) => module.id === instance.module) ?? null
})

/**
 * 「用哪一项」的候选池：把模块 uses 摊平成一个个具体分析项（§5.4.3）。
 *
 * uses 里可以直接写分析项 id，也可以写 `prim:rank` 这种「任何该原语的项目」。
 * 摊平的活在这里做，齿轮面板只负责画下拉 —— 面板不认识原语，也不认识分析项。
 */
const gearSources = computed<GearSource[]>(() => {
  const module = gearModule.value
  const known = blocks.value
  if (!module || !known) return []
  const out: GearSource[] = []
  const seen = new Set<string>()
  const push = (id: string, label: string) => {
    if (!id || seen.has(id)) return
    seen.add(id)
    out.push({ id, label })
  }
  for (const want of module.uses ?? []) {
    if (want.startsWith('prim:')) {
      const prim = want.slice('prim:'.length)
      for (const item of known.items) {
        if (item.prim === prim) push(item.key, item.name || item.key)
      }
      continue
    }
    const item = known.items.find((row) => row.key === want)
    push(want, item ? item.name || want : want)
  }
  return out
})

function openGear(sceneId: string, slot: number, anchor: { x: number; y: number }) {
  gear.value = { sceneId, slot, anchor }
}

function closeGear() {
  gear.value = null
}

/**
 * 面板改完：写进 plan.overrides 的对应地址。
 *
 * 这里**不切 custom** —— 换数据源、改数据、改外观都留在 default 模式（§5.3），
 * 这样主题升级后新加的屏还会自动出现。
 */
function onGearPatch(patch: GearPatch) {
  const scene = gearScene.value
  const hit = gear.value
  if (!scene || !hit || hit.slot < 0) return
  const { source, data, options } = patch
  plan.value = setOverride(plan.value, instanceIdOf(scene, hit.slot), { source, data, options })
  scheduleSave()
}

/** 面板上的「恢复默认」：把这一条 override 整个删掉。 */
function onGearReset() {
  const scene = gearScene.value
  const hit = gear.value
  if (!scene || !hit || hit.slot < 0) return
  plan.value = setOverride(plan.value, instanceIdOf(scene, hit.slot), { source: '', data: {}, options: {} })
  scheduleSave()
}

/* ---------------------------------------------------------------- 结构操作 */

/**
 * 把当前这份屏树物化成 custom 树的 items。
 *
 * 只有插屏 / 删屏 / 拖排序才走这条路（§5.3 唯一会切模式的三件事）。
 * 已经在 custom 上就原样返回 —— 用户排过的分组比反推出来的更可信。
 */
function customItems(): PlanNode[] {
  const current = layout.value
  if (!current) return []
  const next = toCustom(plan.value, current.scenes, current.transition)
  return next.items ?? []
}

function setCustom(items: PlanNode[]) {
  plan.value = { ...plan.value, mode: 'custom', items, overrides: {} }
  scheduleSave()
}

/**
 * 把一条模块（或分析项）变成一屏。
 *
 * 拖进来的是模块：按它的档位建屏 —— full 直接一屏，half / third 得先挑一个
 * 该档位的背景模块（主题只有一两个背景时用第一个；没有背景模块就建不出来，
 * 返回一句人话让用户知道为什么）。拖进来的是分析项：先看哪个模块能承接它，
 * 取第一个能接的模块，再照它建屏。
 */
function screenFrom(payload: DragPayload): PlanScreen | string {
  const known = catalog.value
  if (!known) return '主题素材库还没读到，等一下再拖'

  let module: ThemeModule | undefined
  let source = ''
  if (payload.kind === 'module') {
    module = known.modules.find((row) => row.id === payload.id)
    if (!module) return '素材库里没有「' + payload.id + '」这个模块'
  } else {
    source = payload.id
    //: prim: 前缀是「按原语兜底」，任何承接该原语的模块都算命中。
    module = known.modules.find((row) => (row.uses ?? []).includes(source))
    if (!module) {
      return '没有哪个模块能承接「' + source + '」 —— 换一个分析项，或者换个主题'
    }
  }

  if (module.tier === 'full') {
    const screen: PlanScreen = { tier: 'full', module: module.id }
    if (source) screen.source = source
    return screen
  }
  const background = known.backgrounds.find((row) => row.tier === module?.tier)
  if (!background) {
    return '这个主题没有 ' + (module.tier === 'half' ? '二分' : '三分') + '背景，放不下这一档的模块'
  }
  const screen: PlanScreen = { tier: module.tier, background: background.id, modules: [] }
  const slot: { module: string; source?: string } = { module: module.id }
  if (source) slot.source = source
  screen.modules = [slot]
  return screen
}

/** 在 index 之前插一屏。payload 为 null = 插一屏空的（用第一个整屏模块兜底）。 */
function onInsert(index: number, payload: DragPayload | null) {
  const items = [...customItems()]
  const at = Math.max(0, Math.min(items.length, index))
  if (!payload) {
    //: 空屏：挑第一个整屏模块。整屏模块是主题的主笔，插屏等于插一页它。
    const first = (catalog.value?.modules ?? []).find((module) => module.tier === 'full')
    if (!first) {
      addHint.value = '这个主题没有整屏模块，插不了空屏 —— 从左边拖一个模块进来'
      return
    }
    addHint.value = ''
    items.splice(at, 0, { tier: 'full', module: first.id })
    setCustom(items)
    return
  }
  const made = screenFrom(payload)
  if (typeof made === 'string') {
    addHint.value = made
    return
  }
  addHint.value = ''
  items.splice(at, 0, made)
  setCustom(items)
}

/**
 * 删掉某一屏（slot = -1）或这一屏里的某个槽。
 *
 * 删槽只删那个模块，屏还在；删到最后一个槽时把整屏一起删掉 —— 留下一个
 * 没有内容的空壳背景没有意义（§5.4.2 的「删背景模块 = 删整屏」同理）。
 */
function onRemove(sceneId: string, slot: number) {
  const current = layout.value
  if (!current) return
  const index = current.scenes.findIndex((scene) => scene.id === sceneId)
  if (index < 0) return
  const items = [...customItems()]
  if (slot < 0 || current.scenes[index].modules.length <= 1) {
    //: 删的是背景模块，或删的是这一屏最后一个槽 → 整屏消失。
    if (!dropScene(items, index)) return
    setCustom(items)
    if (gear.value?.sceneId === sceneId) closeGear()
    return
  }
  //: 只是少一个槽：按线性序号定位那一屏，再把槽摘掉。
  const screen = screenAt(items, index)
  if (!screen || !Array.isArray(screen.modules)) return
  screen.modules = screen.modules.filter((_, at) => at !== slot)
  setCustom(items)
  if (gear.value?.sceneId === sceneId && gear.value.slot === slot) closeGear()
}

/** 按线性序号取那一屏（同时拿到它所在的数组，改得动）。 */
function screenAt(nodes: PlanNode[], index: number): PlanScreen | null {
  const walk = (list: PlanNode[]): PlanScreen | null => {
    for (const node of list) {
      if ('group' in node && node.group) {
        const hit = walk(node.items ?? [])
        if (hit) return hit
        continue
      }
      const screen = node as PlanScreen
      if (index === 0) return screen
      index -= 1
    }
    return null
  }
  return walk(nodes)
}

/** 从树里删掉第 index 屏；删完变空的组一起拆掉（空组后端会报 issue 跳过）。 */
function dropScene(nodes: PlanNode[], index: number): boolean {
  const walk = (list: PlanNode[]): boolean => {
    for (let at = 0; at < list.length; at += 1) {
      const node = list[at]
      if ('group' in node && node.group) {
        if (walk(node.items ?? [])) {
          //: 组被掏空了就整组摘掉 —— 留着它只会换来一条 issue。
          if (!(node.items ?? []).length) list.splice(at, 1)
          return true
        }
        continue
      }
      if (index === 0) {
        list.splice(at, 1)
        return true
      }
      index -= 1
    }
    return false
  }
  return walk(nodes)
}

/**
 * 拖到已有模块上：换模块（同档位内）。
 *
 * 档位必须相符 —— 半屏屏放不下整屏模块，这不是「不太好看」而是后端会直接拒绝。
 * 承接关系也顺手校验：拖的是分析项就要求目标模块的 uses 认它。
 */
function onSwap(sceneId: string, slot: number, payload: DragPayload) {
  const current = layout.value
  if (!current) return
  const index = current.scenes.findIndex((scene) => scene.id === sceneId)
  if (index < 0 || slot < 0) return
  const known = catalog.value
  if (!known) return

  const tier = current.scenes[index].tier
  let module: ThemeModule | undefined
  let source = ''
  if (payload.kind === 'module') {
    module = known.modules.find((row) => row.id === payload.id)
    if (!module) return
    if (module.tier !== tier) {
      addHint.value = tierName(tier) + '屏只放得下' + tierName(tier) + '档模块，这个是' + tierName(module.tier) + '档'
      return
    }
  } else {
    source = payload.id
    module = findHost(known, payload.id, tier)
    if (!module) {
      addHint.value = '没有' + tierName(tier) + '档模块能承接「' + payload.id + '」'
      return
    }
  }

  const items = [...customItems()]
  const screen = screenAt(items, index)
  if (!screen) return
  const list = screen.modules
  if (!Array.isArray(list) || slot >= list.length) return
  const next: { module: string; source?: string } = { module: module.id }
  if (source) next.source = source
  list[slot] = next
  addHint.value = ''
  setCustom(items)
}

/** 拖到空槽里 / 换背景：把模块放进这一屏的某个位置。 */
function onAssign(sceneId: string, slot: number, payload: DragPayload) {
  const current = layout.value
  if (!current) return
  const scene = current.scenes.find((row) => row.id === sceneId)
  if (!scene) return
  //: slot = -1 是背景写回（PageEditor 把落在空白处的拖放映射到背景）。
  //: 换背景是「同档位内换一个背景模块」，槽里的内容一个不动。
  if (slot < 0) {
    const known = catalog.value
    if (!known) return
    const wanted = payload.kind === 'module'
      ? known.modules.find((row) => row.id === payload.id)
      : findHost(known, payload.id, scene.tier)
    if (!wanted) return
    if (wanted.tier !== scene.tier) {
      addHint.value = tierName(scene.tier) + '屏装不下' + tierName(wanted.tier) + '档模块'
      return
    }
    //: 换背景只认背景模块（不含 content）；主题里没有这样的模块就直说。
    const background = known.backgrounds.find((row) => row.id === payload.id)
    if (payload.kind === 'module' && !background) {
      addHint.value = '「' + payload.id + '」不是背景模块，拖到槽上才能换内容'
      return
    }
    addHint.value = ''
    onSwap(sceneId, Math.max(0, slot), payload)
    return
  }
  onSwap(sceneId, slot, payload)
}

/** 按档位找一个能承接这一项的模块。 */
function findHost(known: ThemeCatalog, item: string, tier: string): ThemeModule | undefined {
  return known.modules.find(
    (row) => row.tier === tier && (row.uses ?? []).includes(item)
  )
}

const TIER_TEXT: Record<string, string> = { full: '整屏', half: '二分', third: '三分' }
function tierName(tier: string): string {
  return TIER_TEXT[tier] ?? tier
}

/* ---------------------------------------------------------------- 加载 */

/** 一句话提示（拖拽被拒、插屏失败…）。不弹窗，只挂在左栏底部一行。 */
const addHint = ref('')

/**: 左栏高亮的「正在拖的那一项」。LibraryPane 用它压暗自己；松手就清掉。 */
const dragging = ref('')

function onLibraryDragstart(payload: DragPayload) {
  dragging.value = payload.kind + ':' + payload.id
  addHint.value = ''
}

function onLibraryDragend() {
  dragging.value = ''
}

/**
 * 点选兜底：不能拖的地方（触屏、或者用户就爱点）用它。
 *
 * 点模块 = 追加到最后一屏之后；点分析项 = 追加一屏画得出来的。和拖到末尾一致。
 */
function onLibraryPick(payload: DragPayload) {
  onInsert(layout.value?.scenes.length ?? 0, payload)
}

/** 主题清单：读不出来就只禁用「导出单文件」，取舍页本身照常工作。 */
async function loadTemplates() {
  try {
    const result = await fetchTemplates()
    templates.value = result.templates
    templateError.value = ''
    return result.fallback || result.templates[0]?.id || ''
  } catch (err) {
    templates.value = []
    templateError.value = '报告主题不可用：' + (err instanceof Error ? err.message : String(err))
    return ''
  }
}

/** 主题素材库（模块库 / 背景库 / 过场）：读不出来左栏就只有分析项库。 */
async function loadCatalog(id: string) {
  catalog.value = null
  catalogError.value = ''
  if (!id) return
  try {
    const detail = await fetchTemplateDetail(id)
    catalog.value = detail.catalog
  } catch (err) {
    catalogError.value = '主题素材库没读到：' + (err instanceof Error ? err.message : String(err))
  }
}

/**
 * 分析项目录。读不出来不算错 —— 老后端没有 /api/blocks 时，左栏的分析项库
 * 整个不出现，改数据 / 改外观照常工作（所以这里单独 catch，不并进 load()）。
 */
async function loadBlocks() {
  try {
    blocks.value = await fetchBlocks()
    blocksError.value = ''
  } catch (err) {
    blocks.value = null
    blocksError.value = '分析项目录没读到：' + (err instanceof Error ? err.message : String(err))
  }
}

async function load() {
  const id = reportId.value
  error.value = ''
  loading.value = true
  const templatesTask = loadTemplates()
  try {
    if (!id) throw new Error('地址里没有报告 id')
    //: 三份并行取：候选包、已存取舍、分析项目录。目录失败在 loadBlocks 里自己咽掉。
    const [data, saved] = await Promise.all([
      fetchCandidates(id),
      fetchPlan(id).catch(() => null),
      loadBlocks()
    ])
    candidates.value = data

    //: 主题：存档 plan 里记着的那一份优先；没有就沿用清单给的默认主题。
    const fallback = await templatesTask
    const wanted = (saved?.theme ?? '') || fallback
    templateId.value = wanted || ''
    if (wanted) await loadCatalog(wanted)

    //: 版式：存档 plan 归一化后直接用。空 plan（什么都没改）也照常解析 ——
    //: 那正好是「照主题原本的样子」，右栏必须有东西可看。
    plan.value = saved ? normalizePlan(saved, templateId.value) : emptyPlan(templateId.value)
    await loadLayout()
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err)
  } finally {
    loading.value = false
  }
}

onMounted(load)
watch(() => props.id, load)

/* ---------------------------------------------------------------- 两栏的高度 */

/**
 * 两栏必须有**确定**高度，页面上又不能靠 CSS 算 ——
 * 上面压着应用顶栏（sticky，62px）、页头（标题 + 摘要 + 三颗 pill，约 172px）、
 * 重新分析盒（约 49px）、本页吸附条（约 95px），加起来随窗口宽度变（窄屏时摘要换行会更高），
 * 下面还压着一条 fixed 的操作条（70px）。
 *
 * 之前写死 calc(100dvh - 62px - 90px)，实测在 1440×900 下画布底边仍探到操作条底下 70px：
 * 那一片的鼠标事件全被操作条吃掉，屏里的模块悬停不出浮标、拖放也落不进去。
 *
 * 所以改成**量**：挂载后取两栏容器的真实顶端，可用高度 = 视口高 - 顶端 - 操作条高 - 一点余量。
 * 宽度变化（标题换行）会让顶端变，跟着重算。
 */
const mainEl = ref<HTMLElement | null>(null)
const topbarEl = ref<HTMLElement | null>(null)
const barEl = ref<HTMLElement | null>(null)
const mainH = ref(0)
/** 底部操作条量不出来时的兜底高度（实测 70px，留一点余量）。 */
const BAR_RESERVE = 86

/**
 * 上一次测量时的「输入」。**只在这两个数变了才重测** ——
 * ResizeObserver 观察的容器高度会被写回去的 height 反向撑开，不加这道闸会自己触发自己。
 */
let lastW = 0
let lastVH = 0
let lastSticky = -1
let lastBar = -1

function measureMain(force = false) {
  const el = mainEl.value
  if (!el) return
  //: 滚动到两栏顶部时，真正吃掉高度的不是它的文档坐标，而是**两条吸附栏 + 底部固定条**：
  //: 应用顶栏（--topbar-h）+ 本页吸附条（.sel-topbar，里面有几行提示时会变高）
  //: + 底部操作条（.select-bar）+ 上下各一点余量。
  const appH = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--topbar-h')) || 62
  const stickyH = topbarEl.value?.offsetHeight ?? 0
  const barH = barEl.value?.offsetHeight ?? BAR_RESERVE
  const vh = window.innerHeight
  const w = el.clientWidth
  //: 四个输入都进闸：提示条多一行、操作条换行变高，都要重算
  if (!force && w === lastW && vh === lastVH && stickyH === lastSticky && barH === lastBar) return
  lastW = w
  lastVH = vh
  lastSticky = stickyH
  lastBar = barH
  const h = vh - appH - stickyH - barH - 16
  //: 下限取 360 而不是 420：1280×720 那种矮窗口可用高度只剩约 381px，
  //: 定 420 会反过来把画布顶到操作条下面（实测 covered=+18）。
  mainH.value = Math.max(360, Math.min(1200, Math.round(h)))
}

const mainStyle = computed(() => (mainH.value ? { height: mainH.value + 'px' } : {}))

let mainWatch: ResizeObserver | null = null
/** resize 的事件回调与 removeEventListener 必须**同一个引用**，所以单独抽出来。 */
const onResize = () => measureMain()

/**
 * 等两栏真正出现在 DOM 里再量。
 *
 * **不能只信 onMounted**：整块主体包在 `v-if="!loading"` 里，挂载时 `mainEl` 还是 null，
 * 直接量会立刻 return，之后就再也没人量了 —— 结果一直是 CSS 那道兜底值
 * （`calc(100dvh - 62px - 90px)`，1440×900 下算出 652px），画布底边探到操作条下面 70px。
 * 模板 ref 本身是响应式的，等它出现再量就行。
 */
function startWatching() {
  const el = mainEl.value
  if (!el || typeof ResizeObserver === 'undefined') return
  mainWatch?.disconnect()
  mainWatch = new ResizeObserver(() => measureMain())
  //: 观察外层容器：它由 body 高度撑开，不会反过来被写回的 height 影响
  mainWatch.observe(el.parentElement ?? el)
}

watch(mainEl, (el) => {
  if (!el) return
  measureMain(true)
  startWatching()
})

onMounted(() => {
  measureMain(true)
  startWatching()
  window.addEventListener('resize', onResize)
})

/**
 * 换主题。
 *
 * 这是「换整套版式」，不是改一个选项：旧 plan 里的 overrides 是按老主题的实例 id
 * 写的，换了主题基本全合不上（后端会逐条记 issue 丢掉）。所以直接清空，
 * 回到新主题原本的样子 —— 这比留一堆「已忽略」要让用户看得懂。
 */
async function onTemplateChange(event: Event) {
  const wanted = (event.target as HTMLSelectElement | null)?.value ?? ''
  if (!wanted || wanted === templateId.value) return
  templateId.value = wanted
  plan.value = emptyPlan(wanted)
  addHint.value = ''
  closeGear()
  busyTemplate.value = true
  try {
    await loadCatalog(wanted)
    await loadLayout()
    scheduleSave()
  } finally {
    busyTemplate.value = false
  }
}

/**
 * 重新分析跑完：候选包整个换了（屏数、能画出来的项都可能变）。
 *
 * 顺序很要紧 —— 先把手上这份取舍存下去（防抖窗口里可能还没落盘），
 * 再重新拉候选包与版式；旧 plan 里指到已消失实例的 override 会在
 * 后端 _apply_overrides 里被丢掉并记 issue，不会把界面卡住。
 */
async function onReanalyzed() {
  await flushSave()
  await load()
}

/* ---------------------------------------------------------------- 存 plan */

const saving = ref(false)
const savedAt = ref('')
const saveError = ref('')
const saveLabel = computed(() => {
  if (saving.value) return '正在存…'
  if (saveError.value) return saveError.value
  if (savedAt.value) return '已存 ' + savedAt.value
  return touched.value ? '' : '还没改过'
})

let saveTimer: ReturnType<typeof setTimeout> | null = null

function cancelSaveTimer() {
  if (saveTimer !== null) {
    clearTimeout(saveTimer)
    saveTimer = null
  }
}

async function flushSave() {
  cancelSaveTimer()
  if (!candidates.value) return
  saving.value = true
  saveError.value = ''
  try {
    //: 什么都没改就存 null：后端会把旧 plan 删掉，报告回到主题原本的样子。
    const payload = touched.value ? normalizePlan(plan.value, templateId.value) : null
    await savePlan(reportId.value, payload)
    savedAt.value = new Date().toLocaleTimeString('zh-CN', { hour12: false })
  } catch (err) {
    saveError.value = '取舍没存上：' + (err instanceof Error ? err.message : String(err))
  } finally {
    saving.value = false
  }
}

function scheduleSave() {
  cancelSaveTimer()
  saveTimer = setTimeout(() => {
    saveTimer = null
    void flushSave()
  }, 500)
}

/**
 * 版式重解。
 *
 * 每次 plan 变了都要重解一遍 —— 右栏的版式条、齿轮面板的实例、屏树都从这份
 * 解出来的结构来。但与预览的 700ms 防抖不同，这里不做防抖：解一次是纯内存计算
 * （几百毫秒级），而防抖会让「拖完一屏、版式条晚一拍才更新」看起来像卡住。
 */
watch(plan, () => { void loadLayout() }, { deep: true })

/** 清空全部改动 = 回到主题原本的样子。 */
function resetAll() {
  plan.value = emptyPlan(templateId.value)
  addHint.value = ''
  closeGear()
  scheduleSave()
}

/**
 * 「预览里没有」这一类提示：屏树解出来了、但用户拖进来的模块没有数据。
 * 后端的 issues 里已经有原话，这里只把它收成一句给人看的。
 */
const issueHint = computed(() => {
  const first = issues.value[0]
  if (!first) return ''
  return issueCount.value > 1 ? first.message + '（还有 ' + (issueCount.value - 1) + ' 条）' : first.message
})

/* ---------------------------------------------------------------- 导出 */

const exporting = ref(false)
const exportError = ref('')
//: 参数改动还没重跑就去导出 —— 这时导出的仍是上一次分析的结果。
//: 不直接拦死：用旧结果导出也是一个真实需求（只是必须先讲清楚）。
const dirtyParams = ref<string[]>([])
const askDirty = ref(false)
/** 脏参数提示条上点「就用旧结果导出」时该走哪条导出路：'report' | 'template'。 */
const dirtyIntent = ref<'report' | 'template'>('report')
const reanalyzeRef = ref<{ expand: () => void } | null>(null)

/** 「先重跑」：把参数盒子展开，让用户自己点那一下（代价写在按钮上）。 */
function goReanalyze() {
  askDirty.value = false
  reanalyzeRef.value?.expand()
}

/**
 * 用户点导出时参数是脏的 —— 记住他点的是哪一个导出，等他在提示条上选完
 * 「先重跑 / 就用旧结果」再回到同一条路上。不记的话「就用旧结果导出」会把
 * 点「导出单文件」的人带去「导出成正式报告」，出来的是另一个文件。
 */
async function exportAnyway() {
  askDirty.value = false
  const wanted = dirtyIntent.value
  dirtyIntent.value = 'report'
  if (wanted === 'template') await doExportTemplate(true)
  else await doExport(true)
}

async function backToReport() {
  await flushSave()
  await router.push('/report/' + encodeURIComponent(reportId.value))
}

/**
 * 导出「报告模板」单文件 HTML —— 取舍 + 主题 → 一份可离线打开的成品。
 *
 * 与 doExport 的关系：后端这条路由**同时**会重写 reports/<id>.json（同源同逻辑），
 * 所以它就是「导出成正式报告 + 多给一份单文件」。这里不跳转报告页 —— 用户要的
 * 是拿走那个文件，跳页反而把「已保存到 …」这句提示盖掉了。
 */
async function doExportTemplate(force = false) {
  if (busyTemplate.value || exporting.value || loading.value) return
  if (!force && dirtyParams.value.length) {
    dirtyIntent.value = 'template'
    askDirty.value = true
    return
  }
  askDirty.value = false
  busyTemplate.value = true
  templateOk.value = ''
  exportError.value = ''
  try {
    await flushSave()
    if (saveError.value) throw new Error(saveError.value)
    const result = await exportTemplateHtml(reportId.value, templateId.value, '')
    const size = result.htmlBytes >= 1024 * 1024
      ? (result.htmlBytes / 1024 / 1024).toFixed(1) + ' MB'
      : Math.round(result.htmlBytes / 1024) + ' KB'
    templateOk.value = '已导出 ' + result.name + '（' + size + '）到 ' + result.htmlDir
    setTimeout(() => (templateOk.value = ''), 10000)
  } catch (err) {
    exportError.value = err instanceof Error ? err.message : String(err)
  } finally {
    busyTemplate.value = false
  }
}

async function doExport(force = false) {
  if (exporting.value || loading.value) return
  //: 参数改了却没重跑：先问一句，别让人以为导出的就是新参数的结果。
  if (!force && dirtyParams.value.length) {
    dirtyIntent.value = 'report'
    askDirty.value = true
    return
  }
  askDirty.value = false
  exporting.value = true
  exportError.value = ''
  try {
    //: 导出读的是盘上的 plan —— 必须先把最后 500ms 内的改动落下去。
    await flushSave()
    if (saveError.value) throw new Error(saveError.value)
    await exportPlan(reportId.value)
    //: 导出已经把取舍后的版本覆盖写回 reports/<id>.json。顺手把内存态也换成它，
    //: 否则 Report.vue 的第 ① 条短路（内存里就是这一份）会拿旧数据渲染。
    try {
      const fresh = await fetchReport(reportId.value)
      setReport(fresh, 'api', reportId.value)
    } catch {
      setReport(null, 'none', '')
    }
    await router.push('/report/' + encodeURIComponent(reportId.value))
  } catch (err) {
    exportError.value = err instanceof Error ? err.message : String(err)
  } finally {
    exporting.value = false
  }
}

onBeforeUnmount(() => {
  cancelSaveTimer()
  window.removeEventListener('resize', onResize)
  if (mainWatch) {
    mainWatch.disconnect()
    mainWatch = null
  }
})

/* ---------------------------------------------------------------- 头部统计 */

//: 候选包是完整报告，群名 / 时间 / 条数都在它的 meta 里 —— 不是顶层（照 store.ts:278 与 Analyze.vue:28）
const meta = computed(() => candidates.value?.meta ?? {})
const groupLabel = computed(() => String(meta.value.group_name || '本群'))
const rangeText = computed(
  () => dateRange(meta.value.time_range?.start, meta.value.time_range?.end) || '时间范围未知'
)
const totalMessages = computed(() => Number(meta.value.total_messages ?? 0) || 0)
</script>

<template>
  <div class="wrap select-page">
    <!-- 头部：这一页在干什么 + 一眼能看到候选包有多大 -->
    <section class="head rise">
      <p class="eyebrow">SELECT · 取舍</p>
      <h1 class="head-title">把这本册子照你的意思排一遍</h1>
      <p class="head-sub">
        右边就是成品：每一屏都按主题真画出来了。把左边的东西拖进去，点模块上的齿轮改数据与外观，
        两屏之间的缝里还能插一屏。<b>什么都不动直接导出，就是主题原本的样子。</b>
      </p>
      <div v-if="!loading && candidates" class="head-meta">
        <span class="pill pill-accent">{{ groupLabel }}</span>
        <span class="pill">{{ rangeText }}</span>
        <span class="pill">{{ num(totalMessages) }} 条消息</span>
        <span v-if="sceneCount" class="pill">{{ sceneCount }} 屏 · {{ moduleCount }} 块</span>
      </div>
    </section>

    <!-- 重新分析（§1.6）：改参数只重跑脏的那几层，不用回上传页重来一遍。
         这里刻意不用 v-if="!loading && candidates" —— 重跑完 onReanalyzed 会把 loading
         翻成 true 去重新拉候选包，带上 loading 条件就会把整个盒子卸载再挂回来：
         折叠状态被重置（用户刚展开的参数列表当场合上）、「重新分析完成」也来不及显示。 -->
    <ReanalyzeBox
      ref="reanalyzeRef"
      v-if="candidates"
      :report-id="reportId"
      :disabled="exporting"
      @done="onReanalyzed"
      @dirty="dirtyParams = $event"
    />

    <p v-if="error" class="sel-alert" role="alert">
      {{ error }}
      <button class="btn btn-sm btn-ghost" type="button" @click="router.push('/')">回到上传页</button>
    </p>

    <p v-else-if="loading" class="tiny muted">正在读候选包…（大群的候选包有一两兆，稍等一下）</p>

    <template v-else-if="candidates">
      <!-- 顶栏：主题 + 计数 + 一句话状态收拢成一条 sticky。
           旧版这里还有「标准 / 自定义」两个模式 tab —— 新契约里没有模式了，删掉。 -->
      <section class="sel-topbar rise" ref="topbarEl">
        <div class="topbar-row">
          <label class="mode-field">
            <span class="tiny">报告主题</span>
            <select
              class="select select-sm"
              :value="templateId"
              aria-label="报告主题"
              :disabled="!templateReady || busyTemplate || exporting"
              @change="onTemplateChange"
            >
              <option v-if="!templateReady" value="">（没有可用主题）</option>
              <option v-for="t in templates" :key="t.id" :value="t.id">{{ t.name }}</option>
            </select>
          </label>

          <div class="topbar-meta">
            <span class="pill">{{ sceneCount }} 屏</span>
            <span class="pill">{{ moduleCount }} 块</span>
            <span v-if="plan.mode === 'custom'" class="pill pill-accent2" title="插屏 / 删屏 / 拖排序之后版式就是你自己的一份了">
              自定义版式
            </span>
            <span class="tiny muted">{{ saveLabel }}</span>
          </div>

          <div class="topbar-actions">
            <button class="btn btn-sm btn-ghost" type="button" :disabled="!touched" @click="resetAll">
              回到主题原样
            </button>
          </div>
        </div>

        <p v-if="templateError" class="tiny warn">{{ templateError }}</p>
        <p v-else-if="layoutError" class="tiny warn">{{ layoutError }}</p>
        <p v-else-if="issueHint" class="tiny muted">
          {{ issueHint }}
        </p>
      </section>

      <!-- 两栏（THEME-CONTRACT §5.4）：左边素材库，右边实时预览本身就是版式条。
           没有中间那栏 —— 屏卡列表就是画面本身，编辑入口浮在画面上。 -->
      <div class="sel-main" ref="mainEl" :style="mainStyle">
        <aside class="sel-left">
          <LibraryPane
            v-if="catalog"
            :catalog="catalog"
            :blocks="blocks"
            :dragging="dragging"
            @dragstart="onLibraryDragstart"
            @pick="onLibraryPick"
          />
          <p v-else-if="catalogError" class="tiny warn left-pad">{{ catalogError }}</p>
          <p v-else class="tiny muted left-pad">正在读主题素材库…</p>

          <p v-if="blocksError" class="tiny muted left-pad">{{ blocksError }}</p>
          <p v-if="addHint" class="tiny warn left-pad">{{ addHint }}</p>
        </aside>

        <section class="sel-right" @dragend="onLibraryDragend">
          <PageEditor
            v-if="catalog"
            :report-id="reportId"
            :template="templateId"
            :plan="plan"
            :catalog="catalog"
            @gear="openGear"
            @remove="onRemove"
            @insert="onInsert"
            @assign="onAssign"
            @swap="onSwap"
          />
          <p v-else class="tiny muted">主题素材库还没读到，右栏空着。</p>
        </section>
      </div>

      <!-- 齿轮面板：悬浮在预览上，改的就是这一个实例。 -->
      <GearPanel
        v-if="gearInstance"
        :open="true"
        :instance="gearInstance"
        :capability="gearCapability"
        :module="gearModule"
        :sources="gearSources"
        :anchor="gear!.anchor"
        @update:open="closeGear"
        @patch="onGearPatch"
        @reset="onGearReset"
      />

      <p v-if="exportError" class="sel-alert" role="alert">{{ exportError }}</p>
      <p v-if="templateOk" class="sel-alert sel-ok" role="status">{{ templateOk }}</p>

      <!-- 参数改了但还没重跑：导出的仍是上一次分析的结果，先问一句 -->
      <div v-if="askDirty" class="sel-alert sel-dirty" role="alert">
        <span>
          有 {{ dirtyParams.length }} 个参数改了还没重新分析。现在导出，用的仍是上一次分析的结果。
        </span>
        <button class="btn btn-sm btn-ghost" type="button" @click="goReanalyze">先重跑</button>
        <button class="btn btn-sm btn-ghost" type="button" @click="exportAnyway">就用旧结果导出</button>
        <button class="mini" type="button" title="关掉这句提示" @click="askDirty = false">×</button>
      </div>

      <!-- 底部操作条 -->
      <div class="select-bar" ref="barEl">
        <div class="bar-info">
          <strong>{{ sceneCount }} 屏 · {{ moduleCount }} 块</strong>
          <span class="tiny muted">{{ touched ? '有改动，导出时会用这一份' : '还没改过，导出就是主题原样' }}</span>
        </div>
        <div class="bar-actions">
          <button class="btn btn-sm btn-ghost" type="button" :disabled="exporting" @click="backToReport">
            先看现在的报告
          </button>

          <span class="bar-template tiny muted" :title="templateError || '按取舍导出选中的主题（单文件，可离线打开）'">
            {{ templateName || '（没有可用主题）' }}
          </span>
          <button
            class="btn btn-sm"
            type="button"
            :disabled="busyTemplate || exporting || loading || !templateReady"
            :title="templateReady ? '导出成单文件 HTML，可拷走后直接打开' : templateError || '没有可用的报告主题'"
            @click="doExportTemplate()"
          >
            {{ busyTemplate ? '正在生成…' : '导出单文件' }}
          </button>

          <button class="btn btn-primary" type="button" :disabled="exporting || busyTemplate || loading" @click="doExport()">
            {{ exporting ? '正在导出…' : '导出成正式报告' }}
          </button>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
/* ---------------------------------------------------------------- 页面骨架 */
.select-page {
  display: flex;
  flex-direction: column;
  gap: 18px;
  padding-bottom: 96px;
}

.head-title { margin: 6px 0 10px; }
.head-sub { max-width: 70ch; }
.head-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 14px;
}

/* ---------------------------------------------------------------- 顶栏 */
.sel-topbar {
  position: sticky;
  /*: 吸附在应用顶栏**下面**，不是压在它身上。
     top:0 时这条会被 .topbar（app-shell 的顶栏，height 62px、z-index 30）盖住上半截 ——
     实测截图里「37 屏 / 58 块 / 还没改过」那行数字和「回到主题原样」按钮都被切掉一条。 */
  top: var(--topbar-h);
  z-index: 20;
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 16px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--panel);
  box-shadow: var(--shadow-soft);
}
.topbar-row {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  align-items: flex-end;
}
.mode-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.topbar-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  flex: 1 1 auto;
}
.topbar-actions {
  display: flex;
  gap: 8px;
  margin-left: auto;
}

/* ---------------------------------------------------------------- 两栏 */
/* 左栏 300–360px 固定，右栏吃满剩下的：预览是主角，不能被挤成窄条。
   行高用 min(0) 保证 flex 子项能真的收缩（否则内部滚动条永远不出现）。 */
.sel-main {
  display: grid;
  grid-template-columns: minmax(280px, 340px) minmax(0, 1fr);
  gap: 16px;
  /* 给一个**确定**高度，两栏才能各自内部滚。只写 min-height 是不够的：右栏的 iframe 是
     height:100%，父容器没有确定高度时它按内容撑开 —— 实测一屏接一屏排下去能到 9800px，
     整页变成一条看不到头的长图，齿轮/删除/插屏那几个浮标也全跑到屏幕外。

     高度必须**扣掉底部那条固定操作条**（它高约 70px，见 .select-bar）。原来写的是
     calc(100vh - 260px)，实测页面上方已占 370px，算出来的高度比实际可用高度多 200 多 px：
     滚到页面底部时，预览的下半截仍藏在操作条底下 —— 而那一片的鼠标事件全被操作条吃掉，
     屏里的模块悬停不出浮标、拖放也落不进去（无头 Chrome 实测：iframe 底边 1362px、
     操作条顶端 1233px，整整 129px 永远点不到）。

     这行的 clamp 只是**首屏兜底**（脚本还没跑、或禁用 JS 时）：真正的值由 measureMain()
     量出吸附条与操作条的实际高度后以内联 style 覆盖，见脚本里的「两栏的高度」段。 */
  height: clamp(360px, calc(100dvh - var(--topbar-h) - 90px), 1200px);
  align-items: stretch;
  /*: 用 scrollIntoView / 锚点跳过来时，别让这条吸附的顶栏盖住第一屏。 */
  scroll-margin-top: calc(var(--topbar-h) + 100px);
}
.sel-left {
  display: flex;
  flex-direction: column;
  min-height: 0;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--panel);
  overflow: hidden;
}
.left-pad {
  padding: 10px 12px;
}
.sel-right {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
}

/* ---------------------------------------------------------------- 提示条 */
.sel-alert {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  padding: 10px 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--panel);
  font-size: 13px;
}
.sel-ok { color: var(--accent); }
.sel-dirty { border-color: var(--accent2); }

/* ---------------------------------------------------------------- 底部条 */
.select-bar {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 30;
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  align-items: center;
  padding: 12px 20px;
  border-top: 1px solid var(--border);
  background: var(--panel);
  box-shadow: 0 -6px 20px rgb(0 0 0 / 8%);
}
.bar-info {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.bar-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  margin-left: auto;
}
.bar-template { margin-right: 2px; }

/* ---------------------------------------------------------------- 窄屏 */
@media (max-width: 960px) {
  .sel-main { grid-template-columns: minmax(0, 1fr); }
  .sel-left { max-height: 46vh; }
}
</style>
