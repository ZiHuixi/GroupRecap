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
  <section v-if="budget&&initial" class="job-budget" aria-label="本次任务预算">
    <div class="budget-line"><strong>{{job.status==='completed'?'本次用量参考费用':budget.spent.unknownUsage||Object.keys(budget.otherCurrencies).length?'可计算部分预计':'全程预计'}} <span>{{job.status==='completed'?money(reference,budget.currency):moneyRange(projected,budget.currency)}}</span></strong><small v-if="job.status!=='completed'&&budget.projected.low==null">剩余识图费用或价格尚未确定，当前范围可能仅含文案</small></div>
    <div class="budget-grid"><div><small>已记录参考费用</small><b>{{money(reference,budget.currency)}}</b></div><div><small>剩余预计{{textOnly(budget.remaining)?'（文案）':''}}</small><b>{{moneyRange(interval(budget.remaining),budget.currency)}}</b></div><div><small>最初预算{{textOnly(initial)?'（文案）':''}}</small><b>{{moneyRange(interval(initial),initial.currency)}}</b></div></div>
    <p v-if="job.status!=='completed'">随正常生成返回的用量更新；近期相似样本 {{budget.remaining.historySamples}} 次。无需额外试生成。</p>
    <p v-if="budget.spent.pricedRequests||!budget.spent.unknownUsage">文案 {{money(budget.spent.copy,budget.currency)}} · 识图 {{money(budget.spent.image,budget.currency)}} · 其中重试 {{money(budget.spent.retry,budget.currency)}}（{{budget.retries}} 次，不重复相加）</p>
    <p v-else>当前请求缺少用量或适用价格，暂无法拆分文案、识图与重试费用。</p>
    <p v-if="budget.comparison">{{budget.comparison.scope==='text'?'文案':''}}{{budget.comparison.referenceOnly?'参考费用':'已记录费用'}}{{budget.comparison.referenceWithinRange?'落在':'超出'}}最初{{budget.comparison.scope==='text'?'文案':''}}预算区间。</p>
    <p v-if="budget.spent.unknownUsage" class="budget-warning">{{budget.spent.unknownUsage}} 次请求的费用未知，未加入参考费用或全程预计；失败请求也可能已计费。</p>
    <p v-if="budget.spent.incompleteCache" class="budget-warning">{{budget.spent.incompleteCache}} 次请求缺少完整缓存字段，已报告缓存按对应费率、其余输入按普通费率参考计算。</p>
    <p v-for="(spent,currency) in budget.otherCurrencies" :key="currency" class="budget-warning">另有 {{money(spent.reference,String(currency))}} 已记录参考费用（费用未知 {{spent.unknownUsage}} 次）；不同币种分别列示，未加入上方合计。</p>
    <details><summary>查看预算与计价说明</summary><p>最初预算在任务创建时冻结。继续时改价仅影响之后的请求；已发生费用按每次请求保存的价格计算。区间不是扣费上限，实际扣费以服务商账单为准。</p><p v-if="initial.pricing">最初价格／百万 token：输入 {{initial.pricing.rates.input??'未知'}} · 输出 {{initial.pricing.rates.output??'未知'}} · 缓存读 {{initial.pricing.rates.cacheRead??'未知'}} · 写 {{initial.pricing.rates.cacheWrite??'未知'}}（{{initial.currency}}）</p></details>
  </section>
</template>
<style scoped>
.job-budget{padding:14px 16px;border:1px solid var(--border);border-radius:10px;margin-bottom:14px;font-size:12px;line-height:1.7}.budget-line{display:flex;flex-wrap:wrap;gap:8px;align-items:baseline}.budget-line strong{font-size:14px}.budget-line strong span{font-size:19px}.budget-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:12px 0}.budget-grid div{display:grid;gap:3px}.budget-grid b{overflow-wrap:anywhere;font-variant-numeric:tabular-nums}.job-budget small,.job-budget p{color:var(--muted)}.job-budget p{margin:5px 0}.job-budget .budget-warning{color:#8a6828}.job-budget summary{cursor:pointer;color:var(--muted)}@media(max-width:650px){.budget-grid{grid-template-columns:1fr}.budget-line strong span{display:block}}
</style>
