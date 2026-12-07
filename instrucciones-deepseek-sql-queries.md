# Instrucciones para DeepSeek — Mejora de Queries SQL Server en el Proyecto SQL Monitor

## Contexto del proyecto

Estás trabajando en un proyecto de monitoreo de SQL Server desarrollado en **ReactJS + Python (FastAPI)**. El objetivo del proyecto es detectar en tiempo real **qué está poniendo lento el servidor**, qué procesos bloquean a otros, qué consultas consumen más recursos, y dar visibilidad clara al equipo técnico para actuar.

Ya existe un archivo de especificación técnica llamado `dpa-analisis-mejora-sqlmonitor.md` que contiene:
- Arquitectura completa del proyecto (frontend + backend)
- Queries SQL actuales organizados en 6 grupos (Sección 7)
- Componentes gráficos en Recharts (Sección 12)
- Sistema de alertas con react-hot-toast y SweetAlert2
- Estructura de carpetas y flujo de datos WebSocket

---

## Tu tarea

Revisa los queries SQL actuales del proyecto (descritos más abajo en la **Sección A**) y compáralos con los nuevos queries propuestos en la **Sección B**. Para cada grupo debes:

1. **Validar** si el query actual ya cubre bien el caso de uso
2. **Reemplazarlo** si el nuevo query es más completo o preciso
3. **Combinarlo** si ambos aportan información complementaria útil
4. **Mantenerlo** si el actual ya es suficiente y el nuevo no agrega valor real
5. **Agregar el nuevo** si cubre un caso de uso que el proyecto actualmente no tiene

El criterio principal es: **¿este query ayuda a detectar exactamente por qué la base de datos va lenta o está bloqueada?**

---

## Sección A — Queries SQL actuales del proyecto

> Estos están en el backend Python, en el archivo `routers/sql_queries.py` o similar, y se ejecutan via `pyodbc` cada N segundos según el tipo de dato.

### A1 — Sesiones activas (query actual)
```sql
SELECT r.session_id,
       DATEDIFF(SECOND, r.start_time, GETDATE()) AS duracion_seg,
       r.wait_type,
       r.blocking_session_id,
       r.cpu_time,
       r.logical_reads,
       DB_NAME(r.database_id) AS base_datos,
       s.login_name,
       s.host_name,
       s.program_name,
       SUBSTRING(t.text, 1, 500) AS sql_preview
FROM sys.dm_exec_requests r
JOIN sys.dm_exec_sessions s ON r.session_id = s.session_id
CROSS APPLY sys.dm_exec_sql_text(r.sql_handle) t
WHERE r.session_id != @@SPID AND s.is_user_process = 1
ORDER BY duracion_seg DESC;
```

### A2 — Cadena de bloqueos (query actual)
```sql
SELECT bloqueante.session_id AS sesion_bloqueante,
       bloqueado.session_id  AS sesion_bloqueada,
       DATEDIFF(SECOND, bloqueado.start_time, GETDATE()) AS seg_bloqueado,
       s_bloqueante.login_name,
       s_bloqueado.login_name,
       SUBSTRING(t_bloqueante.text, 1, 300) AS sql_bloqueante,
       SUBSTRING(t_bloqueado.text,  1, 300) AS sql_bloqueado
FROM sys.dm_exec_requests bloqueado
JOIN sys.dm_exec_requests bloqueante
    ON bloqueado.blocking_session_id = bloqueante.session_id
CROSS APPLY sys.dm_exec_sql_text(bloqueante.sql_handle) t_bloqueante
CROSS APPLY sys.dm_exec_sql_text(bloqueado.sql_handle)  t_bloqueado
JOIN sys.dm_exec_sessions s_bloqueante ON bloqueante.session_id = s_bloqueante.session_id
JOIN sys.dm_exec_sessions s_bloqueado  ON bloqueado.session_id  = s_bloqueado.session_id;
```

### A3 — Wait types (query actual)
```sql
SELECT TOP 10 wait_type,
       waiting_tasks_count,
       wait_time_ms,
       max_wait_time_ms,
       signal_wait_time_ms
FROM sys.dm_os_wait_stats
ORDER BY wait_time_ms DESC;
```

