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
  /**
   * 分析项（207 项，键序 = 后端产出顺序）。**可选键** —— 老报告 / 没算过项级的
   * 报告里根本没有这一段，缺键必须当成「没有榜单」而不是故障。
   *
   * 旧体系里的 `leaderboards`（24 个榜）已随 PLAN-207 整体下架：榜单只有一个
   * 来源，就是这里每个 entry 的 payload。
   */
  blocks?: BlocksPayload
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

/* --------------------------------------------- 报告里的分析项（report.blocks） */
// 契约在 app/render/blocks.py。报告顶层键 `blocks` = {version, order, items, errors}：
// `order` 是展示顺序（**唯一真源**，别自己排序），`items` 是 id → 条目。
// 每个条目的行数据放在 payload 里，槽位由 prim 决定（后端 ROW_SLOTS）：
// rank/person → rows、dist → bins、series → points、calendar → cells、
// cloud → words、graph → nodes、pairs → pairs。

/** 一个分析项条目。title / unit 只在**用户改过**时才出现（后端落在条目上）。 */
export interface BlockItem {
  id: string
  /** 后端的中性 label（「按消息条数」）—— 没配趣味名时直接拿它当标题 */
  name: string
  /** 12 原语之一 */
  prim: string
  desc?: string
  /** group / person / both */
  scope?: string
  /** 这一项要不要挂进「榜单」区（后端声明字段，原样透传） */
  attach?: boolean
  tier?: string
  /** 18 个设计单元之一 */
  designUnit?: string
  /** 用户改过的标题（plan 里有 title 才有） */
  title?: string
  /** 用户改过的单位 */
  unit?: string
  payload?: Record<string, unknown>
}

