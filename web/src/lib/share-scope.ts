import type { Privacy } from '../types/analysis'

export const shareFields = {
  group_name: '群名', group_id: '群号', uin: '成员号码', nickname: '昵称', avatar: '头像',
  excerpts: '原话', filename: '文件名', precise_time: '精确时间', personal_entry: '个人报告',
}

export function shareScope(policy?: Privacy, base?: Privacy) {
  if (!Array.isArray(policy?.hide)) return '分享范围未记录'
  const hidden = new Set([...policy.hide, ...(base?.hide ?? [])])
  const visible = Object.entries(shareFields).filter(([key]) => !hidden.has(key)).map(([, label]) => label)
  if (!visible.length) return '公开传播 · 已隐藏全部可选字段'
  const scope = hidden.size ? '自定义范围' : '群内分享'
  return scope + ' · 保留' + visible.join('、')
}
