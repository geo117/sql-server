import { useState } from 'react'

import { formatNumber } from '../../utils/format'
import ActiveProcessesTable from './ActiveProcessesTable'
import AgentJobsPanel from './AgentJobsPanel'

/**
 * Espacio de trabajo del panel: procesos activos y jobs del Agente comparten
 * una barra de pestañas. Así el operador ve una sola tabla a la vez y la
 * página no se alarga con dos tablas completas.
 */
export default function DashboardWorkbench({
  activeProcesses = [],
  slowQueryMs = 5000,
  onViewProcess,
  onKillProcess,
  killingSpid = null,
  jobRows = [],
  jobsAvailable = true,
  jobsDetail = null,
  onViewJobScript,
  onStopJob,
  stoppingJob = null,
}) {
  const [tab, setTab] = useState('processes')

  const tabs = [
    { id: 'processes', label: 'Procesos activos', count: activeProcesses.length },
    { id: 'jobs', label: 'Jobs del Agente', count: jobRows.length },
  ]

  return (
    <section className="workbench" aria-label="Operación del motor">
      <div className="workbench__tabs" role="tablist" aria-label="Secciones del panel">
        {tabs.map((item) => {
          const active = tab === item.id
          return (
            <button
              key={item.id}
              type="button"
              role="tab"
              id={`workbench-tab-${item.id}`}
              aria-selected={active}
              aria-controls="workbench-panel"
              className={`workbench__tab${active ? ' is-active' : ''}`}
              onClick={() => setTab(item.id)}
            >
              {item.label}
              <span className="count-chip">{formatNumber(item.count)}</span>
            </button>
          )
        })}
      </div>

      <div
        className="workbench__panel"
        role="tabpanel"
        id="workbench-panel"
        aria-labelledby={`workbench-tab-${tab}`}
      >
        {tab === 'processes' ? (
          <ActiveProcessesTable
            rows={activeProcesses}
            slowQueryMs={slowQueryMs}
            onView={onViewProcess}
            onKill={onKillProcess}
            killingSpid={killingSpid}
          />
        ) : (
          <AgentJobsPanel
            rows={jobRows}
            available={jobsAvailable}
            detail={jobsDetail}
            onViewScript={onViewJobScript}
            onStop={onStopJob}
            stoppingJob={stoppingJob}
          />
        )}
      </div>
    </section>
  )
}
