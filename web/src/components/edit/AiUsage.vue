<script setup lang="ts">
import { ref, watch } from 'vue'
import { fetchUsage, money, type UsageHistory } from '../../api/ai'
const props = defineProps<{reportId?: string; revision?: number}>()
const history = ref<UsageHistory | null>(null)
const error = ref('')
const loading = ref(false)
let revision = 0
const labels: Record<string,string> = {success:'成功',partial_output:'部分文案已保底',failed:'请求失败',interrupted:'请求中断，费用未知',invalid_output:'文案校验失败',pending:'请求中 / 中断',received:'已收到回复'}
const results: Record<string,string> = {...labels, adjusted:'已调整', fallback:'保留原文案'}
async function load(more = false) {
  const current = ++revision
  loading.value = true
  try {
    const previous = more ? history.value?.records ?? [] : []
    const next = await fetchUsage(props.reportId, previous.length)
    if (current !== revision) return
    next.records = [...new Map([...previous, ...next.records].map(row => [row.id, row])).values()]
    history.value = next
    error.value = ''
  } catch (cause) {
    if (current === revision) error.value = String(cause)
  } finally { if (current === revision) loading.value = false }
}
watch(()=>[props.reportId,props.revision],()=>load(),{immediate:true})
const tokens = (value: number | null | undefined) => value == null ? '未报告' : value.toLocaleString()
</script>
<template>
  <details class="usage-box">
    <summary>实际用量账本 · {{history?.totalRequests || 0}} 次请求</summary>
    <p class="muted">记录服务商返回的用量；缓存属于输入，推理属于输出，不重复相加。金额按请求当时的价格快照计算，实际扣费以服务商账单为准。失败和未采用的文案也会记账。</p>
    <p v-if="error" role="alert">{{error}}</p>
    <div v-for="(total,currency) in history?.totals" :key="currency" class="usage-summary">
      <b>{{currency}} · {{total.incomplete===total.requests ? '完整费用未确定' : '已完整计价 '+money(total.cost,String(currency))}}</b>
      <span>输入 {{total.missingUsage===total.requests ? '未报告' : tokens(total.input)}} / 输出 {{total.missingUsage===total.requests ? '未报告' : tokens(total.output)}} / 缓存读 {{total.missingCacheRead===total.requests ? '未报告' : tokens(total.cacheRead)}} / 写 {{total.missingCacheWrite===total.requests ? '未报告' : tokens(total.cacheWrite)}}</span>
      <span v-if="total.incomplete">{{total.incomplete}} 次费用未完整确定；按已知用量及普通输入费率计算的基准 {{money(total.baseline,String(currency))}}，不包含未返回用量的请求。</span>
      <span v-if="total.missingUsage || total.missingCacheRead || total.missingCacheWrite">未报告：输入/输出 {{total.missingUsage}} 次，缓存读 {{total.missingCacheRead}} 次，缓存写 {{total.missingCacheWrite}} 次。上方 token 合计仅包含已报告数值。</span>
    </div>
    <div class="usage-records" v-if="history?.records.length">
      <article v-for="row in history.records" :key="row.id" class="usage-record">
        <div class="usage-record-heading">
          <strong>{{row.scope === 'image' ? '识图' : row.jobId ? '批量文案' : row.scope === 'person' ? '个人文案' : '群聊文案'}} · {{labels[row.status] || row.status}}</strong>
          <small>{{new Date(row.createdAt).toLocaleString()}}<template v-if="row.durationSeconds != null"> · {{row.durationSeconds.toFixed(1)}} 秒</template></small>
        </div>
        <small>{{row.model}} · 任务 {{(row.jobId || row.runId || row.id).slice(-8)}}<template v-if="row.unitId != null"> · 请求 {{row.unitId + 1}}</template><template v-if="row.slots"> · {{row.slots}} 处</template></small>
        <dl class="usage-metrics">
          <div><dt>输入</dt><dd>{{tokens(row.usage?.input)}}</dd></div>
          <div><dt>输出</dt><dd>{{tokens(row.usage?.output)}}<small v-if="row.usage?.reasoning != null"> · 推理 {{tokens(row.usage.reasoning)}}</small></dd></div>
          <div><dt>缓存读 / 写</dt><dd>{{tokens(row.usage?.cacheRead)}} / {{tokens(row.usage?.cacheWrite)}}</dd></div>
          <div><dt>费用</dt><dd>{{money(row.cost?.total,row.pricing.currency)}}<small v-if="row.cost?.total == null && row.cost?.baseline != null"> · 基准 {{money(row.cost.baseline,row.pricing.currency)}}</small></dd></div>
        </dl>
          <details class="usage-detail">
            <summary>查看请求结果</summary>
            <small v-if="row.analysisId">报告 {{row.analysisId}}<template v-if="row.template"> · {{row.template}}</template></small>
            <p v-if="row.error">{{row.error}}</p>
            <p v-if="row.description">{{row.description}}</p>
            <small v-if="row.resourceId">素材 {{row.resourceId}}</small>
            <div v-for="result in row.results" :key="result.id" class="usage-result">
              <b>{{result.label || result.id}}</b> · {{results[result.status] || result.status}}
              <small v-if="result.member"> · 成员 {{result.member}}</small>
              <p v-if="result.text">{{result.text}}</p><p v-if="result.message" class="muted">{{result.message}}</p>
            </div>
            <p v-if="!row.description && !row.results?.length && !row.error" class="muted">这条记录没有结果明细。</p>
          </details>
      </article>
    </div>
    <button class="btn btn-sm" :disabled="loading" @click="load()">刷新账本</button>
    <button v-if="history && history.records.length < history.totalRequests" class="btn btn-sm" :disabled="loading" @click="load(true)">加载较早的请求</button>
  </details>
</template>
<style scoped>
.usage-box { min-width: 0; max-width: 100%; font-size: 12px; line-height: 1.6; padding: 14px; border: 1px solid var(--border); border-radius: 10px; overflow-wrap: anywhere; }
.usage-box summary { cursor: pointer; font-weight: 600; }
.usage-summary { display: grid; gap: 4px; margin: 12px 0; }
.usage-records { display: grid; gap: 8px; max-height: 420px; overflow-y: auto; margin-bottom: 12px; }
.usage-record { display: grid; gap: 4px; min-width: 0; padding: 9px; border: 1px solid var(--border); border-radius: var(--radius-sm); }
.usage-record-heading { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 10px; }
.usage-metrics { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 104px), 1fr)); gap: 4px; margin: 3px 0; }
.usage-metrics > div { min-width: 0; padding: 4px 6px; background: var(--panel-2); border-radius: var(--radius-sm); }
.usage-metrics dt, small { color: var(--muted); }
.usage-metrics dd { margin: 0; font-variant-numeric: tabular-nums; }
.usage-detail p { white-space: pre-line; margin: 6px 0; }
.usage-result { margin-top: 8px; padding-top: 8px; border-top: 1px solid var(--border); }
</style>
