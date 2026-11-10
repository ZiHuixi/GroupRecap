<script setup lang="ts">
// 参数面板（§1.6 参数全开放）。
//
// 契约在 app/core/params.py：126 个参数、每组一行说明、每个参数自带要重跑的那一层。
// 本组件不判断「哪个参数影响什么」—— 只按注册表给的 kind / level / scale / layer 画控件。
//
// 三级暴露（注册表里的 level）：
//   1 = 常显（16 个左右的常用旋钮）
//   2 = 收在「更多参数」里
//   3 = 收在「高级参数」里（多数人不用碰）
//
// 只读项（derived）不画控件，只显示「跟着 xxx 走」—— 它们的规范位置在别处，
// 在这里能改等于制造两份互相矛盾的真相。
import { computed, ref, watch } from 'vue'
import type { ParamGroup, ParamLayer, ParamSpec } from '../../types'
import { fromDisplay, layerLabel, parseStrings, toDisplay } from '../../lib/params'

const props = withDefaults(
  defineProps<{
    groups: ParamGroup[]
    values: Record<string, unknown>
    defaults?: Record<string, unknown>
    layers?: ParamLayer[]
    disabled?: boolean
    /** 组标题右侧那个按钮的文案。取舍页的基线是「这份报告当前的参数」，所以叫「撤销」而不是「恢复默认」。 */
    resetLabel?: string
    baselineLabel?: string
    showLayer?: boolean
  }>(),
  { defaults: () => ({}), layers: () => [], disabled: false, resetLabel: '恢复默认', baselineLabel: '默认值', showLayer: true }
)

const emit = defineEmits<{
  (e: 'update:values', next: Record<string, unknown>): void
  (e: 'reset-group', group: string): void
}>()

const openGroup = ref<Record<string, boolean>>({})
const moreOpen = ref(false)
const advancedOpen = ref(false)

//: 文本控件的草稿：受控 input 直接绑数字会让「1.」这种中间态被立刻规整掉，
//: 用户根本打不出 2.5。草稿只在 blur / 合法时回写。
const drafts = ref<Record<string, string>>({})
//: 正在输入的那一格：外部值回灌时跳过它，否则用户打一个逗号就被重排成换行。
const editing = ref('')

watch(
  () => props.values,
  (next) => {
    const patch: Record<string, string> = {}
    for (const [key, value] of Object.entries(next ?? {})) {
      if (key === editing.value) continue
      if (Array.isArray(value)) patch[key] = value.map((item) => String(item)).join('\n')
      else if (value === null || value === undefined) patch[key] = ''
      else patch[key] = String(value)
    }
    drafts.value = { ...drafts.value, ...patch }
  },
  { immediate: true, deep: false }
)

/** level 2 / 3 里有多少项被改过（折叠时也要让人看见「里面有改动」）。 */
const levelCounts = computed(() => {
  const out: Record<number, { total: number; changed: number }> = {}
  for (const group of props.groups) {
    for (const spec of group.params) {
      if (spec.derived) continue
      const bucket = (out[spec.level] ??= { total: 0, changed: 0 })
      bucket.total += 1
      if (isChanged(spec)) bucket.changed += 1
    }
  }
  return out
})

function isChanged(spec: ParamSpec): boolean {
  const current = props.values?.[spec.key]
  const base = props.defaults?.[spec.key]
  if (Array.isArray(current) || Array.isArray(base)) {
    const left = Array.isArray(current) ? current.map(String) : []
    const right = Array.isArray(base) ? base.map(String) : []
    return left.length !== right.length || left.some((item, index) => item !== right[index])
  }
  if (typeof current === 'number' || typeof base === 'number') return Number(current ?? 0) !== Number(base ?? 0)
  return (current ?? '') !== (base ?? '')
}

function visibleParams(group: ParamGroup): ParamSpec[] {
  return group.params.filter((spec) => {
    if (spec.level <= 1) return true
    if (spec.level === 2) return moreOpen.value
    return advancedOpen.value
  })
}

