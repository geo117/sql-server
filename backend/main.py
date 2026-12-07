"""
Servidor API del Dashboard Monitor de SQL Server.

Expone endpoints REST de solo lectura basados en DMV y acciones de operación
(KILL y detención de jobs) fuertemente validadas. Incluye un canal WebSocket de
snapshots.

Controles de seguridad aplicados:
- API key obligatoria en produccion; comparacion en tiempo constante.
- CORS y Host restringidos por listas blancas validadas al arrancar.
- Acciones destructivas con confirmacion JSON (preflight CORS anti-CSRF).
- Validacion estricta del SPID: entero, en rango, de usuario, no propio y no
  perteneciente a una cuenta de servicio protegida.
- Rate limit por cliente, semaforo de concurrencia y timeout de consulta.
- Recorte de texto libre para acotar el tamaño de las respuestas.
- Los errores internos se registran en servidor y NO se devuelven al cliente.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager, closing, contextmanager, suppress
from typing import Any, Iterator

import pyodbc
from fastapi import (
    Body,
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Request,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

import config
import event_log
import sql_queries as queries
from database import fetch_all, get_db_connection

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("sql-monitor")

logger.info("Configuración del monitor: %s", config.describe())
if not config.API_KEY:
    logger.warning(
        "API_KEY no está definida: el servicio queda abierto en la red local. "
        "Define API_KEY antes de exponerlo fuera de esta máquina."
    )
if config.IS_PRODUCTION and config.DB_ENCRYPT.strip().lower() not in {"yes", "true", "1", "on"}:
    logger.warning(
        "DB_ENCRYPT no está activo en producción: las credenciales y el tráfico "
        "hacia SQL Server podrían viajar sin cifrar."
    )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Arranca el muestreador del histórico y lo cancela al apagar."""
    task: asyncio.Task[None] | None = None
    if config.HISTORY_ENABLED or config.EVENT_LOG_ENABLED:
        task = asyncio.create_task(_history_loop())
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


app = FastAPI(
    title="SQL Server Monitor API",
    version="1.2.0",
    description="Monitoreo en tiempo real de procesos, bloqueos y estadisticas de SQL Server.",
    docs_url="/docs" if config.EXPOSE_DOCS else None,
    redoc_url=None,
    openapi_url="/openapi.json" if config.EXPOSE_DOCS else None,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["X-API-Key", "Content-Type"],
    max_age=600,
)

