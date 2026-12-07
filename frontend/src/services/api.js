/**
 * Cliente del API de SQL Server Monitor.
 *
 * - Base URL y API key se leen de las preferencias del operador.
 * - Toda petición tiene timeout mediante AbortController.
 * - Las acciones destructivas envían un cuerpo JSON con `confirm: true`:
 *   además de documentar la intención, obliga a un preflight CORS y evita CSRF
 *   cuando el backend corre sin API key en una red local.
 * - Los errores se normalizan a ApiError con `status` y mensaje del backend.
 */

import { getSettings, sanitizeBaseUrl } from './settings'

// El backend puede esperar hasta DB_TIMEOUT (15 s) por el login a SQL Server,
// por lo que el cliente debe dar margen suficiente antes de abortar.
const DEFAULT_TIMEOUT_MS = 20000

export class ApiError extends Error {
  constructor(message, { status = 0, cause = null } = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.cause = cause
  }
}

function environmentBase() {
  return sanitizeBaseUrl(import.meta.env.VITE_API_BASE_URL ?? '')
}

function resolveBase(overrideBase) {
  if (typeof overrideBase === 'string') {
    return sanitizeBaseUrl(overrideBase) || environmentBase()
  }
  const settings = getSettings()
  return settings.apiBaseUrl || environmentBase()
}

function resolveKey(overrideKey) {
  if (typeof overrideKey === 'string') return overrideKey.trim()
  return getSettings().apiKey
}

async function request(path, options = {}) {
  const { method = 'GET', signal, timeoutMs = DEFAULT_TIMEOUT_MS, baseUrl, apiKey, body } = options
  const controller = new AbortController()
  const timer = window.setTimeout(() => controller.abort(), timeoutMs)

  const forwardAbort = () => controller.abort()
  if (signal) {
    if (signal.aborted) controller.abort()
    else signal.addEventListener('abort', forwardAbort, { once: true })
  }

  const headers = { Accept: 'application/json' }
  const key = resolveKey(apiKey)
  if (key) headers['X-API-Key'] = key

  const init = {
    method,
    headers,
    signal: controller.signal,
    cache: 'no-store',
    credentials: 'omit',
  }

  if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    init.body = JSON.stringify(body)
  }

  try {
    const response = await fetch(`${resolveBase(baseUrl)}${path}`, init)

    if (!response.ok) {
      let detail = `El servidor respondió ${response.status}.`
      try {
        const payload = await response.json()
        if (payload && typeof payload.detail === 'string') detail = payload.detail
      } catch {
        /* respuesta sin cuerpo JSON */
      }
      throw new ApiError(detail, { status: response.status })
    }

    if (response.status === 204) return null
    return await response.json()
  } catch (error) {
    if (error instanceof ApiError) throw error
    if (error?.name === 'AbortError') {
      throw new ApiError('La solicitud tardó demasiado o fue cancelada.', { status: 0, cause: error })
    }
    throw new ApiError('No se pudo contactar con el backend.', { status: 0, cause: error })
  } finally {
    window.clearTimeout(timer)
    if (signal) signal.removeEventListener('abort', forwardAbort)
  }
}

export function getHealth(signal) {
  return request('/api/health', { signal, timeoutMs: 20000 })
}

export function getActiveProcesses(signal) {
  return request('/api/active-processes', { signal })
}

export function getBlockedProcesses(signal) {
  return request('/api/blocked-processes', { signal })
}

export function getServerStats(signal) {
  return request('/api/server-stats', { signal })
}

export function getJobs(signal) {
  return request('/api/jobs', { signal })
}

export function getHistory(signal) {
  return request('/api/history', { signal })
}

/** Plan de ejecución bajo demanda para una sesión activa. */
export function getProcessPlan(spid, signal) {
  const normalized = Number.parseInt(spid, 10)
  if (!Number.isInteger(normalized) || normalized <= 0) {
    return Promise.reject(new ApiError('SPID inválido.', { status: 0 }))
  }
  return request(`/api/process-plan/${normalized}`, { signal, timeoutMs: 15000 })
}

/**
 * Ejecuta las lecturas en paralelo. Nunca rechaza: informa qué respondió.
 */
export async function fetchSnapshot(signal) {
  const [active, blocked, stats, jobs] = await Promise.allSettled([
    getActiveProcesses(signal),
    getBlockedProcesses(signal),
    getServerStats(signal),
    getJobs(signal),
  ])

  return {
    activeProcesses: active.status === 'fulfilled' ? active.value?.data ?? [] : null,
    blockedProcesses: blocked.status === 'fulfilled' ? blocked.value?.data ?? [] : null,
    serverStats: stats.status === 'fulfilled' ? stats.value ?? null : null,
    jobs: jobs.status === 'fulfilled' ? jobs.value ?? null : null,
    errors: [
      active.status === 'rejected' ? active.reason : null,
      blocked.status === 'rejected' ? blocked.reason : null,
      stats.status === 'rejected' ? stats.reason : null,
      jobs.status === 'rejected' ? jobs.reason : null,
    ].filter(Boolean),
  }
}

export function killProcess(spid) {
  const normalized = Number.parseInt(spid, 10)
  if (!Number.isInteger(normalized) || normalized <= 0) {
    return Promise.reject(new ApiError('SPID inválido.', { status: 0 }))
  }
  return request(`/api/kill-process/${normalized}`, {
    method: 'POST',
    timeoutMs: 20000,
    body: { confirm: true },
  })
}

/** Detiene un job del Agente (el backend ejecuta EXEC msdb.dbo.sp_stop_job). */
export function stopJob(jobName) {
  const name = String(jobName ?? '').trim()
  if (!name) {
    return Promise.reject(new ApiError('Nombre de job inválido.', { status: 0 }))
  }
  return request('/api/jobs/stop', {
    method: 'POST',
    timeoutMs: 30000,
    body: { job_name: name, confirm: true },
  })
}

/** Prueba una configuración concreta sin guardarla. */
export async function testConnection({ baseUrl, apiKey } = {}) {
  return request('/api/health', { baseUrl, apiKey, timeoutMs: 20000 })
}
