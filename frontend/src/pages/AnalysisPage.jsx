import { useMemo, useState } from 'react'
import { FaClock, FaLinkSlash, FaTriangleExclamation } from 'react-icons/fa6'

import EventLogModal from '../components/analysis/EventLogModal'
import MetricLineChart from '../components/analysis/MetricLineChart'
import ProcessBarChart from '../components/analysis/ProcessBarChart'
import ProcessDetailModal from '../components/dashboard/ProcessDetailModal'
import { useMonitor } from '../context/useMonitor'
import { useKillProcess } from '../hooks/useKillProcess'
import { useProcessDetail } from '../hooks/useProcessDetail'
import { formatCompact, formatMs } from '../utils/format'
import { isBlockStart, isSlowStart } from '../utils/history'
import { describeActiveProcess } from '../utils/process'

const WINDOW_POINTS = 60

function SummaryItem({ icon, label, value, tone, onClick, ariaLabel }) {
  const className = `analysis-summary__item${tone ? ` is-${tone}` : ''}${
    onClick ? ' analysis-summary__item--button' : ''
  }`

  const content = (
    <>
      <span className="analysis-summary__icon" aria-hidden="true">
        {icon}
      </span>
      <span className="analysis-summary__label">{label}</span>
      <b className="analysis-summary__value">{value}</b>
    </>
  )

  if (onClick) {
    return (
      <button
        type="button"
        className={className}
        onClick={onClick}
        aria-label={ariaLabel}
        aria-haspopup="dialog"
        title={ariaLabel}
      >
        {content}
      </button>
    )
  }

  return <div className={className}>{content}</div>
}

/**
 * Vista de análisis: dos rankings de procesos y dos series temporales.
 * Las barras abren la ficha del proceso; las líneas marcan bloqueos y
 * lentitudes con una vertical sobre el momento exacto. Los contadores de la
 * barra superior abren el registro de lecturas que los componen.
 */
export default function AnalysisPage() {
  const { activeProcesses, history, settings, lastUpdated } = useMonitor()
  const { process, open, close } = useProcessDetail()
  const { terminate, killingSpid } = useKillProcess()
  const [eventKind, setEventKind] = useState(null)

  const samples = useMemo(() => history.slice(-WINDOW_POINTS), [history])
  const first = samples[0]
  const last = samples[samples.length - 1]
  const minutes = first && last ? Math.max(0, (last.t - first.t) / 60000) : 0

  const blockedEvents = useMemo(
    () => samples.filter((_, index) => isBlockStart(samples, index)),
    [samples],
  )
  const slowEvents = useMemo(
    () => samples.filter((_, index) => isSlowStart(samples, index)),
    [samples],
  )

  const eventPoints = eventKind === 'blocked' ? blockedEvents : slowEvents

  const handleSelect = (row) => open(describeActiveProcess(row))

  return (
    <div className="analysis-page">
      <div className="analysis-summary" role="group" aria-label="Resumen de la ventana">
        <SummaryItem
          icon={<FaClock aria-hidden="true" />}
          label="Ventana" 
          value={
            samples.length < 2
              ? 'recopilando'
              : `${minutes < 1 ? '< 1 min' : `${Math.round(minutes)} min`} · ${samples.length} lect.`
          }
        />
        <SummaryItem
          icon={<FaLinkSlash aria-hidden="true" />}
          label="Lecturas con bloqueo"
          value={blockedEvents.length}
          tone={blockedEvents.length > 0 ? 'danger' : undefined}
          onClick={() => setEventKind('blocked')}
          ariaLabel="Ver las lecturas con bloqueo"
        />
        <SummaryItem
          icon={<FaTriangleExclamation aria-hidden="true" />}
          label="Lecturas con lentitud"
          value={slowEvents.length}
          tone={slowEvents.length > 0 ? 'warning' : undefined}
          onClick={() => setEventKind('slow')}
          ariaLabel="Ver las lecturas con lentitud"
        />
        <SummaryItem
          icon={<FaTriangleExclamation aria-hidden="true" />}
          label="Umbral de lentitud"
          value={formatMs(settings.slowQueryMs)}
        />
        <SummaryItem
          icon={<FaClock aria-hidden="true" />}
          label="Última lectura"
          value={
            lastUpdated
              ? new Date(lastUpdated).toLocaleTimeString('es-ES', {
                  hour: '2-digit',
                  minute: '2-digit',
                  second: '2-digit',
                })
              : '—'
          }
        />
      </div>

      <div className="chart-grid chart-grid--bars">
        <ProcessBarChart
          title="CPU por proceso"
          description="Tiempo de CPU acumulado por cada sesión en la última lectura."
          rows={activeProcesses}
          metricKey="cpu_time"
          metricLabel="CPU"
          formatValue={formatMs}
          onSelect={handleSelect}
        />
        <ProcessBarChart
          title="Lecturas lógicas por proceso"
          description="Páginas leídas desde la memoria por cada sesión. Ordenadas de mayor a menor."
          rows={activeProcesses}
          metricKey="logical_reads"
          metricLabel="lecturas lógicas"
          formatValue={formatCompact}
          onSelect={handleSelect}
        />
      </div>

      <div className="chart-grid chart-grid--lines">
        <MetricLineChart
          title="E/S ejecutada"
          description="Lecturas físicas y escrituras acumuladas por las solicitudes activas."
          history={history}
          series={[
            { key: 'reads', label: 'Lecturas físicas', color: '#38bdf8' },
            { key: 'writes', label: 'Escrituras', color: '#fbbf24', axis: 'right' },
          ]}
        />
        <MetricLineChart
          title="Consumo de lectura y escritura"
          description="Lecturas lógicas frente a escrituras. Cada vertical marca un bloqueo o una lentitud."
          history={history}
          series={[
            { key: 'logicalReads', label: 'Lecturas lógicas', color: '#818cf8' },
            { key: 'writes', label: 'Escrituras', color: '#fb923c', axis: 'right' },
          ]}
        />
      </div>

      <EventLogModal
        show={eventKind !== null}
        kind={eventKind === 'slow' ? 'slow' : 'blocking'}
        events={eventPoints}
        windowMinutes={minutes}
        onHide={() => setEventKind(null)}
      />

      <ProcessDetailModal
        show={process !== null}
        process={process}
        killing={killingSpid !== null}
        onHide={close}
        onKill={async (value) => {
          const done = await terminate(value)
          if (done) close()
        }}
      />
    </div>
  )
}
