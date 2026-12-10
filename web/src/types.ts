/* ------------------------------------------------------- 版式方案（plan）数据契约 */
// 契约在 app/compose/expand.py。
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
  /** 组合模块按输入分别隐藏记录。 */
  inputDrops?: Record<string, string[]>;
  /** 改某几行的显示文字：{ 行key: { name?/label?/who?/text? } } */
  rename?: Record<string, Record<string, string>>
}

/** 一处实例的改动（overrides 的值）。data 归数据层、options 归主题。 */
export interface PlanOverride {
  /** 换数据源：这一块改画哪一项（§5.3「换模块不切 custom」）。能不能接由后端按模块 accepts 校验 */
  source?: string;
  data?: PlanOps;
  options?: Record<string, unknown>;
  /** 实例是否隐藏。 */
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
  modules?: PlanSlot[];
  data?: PlanOps;
  options?: Record<string, unknown>;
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
  id?: string;
  group?: string;
  items?: PlanNode[];
  motion?: MotionSpec;
}

/** 版式树的一个节点：要么是组，要么是一屏。 */
export type PlanNode = PlanGroup | PlanScreen;

export interface Plan {
  personal?: Plan;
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
export type DataControl = 'unit' | 'note' | 'limit' | 'drop' | 'rename'

export interface ThemeModule {
  review?: 'primary' | 'reference';
  scope?: 'group' | 'person';
  id: string;
  tier: 'full' | 'half' | 'third';
  label?: string;
  renderer: string;
  /** 固定输入别名到分析项 ID 的映射，只供模板模块使用。 */
  inputs: Record<string, string>;
  optionalInputs?: string[];
  /** 具体分析项 ID 或 prim:<原语>，只供兼容模块使用。 */
  accepts: string[];
  /** 自定义选项的声明（七种类型，由主题声明 default + label） */
  options?: Record<string, ThemeOption>;
  /** 此模块在右栏开放的展示操作 */
  dataControls?: DataControl[];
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
  scope?: 'group' | 'person';
  id: string;
  name?: string;
  /** 字符串简写或完整规格；未写则继承父段、根段回退 defaultMotion */
  motion?: MotionSpec | string;
  items: Record<string, unknown>[];
}

/** 主题声明的一个自定义选项。七种类型封死，不许放函数名或代码。 */
export interface ThemeOption {
  section?: 'content' | 'appearance';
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
  personalPlan?: Record<string, unknown>[];
  page: { width: number; height: number };
}

/* ------------------------------------------ 屏树（POST /api/analysis/{id}/scene 的返回） */
// 这是**后端解出来的结果**，不是用户输入。编辑器左栏的屏卡、齿轮面板、拖拽落点
// 判定全读它 —— 前端不再自己解析一遍主题清单，解析只有 app/compose/expand.py 一份。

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
  name?: string;
  payload?: Record<string,unknown>;
  inputs?: Record<string,Record<string,unknown>>;
  slot?: string;
  slotIndex?: number;
  module: string;
  tier: 'full' | 'half' | 'third';
  /** 这一块画的分析项 id；装饰模块为空串 */
  source: string;
  /** 那一项的原语（决定齿轮面板能开哪些操作）；装饰模块为空串 */
  prim: string;
  /** 已合并的默认值与用户改动 */
  ops: PlanOps;
  options: Record<string, unknown>;
  optionDefaults?: Record<string, unknown>;
  dataDefaults?: PlanOps;
  outline: InstanceOutline;
  inputOutlines?: Record<string, InstanceOutline>;
  sourceChoices?: string[];
  copy?: {
    slots: Record<string, CopySlot>;
    texts: Record<string, Record<string, string>>;
    fingerprints: Record<string, string>;
  };
}

export interface CopySlot {
  targetChars?: number;
  label: string;
  position: string;
  purpose: string;
  minChars?: number;
  maxChars: number;
  inputs?: string[];
  reportFields?: string[];
  maxRows?: number;
  allowEmpty?: boolean;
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
  sectionIndex: number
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

/** POST /api/analysis/{id}/scene 的返回。 */
export interface LayoutResult {
  scope: 'group' | 'person';
  member: string | null;
  theme: string;
  mode: 'default' | 'custom';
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
// 具名输出由后端 catalog 提供，展示投影见 app/view/blocks.py。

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
  /** 试验档（struct / cross / qa 三组）：默认不参与计算 */
  trial: boolean
  /** 分析目录声明的具名输出。 */
  outputs: Record<string, { subject: 'person' | 'group'; prim: string; schemaRevision: number }>
}

/** 一个域（取舍页的分组头）。 */
export interface BlockDomain {
  key: string
  name: string
  /** 试验档（struct / cross / qa 三组） */
  trial: boolean
  count: number
}

/** GET /api/blocks 的目录（当前分析项与域）。**不是** report.blocks。 */
export interface BlockCatalog {

  domains: BlockDomain[]
  items: BlockSpec[]
}


/* ------------------------------------------------- 参数注册表（§1.6 参数全开放） */
// 参数属于分析项，控件只读取声明。

export type ParamKind = 'bool' | 'int' | 'float' | 'str' | 'strings'

export interface ParamSpec {
  key: string
  group: string
  field: string
  label: string
  kind: ParamKind
  /** 1 = 常显 / 2 = 折叠在「更多参数」里 / 3 = 高级 */
  level: number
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

export interface ParamsPayload {
  groups: ParamGroup[]
  values: Record<string, unknown>
  defaults: Record<string, unknown>
  /** 存过的「我的默认」 */
  saved: Record<string, unknown>
  total: number
}