### A4 — Top SQL por CPU histórico (query actual)
```sql
SELECT TOP 10
    qs.total_worker_time / 1000 AS total_cpu_ms,
    qs.execution_count,
    qs.total_logical_reads,
    DB_NAME(qt.dbid) AS base_datos,
    SUBSTRING(qt.text, 1, 300) AS sql_texto
FROM sys.dm_exec_query_stats qs
CROSS APPLY sys.dm_exec_sql_text(qs.sql_handle) qt
ORDER BY total_worker_time DESC;
```

### A5 — Info del servidor (query actual)
```sql
SELECT cpu_count,
       physical_memory_kb / 1024 AS ram_mb,
       sqlserver_start_time
FROM sys.dm_os_sys_info;
```

### A6 — Info de bases de datos (query actual)
```sql
SELECT name AS base_datos,
       state_desc,
       recovery_model_desc,
       log_reuse_wait_desc,
       is_read_only
FROM sys.databases
WHERE database_id > 4;
```

---

## Sección B — Nuevos queries propuestos

Estos queries fueron analizados y validados para detectar con mayor precisión los problemas de rendimiento:

### B1 — Bloqueos con wait_type y wait_time (nuevo / complemento de A2)
```sql
SELECT
    bloqueador.session_id        AS sesion_bloqueadora,
    bloqueado.session_id         AS sesion_bloqueada,
    bloqueado.wait_type,
    bloqueado.wait_time / 1000.0 AS espera_seg,
    bloqueado.status,
    DB_NAME(bloqueado.database_id) AS base_datos,
    SUBSTRING(t_bloqueador.text, 1, 400) AS sql_bloqueador,
    SUBSTRING(t_bloqueado.text,  1, 400) AS sql_bloqueado,
    s.login_name,
    s.host_name,
    s.program_name
FROM sys.dm_exec_requests bloqueado
JOIN sys.dm_exec_requests bloqueador
    ON bloqueado.blocking_session_id = bloqueador.session_id
JOIN sys.dm_exec_sessions s
    ON bloqueado.session_id = s.session_id
CROSS APPLY sys.dm_exec_sql_text(bloqueador.sql_handle) t_bloqueador
CROSS APPLY sys.dm_exec_sql_text(bloqueado.sql_handle)  t_bloqueado;
```
> **Diferencia vs A2**: agrega `wait_type`, `wait_time`, `status`, `host_name`, `program_name` y `database_id`. Más información diagnóstica por bloqueo.

---

### B2 — Árbol completo de bloqueos con CTE recursivo (nuevo — no existe en proyecto)
```sql
WITH BloqueosCTE AS (
    SELECT
        session_id,
        blocking_session_id,
        wait_type,
        wait_time / 1000 AS espera_seg,
        0 AS nivel,
        CAST(session_id AS VARCHAR(500)) AS cadena
    FROM sys.dm_exec_requests
    WHERE blocking_session_id = 0
      AND session_id IN (
          SELECT blocking_session_id FROM sys.dm_exec_requests
          WHERE blocking_session_id != 0
      )
    UNION ALL
    SELECT
        r.session_id,
        r.blocking_session_id,
        r.wait_type,
        r.wait_time / 1000,
        c.nivel + 1,
        CAST(c.cadena + ' → ' + CAST(r.session_id AS VARCHAR) AS VARCHAR(500))
    FROM sys.dm_exec_requests r
    JOIN BloqueosCTE c ON r.blocking_session_id = c.session_id
)
SELECT nivel, cadena, wait_type, espera_seg
FROM BloqueosCTE
ORDER BY nivel, espera_seg DESC;
```
> **Caso de uso nuevo**: visualiza la cadena completa de bloqueos en cascada (sesión 10 bloquea a 15, que bloquea a 22, etc.). Esencial para el frontend en la vista de bloqueos.

---

