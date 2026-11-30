// 版式（plan）的前端纯函数层。后端契约在 app/compose/expand.py。
//
// 这一层只做「内存里的版式树怎么改」，不做请求、不碰 DOM、不认识任何具体模块 id。
// 组件拿它改完直接 PUT /api/plans/{id} 存盘、POST /api/analysis/{id}/scene 要新屏树。
//
// 三种编辑目标，改动落在三处（§5.3）：
//   default 模式 —— 只写 overrides（按实例 id 定位），结构不动，所以能继续吃主题升级
//   结构操作（插屏 / 删屏 / 拖排序）—— 把当前屏树**物化**成 custom 的一整棵树
//   custom 模式 —— 直接改 items
//
// 物化（materialize）是这个文件里最要紧的一件事：用户只是在中间插了一屏，
// 但 plan 一旦切到 custom 就必须自带整棵树，所以要先从屏树反推出一棵等价的树。
// 反推能做到「结构等价」：后端压平屏树时会把分段 id 与 groupBoundary 一起带出来，
// 所以这里按分段精确归组，不与相邻的别的段混在一起。

import type {
  LayoutScene,
  MotionSpec,
  Plan,
  PlanGroup,
  PlanNode,
  PlanOps,
  PlanOverride,
  PlanScreen,
  PlanSlot
} from '../types'

/** 与后端对齐的上限（layout.py 的 MAX_SCENES / MAX_DEPTH / MAX_SLOT_MODULES）。 */
export const MAX_SCENES = 120
export const MAX_DEPTH = 3
export const MAX_SLOT_MODULES = 4

/** 各档位的槽数（layout.py 的 SLOTS）。 */
export const SLOTS: Record<string, number> = { full: 1, half: 2, third: 3 }

/** 空 plan 的规范形状（layout.py 的 normalize_plan 对空输入给的就是这个）。 */
export function emptyPlan(theme = ''): Plan {
  return { theme, mode: 'default', overrides: {} }
}

/** 值级操作是不是空的（等价于「这一处没改过」）。 */
export function isBlankOps(ops: PlanOps | undefined | null): boolean {
  if (!ops || typeof ops !== 'object') return true
  if (typeof ops.unit === 'string' && ops.unit) return false
  if (typeof ops.note === 'string' && ops.note) return false
  if (typeof ops.limit === 'number' && Number.isFinite(ops.limit)) return false
  if (Array.isArray(ops.drop) && ops.drop.length) return false
  if (ops.inputDrops && Object.keys(ops.inputDrops).length) return false
  if (ops.rename && Object.keys(ops.rename).length) return false
  return true
}

/**
 * 这一屏是不是「什么都没改」—— overrides 里有它但两个字段都空，就该删掉这条。
 * 齿轮面板回写 overrides 前用它判「这一处到底有没有被动过」。
 */
export function isBlankSpec(spec: unknown): boolean {
  if (!spec || typeof spec !== 'object') return true
  const raw = spec as Record<string, unknown>
  const data = raw.data as PlanOps | undefined
  const options = raw.options as Record<string, unknown> | undefined
  const hasCase = typeof raw.source === 'string' && !!raw.source
  const hasData = !isBlankOps(data)
  const hasOptions = !!options && Object.keys(options).length > 0
  return !hasCase && !hasData && !hasOptions && raw.hidden !== true
}

/* ------------------------------------------------------------ plan 归一 */

