<script setup lang="ts">
import WorkspaceIcon from '../components/WorkspaceIcon.vue'
import PublishPanel from '../components/edit/PublishPanel.vue'

// 编辑器直接维护当前 Plan，素材能力由模板清单声明。
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import GearPanel from '../components/edit/GearPanel.vue'
import type { GearPatch, GearSource } from '../components/edit/GearPanel.vue'
import LibraryPane from '../components/edit/LibraryPane.vue'
import PageEditor from '../components/edit/PageEditor.vue'
import ReanalyzeBox from '../components/edit/ReanalyzeBox.vue'
import TemplatePreview from '../components/edit/TemplatePreview.vue'
import { clearPreviewCache } from '../components/edit/TemplatePreview.vue'
import MediaPanel from '../components/edit/MediaPanel.vue'
import DataReview from '../components/edit/DataReview.vue'
import AiCopyPanel from '../components/edit/AiCopyPanel.vue'
import { applyCopyResults, type CopyContext, type CopyResult } from '../api/ai'
import { DocumentHistory } from '../lib/history'
import { fetchAnalysisPlan, saveAnalysisPlan } from '../api/plans'
import { fetchLayout, fetchTemplateDetail } from '../api/templates'
import { fetchEditorData, fetchBlocks } from '../api/analysis'
import type { EditorData } from '../api/analysis'
import { emptyPlan, normalizePlan, screenFromScene, setOverride, toCustom } from '../lib/plan'
import { sourceKey, sourceRef, } from '../lib/output-ref'
import type { DragPayload } from '../components/edit/PageEditor.vue'
import type {
  BlockCatalog, LayoutInstance, LayoutResult, LayoutScene, MotionSpec, Plan, PlanGroup, PlanNode, PlanScreen, PlanSlot,
  PrimCapability, ThemeCatalog, ThemeModule
} from '../types'

const props = defineProps<{ id: string }>()
const router = useRouter()
const route = useRoute()
const copyWorkspace = ref<InstanceType<typeof AiCopyPanel>>()
const mediaWorkspace = ref<InstanceType<typeof MediaPanel>>()
const workspaceBusy = computed(() => copyWorkspace.value?.running || mediaWorkspace.value?.running || false)
const workspace = computed(() => route.query.work === 'copy' || route.query.work === 'media' ? route.query.work : 'layout')
async function showWorkspace(work: 'layout' | 'copy' | 'media') {
  await nextTick()
  if (workspaceBusy.value) return
  return router.push({ name: 'editor', params: { id: props.id }, query: work === 'layout' ? {} : { work } })
}

const reportId = computed(() => String(props.id || ''))
const mediaRevision = ref(0)
const publishOpen = ref(false)
const preparationKey = computed(() => `groupreport.preparation-seen.${props.id}`)
const preparationVisible = ref(true)
watch(preparationKey, (key) => {
  try { preparationVisible.value = sessionStorage.getItem(key) !== 'yes' }
  catch { preparationVisible.value = true }
}, { immediate: true })
function dismissPreparation() {
  preparationVisible.value = false
  try { sessionStorage.setItem(preparationKey.value, 'yes') } catch { /* The button still works within this view. */ }
}
function closePublish(work?: 'copy' | 'media') {
  publishOpen.value = false
  if (work) void showWorkspace(work)
}
function mediaUpdated() { clearPreviewCache(); mediaRevision.value++ }

const loading = ref(true)
const error = ref('')
const candidates = ref<EditorData | null>(null)


/* ---------------------------------------------------------------- 主题与素材库 */

/** 主题清单（GET /api/templates）。只有一个时也要照常列 —— 用户看得见「用的是哪个」。 */
const templateId = ref('')
/** 主题素材库（GET /api/templates/{id} 的 catalog）：模块库的唯一来源。 */
const rawCatalog = ref<ThemeCatalog | null>(null)
const scope = ref<'group' | 'person'>('group')
const previewMember = ref('')
const catalog = computed(() => rawCatalog.value ? { ...rawCatalog.value,
  modules: rawCatalog.value.modules.filter(m => (m.scope || 'group') === scope.value),
  groups: rawCatalog.value.groups.filter(g => (g.scope || 'group') === scope.value),
  defaultPlan: scope.value === 'person' ? (rawCatalog.value.personalPlan || []) : rawCatalog.value.defaultPlan
} : null)
const catalogError = ref('')
/** 分析项目录（GET /api/blocks）。左栏「分析项库」与齿轮面板都用它。 */
const blocks = ref<BlockCatalog | null>(null)
const blocksError = ref('')

/* ---------------------------------------------------------------- 版式 */

/** 界面上正在编辑的整份版式。预览渲染的就是这一份，不是盘上那份。 */
const reportPlan = ref<Plan>(emptyPlan())
const plan = computed<Plan>({
  get: () => scope.value === 'person' ? (reportPlan.value.personal || emptyPlan(templateId.value)) : reportPlan.value,
  set: value => { if (scope.value === 'person') reportPlan.value = { ...reportPlan.value, personal: value };
    else reportPlan.value = { ...value, ...(reportPlan.value.personal ? { personal: reportPlan.value.personal } : {}) }; }
})
const previewContext = computed(() => ({ scope: scope.value, ...(previewMember.value ? { member: previewMember.value } : {}) }))
watch(scope, () => { closeGear(); scheduleLayout(); })
watch(previewMember, () => { if(scope.value==='person') scheduleLayout() })
/** 后端解出来的屏树（POST /api/layout）。null = 还没解出来 / 解不出来。 */
const layout = ref<LayoutResult | null>(null)
const currentLayout = computed(() => {
  const resolved = layout.value
  return resolved?.scope === scope.value && resolved.member === (previewMember.value || null) ? resolved : null
})
const layoutError = ref('')
const layoutBusy = ref(false)

/** 合并连续输入与拖放，取消过期请求。预览复用此 Scene，避免再解析一次。 */
const LAYOUT_DEBOUNCE_MS = 90
let layoutTimer = 0
let layoutAbort: AbortController | null = null

async function loadLayout() {
  const id = reportId.value
  if (!id) return
  layoutAbort?.abort()
  const controller = new AbortController()
  layoutAbort = controller
  layoutBusy.value = true
  layoutError.value = ''
  try {
    //: 把界面这一份 plan 送过去 —— 预览与版式条必须是同一份，否则拖完屏对不上。
    const outgoing = reportPlan.value
    const next = await fetchLayout(id, outgoing, templateId.value, controller.signal, previewContext.value)
    if (controller.signal.aborted) return
    layout.value = next
  } catch (err) {
    if (controller.signal.aborted) return
    if (err instanceof DOMException && err.name === 'AbortError') return
    layout.value = null
    layoutError.value = '版式没解出来：' + (err instanceof Error ? err.message : String(err))
  } finally {
    if (layoutAbort === controller) {
      layoutAbort = null
      layoutBusy.value = false
    }
  }
}

/** 推迟一次解版式（拖动、打字时用）。 */
function scheduleLayout() {
  if (layoutTimer) window.clearTimeout(layoutTimer)
  layoutTimer = window.setTimeout(() => {
    layoutTimer = 0
    void loadLayout()
  }, LAYOUT_DEBOUNCE_MS)
}

/** 立刻解一次（换主题、初次加载用）。 */
async function loadLayoutNow() {
  if (layoutTimer) {
    window.clearTimeout(layoutTimer)
    layoutTimer = 0
  }
  await loadLayout()
}

/** 用户动过版式没有。没动过就不存盘 —— 空 plan 等价于「照主题原本的样子」。 */
const touched = computed(() => [reportPlan.value, reportPlan.value.personal].some(p => p && (p.mode === 'custom' || Object.keys(p.overrides || {}).length > 0)))

/** 屏数 / 模块数：底部条与顶栏的一句话统计。 */
const sceneCount = computed(() => currentLayout.value?.scenes.length ?? 0)
const moduleCount = computed(
  () => (currentLayout.value?.scenes ?? []).reduce((sum, scene) => sum + scene.modules.length, 0)
)
/** 解版式时后端记下的问题（模块引用不到、override 合不上…）。只在有内容时露一行。 */
const issues = computed(() => currentLayout.value?.issues ?? [])
const issueCount = computed(() => issues.value.length)
/** 能力表：几何原语 → 开放了哪些操作。齿轮面板按它渲染「数据」页。 */
const capabilities = computed(() => scope.value === 'person' ? {} : (currentLayout.value?.capabilities ?? {}))

