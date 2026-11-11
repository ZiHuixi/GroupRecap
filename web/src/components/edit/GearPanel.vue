<script setup lang="ts">
// 齿轮面板（REPORT-TEMPLATE-EDITOR-STANDARD §5.4.3）：「数据」页 + 「外观」页。
//
// 一条铁律：**编辑器不认识任何具体字段。**
//   · 「数据」页只按 capability.ops 里列出的操作渲染。谁能开哪几种操作由数据层
//     决定（app/view/ops.py 的 OPS / LIMIT_RANGE / RENAME_FIELDS），
//     这里不判断原语，也不认识任何一个分析项 id。
//   · 「外观」页只按 module.options 声明的七个类型渲染。选项键、标签、默认值都由
//     主题清单决定（app/compose/expand.py 的 options_schema / default_options）。
// 主题加一个选项、数据层开一种操作，本文件一行都不用改。
//
// 本组件是纯展示 + 收集：不发请求、不碰 plan。改动一律 emit('patch', patch)，
// 交回父组件，由它写进 plan.overrides 后重新解一遍屏树。
//
// 空值不写进 plan：空串 / 空数组 / 空对象 / 恰好等于主题默认值的选项都省掉。
// plan 里留一条空覆写等于把「没改过」记成「改过」，会让「改回主题默认」一直亮着。
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import type { LayoutInstance, PlanOps, PrimCapability, ThemeModule, ThemeOption } from '../../types'

/** 一处实例的改动。三支都能单独出现：undefined = 这一支不动。 */
export interface GearPatch {
  /** 换数据源（§5.3「换模块不切 custom」）。后端会按模块 accepts 再校验一遍 */
  source?: string
  data?: PlanOps
  options?: Record<string, unknown>
}

/** 「用哪一项」下拉的一个候选。 */
export interface GearSource {
  id: string
  label: string
}

const props = defineProps<{
  embedded?: boolean
  rowLabels?: Record<string,string>
  /** 面板是否打开（父组件控制） */
  open: boolean
  /** 齿轮点的那一处实例：fetchLayout() 的 scenes[].modules[] */
  instance: LayoutInstance | null
  /** 这一处原语的能力表：fetchLayout() 的 capabilities[instance.prim]；装饰模块为 null */
  capability: PrimCapability | null
  /** 主题清单里同 id 的模块定义：fetchTemplateDetail() 的 catalog.modules；取不到为 null */
  module: ThemeModule | null
  /** 齿轮图标的视口坐标，面板贴着它摆 */
  anchor: { x: number; y: number }
  /**
   * 「用哪一项」的候选池：父组件按模块 accepts 展开成具体的分析项。
   * prim:xxx 在 accepts 里是「任何该原语的项目」，由父组件摊平成一个个 id 传进来 ——
   * 面板不认识原语，也不认识分析项。
   */
  sources?: GearSource[]
}>()

const emit = defineEmits<{
  (e: 'review'): void
  (e: 'update:open', open: boolean): void
  /** 一处实例的改动，三支各自独立 */
  (e: 'patch', patch: GearPatch): void
  /** 这一处改回主题默认（整条覆写删掉） */
  (e: 'reset'): void
}>()

/* ---------------------------------------------------------------- 长量 */

/** 用户手打文字的上限，与 values.py 的 MAX_TEXT 对齐。 */
const TEXT_MAX = 120
/** 单位那一格的实际上限，与 values.py 里 _text(..., 24) 对齐。 */
const UNIT_MAX = 24

/** 数据页的固定顺序：不看后端数组顺序，四个操作永远按这个次序排。 */
const OP_ORDER = ['caption', 'limit', 'drop', 'rename'] as const
type OpKey = (typeof OP_ORDER)[number]

/* ---------------------------------------------------------------- 能力（数据页） */

/** 这一处开了哪几种操作 —— 只认 capability 里列出来的，一个都不自己发明。 */
const dataOps = computed<OpKey[]>(() => {
  const listed = props.capability?.ops ?? []
  return OP_ORDER.filter((key) => listed.includes(key))
})

const hasCaption = computed(() => dataOps.value.includes('caption'))
const canDrop = computed(() => dataOps.value.includes('drop'))
/** 只取第一个可改写字段名：改哪一列由数据层说，不由这里猜。 */
const renameField = computed<string>(() => (dataOps.value.includes('rename') ? props.capability?.rename?.[0] ?? '' : ''))
const canRename = computed(() => !!renameField.value)

/** limit 的合法区间；能力表说没有就是不许 limit，控件整块不出现。 */
const limitSpan = computed(() => (dataOps.value.includes('limit') ? props.capability?.limit ?? null : null))

