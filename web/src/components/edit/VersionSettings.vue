<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { checkForUpdate, fetchVersionInfo, type UpdateCheck, type VersionInfo } from '../../api/settings'

const info = ref<VersionInfo>()
const infoError = ref('')
const checking = ref(false)
const result = ref<UpdateCheck>()
const checkError = ref('')

onMounted(async () => {
  try { info.value = await fetchVersionInfo() }
  catch (error) { infoError.value = (error as Error).message }
})

async function check() {
  if (checking.value) return
  checking.value = true
  checkError.value = ''
  result.value = undefined
  try { result.value = await checkForUpdate() }
  catch (error) { checkError.value = (error as Error).message }
  finally { checking.value = false }
}
</script>

<template>
  <div>
    <section class="desk-section" aria-labelledby="app-version-heading">
      <div class="row version-heading">
        <h2 id="app-version-heading">应用版本</h2>
        <button class="btn btn-sm" type="button" :disabled="checking" @click="check">
          {{ checking ? '正在检查…' : '检查更新' }}
        </button>
      </div>
      <p v-if="info" class="muted">当前版本 <code>{{ info.version }}</code></p>
      <p v-else-if="infoError" class="desk-alert" role="alert">{{ infoError }}</p>
      <p v-else class="muted" role="status">正在读取版本…</p>
      <p v-if="checking" class="muted" role="status">正在查询 GitHub 发布列表…</p>
      <div v-else-if="checkError">
        <p class="desk-alert" role="alert">{{ checkError }}</p>
        <a v-if="info" :href="info.releasesPage" target="_blank" rel="noopener noreferrer">前往 GitHub 发布页</a>
      </div>
      <div v-else-if="result" role="status">
        <template v-if="result.available && result.latest">
          <p>发现{{ result.latest.prerelease ? '预发布版本' : '新版本' }} <code>{{ result.latest.version }}</code></p>
          <a :href="result.latest.url" target="_blank" rel="noopener noreferrer">前往 GitHub 发布页</a>
        </template>
        <p v-else class="muted">{{ result.latest ? '当前已是最新版本' : '暂未找到可用的发布版本' }}</p>
      </div>
    </section>
    <section v-if="info" class="desk-section" aria-labelledby="template-versions-heading">
      <h2 id="template-versions-heading">已安装模板</h2>
      <table v-if="info.templates.length" class="desk-table" aria-labelledby="template-versions-heading">
        <thead><tr><th scope="col">模板</th><th scope="col">版本</th></tr></thead>
        <tbody>
          <tr v-for="template in info.templates" :key="template.id">
            <th scope="row">{{ template.name }}</th>
            <td><code v-if="template.version">{{ template.version }}</code><span v-else class="muted">未标注</span></td>
          </tr>
        </tbody>
      </table>
      <p v-else class="muted">没有已安装的模板</p>
    </section>
  </div>
</template>

<style scoped>
.version-heading { justify-content: space-between; flex-wrap: wrap; }
</style>
