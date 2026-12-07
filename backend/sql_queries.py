"""
Catálogo de consultas de diagnóstico para SQL Server.

Las consultas siguen las recomendaciones de
`instrucciones-deepseek-sql-queries.md` y están pensadas para ejecutarse bajo
demanda desde el API. No modifican datos: solo leen DMV y msdb.

Notas:
- Las consultas de índices pueden ser costosas en servidores grandes; el
  backend las protege con DB_QUERY_TIMEOUT y DB_MAX_CONCURRENCY.
- Los scripts de CREATE INDEX son sugerencias: revísalos antes de ejecutarlos.
"""

from __future__ import annotations

# --------------------------------------------------------------------------- #
# Plan de ejecución bajo demanda para una sesión concreta
# --------------------------------------------------------------------------- #
PROCESS_PLAN_SQL = """
SELECT TOP 1
    qp.query_plan
FROM sys.dm_exec_requests AS r
OUTER APPLY sys.dm_exec_query_plan(r.plan_handle) AS qp
WHERE r.session_id = ?;
"""

# --------------------------------------------------------------------------- #
# B2 — Árbol completo de bloqueos (CTE recursivo)
# --------------------------------------------------------------------------- #
BLOCKING_TREE_SQL = """
WITH BlockingTree AS (
    SELECT
        r.session_id,
        r.blocking_session_id,
        r.wait_type,
        r.wait_time / 1000.0 AS wait_seconds,
        0 AS level,
        CAST(r.session_id AS varchar(500)) AS chain
    FROM sys.dm_exec_requests AS r
    WHERE r.blocking_session_id = 0
      AND r.session_id IN (
          SELECT DISTINCT blocking_session_id
          FROM sys.dm_exec_requests
          WHERE blocking_session_id <> 0
      )
    UNION ALL
    SELECT
        r.session_id,
        r.blocking_session_id,
        r.wait_type,
        r.wait_time / 1000.0 AS wait_seconds,
        t.level + 1,
        CAST(t.chain + ' -> ' + CAST(r.session_id AS varchar(20)) AS varchar(500))
    FROM sys.dm_exec_requests AS r
    INNER JOIN BlockingTree AS t
        ON r.blocking_session_id = t.session_id
)
SELECT
    session_id,
    blocking_session_id,
    level,
    chain,
    wait_type,
    wait_seconds
FROM BlockingTree
ORDER BY level, wait_seconds DESC
OPTION (MAXRECURSION 100);
"""

# --------------------------------------------------------------------------- #
# B4 — Top SQL por CPU con promedio por ejecución
# --------------------------------------------------------------------------- #
TOP_SQL_CPU_SQL = """
SELECT TOP 20
    qs.execution_count,
    qs.total_worker_time / 1000.0 AS total_cpu_ms,
    qs.total_worker_time / NULLIF(qs.execution_count, 0) / 1000.0 AS avg_cpu_ms,
    qs.total_elapsed_time / 1000.0 AS total_elapsed_ms,
    qs.total_logical_reads,
    qs.total_logical_reads / NULLIF(qs.execution_count, 0) AS avg_reads,
    qs.total_physical_reads,
    qs.creation_time AS plan_created,
    DB_NAME(qt.dbid) AS database_name,
    OBJECT_NAME(qt.objectid, qt.dbid) AS object_name,
    SUBSTRING(qt.text, 1, 500) AS sql_text
FROM sys.dm_exec_query_stats AS qs
CROSS APPLY sys.dm_exec_sql_text(qs.sql_handle) AS qt
ORDER BY qs.total_worker_time DESC;
"""

# --------------------------------------------------------------------------- #
# B5 — Top SQL por lecturas lógicas
# --------------------------------------------------------------------------- #
TOP_SQL_READS_SQL = """
SELECT TOP 20
    qs.execution_count,
    qs.total_logical_reads,
    qs.total_logical_reads / NULLIF(qs.execution_count, 0) AS avg_reads,
    qs.total_physical_reads,
    qs.total_worker_time / 1000.0 AS total_cpu_ms,
    DB_NAME(qt.dbid) AS database_name,
    SUBSTRING(qt.text, 1, 500) AS sql_text
FROM sys.dm_exec_query_stats AS qs
CROSS APPLY sys.dm_exec_sql_text(qs.sql_handle) AS qt
ORDER BY qs.total_logical_reads DESC;
"""

