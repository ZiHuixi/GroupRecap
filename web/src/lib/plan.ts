// 取舍（plan）的前端纯函数层：建 plan、裁 plan、在本地镜像后端 apply_plan 做实时预览。
// 后端契约在 app/render/plans.py + app/render/blocks.py（v2），三条铁律与它一致：
// ① plan 只存覆写字段（没改的项不进 plan）；
// ② 值级只有 name / label / display，value 永远不许碰；
// ③ plan 只有 blocks 一段（v1 的 boards 段已整体废弃）。

import type { BoardEntry, BoardView, Plan, PlanBlock, PlanBoard, PlanCell } from '../types'

/** 「记住上次选择」的本地键。 */
export const REMEMBER_KEY = 'qqreport.plan.last.v1'

/** 后端上限，前端逐字对齐（blocks.py 的 MAX_TITLE_CHARS 等）。 */
const MAX_TITLE_CHARS = 60
const MAX_CELL_CHARS = 120
const MAX_KEY_CHARS = 64

export interface Remembered {
  keys: string[]
  //: 项级开关与榜级覆写现在都在 blocks 里（v2 只有这一段）。老存档的 boards 段
  //: 读出来时会被并进 blocks，不丢用户的选择。
  blocks: PlanBlock[]
}

/**
 * 一行的 plan 地址：与后端 ROW_KEY_FIELDS 同一条退化链
 * （key → sender_key → uin → name → label → word → x）。
 * key 排在最前是因为 meme.* 的行拿 text 当 key、根本没有 name。
 */
export function rowKey(row: BoardEntry): string {
  const raw = row as unknown as Record<string, unknown>
  const fields = ['key', 'sender_key', 'uin', 'name', 'label', 'word', 'x']
  for (const field of fields) {
    const value = raw[field]
    if (typeof value === 'string' && value) return value
  }
  return ''
}

/** 空 plan = 全量，等价于不做任何取舍。空 plan 的规范形状是 {"version":2}。 */
export function emptyPlan(): Plan {
  return { version: 2 }
}

function cleanText(value: unknown, limit: number): string {
  if (typeof value !== 'string') return ''
  const text = value.trim()
  if (!text) return ''
  return text.length > limit ? text.slice(0, limit) : text
}

/** 去重后的字符串数组（后端 _string_list 同款：丢空值、去重、按上限截断）。 */
function stringList(value: unknown): string[] {
  if (!Array.isArray(value)) return []
  const out: string[] = []
  const seen = new Set<string>()
  for (const item of value) {
    if (typeof item !== 'string') continue
    const text = item.trim()
    if (!text || seen.has(text)) continue
    seen.add(text)
    out.push(text.length > MAX_KEY_CHARS ? text.slice(0, MAX_KEY_CHARS) : text)
  }
  return out
}

/** 值级覆写：只认 name / label / display 三个字段（value 不许碰）。 */
function cloneCell(cell: PlanCell | undefined): PlanCell | undefined {
  if (!cell) return undefined
  const out: PlanCell = {}
  const name = cleanText(cell.name, MAX_CELL_CHARS)
  const label = cleanText(cell.label, MAX_CELL_CHARS)
  const display = cleanText(cell.display, MAX_CELL_CHARS)
  if (name) out.name = name
  if (label) out.label = label
  if (display) out.display = display
  return out.name === undefined && out.label === undefined && out.display === undefined ? undefined : out
}

/** 一个项是否什么都没覆写（这种空壳不该进 plan）。 */
export function isBlankSpec(spec: PlanBoard | undefined): boolean {
  if (!spec) return true
  //: on 的**两个方向**都算改动：关掉一个默认开的项、打开一个默认关的项，
  //: 都得进 plan，否则「打开」会在存盘时被当成空壳丢掉。
  if (typeof spec.on === 'boolean') return false
  if (typeof spec.order === 'number') return false
  if (spec.title) return false
  if (spec.unit) return false
  if (spec.drop && spec.drop.length) return false
  if (spec.pin && spec.pin.length) return false
  if (spec.cells && Object.keys(spec.cells).length) return false
  return true
}