/** 这一处画了哪些行（后端只回 key + label，不回数值 —— 面板不需要数值）。 */
const outlineRows = computed(() => {
  const rows = [...(props.instance?.outline?.rows ?? [])]
  for (const key of dropDraft.value) if (!rows.some(row => row.key === key)) rows.push({key,label:props.rowLabels?.[key] || key})
  return rows
})
const outlineCount = computed(() => props.instance?.outline?.count ?? 0)
/** 后端按上限截断了行清单时要如实说一声「还有多少没列出来」。 */
const rowsHidden = computed(() => Math.max(0, outlineCount.value - outlineRows.value.length))

/* ------------------------------------------------ 数据页：用哪一项（source） */

/** 「用哪一项」的候选池。父组件按模块 accepts 摊平后传进来，这里不认识任何分析项。 */
const sourceChoices = computed<GearSource[]>(() => props.sources ?? [])
/** 只有一个候选（或没有）就不显示下拉 —— 没得挑的东西不该占地方。 */
const canSource = computed(() => sourceChoices.value.length > 1)
/** 正在选的那一项。空串 = 跟实例走（父组件回灌后立刻被真值顶掉）。 */
const sourceDraft = ref('')
const sourceValue = computed(() => sourceDraft.value || props.instance?.source || '')

function onSource(event: Event) {
  const el = event.target as HTMLSelectElement | null
  if (!el) return
  sourceDraft.value = el.value
  emit('patch', { source: el.value })
}

const canData = computed(
  () =>
    canSource.value || hasCaption.value || !!limitSpan.value || canDrop.value || canRename.value || contentOptions.value.length>0
)

/* ---------------------------------------------------------------- 外观（选项） */

interface OptionRow {
  key: string
  spec: ThemeOption
}

/** 选项键完全来自主题；顺序也照主题清单里的顺序，不排序。 */
const optionRows = computed<OptionRow[]>(() => {
  const schema = props.module?.options
  if (!schema) return []
  return Object.keys(schema).map((key) => ({ key, spec: schema[key] }))
})

const contentOptions = computed(()=>optionRows.value.filter(row=>row.spec.section==='content'))
const appearanceOptions = computed(()=>optionRows.value.filter(row=>row.spec.section!=='content'))
const activeOptions = computed(()=>activeTab.value==='data'?contentOptions.value:appearanceOptions.value)
const canLook = computed(() => appearanceOptions.value.length > 0)

/* ---------------------------------------------------------------- 本地草稿 */
// 真值是 props（父组件重新解屏树后会回灌），这里只存「正在编辑的态」，
// 免得父组件还没来得及回灌时输入框被旧值顶回去。

/** 面板是否已经量过尺寸并摆好位置（量完才显形，避免先在 (0,0) 闪一下）。 */
const placed = ref(false)
const pos = ref({ left: 0, top: 0 })
/** 正在编辑哪一格：外部值回灌时跳过它，否则打字打到一半会被顶回去。 */
const focusKey = ref('')
/** 上一次同步时的实例身份：只有换了实例才重置页签，父组件重解屏树不该把用户弹回「数据」。 */
let syncedKey = ''

const unitDraft = ref('')
const noteDraft = ref('')
const limitDraft = ref(0)
/**
 * 进面板时 ops.limit 的**原值**（合并了主题默认与用户覆写，分不清谁给的）。
 * undefined = 这一处从来没有过 limit。
 * 收改动时靠它决定要不要交 limit —— 见 buildOps 里的注释。
 */
let limitBaseline: number | undefined
/** 进面板时滑块的落点；用户拖回原处就当没动过。 */
let limitStart = 0
/** 数字输入格的原样文本：边打边收数字会把「1.」这类中间态规整掉。 */
const limitText = ref('')
const dropDraft = ref<string[]>([])
const renameDraft = ref<Record<string, Record<string, string>>>({})
const optionsDraft = ref<Record<string, unknown>>({})
const tab = ref<'data' | 'look'>('data')

const activeTab = computed<'data' | 'look'>(() => {
  if (tab.value === 'look' && canLook.value) return 'look'
  if (canData.value) return 'data'
  return canLook.value ? 'look' : 'data'
})

/** 选项没写默认值时的兜底：让每种控件都有一个可显示的初始值。 */
function optionDefault(spec: ThemeOption): unknown {
  if (spec.default !== undefined && spec.default !== null) return spec.default
  switch (spec.type) {
    case 'bool':
      return false
    case 'number':
    case 'range':
      return typeof spec.min === 'number' ? spec.min : 0
    case 'select':
      return spec.choices && spec.choices.length ? spec.choices[0].value : ''
    default:
      return ''
  }
}

function cloneRename(raw: PlanOps['rename']): Record<string, Record<string, string>> {
  const out: Record<string, Record<string, string>> = {}
  if (!raw || typeof raw !== 'object') return out
  for (const key of Object.keys(raw)) {
    const patch = raw[key]
    if (!patch || typeof patch !== 'object') continue
    const fields: Record<string, string> = {}
    for (const field of Object.keys(patch)) {
      const text = patch[field]
      if (typeof text === 'string' && text) fields[field] = text
    }
    if (Object.keys(fields).length) out[key] = fields
  }
  return out
}

