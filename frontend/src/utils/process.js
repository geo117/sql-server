import { toNumber, truncate } from './format'

const SCRIPT_STORE_CHARS = 2000

export const SEVERITY = {
  OK: 'ok',
  WARNING: 'warning',
  CRITICAL: 'critical',
}

/** Severidad de un tiempo de espera de bloqueo. */
export function waitSeverity(waitMs, { waitWarnMs, waitCritMs }) {
  const value = toNumber(waitMs)
  if (value >= waitCritMs) return SEVERITY.CRITICAL
  if (value >= waitWarnMs) return SEVERITY.WARNING
  return SEVERITY.OK
}

/** ¿La consulta supera el umbral de consulta lenta? */
export function isSlowQuery(elapsedMs, slowQueryMs) {
  return toNumber(elapsedMs) > slowQueryMs
}

/** Normaliza un proceso activo del endpoint /api/active-processes. */
export function describeActiveProcess(row) {
  return {
    role: 'Proceso activo',
    spid: toNumber(row.session_id),
    user: row.login_name ?? '—',
    host: row.host_name ?? '—',
    program: row.program_name ?? '—',
    status: row.status ?? '—',
    command: row.command ?? '—',
    database: row.database_name ?? '—',
    cpuMs: toNumber(row.cpu_time),
    elapsedMs: toNumber(row.elapsed_time_ms),
    reads: toNumber(row.reads),
    writes: toNumber(row.writes),
    logicalReads: toNumber(row.logical_reads),
    blockingSessionId: toNumber(row.blocking_session_id),
    waitType: null,
    waitMs: null,
    sqlText: row.statement_text ?? '',
    queryPlan: row.query_plan ?? null,
  }
}

/** Normaliza el proceso bloqueador de una fila de /api/blocked-processes. */
export function describeBlocker(item) {
  return {
    role: 'Proceso bloqueador',
    spid: toNumber(item.BlockingSpid),
    user: item.BlockingUser ?? '—',
    host: item.BlockingHost ?? '—',
    program: item.BlockingProgram ?? '—',
    status: item.BlockingSessionStatus ?? '—',
    command: null,
    cpuMs: null,
    elapsedMs: toNumber(item.WaitTime_ms),
    reads: null,
    writes: null,
    logicalReads: null,
    blockingSessionId: null,
    database: item.DBName ?? null,
    waitType: item.wait_type ?? null,
    waitMs: toNumber(item.WaitTime_ms),
    sqlText: item.BlockingQuery ?? '',
    queryPlan: null,
  }
}

/** Normaliza el proceso que espera en una fila de /api/blocked-processes. */
export function describeWaiter(item) {
  return {
    role: 'Proceso bloqueado',
    spid: toNumber(item.WaitingSpid),
    user: item.WaitingUser ?? '—',
    host: item.WaitingHost ?? '—',
    program: item.WaitingProgram ?? '—',
    status: item.WaitingSessionStatus ?? 'suspended',
    command: null,
    cpuMs: null,
    elapsedMs: toNumber(item.WaitTime_ms),
    reads: null,
    writes: null,
    logicalReads: null,
    blockingSessionId: toNumber(item.BlockingSpid),
    database: item.DBName ?? null,
    waitType: item.wait_type ?? null,
    waitMs: toNumber(item.WaitTime_ms),
    sqlText: item.WaitingQuery ?? '',
    queryPlan: null,
  }
}

function activeFocus(row, kind) {
  const script = String(row.statement_text ?? '').slice(0, SCRIPT_STORE_CHARS)
  return {
    kind,
    spid: toNumber(row.session_id),
    user: row.login_name ?? '—',
    host: row.host_name ?? '—',
    program: row.program_name ?? '—',
    status: row.status ?? '—',
    command: row.command ?? null,
    database: row.database_name ?? '—',
    script,
    waitType: null,
    waitMs: null,
    waiterSpid: null,
    waiterUser: null,
    waiterDatabase: null,
    cpuMs: toNumber(row.cpu_time),
    elapsedMs: toNumber(row.elapsed_time_ms),
    reads: toNumber(row.reads),
    writes: toNumber(row.writes),
    logicalReads: toNumber(row.logical_reads),
    blockingSessionId: toNumber(row.blocking_session_id),
  }
}