if config.ALLOWED_HOSTS:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=config.ALLOWED_HOSTS)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Cabeceras defensivas para respuestas HTTP y de error.

    El API solo devuelve JSON: una CSP cerrada impide que un navegador lo trate
    como documento si se abre directamente. Para el resto de rutas se mantienen
    las cabeceras clásicas anti-clickjacking y anti-sniffing.
    """

    async def dispatch(self, request: Request, call_next) -> Response:  # type: ignore[override]
        response = await call_next(request)
        path = request.url.path
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()"
        )
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-site")
        response.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")

        if path.startswith("/api"):
            response.headers.setdefault(
                "Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"
            )
            response.headers.setdefault("Cache-Control", "no-store")
            response.headers.setdefault("Pragma", "no-cache")

        return response


app.add_middleware(SecurityHeadersMiddleware)


# --------------------------------------------------------------------------- #
# Autenticacion y utilitarios
# --------------------------------------------------------------------------- #
async def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    """Exige la API key cuando el servidor esta configurado con una."""
    if not config.API_KEY:
        return
    if x_api_key is None or not _constant_time_equals(x_api_key, config.API_KEY):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key ausente o invalida.",
        )


def _constant_time_equals(a: str, b: str) -> bool:
    import hmac

    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


_attempts: dict[str, deque[float]] = defaultdict(deque)
_attempts_lock = threading.Lock()


def _enforce_rate_limit(action: str, client_id: str, limit: int) -> None:
    """Limita lecturas y acciones por cliente con una ventana deslizante."""
    now = time.monotonic()
    with _attempts_lock:
        window = _attempts[f"{action}:{client_id}"]
        while window and now - window[0] > 60:
            window.popleft()
        if len(window) >= limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Demasiadas solicitudes. Espera un momento antes de reintentar.",
            )
        window.append(now)


def _client_id(request: Request) -> str:
    """IP real de la conexión. No se confía en cabeceras controlables."""
    return request.client.host if request.client else "desconocido"


def _enforce_read_rate_limit(request: Request) -> None:
    _enforce_rate_limit(
        "read", _client_id(request), config.READ_RATE_LIMIT_PER_MINUTE
    )


def _enforce_action_rate_limit(action: str, request: Request, limit: int) -> None:
    _enforce_rate_limit(action, _client_id(request), limit)


# Semáforo que acota cuántas consultas simultáneas llegan a SQL Server. Con
# varios operadores y auto-refresco, esto evita agotar el pool del motor.
_DB_SLOTS = threading.BoundedSemaphore(config.DB_MAX_CONCURRENCY)

# Muestras recientes para la vista de análisis. El muestreador corre en segundo
# plano; así la vista tiene datos aunque se abra en una pestaña nueva.
_HISTORY: deque[dict[str, Any]] = deque(maxlen=config.HISTORY_MAX_SAMPLES)
_HISTORY_LOCK = threading.Lock()


@contextmanager
def _db_guard() -> Iterator[None]:
    acquired = _DB_SLOTS.acquire(timeout=5)
    if not acquired:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="El monitor está atendiendo demasiadas consultas. Intenta de nuevo en unos segundos.",
        )
    try:
        yield
    finally:
        _DB_SLOTS.release()


class Confirmation(BaseModel):
    """Cuerpo mínimo para acciones destructivas (protección CSRF)."""

    confirm: bool = Field(
        default=False,
        description="Debe ser true para ejecutar una acción destructiva.",
    )


class StopJobRequest(Confirmation):
    job_name: str = Field(min_length=1, max_length=128)


def _require_confirmation(payload: Confirmation) -> None:
    if not payload.confirm:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La acción requiere confirmación explícita (confirm=true).",
        )


def _handle_db_error(endpoint: str, exc: Exception) -> HTTPException:
    """Registra el detalle real y devuelve un mensaje generico al cliente."""
    logger.exception("[%s] Error de base de datos", endpoint)
    message = "No se pudo completar la consulta en SQL Server."
    if isinstance(exc, pyodbc.Error):
        message = "Error de conexion o de ejecucion en SQL Server. Revisa la configuracion."
    return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=message)


def _run_read_query(
    sql: str,
    endpoint: str,
    params: tuple[Any, ...] = (),
) -> list[dict[str, Any]]:
    """Ejecuta una consulta de diagnostico con los mismos límites del API."""
    try:
        with _db_guard():
            with closing(get_db_connection()) as conn:
                with conn.cursor() as cursor:
                    if params:
                        cursor.execute(sql, params)
                    else:
                        cursor.execute(sql)
                    return fetch_all(cursor)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise _handle_db_error(endpoint, exc) from exc


def _to_int(value: Any) -> int | None:
    """Convierte a entero los valores que pyodbc entrega como Decimal/str/None."""
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


_JOB_RUN_STATUS = {
    0: "Falló",
    1: "Correcto",
    2: "Reintentado",
    3: "Cancelado",
    4: "En curso",
}


def _history_timestamp(run_date: Any, run_time: Any) -> str | None:
    """Combina sysjobhistory.run_date (yyyymmdd) y run_time (hhmmss) en ISO."""
    day = _to_int(run_date)
    clock = _to_int(run_time)
    if not day or not clock:
        return None
    d = str(day).zfill(8)
    t = str(clock).zfill(6)
    return f"{d[0:4]}-{d[4:6]}-{d[6:8]}T{t[0:2]}:{t[2:4]}:{t[4:6]}"


def _duration_seconds(raw: Any) -> int | None:
    """Convierte sysjobhistory.run_duration (hhmmss) a segundos."""
    value = _to_int(raw)
    if value is None:
        return None
    hours, rest = divmod(value, 10000)
    minutes, seconds = divmod(rest, 100)
    return hours * 3600 + minutes * 60 + seconds


def _describe_job(row: dict[str, Any]) -> dict[str, Any]:
    """Normaliza una fila de JOBS_SQL y calcula su estado y severidad.

    Severidades que usa el frontend:
    - `critical` (rojo): el job esta bloqueado por otra sesion.
    - `warning` (amarillo): fallo su ultima ejecucion o lleva demasiado tiempo
      ejecutandose sin responder.
    - `running`: ejecutandose con normalidad.
    - `ok`: inactivo, deshabilitado o sin ejecuciones.
    """
    started = row.get("start_execution_date")
    is_running = bool(started) and not row.get("stop_execution_date")
    elapsed = _to_int(row.get("elapsed_seconds")) if is_running else None
    blocking = _to_int(row.get("blocking_session_id")) or 0
    run_status = _to_int(row.get("last_run_status"))
    enabled = bool(row.get("is_enabled"))
    stuck_seconds = config.JOB_STUCK_MINUTES * 60

    if is_running and blocking > 0:
        severity, status_label = "critical", "Bloqueado"
    elif is_running and elapsed is not None and elapsed >= stuck_seconds:
        severity, status_label = "warning", "Sin respuesta"
    elif is_running:
        severity, status_label = "running", "Ejecutando"
    elif not enabled:
        # Un job deshabilitado no debe llenar el panel de amarillos por un fallo
        # antiguo: se informa su estado real y se deja el color neutro.
        severity, status_label = "ok", "Deshabilitado"
    elif run_status == 0:
        severity, status_label = "warning", "Falló"
    else:
        severity, status_label = "ok", "Inactivo"

    subsystem = (row.get("step_subsystem") or "").strip()
    live = (row.get("live_command") or "").strip()
    step_command = (row.get("step_command") or "").strip()
    # En pasos T-SQL el texto vivo es la sentencia exacta que corre ahora. En
    # CmdExec, PowerShell o SSIS la sesion solo expone el envoltorio del Agente,
    # asi que el script real es el comando del paso.
    if subsystem.upper() == "TSQL" and live:
        command = live
    else:
        command = step_command or live

    failed_message = (row.get("last_failed_message") or "").strip()

    return {
        "job_id": row.get("job_id"),
        "job_name": row.get("job_name") or "—",
        "description": (row.get("job_description") or "").strip(),
        "job_owner": row.get("job_owner") or "—",
        "is_enabled": enabled,
        "is_running": is_running,
        "is_blocked": blocking > 0,
        "severity": severity,
        "status": status_label,
        "started_at": started,
        "elapsed_seconds": elapsed,
        "step_id": _to_int(row.get("current_step_id")) or _to_int(row.get("last_executed_step_id")),
        "step_name": row.get("current_step_name"),
        "step_count": _to_int(row.get("step_count")) or 0,
        "database_name": row.get("step_database") or "—",
        "subsystem": row.get("step_subsystem"),
        "script": command or None,
        "session_id": _to_int(row.get("session_id")),
        "blocking_session_id": blocking or None,
        "wait_type": row.get("wait_type"),
        "wait_time_ms": _to_int(row.get("wait_time")),
        "current_command": command or None,
        "last_run_status": run_status,
        "last_run_label": _JOB_RUN_STATUS.get(run_status) if run_status is not None else None,
        "last_run_at": _history_timestamp(row.get("last_run_date"), row.get("last_run_time")),
        "last_run_duration_seconds": _duration_seconds(row.get("last_run_duration")),
        "last_run_message": (row.get("last_run_message") or "").strip() or None,
        "last_failed_at": _history_timestamp(
            row.get("last_failed_run_date"), row.get("last_failed_run_time")
        ),
        "last_failed_step_id": _to_int(row.get("last_failed_step_id")),
        "last_failed_step_name": row.get("last_failed_step_name"),
        "last_failed_message": failed_message or None,
    }


# --------------------------------------------------------------------------- #
# Consultas DMV
# --------------------------------------------------------------------------- #
ACTIVE_PROCESSES_SQL = """
SELECT
    r.session_id,
    s.login_name,
    s.host_name,
    s.program_name,
    r.status,
    r.command,
    r.wait_type,
    r.wait_time,
    r.granted_query_memory * 8 / 1024 AS memory_mb,
    r.percent_complete,
    r.start_time,
    r.cpu_time,
    r.total_elapsed_time AS elapsed_time_ms,
    r.reads,
    r.writes,
    r.logical_reads,
    r.blocking_session_id,
    DB_NAME(r.database_id) AS database_name,
    SUBSTRING(st.text, (r.statement_start_offset/2) + 1,
        ((CASE r.statement_end_offset
            WHEN -1 THEN DATALENGTH(st.text)
            ELSE r.statement_end_offset
         END - r.statement_start_offset)/2) + 1) AS statement_text
FROM sys.dm_exec_requests r
INNER JOIN sys.dm_exec_sessions s ON r.session_id = s.session_id
CROSS APPLY sys.dm_exec_sql_text(r.sql_handle) st
WHERE s.is_user_process = 1
  AND r.session_id <> @@SPID