/** 这一处实例的身份。LayoutInstance 没有 id，只能靠这四个字段认。 */
function instanceKey(): string {
  const inst = props.instance
  if (!inst) return ''
  return [inst.module, inst.prim, inst.tier, inst.source].join('\u0000')
}

/**
 * 把 props 摊进本地草稿。
 *
 * 每一格改动都会 emit 出去、父组件重新解屏树、再从这里回灌一遍 props。
 * 所以回灌**不能**覆盖用户正在敲的那一格：onUnit 交出去的是 trim 过的值，
 * 回灌下来会把刚敲的空格吃掉（「张 三」永远打不成）；数字格会把「1.」规整掉。
 * focusKey 记下当前焦点，回灌时跳过它。
 */
function syncFromProps() {
  const signature = instanceKey()
  const switched = signature !== syncedKey
  syncedKey = signature

  const ops = props.instance?.ops ?? {}

  if (focusKey.value !== 'unit') unitDraft.value = typeof ops.unit === 'string' ? ops.unit : ''
  if (focusKey.value !== 'note') noteDraft.value = typeof ops.note === 'string' ? ops.note : ''

  const span = limitSpan.value
  const stored = typeof ops.limit === 'number' && Number.isFinite(ops.limit) ? ops.limit : undefined
  const limit = stored ?? (span ? span.max : 0)
  //: 基准只在「换了一处实例」时记一次。每轮回灌都重记的话，用户拖过之后基准就跟着变了，
  //: 后面就分不清「本来就有值」和「这次刚拖出来的」。
  if (switched) {
    limitBaseline = stored
    limitStart = limit
  }
  limitDraft.value = limit
  if (focusKey.value !== 'limit') limitText.value = String(limit)

  //: 换数据源之后父组件会重新解屏树、回灌新的 instance.source，这里跟着它走。
  if (focusKey.value !== 'source') sourceDraft.value = props.instance?.source || ''

  dropDraft.value = Array.isArray(ops.drop) ? [...ops.drop] : []
  //: 正在改某一行名字时别整表重来 —— 那会把同一次输入里刚 trim 掉的部分又抹一次。
  if (!focusKey.value.startsWith('rename:')) renameDraft.value = cloneRename(ops.rename)

  const draft: Record<string, unknown> = {}
  for (const row of optionRows.value) {
    const editing = focusKey.value === 'opt:' + row.key
    if (editing && row.key in optionsDraft.value) {
      //: 这一格正在敲，保留草稿里的原样文本，别被回灌的取值规整掉。
      draft[row.key] = optionsDraft.value[row.key]
      continue
    }
    const current = props.instance?.options?.[row.key]
    draft[row.key] = current === undefined || current === null ? optionDefault(row.spec) : current
  }
  optionsDraft.value = draft

  //: 只有换了实例才重置页签。父组件每次重新解屏树都会回灌一份新对象，
  //: 无条件重置会把用户刚点的「外观」又弹回「数据」。
  if (switched) {
    tab.value = canData.value ? 'data' : 'look'
    if (props.open) void nextTick(place)
  }
}

watch(() => [props.instance, props.module, props.capability] as const, () => syncFromProps(), { immediate: true })

/* ---------------------------------------------------------------- 数据页：收改动 */

function clampLimit(value: number): number {
  const span = limitSpan.value
  const raw = Number.isFinite(value) ? Math.round(value) : span ? span.max : 0
  if (!span) return raw
  return Math.min(span.max, Math.max(span.min, raw))
}

/**
 * 把当前控件拼成**整份** PlanOps。
 *
 * 空值一律省掉：unit / note 空串不传（后端 _text 也是这个语义 —— 空串等于没改），
 * drop 空数组不传，rename 空对象不传。limit 例外：滑块恒有一个具体数字，照实带上，
 * 后端会再按区间与行数收一遍。
 */
function buildOps(): PlanOps {
  const ops: PlanOps = {}

  if (hasCaption.value) {
    const unit = unitDraft.value.trim().slice(0, UNIT_MAX)
    if (unit) ops.unit = unit
    const note = noteDraft.value.trim().slice(0, TEXT_MAX)
    if (note) ops.note = note
  }

  //: limit 只在两种情况下交出去：
  //:   · 这一处原本就有 limit —— 不带上会把用户既有的覆写抹掉；
  //:   · 用户真的动过滑块 —— 原本没有 limit 时无条件带上，等于凭空造一条
  //:     「只显示 max 条」的覆写，行数超过上限的（词云上限 200）会被悄悄截断。
  if (limitSpan.value) {
    const value = clampLimit(limitDraft.value)
    if (limitBaseline !== undefined || value !== limitStart) ops.limit = value
  }

  //: drop 只按面板上出现过的行来勾，但**保留**清单里没有的那几行的旧 key ——
  //: 后端只回前 N 条，把没列出来的划掉记录一并抹掉等于偷偷恢复它们。
  if (canDrop.value && dropDraft.value.length) ops.drop = [...dropDraft.value]

  if (canRename.value) {
    const table: Record<string, Record<string, string>> = {}
    for (const key of Object.keys(renameDraft.value)) {
      const patch = renameDraft.value[key]
      if (!patch) continue
      const fields: Record<string, string> = {}
      for (const field of Object.keys(patch)) {
        const text = (patch[field] ?? '').trim().slice(0, TEXT_MAX)
        if (text) fields[field] = text
      }
      if (Object.keys(fields).length) table[key] = fields
    }
    if (Object.keys(table).length) ops.rename = table
  }

  return ops
}

