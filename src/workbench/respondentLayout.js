export function chunkRows(items, columns) {
  const width = Math.max(1, Number(columns) || 1)
  const rows = []
  for (let i = 0; i < items.length; i += width) {
    rows.push(items.slice(i, i + width))
  }
  return rows
}