### B3 — Consultas lentas activas con plan de ejecución (mejora de A1)
```sql
SELECT TOP 20
    r.session_id,
    r.status,
    r.command,
    DATEDIFF(SECOND, r.start_time, GETDATE())   AS duracion_seg,
    r.cpu_time / 1000                            AS cpu_seg,
    r.logical_reads,
    r.writes,
    r.granted_query_memory * 8 / 1024           AS memoria_mb,
    r.wait_type,
    r.wait_time / 1000                          AS wait_seg,
    DB_NAME(r.database_id)                      AS base_datos,
    s.login_name,
    s.host_name,
    s.program_name,
    SUBSTRING(t.text, 1, 500)                   AS sql_texto,
    qp.query_plan
FROM sys.dm_exec_requests r
JOIN sys.dm_exec_sessions s ON r.session_id = s.session_id
CROSS APPLY sys.dm_exec_sql_text(r.sql_handle) t
CROSS APPLY sys.dm_exec_query_plan(r.plan_handle) qp
WHERE r.session_id != @@SPID
  AND s.is_user_process = 1
ORDER BY duracion_seg DESC;
```
> **Diferencia vs A1**: agrega `status`, `command`, `cpu_seg`, `writes`, `memoria_mb`, `wait_seg` y el `query_plan` XML. Permite mostrar el plan de ejecución en el frontend.

---

### B4 — Top SQL por CPU con promedio por ejecución (mejora de A4)
```sql
SELECT TOP 20
    qs.execution_count,
    qs.total_worker_time / 1000          AS total_cpu_ms,
    qs.total_worker_time / qs.execution_count / 1000 AS avg_cpu_ms,
    qs.total_elapsed_time / 1000         AS total_elapsed_ms,
    qs.total_logical_reads,
    qs.total_logical_reads / qs.execution_count AS avg_reads,
    qs.total_physical_reads,
    qs.creation_time                     AS plan_creado,
    DB_NAME(qt.dbid)                     AS base_datos,
    OBJECT_NAME(qt.objectid, qt.dbid)   AS objeto,
    SUBSTRING(qt.text, 1, 500)           AS sql_texto
FROM sys.dm_exec_query_stats qs
CROSS APPLY sys.dm_exec_sql_text(qs.sql_handle) qt
ORDER BY total_worker_time DESC;
```
> **Diferencia vs A4**: agrega `avg_cpu_ms`, `avg_reads`, `total_physical_reads`, `plan_creado` y `objeto` (nombre del SP/función). Permite saber si una consulta es costosa en total o por cada ejecución.

---

### B5 — Top SQL por lecturas lógicas (nuevo — no existe en proyecto)
```sql
SELECT TOP 20
    qs.execution_count,
    qs.total_logical_reads,
    qs.total_logical_reads / qs.execution_count AS avg_reads,
    qs.total_physical_reads,
    qs.total_worker_time / 1000          AS total_cpu_ms,
    DB_NAME(qt.dbid)                     AS base_datos,
    SUBSTRING(qt.text, 1, 500)           AS sql_texto
FROM sys.dm_exec_query_stats qs
CROSS APPLY sys.dm_exec_sql_text(qs.sql_handle) qt
ORDER BY total_logical_reads DESC;
```
> **Caso de uso nuevo**: identifica qué consultas generan más I/O en disco. Crítico cuando el wait type dominante es `PAGEIOLATCH_*`.

---

### B6 — Top SQL por frecuencia de ejecución (nuevo — no existe en proyecto)
```sql
SELECT TOP 20
    qs.execution_count,
    qs.total_worker_time / qs.execution_count / 1000 AS avg_cpu_ms,
    qs.total_elapsed_time / qs.execution_count / 1000 AS avg_elapsed_ms,
    qs.total_logical_reads / qs.execution_count       AS avg_reads,
    DB_NAME(qt.dbid)                                  AS base_datos,
    SUBSTRING(qt.text, 1, 500)                        AS sql_texto
FROM sys.dm_exec_query_stats qs
CROSS APPLY sys.dm_exec_sql_text(qs.sql_handle) qt
ORDER BY execution_count DESC;
```
> **Caso de uso nuevo**: una consulta barata que se ejecuta 50.000 veces/hora puede ser peor que una costosa que corre 10 veces. Este query lo detecta.

