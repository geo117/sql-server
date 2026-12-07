import { useMemo, useState } from 'react'
import { FaChartLine } from 'react-icons/fa6'

import { formatClock, formatCompact, toNumber } from '../../utils/format'
import { isBlockStart, isSlowStart } from '../../utils/history'
import EmptyState from '../common/EmptyState'

const WIDTH = 100
const HEIGHT = 40
const WINDOW_POINTS = 60

function buildPath(values, max) {
  if (values.length < 2) return ''
  const span = Math.max(values.length - 1, 1)
  return values
    .map((value, index) => {
      const x = (index / span) * WIDTH
      const y = HEIGHT - (Number(value) / max) * (HEIGHT - 7) - 3
      return `${index === 0 ? 'M' : 'L'}${x.toFixed(2)},${y.toFixed(2)}`
    })
    .join(' ')
}

function pointAt(value, index, count, max) {
  const span = Math.max(count - 1, 1)
  return {
    x: (index / span) * WIDTH,
    y: HEIGHT - (Number(value) / max) * (HEIGHT - 7) - 3,
  }
}

function ArrowAxis({ labels, side }) {
  return (
    <div className={`line-chart__y line-chart__y--${side}`} aria-hidden="true">
      {labels.map((label) => (
        <span key={label}>{label}</span>
      ))}
    </div>
  )
}

/**
 * Gráfica de líneas con puntos y una línea vertical por cada lectura.
 * Las lecturas con bloqueo se marcan en rojo y las lentas en ámbar, para
 * ubicar el momento exacto del incidente sobre la serie.
 */
