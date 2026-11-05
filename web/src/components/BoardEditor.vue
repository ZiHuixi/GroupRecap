<script setup lang="ts">
// 一个榜的编辑面板：榜级（标题 / 单位 / 恢复）+ 行级（删行 / 置顶）+ 值级（改名字 / 改说明）。
//
// 为什么单独成组件：P2 要把 88 张榜卡折叠进页面左栏的模块项里，这段面板要能从
// 「Select.vue 里的一张卡」变成「左栏某个模块项的展开面板」；抽出来之后两处复用同一份。
//
// 铁律：组件**自己不持有状态**，一律读 props.spec；每次改动 emit('patch', ...) 交回父组件，
// 由它的 setSpec 归一化（空值 = 删掉该覆写、空数组 = 删掉该字段、空 cells = 删掉该键）。
// 所以这里一律传**完整数组 / 完整对象**，不传增量。
import { computed } from 'vue'
import Avatar from './Avatar.vue'
import { avatarFor } from '../store'
import { num } from '../lib/format'
import { isBlankSpec, rowKey } from '../lib/plan'
import type { BoardEntry, BoardView, PlanBoard, PlanCell } from '../types'
import type { BoardSummary } from '../lib/summary'

const props = defineProps<{
  board: BoardView
  /** 当前这一项的覆写；没有就是 undefined */
  spec: PlanBoard | undefined
  /** 行级分页：这一屏最多画多少行 */
  limit: number
  /** boardSummary(boardOf(key)) 算出来的只读摘要；没传就不画摘要区 */
  summary?: BoardSummary
  /** 当前模板画不出这一项时给一句灰字说明（可选） */
  unsupported?: boolean
}>()

const emit = defineEmits<{
  (e: 'patch', patch: Partial<PlanBoard>): void
  (e: 'reset'): void
  (e: 'more'): void
}>()

/* ---------------------------------------------------------------- 榜级 */

/** 有没有真的改过这一项（空壳不算），决定「恢复这个榜」能不能点。 */
const hasSpec = computed(() => !isBlankSpec(props.spec))

function onTitle(event: Event) {
  const target = event.target as HTMLInputElement | null
  //: 原样透传（空串也传）：trim 与截 60 是父组件 setSpec 的规矩。
  emit('patch', { title: target ? target.value : '' })
}

function onUnit(event: Event) {
  const target = event.target as HTMLInputElement | null
  emit('patch', { unit: target ? target.value : '' })
}

/* ---------------------------------------------------------------- 只读读数 */

/**
 * 条目条数 / 已删条数。Select.vue 里这个 pill 挂在卡片头部，面板自带一份，
 * 免得展开后还要抬头找。
 */
const countText = computed(() => {
  const board = props.board
  if (board.kind === 'entries' || board.entries.length) {
    const dropped = (props.spec?.drop ?? []).length
    return board.entries.length + ' 行' + (dropped ? ' · 已删 ' + dropped : '')
  }
  return board.items.length + ' 条'
})

//: 摘要区是只读的，与 plan 无关 —— 改标题 / 删行都不会动它。拆成两个 computed
//: 是为了模板里能直接 v-for，不用在模板里对可选的 summary 做非空收窄。
const summaryStats = computed(() => props.summary?.stats ?? [])
const summaryTop = computed(() => props.summary?.top ?? [])

/* ---------------------------------------------------------------- 行级 */

const droppedList = computed(() => props.spec?.drop ?? [])
const pinnedList = computed(() => props.spec?.pin ?? [])

function isDropped(row: BoardEntry): boolean {
  const rk = rowKey(row)
  return !!rk && droppedList.value.includes(rk)
}

function toggleDrop(row: BoardEntry) {
  const rk = rowKey(row)
  if (!rk) return
  const drop = new Set(droppedList.value)
  if (drop.has(rk)) drop.delete(rk)
  else drop.add(rk)
  emit('patch', { drop: [...drop] })
}

function isPinned(row: BoardEntry): boolean {
  const rk = rowKey(row)
  return !!rk && pinnedList.value.includes(rk)
}

function togglePin(row: BoardEntry) {
  const rk = rowKey(row)
  if (!rk) return
  const pin = pinnedList.value.filter((item) => item !== rk)
  if (!isPinned(row)) pin.unshift(rk)
  emit('patch', { pin })
}

