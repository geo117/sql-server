import { useMemo, useState } from 'react'

import { formatClock, formatDateTimeFull, formatMs, formatNumber } from '../../utils/format'
import { isBlockStart, isSlowStart } from '../../utils/history'

const WIDTH = 100
const HEIGHT = 40
const WINDOW_POINTS = 60

const LIVE_LABEL = {
  online: 'En vivo',
  degraded: 'Lectura parcial',
  offline: 'Sin señal',
  connecting: 'Conectando',
}

const KIND_LABEL = {
  blocking: 'Bloqueo detectado',
  slow: 'Consulta lenta',
  cpu: 'Mayor consumo de CPU',
  active: 'Proceso activo',
}

const KIND_TONE = {
  blocking: 'danger',
  slow: 'warning',
  cpu: 'info',
  active: 'neutral',
}

const FOCUS_TITLE = {
  blocking: 'Proceso bloqueador',
  slow: 'Proceso lento',
  cpu: 'Mayor consumo de CPU',
  active: 'Proceso activo',
}

const FOCUS_TONE = {
  blocking: 'danger',
  slow: 'warning',
  cpu: 'info',
  active: 'neutral',
}

function buildLine(values, max) {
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

function pointAt(values, index, max) {
  if (!values.length) return null
  const span = Math.max(values.length - 1, 1)
  const value = Number(values[index] ?? 0)
  return {
    x: (index / span) * WIDTH,
    y: HEIGHT - (value / max) * (HEIGHT - 7) - 3,
  }
}

/**
 * Detalle de un proceso foco. Se usa tanto para bloqueo como para lentitud,
 * de modo que una lectura con ambos eventos muestra los dos bloques.
 */
function FocusSection({ kind, focus, onOpenProcess }) {
  const title = FOCUS_TITLE[kind] ?? 'Proceso'
  const tone = FOCUS_TONE[kind] ?? 'neutral'

  if (!focus) {
    return (
      <section className="point-inspector__event">
        <h3 className="point-inspector__event-title" data-tone={tone}>
          <span className="point-inspector__event-dot" aria-hidden="true" />
          {title}
        </h3>
        <p className="point-inspector__empty">
          No hay detalle del proceso para esta lectura histórica.
        </p>
      </section>
    )
  }

  return (
    <section className="point-inspector__event">
      <h3 className="point-inspector__event-title" data-tone={tone}>
        <span className="point-inspector__event-dot" aria-hidden="true" />
        {title}
      </h3>

      <dl className="point-inspector__meta">
        <div>
          <dt>Usuario</dt>
          <dd>{focus.user || '—'}</dd>
        </div>
        <div>
          <dt>SPID</dt>
          <dd className="mono">{focus.spid ?? '—'}</dd>
        </div>
        <div>
          <dt>Base de datos</dt>
          <dd>{focus.database || '—'}</dd>
        </div>
        <div>
          <dt>Host</dt>
          <dd title={focus.host}>{focus.host || '—'}</dd>
        </div>
        <div>
          <dt>Programa</dt>
          <dd title={focus.program}>{focus.program || '—'}</dd>
        </div>
        {kind === 'blocking' ? (
          <>
            <div>
              <dt>Bloqueado</dt>
              <dd className="mono">SPID {focus.waiterSpid ?? '—'}</dd>
            </div>
            <div>
              <dt>Espera</dt>
              <dd>
                {focus.waitType ?? '—'} · {formatMs(focus.waitMs)}
              </dd>
            </div>
          </>
        ) : (
          <>
            <div>
              <dt>Transcurrido</dt>
              <dd>{formatMs(focus.elapsedMs)}</dd>
            </div>
            <div>
              <dt>CPU</dt>
              <dd>{formatMs(focus.cpuMs)}</dd>
            </div>
          </>
        )}
      </dl>

      <details className="point-inspector__script-block">
        <summary>Ver script del {kind === 'blocking' ? 'bloqueo' : 'proceso lento'}</summary>
        <pre className="point-inspector__script">
          {focus.script?.trim() || 'Sin texto T-SQL registrado para este punto.'}
        </pre>
      </details>

      {onOpenProcess ? (
        <button
          type="button"
          className="btn btn-outline-secondary btn-sm"
          onClick={() => onOpenProcess(focus)}
        >
          Abrir ficha del proceso
        </button>
      ) : null}
    </section>
  )
}

/**
 * Traza de la ventana de observación.
 *
 * Cada lectura deja una línea vertical y un punto. Al seleccionar un punto se
 * abre un inspector con fecha/hora, usuario, base de datos y el script del
 * proceso que explica esa lectura (bloqueador, consulta lenta o mayor CPU).
 */
export default function PulsePanel({
  history = [],
  stats = {},
  connection = 'connecting',
  onOpenProcess,
}) {
  const points = useMemo(() => history.slice(-WINDOW_POINTS), [history])
  const [selectedT, setSelectedT] = useState(null)

  const sessions = points.map((point) => Number(point.sessions) || 0)
  const blocked = points.map((point) => Number(point.blocked) || 0)
  const max = Math.max(4, ...sessions, ...blocked)
  const ready = points.length >= 2
  const span = Math.max(points.length - 1, 1)

  const sessionLine = buildLine(sessions, max)
  const blockedLine = buildLine(blocked, max)
  const sessionArea = sessionLine ? `${sessionLine} L${WIDTH},${HEIGHT} L0,${HEIGHT} Z` : ''

  let activeIndex = points.length - 1
  if (selectedT !== null) {
    const found = points.findIndex((point) => point.t === selectedT)
    if (found >= 0) activeIndex = found
  }
  const activePoint = points[activeIndex] ?? null
  const focus = activePoint?.focus ?? null
  const kind = focus?.kind ?? null
  const blockFocus = activePoint?.blockFocus ?? (kind === 'blocking' ? focus : null)
  const slowFocus = activePoint?.slowFocus ?? (kind === 'slow' ? focus : null)
  const hasBlock = Number(activePoint?.blocked) > 0
  const hasSlow = Number(activePoint?.slow) > 0

  const sessionsNow = Number(stats.active_sessions ?? sessions.at(-1) ?? 0)
  const blockedNow = Number(stats.blocked_sessions ?? blocked.at(-1) ?? 0)
  const firstClock = points.length ? formatClock(points[0].t) : '—'
  const lastClock = points.length ? formatClock(points.at(-1).t) : '—'

  const handleSelect = (index) => {
    const point = points[index]
    if (point) setSelectedT(point.t)
  }

  return (
    <section className="pulse-panel" aria-labelledby="pulse-title">
      <header className="pulse-panel__head">
        <div>
          <h2 className="pulse-panel__title" id="pulse-title">
            Actividad del motor
          </h2>
          <p className="pulse-panel__caption">
            Cada línea vertical es una lectura. Rojo: bloqueo. Ámbar: lentitud.
          </p>
        </div>
        <span className="pulse-panel__live" data-state={connection}>
          <span className="pulse-panel__dot" aria-hidden="true" />
          {LIVE_LABEL[connection] ?? LIVE_LABEL.connecting}
        </span>
      </header>

      <div className="pulse-body">
        <div className="pulse-body__chart">
          <div className="pulse-chart">
        <svg
          className="pulse-chart__svg"
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          preserveAspectRatio="none"
          role="img"
          aria-label={`Tendencia de sesiones y bloqueos: ${formatNumber(sessionsNow)} sesiones y ${formatNumber(
            blockedNow,
          )} bloqueos en la última lectura`}
        >
          <defs>
            <linearGradient id="pulseArea" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#38bdf8" stopOpacity="0.55" />
              <stop offset="100%" stopColor="#38bdf8" stopOpacity="0" />
            </linearGradient>
          </defs>

          {[6, 19, 32].map((y) => (
            <line key={y} className="pulse-chart__grid" x1="0" y1={y} x2={WIDTH} y2={y} />
          ))}

          {/* Una línea vertical por cada lectura del análisis. */}
          {points.map((point, index) => {
            const x = (index / span) * WIDTH
            const hasBlock = isBlockStart(points, index)
            const hasSlow = isSlowStart(points, index)
            return (
              <line
                key={`tick-${point.t}`}
                className={`pulse-chart__tick${hasBlock ? ' is-block' : hasSlow ? ' is-slow' : ''}`}
                x1={x}
                y1={hasBlock || hasSlow ? 0 : 4}
                x2={x}
                y2={HEIGHT}
              />
            )
          })}

          {ready ? (
            <>
              <path className="pulse-chart__area" d={sessionArea} fill="url(#pulseArea)" />
              <path className="pulse-chart__line" d={sessionLine} />
              <path className="pulse-chart__line pulse-chart__line--blocked" d={blockedLine} />

              {sessions.map((_, index) => {
                const point = pointAt(sessions, index, max)
                if (!point) return null
                const isActive = index === activeIndex
                return (
                  <ellipse
                    key={`session-${points[index].t}`}
                    className={`pulse-chart__dot${isActive ? ' is-active' : ''}`}
                    cx={point.x}
                    cy={point.y}
                    rx={isActive ? 0.55 : 0.3}
                    ry={isActive ? 0.95 : 0.5}
                  />
                )
              })}

              {blocked.map((value, index) => {
                if (!value) return null
                const point = pointAt(blocked, index, max)
                if (!point) return null
                return (
                  <ellipse
                    key={`blocked-${points[index].t}`}
                    className="pulse-chart__dot pulse-chart__dot--blocked"
                    cx={point.x}
                    cy={point.y}
                    rx="0.45"
                    ry="0.75"
                  />
                )
              })}

              {activePoint ? (
                <line
                  className="pulse-chart__selected"
                  x1={(activeIndex / span) * WIDTH}
                  y1="0"
                  x2={(activeIndex / span) * WIDTH}
                  y2={HEIGHT}
                />
              ) : null}

              {/* Zonas de clic: una por lectura. El control de teclado es el
                  deslizador inferior, para no crear decenas de tab stops. */}
              {points.map((point, index) => (
                <rect
                  key={`hit-${point.t}`}
                  className="pulse-chart__hit"
                  x={(index / span) * WIDTH - WIDTH / span / 2}
                  y="0"
                  width={Math.max(WIDTH / span, 1)}
                  height={HEIGHT}
                  onClick={() => handleSelect(index)}
                />
              ))}
            </>
          ) : (
            <text
              x={WIDTH / 2}
              y={HEIGHT / 2}
              textAnchor="middle"
              fill="var(--text-dim)"
              fontSize="2.4"
              fontFamily="IBM Plex Mono, monospace"
            >
              Recopilando las primeras lecturas…
            </text>
          )}
        </svg>

        <div className="pulse-chart__scale" aria-hidden="true">
          <span>{formatNumber(max)}</span>
          <span>{formatNumber(Math.round(max / 2))}</span>
          <span>0</span>
        </div>
      </div>

      <div className="pulse-chart__axis" aria-hidden="true">
        <span>{firstClock}</span>
        <span>{lastClock}</span>
      </div>

      {points.length >= 2 ? (
        <div className="pulse-scrubber">
          <label htmlFor="pulse-point">Punto de la traza</label>
          <input
            id="pulse-point"
            type="range"
            min="0"
            max={points.length - 1}
            value={activeIndex}
            onChange={(event) => handleSelect(Number(event.target.value))}
          />
          <span className="pulse-scrubber__value">
            {activeIndex + 1}/{points.length}
          </span>
        </div>
      ) : null}
        </div>

        <aside className="pulse-body__inspect" aria-label="Detalle del punto seleccionado">
          {activePoint ? (
            <div className="point-inspector" aria-live="polite">
              <div className="point-inspector__head">
                <div className="point-inspector__events">
                  {hasBlock ? (
                    <span className="point-inspector__kind" data-tone="danger">
                      Bloqueo
                    </span>
                  ) : null}
                  {hasSlow ? (
                    <span className="point-inspector__kind" data-tone="warning">
                      Lentitud
                    </span>
                  ) : null}
                  {!hasBlock && !hasSlow ? (
                    <span
                      className="point-inspector__kind"
                      data-tone={KIND_TONE[kind] ?? 'neutral'}
                    >
                      {KIND_LABEL[kind] ?? 'Lectura del motor'}
                    </span>
                  ) : null}
                </div>
                <time dateTime={new Date(activePoint.t).toISOString()}>
                  {formatDateTimeFull(activePoint.t)}
                </time>
              </div>

              <div className="point-inspector__stats">
                <span>
                  Sesiones <b>{formatNumber(activePoint.sessions)}</b>
                </span>
                <span>
                  Bloqueos <b>{formatNumber(activePoint.blocked)}</b>
                </span>
                <span>
                  Lentas <b>{formatNumber(activePoint.slow ?? 0)}</b>
                </span>
                <span>
                  CPU <b>{formatNumber(activePoint.cpu)}%</b>
                </span>
              </div>

              {hasBlock ? (
                <FocusSection
                  kind="blocking"
                  focus={blockFocus}
                  onOpenProcess={onOpenProcess}
                />
              ) : null}

              {hasSlow ? (
                <FocusSection
                  kind="slow"
                  focus={slowFocus}
                  onOpenProcess={onOpenProcess}
                />
              ) : null}

              {!hasBlock && !hasSlow ? (
                focus ? (
                  <FocusSection
                    kind={kind ?? 'active'}
                    focus={focus}
                    onOpenProcess={onOpenProcess}
                  />
                ) : (
                  <p className="point-inspector__empty">
                    No hay un proceso asociado a esta lectura. Puede ser un instante sin
                    actividad de usuario.
                  </p>
                )
              ) : null}
            </div>
          ) : null}
        </aside>
      </div>

      <footer className="pulse-legend">
        <span className="legend-item">
          <i className="legend-swatch" aria-hidden="true" />
          Sesiones <b>{formatNumber(sessionsNow)}</b>
        </span>
        <span className="legend-item">
          <i className="legend-swatch legend-swatch--blocked" aria-hidden="true" />
          Bloqueos <b>{formatNumber(blockedNow)}</b>
        </span>
        <span className="pulse-legend__window">
          {points.length ? `${points.length} lecturas` : 'sin histórico todavía'}
        </span>
      </footer>
    </section>
  )
}
