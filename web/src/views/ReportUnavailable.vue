<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
const route = useRoute()
const target = computed(() => ['theme', 'editor', 'publish'].find(name => name === route.query.target) || 'editor')
</script>

<template>
  <section class="desk-page">
    <header class="desk-heading"><h1>无法打开报告</h1></header>
    <p class="desk-alert" role="alert">{{ route.query.reason || '报告不存在或本地服务不可用。' }}</p>
    <div class="row">
      <RouterLink class="btn" :to="{ name: 'reports' }">返回报告列表</RouterLink>
      <RouterLink class="btn btn-primary" :to="{ name: target, params: { id: route.params.id } }">重试</RouterLink>
    </div>
  </section>
</template>
