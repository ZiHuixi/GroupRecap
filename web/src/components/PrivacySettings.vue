<script setup lang="ts">
import type { Privacy } from '../types/analysis'
const props=defineProps<{modelValue:Privacy;disabled?:boolean;context?:'analysis';wechat?:boolean}>()
const emit=defineEmits<{(e:'update:modelValue',value:Privacy):void}>()
const fields=[
 ['group_name','群名称','标题、页脚和群资料中的名称'],['group_id','群号','可用于搜索群聊的号码'],
 ['uin','成员 QQ 号','保留昵称，号码替换为稳定代号；移除含号码的远程头像地址'],
 ['nickname','成员昵称与历史昵称','用群友代号代替，保留统计关系'],['avatar','成员头像','包含海报和个人报告中的头像'],
 ['excerpts','聊天原文与例句','词语、梗和统计保留，消息原文不发布'],['filename','文件名','文件数量和大小统计保留'],
 ['precise_time','精确事件时间','只保留日期，小时/月度汇总保留'],['personal_entry','个人报告','移除个人报告入口和个人阅读数据']
]
function preset(mode:Privacy['mode']){emit('update:modelValue',{mode,hide:mode==='public'?fields.map(f=>f[0]!):[]})}
function toggle(key:string,hidden:boolean){const hide=new Set(props.modelValue.hide||[]);hidden?hide.add(key):hide.delete(key);emit('update:modelValue',{mode:props.modelValue.mode,hide:[...hide]})}
function fieldText(field:string[]) {
  if (props.wechat && field[0] === 'uin') return ['成员标识', '将本机成员标识替换为分享代号，保留统计关系']
  if (props.wechat && field[0] === 'group_id') return ['群标识', '用于在本机区分群聊']
  if (props.wechat && field[0] === 'nickname') return ['成员昵称', '用群友代号代替，保留统计关系']
  return field.slice(1)
}
</script>
<template>
 <div class="privacy-settings">
  <div class="privacy-presets"><button type="button" class="btn btn-sm" :disabled="disabled" @click="preset('share')" :aria-pressed="modelValue.mode === 'share' && !modelValue.hide?.length">{{ context === 'analysis' ? '保留字段' : '群内分享：全部保留' }}</button><button type="button" class="btn btn-sm" :disabled="disabled" @click="preset('public')" :aria-pressed="modelValue.mode === 'public' && modelValue.hide?.length === fields.length">{{ context === 'analysis' ? '隐藏全部可选字段' : '公开传播：全部隐藏' }}</button></div>
  <p v-if="context !== 'analysis'" class="muted">勾选要隐藏的内容。默认保留群内辨识信息和号码；可按传播范围调整。导出时会移除对应数据。</p>
  <div class="privacy-checks" :class="{ 'privacy-checks-grid': context === 'analysis' }">
  <label v-for="field in fields" :key="field[0]" class="privacy-field"><input type="checkbox" :disabled="disabled" :checked="modelValue.hide?.includes(field[0]!)" @change="toggle(field[0]!,($event.target as HTMLInputElement).checked)"/><span>隐藏{{fieldText(field)[0]}}<small>{{fieldText(field)[1]}}</small></span></label>
  </div>
 </div>
</template>
<style scoped>
.privacy-settings{display:grid;gap:12px}.privacy-presets{display:flex;gap:8px;flex-wrap:wrap}.privacy-checks{display:grid;gap:10px}.privacy-checks-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.privacy-presets .btn[aria-pressed=true]{border-color:var(--accent);color:var(--accent);background:var(--accent-soft)}.privacy-field{display:flex;align-items:start;gap:10px;font-size:13px;line-height:1.6}.privacy-field input{margin-top:4px}.privacy-field small{display:block;color:var(--muted)}.privacy-settings>p{font-size:12px;margin:0;line-height:1.7}
</style>