export default function MetricLineChart({
  title,
  description,
  history = [],
  series = [],
  formatValue = formatCompact,
}) {
  const points = useMemo(() => history.slice(-WINDOW_POINTS), [history])
  const [hovered, setHovered] = useState(null)

  const leftSeries = series.filter((item) => item.axis !== 'right')
  const rightSeries = series.filter((item) => item.axis === 'right')
  const count = points.length
  const span = Math.max(count - 1, 1)
  const ready = count >= 2

  const leftMax = Math.max(
    1,
    ...leftSeries.flatMap((item) => points.map((point) => toNumber(point[item.key]))),
  )
  const rightMax = Math.max(
    1,
    ...rightSeries.flatMap((item) => points.map((point) => toNumber(point[item.key]))),
  )

  const active = hovered === null ? null : points[hovered]
  const activeX = hovered === null ? 0 : (hovered / span) * 100
  const tooltipOnLeft = activeX > 80
  const xLabels = count
    ? [0, Math.round((count - 1) / 3), Math.round(((count - 1) * 2) / 3), count - 1].map(
        (index) => formatClock(points[index].t),
      )
    : ['—', '—', '—', '—']

  const leftLabels = [formatValue(leftMax), formatValue(leftMax / 2), '0']
  const rightLabels = rightSeries.length
    ? [formatValue(rightMax), formatValue(rightMax / 2), '0']
    : []

  return (
    <section className="panel chart-panel" aria-labelledby={`line-${title}`}>
      <div className="panel__head">
        <div>
          <h2 className="panel__title" id={`line-${title}`}>
            {title}
          </h2>
          <p className="panel__subtitle">{description}</p>
        </div>
        <span className="count-chip">{count} lecturas</span>
      </div>

      {!ready ? (
        <EmptyState
          icon={<FaChartLine aria-hidden="true" />}
          title="Recopilando histórico"
          text="La gráfica aparecerá cuando el panel haya registrado al menos dos lecturas."
        />
      ) : (
        <>
          <div className="line-chart" onMouseLeave={() => setHovered(null)}>
            <ArrowAxis labels={leftLabels} side="left" />

            <div className="line-chart__plot">
              <svg
                className="line-chart__svg"
                viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
                preserveAspectRatio="none"
                role="img"
                aria-label={`${title}. ${count} lecturas en la ventana.`}
              >
                {[6, 19, 32].map((y) => (
                  <line
                    key={y}
                    className="line-chart__grid"
                    x1="0"
                    y1={y}
                    x2={WIDTH}
                    y2={y}
                  />
                ))}

                {points.map((point, index) => {
                  const hasBlock = isBlockStart(points, index)
                  const hasSlow = isSlowStart(points, index)
                  if (!hasBlock && !hasSlow) return null
                  const x = (index / span) * WIDTH
                  return (
                    <line
                      key={`event-${point.t}`}
                      className={`line-chart__event${hasBlock ? ' is-block' : ' is-slow'}`}
                      x1={x}
                      y1="0"
                      x2={x}
                      y2={HEIGHT}
                    />
                  )
                })}

                {series.map((item) => {
                  const max = item.axis === 'right' ? rightMax : leftMax
                  const values = points.map((point) => toNumber(point[item.key]))
                  return (
                    <path
                      key={item.key}
                      className="line-chart__line"
                      d={buildPath(values, max)}
                      stroke={item.color}
                    />
                  )
                })}

                {series.map((item) => {
                  const max = item.axis === 'right' ? rightMax : leftMax
                  return points.map((point, index) => {
                    const position = pointAt(
                      toNumber(point[item.key]),
                      index,
                      count,
                      max,
                    )
                    return (
                      <ellipse
                        key={`${item.key}-${point.t}`}
                        className="line-chart__dot"
                        cx={position.x}
                        cy={position.y}
                        rx="0.3"
                        ry="0.55"
                        fill={item.color}
                      />
                    )
                  })
                })}

                {hovered !== null ? (
                  <line
                    className="line-chart__cursor"
                    x1={(hovered / span) * WIDTH}
                    y1="0"
                    x2={(hovered / span) * WIDTH}
                    y2={HEIGHT}
                  />
                ) : null}

                {points.map((point, index) => (
                  <rect
                    key={`hit-${point.t}`}
                    className="line-chart__hit"
                    x={(index / span) * WIDTH - WIDTH / span / 2}
                    y="0"
                    width={Math.max(WIDTH / span, 1)}
                    height={HEIGHT}
                    onMouseEnter={() => setHovered(index)}
                    onClick={() => setHovered(index)}
                    onFocus={() => setHovered(index)}
                  />
                ))}
              </svg>

              {active ? (
                <div
                  className={`line-chart__tooltip${tooltipOnLeft ? ' is-left' : ''}`}
                  style={{ left: `${activeX}%` }}
                  role="status"
                >
                  <span className="line-chart__tooltip-time">
                    {formatClock(active.t)}
                    {Number(active.blocked) > 0 ? ' · bloqueo' : ''}
                    {Number(active.slow) > 0 ? ' · lentitud' : ''}
                  </span>
                  {series.map((item) => (
                    <span key={item.key} className="line-chart__tooltip-row">
                      <i style={{ background: item.color }} aria-hidden="true" />
                      {item.label} <b>{formatValue(toNumber(active[item.key]))}</b>
                    </span>
                  ))}
                </div>
              ) : null}

              <div className="line-chart__x" aria-hidden="true">
                {xLabels.map((label, index) => (
                  <span key={`${label}-${index}`}>{label}</span>
                ))}
              </div>
            </div>

            {rightSeries.length ? <ArrowAxis labels={rightLabels} side="right" /> : null}
          </div>

          <div className="line-chart__legend">
            {series.map((item) => (
              <span key={item.key} className="legend-item">
                <i className="legend-swatch" style={{ background: item.color }} aria-hidden="true" />
                {item.label}
              </span>
            ))}
            <span className="line-chart__event-key">
              <i className="event-swatch event-swatch--block" aria-hidden="true" /> bloqueo
            </span>
            <span className="line-chart__event-key">
              <i className="event-swatch event-swatch--slow" aria-hidden="true" /> lentitud
            </span>
          </div>
        </>
      )}
    </section>
  )
}
