// 词云布局：纯手写、无依赖、确定性。
// 做法：按频次从高到低，从中心沿阿基米德螺线找空位，用矩形碰撞检测。
// 中文按 1 个字符宽、拉丁按 0.55 个字符宽估算文本宽度（不依赖 canvas 度量，
// 保证同一份数据每次布局完全一致 —— 导出 PNG 时不会因为重排而抖）。

import type { TopWord } from '../types'

export interface CloudItem {
  word: string
  freq: number
  rank: number
  isEmoji: boolean
  /** 字号（px） */
  size: number
  x: number
  y: number
  /** 估算宽度 */
  w: number
  /** 颜色权重 0..1 */
  weight: number
  topSenderName: string
}

export interface CloudOptions {
  width?: number
  height?: number
  minSize?: number
  maxSize?: number
  maxWords?: number
  fontFamily?: string
}

interface Box {
  x0: number
  y0: number
  x1: number
  y1: number
}

function isWide(ch: string): boolean {
  const code = ch.codePointAt(0) ?? 0
  return code > 0x2e80
}

export function measureText(text: string, size: number): number {
  let units = 0
  for (const ch of Array.from(text)) {
    units += isWide(ch) ? 1 : 0.56
  }
  return units * size
}

function overlaps(a: Box, b: Box, gap = 4): boolean {
  return !(a.x1 + gap < b.x0 || a.x0 - gap > b.x1 || a.y1 + gap < b.y0 || a.y0 - gap > b.y1)
}

/**
 * 布局一屏词云。坐标以容器中心为原点（SVG 用 translate 居中）。
 */
export function layoutCloud(words: TopWord[], options: CloudOptions = {}): { items: CloudItem[]; width: number; height: number } {
  const width = options.width ?? 900
  const height = options.height ?? 420
  const maxWords = options.maxWords ?? 64
  const minSize = options.minSize ?? 13
  const maxSize = options.maxSize ?? 62

  // 先把可选字段收敛成确定值，后面布局就不再需要到处判空
  const list = words
    .map((w) => ({
      word: String(w?.word ?? ''),
      freq: Number(w?.freq) || 0,
      rank: Number(w?.rank) || 0,
      isEmoji: !!w?.isEmoji,
      topSenderName: String(w?.topSenderName ?? '')
    }))
    .filter((w) => w.word && w.freq > 0)
    .sort((a, b) => b.freq - a.freq)
    .slice(0, maxWords)

  const items: CloudItem[] = []
  if (!list.length) return { items, width, height }

  const maxFreq = list[0].freq
  const minFreq = list[list.length - 1].freq
  const span = Math.max(1, maxFreq - minFreq)
  const boxes: Box[] = []
  const halfW = width / 2
  const halfH = height / 2

  for (let i = 0; i < list.length; i += 1) {
    const word = list[i]
    const norm = (word.freq - minFreq) / span
    // 面积与频次成正比更符合视觉直觉：字号取 sqrt
    const size = Math.round(minSize + (maxSize - minSize) * Math.sqrt(Math.max(0, norm)))
    const w = measureText(word.word, size) + 10
    const h = size * 1.26 + 6
    let placed = false

    // 螺线搜索：半径按 4px 递增，角度步进 0.45 rad
    for (let step = 0; step < 4000 && !placed; step += 1) {
      const angle = step * 0.45
      const radius = 3.2 * Math.sqrt(step) * 3.4
      const cx = Math.cos(angle) * radius
      const cy = Math.sin(angle) * radius * 0.62
      if (Math.abs(cx) + w / 2 > halfW || Math.abs(cy) + h / 2 > halfH) continue
      const box: Box = { x0: cx - w / 2, y0: cy - h / 2, x1: cx + w / 2, y1: cy + h / 2 }
      if (boxes.some((b) => overlaps(box, b, 3))) continue
      boxes.push(box)
      items.push({
        word: word.word,
        freq: word.freq,
        rank: word.rank,
        isEmoji: word.isEmoji,
        size,
        x: Math.round(cx),
        y: Math.round(cy),
        w,
        weight: norm,
        topSenderName: word.topSenderName
      })
      placed = true
    }
    // 放不下就丢弃（极长尾词），保证版面永远不溢出
  }

  return { items, width, height }
}

/** 词云配色：主色到副色的插值，按频次权重。 */
export function cloudColor(weight: number, accent: string, accent2: string, muted: string): string {
  if (weight > 0.55) return accent
  if (weight > 0.25) return accent2
  return muted
}
