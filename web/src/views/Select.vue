<script setup lang="ts">
// 取舍页（Phase B）：把分析产出的候选包挑成一份正式报告。
// 三段流水线的第二段：/api/candidates/{id} → 本页 → /api/plan/{id} → /api/export/{id}。
//
// 三条铁律（与 app/render/plans.py + app/render/blocks.py 一致）：
// ① plan 只存覆写字段：没改的项不进 plan，什么都不改直接导出 = 老样子；
// ② 值级只放开名字 / 标签 / 那行说明，value 永远不许碰；
// ③ 行级操作（删行 / 置顶 / 改格）只对「有行槽位」的项开放；单文件最大这类
//    记录型条目只做榜级（要不要、放第几位、标题与单位）。
//
// 每次改动 500ms 后自动存一次 plan，导出前再强存一次 —— 用户关掉页面也不至于丢。
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import BoardCard from '../components/BoardCard.vue'
import BoardEditor from '../components/BoardEditor.vue'
import ReanalyzeBox from '../components/ReanalyzeBox.vue'
import PageEditor from '../components/PageEditor.vue'
import {
  exportImages, exportPlan, exportTemplateHtml, fetchBlocks, fetchCandidates, fetchPlan,
  fetchReport, fetchTemplateDetail, fetchTemplates, savePlan
} from '../api'
import type { TemplateDetail, TemplateInfo } from '../api'
import { boardHint, buildBoards, setReport } from '../store'
import {
  applyPlanView, buildPlan, countBlockChanges, diffBlocks, expandPlan, isBlankSpec, isFullPlan,
  loadRemembered, mergeRemembered, planMode, planPages, pagesFromTemplate, planTemplate, saveRemembered
} from '../lib/plan'
import type { ModeWhitelist } from '../lib/plan'
import { dateRange, num } from '../lib/format'
import { boardSummary } from '../lib/summary'
import type { BoardSummary } from '../lib/summary'
import type {
  BlockDomain, BlockSpec, BoardView, DesignUnit, Plan, PlanBlock, PlanBoard, PlanCell, PlanMode, PlanPage, Report
} from '../types'
import type { Remembered } from '../lib/plan'

const props = defineProps<{ id: string }>()
const router = useRouter()

const reportId = computed(() => String(props.id || ''))

const loading = ref(true)
const error = ref('')
const candidates = ref<Report | null>(null)

/* ---------------------------------------------------------------- plan 状态 */
// defaultKeys 是后端给的推荐顺序（= 候选包 blocks.order 里画得出卡片的那部分），
// order 是用户排出来的顺序。项级开关与榜级覆写现在都落在 plan.blocks 同一张表里。
const defaultKeys = ref<string[]>([])
const order = ref<string[]>([])
const specs = ref<Record<string, PlanBoard>>({})

const saving = ref(false)
const savedAt = ref('')
const saveError = ref('')
const exporting = ref(false)
const exportError = ref('')
//: 参数改动还没重跑就去导出 —— 这时导出的仍是上一次分析的结果。
//: 不直接拦死：用旧结果导出也是一个真实需求（只是必须先讲清楚）。
const dirtyParams = ref<string[]>([])
const askDirty = ref(false)
//: 脏参数提示条上点「就用旧结果导出」时该走哪条导出路：'report' | 'template' | 'images'。
const dirtyIntent = ref<'report' | 'template' | 'images'>('report')
const reanalyzeRef = ref<{ expand: () => void } | null>(null)
//: 导出「单文件」用的报告模板。取舍页才是取舍的源头，所以这里也放一个入口：
//: 用户调完榜序/标题后可以直接出成品，不必先绕回报告页。
const templates = ref<TemplateInfo[]>([])
const templateId = ref('')
const templateError = ref('')
const busyTemplate = ref(false)
const templateOk = ref('')
const templateReady = computed(() => templates.value.length > 0)
//: 当前选中的模板声明了 imagePlan 才出得了图；null = 这个模板不出图。
const imagePlan = computed(() => templates.value.find((t) => t.id === templateId.value)?.images ?? null)
const imagesReady = computed(() => !!imagePlan.value)
/** 当前模板名（底部条只报一句用哪个）。 */
const templateName = computed(() => templates.value.find((t) => t.id === templateId.value)?.name ?? '')

/* ------------------------------------------------------- 两种模式（PLAN-207 §5.2） */
// 用户定案的流程是「先选模板 → 再选模式」。两个模式的区别只在**项集合**：
//   标准模式 = 模板 standard_items 说了算（用户什么都不用动）
//   自定义模式 = standard_items ∪ 兜底 − unsupported（模板没设计的项也进来）
// 显式改过的开关永远优先 —— 换模板/换模式不许把用户的手工选择冲掉。
const planTemplateId = ref('')
const planModeValue = ref<PlanMode | ''>('')
//: 当前模板的完整白名单（GET /api/templates/{id}）。null = 还没读到 / 读失败。
const templateDetail = ref<TemplateDetail | null>(null)
const templateDetailError = ref('')
const loadingDetail = ref(false)

/** 白名单三表里算模式缺省要用的那几个，收成 lib/plan.ts 认的形状。 */
const modeWhitelist = computed<ModeWhitelist | null>(() => {
  const hit = templateDetail.value
  if (!hit) return null
  return {
    standardItems: hit.standard_items ?? [],
    unsupported: hit.unsupported ?? [],
    hasFallback: (hit.fallback ?? []).length > 0
  }
})

/** 这一模式下每一项的缺省开关（只对候选包真有的项算）。 */
const modeBase = computed<Record<string, boolean>>(() => {
  const mode = planModeValue.value
  if (!mode) return {}
  const known = blockSpecs.value.map((item) => item.key)
  const wl = modeWhitelist.value
  if (!wl) return {}
  const out: Record<string, boolean> = {}
  for (const key of known) {
    if (wl.unsupported.includes(key)) out[key] = false
    else if (wl.standardItems.includes(key)) out[key] = true
    else if (mode === 'custom' && wl.hasFallback) out[key] = true
    else out[key] = false
  }
  return out
})

/* ---------------------------------------------------- 模块化编辑器（§5.3） */
// 排版只描述**分屏**：哪几屏、每屏放哪些块、几列。内容永远来自候选包 + blocks 段。
// pages 为 null = 用户还没动过排版，界面照模板 layout 显示；一动就接管。
const planPagesState = ref<PlanPage[] | null>(null)
/** 模板推荐的分屏（GET /api/templates/{id} 的 pages）。 */
const templatePages = computed<PlanPage[]>(() => pagesFromTemplate(templateDetail.value?.pages ?? []))

/** 界面现在显示的分屏：用户排过就用用户的，没排过就用模板的。 */
const shownPages = computed<PlanPage[]>(() => planPagesState.value ?? templatePages.value)
/** 用户到底动过排版没有。 */
const pagesTouched = computed(() => planPagesState.value !== null)

function onPagesChange(next: PlanPage[]) {
  planPagesState.value = next
  scheduleSave()
}

function onPagesReset() {
  planPagesState.value = null
  scheduleSave()
}

/** 标准模式会装多少项（界面提示用）。 */
const standardCount = computed(
  () => blockSpecs.value.filter((item) => (modeWhitelist.value?.standardItems ?? []).includes(item.key)).length
)
/** 自定义模式会装多少项（标准集合 ∪ 兜底 − 不支持）。 */
const customCount = computed(() => {
  const wl = modeWhitelist.value
  if (!wl) return 0
  return blockSpecs.value.filter((item) => {
    if (wl.unsupported.includes(item.key)) return false
    return wl.standardItems.includes(item.key) || wl.hasFallback
  }).length
})

/**
 * 切模板 / 切模式：把**没被用户手工改过**的开关刷成新模式给的缺省值。
 *
 * 判定「手工改过」用当前模式基线（modeBase）与用户态（blockOn）的差集 ——
 * 换了模式之后，原来的基线作废，但用户明确点过的那些要留着。
 */