/** report.blocks 的整份载荷。**缺这个键 = 这份报告没算过项级**，不是故障。 */
export interface BlocksPayload {
  version: number
  order: string[]
  items: Record<string, BlockItem>
  /** 单项失败只记在这里，不拖垮整份报告 */
  errors?: Record<string, string>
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
// 契约在 app/render/plans.py（v2）。三条铁律：
// ① plan 只存覆写字段，原始值永远在候选包里；
// ② 值级只放行 name / label / display —— value 永远不许被 plan 碰到；
// ③ v2 起没有 `boards` 段：榜级/行级/值级三层覆写**全部收进 `blocks` 条目**，
//    一条 = 一个分析项的全部覆写。

/** 一行的可改字段。只改展示，不动 value。 */
export interface PlanCell {
  name?: string
  label?: string
  display?: string
}

/**
 * 一个分析项的取舍覆写（plan v2 的唯一条目形态）。
 * 缺省 = 全用候选包原值；**没写的字段一个都不落盘**（后端 normalize 只留显式给的）。
 */
export interface PlanBlock {
  key: string
  /** false = 这一项不进报告；缺省按规格里的 defaultOn 走 */
  on?: boolean
  /** 1-based 排位，越小越靠前。**没写 = 留在原位**（后端只重排写了 order 的项） */
  order?: number
  title?: string
  unit?: string
  /** 要删的行：按 key → sender_key → uin → name → label → word → x 逐级退化寻址 */
  drop?: string[]
  /** 要提到最前的行，数组顺序即最终顺序 */
  pin?: string[]
  cells?: Record<string, PlanCell>
}

/** v1 时代的旧名（一个榜的覆写）。v2 里它与 PlanBlock 是同一个东西。 */
export type PlanBoard = PlanBlock

/**
 * 一块的逐模块配置（PLAN-SELECT §2.3）。渲染端目前只消费 unit
 * （templates/_shared/primitives.js 的 unitOf）；title 一起带着，
 * 是为了需要时不必再加一次契约。两个字段都是短文本，后端截到 60 字。
 */
export interface PageSpec {
  /** 显示单位，比如「条」「次」；缺省 = 用原语自带的值 */
  unit?: string
  /** 这块的标题覆写；缺省 = 用块自己的名字 */
  title?: string
}

/**
 * 一屏（模块化编辑器的最小单位，PLAN-207 §5.3）。
 * id 会拼进 DOM，所以后端用 PAGE_ID_RE 严格校验形状。
 */
export interface PlanPage {
  id: string
  /** 这一屏放哪些分析项。空数组 = 这一屏暂时没内容（中间屏会被引擎跳过） */
  blocks: string[]
  /** 一屏几列，1–4；缺省 = 模板里这屏的默认值 */
  columns?: number
  /**
   * 屏内每块跨几列（PLAN-SELECT §2.2）：`{ blockId: 1..columns }`。
   * **可选**，缺省 = 每块 1 列（= 加这条契约之前的行为，逐字节一致）。
   * key 必须在这一屏的 blocks 里；裁形逻辑与后端 plans.py 的 `_page_spans` 逐条对齐。
   */
  spans?: Record<string, number>
  /**
   * 逐模块配置（PLAN-SELECT §2.3）：`{ blockId: PageSpec }`。
   * **可选**，缺省 = 用块自带的值（原语自己的单位 / 标题）。
   * key 必须在这一屏的 blocks 里；裁形逻辑与后端 templates.py 的 `clip_specs`
   * 逐条对齐（plans.py 的 plan_pages 与 templates.py 的 _scene_row 共用那一份）。
   */
  specs?: Record<string, PageSpec>
  /** 排序权重，越大越靠前；缺省 = 模板里这屏的默认值 */
  weight?: number
  label?: string
  title?: string
  lede?: string
  glyph?: string
  accent?: string
}

/** 两种取舍模式（PLAN-207 §5.2）。闭集，后端认不出来就当作没写。 */
export type PlanMode = 'standard' | 'custom'

export interface Plan {
  version: number
  /** 全部覆写。**空数组等价于不写这个键** —— 没记录的项按 defaultOn 走。 */
  blocks?: PlanBlock[]
  /**
   * 这次取舍用的是哪个模板。导出时模板优先级 = 本次 query > plan.template > 默认。
   * 不写 = 沿用后端默认模板。
   */
  template?: string
  /**
   * 取舍模式：standard = 模板 standard_items 说了算（用户什么都不用动）；
   * custom = 模板集合 ∪ 兜底 − unsupported（模板没设计的项也进报告）。
   * **不写 mode = 走 v2 的逐项覆写规矩**（完全按 defaultOn，模板不参与）。
   */
  mode?: PlanMode
  /**
   * 模块化编辑器（PLAN-207 §5.3）排出来的分屏。
   * **不写 = 照模板 manifest 的 layout 排**（老行为，一个字节都不变）；
   * **空数组 = 用户把屏全删了**，是显式状态，与「没写」不是一回事。
   * 这一段只描述排版，内容永远来自候选包 + blocks 段。
   */
  pages?: PlanPage[]
}

/* ----------------------------------------------------- 分析项目录（GET /api/blocks） */
// 契约在 app/render/blocks.py：207 项 / 23 域，前端不硬编码任何一项。
// defaultOn 属于**规格**（不属于 plan）：没被 plan 记录过的项永远按它走，
// 所以将来改默认值不会把用户表过态的选择悄悄改掉。

/** 一个分析项的规格行。 */
export interface BlockSpec {
  key: string
  domain: string
  domainName: string
  name: string
  /** 12 原语之一（rank / record / …），决定怎么算、怎么画 */
  prim: string
  desc: string
  /** 一档 / 二档 / 三档（只用于取舍页默认排序） */
  tier: string
  /** 域内序号 */
  order: number
  scope: string
  /** true = 要挂在某个榜上才能画 */
  attach: boolean
  /** 改了它要重跑哪一层 */
  layer: string
  /** 实测成本（人读的字符串） */
  cost: string
  /** 设计单元（18 个之一）：原语 × 展示形态，模板按它决定「单独设计」还是「默认设计」 */
  designUnit: string
  /** 默认是否进报告；试验档（struct / cross / qa 三组）默认 false */
  defaultOn: boolean
}

/** 一个设计单元（GET /api/blocks 的 units 段里的一项）。 */
export interface DesignUnit {
  id: string
  prim: string
  name: string
  /** 展示形态的一句话描述（取舍页拿来做 title 提示） */
  form: string
  why: string
}

/** 一个域（取舍页的分组头）。 */
export interface BlockDomain {
  key: string
  name: string
  defaultOn: boolean
  count: number
}

/** GET /api/blocks 的目录（207 项 / 23 域 / 18 设计单元）。**不是** report.blocks。 */
export interface BlockCatalog {
  version: number
  domains: BlockDomain[]
  /** 18 个设计单元；老后端没有这一段时是空数组 */
  units: DesignUnit[]
  items: BlockSpec[]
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

/* ------------------------------------------------------------ 个人页（Phase I） */
// 契约在 app/render/persons.py。一张个人卡 = 「这个人在这场群聊里的样子」，
// 由三部分组成：进过前三的分析项（bests）、挂人的分析项（items）、纪录（records）。
// **切片不重算**：它只是把已经算好的分析项按人筛出来，所以字段形状必须与
// report.blocks 完全一致，前端才能复用同一套渲染。

/** 全群发言条数名次。每个人必有，是这张卡的最低保障。 */
export interface PersonVolume {
  rank: number
  /** 全群多少人参与排名 */
  of: number
  value: number
  display: string
}

/** 「这个人进过前三」的一行：哪个分析项、第几名。 */
export interface PersonBest {
  /** 分析项 id（msg.count / time.night / …） */
  id: string
  name: string
  unit: string
  rank: number
  value?: number
  display: string
}

/** 一个挂人的分析项，带着这个人的行（rank/person 是 rows，pairs 是 pairs）。 */
export interface PersonItem {
  id: string
  name: string
  desc?: string
  prim: string
  designUnit?: string
  unit?: string
  note?: string
  rows?: Record<string, unknown>[]
  pairs?: Record<string, unknown>[]
}

/** 一条「谁做到了什么」的纪录。who 是显示名 —— 切片按名字匹配。 */
export interface PersonRecord {
  id: string
  name: string
  designUnit?: string
  who?: string
  value?: number
  display?: string
  unit?: string
  note?: string
  time?: string
  text?: string
  ts?: number
}

/** 一张完整的个人卡。 */
export interface PersonCard {
  key: string
  uin: string
  name: string
  aliases: string[]
  messageCount: number
  /** 「占全群 10.3%」这种已经算好的文案，空串 = 总数为 0 算不出来 */
  share: string
  volume: PersonVolume
  bests: PersonBest[]
  items: PersonItem[]
  records: PersonRecord[]
}

/** 名单里的一行：只够画一个可点的入口。 */
export interface PersonEntry {
  /** 寻址地址（明文 uin / 假名 key / hmac 摘要，随隐私档变） */
  address: string
  name: string
  uin: string
  count: number
}

export interface PersonGroup {
  name?: string
  id?: string
  title?: string
  range?: Record<string, unknown>
  totalMessages?: number
  people?: number
}

export interface PersonList {
  report_id: string
  /** 这份报告用哪种寻址（uin / key / hmac） */
  addressing: string
  count: number
  group: PersonGroup
  persons: PersonEntry[]
}

export interface PersonDetail {
  report_id: string
  addressing: string
  group: PersonGroup
  person: PersonCard
  //: 只有 lookup（按号码查）会回它 —— 那时地址是服务端算出来的，前端得知道
  address?: string
}
