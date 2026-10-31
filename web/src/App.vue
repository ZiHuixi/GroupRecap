<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { dataSource, groupName, report } from './store'

const route = useRoute()
const router = useRouter()

// 「报告 / 成员」永远指向 /report 与 /members（不带 id）：刷新后 store 是空的，
// 但路由不该因此把人踢回主页 —— 真正的数据解析交给 Report.vue / Members.vue
// （没有内存态时它们会去后端拉最近一份已持久化的报告）。
const nav = computed(() => [
  { name: 'upload', label: '上传', to: '/' },
  { name: 'report', label: '报告', to: '/report' },
  { name: 'members', label: '成员', to: '/members' },
  { name: 'settings', label: '设置', to: '/settings' }
])

//: 候选页与取舍页都属于「报告」这条线（同一份报告的不同阶段），
//: 高亮跟着报告走，否则点进去顶部导航一个亮项都没有。
const REPORT_ROUTES = new Set(['report', 'members', 'analyze', 'select'])

const activeName = computed(() => {
  if (REPORT_ROUTES.has(String(route.name ?? ''))) return 'report'
  return String(route.name ?? '')
})

const hasData = computed(() => dataSource.value !== 'none' && !!report.value)

function go(to: string) {
  router.push(to)
}
</script>

<template>
  <div class="app-shell">
    <header class="topbar">
      <div class="wrap topbar-inner">
        <RouterLink to="/" class="brand">
          <span class="brand-mark" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="19" height="19" fill="none">
              <path
                d="M4 6.5A2.5 2.5 0 0 1 6.5 4h11A2.5 2.5 0 0 1 20 6.5v7A2.5 2.5 0 0 1 17.5 16H9l-5 4v-3.4A2.5 2.5 0 0 1 4 14.2z"
                stroke="currentColor"
                stroke-width="1.6"
                stroke-linejoin="round"
              />
              <circle cx="9" cy="10" r="1.05" fill="currentColor" />
              <circle cx="12.5" cy="10" r="1.05" fill="currentColor" />
              <circle cx="16" cy="10" r="1.05" fill="currentColor" />
            </svg>
          </span>
          <span class="brand-text">
            <strong>年度报告</strong>
            <span class="brand-sub">{{ hasData ? groupName : 'QQ 群聊 · 本地渲染' }}</span>
          </span>
        </RouterLink>

        <nav class="nav" aria-label="主导航">
          <button
            v-for="item in nav"
            :key="item.name"
            class="nav-item"
            :class="{ active: activeName === item.name }"
            type="button"
            @click="go(item.to)"
          >
            {{ item.label }}
          </button>
        </nav>
      </div>
    </header>

    <main class="app-main">
      <RouterView v-slot="{ Component }">
        <Transition name="fade" mode="out-in">
          <component :is="Component" />
        </Transition>
      </RouterView>
    </main>
  </div>
</template>

<style scoped>
.app-shell {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}

.topbar {
  position: sticky;
  top: 0;
  z-index: 30;
  backdrop-filter: blur(14px) saturate(140%);
  background: color-mix(in srgb, var(--bg) 78%, transparent);
  border-bottom: 1px solid var(--border);
}

.topbar-inner {
  height: 62px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}

.brand {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  color: var(--fg);
  text-decoration: none;
}

.brand:hover {
  text-decoration: none;
}

.brand-mark {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: 11px;
  color: var(--accent-contrast, #fff);
  background: linear-gradient(140deg, var(--accent), color-mix(in srgb, var(--accent-2) 60%, var(--accent)));
  box-shadow: 0 8px 22px -14px color-mix(in srgb, var(--accent) 90%, transparent);
}

.brand-text {
  display: flex;
  flex-direction: column;
  line-height: 1.15;
}

.brand-text strong {
  font-size: 15px;
  letter-spacing: 0.02em;
}

.brand-sub {
  font-size: 11px;
  color: var(--muted);
  max-width: 26ch;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.nav {
  display: flex;
  gap: 4px;
  padding: 4px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--panel);
}

.nav-item {
  border: 0;
  background: transparent;
  padding: 6px 15px;
  border-radius: 999px;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--muted);
  cursor: pointer;
  transition: color 0.16s var(--ease), background 0.16s var(--ease);
}

.nav-item:hover {
  color: var(--fg);
}

.nav-item.active {
  color: var(--accent-contrast, #fff);
  background: var(--accent);
}

.nav-item.disabled {
  opacity: 0.4;
  cursor: default;
}

.app-main {
  flex: 1;
  padding: 30px 0 70px;
}

.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.2s var(--ease), transform 0.2s var(--ease);
}

.fade-enter-from {
  opacity: 0;
  transform: translateY(6px);
}

.fade-leave-to {
  opacity: 0;
}

@media (max-width: 640px) {
  .brand-sub {
    display: none;
  }

  .nav-item {
    padding: 6px 11px;
    font-size: 13px;
  }
}
</style>
