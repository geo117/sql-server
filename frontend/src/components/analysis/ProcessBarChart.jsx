import { FaChartColumn } from 'react-icons/fa6'

import { formatCompact, formatNumber, toNumber } from '../../utils/format'
import { processColor } from '../../utils/colors'
import EmptyState from '../common/EmptyState'

const MAX_BARS = 12

/**
 * Barras verticales de consumo por proceso, ordenadas de mayor a menor.
 * Cada barra es un botón: al activarla se abre la ficha del proceso.
 */
export default function ProcessBarChart({
  title,
  description,
  rows = [],
  metricKey,
  metricLabel,
  formatValue = formatCompact,
  onSelect,
}) {
  const ranked = rows
    .map((row) => ({ row, value: toNumber(row[metricKey]) }))
    .sort((a, b) => b.value - a.value)
    .slice(0, MAX_BARS)
  const max = Math.max(1, ...ranked.map((item) => item.value))

  return (
    <section className="panel chart-panel" aria-labelledby={`bar-${metricKey}`}>
      <div className="panel__head">
        <div>
          <h2 className="panel__title" id={`bar-${metricKey}`}>
            {title}
          </h2>
          <p className="panel__subtitle">{description}</p>
        </div>
        <span className="count-chip">{formatNumber(ranked.length)} procesos</span>
      </div>

      {ranked.length === 0 ? (
        <EmptyState
          icon={<FaChartColumn aria-hidden="true" />}
          title="Sin procesos para graficar"
          text="La última lectura no trajo procesos de usuario activos."
        />
      ) : (
        <>
          <div className="bar-chart" role="group" aria-label={title}>
            {ranked.map(({ row, value }, index) => {
              const ratio = value / max
              const color = processColor(row.session_id)
              const height = Math.max(value > 0 ? 4 : 1.5, ratio * 100)
              return (
                <button
                  type="button"
                  key={`${row.session_id}-${index}`}
                  className="bar-chart__item"
                  onClick={() => onSelect?.(row)}
                  aria-label={`SPID ${row.session_id}, ${row.login_name ?? 'sin usuario'}, ${metricLabel}: ${formatValue(value)}. Abrir ficha.`}
                  title={`${row.login_name ?? '—'} · ${row.database_name ?? '—'} · ${metricLabel}: ${formatValue(value)}`}
                >
                  <span className="bar-chart__value">{formatValue(value)}</span>
                  <span className="bar-chart__track">
                    <span
                      className="bar-chart__fill"
                      style={{ height: `${height}%`, background: color }}
                    />
                  </span>
                  <span className="bar-chart__label mono">{row.session_id ?? '—'}</span>
                  <span className="bar-chart__sub">{row.login_name ?? '—'}</span>
                </button>
              )
            })}
          </div>
          <p className="chart-note">
            El color identifica el SPID. Ordenado de mayor a menor; clic en una barra para abrir
            la ficha del proceso.
          </p>
        </>
      )}
    </section>
  )
}
