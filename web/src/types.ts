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
  /** 后端 filter.bots[].messages 才是真实键名；另两个是历史兼容写法 */
  messages?: number
  message_count?: number
  count?: number
  nameHits?: number
  templateHits?: number
  hitRatio?: number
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
  renamed_nicknames?: string[]
  null_uin_messages?: number
  name_backfilled?: number
  no_identity_messages?: number
}

export interface ResourceStats {
  files?: number
  images?: number
  bytes?: number
  [key: string]: unknown
}

export interface PrivacyInfo {
  mode?: string
  hidden?: string[]
  anonymized_senders?: number
  stripped_avatars?: number
  stripped_urls?: number
  stripped_filenames?: number
  coarsened_times?: number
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
  top_n?: number
  warnings?: string[]
  resourceStats?: ResourceStats
  avatar_bytes?: number
  avatar_source_bytes?: number
  privacy?: PrivacyInfo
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
  /** 后端在用户真的改过标题时置 true —— 前端据此决定用 plan 里的标题还是回退到趣味名 */
  customTitle?: boolean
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

/** 拼词建议：两个 token 总挨在一起，可能该合成一个词（/report/{id}/words 的 pairs）。 */
export interface WordPair {
  a?: string
  b?: string
  ab?: string
  freq?: number
  pmi?: number
  h_left?: number
  h_right?: number
  len_a?: number
  len_b?: number
  both_multi?: boolean
  func_risk?: boolean
  examples?: string[]
  score?: number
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

/* ------------------------------------------------------- 取舍（plan）数据契约 */
// 契约在 app/render/plans.py。三条铁律：
// ① plan 只存覆写字段，原始值永远在候选包里；
// ② 值级只放行 name 与 display —— value 永远不许被 plan 碰到；
// ③ items 型四榜（接龙 / 复读 / 梗 / 单文件最大）v1 只支持榜级。

/** 一行的可改字段。只改展示，不动 value。 */
export interface PlanCell {
  name?: string
  display?: string
}

/** 一个榜的取舍覆写。缺省 = 全用候选包原值。 */
export interface PlanBoard {
  key: string
  /** false = 整榜不出现在报告里；缺省 true */
  on?: boolean
  /** 1-based 排位，越小越靠前 */
  order?: number
  title?: string
  unit?: string
  /** 要删的行：按 sender_key → uin → name 逐级退化寻址（与后端 _row_key 同链） */
  drop?: string[]
  /** 要提到最前的行，数组顺序即最终顺序 */
  pin?: string[]
  cells?: Record<string, PlanCell>
}

export interface Plan {
  version: number
  boards: PlanBoard[]
}


/* ------------------------------------------------- 参数注册表（§1.6 参数全开放） */
// 契约在 app/core/params.py。界面上的一行 = 一个 ParamSpec；改了哪个参数，
// 就由它的 layer 决定要重跑哪几层（见 web/src/lib/params.ts 的 expandLayers）。

export type ParamKind = 'bool' | 'int' | 'float' | 'str' | 'strings'

export interface ParamSpec {
  key: string
  group: string
  field: string
  label: string
  kind: ParamKind
  /** 1 = 常显 / 2 = 折叠在「更多参数」里 / 3 = 高级 */
  level: number
  /** 改了它要重跑哪一层：l1 / mining / finalize / stats / memes1 / memes2 / chains / wordpairs / avatars / render */
  layer: string
  unit?: string
  /** 界面显示值 = 原值 / scale（接龙窗口按小时显示就是 3600） */
  scale?: number
  hint?: string
  /** 只读项：规范位置在别处（derivedFrom），改它会报错 */
  derived?: boolean
  derivedFrom?: string
  min?: number
  max?: number
  step?: number
  default?: unknown
  value?: unknown
}

export interface ParamGroup {
  key: string
  label: string
  hint: string
  params: ParamSpec[]
}

export interface ParamLayer {
  key: string
  label: string
  /** 实测代价（秒），用来在按钮上写「重新分析（约 10 秒）」 */
  cost: number
}

export interface ParamsPayload {
  groups: ParamGroup[]
  values: Record<string, unknown>
  defaults: Record<string, unknown>
  /** 存过的「我的默认」 */
  saved: Record<string, unknown>
  levels: Record<string, number>
  layers: ParamLayer[]
  total: number
}

export interface ReanalyzeResult {
  reportId: string
  /** unchanged = 一个参数都没改，服务端没重跑 */
  stage: string
  message?: string
  changed: string[]
  layers: string[]
  estimate: number
  values: Record<string, unknown>
}
