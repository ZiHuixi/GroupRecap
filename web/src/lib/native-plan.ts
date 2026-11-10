// Lossless bridge between the v5 plan contract and the existing editor's v4
// component model. The bridge is temporary UI plumbing: plans are persisted as
// v5 and every source is restored to {itemId, outputId} before writing.
import type { Plan as EditorPlan, PlanNode as EditorNode, PlanScreen, PlanSlot, ThemeCatalog } from '../types'
import type { GroupNode, InstanceConfig, ModuleNode, Plan as NativePlan, PlanNode as NativeNode } from '../types/plan'

const SOURCE_SEPARATOR = '::'

export function sourceKey(ref: { itemId: string; outputId: string }): string {
  return ref.itemId + SOURCE_SEPARATOR + ref.outputId
}

export function sourceRef(value: string): { itemId: string; outputId: string } {
  const at = value.indexOf(SOURCE_SEPARATOR)
  if (at < 0) return { itemId: value, outputId: 'main' }
  return { itemId: value.slice(0, at), outputId: value.slice(at + SOURCE_SEPARATOR.length) || 'main' }
}

function cleanObject(raw: unknown): Record<string, any> | undefined {
  return raw && typeof raw === 'object' && !Array.isArray(raw) ? { ...(raw as Record<string, any>) } : undefined
}

function editorInstance(raw: InstanceConfig): Record<string, any> {
  const out: Record<string, any> = {}
  if (typeof raw.id === 'string' && raw.id) out.id = raw.id
  if (raw.source && typeof raw.source === 'object') out.source = sourceKey(raw.source)
  if (raw.ops && typeof raw.ops === 'object') out.data = { ...raw.ops }
  if (raw.options && typeof raw.options === 'object') out.options = { ...raw.options }
  if (typeof raw.span === 'string' && raw.span) out.tier = raw.span
  if (raw.hidden === true) out.hidden = true
  return out
}

function editorNode(raw: NativeNode): EditorNode | null {
  if (!raw || typeof raw !== 'object') return null
  if ('group' in raw || ('items' in raw && !('module' in raw))) {
    const group = raw as GroupNode
    return {
      ...(group.id ? { id: group.id } : {}),
      ...(group.group ? { group: group.group } : {}),
      items: (group.items || []).map(editorNode).filter((row): row is EditorNode => !!row),
      ...(group.motion ? { motion: group.motion } : {})
    } as EditorNode
  }
  const node = raw as ModuleNode
  if (node.contents) {
    const entries = Object.entries(node.contents).filter(([, child]) => child && child.module)
    const screen: PlanScreen = {
      tier: (node.span === 'half' || node.span === 'third' ? node.span : 'full'),
      id: node.id,
      background: (node as any).slotModule || node.module,
      modules: entries.map(([slot, child]) => ({
        ...editorInstance(child),
        module: child.module,
        slot
      })) as PlanSlot[],
      ...(node.options ? { options: { ...node.options } } : {}),
      ...(node.ops ? { data: { ...node.ops } } : {})
    }
    ;(screen as any).slotNames = entries.map(([slot]) => slot)
    return screen as EditorNode
  }
  const screen: PlanScreen = {
    tier: (node.span === 'half' || node.span === 'third' ? node.span : 'full'),
    id: node.id,
    module: node.module,
    ...editorInstance(node),
    ...(node.options ? { options: { ...node.options } } : {})
  }
  return screen as EditorNode
}

/** Convert a stored v5 plan into the shape consumed by the current editor. */
export function toEditorPlan(raw: NativePlan | null | undefined, template = ''): EditorPlan {
  if (!raw) return { version: 4, theme: template, mode: 'default', overrides: {} }
  const overrides: Record<string, any> = {}
  for (const [id, value] of Object.entries(raw.overrides || {})) {
    if (!value || typeof value !== 'object') continue
    const patch: Record<string, any> = {}
    if (value.source) patch.source = sourceKey(value.source)
    if (value.ops && Object.keys(value.ops).length) patch.data = { ...value.ops }
    if (value.options && Object.keys(value.options).length) patch.options = { ...value.options }
    if (value.hidden === true) patch.hidden = true
    if (Object.keys(patch).length) overrides[id] = patch
  }
  const plan: EditorPlan = {
    version: 4,
    theme: raw.template || template,
    mode: raw.mode === 'custom' ? 'custom' : 'default',
    overrides
  }
  if (plan.mode === 'custom') {
    plan.items = (raw.nodes || []).map(editorNode).filter((row): row is EditorNode => !!row)
  }
  return plan
}

