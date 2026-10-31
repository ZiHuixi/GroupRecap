// 取舍页的「这一榜到底装了什么」摘要。
//
// 为什么需要它：取舍页过去每个榜只露出榜名 + 行数，用户要先把榜展开才知道里面是什么，
// 24 个榜挨个展开太费事。这里把候选包里最有信息量的几个数字提炼成一行，
// 折叠状态下也能一眼判断「这个榜要不要留」。
//
// 铁律：这里只做**只读摘要**，绝不参与 plan。所有数值都来自候选包原文。

import type { BoardView, BoardItem } from '../types'
import { mbToSize, num, truncate } from './format'

export interface BoardStat {
  label: string
  value: string
}

export interface BoardSummary {
  /** 榜里的行数（entries 或 items，取实际有的那个） */
  rows: number
  /** 榜首几行的一句话说明，最多 3 条 */
  top: string[]
  /** 聚合数字，最多 3 个 */
  stats: BoardStat[]
}

function n(value: unknown): number {
  const v = typeof value === 'number' ? value : Number(value)
  return Number.isFinite(v) ? v : 0
}

function s(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

/** 一行榜条目的展示文本：优先用后端算好的 display，其次拿 value + 单位拼。 */
function entryLine(display: unknown, value: unknown, unit: string): string {
  const text = s(display)
  if (text) return text
  return num(value) + (unit ? ' ' + unit : '')
}

function sumOf<T>(items: T[], pick: (item: T) => unknown): number {
  let total = 0
  for (const item of items) total += n(pick(item))
  return total
}

function stat(label: string, value: string): BoardStat {
  return { label, value }
}

function summaryOfEntries(board: BoardView): BoardSummary {
  const rows = board.entries
  const top = rows.slice(0, 3).map((row, index) => {
    const who = s(row.name) || s(row.uin) || '未知'
    const what = entryLine(row.display, row.value, board.unit)
    return '第 ' + (index + 1) + ' · ' + who + ' · ' + what
  })
  const total = sumOf(rows, (row) => row.value)
  const first = n(rows[0]?.value)
  const stats: BoardStat[] = [stat('行候选', num(rows.length) + ' 行')]
  if (total > 0) stats.push(stat('合计', num(Math.round(total * 100) / 100)))
  if (total > 0 && first > 0) stats.push(stat('榜首占比', ((first / total) * 100).toFixed(0) + '%'))
  return { rows: rows.length, top, stats }
}

function summaryOfChain(board: BoardView): BoardSummary {
  const items = board.items as BoardItem[]
  const top = items.slice(0, 3).map((item, index) =>
    '第 ' + (index + 1) + ' · ' + truncate(s(item.text) || '（空文本）', 26) + ' · ' + num(item.count) + ' 次'
  )
  const events = items.length
  const messages = sumOf(items, (item) => item.count)
  const people = sumOf(items, (item) => item.senders)
  const stats: BoardStat[] = [
    stat('接龙', num(events) + ' 段'),
    stat('条数', num(messages)),
    stat('参与人次', num(people))
  ]
  return { rows: events, top, stats }
}

function summaryOfMeme(board: BoardView): BoardSummary {
  const items = board.items as BoardItem[]
  const top = items.slice(0, 3).map((item, index) =>
    '第 ' + (index + 1) + ' · ' + truncate(s(item.text) || '（空文本）', 26) + ' · ' + num(item.count) + ' 次'
  )
  const occ = sumOf(items, (item) => item.count)
  const people = sumOf(items, (item) => item.senders)
  const stats: BoardStat[] = [
    stat('条目', num(items.length) + ' 条'),
    stat('出现', num(occ) + ' 次'),
    stat('覆盖人次', num(people))
  ]
  return { rows: items.length, top, stats }
}

function summaryOfFile(board: BoardView): BoardSummary {
  const items = board.items as BoardItem[]
  const top = items.slice(0, 3).map((item, index) =>
    '第 ' + (index + 1) + ' · ' + truncate(s(item.filename) || '（无文件名）', 26) + ' · ' + mbToSize(item.mb)
  )
  const totalMb = sumOf(items, (item) => item.mb)
  const stats: BoardStat[] = [
    stat('文件', num(items.length) + ' 个'),
    stat('合计体积', mbToSize(totalMb)),
    stat('最大一个', mbToSize(items[0]?.mb))
  ]
  return { rows: items.length, top, stats }
}

/** 一个榜的只读摘要。任何形态的榜都必须返回结构完整的对象（模板不做空值判断）。 */
export function boardSummary(board: BoardView): BoardSummary {
  const entries = board.entries ?? []
  const items = board.items ?? []
  if (board.kind === 'chain') return summaryOfChain(board)
  if (board.kind === 'meme') return summaryOfMeme(board)
  if (board.kind === 'biggest_file') return summaryOfFile(board)
  if (entries.length) return summaryOfEntries(board)
  if (items.length) return summaryOfMeme({ ...board, kind: 'meme' })
  return { rows: 0, top: [], stats: [stat('行候选', '0 行')] }
}
