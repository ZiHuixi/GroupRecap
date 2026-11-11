<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { shutdownApp } from './api/settings'
import { dataSource, groupName, report, reportId } from './store'

const route = useRoute()
const router = useRouter()

// 保留当前版本的 id；刷新或从取舍页进入名单时不能误开另一份报告。
const currentId = computed(() => String(route.params.id || reportId.value || ''))
const nav = computed(() => [
  { name: 'upload', label: '上传', to: '/' },
  { name: 'report', label: '报告', to: '/report' + (currentId.value ? '/' + encodeURIComponent(currentId.value) : '') },
  { name: 'members', label: '成员', to: '/members' + (currentId.value ? '/' + encodeURIComponent(currentId.value) : '') },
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

/* ------------------------------------------------------------ 退出程序 */

//: 普通标签页模式下没有「窗口进程」可等（见 app/launcher.py 的模块说明），
//: 所以页面上必须留一个明确的出口 —— 否则用户只能关标签页，然后等 5 分钟
//: 心跳静默，进程才自己收工。
const exiting = ref(false)
const exited = ref(false)
const exitError = ref('')

async function quit() {
  if (exiting.value || exited.value) return
  const ok = window.confirm(
    '退出后本地服务会关闭，这个页面也会失效。\n已经生成的报告都留在磁盘上，下次打开程序还在。'
  )
  if (!ok) return
  exiting.value = true
  exitError.value = ''
  try {
    await shutdownApp()
    exited.value = true
  } catch (err) {
    exitError.value = err instanceof Error ? err.message : '退出失败'
  } finally {
    exiting.value = false
  }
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

        <div class="topbar-right">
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

          <button
            class="quit"
            type="button"
            :disabled="exiting || exited"
            :title="exitError || '关闭本地服务并退出程序'"
            @click="quit"
          >
            <svg viewBox="0 0 24 24" width="14" height="14" fill="none" aria-hidden="true">
              <path d="M12 4v8" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
              <path
                d="M7.5 6.5a7 7 0 1 0 9 0"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linecap="round"
              />
            </svg>
            <span>{{ exited ? '已退出' : exiting ? '正在退出' : '退出程序' }}</span>
          </button>
        </div>
      </div>

      <div v-if="exited" class="quit-banner">
        <strong>本地服务已退出。</strong>
        这个页面现在没有后端了，可以直接关掉标签页；下次从桌面图标重新打开即可。
      </div>
      <div v-else-if="exitError" class="quit-banner quit-banner-bad">
        <strong>退出失败：</strong>{{ exitError }}
      </div>
    </header>

    <main class="app-main" :class="{'app-main-editor':route.name==='select'}">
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
  height: var(--topbar-h);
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
  white-space: nowrap;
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
  /* 顶栏被挤窄时按钮不许折行 —— 否则「上传」「报告」会变成一个汉字占一行 */
  white-space: nowrap;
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

.topbar-right {
  display: flex;
  align-items: center;
  gap: 10px;
}

/* 退出按钮刻意做得「不抢眼但找得到」：它是破坏性动作，不能和导航一样醒目，
   但普通标签页模式下用户没有别的出口（关标签页要等 5 分钟心跳静默）。 */
.quit {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 12px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: transparent;
  color: var(--muted);
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
  transition: color 0.16s var(--ease), border-color 0.16s var(--ease), background 0.16s var(--ease);
}

.quit:hover:not(:disabled) {
  color: var(--fg);
  border-color: color-mix(in srgb, var(--fg) 26%, var(--border));
  background: var(--panel);
}

.quit:disabled {
  cursor: default;
  opacity: 0.55;
}

.quit-banner {
  border-top: 1px solid var(--border);
  padding: 10px 0;
  font-size: 13px;
  color: var(--muted);
  background: var(--panel);
}

.quit-banner strong {
  color: var(--fg);
}

.quit-banner-bad strong {
  color: #c0392b;
}

.app-main {
  flex: 1;
  padding: 30px 0 70px;
}
.app-main-editor { padding:0; min-height:0; }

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

  /* 手机上只留图标：品牌名与导航加起来放不进一行，先让导航完整。 */
  .brand-text {
    display: none;
  }

  .topbar-inner {
    gap: 10px;
  }

  .nav-item {
    padding: 6px 11px;
    font-size: 13px;
  }

  /* 窄屏只留图标，文字藏起来 —— 顶栏得给导航留地方 */
  .quit span {
    display: none;
  }

  .quit {
    padding: 7px 9px;
  }
}
</style>
