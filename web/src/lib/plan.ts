// 取舍（plan）的前端纯函数层：建 plan、裁 plan、在本地镜像后端 apply_plan 做实时预览。
// 后端契约在 app/render/plans.py，这里的三条铁律与它一致：
// ① plan 只存覆写字段（没改的榜不进 plan）；
// ② 值级只有 name 与 display，value 永远不许碰；
// ③ items 型四榜（接龙 / 复读 / 梗 / 单文件最大）v1 只支持榜级。

import type { BoardEntry, BoardView, Plan, PlanBoard, PlanCell } from '../types'

/** 「记住上次选择」的本地键：按 board key 匹配，新榜默认勾上。 */
export const REMEMBER_KEY = 'qqreport.plan.last.v1'

export interface Remembered {
  keys: string[]
  boards: PlanBoard[]
}

/** 一行的 plan 地址：sender_key → uin → name，与后端 _row_key 同一条退化链。 */
export function rowKey(row: BoardEntry): string {
  const fields = [row.sender_key, row.uin, row.name]
  for (const value of fields) {
    if (typeof value === 'string' && value) return value
  }
  return ''
}

/** 空 plan = 全量，等价于不做任何取舍。 */
export function emptyPlan(): Plan {
  return { version: 1, boards: [] }
}

function cloneCell(cell: PlanCell | undefined): PlanCell | undefined {
  if (!cell) return undefined
  const out: PlanCell = {}
  if (typeof cell.name === 'string') out.name = cell.name
  if (typeof cell.display === 'string') out.display = cell.display
  return out.name === undefined && out.display === undefined ? undefined : out
}

/** 一个榜的 spec 是否什么都没覆写（这种空壳不该进 plan）。 */
export function isBlankSpec(spec: PlanBoard | undefined): boolean {
  if (!spec) return true
  if (spec.on === false) return false
  if (typeof spec.order === 'number') return false
  if (spec.title) return false
  if (spec.unit) return false
  if (spec.drop && spec.drop.length) return false
  if (spec.pin && spec.pin.length) return false
  if (spec.cells && Object.keys(spec.cells).length) return false
  return true
}

/** 把界面上的一份状态拼成 plan。keys 是用户排定后的榜顺序。 */
export function buildPlan(keys: string[], defaultKeys: string[], specs: Record<string, PlanBoard>): Plan {
  const moved = keys.some((key, index) => key !== defaultKeys[index])
  const boards: PlanBoard[] = []
  for (let index = 0; index < keys.length; index += 1) {
    const key = keys[index]
    const spec = specs[key]
    if (!moved && isBlankSpec(spec)) continue
    const out: PlanBoard = { key }
    if (moved) out.order = index + 1
    if (spec?.on === false) out.on = false
    if (spec?.title) out.title = spec.title
    if (spec?.unit) out.unit = spec.unit
    if (spec?.drop && spec.drop.length) out.drop = [...spec.drop]
    if (spec?.pin && spec.pin.length) out.pin = [...spec.pin]
    if (spec?.cells) {
      const cells: Record<string, PlanCell> = {}
      for (const [rowKeyValue, cell] of Object.entries(spec.cells)) {
        const cleaned = cloneCell(cell)
        if (cleaned) cells[rowKeyValue] = cleaned
      }
      if (Object.keys(cells).length) out.cells = cells
    }
    if (out.on === undefined && !out.order && !out.title && !out.unit && !out.drop && !out.pin && !out.cells) {
      continue
    }
    boards.push(out)
  }
  return { version: 1, boards }
}

/** plan 是不是「什么都没改」——是的话直接存 null（后端会删掉旧 plan，回到全量）。 */
export function isFullPlan(plan: Plan): boolean {
  return !plan.boards.length
}

/* ------------------------------------------------------------------ 本地预览 */
// 与后端 apply_plan 逐条对齐：关榜 → 重排 → 标题/单位 → 删行 → 置顶 → 改格 → 重编名次。
// 预览必须与导出结果一致，否则用户会看到「预览一套、导出另一套」。

function cleanText(value: unknown, limit: number): string {
  if (typeof value !== 'string') return ''
  const text = value.trim()
  if (!text) return ''
  return text.length > limit ? text.slice(0, limit) : text
}