ORDER BY r.cpu_time DESC;
"""

BLOCKED_PROCESSES_SQL = """
SELECT
    DB_NAME(r.database_id) AS DBName,
    r.session_id AS WaitingSpid,
    r.blocking_session_id AS BlockingSpid,
    r.wait_type,
    r.wait_time AS WaitTime_ms,
    r.wait_resource,
    r.status AS WaitingSessionStatus,
    s_wait.login_name AS WaitingUser,
    s_wait.host_name AS WaitingHost,
    s_wait.program_name AS WaitingProgram,
    s_block.login_name AS BlockingUser,
    s_block.host_name AS BlockingHost,
    s_block.program_name AS BlockingProgram,
    s_block.status AS BlockingSessionStatus,
    COALESCE(st_block_req.text, st_block_conn.text, 'No T-SQL text available') AS BlockingQuery,
    COALESCE(st_wait.text, 'No T-SQL text available') AS WaitingQuery
FROM sys.dm_exec_requests r
INNER JOIN sys.dm_exec_sessions s_wait
    ON r.session_id = s_wait.session_id
INNER JOIN sys.dm_exec_sessions s_block
    ON r.blocking_session_id = s_block.session_id
LEFT JOIN sys.dm_exec_requests r_block
    ON s_block.session_id = r_block.session_id
LEFT JOIN sys.dm_exec_connections c_block
    ON s_block.session_id = c_block.session_id
OUTER APPLY sys.dm_exec_sql_text(r_block.sql_handle) st_block_req
OUTER APPLY sys.dm_exec_sql_text(c_block.most_recent_sql_handle) st_block_conn
OUTER APPLY sys.dm_exec_sql_text(r.sql_handle) st_wait
WHERE r.blocking_session_id <> 0;
"""

SERVER_STATS_SQL = """
SELECT
    (SELECT COUNT(*) FROM sys.dm_exec_sessions WHERE is_user_process = 1) AS active_sessions,
    (SELECT COUNT(*) FROM sys.dm_exec_sessions WHERE is_user_process = 0) AS system_sessions,
    (SELECT COUNT(*) FROM sys.dm_exec_requests r
        INNER JOIN sys.dm_exec_sessions s ON r.session_id = s.session_id
        WHERE s.is_user_process = 1) AS active_requests,
    (SELECT COUNT(*) FROM sys.dm_exec_requests r
        INNER JOIN sys.dm_exec_sessions s ON r.session_id = s.session_id
        WHERE s.is_user_process = 1 AND r.blocking_session_id <> 0) AS blocked_sessions,
    (SELECT COALESCE(SUM(r.cpu_time), 0) FROM sys.dm_exec_requests r
        INNER JOIN sys.dm_exec_sessions s ON r.session_id = s.session_id
        WHERE s.is_user_process = 1) AS total_cpu_ms,
    (SELECT COALESCE(AVG(CAST(r.cpu_time AS FLOAT)), 0) FROM sys.dm_exec_requests r
        INNER JOIN sys.dm_exec_sessions s ON r.session_id = s.session_id
        WHERE s.is_user_process = 1) AS avg_cpu_ms,
    (SELECT COALESCE(SUM(r.logical_reads), 0) FROM sys.dm_exec_requests r
        INNER JOIN sys.dm_exec_sessions s ON r.session_id = s.session_id
        WHERE s.is_user_process = 1) AS total_logical_reads,
    (SELECT COALESCE(SUM(r.reads), 0) FROM sys.dm_exec_requests r
        INNER JOIN sys.dm_exec_sessions s ON r.session_id = s.session_id
        WHERE s.is_user_process = 1) AS total_physical_reads,
    (SELECT COALESCE(SUM(r.writes), 0) FROM sys.dm_exec_requests r
        INNER JOIN sys.dm_exec_sessions s ON r.session_id = s.session_id
        WHERE s.is_user_process = 1) AS total_writes,
    (SELECT COALESCE(AVG(CAST(r.total_elapsed_time AS FLOAT)), 0) FROM sys.dm_exec_requests r
        INNER JOIN sys.dm_exec_sessions s ON r.session_id = s.session_id
        WHERE s.is_user_process = 1) AS avg_elapsed_ms;
"""

SERVER_INFO_SQL = """
SELECT
    CAST(SERVERPROPERTY('ServerName') AS nvarchar(256)) AS server_name,
    CAST(SERVERPROPERTY('Edition') AS nvarchar(256)) AS edition,
    CAST(SERVERPROPERTY('ProductVersion') AS nvarchar(64)) AS product_version,
    CAST(SERVERPROPERTY('ProductLevel') AS nvarchar(64)) AS product_level,
    (SELECT sqlserver_start_time FROM sys.dm_os_sys_info) AS start_time,
    (SELECT cpu_count FROM sys.dm_os_sys_info) AS cpu_count,
    (SELECT CAST(physical_memory_kb / 1024.0 AS DECIMAL(18, 1)) FROM sys.dm_os_sys_info) AS memory_mb;
"""

SQL_CPU_SQL = """
SELECT TOP 1
    record.value('(./Record/SchedulerMonitorEvent/SystemHealth/ProcessUtilization)[1]', 'int')
        AS sql_cpu_percent
FROM (
    SELECT CONVERT(XML, record) AS record
    FROM sys.dm_os_ring_buffers
    WHERE ring_buffer_type = N'RING_BUFFER_SCHEDULER_MONITOR'
      AND record LIKE N'%<SystemHealth>%'
) AS ring
ORDER BY record.value('(./Record/@id)[1]', 'bigint') DESC;
"""

# --------------------------------------------------------------------------- #
# Jobs del Agente SQL Server (msdb)
# --------------------------------------------------------------------------- #
# sysjobactivity guarda una fila por job y sesion del Agente. La sesion activa
# es la de mayor session_id; un job esta en ejecucion cuando tiene fecha de
# inicio y aun no tiene fecha de fin.
JOBS_CURRENT_SESSION = "(SELECT MAX(session_id) FROM msdb.dbo.sysjobactivity)"

JOBS_SUMMARY_SQL = f"""
SELECT
    (SELECT COUNT(*) FROM msdb.dbo.sysjobs) AS total_jobs,
    (SELECT COUNT(*) FROM msdb.dbo.sysjobs WHERE enabled = 1) AS enabled_jobs,
    (SELECT COUNT(*) FROM msdb.dbo.sysjobactivity AS a
        WHERE a.session_id = {JOBS_CURRENT_SESSION}
          AND a.start_execution_date IS NOT NULL
          AND a.stop_execution_date IS NULL) AS running_jobs,
    (SELECT COUNT(*) FROM msdb.dbo.sysjobhistory AS h
        WHERE h.step_id = 0
          AND h.run_status = 0
          AND h.run_date >= CONVERT(int, CONVERT(varchar(8), DATEADD(DAY, -1, GETDATE()), 112)))
        AS failed_last_24h;
