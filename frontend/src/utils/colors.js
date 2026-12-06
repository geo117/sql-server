/**
 * Paleta categórica para identificar procesos en las gráficas.
 * El color se deriva del SPID para que el mismo proceso conserve su color
 * entre la gráfica de CPU y la de lecturas.
 */
const PALETTE = [
  '#38bdf8',
  '#60a5fa',
  '#818cf8',
  '#a78bfa',
  '#c084fc',
  '#e879f9',
  '#f472b6',
  '#fb7185',
  '#fb923c',
  '#fbbf24',
  '#2dd4bf',
  '#22d3ee',
]

export function processColor(spid) {
  const numeric = Math.abs(Number.parseInt(spid, 10) || 0)
  return PALETTE[numeric % PALETTE.length]
}
