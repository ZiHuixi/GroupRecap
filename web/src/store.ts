// 全局状态：一份 report + 主题 + 本地设置。
// 设计原则：所有「后端字段可能缺省」的容错都集中在这里，视图层只读规整后的数据。

import { computed, reactive, ref, watch } from 'vue'
import type { Board, BoardEntry, BoardItem, BoardView, BotInfo, Report, Sender, Theme, TopWord } from './types'

/* ------------------------------------------------------------------ 常量 */

/** 20 个榜的固定顺序与元信息（后端新增榜会自动追加在末尾）。 */
export const BOARD_ORDER: {
  key: string
  title: string
  unit: string
  kind: BoardView['kind']
  hint: string
}[] = [
  { key: 'talkative', title: '话痨榜', unit: '条', kind: 'entries', hint: '谁最能说' },
  { key: 'characters', title: '字数榜', unit: '字', kind: 'entries', hint: '谁的字最多' },
  { key: 'long_winded', title: '长文王', unit: '字', kind: 'entries', hint: '单条最长' },
  { key: 'repeater', title: '复读机', unit: '次', kind: 'entries', hint: '紧跟上一句的复读' },
  { key: 'image_lover', title: '图片狂魔', unit: '张', kind: 'entries', hint: '发了多少图' },
  { key: 'forward_king', title: '合并转发王', unit: '次', kind: 'entries', hint: '搬了多少瓜' },
  { key: 'replier', title: '回复狂', unit: '次', kind: 'entries', hint: '回复别人' },
  { key: 'replied', title: '被回复最多', unit: '次', kind: 'entries', hint: '被点名回应' },
  { key: 'at_sender', title: '艾特狂', unit: '次', kind: 'entries', hint: '@ 人最多' },
  { key: 'at_received', title: '被艾特最多', unit: '次', kind: 'entries', hint: '被 @ 最多' },
  { key: 'emoji_king', title: '表情帝', unit: '个', kind: 'entries', hint: 'QQ 表情 + emoji' },
  { key: 'link_sharer', title: '链接分享王', unit: '条', kind: 'entries', hint: '带网址的消息' },
  { key: 'night_owl', title: '深夜党', unit: '条', kind: 'entries', hint: '0–5 点还在说话' },
  { key: 'early_bird', title: '早起鸟', unit: '条', kind: 'entries', hint: '6–8 点先开口' },
  { key: 'recall', title: '手滑榜', unit: '次', kind: 'entries', hint: '撤回次数（撤回了什么导出里没有）' },
  { key: 'storage', title: '文件大户', unit: 'MB', kind: 'entries', hint: '按文件体积统计，不含内容' },
  { key: 'image_count', title: '图片最多', unit: '张', kind: 'entries', hint: '发图张数与总体积' },
  { key: 'chain', title: '接龙榜', unit: '次', kind: 'chain', hint: '同一句话被一群人接力' },
  { key: 'meme', title: '梗榜', unit: '条', kind: 'meme', hint: '被反复玩起来的固定句式' },
  { key: 'biggest_file', title: '单文件最大', unit: 'MB', kind: 'biggest_file', hint: '一个文件顶别人一个月' }
]

/** 内置 4 套主题的默认值：即使 /api/themes 挂了也有完整视觉。 */
export const BUILTIN_THEMES: Theme[] = [
  {
    id: 'classic',
    name: '经典',
    description: '深色底 + 金色描边，像一场年度颁奖礼',
    builtin: true,
    vars: {
      '--bg': '#0d1017',
      '--bg-soft': '#12161f',
      '--panel': '#161b26',
      '--panel-2': '#1c2331',
      '--fg': '#f2f4f8',
      '--muted': '#8c94a6',
      '--accent': '#e8b34b',
      '--accent-2': '#7aa2f7',
      '--border': 'rgba(255,255,255,0.09)',
      '--radius': '18px',
      '--font': '"Inter", "HarmonyOS Sans SC", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif'
    }
  },
  {
    id: 'cyber',
    name: '赛博',
    description: '霓虹紫青 + 网格底纹，适合游戏群',
    builtin: true,
    vars: {
      '--bg': '#07060f',
      '--bg-soft': '#0b0918',
      '--panel': '#120f22',
      '--panel-2': '#1a1533',
      '--fg': '#eaf6ff',
      '--muted': '#8e86b8',
      '--accent': '#31e5e0',
      '--accent-2': '#b06bff',
      '--border': 'rgba(120,220,255,0.16)',
      '--radius': '10px',
      '--font': '"JetBrains Mono", "Sarasa Mono SC", "PingFang SC", "Microsoft YaHei", ui-monospace, monospace'
    }
  },
  {
    id: 'paper',
    name: '纸感',
    description: '米白纸面 + 墨色字，像一本手工年鉴',
    builtin: true,
    vars: {
      '--bg': '#f3ede1',
      '--bg-soft': '#ebe3d3',
      '--panel': '#fbf7ef',
      '--panel-2': '#f0e8d9',
      '--fg': '#2b2620',
      '--muted': '#8b8172',
      '--accent': '#b4552d',
      '--accent-2': '#4b6b52',
      '--border': 'rgba(43,38,32,0.14)',
      '--radius': '6px',
      '--font': '"Songti SC", "Noto Serif SC", "Source Han Serif SC", Georgia, serif'
    }
  },
  {
    id: 'vivid',
    name: '鲜活',
    description: '高饱和撞色 + 大圆角，适合学生群',
    builtin: true,
    vars: {
      '--bg': '#fdf7f2',
      '--bg-soft': '#fff1e6',
      '--panel': '#ffffff',
      '--panel-2': '#fff4ec',
      '--fg': '#231a2e',
      '--muted': '#7d7189',
      '--accent': '#ff5a5f',
      '--accent-2': '#3f7bff',
      '--border': 'rgba(35,26,46,0.10)',
      '--radius': '24px',
      '--font': '"PingFang SC", "HarmonyOS Sans SC", "Microsoft YaHei", system-ui, sans-serif'
    }
  }
]

