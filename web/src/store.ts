// 全局状态：一份 report + 本地设置 + 令牌作用域。
// 设计原则：所有「后端字段可能缺省」的容错都集中在这里，视图层只读规整后的数据。
//
// 这里曾经还有四套「页面主题」（BUILTIN_THEMES / applyTheme / loadThemes），
// 按 §1.11 整体下架：「主题」一词从此只指报告模板（templates/<id>/）。
// 保留下来的只有 surface 令牌分层 —— base.css 靠 data-surface 决定报告页吃深色
// 兜底令牌、操作页吃白色令牌。这一层与「换主题」无关，删了报告页会退回白底。

import { computed, reactive, ref, watch } from 'vue'
import type { BoardEntry, BoardItem, BoardView, BlockItem, BotInfo, Report, Sender, TopWord } from './types'
import { API_BASE } from './api'
import { blockHint, blockTitle, blockUnit, hasBlockName } from './lib/blockNames'

/* ------------------------------------------------------------------ 设置 */

/** 头像来源。api = 只走腾讯接口（默认）；zip = 只用上传的头像包；auto = 有包用包、没包走接口。
 *  放在设置里而不是参数面板里：它是「这台机器上的用户偏好」，不是这份报告的统计口径。
 *  注意 zip 那一档不是默认：绝大多数群根本没导过头像包。 */
export type AvatarSource = "api" | "zip" | "auto" | "none"

export interface Settings {
  aiEnabled: boolean
  apiKey: string
  avatarSource: AvatarSource
}

const SETTINGS_KEY = 'groupreport.settings.v1'