"""

# Todos los jobs del Agente con lo necesario para la tabla del dashboard.
#
# Origen de cada dato:
# - sysjobs:            nombre, descripcion, propietario y habilitado/deshabilitado.
# - sysjobsteps:        base de datos afectada, subsistema y script exacto del paso
#                       en curso (TSQL, CmdExec, PowerShell, SSIS...).
# - sysjobactivity:     si esta corriendo, desde cuando y en que paso va.
# - sysjobhistory:      ultima ejecucion (fecha, duracion, resultado y mensaje) y
#                       el ultimo paso que fallo, con su mensaje de error detallado.
# - sys.dm_exec_*:      sesion viva del Agente para detectar bloqueos y el texto
#                       T-SQL que se esta ejecutando en ese instante.
#
# La sesion viva se localiza por `program_name`, que incluye el job_id en
# hexadecimal con el formato "SQLAgent - TSQL JobStep (Job 0x... : Step N)";
# ese hex es el mismo que devuelve CONVERT(varchar(34), CONVERT(binary(16), job_id), 1).
JOBS_SQL = """
SELECT
    CONVERT(varchar(36), j.job_id) AS job_id,
    j.name AS job_name,
    j.description AS job_description,
    SUSER_SNAME(j.owner_sid) AS job_owner,
    j.enabled AS is_enabled,
    (SELECT COUNT(*) FROM msdb.dbo.sysjobsteps AS sc WHERE sc.job_id = j.job_id) AS step_count,
    ja.start_execution_date,
    ja.stop_execution_date,
    ja.last_executed_step_id,
    step.step_id AS current_step_id,
    step.step_name AS current_step_name,
    step.database_name AS step_database,
    step.subsystem AS step_subsystem,
    step.command AS step_command,
    CASE
        WHEN ja.start_execution_date IS NOT NULL AND ja.stop_execution_date IS NULL
            THEN DATEDIFF(SECOND, ja.start_execution_date, GETDATE())
    END AS elapsed_seconds,
    live.session_id,
    live.blocking_session_id,
    live.wait_type,
    live.wait_time,
    live.request_status,
    live.live_command,
    hist.run_status AS last_run_status,
    hist.run_date AS last_run_date,
    hist.run_time AS last_run_time,
    hist.run_duration AS last_run_duration,
    hist.message AS last_run_message,
    failed.step_id AS last_failed_step_id,
    failed.step_name AS last_failed_step_name,
    failed.run_date AS last_failed_run_date,
    failed.run_time AS last_failed_run_time,
    failed.message AS last_failed_message