/** 已废弃 alias：老代码里可能叫 accent2，统一映射到 --accent-2。 */
const VAR_ALIAS: Record<string, string> = {
  '--accent2': '--accent-2',
  '--accent-1': '--accent',
  '--text': '--fg',
  '--card': '--panel'
}

/* ------------------------------------------------------------------ 设置 */

export interface Settings {
  aiEnabled: boolean
  apiKey: string
  themeId: string
  showChrome: boolean
}

const SETTINGS_KEY = 'qqreport.settings.v1'

function loadSettings(): Settings {
  const fallback: Settings = { aiEnabled: false, apiKey: '', themeId: 'classic', showChrome: true }
  try {
    const raw = localStorage.getItem(SETTINGS_KEY)
    if (!raw) return fallback
    const parsed = JSON.parse(raw) as Partial<Settings>
    return {
      aiEnabled: Boolean(parsed.aiEnabled),
      apiKey: typeof parsed.apiKey === 'string' ? parsed.apiKey : '',
      themeId: typeof parsed.themeId === 'string' && parsed.themeId ? parsed.themeId : 'classic',
      showChrome: parsed.showChrome === undefined ? true : Boolean(parsed.showChrome)
    }
  } catch {
    return fallback
  }
}

export const settings = reactive<Settings>(loadSettings())

watch(
  settings,
  (val) => {
    try {
      localStorage.setItem(SETTINGS_KEY, JSON.stringify(val))
    } catch {
      /* 隐私模式 / 配额满：忽略，不影响使用 */
    }
  },
  { deep: true }
)

/* ------------------------------------------------------------------ 数据规整 */

const EMOJI_RE = /[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\u{FE0F}\u{2B00}-\u{2BFF}]/u

export function looksEmoji(word: string): boolean {
  if (!word) return false
  const chars = Array.from(word)
  if (chars.length > 6) return false
  return EMOJI_RE.test(word)
}

function toNumberArray(input: unknown, length: number): number[] {
  const out: number[] = new Array(length).fill(0)
  if (!Array.isArray(input)) return out
  for (let i = 0; i < length; i += 1) {
    const v = Number(input[i])
    out[i] = Number.isFinite(v) && v > 0 ? v : 0
  }
  return out
}

export function detectBoardKind(key: string, board: Board): BoardView['kind'] {
  const meta = BOARD_ORDER.find((b) => b.key === key)
  if (board.items && board.items.length) {
    if (key === 'chain') return 'chain'
    if (key === 'meme') return 'meme'
    if (key === 'biggest_file') return 'biggest_file'
    return meta?.kind && meta.kind !== 'entries' ? meta.kind : 'unknown'
  }
  if (meta && meta.kind !== 'entries') return meta.kind
  return 'entries'
}

export function buildBoards(report: Report | null): BoardView[] {
  const raw = report?.leaderboards ?? {}
  const out: BoardView[] = []
  const seen = new Set<string>()

  const push = (key: string, board: Board, meta?: (typeof BOARD_ORDER)[number]) => {
    if (seen.has(key)) return
    seen.add(key)
    const entries: BoardEntry[] = Array.isArray(board.entries) ? board.entries.filter(Boolean) : []
    const items: BoardItem[] = Array.isArray(board.items) ? board.items.filter(Boolean) : []
    const kind = detectBoardKind(key, board)
    const known = meta ?? BOARD_ORDER.find((b) => b.key === key)
    out.push({
      key,
      title: board.title || known?.title || key,
      unit: board.unit || known?.unit || '',
      kind,
      entries,
      items
    })
  }

  for (const meta of BOARD_ORDER) {
    const board = raw[meta.key]
    if (board && typeof board === 'object') push(meta.key, board, meta)
  }
  for (const [key, board] of Object.entries(raw)) {
    if (board && typeof board === 'object') push(key, board as Board)
  }
  return out
}