function groupVisible(group: ParamGroup): boolean {
  return visibleParams(group).length > 0
}

/** 默认只展开第一组：126 个参数一次性铺开会淹掉整页。 */
function expanded(key: string): boolean {
  const flag = openGroup.value[key]
  return flag === undefined ? key === props.groups[0]?.key : flag
}

function toggleGroup(key: string) {
  openGroup.value[key] = !expanded(key)
}

function setField(spec: ParamSpec, value: unknown) {
  if (props.disabled || spec.derived) return
  emit('update:values', { ...props.values, [spec.key]: value })
}

function resetField(spec: ParamSpec) {
  setField(spec, props.defaults?.[spec.key] ?? spec.default ?? '')
}

/** 显示单位换算：接龙窗口存 7200 秒，界面画 2 小时。 */
function shown(spec: ParamSpec): number {
  return toDisplay(spec, props.values?.[spec.key] ?? spec.default)
}

function bounds(spec: ParamSpec): { min: number; max: number; step: number } {
  const scale = spec.scale || 1
  const min = spec.min === undefined ? 0 : spec.min / scale
  const max = spec.max === undefined ? Math.max(min + 100, min * 4) : spec.max / scale
  const rawStep = (spec.step || (spec.kind === 'int' ? 1 : 0.01)) / scale
  return { min, max, step: rawStep > 0 ? rawStep : 1 }
}

function onNumber(spec: ParamSpec, raw: string) {
  if (!raw.trim()) return
  const value = Number(raw)
  if (!Number.isFinite(value)) return
  setField(spec, fromDisplay(spec, value))
}

function onNumberInput(spec: ParamSpec, raw: string) {
  drafts.value[spec.key] = raw
  onNumber(spec, raw)
}

function onSlide(spec: ParamSpec, event: Event) {
  const value = (event.target as HTMLInputElement).value
  drafts.value[spec.key] = value
  onNumber(spec, value)
}

function onText(spec: ParamSpec, raw: string) {
  drafts.value[spec.key] = raw
  if (spec.kind === 'strings') setField(spec, parseStrings(raw))
  else setField(spec, raw)
}

function onFocus(spec: ParamSpec) {
  if (spec.kind === 'int' || spec.kind === 'float') drafts.value[spec.key] = String(shown(spec))
  editing.value = spec.key
}

function onBlur(spec: ParamSpec) {
  if (editing.value === spec.key) editing.value = ''
  //: 数字格失焦后回灌一次规整值（把 "1." 这种中间态收成 1）
  if (spec.kind === 'int' || spec.kind === 'float') {
    drafts.value[spec.key] = String(shown(spec))
  }
}

function draftOf(spec: ParamSpec): string {
  const raw = drafts.value[spec.key]
  if (raw !== undefined) return raw
  const value = props.values?.[spec.key]
  return value === undefined || value === null ? '' : String(value)
}

function layerOf(spec: ParamSpec): string {
  return layerLabel(spec.layer, props.layers)
}

function derivedFrom(spec: ParamSpec): string {
  return spec.derivedFrom ? layerSafeKey(spec.derivedFrom) : ''
}

/** derivedFrom 可能是一个键名（analyze.meme_min_len），也可能是后端写的一句说明。 */
function layerSafeKey(value: string): string {
  if (!value.includes('.')) return value
  for (const group of props.groups) {
    for (const spec of group.params) if (spec.key === value) return spec.label
  }
  return value
}

const changedTotal = computed(() => {
  let total = 0
  for (const group of props.groups) {
    for (const spec of group.params) if (!spec.derived && isChanged(spec)) total += 1
  }
  return total
})

defineExpose({ changedTotal })
</script>