/**
 * 把界面上的一份状态拼成 plan v2。keys 是用户排定后的项顺序（榜单卡片顺序）。
 *
 * blocks 是项级开关（调用方只传「与 defaultOn 不同」的那些项，见 diffBlocks），
 * 它和榜级覆写落在同一张表里：同一个 key 若两边都表了态，榜级字段优先、on 取其一。
 * 空 plan 的规范形状是 {"version":2} —— **连 blocks 键都不写**，后端 normalize_plan
 * 与测试都拿它做等值断言。
 */
export function buildPlan(
  keys: string[],
  defaultKeys: string[],
  specs: Record<string, PlanBoard>,
  blocks?: PlanBlock[]
): Plan {
  const moved = keys.some((key, index) => key !== defaultKeys[index])
  const extra = new Map<string, PlanBlock>()
  for (const item of normalizeBlockList(blocks)) extra.set(item.key, item)

  const out: PlanBlock[] = []
  const seen = new Set<string>()
  for (let index = 0; index < keys.length; index += 1) {
    const key = keys[index]
    const spec = specs[key]
    const entry: PlanBlock = { key }
    if (moved) entry.order = index + 1
    const on = spec?.on ?? extra.get(key)?.on
    if (typeof on === 'boolean') entry.on = on
    const title = cleanText(spec?.title, MAX_TITLE_CHARS)
    if (title) entry.title = title
    const unit = cleanText(spec?.unit, MAX_TITLE_CHARS)
    if (unit) entry.unit = unit
    const drop = stringList(spec?.drop)
    if (drop.length) entry.drop = drop
    const pin = stringList(spec?.pin)
    if (pin.length) entry.pin = pin
    if (spec?.cells) {
      const cells: Record<string, PlanCell> = {}
      for (const [rowKeyValue, cell] of Object.entries(spec.cells)) {
        const cleaned = cloneCell(cell)
        if (cleaned) cells[rowKeyValue] = cleaned
      }
      if (Object.keys(cells).length) entry.cells = cells
    }
    seen.add(key)
    if (isBlankSpec(entry)) continue
    out.push(entry)
  }

  //: 没做成榜单卡片的分析项（dist / cloud / graph…）只有 on 这一种覆写，
  //: 它们不参与排序，跟在后面即可。
  for (const [key, item] of extra) {
    if (seen.has(key)) continue
    if (typeof item.on !== 'boolean') continue
    out.push({ key, on: item.on })
  }

  const plan: Plan = { version: 2 }
  if (out.length) plan.blocks = out
  return plan
}

/**
 * plan 的 blocks 段规整：逐条对齐后端 _normalize_one 的字段白名单与上限，
 * 同一 key 后者覆盖前者但保留首次出现的位置。
 */
export function normalizeBlockList(blocks?: PlanBlock[]): PlanBlock[] {
  if (!blocks || !blocks.length) return []
  const out: PlanBlock[] = []
  const at = new Map<string, number>()
  for (const item of blocks) {
    if (!item || typeof item.key !== 'string') continue
    const key = cleanText(item.key, MAX_KEY_CHARS)
    if (!key) continue
    const entry: PlanBlock = { key }
    if (typeof item.on === 'boolean') entry.on = item.on
    if (typeof item.order === 'number' && Number.isFinite(item.order)) entry.order = item.order
    const title = cleanText(item.title, MAX_TITLE_CHARS)
    if (title) entry.title = title
    const unit = cleanText(item.unit, MAX_TITLE_CHARS)
    if (unit) entry.unit = unit
    const drop = stringList(item.drop)
    if (drop.length) entry.drop = drop
    const pin = stringList(item.pin)
    if (pin.length) entry.pin = pin
    if (item.cells && typeof item.cells === 'object') {
      const cells: Record<string, PlanCell> = {}
      for (const [rowKeyValue, cell] of Object.entries(item.cells)) {
        const cleaned = cloneCell(cell as PlanCell)
        if (cleaned) cells[String(rowKeyValue)] = cleaned
      }
      if (Object.keys(cells).length) entry.cells = cells
    }
    if (at.has(key)) out[at.get(key) as number] = entry
    else {
      at.set(key, out.length)
      out.push(entry)
    }
  }
  return out
}

