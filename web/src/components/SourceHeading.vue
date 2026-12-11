<script setup lang="ts">
import WorkspaceIcon from './WorkspaceIcon.vue'
</script>

<template>
  <header class="desk-heading">
    <div class="desk-title">
      <span class="desk-glyph"><WorkspaceIcon name="connection" :size="22" /></span>
      <h1>从 QQ 获取聊天记录</h1>
    </div>
    <RouterLink class="btn" :to="{ name: 'history' }">返回聊天记录</RouterLink>
  </header>
</template>