/* ---------------------------------------------------------------- 改一个实例 */

/**
 * 实例在 overrides 里的地址（与 layout.py 的 _apply_overrides 逐字一致）：
 *   单模块屏 → screenId（后端也接受 screenId.0）
 *   多槽屏   → screenId.slot
 * 齿轮面板只知道「哪一屏、第几个槽」，地址在这里算 —— 它不必懂后端规则。
 */
function instanceIdOf(scene: LayoutScene, slot: number): string {
  return scene.background ? scene.id + '.' + slot : scene.id
}

/** 当前打开的齿轮面板：哪一屏的哪个槽，面板浮在哪个坐标。 */
const gear = ref<{ sceneId: string; slot: number; anchor: { x: number; y: number } } | null>(null)

/** 齿轮面板编辑中的实例（从屏树里现查，保证与预览是同一份数据）。 */
const gearScene = computed<LayoutScene | null>(() => {
  const hit = gear.value
  if (!hit) return null
  return (currentLayout.value?.scenes ?? []).find((scene) => scene.id === hit.sceneId) ?? null
})
/** slot = -1 是背景模块，它不是 LayoutInstance（没有 source / outline），面板不认它。 */
const gearInstance = computed<LayoutInstance | null>(() => {
  const scene = gearScene.value
  const hit = gear.value
  if (!scene || !hit || hit.slot < 0) return null
  return scene.modules[hit.slot] ?? null
})
const memberLabels = computed(()=>Object.fromEntries((candidates.value?.roster || []).map(m=>[m.pid,m.name])))
const gearCapability = computed<PrimCapability | null>(() => {
  const instance = gearInstance.value
  if (!instance?.source || scope.value === 'person') return null
  return capabilities.value[instance.prim] ?? null
})
const gearModule = computed<ThemeModule | null>(() => {
  const instance = gearInstance.value
  if (!instance || !catalog.value) return null
  return catalog.value.modules.find((module) => module.id === instance.module) ?? null
})
const gearOverride = computed(() => gearScene.value && gear.value
  ? plan.value.overrides?.[instanceIdOf(gearScene.value, gear.value.slot)]
  : undefined)
const gearCanReset = computed(() => {
  const value = gearOverride.value
  return !!(value?.source || value?.data || Object.keys(value?.options || {}).some(key => key !== '_aiCopy'))
})
const gearReviewSources = computed(() => {
  const instance = gearInstance.value
  if (!instance || gearModule.value?.review === 'reference') return []
  const inputs = gearModule.value?.inputs || {}
  return [...new Set([...(instance.source ? [instance.source] : []),
    ...Object.keys(instance.inputs || {}).map(alias => inputs[alias]).filter((source): source is string => !!source)])]
})

/** 可用输出由布局解析接口确认。前端只补显示名称。 */
const gearSources = computed<GearSource[]>(() => {
  return (gearInstance.value?.sourceChoices ?? []).map((id) => {
    const ref = sourceRef(id)
    const item = blocks.value?.items.find(row => row.key === ref.itemId)
    const suffix = ref.outputId === 'main' ? '' : ' · ' + (item?.outputs?.[ref.outputId]?.subject === 'person' ? '个人' : ref.outputId)
    return { id, label: (item?.name || ref.itemId) + suffix }
  })
})

function openGear(sceneId: string, slot: number, anchor: { x: number; y: number }) {
  if (interactive.value || !currentLayout.value) return
  if (slot < 0 || !currentLayout.value.scenes.find(scene => scene.id === sceneId)?.modules[slot]) return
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
  historyGroup = instanceIdOf(scene,hit.slot)
  const current = gearOverride.value
  const nextData = data ? { ...current?.data, ...data } : undefined
  if (nextData) {
    for (const key of Object.keys(nextData) as (keyof typeof nextData)[]) {
      if (nextData[key] === undefined) delete nextData[key]
    }
  }
  plan.value = setOverride(plan.value, instanceIdOf(scene, hit.slot), { source, data: nextData,
    options: options ? { ...current?.options, ...options } : undefined })
  historyGroup = ''
  scheduleSave()
}

/** 面板上的「恢复默认」：把这一条 override 整个删掉。 */
function onGearReset() {
  const scene = gearScene.value
  const hit = gear.value
  if (!scene || !hit || hit.slot < 0) return
  const savedCopy = gearOverride.value?.options?._aiCopy
  plan.value = setOverride(plan.value, instanceIdOf(scene, hit.slot), { source: '', data: {}, options: savedCopy ? { _aiCopy: savedCopy } : {} })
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
  const current = currentLayout.value
  if (!current) return []
  const next = toCustom(plan.value, current.scenes)
  if (plan.value.mode !== 'custom') return next.items ?? []

  const scenes = new Map(current.scenes.map(scene => [scene.id, scene]))
  const groups = new Map(catalog.value?.groups.map(group => [group.id, group.items]))
  const overrides = plan.value.overrides ?? {}
  const expand = (nodes: PlanNode[], prefix = ''): PlanNode[] => nodes.flatMap((node, position): PlanNode[] => {
    const section = node as PlanGroup
    if (section.group || Array.isArray(section.items)) {
      const identity = section.id ?? `${section.group || 'section'}-${position}`
      const groupItems = section.items ?? (section.group ? groups.get(section.group) as PlanNode[] | undefined : undefined)
      if (!groupItems?.length) return []
      const items = expand(groupItems, identity ? `${prefix}${identity}/` : prefix)
      return items.length ? [{ ...section, id: identity, items }] : []
    }
    const screen = node as PlanScreen
    const id = screen.id || `node-${position}`
    const qualified = prefix + id
    const scene = scenes.get(qualified)
    if (!scene) return []
    const patched = overrides[qualified] || scene.modules.some((_, slot) => overrides[instanceIdOf(scene, slot)])
    return [{ ...(patched ? screenFromScene(scene) : screen), id }]
  })
  return expand(next.items ?? [])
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
  const source = payload.kind === 'module' ? payload.source ?? '' : ''
  if (payload.kind === 'module') {
    module = known.modules.find((row) => row.id === payload.id)
    if (!module) return '素材库里没有「' + payload.id + '」这个模块'
  } else {
    return '这个素材不能直接作为单屏内容'
  }

  if (module.tier === 'full') {
    const screen: PlanScreen = { tier: 'full', module: module.id }
    if (source) screen.source = source
    return screen
  }
  return '先放入对应档位的槽位模块，再把内容放进空槽'
}

function planNodeFromTheme(node: Record<string, unknown>): PlanNode | null {
  const known = catalog.value
  if (!known) return null
  const kind = String(node.kind ?? '')
  if (kind === 'group' || typeof node.group === 'string' || (Array.isArray(node.items) && !node.module)) {
    return planGroup(String(node.group ?? ''))
  }
  if (kind === 'module' || (!node.contents && !Array.isArray(node.modules))) {
    if (!node.module) return null
    const moduleId = String(node.module ?? '')
    const module = known.modules.find((row) => row.id === moduleId)
    if (!module || module.tier !== 'full') return null
    return { tier: 'full', id: String(node.id ?? ''), module: moduleId,
      ...(typeof node.source === 'string' ? { source: node.source }
        : node.source && typeof node.source === 'object' && 'itemId' in node.source && 'outputId' in node.source
          ? { source: sourceKey(node.source as { itemId: string; outputId: string }) } : {}),
      ...(node.options && typeof node.options === 'object' ? { options: node.options as Record<string, unknown> } : {}),
      ...((node.data ?? node.ops) && typeof (node.data ?? node.ops) === 'object'
        ? { data: (node.data ?? node.ops) as PlanScreen['data'] } : {}) }
  }
  if (kind === 'slot-page' || node.contents || Array.isArray(node.modules)) {
    const slotModuleId = String(node.slotModule ?? '')
    const slotModule = known.slotModules.find((row) => row.id === slotModuleId)
    if (!slotModule) return null
    const raw = node.contents && typeof node.contents === 'object' ? node.contents as Record<string, unknown> : {}
    const modules = slotModule.slots.map((slotId, index) => {
      const entry = raw[slotId] ?? (Array.isArray(node.modules) ? node.modules[index] : undefined)
      if (!entry || typeof entry !== 'object') return { module: '' }
      const row = entry as Record<string, unknown>
      return { module: String(row.module ?? ''),
        ...(typeof row.source === 'string' ? { source: row.source }
          : row.source && typeof row.source === 'object' && 'itemId' in row.source && 'outputId' in row.source
            ? { source: sourceKey(row.source as { itemId: string; outputId: string }) } : {}),
        ...((row.data ?? row.ops) && typeof (row.data ?? row.ops) === 'object'
          ? { data: (row.data ?? row.ops) as PlanSlot['data'] } : {}),
        ...(row.options && typeof row.options === 'object' ? { options: row.options as Record<string, unknown> } : {}) }
    })
    return { tier: slotModule.tier, id: String(node.id ?? ''), background: slotModuleId, modules,
      slotNames: slotModule.slots } as PlanScreen
  }
  return null
}