<template>
  <div class="param-panel">
    <div class="pp-bar">
      <div class="pp-bar-left">
        <span class="pill">{{ groups.length }} 组</span>
        <span v-if="changedTotal" class="pill pill-accent2">{{ changedTotal }} 项不同于{{ baselineLabel }}</span>
        <span v-else class="pill">与{{ baselineLabel }}一致</span>
      </div>
      <div class="pp-bar-right">
        <button
          v-if="levelCounts[2]"
          type="button"
          class="btn btn-sm"
          :class="moreOpen ? 'btn-primary' : 'btn-ghost'"
          @click="moreOpen = !moreOpen"
        >
          更多参数 · {{ levelCounts[2].total }}
          <template v-if="levelCounts[2].changed"> · {{ levelCounts[2].changed }} 项已改</template>
        </button>
        <button
          v-if="levelCounts[3]"
          type="button"
          class="btn btn-sm"
          :class="advancedOpen ? 'btn-primary' : 'btn-ghost'"
          @click="advancedOpen = !advancedOpen"
        >
          高级 · {{ levelCounts[3].total }}
          <template v-if="levelCounts[3].changed"> · {{ levelCounts[3].changed }} 项已改</template>
        </button>
      </div>
    </div>

    <section v-for="group in groups" v-show="groupVisible(group)" :key="group.key" class="pp-group">
      <div class="pp-group-head">
        <button type="button" class="pp-group-toggle" @click="toggleGroup(group.key)">
          <span class="pp-caret" :class="{ open: expanded(group.key) }">▸</span>
          <b>{{ group.label }}</b>
          <span class="pp-group-hint muted tiny">{{ group.hint }}</span>
        </button>
        <button
          v-if="expanded(group.key)"
          type="button"
          class="btn btn-sm btn-ghost pp-reset"
          @click.stop="emit('reset-group', group.key)"
        >{{ resetLabel }}</button>
      </div>

      <div v-show="expanded(group.key)" class="pp-body">
        <div
          v-for="spec in visibleParams(group)"
          :key="spec.key"
          class="pp-row"
          :class="{ 'is-derived': spec.derived, 'is-changed': !spec.derived && isChanged(spec) }"
        >
          <div class="pp-label">
            <b>{{ spec.label }}</b>
            <span v-if="showLayer" class="tiny muted pp-layer">重跑 {{ layerOf(spec) }}</span>
          </div>

          <div class="pp-control">
            <template v-if="spec.derived">
              <span class="pp-readonly muted tiny">跟着「{{ derivedFrom(spec) }}」走</span>
            </template>

            <label v-else-if="spec.kind === 'bool'" class="pp-switch">
              <input
                type="checkbox"
                :aria-label="spec.label"
                :checked="!!values[spec.key]"
                :disabled="disabled"
                @change="setField(spec, ($event.target as HTMLInputElement).checked)"
              />
              <span class="pp-track" aria-hidden="true"><i></i></span>
            </label>

            <template v-else-if="spec.kind === 'int' || spec.kind === 'float'">
              <input
                v-if="spec.min !== undefined && spec.max !== undefined"
                class="pp-range"
                type="range"
                :aria-label="spec.label + '滑块'"
                :min="bounds(spec).min"
                :max="bounds(spec).max"
                :step="bounds(spec).step"
                :value="shown(spec)"
                :disabled="disabled"
                @input="onSlide(spec, $event)"
              />
              <input
                class="input pp-number"
                type="number"
                :aria-label="spec.label"
                :min="spec.min === undefined ? undefined : bounds(spec).min"
                :max="spec.max === undefined ? undefined : bounds(spec).max"
                :step="bounds(spec).step"
                :value="editing === spec.key ? drafts[spec.key] : shown(spec)"
                :disabled="disabled"
                @focus="onFocus(spec)"
                @blur="onBlur(spec)"
                @input="onNumberInput(spec, ($event.target as HTMLInputElement).value)"
                @change="onNumber(spec, ($event.target as HTMLInputElement).value)"
              />
              <span v-if="spec.unit" class="tiny muted pp-unit">{{ spec.unit }}</span>
            </template>

            <template v-else-if="spec.kind === 'strings'">
              <textarea
                class="input pp-text"
                :aria-label="spec.label"
                rows="2"
                :value="draftOf(spec)"
                :disabled="disabled"
                @focus="onFocus(spec)"
                @blur="onBlur(spec)"
                @input="onText(spec, ($event.target as HTMLTextAreaElement).value)"
              ></textarea>
            </template>

            <template v-else>
              <input
                class="input"
                type="text"
                :aria-label="spec.label"
                :value="draftOf(spec)"
                :disabled="disabled"
                @focus="onFocus(spec)"
                @blur="onBlur(spec)"
                @input="onText(spec, ($event.target as HTMLInputElement).value)"
              />
            </template>

            <button
              v-if="!spec.derived && isChanged(spec)"
              type="button"
              class="btn btn-sm btn-ghost pp-undo"
              :disabled="disabled"
              @click="resetField(spec)"
            >恢复</button>
          </div>

          <p v-if="spec.hint" class="pp-hint tiny muted">{{ spec.hint }}</p>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.param-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.pp-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.pp-bar-left,
