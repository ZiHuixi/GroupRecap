// report.json 数据契约（后端字段可能缺省，全部按可选处理）

export interface TimeRange {
  start?: string
  end?: string
  start_ms?: number
  end_ms?: number
  days?: number
}

export interface BotInfo {
  key?: string
  uin?: string
  name?: string
  message_count?: number
  count?: number
  reasons?: string[]
}

export interface FilterInfo {
  totalInput?: number
  kept?: number
  textMessages?: number
  textlessKept?: number
  droppedTotal?: number
  dropped?: Record<string, number>
  bots?: BotInfo[]
}

export interface IdentityInfo {
  senders?: number
  multi_card_count?: number
  merged_identities?: unknown[]
  raw_multi_card_uins?: string[]
}

export interface Meta {
  group_name?: string
  group_id?: string
  group_avatar?: string
  title?: string
  exporter?: string
  qce_version?: string
  source_file?: string
  source_bytes?: number
  streamed?: boolean
  time_range?: TimeRange
  days?: number
  total_messages?: number
  analyzed_messages?: number
  filter?: FilterInfo
  identity?: IdentityInfo
  timings?: Record<string, number>
  generated_at?: string
  warnings?: string[]
}

export interface BoardEntry {
  rank?: number
  name?: string
  uin?: string
  sender_key?: string
  value?: number
  display?: string
  message_count?: number
}

export interface ChainItem {
  text?: string
  count?: number
  senders?: number
  duration_s?: number
  start?: string
  initiator?: string
  initiator_uin?: string
  participants?: string[]
  [key: string]: unknown
}

export interface MemeItem {
  text?: string
  count?: number
  senders?: number
  span_h?: number
  days?: number
  score?: number
  verdict?: string
  first?: string
  last?: string
  slots?: { left?: string[]; right?: string[] }
  [key: string]: unknown
}

export interface BiggestFileItem {
  name?: string
  uin?: string
  filename?: string
  mb?: number
  ts?: string
  [key: string]: unknown
}

export type BoardItem = Record<string, unknown>

export interface Board {
  title?: string
  unit?: string
  entries?: BoardEntry[]
  items?: BoardItem[]
}

export interface TopWord {
  rank?: number
  word?: string
  freq?: number
  length?: number
  isSingleChar?: boolean
  isEmoji?: boolean
  topSender?: string
  topSenderName?: string
  sample?: string
}

export interface Sender {
  key?: string
  uin?: string
  name?: string
  title?: string
  aliases?: string[]
  group_cards?: string[]
  nicknames?: string[]
  remarks?: string[]
  message_count?: number
  analyzed_messages?: number
  is_bot?: boolean
}

export interface Report {
  meta?: Meta
  leaderboards?: Record<string, Board>
  topWords?: TopWord[]
  topWordsNoRepeat?: TopWord[]
  topWordsNoRepeats?: TopWord[]
  topWordsDedup?: TopWord[]
  topWordsDeduped?: TopWord[]
  topWordsExcludingRepeats?: TopWord[]
  hourDistribution?: number[]
  monthDistribution?: number[]
  weekdayDistribution?: number[]
  avatars?: Record<string, string>
  senders?: Sender[]
  [key: string]: unknown
}

export interface Theme {
  id: string
  name: string
  description?: string
  vars?: Record<string, string>
  builtin?: boolean
}

export interface BoardView {
  key: string
  title: string
  unit: string
  kind: 'entries' | 'chain' | 'meme' | 'biggest_file' | 'unknown'
  entries: BoardEntry[]
  items: BoardItem[]
}