function pushData() {
  emit('patch', { data: buildOps() })
}

/*: 焦点进出。回灌时靠它判断「这一格正在敲，先别覆盖」；
   失焦后再把本地草稿归一成真正交出去的样子，免得显示带尾空格而存的是去掉的。 */
function onFocus(key: string) {
  focusKey.value = key
}

function onBlur(key: string, event?: Event) {
  if (focusKey.value === key) focusKey.value = ''
  if (key === 'unit') unitDraft.value = unitDraft.value.trim().slice(0, UNIT_MAX)
  else if (key === 'note') noteDraft.value = noteDraft.value.trim().slice(0, TEXT_MAX)
  else if (key.startsWith('rename:')) {
    const rowKey = key.slice('rename:'.length)
    const field = renameField.value
    const patch = renameDraft.value[rowKey]
    if (!field || !patch) return
    const text = (patch[field] ?? '').trim().slice(0, TEXT_MAX)
    const next = { ...patch }
    if (text) next[field] = text
    else delete next[field]
    const table = { ...renameDraft.value }
    if (Object.keys(next).length) table[rowKey] = next
    else delete table[rowKey]
    renameDraft.value = table
  } else if (key.startsWith('opt:')) {
    const optKey = key.slice('opt:'.length)
    const row = optionRows.value.find((item) => item.key === optKey)
    if (!row || (row.spec.type !== 'number' && row.spec.type !== 'range')) return
    //: 数字格被敲成「abc」「--」时 onOptionNumber 会直接 return，草稿停在旧值，
    //: 而输入框里留着那段废文本。这里按草稿把 DOM 拉回去 —— 不能靠重新赋值草稿，
    //: Vue 发现新旧 vnode 的 :value 相同会整段跳过，输入框不会自己恢复。
    const el = event?.target as HTMLInputElement | null
    if (el) el.value = String(numberValue(optKey))
  }
}

function onUnit(event: Event) {
  const el = event.target as HTMLInputElement | null
  const next = el ? el.value.slice(0, UNIT_MAX) : ''
  if (next === unitDraft.value) return
  unitDraft.value = next
  pushData()
}

function onNote(event: Event) {
  const el = event.target as HTMLTextAreaElement | null
  const next = el ? el.value.slice(0, TEXT_MAX) : ''
  if (next === noteDraft.value) return
  noteDraft.value = next
  pushData()
}

function applyLimit(next: number) {
  const clamped = clampLimit(next)
  if (clamped === limitDraft.value) return
  limitDraft.value = clamped
  limitText.value = String(clamped)
  pushData()
}

/** 滑块：值恒在区间内，直接收。 */
function onLimitSlide(event: Event) {
  const el = event.target as HTMLInputElement | null
  if (el) applyLimit(Number(el.value))
}

/**
 * 数字格：边打边规整会把「1」「16」打坏（先输的 1 被下限顶成 2，再补 6 就成了 26），
 * 所以中途只在不越界时收值，越界的中间态留到失焦再夹回来。
 */
function onLimitTyped(event: Event) {
  const el = event.target as HTMLInputElement | null
  if (!el) return
  limitText.value = el.value
  const raw = Number(el.value)
  if (!Number.isFinite(raw)) return
  const span = limitSpan.value
  if (span && (raw < span.min || raw > span.max)) return
  applyLimit(raw)
}

function onLimitBlur() {
  const raw = Number(limitText.value)
  applyLimit(Number.isFinite(raw) ? raw : limitDraft.value)
  limitText.value = String(limitDraft.value)
  onBlur('limit')
}

function isDropped(key: string): boolean {
  return dropDraft.value.includes(key)
}

function toggleDrop(key: string) {
  const set = new Set(dropDraft.value)
  if (set.has(key)) set.delete(key)
  else set.add(key)
  dropDraft.value = [...set]
  pushData()
}

function renameValue(key: string): string {
  const field = renameField.value
  if (!field) return ''
  const patch = renameDraft.value[key]
  return patch ? patch[field] ?? '' : ''
}

