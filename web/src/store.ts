// 全局状态：一份 report + 本地设置 + 令牌作用域。
// 设计原则：所有「后端字段可能缺省」的容错都集中在这里，视图层只读规整后的数据。
//
// 这里曾经还有四套「页面主题」（BUILTIN_THEMES / applyTheme / loadThemes），
// 按 §1.11 整体下架：「主题」一词从此只指报告模板（templates/<id>/）。
// 保留下来的只有 surface 令牌分层 —— base.css 靠 data-surface 决定报告页吃深色
// 兜底令牌、操作页吃白色令牌。这一层与「换主题」无关，删了报告页会退回白底。

import { computed, reactive, ref, watch } from 'vue'
import type { Board, BoardEntry, BoardItem, BoardView, BotInfo, Report, Sender, TopWord } from './types'
import { API_BASE } from './api'

/* ------------------------------------------------------------------ 常量 */

/** 24 个榜的元信息（标题/单位/说明）。**这里不决定顺序** —— 顺序以报告文件里的
 * leaderboards 键序为准，取舍页拖动才能生效；这张表只负责给已知的 key 配文案。 */
export const BOARD_ORDER: {
  key: string
  title: string
  unit: string
  kind: BoardView['kind']
  hint: string
}[] = [
  { key: 'talkative', title: '话痨榜', unit: '条', kind: 'entries', hint: '谁最能说' },
  { key: 'characters', title: '字数榜', unit: '字', kind: 'entries', hint: '打了多少字' },
  { key: 'long_winded', title: '长文王', unit: '字', kind: 'entries', hint: '单条最长' },
  { key: 'image_lover', title: '图片狂魔', unit: '张', kind: 'entries', hint: '发了多少图' },
  { key: 'forward_king', title: '合并转发王', unit: '次', kind: 'entries', hint: '转发了多少次' },
  { key: 'replier', title: '回复狂', unit: '次', kind: 'entries', hint: '主动回复了多少条' },
  { key: 'replied', title: '被回复最多', unit: '次', kind: 'entries', hint: '被多少人回复' },
  { key: 'at_sender', title: '艾特狂', unit: '次', kind: 'entries', hint: '发出多少 @' },
  { key: 'at_received', title: '被艾特最多', unit: '次', kind: 'entries', hint: '被 @ 了多少次' },
  { key: 'emoji_king', title: '表情帝', unit: '个', kind: 'entries', hint: '发了多少表情' },
  { key: 'link_sharer', title: '链接分享王', unit: '条', kind: 'entries', hint: '分享了多少链接' },
  { key: 'night_owl', title: '深夜党', unit: '条', kind: 'entries', hint: '0–5 点还在说话' },
  { key: 'early_bird', title: '早起鸟', unit: '条', kind: 'entries', hint: '6–8 点先开口' },
  { key: 'recall', title: '手滑榜', unit: '次', kind: 'entries', hint: '撤回了多少条' },
  { key: 'storage', title: '文件大户', unit: 'MB', kind: 'entries', hint: '发的文件总共多大' },
  { key: 'image_count', title: '图片最多', unit: '张', kind: 'entries', hint: '发了多少张图' },
  { key: 'interact_sent', title: '爱互动', unit: '次', kind: 'entries', hint: '发出了多少次互动动作' },
  { key: 'interact_recv', title: '被互动', unit: '次', kind: 'entries', hint: '被互动了多少次' },
  { key: 'repeat_followers', title: '复读机', unit: '次', kind: 'entries', hint: '跟着别人复读了多少次' },
  { key: 'repeat_initiators', title: '首发王', unit: '次', kind: 'entries', hint: '一句话被多少人跟着复读' },
  { key: 'chain', title: '接龙榜', unit: '次', kind: 'chain', hint: '多人接龙最多的话题' },
  { key: 'repeat', title: '复读榜', unit: '次', kind: 'chain', hint: '同一句话被刷屏最多' },
  { key: 'meme', title: '梗榜', unit: '条', kind: 'meme', hint: '群里出现次数最多的梗' },
  { key: 'biggest_file', title: '单文件最大', unit: 'MB', kind: 'biggest_file', hint: '群里传过的最大文件' }
]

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

const SETTINGS_KEY = 'qqreport.settings.v1'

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

  const push = (key: string, board: Board) => {
    if (seen.has(key)) return
    seen.add(key)
    const entries: BoardEntry[] = Array.isArray(board.entries) ? board.entries.filter(Boolean) : []
    const items: BoardItem[] = Array.isArray(board.items) ? board.items.filter(Boolean) : []
    const kind = detectBoardKind(key, board)
    const known = BOARD_ORDER.find((b) => b.key === key)
    out.push({
      key,
      //: 后端出的 title 是**中性 label**（「按消息条数」），拿去当展示名太素。
      //: 只有用户真的改过标题（plan 里给了 title，后端打上 customTitle）才用它；
      //: 否则回退到 BOARD_ORDER 里的趣味名（话痨榜 / 长文王 / 手滑榜）。
      title: board.customTitle ? board.title || key : known?.title || board.title || key,
      unit: board.unit || known?.unit || '',
      kind,
      entries,
      items
    })
  }

  //: 顺序**以报告文件里的键序为准**，BOARD_ORDER 只提供标题/单位/说明这些元信息。
  //: 曾经这里先遍历 BOARD_ORDER 再追加未知榜 —— 于是取舍页里拖过的顺序在报告
  //: 页上被这张常量表整个覆盖掉（导出的 json 是对的，界面不认）。
  //: 老报告、本地打开的 report.json 也都是按后端生成顺序序列化的，直接照抄即可。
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

const TOKEN_STYLE_ID = 'qqreport-surface-vars'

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