function planGroup(groupId: string): PlanNode | null {
  const group = catalog.value?.groups.find((row) => row.id === groupId)
  if (!group) return null
  const children = group.items.map(planNodeFromTheme).filter((node): node is PlanNode => !!node)
  return { group: groupId, items: children, motion: group.motion as MotionSpec | undefined }
}

function slotPage(slotModuleId: string): PlanScreen | null {
  const slotModule = catalog.value?.slotModules.find((row) => row.id === slotModuleId)
  if (!slotModule) return null
  return { tier: slotModule.tier, background: slotModuleId, modules: slotModule.slots.map(() => ({ module: '' })) }
}

/*
 * Each library action is represented by a fixed manifest node. Groups stay
 * intact, while standalone slot modules create an empty page with every row.
 */
function createFromPayload(payload: DragPayload): PlanNode | string {
  if (payload.kind === 'group') return planGroup(payload.id) ?? '主题里没有这个模块组'
  if (payload.kind === 'slotModule') return slotPage(payload.id) ?? '主题里没有这个槽位模块'
  const module = catalog.value?.modules.find((row) => row.id === payload.id)
  if (!module) return '素材库里没有「' + payload.id + '」这个模块'
  if (module.accepts.length > 0 && !payload.source) return '请从可用分析项的二级列表中选择兼容模块'
  if (module.tier !== 'full') return '先放入对应档位的槽位模块，再把内容放进空槽'
  return screenFrom(payload)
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
  if (slot < 0) {
    //: 移除槽位模块时整页及其中内容一起移除。
    if (!dropScene(items, index)) return
    setCustom(items)
    if (gear.value?.sceneId === sceneId) closeGear()
    return
  }
  //: 移除槽内内容只清空该位置，页面结构和其他槽保持不变。
  const screen = screenAt(items, index)
  if (!screen || !Array.isArray(screen.modules)) return
  if (slot >= screen.modules.length) return
  screen.modules[slot] = { module: '' }
  setCustom(items)
  if (gear.value?.sceneId === sceneId && gear.value.slot === slot) closeGear()
}

/**
 * 这个节点是不是分段。
 *
 * 判定只看形状（有 items 就是分段），不看段名：分段可以没有名字
 * （匿名分段 = 「这几屏是一伙的，但不引用清单里的组」）。旧代码用
 * `'group' in node && node.group` 判，匿名分段会被当成一屏 —— 于是场景计数只算
 * 1、删屏时整段被当成一屏摘掉、插屏切分点全错。
 */
function isGroupNode(node: PlanNode): node is PlanGroup {
  return Array.isArray((node as PlanGroup).items)
}