export function boardHint(key: string): string {
  return BOARD_ORDER.find((b) => b.key === key)?.hint ?? ''
}

/** 被过滤成 bot 的名单：优先用 filter.bots，其次回退 senders.is_bot。 */
export function buildBots(report: Report | null): BotInfo[] {
  const filter = report?.meta?.filter
  const fromMeta = Array.isArray(filter?.bots) ? filter!.bots.filter(Boolean) : []
  if (fromMeta.length) {
    return fromMeta
      .map((b) => ({
        key: String(b.key ?? b.uin ?? b.name ?? ''),
        uin: String(b.uin ?? ''),
        name: String(b.name ?? b.uin ?? '未知'),
        message_count: Number(b.message_count ?? b.count ?? 0) || 0,
        count: Number(b.count ?? b.message_count ?? 0) || 0,
        reasons: Array.isArray(b.reasons) ? b.reasons.map(String) : []
      }))
      .sort((a, b) => (b.message_count || 0) - (a.message_count || 0))
  }
  return (report?.senders ?? [])
    .filter((s) => s && s.is_bot)
    .map((s) => ({
      key: String(s.key ?? s.uin ?? s.name ?? ''),
      uin: String(s.uin ?? ''),
      name: String(s.name ?? s.uin ?? '未知'),
      message_count: Number(s.message_count ?? 0) || 0,
      count: Number(s.message_count ?? 0) || 0,
      reasons: ['senders.is_bot']
    }))
    .sort((a, b) => (b.message_count || 0) - (a.message_count || 0))
}

/** 「剔除复读内容」的另一套 topWords（后端字段名兼容多种写法）。 */
export function detectDedupWords(report: Report | null): TopWord[] | null {
  if (!report) return null
  const keys = [
    'topWordsNoRepeat',
    'topWordsNoRepeats',
    'topWordsDedup',
    'topWordsDeduped',
    'topWordsExcludingRepeats',
    'top_words_no_repeat',
    'wordsNoRepeat'
  ]
  for (const key of keys) {
    const value = (report as Record<string, unknown>)[key]
    if (Array.isArray(value) && value.length) return value as TopWord[]
  }
  return null
}

export function normalizeWords(words: TopWord[] | undefined): TopWord[] {
  if (!Array.isArray(words)) return []
  return words.filter(Boolean).map((w, i) => ({
    ...w,
    rank: Number(w.rank ?? i + 1) || i + 1,
    word: String(w.word ?? ''),
    freq: Number(w.freq ?? 0) || 0,
    length: Number(w.length ?? Array.from(String(w.word ?? '')).length) || 0,
    isEmoji: w.isEmoji === undefined ? looksEmoji(String(w.word ?? '')) : Boolean(w.isEmoji),
    topSenderName: String(w.topSenderName ?? ''),
    topSender: String(w.topSender ?? ''),
    sample: String(w.sample ?? '')
  }))
}

export function normalizeSenders(report: Report | null): Sender[] {
  if (!Array.isArray(report?.senders)) return []
  return report!.senders.filter(Boolean).map((s) => ({
    ...s,
    key: String(s.key ?? s.uin ?? s.name ?? ''),
    uin: String(s.uin ?? ''),
    name: String(s.name ?? s.uin ?? '未知'),
    title: String(s.title ?? ''),
    aliases: Array.isArray(s.aliases) ? s.aliases.map(String) : [],
    group_cards: Array.isArray(s.group_cards) ? s.group_cards.map(String) : [],
    nicknames: Array.isArray(s.nicknames) ? s.nicknames.map(String) : [],
    remarks: Array.isArray(s.remarks) ? s.remarks.map(String) : [],
    message_count: Number(s.message_count ?? 0) || 0,
    analyzed_messages: Number(s.analyzed_messages ?? s.message_count ?? 0) || 0,
    is_bot: Boolean(s.is_bot)
  }))
}

/* ------------------------------------------------------------------ 状态 */

export const report = ref<Report | null>(null)
export const reportId = ref('')
export const dataSource = ref<'upload' | 'api' | 'local' | 'none'>('none')

export const themes = ref<Theme[]>([...BUILTIN_THEMES])
export const themesLoaded = ref(false)

export const activeThemeId = ref<string>(settings.themeId || 'classic')

