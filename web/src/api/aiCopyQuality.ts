// Local editorial hints; draft text is never sent back to a model for checking.
export function copyRepetition(rows: {id: string; text: string}[]): Record<string, string> {
  const notices: Record<string, string> = {}
  const normalized = (s: string) => s.replace(/[\p{P}\p{Z}\s]/gu, '').toLowerCase()
  const grams = (s: string) => new Set(Array.from(s).slice(1).map((c, i) => Array.from(s)[i] + c))
  for (let i = 0; i < rows.length; i++) {
    const a = normalized(rows[i]!.text)
    if (a.length < 8) continue
    for (let j = 0; j < i; j++) {
      const b = normalized(rows[j]!.text)
      if (b.length < 8) continue
      const left = grams(a), right = grams(b)
      const common = [...left].filter(g => right.has(g)).length
      if (a === b || common / Math.max(left.size, right.size) >= .65 || a.slice(0, 6) === b.slice(0, 6)) {
        notices[rows[i]!.id] = '和另一屏的措辞较接近，可以换个角度或保留默认文案。'
        notices[rows[j]!.id] = '和另一屏的措辞较接近，可以换个角度或保留默认文案。'
      }
    }
  }
  return notices
}