/* ---------------------------------------------------------------- 值级 */

function cellOf(row: BoardEntry): PlanCell {
  const rk = rowKey(row)
  if (!rk) return {}
  return props.spec?.cells?.[rk] ?? {}
}

function setCell(row: BoardEntry, field: 'name' | 'display', value: string) {
  const rk = rowKey(row)
  if (!rk) return
  const cells: Record<string, PlanCell> = { ...(props.spec?.cells ?? {}) }
  const cell: PlanCell = { ...(cells[rk] ?? {}) }
  const text = value.trim()
  if (!text) delete cell[field]
  else cell[field] = text
  //: 两个字段都空了就把这一行整个从 cells 里摘掉 —— 空壳不该进 plan。
  if (cell.name === undefined && cell.display === undefined) delete cells[rk]
  else cells[rk] = cell
  emit('patch', { cells })
}

function onCell(row: BoardEntry, field: 'name' | 'display', event: Event) {
  const target = event.target as HTMLInputElement | null
  setCell(row, field, target ? target.value : '')
}

/* ---------------------------------------------------------------- 分页 */

const rows = computed(() => props.board.entries.slice(0, props.limit))
const rest = computed(() => Math.max(0, props.board.entries.length - props.limit))

/**
 * 行内头像。候选包的 avatars 是 {uin: "a0001.webp"} 文件名，不是 data URI。
 *
 * 这里没有把 Select.vue 那份本地 map（candidates.value.avatars + 路由 id）原样搬进来：
 * 本组件的契约里没有候选包、也没有报告 id，拿不到那两个东西。改走 store 的同一条链路
 * ——avatarFor 的退化顺序是 uin → key → name，与 Select.vue 的 avatarSrc 完全一致，
 * 取不到就返回空串，由 Avatar.vue 退成昵称首字。
 */
function avatarSrc(row: BoardEntry): string {
  return avatarFor({ uin: row.uin, key: row.sender_key, name: row.name })
}
</script>

<template>
  <div class="board-editor">
    <!-- 详细数据摘要：折叠着也要能一眼看出这个榜装了什么、值不值得留。
         数据全部来自候选包（只读），与 plan 无关，改标题 / 删行都不会动它。 -->
    <div v-if="summaryStats.length" class="bc-glance">
      <div class="glance-stats">
        <span v-for="item in summaryStats" :key="item.label" class="glance-stat">
          <span class="glance-label">{{ item.label }}</span>
          <b class="glance-value num">{{ item.value }}</b>
        </span>
      </div>
      <ol v-if="summaryTop.length" class="glance-top">
        <li v-for="line in summaryTop" :key="line" :title="line">{{ line }}</li>
      </ol>
    </div>

    <div class="bc-body">
      <span class="pill self-start">{{ countText }}</span>

      <p v-if="unsupported" class="tiny muted bc-note">当前模板画不出这一项，换模板或把它去掉。</p>

      <div class="bc-fields">
        <label class="field">
          <span>榜单标题</span>
          <input
            class="input"
            type="text"
            :value="spec?.title ?? ''"
            :placeholder="board.title"
            maxlength="60"
            @input="onTitle"
          />
        </label>
        <label class="field unit-field">
          <span>单位</span>
          <input
            class="input"
            type="text"
            :value="spec?.unit ?? ''"
            :placeholder="board.unit || '无'"
            maxlength="60"
            @input="onUnit"
          />
        </label>
        <button class="btn btn-sm btn-ghost" type="button" :disabled="!hasSpec" @click="emit('reset')">
          恢复这个榜
        </button>
      </div>

      <div v-if="board.kind === 'entries' && board.entries.length" class="rows">
        <div class="row-head">
          <span>名次</span>
          <span></span>
          <span>名字（可以改成外号）</span>
          <span>那行的说明</span>
          <span></span>
          <span></span>
        </div>
        <div
          v-for="row in rows"
          :key="rowKey(row) || String(row.rank)"
          class="row-line"
          :class="{ dropped: isDropped(row), pinned: isPinned(row) }"
        >
          <span class="row-rank num">{{ row.rank }}</span>
          <Avatar :src="avatarSrc(row)" :name="row.name" :size="24" />
          <input
            class="input"
            type="text"
            :value="cellOf(row).name ?? row.name ?? ''"
            :placeholder="row.name || row.uin || '未知'"
            maxlength="120"
            @input="onCell(row, 'name', $event)"
          />
          <input
            class="input"
            type="text"
            :value="cellOf(row).display ?? row.display ?? ''"
            :placeholder="row.display || (num(row.value) + ' ' + board.unit)"
            maxlength="120"
            @input="onCell(row, 'display', $event)"
          />
          <button
            class="mini pin"
            type="button"
            :title="isPinned(row) ? '取消置顶' : '提到最前面'"
            @click="togglePin(row)"
          >
            {{ isPinned(row) ? '★' : '☆' }}
          </button>
          <button
            class="mini drop"
            type="button"
            :title="isDropped(row) ? '恢复这一行' : '从榜里删掉这一行'"
            @click="toggleDrop(row)"
          >
            {{ isDropped(row) ? '恢复' : '删掉' }}
          </button>
        </div>
        <button v-if="rest" class="btn btn-sm btn-ghost more" type="button" @click="emit('more')">
          还有 {{ num(rest) }} 行没画出来，展开
        </button>
      </div>

      <p v-else-if="board.kind !== 'entries'" class="tiny muted bc-note">
        这一项是记录型（例如单文件最大），只支持上面的榜级调整：要不要、放第几位、标题与单位。
      </p>
      <p v-else class="tiny muted bc-note">这个榜候选包里没有行数据。</p>
    </div>
  </div>