function applyMode(nextMode: PlanMode | '', nextTemplate: string) {
  const prevBase = modeBase.value
  const before = { ...blockOn.value }
  const touched = new Set<string>()
  for (const item of blockSpecs.value) {
    const key = item.key
    if (!(key in before)) continue
    const base = prevBase[key]
    if (base === undefined) continue
    if (before[key] !== base) touched.add(key)
  }
  planModeValue.value = nextMode
  if (nextTemplate) planTemplateId.value = nextTemplate
  const base = modeBase.value
  if (!Object.keys(base).length) return
  const next = { ...before }
  for (const [key, value] of Object.entries(base)) {
    if (touched.has(key)) continue
    next[key] = value
  }
  blockOn.value = next
  scheduleSave()
}

async function loadTemplateDetail(id: string) {
  const wanted = id.trim()
  templateDetail.value = null
  templateDetailError.value = ''
  if (!wanted) return
  loadingDetail.value = true
  try {
    templateDetail.value = await fetchTemplateDetail(wanted)
  } catch (err) {
    templateDetailError.value = '模板白名单没读到：' + (err instanceof Error ? err.message : String(err))
  } finally {
    loadingDetail.value = false
  }
}

function onModeChange(next: PlanMode | '') {
  applyMode(next, planTemplateId.value)
}

function onPlanTemplateChange(event: Event) {
  const wanted = (event.target as HTMLSelectElement | null)?.value ?? ''
  planTemplateId.value = wanted
  templateId.value = wanted
  //: 换模板 = 换整套分屏。用户自己排的版是照旧模板的块排的，留着会得到一堆
  //: 「这一屏放的是新模板里不存在的块」，所以直接丢掉、回到新模板的排版。
  planPagesState.value = null
  void loadTemplateDetail(wanted)
  applyMode(planModeValue.value, wanted)
}

const showPreview = ref(false)
const opened = ref<Record<string, boolean>>({})
const limits = ref<Record<string, number>>({})

/** 展开着的榜默认先列 20 行：24 个榜 × 200 行一起画会卡。 */
const ROW_PAGE = 20

const allBoards = computed<BoardView[]>(() => buildBoards(candidates.value))
const boardMap = computed(() => {
  const map = new Map<string, BoardView>()
  for (const board of allBoards.value) map.set(board.key, board)
  return map
})

function boardOf(key: string): BoardView {
  return boardMap.value.get(key) ?? { key, title: key, unit: '', kind: 'entries', entries: [], items: [] }
}
function hasSpec(key: string): boolean {
  return !isBlankSpec(specs.value[key])
}
/**
 * 这一项现在到底开没开：卡片覆写优先，其次项级开关，都没表过态 = 开。
 *
 * 两处开关（榜单卡片的「关掉」与分析项列表里的勾选）指向的是同一件事，
 * 必须合成一个有效状态 —— 否则在分析项区关掉「话痨榜」，卡片区还亮着，
 * 底部那条「保留 N 个榜」也会跟着算错。
 */
function isOn(key: string): boolean {
  const spec = specs.value[key]
  if (spec && typeof spec.on === 'boolean') return spec.on
  if (key in blockOn.value) return blockOn.value[key] !== false
  return true
}
function isOff(key: string): boolean {
  return !isOn(key)
}

/* ---------------------------------------------------------------- 分析项 */
// 207 项分析项的目录与开关。目录来自 GET /api/blocks（后端唯一事实源，前端不硬编码），
// 开关状态是纯界面态；落盘时只写「与 defaultOn 不同」的那些项（见 diffBlocks）。
const blockDomains = ref<BlockDomain[]>([])
const blockSpecs = ref<BlockSpec[]>([])
//: 18 个设计单元的目录（GET /api/blocks 的 units 段）。只用来把 designUnit 翻成人话，
//: 真正的兼容判断用当前模板的 accepts，不用这里。
const blockUnits = ref<DesignUnit[]>([])
const blockOn = ref<Record<string, boolean>>({})
const blockQuery = ref('')
const blockOpen = ref<Record<string, boolean>>({})
//: 目录读不出来时只藏起这一区，榜级取舍照常工作。
const blocksError = ref('')

const blocksReady = computed(() => blockSpecs.value.length > 0)
/**
 * 候选包里有没有这一轮的 blocks 载荷（{version, order, items, errors}）。
 * 老报告没有这一段 —— 那就整块不出现，也不报错：那只是「这份报告没算过项级」，
 * 不是故障。
 */
const reportBlocksReady = computed(() => {
  const raw = candidates.value?.['blocks']
  if (!raw || typeof raw !== 'object') return false
  const order = (raw as Record<string, unknown>)['order']
  return Array.isArray(order) && order.length > 0
})
/** 这一区出不出现：目录读到了、且这份报告确实算过项级。 */
const showBlocks = computed(() => blocksReady.value && reportBlocksReady.value)
const blockFilter = computed(() => blockQuery.value.trim().toLowerCase())

/**
 * 每项的基线开关 —— diffBlocks 拿它当基线，plan 里只留**偏离基线**的项。
 *
 * 有模式时基线是「模板 + 模式」算出来的 modeBase，不是每项的 defaultOn：
 * 这样 plan 里记的永远是用户手工表过态的那几项，换模板/换模式不会把
 * 上百项全都写成显式开关（后端 expand_plan 会按 template + mode 现场补）。
 */
const blockDefaults = computed<Record<string, boolean>>(() => {
  const base = modeBase.value
  const out: Record<string, boolean> = {}
  for (const item of blockSpecs.value) out[item.key] = base[item.key] ?? item.defaultOn
  return out
})

/** 要写进 plan.blocks 的项（空 = 一个都没动，plan 里连这个键都不出现）。 */
const blockChanges = computed<PlanBlock[]>(() => diffBlocks(blockOn.value, blockDefaults.value))
const blockOnCount = computed(
  () => blockSpecs.value.filter((item) => blockOn.value[item.key] !== false).length
)

/** 搜索命中：name / desc / key 三处任一包含就算（不区分大小写）。 */
function matchBlock(item: BlockSpec): boolean {
  const q = blockFilter.value
  if (!q) return true
  return (item.name + ' ' + item.desc + ' ' + item.key).toLowerCase().includes(q)
}

/** 一个域里的全部项（不受搜索影响，用于「已选 x/y」与域级全开/全关）。 */
function domainItems(domain: string): BlockSpec[] {
  return blockSpecs.value.filter((item) => item.domain === domain)
}

/**
 * 渲染用的域行。搜索时只留命中项、空域整个不出现；
 * 不搜索时 16 个域全在（折叠与否由 blockOpen 决定）。
 */
const blockDomainRows = computed(() => {
  const rows: {
    domain: BlockDomain
    items: BlockSpec[]
    onCount: number
    total: number
  }[] = []
  for (const domain of blockDomains.value) {
    const all = domainItems(domain.key)
    if (!all.length) continue
    const items = blockFilter.value ? all.filter(matchBlock) : all
    if (blockFilter.value && !items.length) continue
    rows.push({
      domain,
      items,
      onCount: all.filter((item) => blockOn.value[item.key] !== false).length,
      total: all.length
    })
  }
  return rows
})

/** 搜索时一律展开（命中的域不该还藏着）；不搜索时听用户的折叠状态。 */
function isBlockOpen(domain: string): boolean {
  if (blockFilter.value) return true
  return blockOpen.value[domain] === true
}

function toggleBlockDomain(domain: string) {
  blockOpen.value = { ...blockOpen.value, [domain]: !isBlockOpen(domain) }
}

function onBlockQuery(event: Event) {
  const target = event.target as HTMLInputElement | null
  blockQuery.value = target ? target.value : ''
}

/** 改一项的开关。没变化的点击不落盘（少存一趟）。 */
function setBlock(key: string, on: boolean) {
  if (!(key in blockOn.value)) return
  if ((blockOn.value[key] !== false) === on) return
  blockOn.value = { ...blockOn.value, [key]: on }
  //: 这一项如果已经做成榜单卡片，把卡片那边的覆写一并跟上：两处开关是同一件事。
  if (order.value.includes(key)) {
    if (on) {
      if (specs.value[key]?.on === false) setSpec(key, { on: undefined })
    } else if (specs.value[key]?.on !== false) {
      setSpec(key, { on: false })
    }
  }
  scheduleSave()
}

function toggleBlock(key: string) {
  setBlock(key, blockOn.value[key] === false)
}

function setDomainBlocks(domain: string, on: boolean) {
  const next = { ...blockOn.value }
  let touched = false
  for (const item of domainItems(domain)) {
    if ((next[item.key] !== false) === on) continue
    next[item.key] = on
    touched = true
  }
  if (!touched) return
  blockOn.value = next
  scheduleSave()
}