# --------------------------------------------------------------------------- #
# B6 — Top SQL por frecuencia de ejecución
# --------------------------------------------------------------------------- #
TOP_SQL_FREQUENCY_SQL = """
SELECT TOP 20
    qs.execution_count,
    qs.total_worker_time / NULLIF(qs.execution_count, 0) / 1000.0 AS avg_cpu_ms,
    qs.total_elapsed_time / NULLIF(qs.execution_count, 0) / 1000.0 AS avg_elapsed_ms,
    qs.total_logical_reads / NULLIF(qs.execution_count, 0) AS avg_reads,
    DB_NAME(qt.dbid) AS database_name,
    SUBSTRING(qt.text, 1, 500) AS sql_text
FROM sys.dm_exec_query_stats AS qs
CROSS APPLY sys.dm_exec_sql_text(qs.sql_handle) AS qt
ORDER BY qs.execution_count DESC;
"""

# --------------------------------------------------------------------------- #
# B7 — Wait types filtrados y con porcentaje
# --------------------------------------------------------------------------- #
WAIT_STATS_SQL = """
SELECT TOP 20
    wait_type,
    waiting_tasks_count,
    wait_time_ms / 1000.0 AS wait_total_seconds,
    max_wait_time_ms / 1000.0 AS max_wait_seconds,
    (wait_time_ms - signal_wait_time_ms) / 1000.0 AS resource_wait_seconds,
    signal_wait_time_ms / 1000.0 AS signal_wait_seconds,
    CAST(
        100.0 * wait_time_ms / NULLIF(SUM(wait_time_ms) OVER (), 0)
        AS DECIMAL(5, 2)
    ) AS pct_total
FROM sys.dm_os_wait_stats
WHERE wait_type NOT IN (
    'SLEEP_TASK', 'BROKER_TO_FLUSH', 'BROKER_TASK_STOP',
    'CLR_AUTO_EVENT', 'DISPATCHER_QUEUE_SEMAPHORE',
    'FT_IFTS_SCHEDULER_IDLE_WAIT', 'LAZYWRITER_SLEEP',
    'LOGMGR_QUEUE', 'ONDEMAND_TASK_QUEUE',
    'REQUEST_FOR_DEADLOCK_SEARCH', 'RESOURCE_QUEUE',
    'SERVER_IDLE_CHECK', 'SLEEP_DBSTARTUP', 'SLEEP_DBRECOVER',
    'SLEEP_MASTERDBREADY', 'SLEEP_MASTERMDREADY',
    'SLEEP_MASTERUPGRADED', 'SLEEP_MSDBSTARTUP',
    'SLEEP_TEMPDBSTARTUP', 'SNI_HTTP_ACCEPT',
    'SP_SERVER_DIAGNOSTICS_SLEEP', 'SQLTRACE_BUFFER_FLUSH',
    'SQLTRACE_INCREMENTAL_FLUSH_SLEEP', 'WAITFOR',
    'XE_DISPATCHER_WAIT', 'XE_TIMER_EVENT',
    'BROKER_EVENTHANDLER', 'CHECKPOINT_QUEUE',
    'WAIT_XTP_OFFLINE_CKPT_NEW_LOG'
)
ORDER BY wait_time_ms DESC;
"""

