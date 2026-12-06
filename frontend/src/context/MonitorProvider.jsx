import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import { fetchSnapshot, getHistory, killProcess as apiKillProcess, stopJob as apiStopJob } from '../services/api'
import { getSettings, resetSettings, saveSettings } from '../services/settings'
import { buildFocus, isSlowQuery } from '../utils/process'
import { toNumber } from '../utils/format'
import { MonitorContext } from './monitorContext'

const HISTORY_LIMIT = 240

export function MonitorProvider({ children }) {
  const [activeProcesses, setActiveProcesses] = useState([])
  const [blockedProcesses, setBlockedProcesses] = useState([])
  const [serverStats, setServerStats] = useState(null)
  const [jobs, setJobs] = useState(null)
  const [connection, setConnection] = useState('connecting')
  const [error, setError] = useState(null)
  const [lastUpdated, setLastUpdated] = useState(null)
  const [isRefreshing, setIsRefreshing] = useState(false)
  const [history, setHistory] = useState([])
  const [killingSpid, setKillingSpid] = useState(null)
  const [stoppingJob, setStoppingJob] = useState(null)
  const [settings, setSettings] = useState(() => getSettings())

  const inFlight = useRef(false)
  const abortRef = useRef(null)
  const mountedRef = useRef(true)
  const settingsRef = useRef(settings)

  useEffect(() => {
    settingsRef.current = settings
  }, [settings])

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      abortRef.current?.abort()
    }
  }, [])

  // El backend muestrea el motor en segundo plano. Al cargar la SPA se
  // recuperan esas muestras para que la traza y la vista de análisis no
  // empiecen vacías en una pestaña nueva.
  useEffect(() => {
    let cancelled = false
    const controller = new AbortController()

    getHistory(controller.signal)
      .then((payload) => {
        if (cancelled) return
        const samples = Array.isArray(payload?.samples)
          ? payload.samples.filter((point) => Number.isFinite(Number(point?.t)))
          : []
        if (!samples.length) return

        setHistory((previous) => {
          const byTime = new Map()
          for (const point of previous) byTime.set(point.t, point)
          for (const point of samples) byTime.set(point.t, point)
          return [...byTime.values()].sort((a, b) => a.t - b.t).slice(-HISTORY_LIMIT)
        })
      })
      .catch(() => {
        /* sin histórico disponible: el polling normal seguirá alimentando la traza */
      })

    return () => {
      cancelled = true
      controller.abort()
    }
  }, [])

  const refresh = useCallback(async () => {
    if (inFlight.current) return
    inFlight.current = true
    setIsRefreshing(true)

    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller

    try {
      const snapshot = await fetchSnapshot(controller.signal)
      if (!mountedRef.current || controller.signal.aborted) return

      const succeeded = 4 - snapshot.errors.length
      setConnection(succeeded === 4 ? 'online' : succeeded === 0 ? 'offline' : 'degraded')
      setError(snapshot.errors.length ? snapshot.errors[0].message : null)

      // Se conserva el último dato válido de cada endpoint que haya fallado.
      if (snapshot.activeProcesses) setActiveProcesses(snapshot.activeProcesses)
      if (snapshot.blockedProcesses) setBlockedProcesses(snapshot.blockedProcesses)
      if (snapshot.serverStats) setServerStats(snapshot.serverStats)
      if (snapshot.jobs) setJobs(snapshot.jobs)

      if (succeeded > 0) {
        const timestamp = Date.now()
        setLastUpdated(timestamp)
        const stats = snapshot.serverStats?.stats ?? {}
        const cpu =
          snapshot.serverStats?.sql_cpu_percent ?? Math.round(Number(stats.avg_cpu_ms ?? 0))
        const active = snapshot.activeProcesses ?? []
        const blockedRows = snapshot.blockedProcesses ?? []
        const slowQueryMs = settingsRef.current.slowQueryMs
        const slowCount = active.filter((row) =>
          isSlowQuery(row.elapsed_time_ms, slowQueryMs),
        ).length
        const maxElapsed = active.reduce(
          (max, row) => Math.max(max, toNumber(row.elapsed_time_ms)),
          0,
        )
        const reads =
          stats.total_physical_reads ?? active.reduce((sum, row) => sum + toNumber(row.reads), 0)
        const logicalReads =
          stats.total_logical_reads ??
          active.reduce((sum, row) => sum + toNumber(row.logical_reads), 0)
        const writes =
          stats.total_writes ?? active.reduce((sum, row) => sum + toNumber(row.writes), 0)
        const focusContext = {
          activeProcesses: active,
          blockedProcesses: blockedRows,
          slowQueryMs,
        }
        const blockFocus = buildFocus({ ...focusContext, mode: 'blocking' })
        const slowFocus = buildFocus({ ...focusContext, mode: 'slow' })

        setHistory((previous) =>
          [
            ...previous,
            {
              t: timestamp,
              sessions: Number(stats.active_sessions ?? active.length),
              blocked: Number(stats.blocked_sessions ?? blockedRows.length),
              cpu: Number(cpu ?? 0),
              jobs: Number(snapshot.jobs?.summary?.running_jobs ?? snapshot.jobs?.running?.length ?? 0),
              requests: Number(stats.active_requests ?? active.length),
              elapsed: Number(stats.avg_elapsed_ms ?? 0),
              reads: Number(reads ?? 0),
              logicalReads: Number(logicalReads ?? 0),
              writes: Number(writes ?? 0),
              slow: slowCount,
              maxElapsed,
              focus: buildFocus(focusContext),
              blockFocus,
              slowFocus,
            },
          ].slice(-HISTORY_LIMIT),
        )
      }
    } catch (unexpected) {
      if (mountedRef.current) {
        setConnection('offline')
        setError(unexpected?.message ?? 'Error inesperado al consultar el backend.')
      }
    } finally {
      inFlight.current = false
      if (mountedRef.current) setIsRefreshing(false)
    }
  }, [])

  // Polling según el intervalo elegido (0 = pausa). La primera lectura se
  // agenda en un temporizador para no encadenar renders dentro del efecto.
  useEffect(() => {
    let cancelled = false
    const run = () => {
      if (!cancelled) refresh()
    }

    const firstId = window.setTimeout(run, 0)
    const loopId = settings.refreshInterval ? window.setInterval(run, settings.refreshInterval) : null

    return () => {
      cancelled = true
      window.clearTimeout(firstId)
      if (loopId) window.clearInterval(loopId)
    }
  }, [refresh, settings.refreshInterval])

  const updateSettings = useCallback((partial) => {
    const next = saveSettings(partial)
    setSettings(next)
    return next
  }, [])

  const resetAllSettings = useCallback(() => {
    setSettings(resetSettings())
  }, [])

  const killSession = useCallback(
    async (spid) => {
      setKillingSpid(spid)
      try {
        const result = await apiKillProcess(spid)
        await refresh()
        return { ok: true, message: result?.message ?? `Sesión ${spid} terminada.` }
      } catch (failure) {
        return { ok: false, message: failure?.message ?? 'No se pudo terminar la sesión.' }
      } finally {
        if (mountedRef.current) setKillingSpid(null)
      }
    },
    [refresh],
  )

  const stopAgentJob = useCallback(
    async (jobName) => {
      setStoppingJob(jobName)
      try {
        const result = await apiStopJob(jobName)
        await refresh()
        return { ok: true, message: result?.message ?? `Job '${jobName}' detenido.` }
      } catch (failure) {
        return { ok: false, message: failure?.message ?? 'No se pudo detener el job.' }
      } finally {
        if (mountedRef.current) setStoppingJob(null)
      }
    },
    [refresh],
  )

  const value = useMemo(
    () => ({
      activeProcesses,
      blockedProcesses,
      serverStats,
      jobs,
      connection,
      error,
      lastUpdated,
      isRefreshing,
      history,
      killingSpid,
      stoppingJob,
      settings,
      refresh,
      updateSettings,
      resetAllSettings,
      killSession,
      stopAgentJob,
      activeCount: activeProcesses.length,
      blockedCount: blockedProcesses.length,
    }),
    [
      activeProcesses,
      blockedProcesses,
      serverStats,
      jobs,
      connection,
      error,
      lastUpdated,
      isRefreshing,
      history,
      killingSpid,
      stoppingJob,
      settings,
      refresh,
      updateSettings,
      resetAllSettings,
      killSession,
      stopAgentJob,
    ],
  )

  return <MonitorContext.Provider value={value}>{children}</MonitorContext.Provider>
}
