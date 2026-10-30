// 参数注册表的本地镜像（§1.6 参数全开放）。
// 契约在 app/core/params.py：每个参数自带 layer，改了它就要重跑那几层。
// 这里只复刻三件界面要用的事：脏层展开、代价估算、显示值换算 —— 判定仍然只由后端做。
//
// 铁律：前端不发明「哪个参数影响什么」，一切以注册表给的 layer 为准。

import type { ParamLayer, ParamSpec } from '../types'

/** 层顺序即依赖顺序（与 params.LAYER_KEYS 一致）。展开后按这个顺序返回。 */
export const LAYER_ORDER = [
  'l1', 'mining', 'finalize', 'stats', 'emoji', 'memes1', 'memes2', 'chains', 'wordpairs', 'avatars', 'render'
] as const

/** 拖着调的参数（代价低于这个就当「松手就跑」，不弹按钮）。 */
export const INSTANT_SECONDS = 0.2

/**
 * 脏层 -> 实际要跑的层。与 params.expand() 逐条对应：
 * l1 脏了等于全跑；mining 脏了要补 finalize；memes1 脏了要补 memes2；非空就补 render。
 */
export function expandLayers(dirty: Iterable<string>): string[] {
  const wanted = new Set<string>()
  for (const key of dirty) if (key) wanted.add(key)
  if (wanted.size === 0) return []
  if (wanted.has('l1')) {
    return [...LAYER_ORDER]
  }
  if (wanted.has('mining')) wanted.add('finalize')
  if (wanted.has('memes1')) wanted.add('memes2')
  wanted.add('render')
  return LAYER_ORDER.filter((key) => wanted.has(key))
}

/** 参数键 -> 要重跑的层。 */
export function layersFor(keys: Iterable<string>, specs: Map<string, ParamSpec>): string[] {
  const dirty = new Set<string>()
  for (const key of keys) {
    const spec = specs.get(key)
    if (spec && !spec.derived) dirty.add(spec.layer)
  }
  return expandLayers(dirty)
}

/** 这些层大约要跑几秒（LAYER_COST 是实测出来的常数，不是猜的）。 */
export function estimateSeconds(layers: string[], costs: Map<string, number>): number {
  let total = 0
  for (const key of layers) total += costs.get(key) ?? 0
  return Math.round(total * 100) / 100
}

/** 两份参数之间真正变了的键（顺序按注册表顺序，界面显示更稳）。 */
export function changedKeys(
  before: Record<string, unknown>,
  after: Record<string, unknown>,
  order: string[]
): string[] {
  return order.filter((key) => !sameValue(before[key], after[key]))
}

export function sameValue(a: unknown, b: unknown): boolean {
  if (Array.isArray(a) || Array.isArray(b)) {
    const left = Array.isArray(a) ? a : []
    const right = Array.isArray(b) ? b : []
    if (left.length !== right.length) return false
    return left.every((item, index) => String(item) === String(right[index]))
  }
  if (typeof a === 'number' || typeof b === 'number') {
    return Number(a ?? 0) === Number(b ?? 0)
  }
  return (a ?? '') === (b ?? '')
}

/** 界面显示值：原值 / scale（接龙窗口存 7200 秒，界面显示 2 小时）。 */
export function toDisplay(spec: ParamSpec, raw: unknown): number {
  const scale = spec.scale || 1
  const value = Number(raw ?? spec.default ?? 0)
  if (!Number.isFinite(value)) return 0
  const scaled = value / scale
  //: 60 秒一格的滑杆不需要 0.33333 这种精度
  return Math.round(scaled * 1000) / 1000
}

/** 显示值 -> 提交值（乘回 scale，并且夹回 min/max）。 */
export function fromDisplay(spec: ParamSpec, shown: number): number {
  const scale = spec.scale || 1
  let value = shown * scale
  if (spec.min !== undefined) value = Math.max(spec.min, value)
  if (spec.max !== undefined) value = Math.min(spec.max, value)
  return spec.kind === 'int' ? Math.round(value) : Math.round(value * 1000) / 1000
}

/** 一条参数的默认值（后端给的，不是前端硬编码的）。 */
export function defaultValue(spec: ParamSpec): unknown {
  return spec.default === undefined ? (spec.kind === 'strings' ? [] : spec.kind === 'bool' ? false : '') : spec.default
}

/** 层的中文说明，后端没给就退回 key。 */
export function layerLabel(key: string, layers: ParamLayer[]): string {
  return layers.find((item) => item.key === key)?.label ?? key
}

/** 「这次会重跑：L1 → L5（约 10 秒）」里那半句。 */
export function describeLayers(layers: string[], catalog: ParamLayer[]): string {
  if (!layers.length) return '不用重跑'
  const labels = layers.map((key) => layerLabel(key, catalog))
  const head = labels.length <= 3 ? labels.join(' → ') : labels[0] + ' → … → ' + labels[labels.length - 1]
  return head
}

/** 人话代价：0.3 秒 / 1.9 秒 / 15 秒。 */
export function secondsText(seconds: number): string {
  if (!seconds) return ''
  if (seconds < 1) return seconds.toFixed(1) + ' 秒'
  if (seconds < 60) return Math.round(seconds) + ' 秒'
  return (seconds / 60).toFixed(1) + ' 分钟'
}

/** 字符串数组控件：一行一个 / 逗号分隔都收。 */
export function parseStrings(text: string): string[] {
  return text
    .split(/[\n,，、]+/)
    .map((item) => item.trim())
    .filter((item) => item.length > 0)
}