/** 按线性序号取那一屏（同时拿到它所在的数组，改得动）。 */
function screenAt(nodes: PlanNode[], index: number): PlanScreen | null {
  const walk = (list: PlanNode[]): PlanScreen | null => {
    for (const node of list) {
      if (isGroupNode(node)) {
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
      if (isGroupNode(node)) {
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

function sceneCountInNodes(nodes: PlanNode[]): number {
  return nodes.reduce((count, node) => count + (
    isGroupNode(node) ? sceneCountInNodes(node.items ?? []) : 1
  ), 0)
}

/** Split around a flattened screen index while keeping each surviving group fragment intact. */
function splitNodesAtScene(nodes: PlanNode[], index: number): [PlanNode[], PlanNode[]] {
  const before: PlanNode[] = []
  const after: PlanNode[] = []
  let remaining = Math.max(0, index)

  for (let at = 0; at < nodes.length; at += 1) {
    const node = nodes[at]
    if (remaining === 0) {
      after.push(...nodes.slice(at))
      return [before, after]
    }
    if (!isGroupNode(node)) {
      before.push(node)
      remaining -= 1
      continue
    }

    const count = sceneCountInNodes(node.items ?? [])
    if (remaining >= count) {
      before.push(node)
      remaining -= count
      continue
    }

    const [leftItems, rightItems] = splitNodesAtScene(node.items ?? [], remaining)
    if (leftItems.length) before.push({ ...node, items: leftItems })
    if (rightItems.length) after.push({ ...node, items: rightItems })
    after.push(...nodes.slice(at + 1))
    return [before, after]
  }

  return [before, after]
}

/**
 * 拖到已有模块上：换模块（同档位内）。
 *
 * 档位必须相符 —— 半屏屏放不下整屏模块，这不是「不太好看」而是后端会直接拒绝。
 * 承接关系也顺手校验：拖的是分析项就要求目标模块的 accepts 认它。
 */
function onSwap(sceneId: string, slot: number, payload: DragPayload) {
  const current = layout.value
  if (!current) return
  const index = current.scenes.findIndex((scene) => scene.id === sceneId)
  if (index < 0 || slot < 0) return
  const known = catalog.value
  if (!known) return
  if (payload.kind !== 'module') return

  const tier = current.scenes[index].tier
  let module: ThemeModule | undefined
  let source = payload.source ?? ''
  if (payload.kind === 'module') {
    module = known.modules.find((row) => row.id === payload.id)
    if (!module) return
    if (source && !module.accepts.length) {
      addHint.value = '模板模块使用固定输入，不能替换数据源'
      return
    }
    if (source && module.accepts.length > 0) {
      const spec = blocks.value?.items.find((row) => row.key === sourceRef(source).itemId)
      if (!module.accepts.includes(source) && (!spec || (!module.accepts.includes('prim:' + spec.prim) && !module.accepts.includes('domain:' + spec.domain)))) {
        addHint.value = '该兼容模块不接受这项分析数据'
        return
      }
    }
    if (module.tier !== tier) {
      addHint.value = tierName(tier) + '屏只放得下' + tierName(tier) + '档模块，这个是' + tierName(module.tier) + '档'
      return
    }
  }
  if (!module) return

  const items = [...customItems()]
  const screen = screenAt(items, index)
  if (!screen) return
  const next: PlanSlot = { module: module.id }
  if (source) next.source = source

  //: 整屏档的模块落在 PlanScreen.module 上，**没有 modules 数组**（types.ts:292-306）。
  //: 只写 modules 那条分支的话，整屏屏的替换会一路静默 return —— 拖放提示全对，
  //: 松手却什么都不发生，用户只会觉得「拖不动」（实测踩过）。
  if (tier === 'full' || !Array.isArray(screen.modules)) {
    if (tier !== 'full') return
    screen.module = next.module
    if (next.source) screen.source = next.source
    else delete screen.source
    delete screen.modules
  } else {
    const list = screen.modules
    if (slot >= list.length) return
    list[slot] = next
  }
  addHint.value = ''
  setCustom(items)
}

/** 按档位找一个能承接这一项的模块。 */
const TIER_TEXT: Record<string, string> = { full: '整屏', half: '二分', third: '三分' }
function tierName(tier: string): string {
  return TIER_TEXT[tier] ?? tier
}

/* ---------------------------------------------------------------- 加载 */

/** 一句话提示（拖拽被拒、插屏失败…）。不弹窗，只挂在左栏底部一行。 */
const addHint = ref('')

/**: 左栏高亮的「正在拖的那一项」。LibraryPane 用它压暗自己；松手就清掉。 */
const dragging = ref('')
const dragPayload = ref<DragPayload | null>(null)

function onLibraryDragstart(payload: DragPayload) {
  dragPayload.value = payload
  dragging.value = payload.kind + ':' + payload.id
  addHint.value = ''
}

function onLibraryDragend() {
  dragPayload.value = null
  dragging.value = ''
}

/**
 * 点选兜底：不能拖的地方（触屏、或者用户就爱点）用它。
 *
 * 点模块 = 追加到最后一屏之后；点分析项 = 追加一屏画得出来的。和拖到末尾一致。
 */
function onLibraryPick(payload: DragPayload) {
  if (payload.kind === 'module' && catalog.value?.modules.find(m=>m.id===payload.id)?.accepts.length && !payload.source) {
    addHint.value = '请从分析项列表选择要展示的数据'; return
  }
  pendingInsert.value = payload
  insertPosition.value = requestedInsertion.value ?? Math.min(selectedIndex.value + 1,sceneCount.value)
  requestedInsertion.value=null
  insertMode.value = 'insert'
  if (payload.kind === 'module' && payload.tier !== 'full') {
    insertMode.value = gearScene.value?.tier === payload.tier ? 'replace' : 'newSlot'
  }
}

/** 主题清单：读不出来就只禁用「导出站点包」，取舍页本身照常工作。 */
/** 主题素材库（模块库 / 背景库 / 过场）：读不出来左栏就只有分析项库。 */
async function loadCatalog(id: string) {
  rawCatalog.value = null
  catalogError.value = ''
  if (!id) return
  try {
    const detail = await fetchTemplateDetail(id)
    rawCatalog.value = detail.catalog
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
  savedAt.value = '';saveError.value='';rulesMounted.value=false
  loading.value = true
  try {
    if (!id) throw new Error('地址里没有报告 id')
    const [data, savedResult] = await Promise.all([fetchEditorData(id), fetchAnalysisPlan(id)])
    const saved = savedResult.plan
    candidates.value = data
    void loadBlocks()

    if (!saved?.theme || !savedResult.templateAvailable) {
      await router.replace({ name: 'theme', params: { id } })
      return
    }
    templateId.value = saved.theme
    await loadCatalog(saved.theme)

    //: 版式：存档 plan 归一化后直接用。空 plan（什么都没改）也照常解析 ——
    //: 那正好是「照主题原本的样子」，右栏必须有东西可看。
    reportPlan.value = normalizePlan(saved, templateId.value)
    if (!data.roster.some(s => s.pid === previewMember.value)) previewMember.value = data.roster[0]?.pid || ''
    await loadLayoutNow()
    history.reset(reportPlan.value); historyTick.value++
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err)
  } finally {
    loading.value = false
  }
}

onMounted(load)
// Recalculation and data recovery create a new analysis. Keep the chosen theme
// and the full layout, then review the new candidate snapshot.
async function onAnalysisCreated(id: string) {
  await flushSave()
  if (saveError.value) return
  try {
    await saveAnalysisPlan(id, normalizePlan(reportPlan.value, templateId.value))
    dirtyParams.value = []
    reviewOpen.value = false
    showRules.value = false
    await router.push({ name: 'candidates', params: { id } })
  } catch (cause) {
    error.value = '新分析已生成，版式未能保存：' + (cause instanceof Error ? cause.message : String(cause))
  }
}
/* ---------------------------------------------------------------- 存 plan */

const saving = ref(false)
const savedAt = ref('')
const saveError = ref('')
const saveLabel = computed(() => {
  if (saving.value) return '正在存…'
  if (saveError.value) return saveError.value
  if (revision.value !== savedRevision) return '待保存'
  if (savedAt.value) return '已保存 ' + savedAt.value
  return touched.value ? '' : '版式已保存'
})

const revision = ref(0)
let savedRevision = 0
let saveTimer: ReturnType<typeof setTimeout> | null = null
let inFlight: Promise<void> | null = null

function cancelSaveTimer() {
  if (saveTimer !== null) clearTimeout(saveTimer)
  saveTimer = null
}

async function flushSave() {
  cancelSaveTimer()
  if (inFlight) { await inFlight.catch(() => {}); return }
  if (!candidates.value || savedRevision === revision.value) return
  saving.value = true
  saveError.value = ''
  inFlight = (async () => {
    while (savedRevision !== revision.value) {
      const currentRevision = revision.value
      // Persist a default-mode plan too, so reset and undo retain the selected theme.
      const payload = normalizePlan(reportPlan.value, templateId.value)
      await saveAnalysisPlan(reportId.value, payload)
      savedRevision = currentRevision
      savedAt.value = new Date().toLocaleTimeString('zh-CN', { hour12: false })
    }
  })()
  try { await inFlight }
  catch (err) { saveError.value = '版式保存失败：' + (err instanceof Error ? err.message : String(err)) }
  finally { saving.value = false; inFlight = null }
}

function scheduleSave() {
  revision.value++
  cancelSaveTimer()
  saveTimer = setTimeout(() => void flushSave(), 500)
}

async function openPublish() {
  await flushSave()
  if (!saveError.value && templateId.value) publishOpen.value = true
}

async function canLeave() {
  if (applyingCopy.value || workspaceBusy.value) return false
  if (dirtyParams.value.length && !window.confirm('统计规则有未应用的改动。离开会丢弃这些改动，报告继续使用已计算的数据。确定离开？')) return false
  await flushSave()
  return !saveError.value
}

onBeforeRouteLeave(canLeave)
onBeforeRouteUpdate((to, from) => to.path === from.path ? !applyingCopy.value && !workspaceBusy.value : canLeave())
function beforeUnload(event: BeforeUnloadEvent) {
  if (revision.value === savedRevision && !dirtyParams.value.length && !applyingCopy.value) return
  event.preventDefault()
  event.returnValue = ''
}
onMounted(() => window.addEventListener('beforeunload', beforeUnload))
/**
 * 版式重解。
 *
 * 每次 plan 变了都要重解一遍 —— 右栏的版式条、齿轮面板的实例、屏树都从这份
 * 解出来的结构来。
 *
 * **这里必须防抖**：一次拖动会让 plan 深变十几次，旧实现每次都发一个 POST，
 * 于是接口排队、屏树反复替换、右栏跟着重排 —— 用户看到的「拖着拖着画面自己跳」
 * 就是这么来的。改成停手后短暂合并再解一次，配合 loadLayout 里的 AbortController，
 * 在飞的那次会被下一次取消，永远不会有两个版本的屏树同时存在。
 */
watch(plan, () => scheduleLayout(), { deep: true })

/** 清空全部改动 = 回到主题原本的样子。 */
function resetAll() {
  plan.value = emptyPlan(templateId.value)
  addHint.value = ''
  closeGear()
  scheduleSave()
}

const dirtyParams = ref<string[]>([])
const reanalyzeRef = ref<{ expand: () => void } | null>(null)
onBeforeUnmount(() => {
  cancelSaveTimer()
  //: 在飞的解版式请求与拖宽遮罩都必须收掉，否则离开页面后回调还会写 ref。
  layoutAbort?.abort()
  layoutAbort = null
  if (layoutTimer) {
    window.clearTimeout(layoutTimer)
    layoutTimer = 0
  }
  window.removeEventListener('keydown',onHistoryKey)
  window.removeEventListener('beforeunload', beforeUnload)
})

/* Desktop workspace selection, insertion and document history. */
const leftTab = ref<'outline'|'library'>('outline')
const outlineSearch = ref('')
const interactive = ref(false)
const memberSearch = ref('')
const previewMembers = computed(() => (candidates.value?.roster || []).filter(m => m.pid===previewMember.value || (m.name+' '+m.pid).toLowerCase().includes(memberSearch.value.toLowerCase())))
const selectedIndex = computed(() => Math.max(0,(currentLayout.value?.scenes || []).findIndex(s=>s.id===gear.value?.sceneId)))
function moduleLabel(id:string) { return catalog.value?.modules.find(m=>m.id===id)?.label || catalog.value?.groups.find(g=>g.id===id)?.name || catalog.value?.slotModules.find(m=>m.id===id)?.label || id }
function sceneLabel(scene:LayoutScene) { return scene.modules.map(m=>m.module ? moduleLabel(m.module) : '空槽').join(' / ') || '空屏' }
const outlineScenes = computed(() => (currentLayout.value?.scenes || []).map((scene,index)=>({scene,index})).filter(e=>sceneLabel(e.scene).toLowerCase().includes(outlineSearch.value.toLowerCase())))
let selectAfterLayout:number|null = null
watch(currentLayout,next=>{
  const scenes = next?.scenes || []
  if (!scenes.length) { closeGear(); return }
  if (selectAfterLayout!==null) { const s=scenes[Math.min(selectAfterLayout,scenes.length-1)]!;selectAfterLayout=null;openGear(s.id,0,{x:0,y:0});return }
  if (!scenes.some(s=>s.id===gear.value?.sceneId)) openGear(scenes[0]!.id,0,{x:0,y:0})
})
function selectAdjacent(delta:number) { const scene=currentLayout.value?.scenes[selectedIndex.value+delta];if(scene) openGear(scene.id,0,{x:0,y:0}) }
function moveScene(delta:number) { moveSceneTo(selectedIndex.value+delta) }
function moveSceneTo(target:number) {
  const index=selectedIndex.value
  if(target===index || target<0 || target>=sceneCount.value || layoutBusy.value)return
  const nodes=customItems(),screen=screenAt(nodes,index)
  if(!screen || !dropScene(nodes,index))return
  // Materialized options already include overrides; a fresh stable ID avoids
  // collisions when a screen crosses group boundaries.
  screen.id='screen-'+crypto.randomUUID()
  const [before,after]=splitNodesAtScene(nodes,target)
  selectAfterLayout=target;setCustom([...before,screen,...after])
}
const history = new DocumentHistory<Plan>()
const historyTick = ref(0)
let historyGroup = ''
let restoringHistory = false
const canUndo = computed(()=>{void historyTick.value;return history.canUndo})
const canRedo = computed(()=>{void historyTick.value;return history.canRedo})
watch(reportPlan,value=>{if(!loading.value && !restoringHistory){history.record(value,historyGroup);historyTick.value++}}, {deep:true,flush:'sync'})
function restoreHistory(value:Plan|undefined) { if(!value)return;restoringHistory=true;reportPlan.value=value;restoringHistory=false;historyTick.value++;scheduleSave() }
function undo(){restoreHistory(history.undo())}
function redo(){restoreHistory(history.redo())}
function onHistoryKey(e:KeyboardEvent){
  const target=e.target as HTMLElement|null
  if(interactive.value || publishOpen.value || workspace.value !== 'layout' || target?.closest('input,textarea,select,[contenteditable=true]') || pendingInsert.value || reviewOpen.value || showRules.value)return
  if((e.ctrlKey || e.metaKey) && e.key.toLowerCase()==='z'){e.preventDefault();e.shiftKey?redo():undo()}
  if((e.ctrlKey || e.metaKey) && e.key.toLowerCase()==='y'){e.preventDefault();redo()}
}
onMounted(()=>window.addEventListener('keydown',onHistoryKey))
const pendingInsert = ref<DragPayload|null>(null)
const insertPosition = ref(0)
const requestedInsertion = ref<number|null>(null)
const insertPreviewIndex = ref(0)
const insertPreviewCount = ref(0)
watch(pendingInsert,()=>{insertPreviewIndex.value=0;insertPreviewCount.value=0})
const insertMode = ref<'insert'|'replace'|'newSlot'>('insert')
const canReplace = computed(()=>pendingInsert.value?.kind==='module' && gear.value && gear.value.slot>=0 && gearScene.value?.tier===pendingInsert.value.tier)
function insertionNode():PlanNode|null {
  const payload=pendingInsert.value;if(!payload)return null
  if(payload.kind==='module' && payload.tier!=='full'){
    const slot=catalog.value?.slotModules.find(s=>s.tier===payload.tier)
    if(!slot)return null
    return {tier:payload.tier,background:slot.id,modules:slot.slots.map((_,index)=>index===0?{module:payload.id,...(payload.source?{source:payload.source}:{})}:{module:''})}
  }
  const made=createFromPayload(payload);return typeof made==='string'?null:made
}
const insertPreview = computed<Plan|null>(()=>{
  let node=insertionNode();const payload=pendingInsert.value
  if(insertMode.value==='replace' && canReplace.value && payload?.kind==='module'){
    const screen=screenAt(customItems(),selectedIndex.value)
    if(screen){if(screen.tier==='full'){screen.module=payload.id;screen.source=payload.source;delete screen.data;delete screen.options}
      else if(screen.modules)screen.modules[gear.value!.slot]={module:payload.id,...(payload.source?{source:payload.source}:{})}
      node=screen}
  }
  if(!node)return null
  const scoped:Plan={theme:templateId.value,mode:'custom',overrides:{},items:[node]}
  return scope.value==='person'?{theme:templateId.value,personal:scoped}:scoped
})
watch(insertPreview,()=>{insertPreviewIndex.value=0;insertPreviewCount.value=0})
function confirmInsert(){
  const payload=pendingInsert.value;if(!payload)return
  if(insertMode.value==='replace' && canReplace.value)onSwap(gear.value!.sceneId,gear.value!.slot,payload)
  else {
    const node=insertionNode();if(!node)return
    const [before,after]=splitNodesAtScene(customItems(),insertPosition.value)
    selectAfterLayout=insertPosition.value;setCustom([...before,node,...after])
  }
  pendingInsert.value=null;leftTab.value='outline'
}
function requestInsert(index:number,payload:DragPayload|null){
  if(payload){onLibraryPick(payload);insertPosition.value=index;insertMode.value=payload.kind==='module' && payload.tier!=='full'?'newSlot':'insert';return}
  requestedInsertion.value=index;leftTab.value='library'
}
function requestAssign(sceneId:string,slot:number,payload:DragPayload){
  openGear(sceneId,slot,{x:0,y:0});onLibraryPick(payload);insertMode.value='replace'
}
const reviewOpen = ref(false)
const reviewLoading = ref(false)
const reviewSource = ref('')
const usedSources = ref<string[]>([])
async function openReview(source?:string){
  if(reviewLoading.value)return
  reviewLoading.value=true
  reviewSource.value=source || ''
  try {
    const layouts=await Promise.all((['group','person'] as const).map(s=>fetchLayout(reportId.value,reportPlan.value,templateId.value,undefined,{scope:s,member:previewMember.value})))
    usedSources.value=[...new Set(layouts.flatMap(l=>l.scenes.flatMap(s=>s.modules.flatMap(m=>{
      const definition=rawCatalog.value?.modules.find(d=>d.id===m.module)
      if (definition?.review==='reference')return []
      return [...(m.source?[m.source]:[]),...Object.values(definition?.inputs || {})]
    }))))]
    reviewOpen.value=true
  } catch(cause){error.value='无法打开数据校对：'+String(cause)}
  finally {reviewLoading.value=false}
}
const showRules=ref(false)
const rulesMounted=ref(false)
watch(showRules,value=>{if(value)rulesMounted.value=true})
const rulesItem=ref('')
function openRules(itemId:string){rulesItem.value=itemId;reviewOpen.value=false;showRules.value=true;setTimeout(()=>reanalyzeRef.value?.expand(),0)}

const groupLabel = computed(() => String(candidates.value?.group.name || '本群'))
const copyPanel = ref<{context:CopyContext;nodeId?:string;memberLabel?:string}|null>(null)
const copyMessage = ref('')
const applyingCopy = ref(false)
function prepareCopy(nodeId?: string) {
  copyPanel.value = { context: { report_id:reportId.value, template:templateId.value,
    plan:JSON.parse(JSON.stringify(reportPlan.value)), scope:scope.value,
    ...(scope.value==='person'?{member:previewMember.value}:{}) }, nodeId,
    memberLabel:candidates.value?.roster.find(m=>m.pid===previewMember.value)?.name }
}
function openCopy(nodeId?: string) {
  prepareCopy(nodeId)
  void showWorkspace('copy')
}
watch([workspace, loading], ([work, isLoading]) => {
  if (work !== 'copy') copyPanel.value = null
  else if (!isLoading && !copyPanel.value) prepareCopy()
}, { immediate: true })
async function applyCopies(rows:CopyResult[]) {
  const opened = copyPanel.value
  if(!opened)return
  applyingCopy.value = true
  copyMessage.value = '正在核对文案与当前版面…'
  try {
    const revision = JSON.stringify(reportPlan.value)
    const result = await applyCopyResults({...opened.context,plan:reportPlan.value},rows)
    if(revision!==JSON.stringify(reportPlan.value))throw new Error('版面正在变化，请重新打开文案工作台后采用')
    reportPlan.value=result.plan
    scheduleSave()
    copyMessage.value='已采用 '+result.applied+' 处文案'+(result.skipped?'；已跳过 '+result.skipped+' 处数据发生变化的模块':'，可撤销')
  } catch(cause){copyMessage.value=cause instanceof Error?cause.message:String(cause);throw cause}
  finally { applyingCopy.value = false }
}
</script>

<template>
  <div class="editor-workspace">
    <div v-if="error || layoutError || saveError" class="desk-alert row" role="alert">
      {{ error || layoutError || saveError }}
      <button v-if="saveError" class="btn btn-sm" @click="flushSave">重试保存</button>
      <button v-else-if="layoutError" class="btn btn-sm" @click="loadLayoutNow">重试版式</button>
      <button v-else-if="!candidates" class="btn btn-sm" @click="load">重新读取</button>
    </div>
    <p v-if="copyMessage" class="workspace-message" role="status">{{copyMessage}}</p>
    <p v-if="loading" class="desk-state" role="status">正在读取报告与版式…</p>
    <header v-if="!loading && candidates && !interactive" class="workspace-preparation">
      <nav aria-label="当前报告工作区">
        <button :disabled="workspaceBusy" :aria-pressed="workspace==='layout'" @click="showWorkspace('layout')"><WorkspaceIcon name="editor" :size="17" /> 版式编辑</button>
        <button :disabled="workspaceBusy" :aria-pressed="workspace==='copy'" @click="showWorkspace('copy')"><WorkspaceIcon name="copy" :size="17" /> AI 文案</button>
        <button :disabled="workspaceBusy" :aria-pressed="workspace==='media'" @click="showWorkspace('media')"><WorkspaceIcon name="media" :size="17" /> 报告素材</button>
      </nav>
      <button v-if="workspace==='layout'" class="btn btn-primary publish-link" :disabled="layoutBusy || !templateId" @click="openPublish"><WorkspaceIcon name="publish" :size="18" /> 导出报告</button>
    </header>
    <aside v-if="!loading && candidates && !interactive && workspace==='layout' && preparationVisible" class="editor-preparation" aria-label="报告编辑提示">
      <span class="desk-glyph"><WorkspaceIcon name="info" :size="17" /></span>
      <p><strong>编辑完成后，可补上旁白和图片</strong><span>用「AI 文案」写旁白，用「报告素材」获取版式中的图片。</span></p>
      <button class="btn btn-sm btn-ghost btn-icon" aria-label="关闭编辑提示" title="关闭编辑提示" @click="dismissPreparation"><WorkspaceIcon name="close" :size="17" /></button>
    </aside>
    <div v-if="!loading && candidates && workspace!=='layout'" class="report-work-page">
      <AiCopyPanel ref="copyWorkspace" v-if="workspace==='copy' && copyPanel" v-bind="copyPanel" @close="showWorkspace('layout')" :apply-copies="applyCopies" />
      <MediaPanel ref="mediaWorkspace" v-else-if="workspace==='media'" :report-id="reportId" :template="templateId" :plan="reportPlan" @close="showWorkspace('layout')" @updated="mediaUpdated" />
    </div>
    <div v-if="!loading && candidates" v-show="workspace==='layout'" class="workspace-columns" :class="{ 'is-reading': interactive }">
      <aside v-show="!interactive" class="workspace-left">
        <div class="workspace-brand">
          <h1>{{ groupLabel }}</h1>
          <span>{{ sceneCount }} 屏 · {{ moduleCount }} 个模块 · {{ saveLabel }}</span>
          <div class="desk-segments" role="group" aria-label="报告版式">
            <button :aria-pressed="scope==='group'" @click="scope='group'">群聊报告</button>
            <button :aria-pressed="scope==='person'" @click="scope='person'">个人报告</button>
          </div>
          <label v-if="scope==='person'" class="member-preview">
            <input v-model="memberSearch" class="input" placeholder="搜索预览成员" aria-label="搜索预览成员">
            <select v-model="previewMember" class="select" aria-label="预览成员">
              <option v-for="m in previewMembers" :key="m.pid" :value="m.pid">{{m.name}}</option>
            </select>
          </label>
        </div>
        <nav class="workspace-tabs" aria-label="编辑器导航">
<button :class="{on:leftTab==='outline'}" @click="leftTab='outline'">报告大纲 <small>{{sceneCount}}</small>
</button>
<button :class="{on:leftTab==='library'}" @click="leftTab='library'">＋ 内容库</button>
</nav>
        <div v-if="leftTab==='outline'" class="outline-panel">
<input v-model="outlineSearch" class="input" type="search" placeholder="查找屏幕或模块" aria-label="查找报告屏幕">
<div class="outline-list">
<div v-for="entry in outlineScenes" :key="entry.scene.id" class="outline-entry" :class="{selected:gear?.sceneId===entry.scene.id}">
<button class="outline-screen" @click="openGear(entry.scene.id,0,{x:0,y:0})">
<span class="outline-number">{{entry.index+1}}</span>
<span>
<strong>{{sceneLabel(entry.scene)}}</strong>
<small>{{tierName(entry.scene.tier)}} · {{entry.scene.modules.length}} 个模块</small>
</span>
</button>
<div v-if="gear?.sceneId===entry.scene.id" class="outline-modules">
<button v-for="(m,i) in entry.scene.modules" :key="i" :class="{on:gear?.slot===i}" @click="openGear(entry.scene.id,i,{x:0,y:0})">{{m.module ? moduleLabel(m.module) : '＋ 空槽 '+(i+1)}}</button>
<details class="outline-menu">
  <summary><WorkspaceIcon name="more" :size="16" /> 屏幕操作</summary>
  <div class="outline-controls">
    <button :disabled="!entry.index || layoutBusy" title="上移一屏" @click="moveScene(-1)">↑ 上移</button>
    <button :disabled="entry.index===sceneCount-1 || layoutBusy" title="下移一屏" @click="moveScene(1)">↓ 下移</button>
    <button title="在此屏后插入" @click="leftTab='library'">＋ 插入</button>
    <button title="删除当前屏（可撤销）" @click="onRemove(entry.scene.id,-1)">删除屏</button>
  </div>
  <label class="outline-move">移动到 <select class="select select-sm" aria-label="移动当前屏到" :value="entry.index" :disabled="layoutBusy" @change="moveSceneTo(Number(($event.target as HTMLSelectElement).value))">
    <option v-for="n in sceneCount" :key="n" :value="n-1">第 {{n}} 屏</option>
  </select></label>
</details>
</div>
</div>
</div>
<div class="outline-bottom">
<button class="btn btn-sm" @click="leftTab='library'">＋ 添加内容</button>
<button class="btn btn-sm btn-ghost" :disabled="!touched" @click="resetAll">恢复当前版式</button>
</div>
</div>
        <LibraryPane v-else-if="catalog" :catalog="catalog" :report-id="reportId" :context="previewContext" :template="templateId" :blocks="blocks" :available-items="candidates.availableItems" :dragging="dragging" @dragstart="onLibraryDragstart" @dragend="onLibraryDragend" @pick="onLibraryPick"/>
        <div v-if="catalogError || blocksError || addHint" class="workspace-message row" role="status">
          {{ catalogError || blocksError || addHint }}
          <button v-if="catalogError" class="btn btn-sm" @click="loadCatalog(templateId)">重试内容库</button>
          <button v-else-if="blocksError" class="btn btn-sm" @click="loadBlocks">重试分析项</button>
        </div>
      </aside>
      <section class="workspace-canvas">
        <div v-if="!interactive" class="canvas-toolbar" role="group" aria-label="报告工具">
          <div class="canvas-tools canvas-history">
            <button class="btn btn-sm btn-icon" :disabled="!canUndo" title="撤销 Ctrl+Z" aria-label="撤销" @click="undo"><WorkspaceIcon name="undo" :size="16" /></button>
            <button class="btn btn-sm btn-icon" :disabled="!canRedo" title="重做 Ctrl+Shift+Z" aria-label="重做" @click="redo"><WorkspaceIcon name="redo" :size="16" /></button>
          </div>
          <div class="canvas-tools canvas-actions">
            <button class="btn btn-sm" :disabled="reviewLoading" @click="openReview()">{{reviewLoading?'正在打开…':'数据校对'}}</button>
            <button class="btn btn-sm" @click="showRules=true; reanalyzeRef?.expand()">统计规则</button>
          </div>
        </div>
        <div class="canvas-heading">
<div>
<strong>{{ interactive ? '试读报告' : gearScene ? (selectedIndex+1)+' / '+sceneCount+' · '+sceneLabel(gearScene) : '当前屏幕' }}</strong>
</div>
<div class="canvas-controls">

<button class="btn btn-sm" :disabled="!sceneCount" @click="interactive=!interactive">{{interactive?'返回编辑':'试读报告'}}</button>
</div>
</div>
        <PageEditor v-if="catalog && currentLayout" :key="mediaRevision" :layout="currentLayout" :report-id="reportId" :template="templateId" :plan="reportPlan" :context="previewContext" :catalog="catalog" :blocks="blocks" :drag-payload="dragPayload" :selected-scene="gear?.sceneId" :selected-slot="gear?.slot" :interactive="interactive" @history="$event==='undo'?undo():redo()" @gear="openGear" @remove="onRemove" @insert="requestInsert" @assign="requestAssign" @swap="requestAssign"/>
        <div v-if="!interactive" class="canvas-footer">
<button class="btn btn-primary screen-nav" :disabled="selectedIndex<=0" @click="selectAdjacent(-1)">← 上一屏</button>
<span role="status">{{(layoutBusy || (layout && !currentLayout)) ? '正在更新…' : (sceneCount ? `${selectedIndex + 1} / ${sceneCount}` : '')}}</span>
<button class="btn btn-primary screen-nav" :disabled="selectedIndex>=sceneCount-1" @click="selectAdjacent(1)">下一屏 →</button>
</div>
        <details v-if="!interactive && issueCount" class="canvas-issues">
          <summary>查看编排提示（{{ issueCount }}）</summary>
          <ul>
            <li v-for="(issue, index) in issues" :key="index">{{ issue.where }} · {{ issue.message }}</li>
          </ul>
        </details>
      </section>
      <aside v-show="!interactive" class="workspace-inspector" aria-label="模块设置">
<div class="inspector-title">
<div><strong>模块设置</strong><small v-if="gearScene && gear">第 {{ selectedIndex + 1 }} 屏<span v-if="gearScene.background"> · 第 {{ gear.slot + 1 }} 槽</span></small></div>
<button v-if="gearInstance?.copy" class="btn btn-sm" @click="openCopy(instanceIdOf(gearScene!,gear!.slot))">生成 / 编辑旁白</button>
</div>
<GearPanel v-if="gearInstance?.module" :key="gear!.sceneId+'.'+gear!.slot" embedded :open="true" :instance="gearInstance" :row-labels="memberLabels" :capability="gearCapability" :module="gearModule" :sources="gearSources" :can-reset="gearCanReset" :review-source-count="gearReviewSources.length" :anchor="{x:0,y:0}" @update:open="closeGear" @patch="onGearPatch" @reset="onGearReset" @review="openReview(gearReviewSources.length === 1 ? gearReviewSources[0] : undefined)"/>
<div v-else class="inspector-empty">
<h3>{{gearInstance ? '这里是一个空槽' : '选择要编辑的模块'}}</h3>
<p>{{ gearInstance ? '从内容库添加一个模块。' : '从大纲或预览中选中模块。' }}</p>
<button v-if="gearInstance" class="btn btn-sm" @click="leftTab='library'">打开内容库</button>
</div>
</aside>
    </div>
    <Teleport to="body">
<PublishPanel v-if="publishOpen" :id="reportId" :plan="reportPlan" :template="templateId" @close="closePublish" />
<div v-if="pendingInsert" class="insert-backdrop" @click.self="pendingInsert=null">
<section class="insert-dialog" role="dialog" aria-modal="true" aria-label="插入前预览">
<header>
<div>
<small>使用当前报告的真实数据</small>
<h2>{{moduleLabel(pendingInsert.id)}}</h2>
</div>
<button class="btn btn-sm" @click="pendingInsert=null">取消</button>
</header>
<div class="insert-body">
<div class="insert-preview">
<TemplatePreview v-if="insertPreview" :key="JSON.stringify(insertPreview)" :report-id="reportId" :template="templateId" :plan="insertPreview" :context="previewContext" :width="catalog?.page?.width || 390" :height="catalog?.page?.height || 844" full :scene-index="insertPreviewIndex" @scene-count="insertPreviewCount=$event"/>
</div>
<div class="insert-options">
<h3>插入到报告</h3>
<div v-if="insertPreviewCount>1" class="canvas-controls">
<button class="btn btn-sm" :disabled="!insertPreviewIndex" @click="insertPreviewIndex--">上一屏</button>
<span>{{insertPreviewIndex+1}} / {{insertPreviewCount}}</span>
<button class="btn btn-sm" :disabled="insertPreviewIndex>=insertPreviewCount-1" @click="insertPreviewIndex++">下一屏</button>
</div>
<label>操作<select v-model="insertMode" class="select">
<option v-if="pendingInsert.kind!=='module' || pendingInsert.tier==='full'" value="insert">插入新屏 / 模块组</option>
<option v-if="canReplace" value="replace">替换当前选中的模块</option>
<option v-if="pendingInsert.kind==='module' && pendingInsert.tier!=='full'" value="newSlot">新建对应槽位屏并放入</option>
</select>
</label>
<label v-if="insertMode!=='replace'">插入位置<select v-model.number="insertPosition" class="select">
<option :value="0">报告最前面</option>
<option v-for="(s,i) in layout?.scenes" :key="s.id" :value="i+1">第 {{i+1}} 屏之后 · {{sceneLabel(s)}}</option>
</select>
</label>
<p v-else>将替换第 {{selectedIndex+1}} 屏的第 {{(gear?.slot || 0)+1}} 个模块，其余位置保留。</p>
<p>先查看这一屏的呈现，再决定插入。确认前不会修改报告。</p>
<button class="btn btn-primary" :disabled="!insertPreview || !insertPreviewCount || (insertMode==='replace' && !canReplace)" @click="confirmInsert">{{insertMode==='replace'?'确认替换':'确认插入'}}</button>
</div>
</div>
</section>
</div>
</Teleport>
    <DataReview v-if="reviewOpen" :key="reportId" :report-id="reportId" :used="usedSources" :source="reviewSource" @close="reviewOpen=false" @created="onAnalysisCreated" @restore="onAnalysisCreated" @rules="openRules"/>
    <Teleport to="body">
<div v-show="showRules" class="insert-backdrop" @click.self="showRules=false">
<section class="rules-dialog" role="dialog" aria-modal="true" aria-label="统计规则">
<header>
<strong>统计规则与整份报告的消息范围</strong>
<button class="btn btn-sm" @click="showRules=false">关闭</button>
</header>
<ReanalyzeBox v-if="candidates && rulesMounted" ref="reanalyzeRef" :report-id="reportId" :initial-item="rulesItem" @created="onAnalysisCreated" @dirty="dirtyParams=$event"/>
</section>
</div>
</Teleport>
  </div>
</template>

<style scoped>
.editor-workspace { display: flex; flex-direction: column; height: 100%; min-height: 540px; background: var(--bg-soft); }
.workspace-preparation { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; padding: 10px 16px; border-bottom: 1px solid var(--border); background: var(--panel); }
.workspace-preparation nav { display: flex; flex-wrap: wrap; gap: 4px; }
.workspace-preparation nav button { display: inline-flex; align-items: center; gap: 7px; min-height: 36px; padding: 6px 12px; border: 1px solid transparent; border-radius: var(--radius-sm); background: transparent; color: var(--muted); font-size: var(--text-sm); font-weight: 650; }
.workspace-preparation nav button:hover { color: var(--accent); }
.workspace-preparation nav button[aria-pressed=true] { background: var(--accent-soft); border-color: var(--border); color: var(--accent); }
.editor-preparation { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; align-items: center; column-gap: 10px; padding: 8px 16px; border-bottom: 1px solid var(--border); background: var(--panel-2); }
.editor-preparation p { display: flex; flex-wrap: wrap; column-gap: 10px; align-items: baseline; }
.editor-preparation p span { color: var(--muted); font-size: var(--text-sm); }
.report-work-page { flex: 1; min-height: 0; display: flex; padding: 18px; overflow: auto; }
.publish-link { margin-left: auto; justify-content: center; }
.workspace-brand { display: grid; gap: 8px; padding: 16px; border-bottom: 1px solid var(--border); }
.workspace-brand h1 { font-size: var(--text-section); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.workspace-brand > span { font-size: var(--text-xs); color: var(--muted); }
.member-preview { display: grid; grid-template-columns: minmax(0,1fr) minmax(0,1fr); gap: 5px; }
.workspace-tabs { display: flex; gap: 4px; background: var(--panel-2); padding: 4px; }
.workspace-tabs button { border: 0; background: transparent; color: var(--muted); min-height: var(--control-compact); padding: 5px 10px; border-radius: var(--radius-sm); white-space: nowrap; font-size: var(--text-sm); }
.workspace-tabs .on, .outline-modules .on { background: var(--accent-soft); color: var(--accent); }
.canvas-toolbar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px 10px; padding-bottom: 8px; border-bottom: 1px solid var(--border); }
.canvas-tools { display: flex; flex-wrap: wrap; gap: 6px; }
.workspace-columns { display: grid; grid-template-columns: clamp(244px, 19.1vw, 300px) minmax(0, 1fr) clamp(280px, 23vw, 360px); flex: 1; min-height: 0; }
.workspace-columns.is-reading { grid-template-columns: minmax(0, 1fr); }
.is-reading .workspace-canvas { width: min(100%, 840px); margin-inline: auto; }
.workspace-left,.workspace-inspector { background: var(--panel); min-width: 0; min-height: 0; display: flex; flex-direction: column; overflow: hidden; }
.workspace-left { border-right: 1px solid var(--border); } .workspace-inspector { border-left: 1px solid var(--border); }
.workspace-tabs{border-bottom:1px solid var(--border);border-radius:0;justify-content:space-around;flex:none}
.workspace-tabs small{opacity:.65}
.outline-panel{display:flex;flex-direction:column;min-height:0;flex:1;padding:12px 8px;gap:12px}
.outline-list{flex:1;min-height:0;overflow:auto;padding:0 3px}
.outline-entry{border:1px solid transparent;border-radius:8px;margin-bottom:6px}
.outline-entry.selected{border-color:var(--accent);background:var(--bg)}
.outline-screen{width:100%;display:flex;gap:10px;align-items:center;background:none;border:0;color:inherit;text-align:left;padding:12px 10px;cursor:pointer}
.outline-screen strong{font-size:var(--text-sm);line-height:1.5;display:block}
.outline-screen small{display:block;font-size:var(--text-xs);color:var(--muted);margin-top:3px}
.outline-number{font-size:var(--text-xs);font-variant-numeric:tabular-nums;color:var(--muted);width:22px;flex:none}
.outline-modules{padding:0 6px 6px 10px;display:flex;flex-direction:column;gap:5px}
.outline-modules button{border:0;background:transparent;color:inherit;font-size:var(--text-sm);text-align:left;padding:8px;cursor:pointer;border-radius:4px}
.outline-menu { border-top: 1px solid var(--border); padding-top: 4px; }
.outline-menu summary { display: flex; align-items: center; gap: 5px; width: max-content; max-width: 100%; padding: 5px 8px; color: var(--muted); font-size: var(--text-xs); cursor: pointer; border-radius: 4px; }
.outline-menu summary:hover { background: var(--accent-soft); color: var(--accent); }
.outline-controls { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 3px; }
.outline-move{display:flex;align-items:center;gap:8px;font-size:var(--text-sm);color:var(--muted)}
.outline-move select{flex:1}
.outline-bottom{display:flex;justify-content:space-between;padding-top:8px;border-top:1px solid var(--border)}
.workspace-canvas{display:flex;flex-direction:column;min-height:0;min-width:0;padding:10px 12px}
.canvas-heading{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:8px 0}
.canvas-heading>div:first-child{display:flex;flex-direction:column;gap:5px;min-width:0}
.canvas-heading strong{font-size:var(--text-label);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.canvas-heading span,.canvas-footer span{font-size:var(--text-xs);color:var(--muted)}
.canvas-controls{display:flex;gap:5px;flex:none}
.workspace-canvas :deep(.pe-stage){flex:1;min-height:0}
.canvas-footer{display:flex;justify-content:space-between;align-items:center;gap:12px;padding-top:8px}
.canvas-footer span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-variant-numeric:tabular-nums}
.canvas-issues{padding:6px 0;font-size:var(--text-xs);color:var(--muted);overflow-wrap:anywhere}
.canvas-issues summary{cursor:pointer}
.canvas-issues ul{max-height:140px;overflow:auto;margin:6px 0 0;padding-left:22px}
.screen-nav { min-height: 36px; min-width: 92px; justify-content: center; font-weight: 650; }
.screen-nav:disabled { opacity: .36; }
.workspace-inspector :deep(.gear-panel){flex:1;min-height:0}
.inspector-title{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:14px 16px;border-bottom:1px solid var(--border);font-size:var(--text-label)}
.inspector-title > div { display: grid; gap: 3px; }
.inspector-title small { color: var(--muted); font-size: var(--text-xs); }
.inspector-empty{padding:20px;line-height:1.8;color:var(--muted)}
.workspace-message{margin:0;padding:10px 15px;background:var(--panel);font-size:12px;overflow-wrap:anywhere}
.insert-backdrop{position:fixed;inset:0;z-index:950;background:var(--veil);display:grid;place-items:center;padding:20px}
.insert-dialog,.rules-dialog{background:var(--panel);color:var(--fg);border-radius:var(--radius);box-shadow:var(--shadow);width:min(1040px,96vw);height:min(940px,94vh);overflow:hidden;display:flex;flex-direction:column}
.insert-dialog header,.rules-dialog header{padding:16px 24px;border-bottom:1px solid var(--border);display:flex;justify-content:space-between;align-items:center}
.insert-dialog h2{font-size:19px;margin:4px 0 0}
.insert-dialog small{color:var(--muted)}
.insert-body{display:grid;grid-template-columns:minmax(0,1fr) 296px;gap:0;min-height:0;flex:1}
.insert-preview{min-height:0;overflow:auto;padding:24px;display:flex;justify-content:center;background:var(--bg-soft)}
.insert-preview :deep(.theme-preview){flex:none;max-width:100%;width:390px}
.insert-options{display:flex;flex-direction:column;gap:18px;padding:24px;border-left:1px solid var(--border);overflow:auto}
.insert-options h3{margin:0;font-size:18px}
.insert-options label{display:flex;flex-direction:column;gap:8px;font-size:13px}
.insert-options p{color:var(--muted);font-size:12px;line-height:1.8}
.rules-dialog{padding-bottom:20px;height:auto;max-height:94vh;overflow:auto}
.rules-dialog :deep(.item-parameters){padding:20px}
.rules-dialog header{position:sticky;top:0;background:var(--panel);z-index:2}


</style>