/** 全开 / 全关：整张目录一次到位。 */
function setAllBlocks(on: boolean) {
  const next = { ...blockOn.value }
  let touched = false
  for (const item of blockSpecs.value) {
    if ((next[item.key] !== false) === on) continue
    next[item.key] = on
    touched = true
  }
  if (!touched) return
  blockOn.value = next
  scheduleSave()
}

/** 恢复默认 = 全部回到基线（有模式时是模板基线；这时 plan.blocks 整段消失）。 */
function resetBlocks() {
  const next: Record<string, boolean> = {}
  for (const item of blockSpecs.value) next[item.key] = blockDefaults.value[item.key] !== false
  blockOn.value = next
  scheduleSave()
}

/** 目录里没有 domains 段时的兜底：按 items 的 domain/domainName 自己归组。 */
function deriveDomains(items: BlockSpec[]): BlockDomain[] {
  const out: BlockDomain[] = []
  for (const item of items) {
    const key = item.domain
    if (!key) continue
    const hit = out.find((row) => row.key === key)
    if (hit) {
      hit.count += 1
      hit.defaultOn = hit.defaultOn && item.defaultOn
    } else {
      out.push({ key, name: item.domainName || key, defaultOn: item.defaultOn, count: 1 })
    }
  }
  return out
}

/**
 * 目录 + 已存 plan 的 blocks 段 → 开关初值（on 显式给了就用它）。
 *
 * 这份报告没有存档 plan 时，退到「上次的选择」（localStorage）里的 blocks：
 * 分析项 id 跨报告稳定，用户上次关掉的那几项多半还想关掉。
 */
function seedBlocks(
  list: BlockSpec[],
  saved: Plan | null,
  remembered: PlanBlock[] = [],
  /** 模式基线：给了就用它当初值，而不是每项的 defaultOn */
  base: Record<string, boolean> = {}
) {
  const on: Record<string, boolean> = {}
  for (const item of list) on[item.key] = base[item.key] ?? item.defaultOn
  const rows = saved && Array.isArray(saved.blocks) ? saved.blocks : remembered
  for (const row of rows) {
    if (!row || typeof row.key !== 'string') continue
    if (!(row.key in on)) continue
    if (typeof row.on === 'boolean') on[row.key] = row.on
  }
  blockOn.value = on
}

/* ---------------------------------------------------------- 模板兼容（设计单元） */
// 模板用 accepts 声明「我认哪些设计单元」。不在其中的项，导出的报告里画不出来 ——
// 所以这里要**当场置灰**，而不是等用户勾了一堆、导出时才无声消失。
// 当前模板还没读到（模板接口挂了）时一律按「都能选」，宁可多给不静默挡。

/** 当前模板接受的 18 个设计单元；null = 还不知道（模板清单没读到），不拦任何项。 */
const templateAccepts = computed<string[] | null>(() => {
  if (!templateReady.value) return null
  const hit = templates.value.find((t) => t.id === templateId.value)
  if (!hit) return null
  const list = hit.accepts ?? []
  //: 老模板没声明 accepts（undefined）与声明了空数组是两回事：
  //: 没声明 = 还没这套契约，按「全接受」；声明了空 = 明确什么都不接受。
  if (!Array.isArray(hit.accepts)) return null
  return list
})

/** 这一项在当前模板下能不能画出来。 */
function blockSupported(item: BlockSpec): boolean {
  const accepts = templateAccepts.value
  if (accepts === null) return true
  if (!item.designUnit) return true // 没登记设计单元的项不判兼容（交给引擎兜底）
  return accepts.includes(item.designUnit)
}

/** 当前模板下画不出来的项数（底部条与域头用它提示）。 */
const blockUnsupportedCount = computed(
  () => blockSpecs.value.filter((item) => !blockSupported(item)).length
)

/** designUnit 翻成人话，用在项行的 title 上。 */
function unitLabel(unitId: string): string {
  const hit = blockUnits.value.find((row) => row.id === unitId)
  if (!hit) return unitId
  return hit.name + (hit.form ? '：' + hit.form : '')
}

/**
 * 当前界面拼出来的 plan —— 与导出时后端收到的完全一样。
 *
 * 注意 blockChanges 的口径：选了模式之后，plan 里记的是**用户手工改过**的那些项；
 * 模式缺省由后端 expand_plan 按 template + mode 现场补，不落盘。
 * 这样换模板时用户的选择不会因为「基线变了」而全部被写成显式开关。
 */
const plan = computed<Plan>(() =>
  buildPlan(
    order.value,
    defaultKeys.value,
    specs.value,
    blockChanges.value,
    planTemplateId.value,
    planModeValue.value,
    planPagesState.value ?? undefined
  )
)
/** 有改动才不是全量（全量时导出的就是老样子）。 */
const changed = computed(() => !isFullPlan(plan.value) || !!planModeValue.value)
/**
 * 导出后的样子：与后端 apply_plan 同一套规则，本地先算一遍。
 * 有 mode 时必须先 expandPlan —— 后端就是「先展开模式、再 apply」，这里少一步
 * 就会出现「预览是模板标准集、导出是另一套」。
 */
const preview = computed<BoardView[]>(() => {
  const known = blockSpecs.value.map((item) => item.key)
  const expanded = expandPlan(plan.value, known, modeWhitelist.value)
  return applyPlanView(allBoards.value, expanded)
})

/**
 * 每个榜的只读摘要：榜首三行 + 几个聚合数字。
 * 折叠状态下也要能看出「这个榜装的是什么」，否则 24 个榜得挨个展开才敢取舍。
 * 只依赖候选包与顺序，改标题/删行都不会重算。
 */
const summaries = computed(() => {
  const map = new Map<string, BoardSummary>()
  for (const key of order.value) map.set(key, boardSummary(boardOf(key)))
  return map
})
function summaryOf(key: string): BoardSummary {
  return summaries.value.get(key) ?? { rows: 0, top: [], stats: [] }
}

const meta = computed(() => candidates.value?.meta ?? {})
const groupLabel = computed(() => String(meta.value.group_name || '本群'))
const totalMessages = computed(() => Number(meta.value.total_messages ?? 0) || 0)
const rangeText = computed(() => dateRange(meta.value.time_range?.start, meta.value.time_range?.end) || '时间范围未知')
const keptBoardCount = computed(() => order.value.filter((key) => !isOff(key)).length)
/**
 * 真正改了内容的榜：关掉 / 改标题单位 / 删行 / 置顶 / 改值。
 * 不能拿 plan.blocks.length 充数 —— buildPlan 只要发现顺序与推荐顺序不同，
 * 就会给每个卡片都写一条 order，几十个榜全算进去，用户明明只关了 1 个却显示「几十个有改动」。
 */
const contentCount = computed(() => Object.values(specs.value).filter((spec) => !isBlankSpec(spec)).length)
/** 顺序有没被调过（含「上次选择」带过来的顺序）。顺序确实会写进 plan，但和「改内容」是两回事。 */
const orderMoved = computed(() =>
  order.value.length > 0 && order.value.some((key, index) => key !== defaultKeys.value[index])
)
/** 项级开关改了几项（只算与 defaultOn 不同的那些，与 plan.blocks 的条数同一口径）。 */
const blockChanged = computed(() => countBlockChanges(blockChanges.value))
const changeSummary = computed(() => {
  const parts: string[] = []
  if (contentCount.value) parts.push(contentCount.value + ' 个榜有改动')
  if (orderMoved.value) parts.push('顺序调过')
  if (blockChanged.value) parts.push('分析项 ' + blockChanged.value + ' 项已改')
  return parts.length ? parts.join(' · ') : '还没改过任何东西'
})
const candidateRows = computed(() => {
  let total = 0
  for (const key of order.value) {
    const board = boardOf(key)
    total += board.entries.length + board.items.length
  }
  return total
})

const saveLabel = computed(() => {
  if (exporting.value) return '正在导出…'
  if (saving.value) return '保存中…'
  if (saveError.value) return saveError.value
  return savedAt.value ? '已保存 ' + savedAt.value : ''
})

/* ---------------------------------------------------------------- 取数 */

