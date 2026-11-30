<script setup lang="ts">
import type { CostOptions } from '../../api/ai'
const { costOptions: cfg } = defineProps<{ costOptions: CostOptions }>()
const fields = [{key:'input',label:'普通输入'},{key:'output',label:'输出（含推理）'},{key:'cacheRead',label:'缓存读取'},{key:'cacheWrite',label:'缓存写入'}] as const
</script>
<template>
  <article class="card card-lg cost-settings">
    <h2>成本预估与模型价格</h2>
    <p class="muted">价格只用于当前配置，单价单位为每百万 tokens。留空表示未知，0 表示免费。</p>
    <label>计价币种 <select v-model="cfg.currency" class="input"><option v-for="c in ['USD','CNY','EUR','JPY','GBP']" :key="c">{{c}}</option></select></label>
    <div class="cost-grid"><label v-for="field in fields" :key="field.key">{{field.label}} / 百万 tokens<input :value="cfg.rates[field.key] ?? ''" class="input" type="number" min="0" step="any" @input="cfg.rates[field.key]=($event.target as HTMLInputElement).value===''?null:Number(($event.target as HTMLInputElement).value)"></label></div>
    <div class="cost-grid">
      <label>输入分词器<select v-model="cfg.tokenizer" class="input"><option value="auto">自动匹配；未知模型使用近似计数</option><option value="o200k_base">o200k_base（手动近似）</option><option value="cl100k_base">cl100k_base（手动近似）</option></select></label>
      <label>缓存预估<select v-model="cfg.cacheMode" class="input"><option value="history">同接口 / 模型历史比例，无历史按 0</option><option value="manual">手动假设比例</option><option value="none">不假设缓存命中或写入</option></select></label>
      <template v-if="cfg.cacheMode==='manual'"><label>预计缓存读取比例（0～1）<input v-model.number="cfg.cacheReadRatio" class="input" type="number" min="0" max="1" step="0.05"></label><label>预计缓存写入比例（0～1）<input v-model.number="cfg.cacheWriteRatio" class="input" type="number" min="0" max="1" step="0.05"></label></template>
      <label>输出 tokens / 中文字符（无历史时）<input v-model.number="cfg.outputTokenRatio" class="input" type="number" min="0.1" max="10" step="0.1"></label>
      <label>预计正文占模板最大字数比例<input v-model.number="cfg.outputFillRatio" class="input" type="number" min="0.1" max="1" step="0.05"></label>
      <label>每次请求预留推理 tokens（无历史时）<input v-model.number="cfg.reasoningTokens" class="input" type="number" min="0" max="1000000" step="100"></label>
    </div>
    <p class="muted">缓存实际命中由服务商决定；分词器不匹配时会标明近似。已有实测用量会校准输入和输出估算。输出与缓存都无法在生成前精确确定。</p>
  </article>
</template>
<style scoped>
.cost-settings{display:grid;gap:14px}.cost-settings h2{font-size:18px;margin:0}.cost-settings p{font-size:13px;line-height:1.7;margin:0}.cost-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}.cost-settings label{display:grid;gap:7px;font-size:13px}@media(max-width:600px){.cost-grid{grid-template-columns:1fr}}
</style>