/** 把任意来源的 plan 收成前端能安全操作的样子。后端还会再收一遍，这里是防御。 */
export function normalizePlan(raw: unknown, theme = ''): Plan {
  const o = raw && typeof raw === 'object' ? (raw as Record<string, any>) : {}
  const mode = o.mode === 'custom' ? 'custom' : 'default'
  const plan: Plan = {
    theme: typeof o.theme === 'string' && o.theme ? o.theme : theme,
    mode,
    overrides: {}
  }
  if (o.personal) plan.personal = normalizePlan(o.personal, plan.theme)
  const ov = o.overrides
  if (ov && typeof ov === 'object' && !Array.isArray(ov)) {
    for (const key of Object.keys(ov)) {
      const entry = ov[key]
      if (!entry || typeof entry !== 'object') continue
      const out: PlanOverride = {}
      if (typeof entry.source === 'string' && entry.source) out.source = entry.source
      const data = (entry as any).data
      if (data && typeof data === 'object') out.data = { ...data } as PlanOps
      const options = (entry as any).options
      if (options && typeof options === 'object' && !Array.isArray(options)) {
        out.options = { ...options }
      }
      if ((entry as any).hidden === true) out.hidden = true
      if (out.source || out.data || out.options || out.hidden) plan.overrides![key] = out
    }
  }
  if (mode === 'custom' && Array.isArray(o.items)) {
    plan.items = o.items.map(cleanNode).filter((x): x is PlanNode => !!x).slice(0, MAX_SCENES)
  }
  return plan
}

/** 递归裁一个节点，认不出的丢掉。与 layout.py 的 _clean_plan_item 同一条边界。 */
function cleanNode(raw: unknown): PlanNode | null {
  if (!raw || typeof raw !== 'object') return null
  const o = raw as Record<string, any>
  const group = typeof o.group === 'string' ? o.group : ''
  const rawItems = Array.isArray(o.items) ? o.items : []
  //: 判定只看形状：有 items 的就是分段（可以是匿名分段，group 留空）。
  if (group || Array.isArray(o.items)) {
    const items = rawItems.map(cleanNode).filter((x: any): x is PlanNode => !!x)
    const node: PlanGroup = {}
    if (typeof o.id === 'string') node.id = o.id
    if (group) node.group = group
    if (Array.isArray(o.items)) node.items = items
    const motion = cleanMotion(o.motion)
    if (motion) node.motion = motion
    return node
  }
  return cleanScreen(o)
}

/** 裁一份动效规格：字符串简写收成 { name }，认不出返回 null。 */
function cleanMotion(raw: unknown): MotionSpec | null {
  if (typeof raw === 'string') {
    const name = raw.trim()
    return name ? { name } : null
  }
  if (!raw || typeof raw !== 'object') return null
  const o = raw as Record<string, any>
  const name = typeof o.name === 'string' ? o.name.trim() : ''
  const sequence = Array.isArray(o.sequence)
    ? o.sequence.filter((x: any): x is string => typeof x === 'string' && !!x.trim())
    : []
  const params = o.params && typeof o.params === 'object' && !Array.isArray(o.params) ? { ...o.params } : {}
  if (!name && !sequence.length && !Object.keys(params).length) return null
  const out: MotionSpec = { name }
  if (sequence.length) out.sequence = sequence
  if (Object.keys(params).length) out.params = params
  return out
}

/** 裁一屏。 */
function cleanScreen(raw: Record<string, any>): PlanScreen | null {
  const tier = raw.tier === 'full' || raw.tier === 'half' || raw.tier === 'third' ? raw.tier : (raw.module ? 'full' : (raw.modules?.length === 3 ? 'third' : 'half'))
  const out: PlanScreen = { tier: tier as PlanScreen['tier'] }
  if (typeof raw.id === 'string' && raw.id) out.id = raw.id
  if (tier === 'full') {
    out.module = typeof raw.module === 'string' ? raw.module : ''
    if (typeof raw.source === 'string' && raw.source) out.source = raw.source
  } else {
    if (typeof raw.background === 'string' && raw.background) out.background = raw.background
    const slots: PlanSlot[] = []
    if (Array.isArray(raw.modules)) {
      for (const entry of raw.modules) {
        if (!entry || typeof entry !== 'object') continue
        const slot: PlanSlot = { module: String((entry as any).module || '') }
        if (typeof (entry as any).source === 'string' && (entry as any).source) {
          slot.source = (entry as any).source
        }
        if ((entry as any).data && typeof (entry as any).data === 'object') {
          slot.data = { ...(entry as any).data } as PlanOps
        }
        if ((entry as any).options && typeof (entry as any).options === 'object') {
          slot.options = { ...(entry as any).options }
        }
        if ((entry as any).hidden === true) slot.hidden = true
        slots.push(slot)
      }
    }
    out.modules = slots.slice(0, MAX_SLOT_MODULES)
  }
  if (raw.data && typeof raw.data === 'object') out.data = { ...raw.data } as PlanOps
  if (raw.options && typeof raw.options === 'object') out.options = { ...raw.options }
  if (raw.hidden === true) (out as any).hidden = true
  return out
}

