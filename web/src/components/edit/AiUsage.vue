<script setup lang="ts">
import { ref, watch } from 'vue'
import { fetchUsage, money, type UsageHistory } from '../../api/ai'
const props = defineProps<{reportId?: string; revision?: number}>()
const history = ref<UsageHistory | null>(null)
const error = ref('')
const labels: Record<string,string> = {success:'成功',partial_output:'部分文案已保底',failed:'请求失败',interrupted:'请求中断，费用未知',invalid_output:'文案校验失败',pending:'请求中 / 中断',received:'已收到回复'}
async function load() {try {history.value=await fetchUsage(props.reportId);error.value=''} catch(e) {error.value=String(e)}}
watch(()=>[props.reportId,props.revision],load,{immediate:true})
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
    <div class="usage-table" v-if="history?.records.length">
      <table><thead><tr><th>时间 / 模型</th><th>状态</th><th>输入</th><th>输出（含推理）</th><th>缓存读 / 写</th><th>费用</th></tr></thead>
      <tbody><tr v-for="row in history.records" :key="row.id">
        <td>{{new Date(row.createdAt).toLocaleString()}}<br>{{row.model}}</td><td>{{labels[row.status] || row.status}}<br>{{row.slots}} 处<details v-if="row.error" class="usage-error"><summary>{{row.status==='partial_output'?'保底说明':'失败原因'}}</summary><p>{{row.error}}</p></details></td>
        <td>{{tokens(row.usage?.input)}}</td><td>{{tokens(row.usage?.output)}}<small v-if="row.usage?.reasoning != null"><br>其中推理 {{tokens(row.usage.reasoning)}}</small></td>
        <td>{{tokens(row.usage?.cacheRead)}} / {{tokens(row.usage?.cacheWrite)}}</td>
        <td>{{money(row.cost?.total,row.pricing.currency)}}<small v-if="row.cost?.total == null && row.cost?.baseline != null"><br>基准 {{money(row.cost.baseline,row.pricing.currency)}}</small></td>
      </tr></tbody></table>
    </div>
    <button class="btn btn-sm" @click="load">刷新账本</button>
  </details>
</template>
<style scoped>
.usage-box{font-size:12px;line-height:1.7;padding:14px;border:1px solid var(--border);border-radius:10px}.usage-box summary{cursor:pointer;font-weight:600}.usage-summary{display:grid;gap:4px;margin:12px 0}.usage-table{overflow:auto;max-height:300px;margin-bottom:12px}table{width:100%;border-collapse:collapse;white-space:nowrap}td,th{text-align:left;padding:8px;border-bottom:1px solid var(--border);vertical-align:top}.usage-error{white-space:normal;min-width:180px;max-width:360px}.usage-error p{white-space:pre-line;overflow-wrap:anywhere;margin:6px 0}.usage-error summary{color:#c84444}small{color:var(--muted)}
</style>