export const boards = computed<BoardView[]>(() => buildBoards(report.value))
export const bots = computed<BotInfo[]>(() => buildBots(report.value))
export const senders = computed<Sender[]>(() => normalizeSenders(report.value))
export const hours = computed(() => toNumberArray(report.value?.hourDistribution, 24))
export const months = computed(() => toNumberArray(report.value?.monthDistribution, 12))
export const weekdays = computed(() => toNumberArray(report.value?.weekdayDistribution, 7))
export const words = computed(() => normalizeWords(report.value?.topWords))
export const dedupWords = computed(() => detectDedupWords(report.value))

export const hasMonthData = computed(() => months.value.some((n) => n > 0))
export const hasWeekdayData = computed(() => weekdays.value.some((n) => n > 0))
export const hasHourData = computed(() => hours.value.some((n) => n > 0))

export const meta = computed(() => report.value?.meta ?? {})
export const groupName = computed(() => String(meta.value.group_name || '本群'))
export const totalMessages = computed(() => Number(meta.value.total_messages ?? 0) || 0)
export const analyzedMessages = computed(() => Number(meta.value.analyzed_messages ?? meta.value.total_messages ?? 0) || 0)
export const senderCount = computed(
  () => Number(meta.value.identity?.senders ?? senders.value.length ?? 0) || senders.value.length
)

export function avatarFor(sender?: { uin?: string; key?: string } | null): string {
  if (!sender) return ''
  const map = report.value?.avatars ?? {}
  return map[String(sender.uin ?? '')] || map[String(sender.key ?? '')] || ''
}

export function findSender(query: string): Sender | undefined {
  const q = query.trim()
  if (!q) return undefined
  return senders.value.find(
    (s) => s.uin === q || s.key === q || s.name === q || s.nicknames?.includes(q) || s.aliases?.includes(q)
  )
}

export function setReport(next: Report | null, source: typeof dataSource.value = 'local', id = '') {
  report.value = next
  dataSource.value = next ? source : 'none'
  reportId.value = id
}

/* ------------------------------------------------------------------ 主题 */

function applyVars(vars: Record<string, string> | undefined) {
  const root = document.documentElement
  if (!vars) return
  for (const [rawKey, rawValue] of Object.entries(vars)) {
    if (!rawKey || rawValue === undefined || rawValue === null) continue
    const key = rawKey.startsWith('--') ? rawKey : '--' + rawKey
    const canonical = VAR_ALIAS[key] ?? key
    root.style.setProperty(canonical, String(rawValue))
    // 同时写一份别名，兼容只认 --accent2 的老样式
    if (canonical === '--accent-2') root.style.setProperty('--accent2', String(rawValue))
    if (canonical === '--accent') root.style.setProperty('--accent1', String(rawValue))
  }
  // 供 png.ts 内联样式时读取当前主题的变量快照
  root.dataset.theme = activeThemeId.value
}

export function resolveTheme(id: string): Theme {
  return themes.value.find((t) => t.id === id) ?? BUILTIN_THEMES.find((t) => t.id === id) ?? BUILTIN_THEMES[0]
}

export function applyTheme(id: string) {
  const theme = resolveTheme(id)
  activeThemeId.value = theme.id
  settings.themeId = theme.id
  applyVars(theme.vars)
  document.documentElement.dataset.themeId = theme.id
  document.documentElement.dataset.theme = theme.id
}

/** 主题接口失败时也要有一套可用的默认值。 */
export async function loadThemes(fetcher: () => Promise<Theme[]>): Promise<{ ok: boolean; error?: string }> {
  try {
    const list = await fetcher()
    if (!list.length) throw new Error('主题列表为空')
    const merged: Theme[] = []
    for (const t of list) {
      const fallback = BUILTIN_THEMES.find((b) => b.id === t.id)
      merged.push({
        id: t.id,
        name: t.name || fallback?.name || t.id,
        description: t.description || fallback?.description || '',
        vars: { ...(fallback?.vars ?? {}), ...(t.vars ?? {}) },
        builtin: false
      })
    }
    // 内置主题始终保留在列表里（后端只给 1 套时也不至于没得选）
    for (const b of BUILTIN_THEMES) {
      if (!merged.some((t) => t.id === b.id)) merged.push({ ...b })
    }
    themes.value = merged
    themesLoaded.value = true
    return { ok: true }
  } catch (err) {
    themes.value = [...BUILTIN_THEMES]
    themesLoaded.value = false
    return { ok: false, error: err instanceof Error ? err.message : String(err) }
  }
}

export function themeVarSnapshot(): Record<string, string> {
  const style = getComputedStyle(document.documentElement)
  const keys = ['--bg', '--bg-soft', '--panel', '--panel-2', '--fg', '--muted', '--accent', '--accent-2', '--border', '--radius', '--font']
  const out: Record<string, string> = {}
  for (const k of keys) {
    const v = style.getPropertyValue(k).trim()
    if (v) out[k] = v
  }
  return out
}