---

### B7 — Wait types con filtro de waits de sistema y porcentaje (mejora de A3)
```sql
SELECT TOP 20
    wait_type,
    waiting_tasks_count,
    wait_time_ms / 1000.0                AS wait_total_seg,
    max_wait_time_ms / 1000.0            AS max_wait_seg,
    (wait_time_ms - signal_wait_time_ms) / 1000.0 AS resource_wait_seg,
    signal_wait_time_ms / 1000.0         AS signal_wait_seg,
    CAST(100.0 * wait_time_ms / SUM(wait_time_ms) OVER() AS DECIMAL(5,2)) AS pct_total
FROM sys.dm_os_wait_stats
WHERE wait_type NOT IN (
    'SLEEP_TASK','BROKER_TO_FLUSH','BROKER_TASK_STOP',
    'CLR_AUTO_EVENT','DISPATCHER_QUEUE_SEMAPHORE',
    'FT_IFTS_SCHEDULER_IDLE_WAIT','LAZYWRITER_SLEEP',
    'LOGMGR_QUEUE','ONDEMAND_TASK_QUEUE',
    'REQUEST_FOR_DEADLOCK_SEARCH','RESOURCE_QUEUE',
    'SERVER_IDLE_CHECK','SLEEP_DBSTARTUP','SLEEP_DBRECOVER',
    'SLEEP_MASTERDBREADY','SLEEP_MASTERMDREADY',
    'SLEEP_MASTERUPGRADED','SLEEP_MSDBSTARTUP',
    'SLEEP_TEMPDBSTARTUP','SNI_HTTP_ACCEPT',
    'SP_SERVER_DIAGNOSTICS_SLEEP','SQLTRACE_BUFFER_FLUSH',
    'SQLTRACE_INCREMENTAL_FLUSH_SLEEP','WAITFOR',
    'XE_DISPATCHER_WAIT','XE_TIMER_EVENT',
    'BROKER_EVENTHANDLER','CHECKPOINT_QUEUE',
    'WAIT_XTP_OFFLINE_CKPT_NEW_LOG'
)
ORDER BY wait_time_ms DESC;
```
> **Diferencia vs A3**: filtra los waits de fondo del sistema (inofensivos), agrega `resource_wait_seg` vs `signal_wait_seg` para distinguir espera de recurso vs espera de CPU, y el `pct_total` para saber el peso relativo de cada wait.

---

### B8 — Jobs del Agente SQL activos ahora (nuevo — no existe en proyecto)
```sql
SELECT
    j.name                              AS job_nombre,
    ja.start_execution_date,
    DATEDIFF(SECOND, ja.start_execution_date, GETDATE()) AS duracion_seg,
    ja.last_executed_step_id,
    js.step_name                        AS paso_actual
FROM msdb.dbo.sysjobactivity ja
JOIN msdb.dbo.sysjobs j ON ja.job_id = j.job_id
LEFT JOIN msdb.dbo.sysjobsteps js
    ON ja.job_id = js.job_id AND ja.last_executed_step_id = js.step_id
WHERE ja.start_execution_date IS NOT NULL
  AND ja.stop_execution_date IS NULL
  AND ja.session_id = (SELECT MAX(session_id) FROM msdb.dbo.syssessions);
```
> **Caso de uso nuevo**: un Job del Agente SQL corriendo simultáneo a la carga de usuarios puede saturar el servidor. Este query detecta cuáles están corriendo ahora.

---

### B9 — Historial de jobs con estado (nuevo — no existe en proyecto)
```sql
SELECT TOP 50
    j.name                              AS job_nombre,
    h.run_date,
    h.run_time,
    h.run_duration,
    CASE h.run_status
        WHEN 0 THEN 'Fallido'
        WHEN 1 THEN 'Exitoso'
        WHEN 2 THEN 'Reintentar'
        WHEN 3 THEN 'Cancelado'
        WHEN 4 THEN 'En progreso'
    END AS estado,
    h.message
FROM msdb.dbo.sysjobhistory h
JOIN msdb.dbo.sysjobs j ON h.job_id = j.job_id
WHERE h.step_id = 0
ORDER BY h.run_date DESC, h.run_time DESC;
```