</template>

<style scoped>
/* .field / .unit-field / .input / .btn / .pill / .num / .tiny / .muted 都在
   themes/base.css 的全局层，这里**不重复定义**（.unit-field 只是个标记类，
   全仓库都没有对应规则）。下面只搬 Select.vue <style scoped> 里这一段独有的。 */

/* 条目数 / 已删数：Select.vue 里这个 pill 挂在卡片头部，面板自带一份读数。
   .bc-body 是纵向 flex，不加这句 pill 会被拉满一整行。 */
.self-start {
  align-self: flex-start;
}

/* 折叠态的详细数据：一行聚合数字 + 最多三行榜首，信息密度优先 */
.bc-glance {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 8px 18px;
  margin: 10px 0 2px 34px;
}

.glance-stats {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.glance-stat {
  display: inline-flex;
  align-items: baseline;
  gap: 5px;
  padding: 3px 9px;
  border-radius: 999px;
  background: var(--panel-2);
  border: 1px solid var(--border);
  font-size: 12px;
}

.glance-label {
  color: var(--muted);
}

.glance-value {
  color: var(--fg);
  font-weight: 700;
}

.glance-top {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin: 0;
  padding: 0;
  list-style: none;
  flex: 1 1 260px;
  min-width: 0;
  font-size: 12.5px;
  color: var(--muted);
}

.glance-top li {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.bc-body {
  margin-top: 14px;
  padding-top: 14px;
  border-top: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.bc-fields {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 120px auto;
  gap: 12px;
  align-items: end;
}

.bc-note {
  margin: 0;
}

.rows {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.row-head,
.row-line {
  display: grid;
  grid-template-columns: 34px 24px minmax(0, 1fr) minmax(0, 1fr) 34px 52px;
  gap: 8px;
  align-items: center;
}

.row-head {
  color: var(--muted);
  font-size: 12px;
}

.row-line {
  padding: 4px 0;
  border-radius: 8px;
}

.row-line.pinned {
  background: color-mix(in srgb, var(--accent) 8%, transparent);
}

.row-line.dropped {
  opacity: 0.4;
}

.row-rank {
  color: var(--muted);
  font-size: 13px;
  text-align: right;
}

.row-line .input {
  padding: 7px 10px;
  font-size: 13px;
}

.mini {
  border: 1px solid var(--border);
  background: var(--panel-2);
  color: var(--fg);
  border-radius: 8px;
  font-size: 12px;
  line-height: 1;
  padding: 5px 7px;
  cursor: pointer;
}

.mini:hover:not(:disabled) {
  border-color: color-mix(in srgb, var(--accent) 45%, var(--border));
}

.mini:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}

.mini.pin,
.mini.drop {
  padding: 5px 4px;
  white-space: nowrap;
}

.more {
  align-self: flex-start;
  margin-top: 4px;
}
</style>
