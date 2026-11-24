<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import type { Settings } from '../../store'
const { draft } = defineProps<{ draft: Settings }>()
import { costProfileKey, defaultCostOptions, fetchPrices, refreshPrices, fetchProviderModels, type PriceCatalog } from '../../api/ai'
import AiUsage from './AiUsage.vue'
const key = computed(()=>costProfileKey(draft))
watch(key,()=>{if(!draft.aiCostProfiles[key.value]) draft.aiCostProfiles[key.value]=defaultCostOptions()},{immediate:true})
const cfg = computed(()=>draft.aiCostProfiles[key.value]!)
const catalog = ref<PriceCatalog>({models:[],updatedAt:null,source:''})
const priceModel = ref('')
const models = ref<string[]>([])
const busy = ref(false)
const message = ref('')
const fields = [{key:'input',label:'普通输入'},{key:'output',label:'输出（含推理）'},{key:'cacheRead',label:'缓存读取'},{key:'cacheWrite',label:'缓存写入'}] as const
onMounted(async()=>{try{catalog.value=await fetchPrices()}catch(e){message.value=String(e)}})
async function update() {busy.value=true;try{catalog.value=await refreshPrices();message.value='模型价格表已更新，自定义价格保持原值。'}catch(e){message.value=String(e)}finally{busy.value=false}}
async function discover(){busy.value=true;try{models.value=(await fetchProviderModels(draft)).models;message.value=`读取到 ${models.value.length} 个模型，可在模型名称输入框选择。`}catch(e){message.value=String(e)}finally{busy.value=false}}
function applyPrice(){const row=catalog.value.models.find(m=>m.id===priceModel.value);if(!row){message.value='请先选择价格表中的模型';return}
  Object.assign(cfg.value,{priceModel:row.id,rates:{...row.rates},currency:row.currency,source:'LiteLLM: '+row.id});message.value='已使用所选公开价格。第三方转发服务请核对自己的实际费率。'}
function custom(){cfg.value.priceModel='';cfg.value.source='custom'}
</script>
<template>
  <article class="card card-lg cost-settings">
    <h2>成本预估与模型价格</h2>
    <p class="muted">价格按「接口地址 + 模型」分别保存。支持任意模型名称；新模型可更新价格表或手动定价。所有单价均为每百万 tokens，留空表示未知，0 表示免费。</p>
    <div class="cost-actions"><button class="btn btn-sm" :disabled="busy" @click="discover">读取接口模型列表</button><button class="btn btn-sm" :disabled="busy" @click="update">{{busy?'正在读取…':'更新公开模型价格'}}</button><small>{{catalog.models.length}} 个价格条目 · {{catalog.updatedAt ? new Date(catalog.updatedAt).toLocaleDateString() : '未加载'}}</small></div>
    <datalist id="ai-provider-models"><option v-for="model in models" :key="model" :value="model"/></datalist>
    <div class="price-picker"><input v-model="priceModel" list="ai-price-models" class="input" placeholder="搜索服务商 / 模型公开价格"><button class="btn btn-sm" :disabled="busy" @click="applyPrice">采用公开价格</button></div>
    <datalist id="ai-price-models"><option v-for="model in catalog.models" :key="model.id" :value="model.id">{{model.provider}}</option></datalist>
    <p class="muted">当前：{{cfg.priceModel ? '公开价格 · '+cfg.priceModel+'（生成时使用最新本地价格表）' : '自定义价格'}}。公开价格对应标准服务档位；套餐、转发折扣及其他档位请填写自定义价格。</p>
    <label>计价币种 <select v-model="cfg.currency" class="input" @change="custom"><option v-for="c in ['USD','CNY','EUR','JPY','GBP']" :key="c">{{c}}</option></select></label>
    <div class="cost-grid"><label v-for="field in fields" :key="field.key">{{field.label}} / 百万 tokens<input :value="cfg.rates[field.key] ?? ''" class="input" type="number" min="0" step="any" @input="custom();cfg.rates[field.key]=($event.target as HTMLInputElement).value===''?null:Number(($event.target as HTMLInputElement).value)"></label></div>
    <div class="cost-grid">
      <label>输入分词器<select v-model="cfg.tokenizer" class="input"><option value="auto">自动匹配；未知模型使用近似计数</option><option value="o200k_base">o200k_base（手动近似）</option><option value="cl100k_base">cl100k_base（手动近似）</option></select></label>
      <label>缓存预估<select v-model="cfg.cacheMode" class="input"><option value="history">同接口 / 模型历史比例，无历史按 0</option><option value="manual">手动假设比例</option><option value="none">不假设缓存命中或写入</option></select></label>
      <template v-if="cfg.cacheMode==='manual'"><label>预计缓存读取比例（0～1）<input v-model.number="cfg.cacheReadRatio" class="input" type="number" min="0" max="1" step="0.05"></label><label>预计缓存写入比例（0～1）<input v-model.number="cfg.cacheWriteRatio" class="input" type="number" min="0" max="1" step="0.05"></label></template>
      <label>输出 tokens / 中文字符（无历史时）<input v-model.number="cfg.outputTokenRatio" class="input" type="number" min="0.1" max="10" step="0.1"></label>
      <label>预计正文占模板最大字数比例<input v-model.number="cfg.outputFillRatio" class="input" type="number" min="0.1" max="1" step="0.05"></label>
      <label>每次请求预留推理 tokens（无历史时）<input v-model.number="cfg.reasoningTokens" class="input" type="number" min="0" max="1000000" step="100"></label>
    </div>
    <p class="muted">缓存实际命中由服务商决定；分词器不匹配时会标明近似。已有实测用量会校准输入和输出估算。输出与缓存都无法在生成前精确确定。</p>
    <p v-if="message" role="status">{{message}}</p>
    <AiUsage/>
  </article>
</template>
<style scoped>
.cost-settings{display:grid;gap:14px}.cost-settings h2{font-size:18px;margin:0}.cost-settings p{font-size:13px;line-height:1.7;margin:0}.cost-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}.cost-settings label{display:grid;gap:7px;font-size:13px}.cost-actions,.price-picker{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.price-picker input{flex:1;min-width:200px}.cost-actions small{color:var(--muted)}@media(max-width:600px){.cost-grid{grid-template-columns:1fr}}
</style>