/**
 * 候选包 → 取舍页的卡片键序。
 *
 * 与 buildBoards 用同一套过滤（只有 rank / person / 单文件最大画得出卡片形态），
 * 顺序照抄 blocks.order —— 若把 blocks 里的 207 项全列进来，其中大部分在
 * 榜单 tab 里画不成卡片，会是一排空的「展示方式还没适配」。
 *
 * 这不是「没有渲染器」：模板层 12 原语全齐（templates/_shared/primitives.js:714-727），
 * 只是在「榜单 tab」这一种卡片形态里画不出来。要按模板效果看，走预览（P1）。
 */
function keysOf(report: Report): string[] {
  return buildBoards(report).map((board) => board.key)
}

/** 存档的 plan 优先，其次才是「上次的选择」。 */
function seed(saved: Plan | null, keys: string[], remembered: Remembered | null = null) {
  const specsOut: Record<string, PlanBoard> = {}
  const ordered: string[] = []
  //: v2 的 plan 只有 blocks 一段：卡片级覆写（order/title/unit/drop/pin/cells）
  //: 与项级开关（只写 on）都在里面，这里按 key 是否属于本轮的卡片集合分流。
  const rows = saved && Array.isArray(saved.blocks) ? saved.blocks : []
  if (rows.length) {
    const withOrder = rows
      .filter((item) => item && typeof item.key === 'string' && typeof item.order === 'number')
      .sort((a, b) => Number(a.order) - Number(b.order))
    for (const item of withOrder) {
      if (keys.includes(item.key) && !ordered.includes(item.key)) ordered.push(item.key)
    }
    for (const item of rows) {
      if (!item || typeof item.key !== 'string' || !keys.includes(item.key)) continue
      const spec: PlanBoard = { key: item.key }
      if (item.on === false) spec.on = false
      if (item.title) spec.title = item.title
      if (item.unit) spec.unit = item.unit
      if (item.drop && item.drop.length) spec.drop = [...item.drop]
      if (item.pin && item.pin.length) spec.pin = [...item.pin]
      if (item.cells && Object.keys(item.cells).length) {
        const cells: Record<string, PlanCell> = {}
        for (const [key, value] of Object.entries(item.cells)) {
          if (value && (value.name !== undefined || value.label !== undefined || value.display !== undefined)) {
            cells[key] = { ...value }
          }
        }
        if (Object.keys(cells).length) spec.cells = cells
      }
      if (!isBlankSpec(spec)) specsOut[item.key] = spec
    }
  } else {
    const merged = mergeRemembered(keys, remembered)
    for (const key of merged.keys) ordered.push(key)
    for (const [key, spec] of Object.entries(merged.specs)) specsOut[key] = spec
  }
  for (const key of keys) if (!ordered.includes(key)) ordered.push(key)
  order.value = ordered
  specs.value = specsOut
}

/** 模板清单：读不出来就只禁用「导出单文件」，取舍页本身照常工作。 */
async function loadTemplates() {
  try {
    const result = await fetchTemplates()
    templates.value = result.templates
    templateId.value = result.fallback || result.templates[0]?.id || ''
    templateError.value = ''
  } catch (err) {
    templates.value = []
    templateId.value = ''
    templateError.value = '报告模板不可用：' + (err instanceof Error ? err.message : String(err))
  }
}

/**
 * 分析项目录。读不出来不算错 —— 老后端没有 /api/blocks 时，这一区整个不出现，
 * 榜级取舍照常工作（所以这里单独 catch，不并进 load() 的 try）。
 */
async function loadBlocks() {
  try {
    const payload = await fetchBlocks()
    blockSpecs.value = payload.items
    blockUnits.value = payload.units
    blockDomains.value = payload.domains.length ? payload.domains : deriveDomains(payload.items)
    blocksError.value = payload.items.length ? '' : '这一版后端没有分析项目录。'
  } catch (err) {
    blockSpecs.value = []
    blockUnits.value = []
    blockDomains.value = []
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
    const keys = keysOf(data)
    defaultKeys.value = keys

    //: 模板与模式：存档 plan 里记着的那一份优先；没有就沿用模板清单给的默认模板。
    await templatesTask
    const wantedTemplate = planTemplate(saved) || templateId.value
    const wantedMode = planMode(saved)
    planTemplateId.value = wantedTemplate
    planModeValue.value = wantedMode
    if (wantedTemplate) {
      templateId.value = wantedTemplate
      await loadTemplateDetail(wantedTemplate)
    }

    //: 分屏：存档 plan 里排过版就用它（空数组也算 —— 那是用户把屏全删了）；
    //: 没写过 = null，界面照模板 layout 显示，直到用户真的动一下。
    planPagesState.value = planPages(saved)

    //: 只读一次 localStorage：榜与项级开关都从同一份「上次的选择」里种。
    const remembered = saved ? null : loadRemembered()
    seed(saved, keys, remembered)
    //: 有模式时初值是模式基线（模板说了算），不是每项的 defaultOn。
    seedBlocks(
      blockSpecs.value,
      saved,
      remembered ? remembered.blocks : [],
      modeBase.value
    )
    //: 第一个域默认展开：左栏初看是 23 行折叠的域标题，不动手就像一列空目录。
    const firstDomain = blockDomains.value[0]
    if (firstDomain && !Object.keys(blockOpen.value).length) {
      blockOpen.value = { [firstDomain.key]: true }
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err)
  } finally {
    loading.value = false
  }
}

onMounted(load)
watch(() => props.id, load)

/**
 * 重新分析跑完：候选包整个换了（榜数、行数、头像都可能变）。
 * 顺序很要紧 —— 先把手上这份取舍存下去（防抖窗口里可能还没落盘），
 * 再重新拉候选包，让 seed() 按新的榜集合重新种一遍；旧 plan 里指到已消失的榜
 * 会在后端 normalize_plan 里被丢掉，不会把界面卡住。
 */
async function onReanalyzed() {
  await flushSave()
  await load()
}

/* ---------------------------------------------------------------- 存取舍 */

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
    //: 什么都没改就存 null：后端会把旧 plan 删掉，报告回到全量。
    await savePlan(reportId.value, changed.value ? plan.value : null)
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

/** 改一个榜的覆写字段；传空值等于删掉这条覆写。 */
function setSpec(key: string, patch: Partial<PlanBoard>) {
  if (!key) return
  const current: Record<string, unknown> = { ...(specs.value[key] ?? { key }) }
  current.key = key
  for (const [field, value] of Object.entries(patch)) {
    const empty = value === undefined || value === null || value === ''
    const noRows = Array.isArray(value) && value.length === 0
    const noCells = field === 'cells' && value && typeof value === 'object' && !Object.keys(value as object).length
    if (empty || noRows || noCells) delete current[field]
    else current[field] = value
  }
  const next = current as unknown as PlanBoard
  if (isBlankSpec(next)) delete specs.value[key]
  else specs.value[key] = next
  scheduleSave()
}

/** 丢掉一个榜的全部覆写。 */
function resetBoard(key: string) {
  if (!key) return
  delete specs.value[key]
  scheduleSave()
}

function resetAll() {
  specs.value = {}
  order.value = [...defaultKeys.value]
  //: 分析项也一起回到默认 —— 「清空取舍」是整页的一件事，不该留下半截开关。
  resetBlocks()
}

function selectAll() {
  for (const key of order.value) {
    if (!isOff(key)) continue
    setSpec(key, { on: undefined })
    if (key in blockOn.value && blockOn.value[key] === false) {
      blockOn.value = { ...blockOn.value, [key]: true }
    }
  }
}

function toggleBoard(key: string) {
  const on = isOff(key)
  setSpec(key, { on: on ? undefined : false })
  //: 与分析项区同步：那边勾着的项，这里关掉之后也应该是关的。
  if (key in blockOn.value && (blockOn.value[key] !== false) !== on) {
    blockOn.value = { ...blockOn.value, [key]: on }
  }
}

function moveBoard(key: string, delta: number) {
  const from = order.value.indexOf(key)
  if (from < 0) return
  const to = from + delta
  if (to < 0 || to >= order.value.length) return
  const next = [...order.value]
  next.splice(from, 1)
  next.splice(to, 0, key)
  order.value = next
  scheduleSave()
}

/* ---------------------------------------------------------------- 榜的展开与分页 */