---

### B10 — Índices faltantes con script de creación (nuevo — no existe en proyecto)
```sql
SELECT TOP 20
    DB_NAME(mid.database_id)            AS base_datos,
    OBJECT_NAME(mid.object_id, mid.database_id) AS tabla,
    migs.avg_total_user_cost * migs.avg_user_impact
        * (migs.user_seeks + migs.user_scans) AS impacto,
    migs.user_seeks,
    migs.user_scans,
    migs.avg_user_impact,
    mid.equality_columns,
    mid.inequality_columns,
    mid.included_columns,
    'CREATE INDEX IX_' + OBJECT_NAME(mid.object_id, mid.database_id)
        + '_' + REPLACE(ISNULL(mid.equality_columns,'')
        + '_' + ISNULL(mid.inequality_columns,''), ', ', '_')
        + ' ON ' + mid.statement
        + ' (' + ISNULL(mid.equality_columns,'')
        + CASE WHEN mid.inequality_columns IS NOT NULL
            THEN ', ' + mid.inequality_columns ELSE '' END + ')'
        + CASE WHEN mid.included_columns IS NOT NULL
            THEN ' INCLUDE (' + mid.included_columns + ')' ELSE '' END
        AS script_crear_indice
FROM sys.dm_db_missing_index_groups mig
JOIN sys.dm_db_missing_index_group_stats migs
    ON mig.index_group_handle = migs.group_handle
JOIN sys.dm_db_missing_index_details mid
    ON mig.index_handle = mid.index_handle
WHERE migs.avg_total_user_cost * migs.avg_user_impact
    * (migs.user_seeks + migs.user_scans) > 100
ORDER BY impacto DESC;
```
> **Caso de uso nuevo**: SQL Server detecta automáticamente cuando una consulta se beneficiaría de un índice que no existe. Este query expone esos índices ordenados por impacto estimado, con el script SQL listo para ejecutar.

---

### B11 — Fragmentación de índices existentes (nuevo — no existe en proyecto)
```sql
SELECT
    DB_NAME()                           AS base_datos,
    OBJECT_NAME(ips.object_id)         AS tabla,
    i.name                              AS indice,
    ips.index_type_desc,
    CAST(ips.avg_fragmentation_in_percent AS DECIMAL(5,1)) AS fragmentacion_pct,
    ips.page_count,
    CASE
        WHEN ips.avg_fragmentation_in_percent > 30 THEN 'REBUILD'
        WHEN ips.avg_fragmentation_in_percent > 10 THEN 'REORGANIZE'
        ELSE 'OK'
    END AS accion_recomendada
FROM sys.dm_db_index_physical_stats(DB_ID(), NULL, NULL, NULL, 'LIMITED') ips
JOIN sys.indexes i
    ON ips.object_id = i.object_id AND ips.index_id = i.index_id
WHERE ips.page_count > 100
  AND ips.avg_fragmentation_in_percent > 10
ORDER BY fragmentacion_pct DESC;
```
> **Caso de uso nuevo**: índices fragmentados hacen más lentas las lecturas. Este query indica cuáles hacer REBUILD o REORGANIZE.

---

### B12 — Stored Procedures más costosos (nuevo — no existe en proyecto)
```sql
SELECT TOP 20
    OBJECT_NAME(ps.object_id)          AS procedimiento,
    DB_NAME(qt.dbid)                    AS base_datos,
    ps.execution_count,
    ps.total_worker_time / 1000         AS total_cpu_ms,
    ps.total_worker_time / ps.execution_count / 1000 AS avg_cpu_ms,
    ps.total_elapsed_time / ps.execution_count / 1000 AS avg_elapsed_ms,
    ps.total_logical_reads / ps.execution_count AS avg_reads,
    ps.cached_time                      AS plan_en_cache_desde
FROM sys.dm_exec_procedure_stats ps
CROSS APPLY sys.dm_exec_sql_text(ps.sql_handle) qt
ORDER BY total_worker_time DESC;
```
> **Caso de uso nuevo**: diferencia de los queries ad-hoc, aquí se ven específicamente los Stored Procedures. Útil cuando el proyecto G&J Ferreterías usa SPs para facturación, contabilidad, etc.