FROM msdb.dbo.sysjobs AS j
OUTER APPLY (
    SELECT TOP 1
        a.start_execution_date,
        a.stop_execution_date,
        a.last_executed_step_id
    FROM msdb.dbo.sysjobactivity AS a
    WHERE a.job_id = j.job_id
      AND a.session_id = (SELECT MAX(session_id) FROM msdb.dbo.sysjobactivity)
) AS ja
OUTER APPLY (
    SELECT TOP 1
        s.step_id,
        s.step_name,
        s.database_name,
        s.subsystem,
        s.command
    FROM msdb.dbo.sysjobsteps AS s
    WHERE s.job_id = j.job_id
      AND s.step_id = COALESCE(ja.last_executed_step_id, 1)
) AS step
OUTER APPLY (
    SELECT TOP 1
        se.session_id,
        rq.blocking_session_id,
        rq.wait_type,
        rq.wait_time,
        rq.status AS request_status,
        txt.text AS live_command
    FROM sys.dm_exec_sessions AS se
    LEFT JOIN sys.dm_exec_requests AS rq ON rq.session_id = se.session_id
    OUTER APPLY sys.dm_exec_sql_text(rq.sql_handle) AS txt
    WHERE se.is_user_process = 1
      AND se.program_name LIKE
          'SQLAgent - TSQL JobStep (Job '
          + CONVERT(varchar(34), CONVERT(binary(16), j.job_id), 1) + ' %'
    ORDER BY se.session_id DESC
) AS live
OUTER APPLY (
    -- Resultado global de la ultima ejecucion (step_id = 0).
    SELECT TOP 1
        h.run_status,
        h.run_date,
        h.run_time,
        h.run_duration,
        h.message
    FROM msdb.dbo.sysjobhistory AS h
    WHERE h.job_id = j.job_id
      AND h.step_id = 0
    ORDER BY h.run_date DESC, h.run_time DESC
) AS hist
OUTER APPLY (
    -- Ultimo paso que fallo o se cancelo: ahi vive el error detallado.
    SELECT TOP 1
        f.step_id,
        f.step_name,
        f.run_date,
        f.run_time,
        f.message
    FROM msdb.dbo.sysjobhistory AS f
    WHERE f.job_id = j.job_id
      AND f.step_id > 0
      AND f.run_status IN (0, 3)
    ORDER BY f.run_date DESC, f.run_time DESC, f.step_id DESC
) AS failed
ORDER BY j.name;"""


# --------------------------------------------------------------------------- #
# Endpoints
# --------------------------------------------------------------------------- #
@app.get(
    "/api/health",
    tags=["sistema"],
    dependencies=[Depends(require_api_key)],
)
def health(request: Request) -> dict[str, Any]:
    """Comprueba que el API responde y si la base de datos es alcanzable."""
    _enforce_read_rate_limit(request)
    try:
        with _db_guard():
            with closing(get_db_connection()) as conn:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT 1")
                    cursor.fetchone()
        return {"status": "online", "database": "reachable", "timestamp": time.time()}
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - se reporta como estado, no como 500
        logger.warning("Health check sin base de datos: %s", exc)
        return {"status": "degraded", "database": "unreachable", "timestamp": time.time()}


@app.get("/api/active-processes", tags=["monitoreo"], dependencies=[Depends(require_api_key)])
def active_processes(request: Request) -> dict[str, Any]:
    """Procesos de usuario activos con CPU, I/O y duracion."""
    _enforce_read_rate_limit(request)
    try:
        with _db_guard():
            with closing(get_db_connection()) as conn:
                with conn.cursor() as cursor:
                    cursor.execute(ACTIVE_PROCESSES_SQL)
                    rows = fetch_all(cursor)
        return {"count": len(rows), "data": rows, "timestamp": time.time()}
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise _handle_db_error("active-processes", exc) from exc


@app.get(
    "/api/process-plan/{spid}",
    tags=["monitoreo"],
    dependencies=[Depends(require_api_key)],
)
def process_plan(spid: str, request: Request) -> dict[str, Any]:
    """Devuelve el plan de ejecución de una sesión concreta.

    Se consulta bajo demanda al abrir la ficha: incluir los planes XML en la
    lista de procesos activos hacía que esa consulta superara el timeout en
    servidores con muchas sesiones.
    """
    _enforce_read_rate_limit(request)
    if not spid.isdigit() or len(spid) > 7:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El SPID debe ser un numero entero positivo.",
        )
    spid_int = int(spid)
    rows = _run_read_query(
        queries.PROCESS_PLAN_SQL,
        "process-plan",
        params=(spid_int,),
    )
    plan = rows[0].get("query_plan") if rows else None
    return {
        "spid": spid_int,
        "query_plan": plan,
        "available": plan is not None,
        "timestamp": time.time(),
    }


@app.get("/api/blocked-processes", tags=["monitoreo"], dependencies=[Depends(require_api_key)])
def blocked_processes(request: Request) -> dict[str, Any]:
    """Sesiones bloqueadas y el texto del proceso bloqueador."""
    _enforce_read_rate_limit(request)
    try:
        with _db_guard():
            with closing(get_db_connection()) as conn:
                with conn.cursor() as cursor:
                    cursor.execute(BLOCKED_PROCESSES_SQL)
                    rows = fetch_all(cursor)
        return {"count": len(rows), "data": rows, "timestamp": time.time()}
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise _handle_db_error("blocked-processes", exc) from exc


@app.get("/api/server-stats", tags=["monitoreo"], dependencies=[Depends(require_api_key)])
def server_stats(request: Request) -> dict[str, Any]:
    """Resumen de CPU, conexiones, bloqueos e informacion del servidor."""
    _enforce_read_rate_limit(request)
    try:
        with _db_guard():
            with closing(get_db_connection()) as conn:
                with conn.cursor() as cursor:
                    cursor.execute(SERVER_STATS_SQL)
                    stats = fetch_all(cursor)
                    cursor.execute(SERVER_INFO_SQL)
                    info = fetch_all(cursor)

                    sql_cpu_percent: int | None = None
                    try:
                        cursor.execute(SQL_CPU_SQL)
                        cpu_row = fetch_all(cursor)
                        if cpu_row:
                            sql_cpu_percent = cpu_row[0].get("sql_cpu_percent")
                    except pyodbc.Error:
                        # La DMV de ring buffers requiere VIEW SERVER STATE; es opcional.
                        logger.info("SQL CPU percent no disponible en este servidor.")

        return {
            "stats": stats[0] if stats else {},
            "server": info[0] if info else {},
            "sql_cpu_percent": sql_cpu_percent,
            "timestamp": time.time(),
        }
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise _handle_db_error("server-stats", exc) from exc


@app.get("/api/history", tags=["monitoreo"], dependencies=[Depends(require_api_key)])
def history(request: Request) -> dict[str, Any]:
    """Muestras recientes del motor para las gráficas de tendencia.

    El muestreador corre en segundo plano con `HISTORY_INTERVAL_SECONDS`, de
    modo que la vista de análisis tiene datos desde el primer momento y no
    depende de que un navegador haya estado abierto acumulando lecturas.
    """
    _enforce_read_rate_limit(request)
    with _HISTORY_LOCK:
        samples = list(_HISTORY)
    return {
        "samples": samples,
        "interval_seconds": config.HISTORY_INTERVAL_SECONDS,
        "max_samples": config.HISTORY_MAX_SAMPLES,
        "timestamp": time.time(),
    }


@app.get("/api/jobs", tags=["monitoreo"], dependencies=[Depends(require_api_key)])
def agent_jobs(request: Request) -> dict[str, Any]:
    """Todos los jobs del Agente SQL Server con su estado actual.

    Devuelve la lista completa (no solo los que se estan ejecutando) porque el
    dashboard los muestra todos, marcando en amarillo los que fallaron o llevan
    demasiado tiempo y en rojo los que estan bloqueados.

    El acceso a `msdb` es opcional: si el login no tiene permisos o el Agente no
    esta disponible se devuelve `available: false` con una lista vacia, en lugar
    de un error, para no romper el resto del dashboard.
    """
    _enforce_read_rate_limit(request)
    try:
        with _db_guard():
            with closing(get_db_connection()) as conn:
                with conn.cursor() as cursor:
                    cursor.execute(JOBS_SUMMARY_SQL)
                    summary_rows = fetch_all(cursor)
                    cursor.execute(JOBS_SQL)
                    job_rows = fetch_all(cursor)

        jobs = [_describe_job(row) for row in job_rows]
        # Lo que exige atencion primero: bloqueados, con fallas y en ejecucion.
        order = {"critical": 0, "warning": 1, "running": 2, "ok": 3}
        jobs.sort(key=lambda job: (order.get(job["severity"], 4), job["job_name"].lower()))

        return {
            "available": True,
            "summary": summary_rows[0] if summary_rows else {},
            "jobs": jobs,
            "running": [job for job in jobs if job["is_running"]],
            "timestamp": time.time(),
        }
    except HTTPException:
        raise
    except pyodbc.Error as exc:
        # Permisos sobre msdb, Agente detenido o edicion sin Agente: no es fatal.
        logger.warning("Jobs del Agente no disponibles: %s", exc)
        return {
            "available": False,
            "summary": {},
            "jobs": [],
            "running": [],
            "detail": "No se pudo leer msdb. Revisa que el Agente SQL Server exista y que el login tenga acceso.",
            "timestamp": time.time(),
        }
    except Exception as exc:  # noqa: BLE001
        raise _handle_db_error("jobs", exc) from exc


@app.get(
    "/api/bloqueos/arbol",
    tags=["analisis"],
    dependencies=[Depends(require_api_key)],
)
def blocking_tree(request: Request) -> dict[str, Any]:
    """Árbol recursivo de bloqueos: raíz -> sesiones bloqueadas en cascada."""
    _enforce_read_rate_limit(request)
    rows = _run_read_query(queries.BLOCKING_TREE_SQL, "bloqueos-arbol")
    return {"count": len(rows), "data": rows, "timestamp": time.time()}


@app.get(
    "/api/top-sql/cpu",
    tags=["analisis"],
    dependencies=[Depends(require_api_key)],
)
def top_sql_cpu(request: Request) -> dict[str, Any]:
    """Consultas con más CPU acumulada y su coste medio por ejecución."""
    _enforce_read_rate_limit(request)
    rows = _run_read_query(queries.TOP_SQL_CPU_SQL, "top-sql-cpu")
    return {"count": len(rows), "data": rows, "timestamp": time.time()}


@app.get(
    "/api/top-sql/lecturas",
    tags=["analisis"],
    dependencies=[Depends(require_api_key)],
)
def top_sql_reads(request: Request) -> dict[str, Any]:
    """Consultas con más lecturas lógicas: candidatas a problema de E/S."""
    _enforce_read_rate_limit(request)
    rows = _run_read_query(queries.TOP_SQL_READS_SQL, "top-sql-lecturas")
    return {"count": len(rows), "data": rows, "timestamp": time.time()}


@app.get(
    "/api/top-sql/frecuencia",
    tags=["analisis"],
    dependencies=[Depends(require_api_key)],
)
def top_sql_frequency(request: Request) -> dict[str, Any]:
    """Consultas que más veces se ejecutan aunque cada una sea barata."""
    _enforce_read_rate_limit(request)
    rows = _run_read_query(queries.TOP_SQL_FREQUENCY_SQL, "top-sql-frecuencia")
    return {"count": len(rows), "data": rows, "timestamp": time.time()}


@app.get(
    "/api/waits",
    tags=["analisis"],
    dependencies=[Depends(require_api_key)],
)
def wait_stats(request: Request) -> dict[str, Any]:
    """Wait types relevantes, sin esperas de fondo del sistema."""
    _enforce_read_rate_limit(request)
    rows = _run_read_query(queries.WAIT_STATS_SQL, "waits")
    return {"count": len(rows), "data": rows, "timestamp": time.time()}


@app.get(
    "/api/jobs/activos",
    tags=["analisis"],
    dependencies=[Depends(require_api_key)],
)
def active_agent_jobs(request: Request) -> dict[str, Any]:
    """Jobs del Agente que están ejecutándose en este momento."""
    _enforce_read_rate_limit(request)
    rows = _run_read_query(queries.ACTIVE_AGENT_JOBS_SQL, "jobs-activos")
    return {"count": len(rows), "data": rows, "timestamp": time.time()}


@app.get(
    "/api/jobs/historial",
    tags=["analisis"],
    dependencies=[Depends(require_api_key)],
)
def job_history(request: Request) -> dict[str, Any]:
    """Últimas 50 ejecuciones de jobs con su resultado."""
    _enforce_read_rate_limit(request)
    rows = _run_read_query(queries.JOB_HISTORY_SQL, "jobs-historial")
    return {"count": len(rows), "data": rows, "timestamp": time.time()}


@app.get(
    "/api/top-sp",
    tags=["analisis"],
    dependencies=[Depends(require_api_key)],
)
def top_procedures(request: Request) -> dict[str, Any]:
    """Stored Procedures con más CPU acumulada en la caché de planes."""
    _enforce_read_rate_limit(request)
    rows = _run_read_query(queries.TOP_PROCEDURES_SQL, "top-sp")
    return {"count": len(rows), "data": rows, "timestamp": time.time()}


@app.get(
    "/api/tablas/acceso",
    tags=["analisis"],
    dependencies=[Depends(require_api_key)],
)
def table_io(request: Request) -> dict[str, Any]:
    """Tablas con más lecturas y escrituras acumuladas desde el arranque."""
    _enforce_read_rate_limit(request)
    rows = _run_read_query(queries.TABLE_IO_SQL, "tablas-acceso")
    return {"count": len(rows), "data": rows, "timestamp": time.time()}


@app.get(
    "/api/indices/faltantes",
    tags=["analisis"],
    dependencies=[Depends(require_api_key)],
)
def missing_indexes(request: Request) -> dict[str, Any]:
    """Índices sugeridos por el optimizador, ordenados por impacto.

    Consulta costosa: el cliente debe espaciarla (por ejemplo, cada 5 minutos).
    """
    _enforce_read_rate_limit(request)
    rows = _run_read_query(queries.MISSING_INDEXES_SQL, "indices-faltantes")
    return {"count": len(rows), "data": rows, "timestamp": time.time()}


@app.get(
    "/api/indices/fragmentacion",
    tags=["analisis"],
    dependencies=[Depends(require_api_key)],
)
def index_fragmentation(
    request: Request,
    table: str | None = None,
) -> dict[str, Any]:
    """Fragmentación de los índices de una tabla concreta.

    Se exige `?table=esquema.tabla` porque recorrer toda la base con
    `dm_db_index_physical_stats` puede tardar minutos en servidores grandes.
    """
    _enforce_read_rate_limit(request)
    table_name = (table or "").strip()
    if not table_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Indica la tabla con ?table=esquema.tabla. Revisar todas las "
                "tablas a la vez puede bloquear el servidor."
            ),
        )
    if len(table_name) > 300 or any(ord(char) < 32 for char in table_name):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El nombre de la tabla no es válido.",
        )

    exists = _run_read_query(
        "SELECT OBJECT_ID(?) AS object_id",
        "indices-fragmentacion",
        params=(table_name,),
    )
    if not exists or exists[0].get("object_id") is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="La tabla indicada no existe en la base actual.",
        )

    rows = _run_read_query(
        queries.INDEX_FRAGMENTATION_TABLE_SQL,
        "indices-fragmentacion",
        params=(table_name,),
    )
    return {
        "count": len(rows),
        "table": table_name,
        "data": rows,
        "timestamp": time.time(),
    }


@app.post(
    "/api/jobs/stop",
    tags=["acciones"],
    dependencies=[Depends(require_api_key)],
)
def stop_job(request: Request, payload: StopJobRequest = Body(...)) -> dict[str, Any]:
    """Detiene un job del Agente con `msdb.dbo.sp_stop_job`.

    El nombre viaja en el cuerpo JSON y se envia como **parametro** a
    `sp_stop_job`, que lo trata como identificador y no como SQL ejecutable.
    El cuerpo JSON con `confirm=true` obliga a un preflight CORS, lo que impide
    que un formulario de otro origen dispare la accion por CSRF.
    """
    _require_confirmation(payload)
    job_name = payload.job_name.strip()
    if not job_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El nombre del job no puede estar vacío.",
        )
    if any(ord(char) < 32 for char in job_name):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El nombre del job contiene caracteres de control no permitidos.",
        )

    _enforce_action_rate_limit(
        "stop-job", request, config.STOP_JOB_RATE_LIMIT_PER_MINUTE
    )

    try:
        # autocommit, igual que KILL: la accion no debe quedar en una transaccion
        # abierta que retenga bloqueos mientras el Agente intenta detenerse.
        with _db_guard():
            with closing(get_db_connection(autocommit=True)) as conn:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT name FROM msdb.dbo.sysjobs WHERE name = ?", job_name)
                    if cursor.fetchone() is None:
                        raise HTTPException(
                            status_code=status.HTTP_404_NOT_FOUND,
                            detail="El job indicado no existe en este servidor.",
                        )

                    cursor.execute("EXEC msdb.dbo.sp_stop_job @job_name = ?", job_name)
                    # sp_stop_job devuelve mensajes informativos: hay que consumirlos
                    # para que la conexion quede libre antes de cerrarla.
                    while cursor.nextset():
                        pass

        logger.warning(
            "Job detenido por el operador. client=%s job=%s",
            _client_id(request),
            job_name,
        )
        return {
            "success": True,
            "job_name": job_name,
            "message": f"Se solicito detener el job '{job_name}'.",
        }
    except HTTPException:
        raise
    except pyodbc.Error as exc:
        text = str(exc).lower()
        if "not currently running" in text or "no está en ejecución" in text or "14262" in text:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"El job '{job_name}' ya no esta en ejecucion.",
            ) from exc
        if "permission" in text or "denied" in text or "15247" in text:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="El login configurado no tiene permisos para detener jobs del Agente.",
            ) from exc
        raise _handle_db_error("stop-job", exc) from exc
    except Exception as exc:  # noqa: BLE001
        raise _handle_db_error("stop-job", exc) from exc


@app.post(
    "/api/kill-process/{spid}",
    tags=["acciones"],
    dependencies=[Depends(require_api_key)],
)
def kill_process(
    spid: str,
    request: Request,
    payload: Confirmation = Body(...),
) -> dict[str, Any]:
    """
    Termina la sesion indicada por su SPID.

    Validaciones previas obligatorias:
    1. El SPID debe ser un entero positivo y estar en rango.
    2. Debe pertenecer a un proceso de usuario (no del sistema).
    3. No puede ser la propia sesión del monitor ni un login protegido.
    4. La sesion debe existir y estar activa.
    """
    _require_confirmation(payload)

    if not spid.isdigit() or len(spid) > 7:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El SPID debe ser un numero entero positivo.",
        )

    spid_int = int(spid)
    if spid_int < config.KILL_MIN_USER_SPID:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"El SPID {spid_int} corresponde a una sesion del sistema y no puede terminarse.",
        )

    # La clave del rate limit es la IP real de la conexion, no una cabecera
    # controlable por el cliente.
    _enforce_action_rate_limit("kill", request, config.KILL_RATE_LIMIT_PER_MINUTE)

    login_name: str | None = None
    try:
        # Conexion dedicada en modo autocommit: pyodbc abre una transaccion
        # implicita con la primera sentencia y SQL Server rechaza KILL dentro de
        # una transaccion de usuario (error 6115). En autocommit cada sentencia
        # se confirma sola, incluida la validacion previa.
        with _db_guard():
            with closing(get_db_connection(autocommit=True)) as conn:
                with conn.cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT
                            is_user_process,
                            login_name,
                            CASE WHEN session_id = @@SPID THEN 1 ELSE 0 END AS is_self
                        FROM sys.dm_exec_sessions
                        WHERE session_id = ?
                        """,
                        spid_int,
                    )
                    row = cursor.fetchone()
                    if row is None:
                        raise HTTPException(
                            status_code=status.HTTP_404_NOT_FOUND,
                            detail=f"La sesion {spid_int} no existe o ya termino.",
                        )
                    is_user_process = bool(row[0])
                    login_name = row[1]
                    is_self = bool(row[2])

                    if is_self:
                        raise HTTPException(
                            status_code=status.HTTP_403_FORBIDDEN,
                            detail="No se puede terminar la sesion que ejecuta el propio monitor.",
                        )
                    if not is_user_process:
                        raise HTTPException(
                            status_code=status.HTTP_403_FORBIDDEN,
                            detail=f"El SPID {spid_int} es una sesion interna y no puede terminarse.",
                        )
                    if str(login_name or "").lower() in config.KILL_PROTECTED_LOGINS:
                        raise HTTPException(
                            status_code=status.HTTP_403_FORBIDDEN,
                            detail="La sesion pertenece a una cuenta de servicio protegida.",
                        )

                    # KILL no admite parametros; el valor ya esta validado como entero en rango.
                    cursor.execute(f"KILL {spid_int}")

        logger.warning(
            "Sesion terminada por el operador. client=%s spid=%s login=%s",
            _client_id(request),
            spid_int,
            login_name,
        )
        return {"success": True, "spid": spid_int, "message": f"Sesion {spid_int} terminada."}
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise _handle_db_error("kill-process", exc) from exc


