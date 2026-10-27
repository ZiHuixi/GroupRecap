// 统一的数字 / 时间 / 体积格式化。全站中文（zh-CN）。

export function num(n: unknown): string {
  const v = typeof n === 'number' ? n : Number(n)
  if (!Number.isFinite(v)) return '0'
  return v.toLocaleString('zh-CN')
}

export function compactNum(n: unknown): string {
  const v = typeof n === 'number' ? n : Number(n)
  if (!Number.isFinite(v)) return '0'
  if (Math.abs(v) >= 100000000) return (v / 100000000).toFixed(1).replace(/\.0$/, '') + ' 亿'
  if (Math.abs(v) >= 10000) return (v / 10000).toFixed(1).replace(/\.0$/, '') + ' 万'
  return v.toLocaleString('zh-CN')
}

export function pct(part: unknown, total: unknown, digits = 1): string {
  const a = Number(part) || 0
  const b = Number(total) || 0
  if (b <= 0) return '0%'
  return ((a / b) * 100).toFixed(digits).replace(/\.0$/, '') + '%'
}

export function bytes(n: unknown): string {
  const v = Number(n) || 0
  if (v <= 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let i = 0
  let x = v
  while (x >= 1024 && i < units.length - 1) {
    x /= 1024
    i += 1
  }
  return (i === 0 ? Math.round(x) : x.toFixed(x >= 100 ? 0 : 1)) + ' ' + units[i]
}

export function mbToSize(mb: unknown): string {
  const v = Number(mb) || 0
  if (v >= 1024) return (v / 1024).toFixed(2).replace(/\.0+$/, '') + ' GB'
  if (v >= 1) return v.toFixed(v >= 100 ? 0 : 1).replace(/\.0$/, '') + ' MB'
  return Math.round(v * 1024).toLocaleString('zh-CN') + ' KB'
}

export function duration(seconds: unknown): string {
  const s = Math.max(0, Math.round(Number(seconds) || 0))
  if (s < 60) return s + ' 秒'
  if (s < 3600) {
    const m = Math.floor(s / 60)
    const r = s % 60
    return r ? m + ' 分 ' + r + ' 秒' : m + ' 分钟'
  }
  const h = Math.floor(s / 3600)
  const m = Math.round((s % 3600) / 60)
  return m ? h + ' 小时 ' + m + ' 分' : h + ' 小时'
}

type DateInput = string | number | Date | null | undefined

function parseDate(value?: DateInput): Date | null {
  if (value === undefined || value === null || value === '') return null
  if (value instanceof Date) return Number.isNaN(value.getTime()) ? null : value
  if (typeof value === 'number') return new Date(value)
  const normalized = String(value).replace(' ', 'T')
  const d = new Date(normalized)
  return Number.isNaN(d.getTime()) ? null : d
}

function pad2(n: number): string {
  return n < 10 ? '0' + n : String(n)
}

export function ymd(value?: DateInput): string {
  const d = parseDate(value)
  if (!d) return '—'
  return d.getFullYear() + '.' + pad2(d.getMonth() + 1) + '.' + pad2(d.getDate())
}

export function ymdFull(value?: DateInput): string {
  const d = parseDate(value)
  if (!d) return '—'
  return d.getFullYear() + '.' + pad2(d.getMonth() + 1) + '.' + pad2(d.getDate())
}

export function dateTime(value?: DateInput): string {
  const d = parseDate(value)
  if (!d) return '—'
  return ymd(d) + ' ' + pad2(d.getHours()) + ':' + pad2(d.getMinutes())
}

export function dateRange(start?: DateInput, end?: DateInput): string {
  const a = parseDate(start)
  const b = parseDate(end)
  if (!a && !b) return '—'
  if (!b) return ymd(a)
  if (!a) return ymd(b)
  return ymd(a) + ' – ' + ymd(b)
}

export function daysBetween(start?: DateInput, end?: DateInput, days?: number): string {
  const given = Number(days)
  if (Number.isFinite(given) && given > 0) return given.toFixed(given >= 10 ? 0 : 1) + ' 天'
  const a = parseDate(start)
  const b = parseDate(end)
  if (!a || !b) return ''
  const d = (b.getTime() - a.getTime()) / 86400000
  return d > 0 ? d.toFixed(d >= 10 ? 0 : 1) + ' 天' : ''
}

export function timeAgo(value?: DateInput): string {
  const d = parseDate(value)
  if (!d) return ''
  const diff = Date.now() - d.getTime()
  if (diff < 60000) return '刚刚'
  if (diff < 3600000) return Math.floor(diff / 60000) + ' 分钟前'
  if (diff < 86400000) return Math.floor(diff / 3600000) + ' 小时前'
  if (diff < 86400000 * 30) return Math.floor(diff / 86400000) + ' 天前'
  return ymd(d)
}

export const WEEKDAYS = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
export const MONTHS = ['1月', '2月', '3月', '4月', '5月', '6月', '7月', '8月', '9月', '10月', '11月', '12月']

export function hourLabel(h: number): string {
  return pad2(h) + ':00'
}

export function truncate(text: string, max = 42): string {
  const chars = Array.from(text || '')
  if (chars.length <= max) return text || ''
  return chars.slice(0, max).join('') + '…'
}

export function initials(name?: string): string {
  const s = (name || '?').trim()
  const chars = Array.from(s)
  return chars.slice(0, 1).join('') || '?'
}
