export function normalizeCounts(items, target = 200) {
  const total = items.reduce((sum, item) => sum + (Number(item.n) || 0), 0)
  if (!total || !target) return items.map((item) => ({ ...item }))

  const scaled = items.map((item, index) => {
    const raw = ((Number(item.n) || 0) * target) / total
    const base = Math.floor(raw)
    return { item, index, base, rest: raw - base }
  })

  let left = target - scaled.reduce((sum, row) => sum + row.base, 0)
  scaled
    .sort((a, b) => b.rest - a.rest || a.index - b.index)
    .forEach((row) => {
      if (left > 0) {
        row.base += 1
        left -= 1
      }
    })

  return scaled
    .sort((a, b) => a.index - b.index)
    .map(({ item, base }) => ({ ...item, displayN: base }))
}