/* ------------------------------------------------------- overrides 编辑 */

/**
 * 改 default 模式里某一处实例的改动，返回**新** plan（不原地改）。
 *
 * instanceId 是后端给的实例 id：单模块屏就是屏 id，多模块屏是「屏id.槽号」。
 * 改动为空时把这条删掉 —— overrides 里留一条空的会让主题升级时的
 * 「失效 override 提示」多出噪音。
 */
export function setOverride(plan: Plan, instanceId: string, patch: {
  source?: string
  data?: PlanOps
  options?: Record<string, unknown>
}): Plan {
  const next: Plan = {
    ...plan,
    overrides: { ...(plan.overrides || {}) }
  }
  const id = instanceId.trim()
  if (!id) return next
  const current = next.overrides![id] || {}
  const merged: PlanOverride = { ...current }
  // source 单独一支：传空串表示「回到主题自己挑的那一项」，把这条删掉。
  if (patch.source !== undefined) {
    const source = patch.source.trim()
    if (source) merged.source = source
    else delete merged.source
  }
  if (patch.data !== undefined) {
    if (isBlankOps(patch.data)) delete merged.data
    else merged.data = patch.data
  }
  if (patch.options !== undefined) {
    const options = sanitizeOptions(patch.options)
    if (Object.keys(options).length) merged.options = options
    else delete merged.options
  }
  if (isBlankSpec(merged)) delete next.overrides![id]
  else next.overrides![id] = merged
  return next
}

/** 空字符串可用来清除有默认文案的模板选项。 */
export function sanitizeOptions(raw: Record<string, unknown> | undefined): Record<string, unknown> {
  const out: Record<string, unknown> = {}
  if (!raw || typeof raw !== 'object') return out
  for (const key of Object.keys(raw)) {
    const value = raw[key]
    if (value === undefined || value === null) continue
    out[key] = value
  }
  return out
}

/** 合并值级操作：用户的改动盖在主题给的默认值上（rename 做浅合并，与后端一致）。 */
export function mergeOps(base: PlanOps | undefined, patch: PlanOps | undefined): PlanOps {
  const merged: PlanOps = { ...(base || {}) }
  if (!patch) return merged
  for (const key of Object.keys(patch) as (keyof PlanOps)[]) {
    const value = patch[key]
    if (key === 'rename' && value && merged.rename) {
      merged.rename = { ...merged.rename, ...(value as Record<string, Record<string, string>>) }
      continue
    }
    ;(merged as any)[key] = value
  }
  return merged
}

/* ---------------------------------------------------- 屏树 -> custom 树 */

/** 物化时的一屏：屏级数据 + 它来自哪一屏（用于找同段）。 */
export interface FlatScreen {
  id: string
  tier: 'full' | 'half' | 'third'
  motion: MotionSpec
  screen: PlanScreen
}

/**
 * 把**后端解出来的屏树**反推成 custom 模式的 items。
 *
 * 分段信息在屏树里已经压平（layout.py 的 _flatten），但每屏都带回了 group 与
 * groupBoundary，所以这里能精确还原：遇到 groupBoundary === 'start'（或 'cut'）
 * 就开新段，'inside'/'end' 继续当前段。
 *
 * 段落一律写成**分段节点**，哪怕只有一屏也不退化成裸屏 —— 裸屏会退回默认动效，
 * 而这一段原本可能有自己的动效。引用清单里真实存在的段名时只写 `group`（动效
 * 跟随主题），用户改过动效的分段才把 `motion` 一并写下来。
 *
 * 内容是**内联**在每屏上的（data / options 直接写进屏里），不是 overrides：
 * custom 模式没有 overrides 的位置，改动必须内联，否则一物化就丢。
 */
