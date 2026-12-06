import { useEffect } from 'react'
import { useLocation } from 'react-router-dom'
import { FaArrowRotateRight, FaBars } from 'react-icons/fa6'

import { useMonitor } from '../../context/useMonitor'
import { useNow } from '../../hooks/useNow'
import { formatClock, timeAgo } from '../../utils/format'
import ConnectionBadge from './ConnectionBadge'
import RefreshControl from './RefreshControl'

const ROUTE_META = {
  '/': { title: 'Procesos y jobs' },
  '/analisis': { title: 'Análisis' },
  '/bloqueos': { title: 'Bloqueos' },
  '/ajustes': { title: 'Ajustes' },
}

export default function Navbar({ sidebarOpen = false, onToggleSidebar }) {
  const { pathname } = useLocation()
  const now = useNow(1000)
  const { connection, lastUpdated, isRefreshing, refresh, settings, updateSettings, error } =
    useMonitor()

  const meta = ROUTE_META[pathname] ?? ROUTE_META['/']

  useEffect(() => {
    document.title = `${meta.title} · SQL Monitor`
  }, [meta.title])

  return (
    <header className="app-topbar">
      <button
        type="button"
        className="icon-btn topbar__menu"
        onClick={onToggleSidebar}
        aria-label={sidebarOpen ? 'Contraer menú de navegación' : 'Expandir menú de navegación'}
        aria-expanded={sidebarOpen}
        aria-controls="app-sidebar"
        title={sidebarOpen ? 'Contraer menú' : 'Expandir menú'}
      >
        <FaBars />
      </button>

      <div className="topbar__heading">
        <h1 className="topbar__title">{meta.title}</h1>
      </div>

      <div className="topbar__tools">
        <RefreshControl
          value={settings.refreshInterval}
          onChange={(value) => updateSettings({ refreshInterval: value })}
        />

        <ConnectionBadge state={connection} detail={error ?? undefined} />

        <div className="topbar__clock">
          <span className="topbar__clock-value">{formatClock(now)}</span>
          <span className="topbar__clock-label">
            {lastUpdated ? `lectura ${timeAgo(lastUpdated, now)}` : 'esperando lectura'}
          </span>
        </div>

        <button
          type="button"
          className="icon-btn"
          onClick={refresh}
          disabled={isRefreshing}
          aria-label="Actualizar ahora"
          title="Actualizar ahora"
        >
          <FaArrowRotateRight className={isRefreshing ? 'spin' : undefined} />
        </button>
      </div>
    </header>
  )
}
