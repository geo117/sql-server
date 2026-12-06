/**
 * Utilidades para interpretar el histórico de lecturas.
 *
 * Un episodio se marca en la lectura donde empieza, no en cada muestra
 * mientras persiste. Un bloqueo empieza cuando pasa de 0 a >0; una lentitud
 * empieza cuando el número de consultas lentas aumenta. Así las verticales de
 * las gráficas señalan el momento del incidente y no generan una rejilla
 * ilegible cuando una consulta lenta se mantiene durante minutos.
 */

export function isBlockedPoint(point) {
  return Number(point?.blocked) > 0
}

export function isBlockStart(points, index) {
  if (!isBlockedPoint(points[index])) return false
  return index === 0 || !isBlockedPoint(points[index - 1])
}

export function isSlowStart(points, index) {
  const current = Number(points[index]?.slow) || 0
  const previous = index > 0 ? Number(points[index - 1]?.slow) || 0 : 0
  return current > previous
}
