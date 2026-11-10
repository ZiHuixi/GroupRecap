// 参数控件的显示值换算；依赖与重算由后端负责。
import type { ParamSpec } from '../types'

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

/** 字符串数组控件：一行一个 / 逗号分隔都收。 */
export function parseStrings(text: string): string[] {
  return text
    .split(/[\n,，、]+/)
    .map((item) => item.trim())
    .filter((item) => item.length > 0)
}