/** 左栏里这个模块的「榜设置」面板展开着没有。 */
function isOpen(key: string): boolean {
  return opened.value[key] === true
}

function toggleExpand(key: string) {
  opened.value = { ...opened.value, [key]: !isOpen(key) }
}

/** 面板里默认先列 20 行：88 个榜 × 200 行一起画会卡。 */
function limitOf(key: string): number {
  return limits.value[key] ?? ROW_PAGE
}

function showMore(key: string) {
  limits.value = { ...limits.value, [key]: limitOf(key) + ROW_PAGE * 2 }
}

function countLabel(key: string): string {
  const board = boardOf(key)
  if (board.kind === 'entries' || board.entries.length) {
    const dropped = (specs.value[key]?.drop ?? []).length
    return board.entries.length + ' 行' + (dropped ? ' · 已删 ' + dropped : '')
  }
  return board.items.length + ' 条'
}

function titleOf(key: string): string {
  const spec = specs.value[key]
  if (spec && spec.title) return spec.title
  return boardOf(key).title
}

/** BoardEditor 的 patch → setSpec（它只报增量字段，空值由 setSpec 折成删键）。 */
function onBoardPatch(key: string, patch: Partial<PlanBoard>) {
  setSpec(key, patch)
}

/* ---------------------------------------------------------------- 合并左栏 */

/** 左栏「＋」要往哪一屏加：PageEditor 自己记着选中的屏。 */
const pageEditorRef = ref<{ addModule: (key: string) => boolean } | null>(null)
const addHint = ref('')

/** 这一项在不在榜卡集合里（88 张榜的 key 是 207 项的子集）。 */
const boardKeys = computed(() => new Set(order.value))

function isBoardKey(key: string): boolean {
  return boardKeys.value.has(key)
}

/** 这一项已经被放到几屏里（同一项允许出现在多屏）。 */
const placedCounts = computed(() => {
  const counts = new Map<string, number>()
  for (const page of shownPages.value) {
    for (const key of page.blocks ?? []) counts.set(key, (counts.get(key) ?? 0) + 1)
  }
  return counts
})

function placedCount(key: string): number {
  return placedCounts.value.get(key) ?? 0
}

/** 左栏「＋」：加到 PageEditor 当前选中的那一屏。 */
function addToPage(key: string) {
  const ok = pageEditorRef.value ? pageEditorRef.value.addModule(key) : false
  if (ok) addHint.value = ''
  else addHint.value = '先在右边点一屏（屏卡标题处），再点 ＋ 才会加进去。'
}

/** 左栏行可拖：把 key 写进 text/plain，PageEditor 的屏卡 drop 读的就是它。 */
function onModuleDragStart(event: DragEvent, key: string) {
  if (!event.dataTransfer) return
  event.dataTransfer.setData('text/plain', key)
  event.dataTransfer.effectAllowed = 'copy'
}

/** 这个榜现在排第几位（0 起）——决定 ↑↓ 按钮什么时候该灰。 */
function boardIndex(key: string): number {
  return order.value.indexOf(key)
}

/** 候选包里有、分析项目录里没有的榜：单列一组兜底，别让它们无处可改。 */
const orphanBoards = computed(() => {
  const known = new Set(blockSpecs.value.map(item => item.key))
  return order.value.filter(key => !known.has(key))
})

/* ---------------------------------------------------------------- 导出 */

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
  else if (wanted === 'images') await doExportImages(true)
  else await doExport(true)
}

async function backToReport() {
  await flushSave()
  await router.push('/report/' + encodeURIComponent(reportId.value))
}

/**
 * 导出「报告模板」单文件 HTML —— 取舍 + 模板 → 一份可离线打开的成品。
 *
 * 与 doExport 的关系：后端这条路由**同时**会重写 reports/<id>.json（同源同逻辑），
 * 所以它就是「导出成正式报告 + 多给一份单文件」。这里不跳转报告页 —— 用户要的
 * 是拿走那个文件，跳页反而把「已保存到 …」这句提示盖掉了。
 *
 * 参数脏着没重跑时同样先问一句：单文件里印的是**这一次分析**的结果。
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
    saveRemembered(plan.value, order.value)
    const size = result.htmlBytes >= 1024 * 1024
      ? (result.htmlBytes / 1024 / 1024).toFixed(1) + ' MB'
      : Math.round(result.htmlBytes / 1024) + ' KB'
    templateOk.value = `已导出 ${result.name}（${size}）到 ${result.htmlDir}`
    setTimeout(() => (templateOk.value = ''), 10000)
  } catch (err) {
    exportError.value = err instanceof Error ? err.message : String(err)
  } finally {
    busyTemplate.value = false
  }
}

/**
 * 按模板的出图方案出一批 PNG（POST /export/{id}/images）。
 *
 * 与 doExportTemplate 并列：那条出的是单文件 HTML（浏览器里看），这条出的是
 * 模板自己定义的版面（几张、什么比例、每张取哪些块），不是截图。两者都先把
 * 脏参数问一遍，因为它们印的都是**这一次分析**的结果。
 */