function onRename(key: string, event: Event) {
  const field = renameField.value
  if (!field) return
  const el = event.target as HTMLInputElement | null
  const text = el ? el.value.slice(0, TEXT_MAX) : ''
  const patch: Record<string, string> = { ...(renameDraft.value[key] ?? {}) }
  //: 空字符串 = 这一列不改了，把 key 从表里摘掉（后端也是空串即忽略）。
  if (text.trim()) patch[field] = text
  else delete patch[field]
  const table = { ...renameDraft.value }
  if (Object.keys(patch).length) table[key] = patch
  else delete table[key]
  renameDraft.value = table
  pushData()
}

/* ---------------------------------------------------------------- 外观页：收改动 */

function sameValue(a: unknown, b: unknown): boolean {
  return a === b
}

/** 只把**跟主题默认值不一样**的键交出去；全都一样就交一个空对象（= 没有覆写）。 */
function changedOptions(draft: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {}
  for (const row of optionRows.value) {
    if (!sameValue(draft[row.key], optionDefault(row.spec))) out[row.key] = draft[row.key]
  }
  return out
}

function setOption(key: string, value: unknown) {
  const next = { ...optionsDraft.value, [key]: value }
  optionsDraft.value = next
  emit('patch', { options: changedOptions(next) })
}

function textValue(key: string): string {
  const value = optionsDraft.value[key]
  if (value === undefined || value === null) return ''
  return typeof value === 'string' ? value : String(value)
}

function numberValue(key: string): number {
  const value = optionsDraft.value[key]
  if (typeof value === 'number' && Number.isFinite(value)) return value
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : 0
}

function boolValue(key: string): boolean {
  return optionsDraft.value[key] === true
}

function selectValue(key: string): string {
  return textValue(key)
}

/** 颜色控件只认 #rrggbb，别的写法（rgb()、颜色名）留给旁边那格文本框。 */
function colorValue(key: string): string {
  const text = textValue(key).trim()
  return /^#[0-9a-f]{6}$/i.test(text) ? text : '#000000'
}

function onOptionText(key: string, event: Event) {
  const el = event.target as HTMLInputElement | HTMLTextAreaElement | null
  setOption(key, el ? el.value : '')
}

function onOptionNumber(key: string, event: Event) {
  const el = event.target as HTMLInputElement | null
  if (!el) return
  const raw = Number(el.value)
  if (!Number.isFinite(raw)) return
  setOption(key, raw)
}

function onOptionBool(key: string, event: Event) {
  const el = event.target as HTMLInputElement | null
  setOption(key, !!el && el.checked)
}

function onOptionSelect(key: string, event: Event) {
  const el = event.target as HTMLSelectElement | null
  setOption(key, el ? el.value : '')
}

function onOptionColor(key: string, event: Event) {
  const el = event.target as HTMLInputElement | null
  setOption(key, el ? el.value : '')
}

/* ---------------------------------------------------------------- 定位 / 关闭 */

const panelEl = ref<HTMLElement | null>(null)
const GAP = 8

/** 贴着 anchor 摆；右侧放不下翻到左边，下方放不下翻到上方，最后再夹进视口。 */
function place() {
  const el = panelEl.value
  if (!el) return
  const width = el.offsetWidth
  const height = el.offsetHeight
  if (!width || !height) return
  const vw = window.innerWidth
  const vh = window.innerHeight
  let left = props.anchor.x
  let top = props.anchor.y

  if (left + width + GAP > vw) left = props.anchor.x - width
  if (left < GAP) left = GAP
  if (left + width + GAP > vw) left = Math.max(GAP, vw - width - GAP)

  if (top + height + GAP > vh) top = props.anchor.y - height
  if (top < GAP) top = GAP
  if (top + height + GAP > vh) top = Math.max(GAP, vh - height - GAP)

  pos.value = { left, top }
  placed.value = true
}

function onDocMouseDown(event: MouseEvent) {
  if (props.embedded) return
  const el = panelEl.value
  const target = event.target as Node | null
  if (!el || !target) return
  if (el.contains(target)) return
  emit('update:open', false)
}

function onKeyDown(event: KeyboardEvent) {
  if (event.key !== 'Escape') return
  emit('update:open', false)
}

let bound = false
let resizer: ResizeObserver | null = null

function bind() {
  if (props.embedded) return
  if (bound) return
  bound = true
  document.addEventListener('mousedown', onDocMouseDown, true)
  document.addEventListener('keydown', onKeyDown, true)
  window.addEventListener('resize', place)
  window.addEventListener('scroll', place, true)
  const el = panelEl.value
  if (el && typeof ResizeObserver !== 'undefined') {
    resizer = new ResizeObserver(() => place())
    resizer.observe(el)
  }
}

function unbind() {
  if (!bound) return
  bound = false
  document.removeEventListener('mousedown', onDocMouseDown, true)
  document.removeEventListener('keydown', onKeyDown, true)
  window.removeEventListener('resize', place)
  window.removeEventListener('scroll', place, true)
  resizer?.disconnect()
  resizer = null
}