.pp-bar-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.pp-group {
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--panel-2);
  overflow: hidden;
}

.pp-group-head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 12px 0 0;
}

.pp-group-toggle {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 1;
  min-width: 0;
  padding: 9px 12px;
  background: transparent;
  border: 0;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
}

.pp-group-head b {
  font-size: 13.5px;
}

.pp-group-hint {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pp-reset {
  flex: none;
}

.pp-caret {
  display: inline-block;
  transition: transform 0.16s var(--ease);
  opacity: 0.6;
}

.pp-caret.open {
  transform: rotate(90deg);
}

.pp-body {
  display: flex;
  flex-direction: column;
  border-top: 1px solid var(--border);
}

.pp-row {
  display: grid;
  grid-template-columns: minmax(150px, 210px) 1fr;
  gap: 4px 14px;
  padding: 9px 12px;
  border-bottom: 1px dashed color-mix(in srgb, var(--border) 60%, transparent);
}

.pp-row:last-child {
  border-bottom: 0;
}

.pp-row.is-derived {
  opacity: 0.55;
}

.pp-row.is-changed {
  background: color-mix(in srgb, var(--accent) 6%, transparent);
}

.pp-label {
  display: flex;
  flex-direction: column;
  gap: 2px;
  line-height: 1.35;
}

.pp-label b {
  font-size: 13px;
  font-weight: 600;
}

.pp-layer {
  font-size: 11px;
}

.pp-control {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.pp-hint {
  grid-column: 2;
  font-size: 11.5px;
  line-height: 1.5;
  margin: 0;
}

.pp-range {
  flex: 1;
  min-width: 80px;
  accent-color: var(--accent);
}

.pp-number {
  width: 90px;
  flex: none;
}

.pp-unit {
  flex: none;
}

.pp-text {
  width: 100%;
  resize: vertical;
  font-family: inherit;
  line-height: 1.5;
}

.pp-readonly {
  font-size: 12px;
}

.pp-undo {
  flex: none;
}

.pp-switch {
  position: relative;
  display: inline-flex;
  cursor: pointer;
}

.pp-switch input {
  position: absolute;
  opacity: 0;
  width: 0;
  height: 0;
}

.pp-track {
  position: relative;
  display: block;
  width: 42px;
  height: 23px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--fg) 14%, transparent);
  border: 1px solid var(--border);
  transition: background 0.18s var(--ease);
}

.pp-track i {
  position: absolute;
  top: 2px;
  left: 2px;
  width: 17px;
  height: 17px;
  border-radius: 50%;
  background: var(--fg);
  transition: transform 0.18s var(--ease), background 0.18s var(--ease);
}

.pp-switch input:checked + .pp-track {
  background: var(--accent);
}

.pp-switch input:checked + .pp-track i {
  transform: translateX(19px);
  background: var(--bg);
}

@media (max-width: 720px) {
  .pp-row {
    grid-template-columns: 1fr;
  }

  .pp-hint {
    grid-column: 1;
  }
}
</style>