---

### B13 — Tablas más accedidas por I/O (nuevo — no existe en proyecto)
```sql
SELECT TOP 20
    OBJECT_NAME(ios.object_id)         AS tabla,
    ios.leaf_insert_count              AS inserts,
    ios.leaf_update_count              AS updates,
    ios.leaf_delete_count              AS deletes,
    ios.range_scan_count               AS scans,
    ios.singleton_lookup_count         AS lookups,
    (ios.leaf_insert_count + ios.leaf_update_count
     + ios.leaf_delete_count)          AS total_escrituras,
    (ios.range_scan_count + ios.singleton_lookup_count) AS total_lecturas
FROM sys.dm_db_index_operational_stats(DB_ID(), NULL, NULL, NULL) ios
JOIN sys.objects o ON ios.object_id = o.object_id
WHERE o.type = 'U'
ORDER BY total_lecturas + total_escrituras DESC;
```
> **Caso de uso nuevo**: identifica qué tablas concentran el mayor tráfico de lectura y escritura. Ayuda a priorizar qué tablas optimizar o revisar primero.

---

## Sección C — Tabla de decisión para DeepSeek

Usa esta tabla como guía para decidir qué hacer con cada query:

| Query nuevo | Query actual que reemplaza/complementa | Acción sugerida |
|-------------|---------------------------------------|-----------------|
| B1 | A2 | **Combinar**: B1 tiene más campos diagnósticos; unificar ambos en un solo query enriquecido |
| B2 | _(ninguno)_ | **Agregar**: árbol CTE recursivo de bloqueos, nuevo endpoint `/api/bloqueos/arbol` |
| B3 | A1 | **Reemplazar**: B3 tiene todos los campos de A1 más `status`, `command`, `memoria_mb`, `query_plan` |
| B4 | A4 | **Reemplazar**: B4 tiene todos los campos de A4 más `avg_cpu_ms`, `avg_reads`, `plan_creado`, `objeto` |
| B5 | _(ninguno)_ | **Agregar**: nuevo endpoint `/api/top-sql/por-lecturas` |
| B6 | _(ninguno)_ | **Agregar**: nuevo endpoint `/api/top-sql/por-frecuencia` |
| B7 | A3 | **Reemplazar**: B7 filtra waits de sistema, agrega `pct_total` y `resource_wait_seg` |
| B8 | _(ninguno)_ | **Agregar**: nuevo endpoint `/api/jobs/activos` |
| B9 | _(ninguno)_ | **Agregar**: nuevo endpoint `/api/jobs/historial` |
| B10 | _(ninguno)_ | **Agregar**: nuevo endpoint `/api/indices/faltantes` |
| B11 | _(ninguno)_ | **Agregar**: nuevo endpoint `/api/indices/fragmentacion` |
| B12 | _(ninguno)_ | **Agregar**: nuevo endpoint `/api/top-sp` (Stored Procedures) |
| B13 | _(ninguno)_ | **Agregar**: nuevo endpoint `/api/tablas/acceso` |

---

## Sección D — Frecuencia de polling sugerida por endpoint

