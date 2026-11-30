import type { OutputRef } from '../types/analysis'
export function sourceKey(ref: OutputRef): string { return ref.itemId + '::' + ref.outputId }
export function sourceRef(value: string): OutputRef {
  const parts = value.split('::')
  if (parts.length !== 2 || !parts[0] || !parts[1]) throw new Error('分析输出引用不完整')
  return { itemId: parts[0], outputId: parts[1] }
}


export function outputLabel(id: string): string {
  return ({ main: '主要结果', personal: '个人明细', dedup: '连续复读计一次',
    summary: '汇总', people: '成员名单' } as Record<string, string>)[id] ?? '其他结果'
}