# --------------------------------------------------------------------------- #
# WebSocket: snapshots en vivo (opcional; el frontend usa polling por defecto)
# --------------------------------------------------------------------------- #
def _snapshot() -> dict[str, Any]:
    """Lee las DMV en una sola conexión y devuelve el snapshot combinado."""
    sql_cpu_percent: int | None = None
    with _db_guard():
        with closing(get_db_connection()) as conn:
            with conn.cursor() as cursor:
                cursor.execute(ACTIVE_PROCESSES_SQL)
                active = fetch_all(cursor)
                cursor.execute(BLOCKED_PROCESSES_SQL)
                blocked = fetch_all(cursor)
                cursor.execute(SERVER_STATS_SQL)
                stats = fetch_all(cursor)
                try:
                    cursor.execute(SQL_CPU_SQL)
                    cpu_rows = fetch_all(cursor)
                    if cpu_rows:
                        sql_cpu_percent = cpu_rows[0].get("sql_cpu_percent")
                except pyodbc.Error:
                    # La DMV de ring buffers es opcional.
                    pass
    return {
        "active": active,
        "blocked": blocked,
        "stats": stats[0] if stats else {},
        "sql_cpu_percent": sql_cpu_percent,
        "timestamp": time.time(),
    }


def _focus_from_active(row: dict[str, Any], kind: str) -> dict[str, Any]:
    """Resumen de un proceso para el inspector de la traza."""
    script = str(row.get("statement_text") or "")[:2000]
    return {
        "kind": kind,
        "spid": _to_int(row.get("session_id")) or 0,
        "user": row.get("login_name") or "—",
        "host": row.get("host_name") or "—",
        "program": row.get("program_name") or "—",
        "status": row.get("status") or "—",
        "command": row.get("command"),
        "database": row.get("database_name") or "—",
        "script": script,
        "waitType": None,
        "waitMs": None,
        "waiterSpid": None,
        "waiterUser": None,
        "waiterDatabase": None,
        "cpuMs": _to_int(row.get("cpu_time")) or 0,
        "elapsedMs": _to_int(row.get("elapsed_time_ms")) or 0,
        "reads": _to_int(row.get("reads")) or 0,
        "writes": _to_int(row.get("writes")) or 0,
        "logicalReads": _to_int(row.get("logical_reads")) or 0,
        "blockingSessionId": _to_int(row.get("blocking_session_id")) or 0,
    }


