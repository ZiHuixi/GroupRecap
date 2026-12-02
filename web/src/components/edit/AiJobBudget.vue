<script setup lang="ts">
import {computed} from 'vue'
import {money,moneyRange,type CopyJob,type BudgetPrediction} from '../../api/ai'
const props=defineProps<{job:CopyJob}>()
const budget=computed(()=>props.job.budget)
const initial=computed(()=>props.job.initialBudget)
const interval=(p:BudgetPrediction)=>p.range.low==null?p.textRange:p.range
const textOnly=(p:BudgetPrediction)=>p.range.low==null&&p.textRange?.low!=null
const projected=computed(()=>budget.value?.projected.low==null?budget.value?.projectedText:budget.value?.projected)
const reference=computed(()=>budget.value?.spent.unknownUsage&&!budget.value?.spent.pricedRequests?null:budget.value?.spent.reference)
</script>
<template>
  <section v-if="budget && initial" class="job-budget" aria-label="本次任务预算">
    <h2>任务费用</h2>
    <dl class="budget-grid">
      <div><dt>已记录参考费用</dt><dd>{{ money(reference,budget.currency) }}</dd></div>
      <div v-if="job.status !== 'completed'"><dt>剩余预计{{ textOnly(budget.remaining) ? '（文案）' : '' }}</dt><dd>{{ moneyRange(interval(budget.remaining),budget.currency) }}</dd></div>
    </dl>
    <p v-if="budget.spent.unknownUsage" class="budget-warning">{{ budget.spent.unknownUsage }} 次请求费用未知。失败请求也可能已计费。</p>
    <details class="desk-details">
      <summary>查看预算与计价说明</summary>
      <p>最初预算{{ textOnly(initial) ? '（文案）' : '' }} {{ moneyRange(interval(initial),initial.currency) }}</p>
      <p v-if="job.status !== 'completed'">可计算部分全程预计 {{ moneyRange(projected,budget.currency) }} · 近期相似样本 {{ budget.remaining.historySamples }} 次。</p>
      <p v-if="job.status !== 'completed' && budget.projected.low == null">剩余识图费用或价格尚未确定，当前范围可能仅含文案。</p>
      <p v-if="budget.spent.pricedRequests || !budget.spent.unknownUsage">文案 {{ money(budget.spent.copy,budget.currency) }} · 识图 {{ money(budget.spent.image,budget.currency) }} · 其中重试 {{ money(budget.spent.retry,budget.currency) }}（{{ budget.retries }} 次，不重复相加）</p>
      <p v-else>当前请求缺少用量或适用价格，暂无法拆分文案、识图与重试费用。</p>
      <p v-if="budget.comparison">{{ budget.comparison.scope === 'text' ? '文案' : '' }}{{ budget.comparison.referenceOnly ? '参考费用' : '已记录费用' }}{{ budget.comparison.referenceWithinRange ? '落在' : '超出' }}最初{{ budget.comparison.scope === 'text' ? '文案' : '' }}预算区间。</p>
      <p v-if="budget.spent.incompleteCache" class="budget-warning">{{ budget.spent.incompleteCache }} 次请求缺少完整缓存字段，已报告缓存按对应费率、其余输入按普通费率参考计算。</p>
      <p v-for="(spent,currency) in budget.otherCurrencies" :key="currency" class="budget-warning">另有 {{ money(spent.reference,String(currency)) }} 已记录参考费用（费用未知 {{ spent.unknownUsage }} 次），按币种分别计算。</p>
      <p>继续时改价仅影响之后的请求。实际扣费以服务商账单为准。</p>
      <p v-if="initial.pricing">最初价格／百万 token：输入 {{ initial.pricing.rates.input ?? '未知' }} · 输出 {{ initial.pricing.rates.output ?? '未知' }} · 缓存读 {{ initial.pricing.rates.cacheRead ?? '未知' }} · 写 {{ initial.pricing.rates.cacheWrite ?? '未知' }}</p>
    </details>
  </section>
</template>

<style scoped>
.job-budget { display: grid; gap: 10px; padding: 16px; border: 1px solid var(--border); border-radius: var(--radius); background: var(--panel); }
.job-budget h2 { font-size: var(--text-label); }
.budget-grid { display: grid; grid-template-columns: repeat(auto-fit,minmax(min(112px,100%),1fr)); gap: 8px; margin: 0; }
.budget-grid > div { padding: 8px; border-radius: var(--radius-sm); background: var(--panel-2); }
.budget-grid dt, .job-budget p { color: var(--muted); font-size: var(--text-xs); }
.budget-grid dd { margin: 2px 0 0; overflow-wrap: anywhere; font-size: var(--text-label); font-weight: 650; font-variant-numeric: tabular-nums; }
.job-budget details p + p { margin-top: 5px; }
.job-budget .budget-warning { color: #806121; }
</style>