function loadSettings(): Settings {
  const fallback: Settings = { aiEnabled: false, apiKey: '', avatarSource: 'api' }
  try {
    const raw = localStorage.getItem(SETTINGS_KEY)
    if (!raw) return fallback
    const parsed = JSON.parse(raw) as Partial<Settings>
    return {
      aiEnabled: Boolean(parsed.aiEnabled),
      apiKey: typeof parsed.apiKey === 'string' ? parsed.apiKey : '',
      avatarSource:
        parsed.avatarSource === 'zip' || parsed.avatarSource === 'auto' || parsed.avatarSource === 'none'
          ? parsed.avatarSource
          : 'api'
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

/* ------------------------------------------------ report.blocks → BoardView */
// 榜单只有一个来源：report.blocks。每个条目按 prim 决定行数据放在 payload 的哪个
// 槽位（后端 ROW_SLOTS：rank/person→rows、dist→bins、series→points、calendar→cells、
// cloud→words、graph→nodes、pairs→pairs）。
//
// **这里只收「能画成卡片形态」的原语**：rank / person 走行榜（RankList），
// record 且单位是 MB 的走单文件卡片（FileBoard）。
//
// 注意别把这句理解成「别的原语没有渲染器」——模板层 12 个原语全有默认设计渲染器
// （templates/_shared/primitives.js 的 window.QQ_BLOCKS_PRIM，:714-727）。
// 受限的是**这个榜单 tab 的卡片形态**：dist / pairs / cloud / graph / series /
// calendar / stat / compare / meta 画不成「一列榜」，塞进来只会得到一排空卡片，
// 所以它们留在取舍页的「分析项」区开关，不进榜单区。
// 加卡片形态时把 prim 加进下面的分支即可（BoardCard.vue 也要加对应的分发分支）。

/** 有行槽位、能渲染成行榜的原语。 */
const ROW_PRIMS = new Set(['rank', 'person'])

/** 一行候选 → BoardEntry。人名优先 name，退化 label → key（与后端 ROW_KEY_FIELDS 同序）。 */
function rowToEntry(raw: unknown): BoardEntry | null {
  if (!raw || typeof raw !== 'object') return null
  const row = raw as Record<string, unknown>
  const pick = (field: string): string => (typeof row[field] === 'string' ? (row[field] as string).trim() : '')
  const name = pick('name') || pick('label') || pick('key')
  const entry = { ...row } as BoardEntry
  if (!entry.name && name) entry.name = name
  return entry
}

/** 一个分析项条目 → BoardView。画不出来（没有槽位 / 没适配）时返回 null。 */
function toBoardView(key: string, entry: BlockItem): BoardView | null {
  const payload = entry.payload && typeof entry.payload === 'object' ? (entry.payload as Record<string, unknown>) : null
  if (!payload) return null
  const prim = String(payload['prim'] ?? entry.prim ?? '')
  const title = blockTitle(key, entry)
  const unit = blockUnit(key, entry)

  if (ROW_PRIMS.has(prim)) {
    const rows = payload['rows']
    if (!Array.isArray(rows)) return null
    const entries = rows.map(rowToEntry).filter((row): row is BoardEntry => row !== null)
    return { key, title, unit, kind: 'entries', entries, items: [] }
  }

  if (prim === 'record') {
    //: 只有「单文件最大」这类体积记录能塞进 FileBoard；别的 record（最长一条、
    //: 一日之王）字段形状不同，硬套会把字数当 MB 显示。
    if (String(payload['unit'] ?? '') !== 'MB') return null
    const item: BoardItem = {
      filename: String(payload['text'] ?? ''),
      name: String(payload['who'] ?? ''),
      ts: payload['ts'],
      mb: Number(payload['value']) || 0
    }
    return { key, title, unit, kind: 'biggest_file', entries: [], items: [item] }
  }

  return null
}

/**
 * 报告 → 榜单视图。顺序**以 blocks.order 为准**（后端已按 plan 排过序），
 * 缺 items 或没有 blocks 键时返回空数组 —— 老报告没有这一段，那是「没有榜单」
 * 而不是故障。
 */
export function buildBoards(report: Report | null): BoardView[] {
  const blocks = report?.blocks
  if (!blocks || typeof blocks !== 'object') return []
  const items = blocks.items && typeof blocks.items === 'object' ? blocks.items : {}
  const order = Array.isArray(blocks.order) ? blocks.order.map(String) : Object.keys(items)
  const out: BoardView[] = []
  const seen = new Set<string>()
  for (const key of order) {
    if (seen.has(key)) continue
    const entry = items[key] as BlockItem | undefined
    if (!entry || typeof entry !== 'object') continue
    const view = toBoardView(key, entry)
    if (!view) continue
    seen.add(key)
    out.push(view)
  }
  return out
}

/** 卡片标题下面那行小字。没配趣味名的项给空串（后端 desc 更适合放取舍页）。 */
export function boardHint(key: string): string {
  return blockHint(key)
}

/** 这一项有没有配趣味名 —— 取舍页据此决定要不要显示「恢复默认标题」。 */
export function boardHasName(key: string): boolean {
  return hasBlockName(key)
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
        //: 后端 filter.bots[] 的真实键名是 messages（app/ingest/filters.py:140），
        //: 只读 message_count/count 会让每个 bot 都显示「0 条」。
        message_count: Number(b.messages ?? b.message_count ?? b.count ?? 0) || 0,
        count: Number(b.messages ?? b.count ?? b.message_count ?? 0) || 0,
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

//: 头像地址的三条来源（Phase F 之后 avatars 的值可能是三种东西）：
//:   data:...        → 已内嵌，原样用
//:   纯数字（uin）    → 接口档。必须包成 /api/avatar/<rid>/<uin>：四个 qlogo 域名都没有
//:                    CORS，浏览器直连取不到，只能让后端同源代理。
//:   a0001.webp      → 候选包里的头像文件，同样要走 /api/avatar。
//: 取不到（后端 404 / 断网）由 Avatar.vue 的 @error 退成昵称首字，所以这里不用兜底。
export function avatarUrlFor(value: string): string {
  const name = String(value || '')
  if (!name) return ''
  if (name.startsWith('data:')) return name
  if (/^https?:/i.test(name)) return name
  return API_BASE + '/avatar/' + encodeURIComponent(reportId.value) + '/' + encodeURIComponent(name)
}

export function avatarFor(sender?: { uin?: string; key?: string; name?: string } | null): string {
  if (!sender) return ''
  const map = report.value?.avatars ?? {}
  const raw = map[String(sender.uin ?? '')] || map[String(sender.key ?? '')] || map[String(sender.name ?? '')] || ''
  return avatarUrlFor(raw)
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

/* ---------------------------------------------------------------- 令牌作用域 */

/**
 * 页面「表面」：报告页吃深色兜底令牌，其余页面一律白色简约。
 *
 * 为什么要有这一层：过去主题变量写进 :root 的行内样式，于是「报告页换个配色」
 * 会把上传页 / 取舍页 / 设置页一起换掉 —— 用户的原话是
 * 「模板仅仅作用于报告即可，操作页面只需要白色简约风格」。
 * 现在变量写进一份只匹配 :root[data-surface="report"] 的样式表：
 * 离开报告页，这些声明根本不生效，base.css 里的浅色令牌接管。
 *
 * 注意：四套「页面主题」已经按 §1.11 下架，所以这份样式表平时是空的 ——
 * 它只在前端确实要覆盖某些报告页变量时才被写入，保留这个作用域是为了
 * 以后报告页自己调色时不再污染操作页。data-theme 也不再需要。
 */
export type Surface = 'report' | 'workspace'

export const surface = ref<Surface>('workspace')

export function setSurface(next: Surface) {
  if (surface.value === next && document.documentElement.dataset.surface === next) return
  surface.value = next
  document.documentElement.dataset.surface = next
}

const TOKEN_STYLE_ID = 'groupreport-surface-vars'

/** 变量只作用于报告页 —— 选择器写死在这里，别在别处另开一套。 */
const TOKEN_SCOPE = ':root[data-surface="report"]'

function surfaceStyleElement(): HTMLStyleElement {
  let el = document.getElementById(TOKEN_STYLE_ID) as HTMLStyleElement | null
  if (!el) {
    el = document.createElement('style')
    el.id = TOKEN_STYLE_ID
    document.head.appendChild(el)
  }
  return el
}

/** 覆盖报告页令牌。传 undefined 表示清空覆盖，回到 base.css 的兜底深色。 */
export function applySurfaceVars(vars: Record<string, string> | undefined) {
  const el = surfaceStyleElement()
  if (!vars) {
    el.textContent = ''
    return
  }
  const decls: string[] = []
  for (const [rawKey, rawValue] of Object.entries(vars)) {
    if (!rawKey || rawValue === undefined || rawValue === null) continue
    const key = rawKey.startsWith('--') ? rawKey : '--' + rawKey
    decls.push(key + ': ' + String(rawValue) + ';')
    if (key === '--accent-2') decls.push('--accent2: ' + String(rawValue) + ';')
    if (key === '--accent') decls.push('--accent1: ' + String(rawValue) + ';')
  }
  el.textContent = TOKEN_SCOPE + ' { ' + decls.join(' ') + ' }'
}