/**
 * 界面上的开关状态 → plan 的 blocks 段。
 *
 * 只写「与规格默认值不同」的项：plan 记的是用户**表过态**的选择，
 * 不是把 133 项抄一遍。defaults 缺失的 key 按 true 处理（与后端 default_on 一致）。
 */
export function diffBlocks(
  on: Record<string, boolean>,
  defaults: Record<string, boolean>
): PlanBlock[] {
  const out: PlanBlock[] = []
  for (const key of Object.keys(on)) {
    const value = on[key] !== false
    const base = defaults[key] !== false
    if (value === base) continue
    out.push({ key, on: value })
  }
  return out
}

/** 项级改动的条数（只用于底部条那句「分析项 N 项已改」）。 */
export function countBlockChanges(blocks?: PlanBlock[]): number {
  return blocks && blocks.length ? blocks.length : 0
}

/** plan 是不是「什么都没改」——是的话直接存 null（后端会删掉旧 plan，回到全量）。 */
export function isFullPlan(plan: Plan): boolean {
  return countBlockChanges(plan.blocks) === 0
}

/* ------------------------------------------------------------------ 本地预览 */
// 与后端 blocks.py 逐条对齐（_apply_block / _apply_rows）：
// 关项 → 条目级 title/unit → 删行 → 改格 → 置顶 → 重编名次。
// 预览必须与导出结果一致，否则用户会看到「预览一套、导出另一套」。

/** 按 plan 折叠成预览用的榜列表（纯函数，不改入参）。 */
export function applyPlanView(boards: BoardView[], plan: Plan | null): BoardView[] {
  const list = plan?.blocks
  if (!list || !list.length) return boards
  const specByKey = new Map<string, PlanBlock>()
  for (const spec of list) {
    if (spec && typeof spec.key === 'string' && spec.key) specByKey.set(spec.key, spec)
  }
  if (!specByKey.size) return boards

  const out: BoardView[] = []
  for (const board of boards) {
    const spec = specByKey.get(board.key)
    if (spec && spec.on === false) continue
    out.push(spec ? applyBoardView(board, spec) : board)
  }

  //: 与后端 _order_keys 同款：只有写了数值 order 的项参与重排，并列按 key 字典序
  //: （后端 sorted(..., key=lambda k:(order[k], k)）；没写 order 的项（只改标题 /
  //: 只删行）一律留原位，跟在后面。
  const weighted: { board: BoardView; order: number; key: string }[] = []
  const tail: BoardView[] = []
  for (const board of out) {
    const spec = specByKey.get(board.key)
    const order = spec && typeof spec.order === 'number' ? spec.order : null
    if (order === null) tail.push(board)
    else weighted.push({ board, order, key: board.key })
  }
  if (!weighted.length) return out
  weighted.sort((a, b) =>
    a.order === b.order ? (a.key < b.key ? -1 : a.key > b.key ? 1 : 0) : a.order - b.order
  )
  return [...weighted.map((item) => item.board), ...tail]
}