/**
 * Elige el proceso que explica mejor una lectura del panel:
 * 1. El bloqueador de la espera más larga.
 * 2. La consulta lenta más antigua.
 * 3. El proceso con más CPU.
 *
 * `mode` permite pedir un foco concreto. Así una lectura con bloqueo y
 * lentitud a la vez conserva el detalle de ambos procesos.
 *
 * El histórico guarda una copia pequeña (usuario, BD, script recortado…) para
 * que cada punto de la traza se pueda inspeccionar sin volver a consultar SQL.
 */
export function buildFocus({
  activeProcesses = [],
  blockedProcesses = [],
  slowQueryMs = 5000,
  mode = 'auto',
} = {}) {
  const blocking = [...blockedProcesses].sort(
    (a, b) => toNumber(b.WaitTime_ms) - toNumber(a.WaitTime_ms),
  )[0]

  if (mode !== 'slow' && blocking) {
    const blocker = activeProcesses.find(
      (row) => toNumber(row.session_id) === toNumber(blocking.BlockingSpid),
    )
    const waiter = activeProcesses.find(
      (row) => toNumber(row.session_id) === toNumber(blocking.WaitingSpid),
    )
    const script = String(
      blocker?.statement_text || blocking.BlockingQuery || '',
    ).slice(0, SCRIPT_STORE_CHARS)

    return {
      kind: 'blocking',
      spid: toNumber(blocking.BlockingSpid),
      user: blocker?.login_name ?? blocking.BlockingUser ?? '—',
      host: blocker?.host_name ?? blocking.BlockingHost ?? '—',
      program: blocker?.program_name ?? blocking.BlockingProgram ?? '—',
      status: blocker?.status ?? blocking.BlockingSessionStatus ?? '—',
      command: blocker?.command ?? null,
      database: blocking.DBName ?? blocker?.database_name ?? '—',
      script,
      waitType: blocking.wait_type ?? null,
      waitMs: toNumber(blocking.WaitTime_ms),
      waiterSpid: toNumber(blocking.WaitingSpid),
      waiterUser: waiter?.login_name ?? '—',
      waiterDatabase: waiter?.database_name ?? blocking.DBName ?? '—',
      cpuMs: toNumber(blocker?.cpu_time),
      elapsedMs: toNumber(blocker?.elapsed_time_ms),
      reads: toNumber(blocker?.reads),
      writes: toNumber(blocker?.writes),
      logicalReads: toNumber(blocker?.logical_reads),
      blockingSessionId: 0,
    }
  }

  if (mode !== 'blocking') {
    const slow = [...activeProcesses]
      .filter((row) => isSlowQuery(row.elapsed_time_ms, slowQueryMs))
      .sort((a, b) => toNumber(b.elapsed_time_ms) - toNumber(a.elapsed_time_ms))[0]

    if (slow) return activeFocus(slow, 'slow')

    if (mode === 'auto') {
      const top = [...activeProcesses].sort(
        (a, b) => toNumber(b.cpu_time) - toNumber(a.cpu_time),
      )[0]

      if (top) return activeFocus(top, toNumber(top.cpu_time) > 0 ? 'cpu' : 'active')
    }
  }

  return null
}

/** Convierte un punto histórico en el modelo que consume ProcessDetailModal. */
export function focusToProcess(focus) {
  if (!focus) return null
  const role =
    focus.kind === 'blocking'
      ? 'Proceso bloqueador'
      : focus.kind === 'slow'
        ? 'Consulta lenta'
        : 'Proceso activo'

  return {
    role,
    spid: focus.spid,
    user: focus.user,
    host: focus.host,
    program: focus.program,
    status: focus.status,
    command: focus.command,
    database: focus.database,
    cpuMs: focus.cpuMs,
    elapsedMs: focus.elapsedMs,
    reads: focus.reads,
    writes: focus.writes,
    logicalReads: focus.logicalReads,
    blockingSessionId: focus.blockingSessionId,
    waitType: focus.waitType,
    waitMs: focus.waitMs,
    sqlText: focus.script || '',
    queryPlan: null,
    summary: truncate(focus.script, 90),
  }
}