watch(
  () => props.open,
  async (open) => {
    if (!open) {
      placed.value = false
      unbind()
      return
    }
    //: 每次打开都当作「换了一处」重新立基准。LayoutInstance 没有 id，光靠
    //: module/prim/tier/source 认不出同一屏里的两个同源实例，打开这一刻是最可靠的信号。
    syncedKey = ''
    syncFromProps()
    placed.value = false
    await nextTick()
    place()
    bind()
  },
  { immediate: true }
)

//: 换锚点 / 换页签都会改尺寸与落点，重新量一次。
watch(() => [props.anchor.x, props.anchor.y] as const, () => {
  if (props.open) place()
})
watch(activeTab, () => {
  if (props.open) void nextTick(place)
})

onBeforeUnmount(unbind)

/* ---------------------------------------------------------------- 标题 */

const title = computed(() => props.module?.label || props.instance?.module || '这一处')
const sourceLabel = computed(() => {
  const source = props.instance?.source ?? ''
  return sourceChoices.value.find((row) => row.id === source)?.label || source
})
</script>

<template>
  <Teleport to="body" :disabled="embedded">
    <div
      v-if="open"
      ref="panelEl"
      class="gear-panel"
      :class="{ placed: placed || embedded, embedded }"
      :style="embedded ? {} : { left: pos.left + 'px', top: pos.top + 'px' }"
      :role="embedded ? 'region' : 'dialog'"
      aria-label="这一处的设置"
    >
      <header class="gp-head">
        <div class="gp-title">
          <b class="gp-name">{{ title }}</b>
          <span v-if="sourceLabel" class="pill gp-source" :title="sourceLabel">{{ sourceLabel }}</span>
        </div>
        <button class="gp-close" type="button" title="关闭（Esc）" @click="emit('update:open', false)">✕</button>
      </header>

      <div v-if="canData || canLook" class="gp-tabs" role="tablist">
        <button
          v-if="canData"
          type="button"
          class="gp-tab"
          :class="{ on: activeTab === 'data' }"
          role="tab"
          :aria-selected="activeTab === 'data'"
          @click="tab = 'data'"
        >展示内容</button>
        <button
          v-if="canLook"
          type="button"
          class="gp-tab"
          :class="{ on: activeTab === 'look' }"
          role="tab"
          :aria-selected="activeTab === 'look'"
          @click="tab = 'look'"
        >外观</button>
      </div>

      <div class="gp-body">
        <button v-if="instance?.source || Object.keys(module?.inputs || {}).length" class="btn btn-sm" type="button" @click="emit('review')">校对本项统计数据</button>
        <p v-if="canDrop" class="gp-hint">这里仅调整展示。隐藏的记录保留原统计名次，后续记录自动补位；识别错了的账号或词语请进入数据校对。</p>
        <template v-if="activeOptions.length">
          <div
            v-for="row in activeOptions"
            :key="row.key"
            class="gp-field"
            :class="{ 'gp-bool': row.spec.type === 'bool' }"
          >
            <span class="gp-label">{{ row.spec.label || row.key }}</span>

            <input
              v-if="row.spec.type === 'text'"
              class="input"
              type="text"
              :aria-label="row.spec.label || row.key"
              :value="textValue(row.key)"
              @input="onOptionText(row.key, $event)"
              @focus="onFocus('opt:' + row.key)"
              @blur="onBlur('opt:' + row.key, $event)"
            />

            <textarea
              v-else-if="row.spec.type === 'longtext'"
              class="input gp-area"
              rows="3"
              :aria-label="row.spec.label || row.key"
              :value="textValue(row.key)"
              @input="onOptionText(row.key, $event)"
              @focus="onFocus('opt:' + row.key)"
              @blur="onBlur('opt:' + row.key, $event)"
            ></textarea>

            <input
              v-else-if="row.spec.type === 'number'"
              class="input"
              type="number"
              :min="row.spec.min"
              :max="row.spec.max"
              :step="row.spec.step"
              :aria-label="row.spec.label || row.key"
                :value="numberValue(row.key)"
              @input="onOptionNumber(row.key, $event)"
              @focus="onFocus('opt:' + row.key)"
              @blur="onBlur('opt:' + row.key, $event)"
            />

            <div v-else-if="row.spec.type === 'range'" class="gp-limit">
              <input
                type="range"
                class="gp-range"
                :min="row.spec.min ?? 0"
                :max="row.spec.max ?? 100"
                :step="row.spec.step ?? 1"
                :aria-label="row.spec.label || row.key"
                :value="numberValue(row.key)"
                @input="onOptionNumber(row.key, $event)"
              />
              <span class="gp-readout num">{{ numberValue(row.key) }}</span>
            </div>

            <label v-else-if="row.spec.type === 'bool'" class="gp-check">
              <input type="checkbox" :checked="boolValue(row.key)" @change="onOptionBool(row.key, $event)" />
              <span>{{ boolValue(row.key) ? '开' : '关' }}</span>
            </label>

            <select
              v-else-if="row.spec.type === 'select'"
              class="input"
              :value="selectValue(row.key)"
              @change="onOptionSelect(row.key, $event)"
            >
              <option v-for="choice in row.spec.choices ?? []" :key="choice.value" :value="choice.value">
                {{ choice.label || choice.value }}
              </option>
            </select>

            <div v-else-if="row.spec.type === 'color'" class="gp-color">
              <input
                type="color"
                class="gp-swatch"
                :value="colorValue(row.key)"
                @input="onOptionColor(row.key, $event)"
                @focus="onFocus('opt:' + row.key)"
                @blur="onBlur('opt:' + row.key, $event)"
              />
              <input
                class="input"
                type="text"
                :aria-label="row.spec.label || row.key"
              :value="textValue(row.key)"
                @input="onOptionText(row.key, $event)"
                @focus="onFocus('opt:' + row.key)"
                @blur="onBlur('opt:' + row.key, $event)"
              />
            </div>

            <p v-if="row.spec.hint" class="gp-hint">{{ row.spec.hint }}</p>
          </div>
        </template>


        <!-- 数据页：只画 capability 开出来的操作，顺序固定 caption / limit / drop / rename -->
        <template v-if="activeTab === 'data' && canData">
          <label v-if="canSource" class="gp-field">
            <span class="gp-label">用哪一项</span>
            <select class="select" :value="sourceValue" @change="onSource">
              <option v-for="row in sourceChoices" :key="row.id" :value="row.id">
                {{ row.label || row.id }}
              </option>
            </select>
          </label>

          <label v-if="hasCaption" class="gp-field">
            <span class="gp-label">单位</span>
            <input
              class="input"
              type="text"
              :value="unitDraft"
              :maxlength="UNIT_MAX"
              placeholder="留空则不改"
              @input="onUnit"
              @focus="onFocus('unit')"
              @blur="onBlur('unit', $event)"
            />
          </label>

          <label v-if="hasCaption" class="gp-field">
            <span class="gp-label">小字注</span>
            <textarea
              class="input gp-area"
              rows="2"
              :value="noteDraft"
              :maxlength="TEXT_MAX"
              placeholder="留空则不改"
              @input="onNote"
              @focus="onFocus('note')"
              @blur="onBlur('note', $event)"
            ></textarea>
          </label>

          <div v-if="limitSpan" class="gp-field">
            <span class="gp-label">展开后最多显示</span>
            <div class="gp-limit">
              <input
                type="range"
                class="gp-range"
                :min="limitSpan.min"
                :max="limitSpan.max"
                step="1"
                :value="limitDraft"
                @input="onLimitSlide"
              />
              <input
                class="input gp-num"
                type="number"
                :min="limitSpan.min"
                :max="limitSpan.max"
                step="1"
                aria-label="展开后最多显示"
                :value="limitText"
                @input="onLimitTyped"
                @focus="onFocus('limit')"
                @blur="onLimitBlur"
              />
            </div>
          </div>

          <div v-if="canDrop" class="gp-field">
            <span class="gp-label">不展示的记录</span>
            <div v-if="outlineRows.length" class="gp-rows">
              <label
                v-for="(row, index) in outlineRows"
                :key="row.key + '#' + index"
                class="gp-row"
                :class="{ off: isDropped(row.key) }"
              >
                <input type="checkbox" :checked="isDropped(row.key)" @change="toggleDrop(row.key)" />
                <span class="gp-row-label">{{ row.label || row.key }}</span>
              </label>
            </div>
            <p v-else class="gp-hint">这一处没有可以逐行处理的行。</p>
            <p v-if="rowsHidden" class="gp-hint">只列前 {{ outlineRows.length }} 条，共 {{ outlineCount }} 条</p>
          </div>

          <div v-if="canRename" class="gp-field">
            <span class="gp-label">改这一行的写法</span>
            <div v-if="outlineRows.length" class="gp-rows">
              <div v-for="(row, index) in outlineRows" :key="row.key + '#' + index" class="gp-rename">
                <span class="gp-row-label" :title="row.label || row.key">{{ row.label || row.key }}</span>
                <input
                  class="input"
                  type="text"
                  :value="renameValue(row.key)"
                  :maxlength="TEXT_MAX"
                  placeholder="留空则不改"
                  @input="onRename(row.key, $event)"
                  @focus="onFocus('rename:' + row.key)"
                  @blur="onBlur('rename:' + row.key, $event)"
                />
              </div>
            </div>
            <p v-else class="gp-hint">这一处没有可以逐行改写的文字。</p>
          </div>
        </template>

        <!-- 外观页：只画主题声明过的选项，类型七选一 -->
        <p v-if="!canData && !canLook" class="gp-empty">这一处没有可调的值。</p>
      </div>

      <footer class="gp-foot">
        <button class="btn btn-sm btn-ghost" type="button" @click="emit('reset')">这一处改回主题默认</button>
      </footer>
    </div>
  </Teleport>