/** 按 plan 折叠成预览用的榜列表（纯函数，不改入参）。 */
export function applyPlanView(boards: BoardView[], plan: Plan | null): BoardView[] {
  if (!plan || !plan.boards.length) return boards
  const specByKey = new Map<string, PlanBoard>()
  for (const spec of plan.boards) {
    if (spec && typeof spec.key === 'string' && spec.key) specByKey.set(spec.key, spec)
  }
  if (!specByKey.size) return boards

  const out: BoardView[] = []
  for (const board of boards) {
    const spec = specByKey.get(board.key)
    if (spec && spec.on === false) continue
    out.push(spec ? applyBoardView(board, spec) : board)
  }

  //: plan 里的 order 只对「显式排过序的榜」有效；没进 plan 的榜按候选包顺序跟在后面。
  const weighted: { board: BoardView; order: number }[] = []
  const tail: BoardView[] = []
  for (const board of out) {
    const spec = specByKey.get(board.key)
    const order = spec && typeof spec.order === 'number' ? spec.order : null
    if (order === null) tail.push(board)
    else weighted.push({ board, order })
  }
  if (!weighted.length) return out
  weighted.sort((a, b) => a.order - b.order)
  return [...weighted.map((item) => item.board), ...tail]
}

function applyBoardView(board: BoardView, spec: PlanBoard): BoardView {
  const out: BoardView = { ...board }
  const title = cleanText(spec.title, 60)
  if (title) out.title = title
  const unit = cleanText(spec.unit, 60)
  if (unit) out.unit = unit

  const entries = board.entries
  if (!entries.length) return out

  const drop = new Set((spec.drop ?? []).filter((key) => typeof key === 'string' && key))
  const pin = (spec.pin ?? []).filter((key) => typeof key === 'string' && key)
  const cells = spec.cells ?? {}

  let rows = entries.filter((row) => {
    const key = rowKey(row)
    return !(key && drop.has(key))
  })

  if (pin.length) {
    const weight = new Map<string, number>()
    for (let index = 0; index < pin.length; index += 1) {
      if (!weight.has(pin[index])) weight.set(pin[index], index)
    }
    const head = rows.filter((row) => weight.has(rowKey(row)))
    const rest = rows.filter((row) => !weight.has(rowKey(row)))
    head.sort((a, b) => (weight.get(rowKey(a)) ?? 0) - (weight.get(rowKey(b)) ?? 0))
    rows = [...head, ...rest]
  }

  if (Object.keys(cells).length) {
    rows = rows.map((row) => {
      const cell = cells[rowKey(row)]
      if (!cell) return row
      const merged: BoardEntry = { ...row }
      if (typeof cell.name === 'string') merged.name = cell.name
      if (typeof cell.display === 'string') merged.display = cell.display
      return merged
    })
  }

  out.entries = rows.map((row, index) => ({ ...row, rank: index + 1 }))
  return out
}

/* ------------------------------------------------------- 记住上次选择（localStorage） */

export function loadRemembered(): Remembered | null {
  try {
    const raw = localStorage.getItem(REMEMBER_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Remembered
    if (!parsed || !Array.isArray(parsed.boards)) return null
    return {
      keys: Array.isArray(parsed.keys) ? parsed.keys.filter((key) => typeof key === 'string' && key) : [],
      boards: parsed.boards.filter((spec) => spec && typeof spec.key === 'string' && spec.key)
    }
  } catch {
    return null
  }
}

export function saveRemembered(plan: Plan, keys: string[]): void {
  try {
    localStorage.setItem(REMEMBER_KEY, JSON.stringify({ keys, boards: plan.boards }))
  } catch {
    /* 隐私模式 / 配额满：忽略，不影响使用 */
  }
}

export function clearRemembered(): void {
  try {
    localStorage.removeItem(REMEMBER_KEY)
  } catch {
    /* 同上 */
  }
}

/**
 * 把上次的选择套到这一轮的候选榜上：顺序沿用上次（只在两边都有的部分），
 * 本次新出现的榜按推荐顺序追加在后面并默认勾上。
 */
export function mergeRemembered(
  defaultKeys: string[],
  remembered: Remembered | null
): { keys: string[]; specs: Record<string, PlanBoard> } {
  if (!remembered) return { keys: [...defaultKeys], specs: {} }
  const known = new Set(defaultKeys)
  const keys = remembered.keys.filter((key) => known.has(key))
  for (const key of defaultKeys) {
    if (!keys.includes(key)) keys.push(key)
  }
  const specs: Record<string, PlanBoard> = {}
  for (const spec of remembered.boards) {
    if (!known.has(spec.key)) continue
    if (spec.on === false || spec.title || spec.unit) {
      specs[spec.key] = {
        key: spec.key,
        on: spec.on,
        title: spec.title,
        unit: spec.unit
      }
    }
  }
  return { keys, specs }
}
