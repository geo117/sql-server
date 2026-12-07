# Backend — SQL Monitor API

API REST (más un canal WebSocket) para monitorear SQL Server en tiempo real
usando DMV. Construida con **FastAPI** y `pyodbc`. La configuración se valida al
arrancar para que una combinación insegura no llegue a aceptar tráfico.

## Requisitos

- Python 3.10+
- El driver ODBC **ODBC Driver 17 for SQL Server** (o el que configures en `DB_DRIVER`).
- Un login con permiso `VIEW SERVER STATE` (y `ALTER ANY CONNECTION` si vas a usar KILL).
- Acceso de lectura a `msdb` para los jobs del Agente (opcional: sin él
  `/api/jobs` responde `available: false` y el resto sigue funcionando).

## Diagnóstico de conexión

El script `check_connection.py` valida la conexión usando exactamente el
`backend/.env`, sin imprimir la contraseña ni ejecutar acciones destructivas:

```bash
cd backend
python check_connection.py
python check_connection.py --timeout 8
python check_connection.py --json
```

Comprueba, en este orden:

1. Configuración válida de `config.py` (autenticación, CORS, límites).
2. Driver ODBC instalado.
3. TCP hasta `DB_SERVER:1433` (o el puerto indicado).
4. Login ODBC y tiempo real de conexión.
5. `SELECT` de metadatos, acceso a `sys.dm_exec_sessions`, permisos
   `VIEW SERVER STATE` / `ALTER ANY CONNECTION` y lectura de `msdb.dbo.sysjobs`.

Códigos de salida: `0` correcto, `1` configuración, `2` driver, `3` red,
`4` autenticación, `5` permisos, `6` otra consulta.

Si el script responde bien pero la SPA sigue mostrando «Sin conexión», el
problema está entre el navegador y el API: revisa que el backend esté
escuchando en el puerto esperado, que la URL de **Ajustes** sea la correcta y
que `sessionStorage` no conserve una URL o API key antiguas. El botón
**Restaurar valores por defecto** de Ajustes limpia esa configuración.

## Puesta en marcha

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate            # Windows
pip install -r requirements.txt

copy .env.example .env            # Windows
# edita .env con tus datos reales

python main.py                    # http://127.0.0.1:8000
# o: uvicorn main:app --host 127.0.0.1 --port 8000
```

Variables de entorno: ver `backend/.env.example` o la tabla del README raíz.

## Endpoints

| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/api/health` | Estado del API y de la conexión a la base de datos. |
| `GET` | `/api/active-processes` | Procesos de usuario activos (CPU, lecturas, duración, SQL). |
| `GET` | `/api/process-plan/{spid}` | Plan de ejecución bajo demanda de una sesión. |
| `GET` | `/api/blocked-processes` | Bloqueos activos con el T-SQL del proceso bloqueador. |
| `GET` | `/api/server-stats` | Resumen de CPU, sesiones, bloqueos e info del servidor. |
| `GET` | `/api/history` | Muestras recientes del motor para las gráficas de tendencia. |
| `GET` | `/api/jobs` | Todos los jobs del Agente con estado, bloqueo, BD y T-SQL en curso. |
| `POST` | `/api/jobs/stop` | Detiene un job. Cuerpo `{"job_name": "...", "confirm": true}`. |
| `POST` | `/api/kill-process/{spid}` | Termina una sesión. Cuerpo `{"confirm": true}`. |
| `WS` | `/ws/monitor?interval=5` | Snapshot combinado en vivo. |

### Consultas de diagnóstico

El catálogo `sql_queries.py` añade consultas recomendadas para localizar la causa de la lentitud. Todas usan `_db_guard`, timeout de consulta y rate limit:

| Ruta | Consulta |
|---|---|
| `GET /api/bloqueos/arbol` | Árbol recursivo de bloqueos (CTE). |
| `GET /api/top-sql/cpu` | Top SQL por CPU y media por ejecución. |
| `GET /api/top-sql/lecturas` | Top SQL por lecturas lógicas. |
| `GET /api/top-sql/frecuencia` | Top SQL por frecuencia. |
| `GET /api/waits` | Wait types sin ruido de sistema, con porcentaje. |
| `GET /api/jobs/activos` | Jobs ejecutándose ahora. |
| `GET /api/jobs/historial` | Últimas 50 ejecuciones de jobs. |
| `GET /api/top-sp` | Stored Procedures por CPU. |
| `GET /api/tablas/acceso` | Tablas con más lecturas/escrituras. |
| `GET /api/indices/faltantes` | Índices faltantes con script sugerido. |
| `GET /api/indices/fragmentacion?table=esquema.tabla` | Fragmentación de una tabla concreta. |

`dm_db_index_physical_stats` recorriendo toda la base puede tardar minutos en
servidores grandes, por eso el endpoint de fragmentación exige una tabla.
`dm_db_missing_index_*` también es costosa: consulta esos endpoints con baja
frecuencia y revisa los scripts antes de aplicarlos en producción.

La autenticación usa la cabecera `X-API-Key` cuando `API_KEY` está definida. El
WebSocket no admite cabeceras personalizadas en el navegador, así que exige un
primer mensaje `{"type":"auth","api_key":"..."}` (máximo 4 KB) antes de emitir
snapshots. La API key nunca viaja en el query string.

## Histórico y vista de análisis

El backend mantiene una cola circular de muestras en memoria para que las
gráficas de tendencia tengan datos desde el primer momento:

