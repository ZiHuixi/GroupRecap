import type { OutputRef } from '../types/analysis'
export function sourceKey(ref: OutputRef): string { return ref.itemId + '::' + ref.outputId }
export function sourceRef(value: string): OutputRef {
  const parts = value.split('::')
  if (parts.length !== 2 || !parts[0] || !parts[1]) throw new Error('分析输出引用不完整')
  return { itemId: parts[0], outputId: parts[1] }
}
