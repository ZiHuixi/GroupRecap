<script setup lang="ts">
import WorkspaceIcon from './WorkspaceIcon.vue'
</script>

<template>
  <header class="desk-heading">
    <div class="desk-title">
      <span class="desk-glyph"><WorkspaceIcon :name="$route.name === 'import' ? 'publish' : 'connection'" :size="22" /></span>
      <h1>{{ $route.name === 'import' ? '导入聊天记录' : '获取聊天记录' }}</h1>
    </div>
    <nav class="desk-segments" aria-label="数据来源">
      <RouterLink :to="{ name: 'new' }">从 QQ 获取</RouterLink>
      <RouterLink :to="{ name: 'import' }">导入文件</RouterLink>
    </nav>
  </header>
</template>