def _history_focus(
    active: list[dict[str, Any]],
    blocked: list[dict[str, Any]],
    mode: str = "auto",
) -> dict[str, Any] | None:
    """Elige el proceso que explica una muestra del histórico.

    `mode` permite obtener el foco de bloqueo y el de lentitud por separado,
    de modo que una misma muestra puede mostrar ambos eventos en el inspector.
    """
    if mode != "slow" and blocked:
        item = max(
            blocked, key=lambda row: _to_int(row.get("WaitTime_ms")) or 0
        )
        blocker_spid = _to_int(item.get("BlockingSpid")) or 0
        waiter_spid = _to_int(item.get("WaitingSpid")) or 0
        blocker = next(
            (
                row
                for row in active
                if (_to_int(row.get("session_id")) or 0) == blocker_spid
            ),
            None,
        )
        waiter = next(
            (
                row
                for row in active
                if (_to_int(row.get("session_id")) or 0) == waiter_spid
            ),
            None,
        )
        script = (blocker or {}).get("statement_text") or item.get("BlockingQuery") or ""
        return {
            "kind": "blocking",
            "spid": blocker_spid,
            "user": (blocker or {}).get("login_name") or item.get("BlockingUser") or "—",
            "host": (blocker or {}).get("host_name") or item.get("BlockingHost") or "—",
            "program": (blocker or {}).get("program_name")
            or item.get("BlockingProgram")
            or "—",
            "status": (blocker or {}).get("status")
            or item.get("BlockingSessionStatus")
            or "—",
            "command": (blocker or {}).get("command"),
            "database": item.get("DBName") or (blocker or {}).get("database_name") or "—",
            "script": str(script)[:2000],
            "waitType": item.get("wait_type"),
            "waitMs": _to_int(item.get("WaitTime_ms")) or 0,
            "waiterSpid": waiter_spid,
            "waiterUser": (waiter or {}).get("login_name") or "—",
            "waiterDatabase": (waiter or {}).get("database_name") or item.get("DBName"),
            "cpuMs": _to_int((blocker or {}).get("cpu_time")) or 0,
            "elapsedMs": _to_int((blocker or {}).get("elapsed_time_ms")) or 0,
            "reads": _to_int((blocker or {}).get("reads")) or 0,
            "writes": _to_int((blocker or {}).get("writes")) or 0,
            "logicalReads": _to_int((blocker or {}).get("logical_reads")) or 0,
            "blockingSessionId": 0,
        }

    if mode != "blocking":
        slow = [
            row
            for row in active
            if (_to_int(row.get("elapsed_time_ms")) or 0) > config.SLOW_QUERY_MS
        ]
        if slow:
            return _focus_from_active(
                max(slow, key=lambda row: _to_int(row.get("elapsed_time_ms")) or 0),
                "slow",
            )

        if mode == "auto":
            top = max(
                active, key=lambda row: _to_int(row.get("cpu_time")) or 0, default=None
            )
            if top:
                kind = "cpu" if (_to_int(top.get("cpu_time")) or 0) > 0 else "active"
                return _focus_from_active(top, kind)

    return None