export function materialize(scenes: LayoutScene[]): PlanNode[] {
  if (!scenes.length) return []
  const nodes: PlanNode[] = []
  let buffer: FlatScreen[] = []
  let key = ''

  const flush = () => {
    if (!buffer.length) return
    const prefix = buffer[0].id.includes('/') ? buffer[0].id.slice(0, buffer[0].id.lastIndexOf('/')) : ''
    const node: PlanGroup = { id: prefix, items: buffer.map((x) => ({
      ...x.screen, id: prefix ? x.id.slice(prefix.length + 1) : x.id
    })) }
    //: 段名照后端给的写回去，绝不伪造（旧代码会造 `custom-<屏id>` 假名）。
    //: 分段的动效归主题所有：只有用户在编辑器里改过某一段的动效时才写 `motion`，
    //: 否则写死名字会让主题以后调整默认动效时这份版式不跟着变。
    if (key) node.group = key
    nodes.push(node)
    buffer = []
  }

  for (const scene of scenes) {
    const opens =
      !buffer.length || scene.groupBoundary === 'start' || scene.groupBoundary === 'cut'
    if (opens) {
      flush()
      key = scene.group
    }
    buffer.push({
      id: scene.id,
      tier: scene.tier,
      motion: scene.motion,
      screen: screenFromScene(scene)
    })
  }
  flush()
  return nodes
}

/** 一屏的屏树 -> plan 里的那一屏（改动内联）。 */
export function screenFromScene(scene: LayoutScene): PlanScreen {
  const out: PlanScreen = { tier: scene.tier, id: scene.id }
  if (scene.tier === 'full') {
    const only = scene.modules[0]
    out.module = only ? only.module : ''
    if (only && only.source) out.source = only.source
    if (only?.options) out.options = { ...only.options }
    if (only && !isBlankOps(only.ops)) out.data = { ...only.ops }
    return out
  }
  out.background = scene.background ? scene.background.module : ''
  if (scene.background?.options) out.options = { ...scene.background.options }
  out.modules = scene.modules.map((inst) => {
    const slot: PlanSlot = { module: inst.module }
    if (inst.source) slot.source = inst.source
    if (inst.options) slot.options = { ...inst.options }
    if (!isBlankOps(inst.ops)) slot.data = { ...inst.ops }
    return slot
  })
  return out
}

/**
 * 把当前 plan 变成 custom 模式的一棵完整树，供结构操作修改。
 *
 * **已经是 custom 就直接返回它的副本**，不再从屏树反推 —— 用户排的分组顺序
 * 比反推出来的更可信，来回物化会把它们揉掉。
 */
export function toCustom(plan: Plan, scenes: LayoutScene[]): Plan {
  if (plan.mode === 'custom' && Array.isArray(plan.items)) {
    return { ...plan, mode: 'custom', items: plan.items.map(cloneNode) }
  }
  return {
    theme: plan.theme || '',
    mode: 'custom',
    items: materialize(scenes)
  }
}

/** Materialized sections have an explicit items list, including anonymous sections. */
export function isGroupNode(node: PlanNode): node is PlanGroup {
  return Array.isArray((node as PlanGroup).items)
}

function sceneCountInNodes(nodes: PlanNode[]): number {
  return nodes.reduce((count, node) => count + (
    isGroupNode(node) ? sceneCountInNodes(node.items ?? []) : 1
  ), 0)
}

/** Split around a flattened screen index while keeping each surviving group fragment intact. */
export function splitNodesAtScene(nodes: PlanNode[], index: number): [PlanNode[], PlanNode[]] {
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
    if (rightItems.length) {
      // Both fragments are siblings. Keep the first address and give the second its own.
      after.push({ ...node, id: 'section-' + crypto.randomUUID(), items: rightItems })
    }
    after.push(...nodes.slice(at + 1))
    return [before, after]
  }

  return [before, after]
}

/** 深拷一个节点（plan 是纯数据，JSON 往返足够）。 */
export function cloneNode(node: PlanNode): PlanNode {
  return JSON.parse(JSON.stringify(node)) as PlanNode
}