| Variable | Por defecto | Uso |
|---|---|---|
| `HISTORY_ENABLED` | `yes` | Activa el muestreador en segundo plano. |
| `HISTORY_INTERVAL_SECONDS` | `10` | Cada cuántos segundos consulta las DMV. |
| `HISTORY_MAX_SAMPLES` | `120` | Muestras conservadas (20 min a 10 s). |
| `SLOW_QUERY_MS` | `5000` | Umbral para marcar una muestra como lenta. |

Cada muestra incluye sesiones, bloqueos, CPU, lecturas físicas, lecturas
lógicas, escrituras, número de consultas lentas y un resumen del proceso que
mejor explica la lectura (bloqueador, consulta lenta o mayor CPU). El
muestreador comparte el semáforo `DB_MAX_CONCURRENCY` con las peticiones del
frontend. Si la base de datos no responde, se registra un error como máximo una
vez por minuto y el API sigue funcionando.

## Registro de bloqueos y lentitudes

El mismo muestreador escribe dos archivos en `../logs/` (configurable):

| Archivo | Formato |
|---|---|
| `bloqueos.txt` | `FECHA HORA | SPID | BD | QUERY | USUARIO | BLOQUEADO_SPID | ESPERA_MS` |
| `lentitudes.txt` | `FECHA HORA | SPID | BD | QUERY | USUARIO | DURACION_MS` |

Se registra solo el inicio de cada episodio: si el bloqueo o la lentitud
persiste, no se duplica la línea; si desaparece y vuelve, se registra de nuevo.
Las consultas se guardan en una sola línea y se recortan a
`EVENT_LOG_QUERY_MAX_CHARS`. Los `.txt` están excluidos de Git.

| Variable | Por defecto | Uso |
|---|---|---|
| `EVENT_LOG_ENABLED` | `yes` | Activa el registro en archivos. |
| `EVENT_LOG_DIR` | `<raíz>/logs` | Directorio de los dos `.txt`; una ruta relativa se resuelve contra la raíz. |
| `EVENT_LOG_QUERY_MAX_CHARS` | `2000` | Recorte del SQL guardado. |
| `SLOW_QUERY_MS` | `5000` | Umbral para `lentitudes.txt`. |

## Seguridad

1. **Define `API_KEY`** antes de exponer el servicio fuera de `localhost`. En
   `ENVIRONMENT=production` es obligatoria y el proceso no arranca sin ella.
2. **Restringe `CORS_ORIGINS`** a los orígenes reales del frontend. `*` se
   rechaza al arrancar.
3. **Usa `DB_ENCRYPT=yes`** en producción y un login con los mínimos privilegios.
4. **No subas `.env`** al repositorio (ya está en `.gitignore`).
5. Pon el servicio detrás de HTTPS y, si es posible, de una red interna o VPN.

Controles implementados en el código:

- Validación estricta del SPID antes de `KILL` (entero, rango,
  `is_user_process`, no es la sesión del monitor y login no protegido).
- `KILL` y `sp_stop_job` exigen `confirm: true` en un cuerpo JSON. Además de
  documentar la intención, el preflight CORS impide que un formulario de otro
  origen dispare la acción.
- Rate limit por cliente para lecturas y acciones; semáforo de concurrencia
  (`DB_MAX_CONCURRENCY`) y timeouts de login (`DB_TIMEOUT`) y consulta
  (`DB_QUERY_TIMEOUT`).
- Recorte de SQL, planes y mensajes (`MAX_*_CHARS`) para evitar respuestas
  gigantes y consumo de memoria.
- Los errores internos se registran en el servidor y no se devuelven al cliente.
- Comparación de API key en tiempo constante.
- Cabeceras defensivas: `nosniff`, `DENY`, `no-referrer`, CSP cerrada en `/api`,
  `Cache-Control: no-store`, `Permissions-Policy`.
- `/docs` y `/openapi.json` se desactivan en producción salvo `EXPOSE_DOCS=true`.

## Jobs del Agente

`/api/jobs` devuelve **todos** los jobs con la información que consume la tabla
del dashboard:

| Origen | Campos |
|---|---|
| `msdb.dbo.sysjobs` | `job_name`, `description`, `job_owner`, `is_enabled` |
| `msdb.dbo.sysjobsteps` | `database_name`, `subsystem` y `script` del paso en curso (y `step_count`) |
| `msdb.dbo.sysjobactivity` | `started_at`, `elapsed_seconds`, `step_id`/`step_name` |
| `msdb.dbo.sysjobhistory` | `last_run_at`, `last_run_duration_seconds`, `last_run_status`/`last_run_label`, `last_run_message` y el último paso fallido |
| `sys.dm_exec_*` | `session_id`, `blocking_session_id`, `wait_type`, `wait_time_ms` |

El campo `script` es el código realmente ejecutado según el subsistema: en pasos
`TSQL` prioriza el texto vivo de la sesión (`sys.dm_exec_sql_text`) y en
`CmdExec`, `PowerShell`, `SSIS` o replicación usa el comando del paso.

El dashboard colorea así:

| Severidad | Cuándo | Color |
|---|---|---|
| `critical` | El job está bloqueado por otra sesión (`blocking_session_id > 0`). | Rojo |
| `warning` | Falló su última ejecución o supera `JOB_STUCK_MINUTES` en ejecución. | Amarillo |
| `running` | Ejecutándose con normalidad. | Verde |
| `ok` | Inactivo o deshabilitado. | Neutro |

Para detener jobs, el login necesita ser propietario del job, `sysadmin` o
miembro de `SQLAgentOperatorRole` en `msdb`; si no, `/api/jobs/stop` responde `403`.