async function doExportImages(force = false) {
  if (busyTemplate.value || exporting.value || loading.value) return
  if (!force && dirtyParams.value.length) {
    dirtyIntent.value = 'images'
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
    const result = await exportImages(reportId.value, templateId.value)
    saveRemembered(plan.value, order.value)
    const total = result.images.reduce((sum, row) => sum + row.bytes, 0)
    const size = total >= 1024 * 1024
      ? (total / 1024 / 1024).toFixed(1) + ' MB'
      : Math.round(total / 1024) + ' KB'
    templateOk.value = `已导出 ${result.count} 张图（${result.width}×${result.height}，共 ${size}）到 ${result.dir}`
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
    saveRemembered(plan.value, order.value)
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
</script>

<template>
  <div class="wrap select-page">
    <!-- 头部：这一页在干什么 + 一眼能看到候选包有多大 -->
    <section class="head rise">
      <p class="eyebrow">SELECT · 取舍</p>
      <h1 class="head-title">先把要放进报告的东西挑一遍</h1>
      <p class="head-sub">
        候选包已经算好了：每个榜最多 200 行。关掉不想要的榜、删掉不想要的人、把名字改成你习惯的叫法，
        然后导出成正式报告。<b>什么都不改直接导出，就是原来那份报告。</b>
      </p>
      <!-- 计数与取舍动作都在下面的顶栏里（PLAN-SELECT §P2 要点 4），
           这里只交代「这份候选包是什么」，不再重复按钮。 -->
      <div v-if="!loading && candidates" class="head-meta">
        <span class="pill pill-accent">{{ groupLabel }}</span>
        <span class="pill">{{ rangeText }}</span>
        <span class="pill">{{ num(totalMessages) }} 条消息</span>
        <span class="pill">{{ num(candidateRows) }} 行候选</span>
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
      <!-- 顶栏（PLAN-SELECT §P2）：模板 + 模式 + 计数 + 取舍动作收拢成一条 sticky，
           不再单独占一张卡。原来的「模板与模式」卡就是这一条的上半部分。 -->
      <section class="sel-topbar rise">
        <div class="topbar-row">
          <label class="mode-field">
            <span class="tiny">报告模板</span>
            <select
              class="select select-sm"
              :value="planTemplateId"
              aria-label="报告模板"
              :disabled="!templateReady || busyTemplate"
              @change="onPlanTemplateChange"
            >
              <option v-if="!templateReady" value="">（没有可用模板）</option>
              <option v-for="t in templates" :key="t.id" :value="t.id">{{ t.name }}</option>
            </select>
          </label>

          <div class="mode-field mode-pick">
            <span class="tiny">模式</span>
            <div class="mode-tabs">
              <button
                class="mode-tab"
                :class="{ on: planModeValue !== 'custom' }"
                type="button"
                title="只装模板专门设计过的项"
                @click="onModeChange('standard')"
              >
                标准
                <small>{{ standardCount }} 项</small>
              </button>
              <button
                class="mode-tab"
                :class="{ on: planModeValue === 'custom' }"
                type="button"
                title="模板没设计的项也按默认设计装进来"
                @click="onModeChange('custom')"
              >
                自定义
                <small>{{ customCount }} 项</small>
              </button>
            </div>
          </div>

          <div class="topbar-meta">
            <span class="pill">{{ keptBoardCount }} / {{ order.length }} 个榜</span>
            <span class="pill">{{ blockOnCount }} 项</span>
            <span v-if="contentCount" class="pill pill-accent2">{{ contentCount }} 个榜有改动</span>
            <span v-if="orderMoved" class="pill">顺序调过</span>
            <span class="tiny muted">{{ saveLabel }}</span>
          </div>

          <div class="topbar-actions">
            <button class="btn btn-sm btn-ghost" type="button" @click="showPreview = !showPreview">
              {{ showPreview ? '收起预览' : '预览效果' }}
            </button>
            <button class="btn btn-sm btn-ghost" type="button" @click="selectAll">全选</button>
            <button class="btn btn-sm btn-ghost" type="button" @click="resetAll">清空取舍</button>
          </div>
        </div>

        <p v-if="templateDetailError" class="tiny warn">{{ templateDetailError }}</p>
        <p v-else-if="loadingDetail" class="tiny muted">正在读模板白名单…</p>
        <p v-else-if="modeWhitelist && modeWhitelist.unsupported.length" class="tiny muted">
          这个模板画不出 {{ modeWhitelist.unsupported.length }} 项（已自动排除）：
          <code v-for="key in modeWhitelist.unsupported" :key="key">{{ key }}</code>
        </p>
      </section>

      <!-- 两栏：左边是「分析项 + 榜」合成的一列（PLAN-SELECT 要点 1/2/5），
           右边是真渲染的成品排版（要点 3）。左栏不再是 200–260px 的窄条。 -->
      <div class="sel-main">
        <aside class="sel-left">
          <header class="left-head">
            <div class="section-title">
              <span class="dot"></span>
              <h2>分析项与榜</h2>
              <span class="pill">{{ blockOnCount }} / {{ blockSpecs.length }} 项已选</span>
              <span v-if="blockChanged" class="pill pill-accent2">{{ blockChanged }} 项已改</span>
            </div>
            <p class="tiny muted left-note">
              一行就是一项：勾选决定它进不进报告，<b>＋</b> 把它放到右边当前选中的那一屏，名字后面带「榜」的还能展开改标题、删行、置顶。
              <span v-if="blockUnsupportedCount">当前模板画不出其中 {{ blockUnsupportedCount }} 项（已标灰），换模板或把它们去掉。</span>
            </p>
            <div class="blk-tools">
              <input
                class="input blk-search"
                type="search"
                :value="blockQuery"
                placeholder="搜名字 / 说明 / 键"
                aria-label="搜索分析项"
                @input="onBlockQuery"
              />
              <button class="mini" type="button" title="全部打开" @click="setAllBlocks(true)">全开</button>
              <button class="mini" type="button" title="全部关掉" @click="setAllBlocks(false)">全关</button>
              <button class="mini" type="button" title="回到每一项的默认开关" @click="resetBlocks">恢复默认</button>
            </div>
            <p v-if="addHint" class="tiny warn left-hint">{{ addHint }}</p>
          </header>

          <div class="sel-left-body">
            <p v-if="!blockDomainRows.length && showBlocks" class="tiny muted blk-note">
              没有命中「{{ blockQuery }}」的分析项。
            </p>

            <div v-if="showBlocks" class="blk-domains">
              <div v-for="row in blockDomainRows" :key="row.domain.key" class="blk-domain">
                <header class="blk-dhead">
                  <button
                    class="mini blk-dtoggle"
                    type="button"
                    :title="isBlockOpen(row.domain.key) ? '收起这一组' : '展开这一组'"
                    :aria-expanded="isBlockOpen(row.domain.key)"
                    @click="toggleBlockDomain(row.domain.key)"
                  >
                    {{ isBlockOpen(row.domain.key) ? '▾' : '▸' }}
                  </button>
                  <span class="blk-dname">{{ row.domain.name }}</span>
                  <span class="tiny muted blk-dcount">{{ row.onCount }} / {{ row.total }}</span>
                  <span class="blk-dactions">
                    <button class="mini" type="button" title="这一组全开" @click="setDomainBlocks(row.domain.key, true)">
                      全开
                    </button>
                    <button class="mini" type="button" title="这一组全关" @click="setDomainBlocks(row.domain.key, false)">
                      全关
                    </button>
                  </span>
                </header>

                <div v-if="isBlockOpen(row.domain.key)" class="blk-items">
                  <div v-for="item in row.items" :key="item.key" class="blk-row">
                    <div
                      class="blk-item"
                      :class="{ 'blk-unsupported': !blockSupported(item) }"
                      draggable="true"
                      @dragstart="onModuleDragStart($event, item.key)"
                    >
                      <label
                        class="blk-switch"
                        :title="
                          !blockSupported(item)
                            ? '当前模板不支持这一类，换模板或移除'
                            : blockOn[item.key] === false
                              ? '这一项不进报告'
                              : '这一项进报告'
                        "
                      >
                        <input type="checkbox" :checked="blockOn[item.key] !== false" @change="toggleBlock(item.key)" />
                      </label>
                      <span class="blk-name">
                        {{ item.name }}
                        <span v-if="!item.defaultOn" class="pill blk-trial" title="试验档：默认不参与计算">试验</span>
                      </span>
                      <span
                        v-if="item.prim"
                        class="pill blk-prim"
                        :title="item.designUnit ? '原语 ' + item.prim + ' · 设计单元：' + unitLabel(item.designUnit) : '原语 ' + item.prim"
                      >
                        {{ item.prim }}
                      </span>
                      <span
                        v-if="!blockSupported(item)"
                        class="pill blk-nope"
                        :title="'当前模板不支持「' + unitLabel(item.designUnit) + '」，换模板或把这一项去掉'"
                      >
                        模板不支持
                      </span>
                      <span class="blk-desc" :title="item.desc || item.name">{{ item.desc }}</span>
                      <span class="blk-slot">
                        <span v-if="placedCount(item.key)" class="pill blk-placed" title="已经放进几屏">
                          ×{{ placedCount(item.key) }}
                        </span>
                        <button
                          class="mini blk-add"
                          type="button"
                          :title="'加到右边选中的那一屏（先点一屏的标题）'"
                          @click="addToPage(item.key)"
                        >
                          ＋
                        </button>
                        <button
                          v-if="isBoardKey(item.key)"
                          class="mini blk-btoggle"
                          type="button"
                          :aria-expanded="isOpen(item.key)"
                          :title="isOpen(item.key) ? '收起这个榜的设置' : '展开这个榜的设置：标题、单位、删行、置顶、排序'"
                          @click="toggleExpand(item.key)"
                        >
                          榜 {{ isOpen(item.key) ? '▾' : '▸' }}
                        </button>
                      </span>
                    </div>

                    <!-- 榜级 + 行级 + 值级：原来是 88 张榜卡里的「调整」面板，
                         现在折进对应模块项下面（PLAN-SELECT 要点 5，能力一项不删）。 -->
                    <div v-if="isBoardKey(item.key) && isOpen(item.key)" class="blk-board">
                      <div class="board-head">
                        <span class="pill">{{ countLabel(item.key) }}</span>
                        <span v-if="hasSpec(item.key)" class="pill pill-accent2">{{ isOff(item.key) ? '已关' : '已改' }}</span>
                        <span class="tiny muted board-hint">{{ boardHint(item.key) }}</span>
                        <span class="board-move">
                          <button
                            class="mini"
                            type="button"
                            :disabled="boardIndex(item.key) <= 0"
                            title="上移这一位"
                            @click="moveBoard(item.key, -1)"
                          >
                            ↑
                          </button>
                          <button
                            class="mini"
                            type="button"
                            :disabled="boardIndex(item.key) >= order.length - 1"
                            title="下移这一位"
                            @click="moveBoard(item.key, 1)"
                          >
                            ↓
                          </button>
                        </span>
                      </div>
                      <BoardEditor
                        :board="boardOf(item.key)"
                        :spec="specs[item.key]"
                        :limit="limitOf(item.key)"
                        :summary="summaryOf(item.key)"
                        :unsupported="!blockSupported(item)"
                        @patch="onBoardPatch(item.key, $event)"
                        @reset="resetBoard(item.key)"
                        @more="showMore(item.key)"
                      />
                    </div>
                  </div>
                </div>
              </div>
            </div>

            <!-- 候选包里的榜没进分析项目录（老报告没有 blocks 段时整列都走这里）：
                 这一组兜底，保证榜的能力一项不少。 -->
            <div v-if="orphanBoards.length" class="blk-domain orphan-domain">
              <header class="blk-dhead">
                <span class="blk-dtoggle" aria-hidden="true">·</span>
                <span class="blk-dname">{{ showBlocks ? '没进分析项目录的榜' : '榜' }}</span>
                <span class="tiny muted blk-dcount">{{ orphanBoards.length }} 个</span>
                <span></span>
              </header>
              <div class="blk-items orphan-items">
                <div v-for="key in orphanBoards" :key="key" class="blk-row">
                  <div class="blk-item orphan-item">
                    <label class="blk-switch" :title="isOff(key) ? '收进报告' : '从报告里去掉'">
                      <input type="checkbox" :checked="!isOff(key)" @change="toggleBoard(key)" />
                    </label>
                    <span class="blk-name">{{ titleOf(key) }}</span>
                    <span class="pill">{{ countLabel(key) }}</span>
                    <span class="blk-desc" :title="boardHint(key)">{{ boardHint(key) }}</span>
                    <span class="blk-slot">
                      <span class="board-move">
                        <button class="mini" type="button" :disabled="boardIndex(key) <= 0" @click="moveBoard(key, -1)">↑</button>
                        <button
                          class="mini"
                          type="button"
                          :disabled="boardIndex(key) >= order.length - 1"
                          @click="moveBoard(key, 1)"
                        >
                          ↓
                        </button>
                      </span>
                      <button class="mini blk-btoggle" type="button" :aria-expanded="isOpen(key)" @click="toggleExpand(key)">
                        榜 {{ isOpen(key) ? '▾' : '▸' }}
                      </button>
                    </span>
                  </div>
                  <div v-if="isOpen(key)" class="blk-board">
                    <BoardEditor
                      :board="boardOf(key)"
                      :spec="specs[key]"
                      :limit="limitOf(key)"
                      :summary="summaryOf(key)"
                      @patch="onBoardPatch(key, $event)"
                      @reset="resetBoard(key)"
                      @more="showMore(key)"
                    />
                  </div>
                </div>
              </div>
            </div>

            <!-- 目录读不出来：藏起整区，只留一句灰字，别把取舍页堵死。 -->
            <p v-if="blocksError && reportBlocksReady" class="tiny muted blk-offline">{{ blocksError }}</p>
          </div>
        </aside>

        <section class="sel-right">
          <!-- 模块化编辑器（PLAN-207 §5.3）：右栏是真渲染的成品排版 + 屏列表。
               排版只决定「哪几屏、每屏放哪些块」，内容永远来自候选包 + 分析项开关。 -->
          <PageEditor
            v-if="showBlocks"
            ref="pageEditorRef"
            :pages="shownPages"
            :modules="blockSpecs"
            :off="blockOn"
            :touched="pagesTouched"
            :report-id="reportId"
            :template="templateId"
            :plan="plan"
            @change="onPagesChange"
            @reset="onPagesReset"
          />

          <!-- 预览：与导出的 JSON 走同一套规则（applyPlanView 是后端 apply_plan 的镜像） -->
          <section v-if="showPreview" class="card card-lg preview rise">
            <div class="section-title">
              <span class="dot"></span>
              <h2>导出后的样子</h2>
              <span class="pill">{{ preview.length }} 个榜</span>
            </div>
            <p class="tiny muted">
              关榜 / 排序 / 删行 / 置顶 / 改格都已经套上了；每个榜只画前 8 行。
              <span v-if="blockChanged">分析项那 {{ blockChanged }} 项改动不在这份榜预览里 —— 它们在导出的报告里生效。</span>
            </p>
            <div class="preview-grid">
              <BoardCard v-for="board in preview" :key="board.key" :board="board" />
            </div>
          </section>
        </section>
      </div>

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
      <div class="select-bar">
        <div class="bar-info">
          <strong>{{ keptBoardCount }} / {{ order.length }} 个榜</strong>
          <span class="tiny muted">{{ changeSummary }}</span>
        </div>
        <div class="bar-actions">
          <button class="btn btn-sm btn-ghost" type="button" :disabled="exporting" @click="backToReport">
            先看现在的报告
          </button>

          <!-- 导出单文件：模板在上面的「模板与模式」里选好了，这里只报一句用哪个 -->
          <span class="bar-template tiny muted" :title="templateError || '按取舍导出选中的报告模板（单文件，可离线打开）'">
            {{ templateName || '（没有可用模板）' }}
          </span>
          <button
            class="btn btn-sm"
            type="button"
            :disabled="busyTemplate || exporting || loading || !templateReady"
            :title="templateReady ? '导出成单文件 HTML，可拷走后直接打开' : templateError || '没有可用的报告模板'"
            @click="doExportTemplate()"
          >
            {{ busyTemplate ? '正在生成…' : '导出单文件' }}
          </button>
          <button
            class="btn btn-sm"
            type="button"
            :disabled="busyTemplate || exporting || loading || !imagesReady"
            :title="
              !templateReady
                ? templateError || '没有可用的报告模板'
                : !imagesReady
                  ? '这个模板没有声明出图方案（imagePlan）'
                  : '按这个模板的版式出一批 PNG（' +
                    (imagePlan?.count ?? 0) +
                    ' 张，' +
                    (imagePlan?.ratio ?? '') +
                    '）'
            "
            @click="doExportImages()"
          >
            {{ busyTemplate ? '正在生成…' : '导出图片' }}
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
  gap: 16px;
  padding-bottom: 96px;
}

.head-title {
  font-size: clamp(26px, 3.4vw, 38px);
  font-weight: 800;
  letter-spacing: -0.02em;
  margin: 6px 0 10px;
}

.head-sub {
  max-width: 62ch;
  color: var(--muted);
  line-height: 1.75;
  font-size: 15px;
}

.head-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 14px;
}

