<script setup lang="ts">
const paths: Record<string, string> = {
  info: 'M12 11v5m0-8h.01M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z',
  close: 'm6 6 12 12M18 6 6 18',
  copy: 'M12 3l1.8 4.2L18 9l-4.2 1.8L12 15l-1.8-4.2L6 9l4.2-1.8L12 3zM5 14v6h14v-6M6 3v3M4.5 4.5h3',
  media: 'M3 5h18v14H3zM3 16l5-5 4 4 3-3 6 6M16 8h.1',
  more: 'M6 12h.01M12 12h.01M18 12h.01',
  search: 'M16 16l4 4M18 11a7 7 0 1 1-14 0 7 7 0 0 1 14 0z',
  history: 'M3 5h7l2 2h9v13H3zM7 11h10m-10 4h7',
  connection: 'M8 16l-1 1a3 3 0 0 1-4-4l4-4a3 3 0 0 1 4 0m2 6a3 3 0 0 0 4 0l4-4a3 3 0 0 0-4-4l-1 1m-8 8 8-8',
  reports: 'M4 6h16v14H4zM8 3h8M8 11h8m-8 4h5',
  new: 'M12 5v14M5 12h14',
  progress: 'M4 12h4l3-7 3 14 3-7h3',
  candidates: 'M9 6h11M9 12h11M9 18h11M4 6h.1M4 12h.1M4 18h.1',
  theme: 'M3 4h18v16H3zm0 5h18M9 9v11',
  editor: 'm14 7 3 3M4 20l4-.6L20 7l-3-3L5 16z',
  publish: 'M12 16V3m-4 4 4-4 4 4M4 13v7h16v-7',
  settings: 'M4 6h16M4 12h16M4 18h16M8 4v4m8 2v4m-6 2v4',
  exit: 'M11 4H4v16h7m3-12 4 4-4 4m-5-4h9',
  arrow: 'M4 12h15m-5-5 5 5-5 5',
  undo: 'M9 14 4 9l5-5M4 9h10a5 5 0 0 1 0 10h-3',
  redo: 'm15 14 5-5-5-5m5 5H10a5 5 0 0 0 0 10h3',
  up: 'M12 19V5m-6 6 6-6 6 6',
  down: 'M12 5v14m-6-6 6 6 6-6',
  trash: 'M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 10v7m4-7v7',
  split: 'M5 12h6m0 0 5-6m-5 6 5 6m-3-12h5v5m-5 7h5v-5',
  'merge-out': 'M3 8h4v8H3zM9 12h11m-4-4 4 4-4 4',
  'merge-in': 'M17 8h4v8h-4zM3 6h3l6 6m-9 6h3l6-6m-3-3 3 3-3 3',
}
defineProps<{ name: string; size?: number }>()
</script>

<template>
  <svg viewBox="0 0 24 24" :width="size ?? 20" :height="size ?? 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <path :d="paths[name]" />
  </svg>
</template>
