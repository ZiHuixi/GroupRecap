<script setup lang="ts">
// 榜单卡片的统一外壳：标题 / 单位 / 口径提示 + 内容分发。
import { computed, ref } from 'vue'
import type { BoardView } from '../../types'
import { boardHint } from '../../store'
import RankList from './boards/RankList.vue'
import ChainBoard from './boards/ChainBoard.vue'
import MemeBoard from './boards/MemeBoard.vue'
import FileBoard from './boards/FileBoard.vue'
import EmptyState from '../ui/EmptyState.vue'

const props = withDefaults(
  defineProps<{ board: BoardView; collapsed?: boolean; hotWords?: Set<string> }>(),
  { collapsed: false, hotWords: () => new Set<string>() }
)

const open = ref(!props.collapsed)

const isEmpty = computed(() => {
  if (props.board.kind === 'entries') return props.board.entries.length === 0
  return props.board.items.length === 0
})

const countLabel = computed(() => {
  if (props.board.kind === 'entries') return props.board.entries.length + ' 人上榜'
  return props.board.items.length + ' 条'
})

const hint = computed(() => boardHint(props.board.key))
</script>

<template>
  <article class="board card">
    <header class="board-head" @click="open = !open">
      <div class="board-title">
        <h3>{{ board.title }}</h3>
        <span v-if="!isEmpty" class="pill tiny">{{ countLabel }}</span>
      </div>
      <button
        class="board-toggle"
        type="button"
        :aria-expanded="open"
        :aria-label="open ? '收起' : '展开'"
        @click.stop="open = !open"
      >
        <svg viewBox="0 0 24 24" width="15" height="15" fill="none" :style="{ transform: open ? 'rotate(180deg)' : 'none' }">
          <path d="M6 9.5 12 15l6-5.5" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </button>
    </header>

    <p v-if="hint" class="board-hint">{{ hint }}</p>

    <div v-show="open" class="board-body">
      <template v-if="!isEmpty">
        <RankList v-if="board.kind === 'entries'" :entries="board.entries" :unit="board.unit" :limit="10" />
        <ChainBoard v-else-if="board.kind === 'chain'" :items="board.items as any" />
        <MemeBoard v-else-if="board.kind === 'meme'" :items="board.items as any" :hot-words="hotWords" />
        <FileBoard v-else-if="board.kind === 'biggest_file'" :items="board.items as any" />
        <EmptyState v-else text="这个榜单的展示方式还没适配" glyph="?" compact />
      </template>
      <EmptyState v-else text="本群没有这类数据" compact />
    </div>
  </article>
</template>

<style scoped>
.board {
  padding: 16px 17px 15px;
  display: flex;
  flex-direction: column;
  gap: 0;
  min-width: 0;
  transition: transform 0.18s var(--ease), border-color 0.18s var(--ease);
}

.board:hover {
  border-color: color-mix(in srgb, var(--accent) 26%, var(--border));
}

.board-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  cursor: pointer;
  user-select: none;
}

.board-title {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.board-title h3 {
  font-size: 15px;
  font-weight: 700;
  letter-spacing: -0.01em;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.board-toggle {
  flex: none;
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  border-radius: 8px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--muted);
  cursor: pointer;
  transition: background 0.16s var(--ease), color 0.16s var(--ease);
}

.board-toggle:hover {
  color: var(--fg);
  background: var(--panel-2);
}

.board-toggle svg {
  transition: transform 0.2s var(--ease);
}

.board-hint {
  margin-top: 3px;
  margin-bottom: 11px;
  font-size: 11.5px;
  color: var(--muted);
  line-height: 1.4;
}

.board-body {
  min-width: 0;
}
</style>
