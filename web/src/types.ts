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
  stripped_filenames?: number
  coarsened_times?: number
}

export interface Meta {
  native_analysis?: boolean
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
  input_messages?: number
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
  /**
   * 这一行的文件名（只有少数榜有，比如 media.fileSize）。
   * 它单独占一个键而不是拼进 display：隐私裁剪按**键名**抹它，
   * 挤在 display 这种自由文本里就找不到了。
   */
  filename?: string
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
  analysis_id?: string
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

/* ------------------------------------------------------- 版式方案（plan）数据契约 */
// 契约在 app/render/layout.py（LAYOUT_VERSION = 3）。
// plan 是**用户对主题默认版式的改动记录**，不是数据筛选器：
// 报告里有哪些分析项由数据层决定，plan 只说「怎么摆」。
//
// 两种模式：
//   default = 主题的默认版式 + 按实例 id 的逐处改动（overrides）
//   custom  = 用户自己排出的一整棵版式树（items）
// 只有「插屏 / 删屏 / 拖排序」这类结构操作才会把模式切成 custom。

/** 值级操作（§2.4）：只改这一处怎么显示，永远不碰 value。 */
export interface PlanOps {
  /** 改单位（「条」「次」） */
  unit?: string;
  /** 改那句小字注 */
  note?: string;
  /** 只画前几条 */
  limit?: number;
  /** 要划掉的行，按 key 寻址；名次由数据层重排 */
  drop?: string[];
  /** 改某几行的显示文字：{ 行key: { name?/label?/who?/text? } } */
  rename?: Record<string, Record<string, string>>
}

/** 一处实例的改动（overrides 的值）。data 归数据层、options 归主题。 */
export interface PlanOverride {
  /** 换数据源：这一块改画哪一项（§5.3「换模块不切 custom」）。能不能接由后端按模块 accepts 校验 */
  source?: string;
  data?: PlanOps;
  options?: Record<string, unknown>;
  /** v5 compatibility field; the editor preserves externally authored visibility. */
  hidden?: boolean;
}

/** custom 模式里的一屏。 */
export interface PlanScreen {
  tier: 'full' | 'half' | 'third';
  /** 实例 id —— overrides 靠它定位，主题写了才稳定 */
  id?: string;
  /** full 档：这一屏就一个模块 */
  module?: string;
  /** 这一块画哪个分析项；只能取模块 accepts 里的值 */
  source?: string;
  /** half / third 档：背景模块 id（背景恒占整屏） */
  background?: string;
  /** half / third 档的槽位：模块 id 字符串，或带 source/data/options 的对象 */
  modules?: (string | PlanSlot)[];
  data?: PlanOps;
  options?: Record<string, unknown>;
  /** Ordered slot names for converting a v5 contents object back without guessing. */
  slotNames?: string[];
}

/** 背景模块里的一个槽。 */
export interface PlanSlot {
  module: string;
  source?: string;
  data?: PlanOps;
  options?: Record<string, unknown>;
  hidden?: boolean;
}

/** 一段的动效规格。字符串简写 `"rise"` 等价于 `{ name: 'rise' }`。 */
export interface MotionSpec {
  /** motions 里的语义名；分段未写 sequence 位置时的兜底 */
  name: string;
  /** 按分段内屏序号取；每项是 motions 的键，越界回退 name */
  sequence?: string[];
  /** 主题自用的参数，后端原样透传不解释 */
  params?: Record<string, unknown>;
}

/** custom 模式里的一层分段。 */
export interface PlanGroup {
  group?: string;
  items: PlanNode[];
  motion?: MotionSpec;
}

/** 版式树的一个节点：要么是组，要么是一屏。 */
export type PlanNode = PlanGroup | PlanScreen;

export interface Plan {
  version: number;
  /** 这份版式属于哪个主题。换主题后对不上，后端会记一条 issue 并回退默认版式。 */
  theme?: string;
  mode?: 'default' | 'custom';
  /** default 模式：按实例 id 的逐处改动 */
  overrides?: Record<string, PlanOverride>;
  /** custom 模式：整棵版式树 */
  items?: PlanNode[];
}

/* --------------------------------------------- 主题素材库（GET /api/templates/{id}） */
// 编辑器左栏「能拖什么」的唯一来源：模块、背景、组、过渡名全部由主题声明，
// 前端不自己发明这套集合。

/** 主题声明的一个内容模块。 */
export interface ThemeModule {
  id: string;
  kind: 'template' | 'compatible';
  tier: 'full' | 'half' | 'third';
  label?: string;
  renderer: string;
  /** 固定输入别名到分析项 ID 的映射，只供模板模块使用。 */
  inputs: Record<string, string>;
  /** 具体分析项 ID 或 prim:<原语>，只供兼容模块使用。 */
  accepts: string[];
  /** 自定义选项的声明（七种类型，由主题声明 default + label） */
  options?: Record<string, ThemeOption>;
  /** 主题给的默认值级操作 */
  data?: PlanOps;
}

/** 主题声明的一个背景模块（恒占整屏，开 2 或 3 个槽）。 */
export interface ThemeSlotModule {
  id: string;
  tier: 'half' | 'third';
  label?: string;
  renderer: string;
  slots: string[];
}

/** 主题声明的一个模块组。 */
export interface ThemeGroup {
  id: string;
  name?: string;
  /** 字符串简写或完整规格；未写则继承父段、根段回退 defaultMotion */
  motion?: MotionSpec | string;
  items: Record<string, unknown>[];
}

/** 主题声明的一个自定义选项。七种类型封死，不许放函数名或代码。 */
export interface ThemeOption {
  type: 'text' | 'longtext' | 'number' | 'range' | 'bool' | 'select' | 'color';
  label: string;
  default?: unknown;
  hint?: string;
  min?: number;
  max?: number;
  step?: number;
  choices?: { value: string; label: string }[];
}

/** 主题素材库。 */
export interface ThemeCatalog {
  modules: ThemeModule[];
  slotModules: ThemeSlotModule[];
  groups: ThemeGroup[];
  /** 主题声明的动效语义名（motions 的键） */
  motions: string[];
  defaultMotion: string;
  defaultPlan: Record<string, unknown>[];
  page: { width: number; height: number };
}

/* ------------------------------------------ 屏树（POST /api/layout/{id} 的返回） */
// 这是**后端解出来的结果**，不是用户输入。编辑器左栏的屏卡、齿轮面板、拖拽落点
// 判定全读它 —— 前端不再自己解析一遍主题清单，解析只有 app/render/layout.py 一份。

/** 一个模块实例画了哪几行。齿轮面板的「数据」页据此列出可勾掉的行。 */
export interface InstanceOutline {
  /** 承载序列的键（rows / pairs / words …）；无序列的原语为空串 */
  slot: string;
  /** 一共多少行（可能多于 rows.length，界面上要显示「显示前 N 条，共 M 条」） */
  count: number;
  rows: { key: string; label: string }[];
}

/** 屏树里的一个模块实例（已解析完：画哪一项、有哪些可调值）。 */
export interface LayoutInstance {
  module: string;
  tier: 'full' | 'half' | 'third';
  /** 这一块画的分析项 id；装饰模块为空串 */
  source: string;
  /** 那一项的原语（决定齿轮面板能开哪些操作）；装饰模块为空串 */
  prim: string;
  /** 已合并的默认值与用户改动 */
  ops: PlanOps;
  options: Record<string, unknown>;
  outline: InstanceOutline;
}

/** 屏树里的背景模块（恒占整屏，开 2 或 3 个槽）。 */
export interface LayoutBackground {
  module: string;
  tier: 'half' | 'third';
  options: Record<string, unknown>;
}

/** 屏树里的一屏。 */
export interface LayoutScene {
  id: string;
  /** 两位屏号（「01」），由后端按最终顺序编，不是 plan 里写的 */
  no: string;
  index: number;
  tier: 'full' | 'half' | 'third';
  /** 这一屏的动效（后端已按 motions 解析好 css，主题直接用） */
  motion: { name: string; css: string; params: Record<string, unknown> };
  /** 这一屏属于哪个分段（编辑器物化时靠它精确还原分段，压平后别处拿不到）。匿名分段为 "" */
  group: string;
  /** start | inside | end | cut —— 单屏分段同时是首尾，输出 cut */
  groupBoundary: 'start' | 'inside' | 'end' | 'cut';
  background: LayoutBackground | null;
  modules: LayoutInstance[];
}

/** 一条解析期问题（某屏某处引用失效之类）。编辑器直接显示，不中断。 */
export interface LayoutIssue {
  where: string;
  code: string;
  message: string;
}

/** 一种原语能做什么。键是原语名（rank / person / …）。 */
export interface PrimCapability {
  /** 开放哪几种值级操作 */
  ops: string[];
  /** 承载序列的键；无序列的原语为 null */
  slot: string | null;
  /** 可以按行改写的文本字段 */
  rename: string[];
  /** 只取前 N 条的合法区间；不许 limit 的原语为 null */
  limit: { min: number; max: number } | null;
}

/** POST /api/layout/{id} 的返回。 */
export interface LayoutResult {
  report_id: string;
  theme: string;
  mode: 'default' | 'custom';
  standard: number;
  /** 默认动效的规格（根段没写 motion 时的兜底） */
  motion: MotionSpec;
  /**
   * 舞台读数：`deck` = 成品的整屏翻页，`flat` = 编辑器里的长条预览。
   * 主题靠它决定要不要接管滚动 —— 在编辑器里接管就滚不动、也拖不出落点。
   */
  viewport: 'deck' | 'flat';
  scenes: LayoutScene[];
  issues: LayoutIssue[];
  /** 编辑器不写死任何一项能力，全照这张表生成表单 */
  capabilities: Record<string, PrimCapability>;
  /** 后端实际用的那份 plan（规范化之后），编辑器拿它对齐自己的本地状态 */
  plan: Plan | null;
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
  /** 试验档（struct / cross / qa 三组）：默认不参与计算 */
  trial: boolean
  /** v2 分析目录的具名输出；老后端没有时为 undefined，按 main 处理。 */
  outputs?: Record<string, { subject: 'person' | 'group'; prim: string; schemaRevision: number }>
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
  /** 试验档（struct / cross / qa 三组） */
  trial: boolean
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

/* ---------------------------------------------------------- 个人页视图模型 */
// 契约在 app/render/persons.py。切片是列式（item-major）：items 是列定义（165 项），
// cells 是每列的值；单卡接口把这个人那一格切出来，顺带把名次现算好（rank / of / avg）。
//**名次不落盘**：它由「整列 + items[].sort」唯一决定，存下来就是第二真源。

/** 一项的列定义。unit / note 取自对应报告块的 payload，块不存在就是空串。 */
export interface PersonSpec {
  id: string
  name: string
  unit: string
  prim: string
  scope: string
  domain: string
  /** 域的中文名（21 个域，直接拿来当分区标题） */
  domain_name: string
  tier: string
  /** 名次口径：desc / asc / absdesc / none（none = 不排名，v 恒为 null） */
  sort: string
  /** 门槛：有值的人数不到它就不给值（null = 数据不足） */
  minN: number
  desc: string
  design_unit: string
  note: string
}

/** 列式的一格（切片里一列的形状）。x 是稀疏的：只有 pid 在键里才有。 */
export interface PersonColumn {
  v: (number | null)[]
  n?: (number | null)[]
  d?: (string | null)[]
  x?: Record<string, Record<string, unknown>>
}

/** 单卡里的一格：已按 pid 切好，并带上现算的名次。 */
export interface PersonCell {
  id: string
  /** 值。null = 数据不足（样本不够或该项不排名），0 = 在这群里还没出现过 */
  v: number | null
  /** 名次（1 起）。并列共享名次、下一名跳号；v 是 null 或 sort=none 时没有 */
  rank?: number
  /** 分母：这一列有值的人数（不是全群人数） */
  of?: number
  /** 全群均值（只算有值的格）。整列全 null 时没有 */
  avg?: number
  /** 样本量：只有设了 minN 的项才有这一列 */
  n?: number | null
  /** 展示文案：只在 fmt 与 fmt_num 不同的时候才给 */
  d?: string | null
  /** 短标识：伙伴名、字形、包号、时段……最多三个键 */
  x?: Record<string, unknown>
}

/** 全群发言条数名次。 */
export interface PersonVolume {
  rank: number
  /** 全群多少人参与排名 */
  of: number
  value: number
  display: string
}

/** 名单里的一行：只够画一个可点的入口。 */
export interface PersonEntry {
  /** 切片里的下标，同时是 cells 里 x 的键 */
  pid: number
  /** 寻址地址（明文 uin / 假名 key / hmac 摘要，随隐私档变） */
  address: string
  name: string
  uin: string
  /** 发言条数 */
  count: number
}

/** 切片里的人（单卡接口给全，名单接口只给 PersonEntry 那五个字段）。 */
export interface PersonRow {
  address: string
  key: string
  uin: string
  name: string
  aliases: string[]
  /** 发言条数 */
  messages: number
  /** 占全群的比例（0~1，四位小数） */
  share: number
  volume_rank?: PersonVolume | null
}

/** 每人的作息向量：24 小时 + 7 天。算不出来的人没有这一块（后端整条丢掉）。 */
export interface PersonShape {
  /** 24 个整数，下标就是小时 */
  hour: number[]
  /** 7 个整数，下标 0 = 周一 */
  week: number[]
}

export interface PersonGroup {
  name?: string
  id?: string
  title?: string
  range?: Record<string, unknown>
  total_messages?: number
  input_messages?: number
  analyzed_messages?: number
  people?: number
  days?: number
}

/** 群级项的原始 payload（42 项，形状与 report.blocks.items[id].payload 一致）。 */
export type PersonGroupItems = Record<string, Record<string, unknown>>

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
  person: PersonRow
  /** 165 项的列定义 */
  items: PersonSpec[]
  /** 这个人的 165 个格子（与 items 一一对应，v 是 null 也照给） */
  cells: PersonCell[]
  /** 群级视角（42 项） */
  group_items: PersonGroupItems
  /** 作息向量；老切片没有这个字段，所以可选 */
  shape?: PersonShape | null
  //: 只有 lookup（按号码查）会回它 —— 那时地址是服务端算出来的，前端得知道
  address?: string
}