function applyBoardView(board: BoardView, spec: PlanBlock): BoardView {
  const out: BoardView = { ...board }
  //: 标题与单位落在**条目**上（后端 _apply_block 写 out 的 title / unit），
  //: 不是 payload 上；空串等于没改。
  const title = cleanText(spec.title, MAX_TITLE_CHARS)
  if (title) out.title = title
  const unit = cleanText(spec.unit, MAX_TITLE_CHARS)
  if (unit) out.unit = unit

  const entries = board.entries
  if (!entries.length) return out

  const drop = new Set(stringList(spec.drop))
  const pin = stringList(spec.pin)
  const cells = spec.cells ?? {}

  //: ① 删行：没有 row key 的行不参与判断（后端先判 row_key 非空再查 drop_set）。
  let rows = entries.filter((row) => {
    const key = rowKey(row)
    return !(key && drop.has(key))
  })

  //: ② 改格：在删行之后、置顶之前（后端顺序是 drop → cells → pin）。
  //: 只合并 name / label / display 三个字段，value 永远不许碰。
  if (Object.keys(cells).length) {
    rows = rows.map((row) => {
      const key = rowKey(row)
      const cell = key ? cells[key] : undefined
      if (!cell) return row
      const merged = { ...row } as Record<string, unknown>
      if (typeof cell.name === 'string') merged.name = cell.name
      if (typeof cell.label === 'string') merged.label = cell.label
      if (typeof cell.display === 'string') merged.display = cell.display
      return merged as unknown as BoardEntry
    })
  }

  //: ③ 置顶：按 plan 里 pin 的先后（不是原名次），重复 key 只取一次。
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

  //: ④ 重编名次：只改**原本就带 rank 键**的行（后端判 if "rank" in row），
  //: 且逐行复制不改入参。
  out.entries = rows.map((row, index) => {
    if (!('rank' in (row as Record<string, unknown>))) return row
    return { ...row, rank: index + 1 }
  })
  return out
}

/* ------------------------------------------------------- 记住上次选择（localStorage） */

export function loadRemembered(): Remembered | null {
  try {
    const raw = localStorage.getItem(REMEMBER_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Record<string, unknown>
    if (!parsed || typeof parsed !== 'object') return null
    const keys = Array.isArray(parsed.keys)
      ? (parsed.keys as unknown[]).filter((key): key is string => typeof key === 'string' && !!key)
      : []
    //: v1 存档里的 boards 段（榜级覆写）并进 blocks；v2 存档直接读 blocks。
    const blocks = normalizeBlockList(
      Array.isArray(parsed.blocks)
        ? (parsed.blocks as PlanBlock[])
        : Array.isArray(parsed.boards)
          ? (parsed.boards as PlanBlock[])
          : []
    )
    if (!keys.length && !blocks.length) return null
    return { keys, blocks }
  } catch {
    return null
  }
}

export function saveRemembered(plan: Plan, keys: string[]): void {
  try {
    localStorage.setItem(REMEMBER_KEY, JSON.stringify({ keys, blocks: normalizeBlockList(plan.blocks) }))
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
 * 把上次的选择套到这一轮的候选项上：顺序沿用上次（只在两边都有的部分），
 * 本次新出现的项按推荐顺序追加在后面并默认勾上。
 */
export function mergeRemembered(
  defaultKeys: string[],
  remembered: Remembered | null
): { keys: string[]; specs: Record<string, PlanBoard>; blocks: PlanBlock[] } {
  if (!remembered) return { keys: [...defaultKeys], specs: {}, blocks: [] }
  const known = new Set(defaultKeys)
  const keys = remembered.keys.filter((key) => known.has(key))
  for (const key of defaultKeys) {
    if (!keys.includes(key)) keys.push(key)
  }
  const specs: Record<string, PlanBoard> = {}
  const blocks: PlanBlock[] = []
  for (const item of normalizeBlockList(remembered.blocks)) {
    //: 榜级覆写进 specs（卡片上要显示改过的标题 / 删掉的行）；
    //: 只表了 on 的项（还没做成卡片的分析项）留在 blocks 里，交给项级开关。
    const hasView = Boolean(item.title || item.unit || item.drop?.length || item.pin?.length || item.cells)
    if (known.has(item.key) || hasView) {
      specs[item.key] = {
        key: item.key,
        on: item.on,
        order: item.order,
        title: item.title,
        unit: item.unit,
        drop: item.drop,
        pin: item.pin,
        cells: item.cells
      }
    } else if (typeof item.on === 'boolean') {
      blocks.push({ key: item.key, on: item.on })
    }
  }
  return { keys, specs, blocks }
}