</template>

<style scoped>
/* 配色只用 themes/base.css 里真实存在的令牌：--panel / --panel-2 / --fg / --muted /
   --border / --accent / --radius / --shadow。任务书里写的 --bg-2 / --line / --ink-* 这套
   名字在本仓库不存在（全局层用的是上面那组），照那套写会掉回浏览器默认色。 */
.gear-panel {
  position: fixed;
  z-index: 900;
  display: flex;
  flex-direction: column;
  gap: 10px;
  width: 336px;
  max-height: min(72vh, 560px);
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--panel);
  color: var(--fg);
  box-shadow: var(--shadow);
  font-family: var(--font);
  font-size: 13px;
  /* 量完尺寸才显形，避免先在 (0,0) 闪一下 */
  visibility: hidden;
}

.gear-panel.placed {
  visibility: visible;
}
.gear-panel.embedded { position:static; width:100%; height:100%; max-height:none; border:0; border-radius:0; box-shadow:none; box-sizing:border-box; z-index:auto; }

.gp-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.gp-title {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex: 1;
}

.gp-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.gp-source {
  max-width: 140px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--muted);
}

.gp-close {
  flex: none;
  width: 24px;
  height: 24px;
  padding: 0;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm, 8px);
  background: var(--panel-2);
  color: var(--muted);
  font-size: 12px;
  line-height: 1;
  cursor: pointer;
}