# --------------------------------------------------------------------------- #
# B8 — Jobs del Agente activos ahora
# --------------------------------------------------------------------------- #
ACTIVE_AGENT_JOBS_SQL = """
SELECT
    j.name AS job_name,
    ja.start_execution_date,
    DATEDIFF(SECOND, ja.start_execution_date, GETDATE()) AS duration_seconds,
    ja.last_executed_step_id,
    js.step_name AS current_step
FROM msdb.dbo.sysjobactivity AS ja
INNER JOIN msdb.dbo.sysjobs AS j ON ja.job_id = j.job_id
LEFT JOIN msdb.dbo.sysjobsteps AS js
    ON ja.job_id = js.job_id
   AND ja.last_executed_step_id = js.step_id
WHERE ja.start_execution_date IS NOT NULL
  AND ja.stop_execution_date IS NULL
  AND ja.session_id = (
      SELECT MAX(session_id) FROM msdb.dbo.sysjobactivity
  )
ORDER BY duration_seconds DESC;
"""

# --------------------------------------------------------------------------- #
# B9 — Historial reciente de jobs
# --------------------------------------------------------------------------- #
JOB_HISTORY_SQL = """
SELECT TOP 50
    j.name AS job_name,
    h.run_date,
    h.run_time,
    h.run_duration,
    CASE h.run_status
        WHEN 0 THEN 'Fallido'
        WHEN 1 THEN 'Exitoso'
        WHEN 2 THEN 'Reintentar'
        WHEN 3 THEN 'Cancelado'
        WHEN 4 THEN 'En progreso'
        ELSE 'Desconocido'
    END AS status,
    h.message
FROM msdb.dbo.sysjobhistory AS h
INNER JOIN msdb.dbo.sysjobs AS j ON h.job_id = j.job_id
WHERE h.step_id = 0
ORDER BY h.run_date DESC, h.run_time DESC;
"""

# --------------------------------------------------------------------------- #
# B10 — Índices faltantes con script sugerido
# --------------------------------------------------------------------------- #
MISSING_INDEXES_SQL = """
SELECT TOP 20
    DB_NAME(mid.database_id) AS database_name,
    OBJECT_NAME(mid.object_id, mid.database_id) AS table_name,
    migs.avg_total_user_cost * migs.avg_user_impact
        * (migs.user_seeks + migs.user_scans) AS impact,
    migs.user_seeks,
    migs.user_scans,
    migs.avg_user_impact,
    mid.equality_columns,
    mid.inequality_columns,
    mid.included_columns,
    'CREATE INDEX IX_' + OBJECT_NAME(mid.object_id, mid.database_id)
        + '_' + REPLACE(ISNULL(mid.equality_columns, '')
        + '_' + ISNULL(mid.inequality_columns, ''), ', ', '_')
        + ' ON ' + mid.statement
        + ' (' + ISNULL(mid.equality_columns, '')
        + CASE WHEN mid.inequality_columns IS NOT NULL
            THEN ', ' + mid.inequality_columns ELSE '' END + ')'
        + CASE WHEN mid.included_columns IS NOT NULL
            THEN ' INCLUDE (' + mid.included_columns + ')' ELSE '' END
        AS create_index_script
FROM sys.dm_db_missing_index_groups AS mig
INNER JOIN sys.dm_db_missing_index_group_stats AS migs
    ON mig.index_group_handle = migs.group_handle
INNER JOIN sys.dm_db_missing_index_details AS mid
    ON mig.index_handle = mid.index_handle
WHERE migs.avg_total_user_cost * migs.avg_user_impact
    * (migs.user_seeks + migs.user_scans) > 100
ORDER BY impact DESC;
"""

# --------------------------------------------------------------------------- #
# B11 — Fragmentación de índices de una tabla concreta
#
# `INDEX_FRAGMENTATION_SQL` recorre toda la base y puede tardar demasiado en
# servidores grandes; el endpoint usa la variante por tabla.
# --------------------------------------------------------------------------- #
INDEX_FRAGMENTATION_TABLE_SQL = """
SELECT TOP 50
    DB_NAME() AS database_name,
    OBJECT_SCHEMA_NAME(ips.object_id) AS schema_name,
    OBJECT_NAME(ips.object_id) AS table_name,
    i.name AS index_name,
    ips.index_type_desc,
    CAST(ips.avg_fragmentation_in_percent AS DECIMAL(5, 1)) AS fragmentation_pct,
    ips.page_count,
    CASE
        WHEN ips.avg_fragmentation_in_percent > 30 THEN 'REBUILD'
        WHEN ips.avg_fragmentation_in_percent > 10 THEN 'REORGANIZE'
        ELSE 'OK'
    END AS recommended_action
FROM sys.dm_db_index_physical_stats(DB_ID(), OBJECT_ID(?), NULL, NULL, 'LIMITED') AS ips
INNER JOIN sys.indexes AS i
    ON ips.object_id = i.object_id
   AND ips.index_id = i.index_id
WHERE ips.page_count > 100
  AND ips.avg_fragmentation_in_percent > 10
ORDER BY fragmentation_pct DESC;
"""