.sel-dirty {
  border-color: color-mix(in srgb, #f0b429 50%, var(--border));
  background: color-mix(in srgb, #f0b429 12%, var(--panel));
}

.sel-dirty > span {
  flex: 1 1 320px;
}

.sel-dirty .mini {
  margin-left: auto;
  padding: 5px 9px;
}

.sel-alert {
  padding: 12px 16px;
  border-radius: var(--radius-sm);
  border: 1px solid color-mix(in srgb, #ff6b6b 45%, var(--border));
  background: color-mix(in srgb, #ff6b6b 12%, var(--panel));
  font-size: 14px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

/* 「已导出 …」是成功提示，别跟着报错那条红色走 */
.sel-alert.sel-ok {
  border-color: color-mix(in srgb, #3ddc97 45%, var(--border));
  background: color-mix(in srgb, #3ddc97 12%, var(--panel));
}

.preview-grid {
  display: grid;
  gap: 14px;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  margin-top: 14px;
}

.mini {
  border: 1px solid var(--border);
  background: var(--panel-2);
  color: var(--fg);
  border-radius: 8px;
  font-size: 12px;
  line-height: 1;
  padding: 5px 7px;
  cursor: pointer;
}

.mini:hover:not(:disabled) {
  border-color: color-mix(in srgb, var(--accent) 45%, var(--border));
}

.mini:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}

/* ------------------------------------------------------- 顶栏（§P2 要点 4） */
/* 模板 + 模式 + 计数 + 取舍动作收拢成一条，跟着页面走。
   原来是单独一张「模板与模式」卡 + 头部一排按钮，同一件事分散在三处。 */
.sel-topbar {
  position: sticky;
  top: 8px;
  z-index: 12;
  display: grid;
  gap: 8px;
  padding: 12px 16px;
  border-radius: var(--radius);
  border: 1px solid var(--border);
  background: color-mix(in srgb, var(--panel) 92%, transparent);
  backdrop-filter: blur(10px);
  box-shadow: 0 14px 32px -26px rgba(0, 0, 0, 0.7);
}

.topbar-row {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 12px 14px;
}

.mode-field {
  display: grid;
  gap: 6px;
}

.mode-pick {
  gap: 6px;
}

.mode-tabs {
  display: inline-flex;
  padding: 3px;
  gap: 3px;
  border: 1px solid var(--line, #d8dde6);
  border-radius: 10px;
  background: var(--surface-2, #f6f8fb);
}

.mode-tab {
  display: inline-flex;
  align-items: baseline;
  gap: 6px;
  padding: 5px 12px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: inherit;
  font: inherit;
  cursor: pointer;
}

.mode-tab small {
  font-size: 11px;
  opacity: 0.65;
}

.mode-tab.on {
  background: var(--surface-1, #fff);
  box-shadow: 0 1px 2px rgb(15 23 42 / 12%);
  font-weight: 600;
}

.mode-tab:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

.topbar-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.topbar-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

.sel-topbar p {
  margin: 0;
}

.sel-topbar code {
  margin-left: 4px;
  padding: 1px 5px;
  border-radius: 5px;
  background: var(--surface-2, #f1f4f9);
  font-size: 11px;
}

/* ------------------------------------------------------------- 两栏（§P2） */
/* 左边一栏同时装「分析项」和「榜」，宽度跟着视口走（≥36%），不再是 200–260px 的窄条；
   右边是真渲染的成品排版。窄屏退回单列，功能一项不丢。 */
.sel-main {
  display: grid;
  grid-template-columns: minmax(360px, 42%) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.sel-left {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 14px 16px;
  border-radius: var(--radius);
  border: 1px solid var(--border);
  background: var(--panel);
  min-width: 0;
}

.sel-right {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.left-head {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.left-note {
  margin: 0;
}

.left-hint {
  margin: 0;
}

.sel-left-body {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: calc(100vh - 300px);
  min-height: 320px;
  overflow: auto;
  padding-right: 4px;
}

.blk-note {
  margin: 0;
}

.blk-tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.blk-search {
  flex: 1 1 200px;
  min-width: 0;
  max-width: 320px;
  padding: 7px 10px;
  font-size: 13px;
}

.blk-offline {
  margin: 0;
}

/* --------------------------------------------------------------- 左栏：行 */
.blk-domains {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.blk-domain {
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--panel-2);
  overflow: hidden;
}

.blk-dhead {
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr) auto auto;
  align-items: center;
  gap: 8px;
  padding: 7px 10px;
}

.blk-dtoggle {
  padding: 4px 6px;
}

.blk-dname {
  font-size: 14px;
  font-weight: 700;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.blk-dcount {
  white-space: nowrap;
}

.blk-dactions {
  display: inline-flex;
  gap: 4px;
}

.blk-items {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 6px 10px 10px;
  border-top: 1px solid var(--border);
}

/* 一行一对：上面是项本身（开关 / 名字 / 原语 / 兼容性 / 说明 / 放哪屏），
   展开时下面接着这个榜的设置面板（BoardEditor）。 */
.blk-row {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}

/* 项行：第一行是开关 / 名称 / 原语 / 「模板不支持」/ 动作，第二行留给说明。
   名字单独占满一行的剩余宽度 —— 原来是「名字 1fr、说明 1.2fr」并排，
   在 42% 宽度的左栏里名字会被压到 0px，只能看见两三个字。 */
.blk-item {
  display: grid;
  grid-template-columns: 20px minmax(0, 1fr) auto auto auto;
  grid-template-areas:
    "sw name prim nope slot"
    "sw desc desc desc desc";
  align-items: center;
  gap: 2px 8px;
  padding: 3px 0;
  min-width: 0;
  cursor: grab;
}

.blk-item .blk-switch {
  grid-area: sw;
}

.blk-item .blk-name {
  grid-area: name;
}

.blk-item .blk-prim {
  grid-area: prim;
}

.blk-item .blk-nope {
  grid-area: nope;
}

.blk-item .blk-slot {
  grid-area: slot;
}

.blk-item .blk-desc {
  grid-area: desc;
}

.blk-item:active {
  cursor: grabbing;
}

/* 当前模板画不出来的项：整行压低、开关置灰但**不 disabled** ——
   用户可以继续勾着它、换个模板就又能画（禁用会让人以为自己的选择丢了）。 */
.blk-item.blk-unsupported .blk-name,
.blk-item.blk-unsupported .blk-desc {
  opacity: 0.55;
}

.blk-switch input {
  width: 15px;
  height: 15px;
  accent-color: var(--accent);
  cursor: pointer;
}

.blk-name {
  font-size: 13.5px;
  font-weight: 600;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.blk-trial {
  margin-left: 4px;
  padding: 1px 6px;
  font-size: 11px;
  border-color: color-mix(in srgb, #f0b429 55%, var(--border));
  color: color-mix(in srgb, #f0b429 75%, var(--fg));
}

.blk-prim {
  padding: 1px 6px;
  font-size: 11px;
  color: var(--muted);
}

.blk-nope {
  padding: 1px 6px;
  font-size: 11px;
  border-color: color-mix(in srgb, var(--danger, #d9534f) 45%, var(--border));
  color: color-mix(in srgb, var(--danger, #d9534f) 70%, var(--fg));
  white-space: nowrap;
}

.blk-desc {
  min-width: 0;
  font-size: 12.5px;
  color: var(--muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.blk-slot {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  white-space: nowrap;
}

.blk-placed {
  padding: 1px 6px;
  font-size: 11px;
  color: var(--muted);
}

.blk-add {
  padding: 4px 7px;
  font-weight: 700;
}

.blk-btoggle {
  padding: 4px 7px;
  white-space: nowrap;
}

/* 榜的设置面板：就是原来 88 张榜卡里的「调整」抽屉，现在折在对应项下面 */
.blk-board {
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--surface-2, var(--panel));
  padding: 10px 12px;
}

.board-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.board-hint {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.board-move {
  display: inline-flex;
  gap: 2px;
  margin-left: auto;
}

/* 兜底组：候选包里有、分析项目录里没有的榜 */
.orphan-domain .blk-dtoggle {
  visibility: hidden;
}

.orphan-item {
  grid-template-areas:
    "sw name count slot"
    "sw desc desc desc";
  cursor: default;
}

.orphan-item > .pill {
  grid-area: count;
}

/* ------------------------------------------------------------- 底部操作条 */
.select-bar {
  position: sticky;
  bottom: 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  padding: 12px 18px;
  border-radius: var(--radius);
  border: 1px solid var(--border);
  background: color-mix(in srgb, var(--panel) 88%, transparent);
  backdrop-filter: blur(10px);
  box-shadow: 0 18px 40px -24px rgba(0, 0, 0, 0.7);
}

.bar-info {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.bar-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

/*: 底部条上的模板下拉比别处窄一点 —— 操作条一行里已经挤了四个控件 */
.bar-template .select-sm {
  padding: 5px 26px 5px 10px;
  font-size: 13px;
  font-weight: 600;
  max-width: 15ch;
}

/* --------------------------------------------------------------- 窄屏收敛 */
@media (max-width: 1180px) {
  .sel-main {
    grid-template-columns: minmax(0, 1fr);
  }

  /* 单列时底部操作条会折成两三行，96px 的下边距不够，正文最后一行会被压在条底下。 */
  .select-page {
    padding-bottom: 168px;
  }

  .sel-left-body {
    max-height: none;
  }

  .topbar-actions {
    margin-left: 0;
  }
}

@media (max-width: 760px) {
  .blk-dhead {
    grid-template-columns: 24px minmax(0, 1fr) auto;
    grid-template-areas:
      "toggle name count"
      "toggle actions actions";
  }

  .blk-dtoggle {
    grid-area: toggle;
  }

  .blk-dname {
    grid-area: name;
  }

  .blk-dcount {
    grid-area: count;
  }

  .blk-dactions {
    grid-area: actions;
  }

  .blk-item,
  .orphan-item {
    grid-template-columns: 20px minmax(0, 1fr) auto;
    grid-template-areas:
      "sw name slot"
      "sw desc desc"
      "sw prim nope";
    row-gap: 3px;
  }

  .orphan-item {
    grid-template-areas:
      "sw name slot"
      "sw desc desc";
  }

  .blk-desc {
    white-space: normal;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
  }

  .blk-search {
    max-width: none;
  }

  .sel-topbar {
    position: static;
  }
}

@media (max-width: 640px) {
  .topbar-row {
    flex-direction: column;
    align-items: stretch;
  }

  .topbar-actions {
    margin-left: 0;
  }
}

</style>