| Endpoint | Frecuencia | Justificación |
|----------|-----------|---------------|
| `/api/sesiones-activas` | cada 5s | Tiempo real, cambia constantemente |
| `/api/bloqueos` | cada 3s | Crítico, debe detectarse rápido |
| `/api/bloqueos/arbol` | cada 3s | Mismo flujo de bloqueos |
| `/api/waits` | cada 10s | Acumulativo, cambia más lento |
| `/api/top-sql/cpu` | cada 30s | Histórico, no varía en segundos |
| `/api/top-sql/por-lecturas` | cada 30s | Histórico |
| `/api/top-sql/por-frecuencia` | cada 30s | Histórico |
| `/api/top-sp` | cada 60s | Histórico de SPs |
| `/api/jobs/activos` | cada 10s | Puede cambiar en minutos |
| `/api/jobs/historial` | cada 60s | Solo cambia al terminar un job |
| `/api/indices/faltantes` | cada 5min | Cambia poco, es costoso de calcular |
| `/api/indices/fragmentacion` | cada 5min | Costoso — usa `dm_db_index_physical_stats` |
| `/api/tablas/acceso` | cada 60s | Acumulativo desde el último restart |

---

## Sección E — Notas técnicas para la implementación en Python (FastAPI)

```python
# Ejemplo de cómo agregar un nuevo endpoint en el backend

@router.get("/api/bloqueos/arbol")
async def get_arbol_bloqueos():
    """
    Retorna el árbol completo de bloqueos en cascada usando CTE recursivo.
    Se llama cada 3 segundos desde el frontend via polling o WebSocket.
    """
    query = """
    WITH BloqueosCTE AS (
        -- ... (query B2 completo aquí)
    )
    SELECT nivel, cadena, wait_type, espera_seg
    FROM BloqueosCTE ORDER BY nivel, espera_seg DESC
    """
    try:
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(query)
            rows = cursor.fetchall()
            columns = [col[0] for col in cursor.description]
            return {"data": [dict(zip(columns, row)) for row in rows]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# NOTA: Para los endpoints de índices (B10, B11), ejecutarlos en un
# thread separado o con asyncio.to_thread() porque dm_db_index_physical_stats
# puede tardar varios segundos en servidores grandes.

# Ejemplo:
@router.get("/api/indices/fragmentacion")
async def get_fragmentacion_indices():
    return await asyncio.to_thread(_ejecutar_query_fragmentacion)
```

---

## Sección F — Nuevas vistas sugeridas en el frontend (React)

Con los nuevos endpoints disponibles, se pueden agregar estas secciones:

### F1 — Pestaña "Jobs" (nueva)
- Tabla live de jobs corriendo ahora con duración en segundos
- Historial de las últimas 50 ejecuciones con estado (Exitoso / Fallido)
- Badge rojo cuando un job lleva más de X minutos corriendo

### F2 — Pestaña "Índices" (nueva)
- Tabla de índices faltantes ordenados por impacto, con botón para copiar el script SQL
- Tabla de índices fragmentados con semáforo (verde OK / amarillo REORGANIZE / rojo REBUILD)

### F3 — Árbol de bloqueos visual (mejora de vista existente)
- En lugar de solo la tabla de bloqueos, mostrar el árbol como un diagrama de nodos
- Usar `react-flow` o simplemente indentación visual con niveles
- Mostrar: `Sesión 10 → bloquea → Sesión 15 → bloquea → Sesión 22`

### F4 — Sección "Top SQL" con 3 sub-tabs (mejora)
- Tab 1: Por CPU total
- Tab 2: Por lecturas lógicas (I/O)
- Tab 3: Por frecuencia de ejecución

---

## Resumen de lo que se espera de DeepSeek

1. Leer el archivo `dpa-analisis-mejora-sqlmonitor.md` existente
2. Localizar la **Sección 7** (queries SQL actuales) y los endpoints en el backend
3. Aplicar la tabla de decisión de la **Sección C** de este archivo
4. Actualizar los queries A1, A3, A4 con sus versiones mejoradas (B3, B7, B4)
5. Combinar A2 con B1 en un query unificado de bloqueos
6. Agregar los endpoints nuevos: B2, B5, B6, B8, B9, B10, B11, B12, B13
7. Actualizar la **Sección 7** del markdown con todos los queries finales
8. Proponer qué componentes del frontend modificar o agregar según la **Sección F**

---

*Archivo generado el 06-12-2026 como instrucción para el agente DeepSeek. Proyecto: SQL Monitor — G&J Ferreterías.*