# --------------------------------------------------------------------------- #
# B11b — Fragmentación de toda la base actual (uso manual, costoso)
# --------------------------------------------------------------------------- #
INDEX_FRAGMENTATION_SQL = """
SELECT TOP 50
    DB_NAME() AS database_name,
    OBJECT_NAME(ips.object_id) AS table_name,
    i.name AS index_name,
    ips.index_type_desc,
    CAST(ips.avg_fragmentation_in_percent AS DECIMAL(5, 1)) AS fragmentation_pct,
    ips.page_count,
    CASE
        WHEN ips.avg_fragmentation_in_percent > 30 THEN 'REBUILD'
        WHEN ips.avg_fragmentation_in_percent > 10 THEN 'REORGANIZE'
        ELSE 'OK'
    END AS recommended_action
FROM sys.dm_db_index_physical_stats(DB_ID(), NULL, NULL, NULL, 'LIMITED') AS ips
INNER JOIN sys.indexes AS i
    ON ips.object_id = i.object_id
   AND ips.index_id = i.index_id
WHERE ips.page_count > 100
  AND ips.avg_fragmentation_in_percent > 10
ORDER BY fragmentation_pct DESC;
"""

# --------------------------------------------------------------------------- #
# B12 — Stored Procedures más costosos
# --------------------------------------------------------------------------- #
TOP_PROCEDURES_SQL = """
SELECT TOP 20
    OBJECT_NAME(ps.object_id, ps.database_id) AS procedure_name,
    DB_NAME(ps.database_id) AS database_name,
    ps.execution_count,
    ps.total_worker_time / 1000.0 AS total_cpu_ms,
    ps.total_worker_time / NULLIF(ps.execution_count, 0) / 1000.0 AS avg_cpu_ms,
    ps.total_elapsed_time / NULLIF(ps.execution_count, 0) / 1000.0 AS avg_elapsed_ms,
    ps.total_logical_reads / NULLIF(ps.execution_count, 0) AS avg_reads,
    ps.cached_time AS cached_since
FROM sys.dm_exec_procedure_stats AS ps
ORDER BY ps.total_worker_time DESC;
"""

# --------------------------------------------------------------------------- #
# B13 — Tablas con más tráfico de lectura/escritura
# --------------------------------------------------------------------------- #
TABLE_IO_SQL = """
SELECT TOP 20
    DB_NAME() AS database_name,
    OBJECT_NAME(ios.object_id) AS table_name,
    ios.leaf_insert_count AS inserts,
    ios.leaf_update_count AS updates,
    ios.leaf_delete_count AS deletes,
    ios.range_scan_count AS scans,
    ios.singleton_lookup_count AS lookups,
    (ios.leaf_insert_count + ios.leaf_update_count + ios.leaf_delete_count)
        AS total_writes,
    (ios.range_scan_count + ios.singleton_lookup_count) AS total_reads
FROM sys.dm_db_index_operational_stats(DB_ID(), NULL, NULL, NULL) AS ios
INNER JOIN sys.objects AS o ON ios.object_id = o.object_id
WHERE o.type = 'U'
ORDER BY
    (ios.range_scan_count + ios.singleton_lookup_count)
    + (ios.leaf_insert_count + ios.leaf_update_count + ios.leaf_delete_count) DESC;
"""