function nativeInstance(raw: Record<string, any>): InstanceConfig {
  const out: InstanceConfig = {}
  if (typeof raw.id === 'string' && raw.id) out.id = raw.id
  if (typeof raw.source === 'string' && raw.source) out.source = sourceRef(raw.source)
  const ops = cleanObject(raw.data ?? raw.ops)
  if (ops) out.ops = ops
  const options = cleanObject(raw.options)
  if (options) out.options = options
  if (typeof raw.tier === 'string') out.span = raw.tier
  else if (typeof raw.span === 'string') out.span = raw.span
  if (raw.hidden === true) out.hidden = true
  return out
}

function nativeNode(raw: EditorNode, catalog?: ThemeCatalog | null): NativeNode | null {
  const node = raw as Record<string, any>
  const children = Array.isArray(node.items) ? node.items : []
  if (node.group || (children.length && !node.module)) {
    const out: GroupNode = {
      group: String(node.group || ''),
      items: children.map((child: EditorNode) => nativeNode(child, catalog)).filter((row: NativeNode | null): row is NativeNode => !!row)
    }
    if (typeof node.id === 'string' && node.id) out.id = node.id
    if (node.motion && typeof node.motion === 'object') out.motion = node.motion
    return out
  }
  if (Array.isArray(node.modules)) {
    const declared = catalog?.slotModules.find((row) => row.id === node.background)?.slots || []
    const names = Array.isArray(node.slotNames) && node.slotNames.length ? node.slotNames as string[] : declared
    const contents: Record<string, ModuleNode> = {}
    node.modules.forEach((entry: unknown, index: number) => {
      if (typeof entry === 'string') entry = { module: entry }
      if (!entry || typeof entry !== 'object') return
      const row = entry as Record<string, any>
      if (!row.module) return
      const name = names[index] || String(row.slot || `slot-${index + 1}`)
      contents[name] = { ...nativeInstance(row), module: String(row.module) } as ModuleNode
    })
    return {
      ...(typeof node.id === 'string' && node.id ? { id: node.id } : {}),
      module: '',
      span: node.tier || 'half',
      slotModule: String(node.background || ''),
      contents,
      ...(node.options && typeof node.options === 'object' ? { options: { ...node.options } } : {}),
      ...(node.data && typeof node.data === 'object' ? { ops: { ...node.data } } : {})
    } as ModuleNode
  }
  if (!node.module) return null
  return {
    ...nativeInstance(node),
    module: String(node.module),
    span: node.tier || node.span || 'full'
  } as ModuleNode
}

/** Restore the persisted v5 shape before saving or recalculating a preview. */
export function toNativePlan(plan: EditorPlan, template = '', catalog?: ThemeCatalog | null): NativePlan {
  const overrides: Record<string, InstanceConfig> = {}
  for (const [id, raw] of Object.entries(plan.overrides || {})) {
    if (!raw || typeof raw !== 'object') continue
    const value = raw as Record<string, any>
    const patch: InstanceConfig = {}
    if (typeof value.source === 'string' && value.source) patch.source = sourceRef(value.source)
    if (value.data && typeof value.data === 'object') patch.ops = { ...value.data }
    if (value.options && typeof value.options === 'object') patch.options = { ...value.options }
    if (value.hidden === true) patch.hidden = true
    overrides[id] = patch
  }
  const native: NativePlan = {
    version: 5,
    template: plan.theme || template,
    mode: plan.mode === 'custom' ? 'custom' : 'default',
    overrides
  }
  if (native.mode === 'custom') {
    native.nodes = (plan.items || []).map((node) => nativeNode(node, catalog)).filter((row): row is NativeNode => !!row)
  }
  return native
}