def _build_history_sample(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Convierte un snapshot en una muestra compacta para las gráficas."""
    active = snapshot.get("active") or []
    blocked = snapshot.get("blocked") or []
    stats = snapshot.get("stats") or {}

    elapsed_values = [_to_int(row.get("elapsed_time_ms")) or 0 for row in active]
    max_elapsed = max(elapsed_values, default=0)
    slow = sum(1 for value in elapsed_values if value > config.SLOW_QUERY_MS)

    reads = _to_int(stats.get("total_physical_reads"))
    if reads is None:
        reads = sum(_to_int(row.get("reads")) or 0 for row in active)
    logical = _to_int(stats.get("total_logical_reads"))
    if logical is None:
        logical = sum(_to_int(row.get("logical_reads")) or 0 for row in active)
    writes = _to_int(stats.get("total_writes"))
    if writes is None:
        writes = sum(_to_int(row.get("writes")) or 0 for row in active)

    cpu = snapshot.get("sql_cpu_percent")
    if cpu is None:
        cpu = _to_int(stats.get("avg_cpu_ms")) or 0

    block_focus = _history_focus(active, blocked, mode="blocking")
    slow_focus = _history_focus(active, blocked, mode="slow")
    primary_focus = (
        block_focus
        or slow_focus
        or _history_focus(active, blocked, mode="auto")
    )

    return {
        "t": int(time.time() * 1000),
        "sessions": _to_int(stats.get("active_sessions")) or len(active),
        "blocked": _to_int(stats.get("blocked_sessions")) or len(blocked),
        "cpu": int(cpu or 0),
        "jobs": 0,
        "requests": _to_int(stats.get("active_requests")) or len(active),
        "elapsed": float(stats.get("avg_elapsed_ms") or 0),
        "reads": int(reads or 0),
        "logicalReads": int(logical or 0),
        "writes": int(writes or 0),
        "slow": slow,
        "maxElapsed": max_elapsed,
        "focus": primary_focus,
        "blockFocus": block_focus,
        "slowFocus": slow_focus,
    }


def _history_capture() -> dict[str, Any]:
    snapshot = _snapshot()
    event_log.record_snapshot(snapshot)
    return _build_history_sample(snapshot)


async def _history_loop() -> None:
    """Muestrea el motor para el histórico y el registro de eventos."""
    logger.info(
        "Muestreador activo: cada %ss (historico=%s, eventos=%s).",
        config.HISTORY_INTERVAL_SECONDS,
        "si" if config.HISTORY_ENABLED else "no",
        "si" if config.EVENT_LOG_ENABLED else "no",
    )
    last_error = 0.0
    while True:
        try:
            sample = await asyncio.to_thread(_history_capture)
            if config.HISTORY_ENABLED:
                with _HISTORY_LOCK:
                    _HISTORY.append(sample)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            now = time.monotonic()
            if now - last_error >= 60:
                logger.exception("No se pudo muestrear el histórico del motor.")
                last_error = now
        await asyncio.sleep(config.HISTORY_INTERVAL_SECONDS)


@app.websocket("/ws/monitor")
async def monitor_socket(websocket: WebSocket, interval: float = 5.0) -> None:
    """Empuja el snapshot combinado cada `interval` segundos.

    La API key se envía en el **primer mensaje** (`{"type":"auth","api_key":…}`)
    y no en el query string: los parámetros de URL acaban en logs y proxies.
    """
    await websocket.accept()

    if config.API_KEY:
        try:
            raw = await asyncio.wait_for(websocket.receive_text(), timeout=10.0)
            if len(raw) > 4096:
                await websocket.close(code=4401)
                return
            message = json.loads(raw)
        except Exception:  # noqa: BLE001 - timeout, cierre o JSON inválido
            await websocket.close(code=4401)
            return
        if (
            not isinstance(message, dict)
            or message.get("type") != "auth"
            or not isinstance(message.get("api_key"), str)
            or not _constant_time_equals(message["api_key"], config.API_KEY)
        ):
            await websocket.close(code=4401)
            return

    if not math.isfinite(interval):
        interval = 5.0
    safe_interval = min(max(interval, 1.0), 30.0)
    try:
        while True:
            payload = await asyncio.to_thread(_snapshot)
            await websocket.send_json(payload)
            await asyncio.sleep(safe_interval)
    except WebSocketDisconnect:
        logger.info("Cliente WebSocket desconectado.")
    except HTTPException:
        await websocket.close(code=1013)
    except Exception:  # noqa: BLE001
        logger.exception("Error en el canal WebSocket.")
        await websocket.close(code=1011)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host=config.API_HOST,
        port=config.API_PORT,
        reload=config.IS_DEVELOPMENT,
    )