.gp-close:hover {
  border-color: var(--accent);
  color: var(--fg);
}

.gp-tabs {
  display: flex;
  gap: 4px;
  padding: 3px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm, 8px);
  background: var(--panel-2);
}

.gp-tab {
  flex: 1;
  padding: 5px 0;
  border: 0;
  border-radius: calc(var(--radius-sm, 8px) - 2px);
  background: transparent;
  color: var(--muted);
  font-size: 12.5px;
  cursor: pointer;
}

.gp-tab.on {
  background: var(--panel);
  color: var(--fg);
  font-weight: 600;
  box-shadow: var(--shadow-soft, none);
}

.gp-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
  overflow-y: auto;
  padding-right: 2px;
}

.gp-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

/* bool 只有一格：标签与勾选框同一行，不该占两行高度 */
.gp-field.gp-bool {
  flex-direction: row;
  align-items: center;
  justify-content: space-between;
}

.gp-label {
  color: var(--muted);
  font-size: 12px;
}

.gp-field .input {
  width: 100%;
  font-size: 13px;
  padding: 7px 9px;
}

.gp-area {
  resize: vertical;
  line-height: 1.5;
}

.gp-limit {
  display: flex;
  align-items: center;
  gap: 8px;
}

.gp-range {
  flex: 1;
  min-width: 0;
  accent-color: var(--accent);
}

.gp-num {
  width: 64px;
  flex: none;
  text-align: right;
}

.gp-readout {
  flex: none;
  min-width: 44px;
  text-align: right;
  color: var(--fg);
}

.gp-rows {
  display: flex;
  flex-direction: column;
  gap: 2px;
  max-height: 190px;
  overflow-y: auto;
  padding: 4px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm, 8px);
  background: var(--panel-2);
}

.gp-row {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 3px 4px;
  border-radius: 6px;
  cursor: pointer;
}

.gp-row:hover {
  background: color-mix(in srgb, var(--accent) 10%, transparent);
}

/* 已经划掉的行淡下去，一眼看出勾了哪些 */
.gp-row.off .gp-row-label {
  opacity: 0.45;
  text-decoration: line-through;
}

.gp-row-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.gp-rename {
  display: grid;
  grid-template-columns: minmax(0, 0.8fr) minmax(0, 1.2fr);
  gap: 6px;
  align-items: center;
  padding: 2px 0;
}

.gp-rename .gp-row-label {
  color: var(--muted);
  font-size: 12px;
}

.gp-rename .input {
  padding: 5px 8px;
  font-size: 12.5px;
}

.gp-check {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
}

.gp-color {
  display: flex;
  align-items: center;
  gap: 8px;
}

.gp-swatch {
  flex: none;
  width: 30px;
  height: 28px;
  padding: 0;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: transparent;
  cursor: pointer;
}

.gp-hint {
  margin: 0;
  color: var(--muted);
  font-size: 11.5px;
  line-height: 1.5;
}

.gp-empty {
  margin: 0;
  padding: 10px 0;
  color: var(--muted);
  font-size: 12.5px;
  text-align: center;
}

.gp-foot {
  display: flex;
  justify-content: flex-end;
  padding-top: 8px;
  border-top: 1px solid var(--border);
}
</style>
