# SQL Monitor · Consola de operación

Sistema de monitoreo en tiempo real de SQL Server: procesos activos, bloqueos,
jobs del Agente, consultas lentas y salud del motor. Pensado para operación y
soporte (DBAs).

- **Backend:** API REST + WebSocket con **FastAPI** y `pyodbc` sobre DMV.
- **Frontend:** SPA **React 19 + Vite**, React Router y SweetAlert2.
- **UI:** consola oscura de alta densidad, con la paleta corporativa de la
  especificación y un lenguaje visual de instrumento de sala de control.

## Arquitectura

```text
sql-server/
├── backend/
│   ├── main.py                  Endpoints, seguridad y WebSocket
│   ├── config.py                Configuración validada al arrancar
│   ├── database.py              Conexión ODBC, timeouts y serialización
│   ├── sql_queries.py           Catálogo de consultas de diagnóstico
│   ├── check_connection.py      Diagnóstico de conexión con el .env
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── assets/styles/       Sistema de diseño
│   │   ├── components/
│   │   │   ├── common/          Shell, navbar, lecturas, píldoras…
│   │   │   ├── dashboard/       Traza, alertas, jobs, bloqueos, modales
│   │   │   └── layout/          DashboardLayout
│   │   ├── context/             Polling y estado global
│   │   ├── hooks/               Confirmaciones y estado de UI
│   │   ├── pages/               Panel, Bloqueos, Ajustes
│   │   ├── services/            Cliente HTTP y preferencias
│   │   └── utils/               Formato, procesos, escape y alertas
│   └── vite.config.js
├── especificaciones_del_proyecto_y_prompt_de_construcci_n.md
├── logs/
│   ├── bloqueos.txt              Registro de episodios de bloqueo
│   ├── lentitudes.txt            Registro de consultas lentas
│   └── LEEME.md                  Formato y variables
└── README.md
```

## Requisitos

- Python 3.10+ y el driver **ODBC Driver 17 for SQL Server** (o el que definas
  en `DB_DRIVER`).
- Node.js 20.19+ (recomendado para Vite 8).
- Un login de SQL Server con `VIEW SERVER STATE` y, solo si se usará `KILL`,
  `ALTER ANY CONNECTION`.
- Acceso de lectura a `msdb` para la vista de jobs del Agente (opcional).

## Cómo ejecutarlo

**1. Backend**

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env      # completa tus credenciales reales
python main.py              # http://127.0.0.1:8000
```

La configuración se valida al arrancar: si falta un dato obligatorio o hay una
combinación insegura, el proceso falla con un mensaje explícito antes de
aceptar tráfico. Documentación interactiva: <http://localhost:8000/docs>
(desactivada en producción salvo que `EXPOSE_DOCS=true`).

Para diagnosticar la conexión antes de abrir el panel:

```bash
cd backend
python check_connection.py
```

El script lee el mismo `.env`, no muestra la contraseña y comprueba driver,
TCP, login, DMV, permisos y acceso a `msdb`. Admite `--timeout` y `--json`.

**2. Frontend**

```bash
cd frontend
npm install
npm run dev                 # http://127.0.0.1:5173
```

El frontend habla con el backend a través del proxy de Vite (`/api` y `/ws`),
así que en desarrollo no necesitas configurar CORS.

## Configuración

### Backend (`backend/.env`)

| Variable | Por defecto | Descripción |
|---|---|---|
| `ENVIRONMENT` | `development` | `production` exige `API_KEY` y desactiva `/docs`. |
| `API_HOST` / `API_PORT` | `127.0.0.1` / `8000` | Interfaz de escucha cuando se ejecuta `python main.py`. |
| `DB_SERVER` | `localhost` | Servidor/instancia de SQL Server. |
| `DB_NAME` | `master` | Base de datos inicial de la conexión. |
| `DB_USER` / `DB_PASSWORD` | — | Credenciales de autenticación SQL Server. |
| `DB_TRUSTED_CONNECTION` | `no` | `yes` usa autenticación Windows y exige dejar usuario/contraseña vacíos. |
| `DB_DRIVER` | `{ODBC Driver 17 for SQL Server}` | Driver ODBC instalado. |
| `DB_ENCRYPT` | `yes` | Cifrado de la conexión. |
| `DB_TRUST_SERVER_CERTIFICATE` | `no` | `yes` solo en entornos internos de confianza. |
| `DB_TIMEOUT` | `15` | Segundos de espera del login a SQL Server. |
| `DB_QUERY_TIMEOUT` | `20` | Segundos máximos por consulta. |
| `DB_MAX_CONCURRENCY` | `8` | Consultas simultáneas contra SQL Server. |
| `API_KEY` | vacío | Si se define (mínimo 16 caracteres), todas las rutas `/api` y `/ws` exigen autenticación. |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Lista blanca de orígenes; `*` se rechaza. |
| `ALLOWED_HOSTS` | vacío | Hosts permitidos por `Host`; vacío desactiva la comprobación. |
| `EXPOSE_DOCS` | `true` en development | Expone `/docs` y `/openapi.json`. |
| `KILL_MIN_USER_SPID` | `51` | SPIDs menores se consideran de sistema. |
| `KILL_PROTECTED_LOGINS` | cuentas de servicio | Logins que nunca se pueden terminar. |
| `KILL_RATE_LIMIT_PER_MINUTE` | `10` | Máximo de intentos de `KILL` por minuto y cliente. |
| `STOP_JOB_RATE_LIMIT_PER_MINUTE` | `10` | Máximo de detenciones de jobs por minuto y cliente. |
| `READ_RATE_LIMIT_PER_MINUTE` | `600` | Máximo de lecturas por minuto y cliente. |
| `JOB_STUCK_MINUTES` | `60` | Minutos antes de marcar un job como «sin respuesta». |
| `HISTORY_ENABLED` | `yes` | Activa el muestreador en segundo plano para la vista de análisis. |
| `HISTORY_INTERVAL_SECONDS` | `10` | Frecuencia de muestreo del histórico. |
| `HISTORY_MAX_SAMPLES` | `120` | Muestras conservadas en memoria. |
| `SLOW_QUERY_MS` | `5000` | Umbral para etiquetar una muestra como lenta en el histórico. |
| `MAX_SQL_CHARS` / `MAX_PLAN_CHARS` / `MAX_MESSAGE_CHARS` | `20000` / `262144` / `8000` | Recorte de texto libre en las respuestas. |

### Frontend (`frontend/.env`)

| Variable | Por defecto | Descripción |
|---|---|---|
| `VITE_API_BASE_URL` | vacío | URL absoluta del backend. Vacío = mismo origen (proxy de Vite). |
| `VITE_PROXY_TARGET` | `http://localhost:8000` | Destino del proxy de desarrollo. |
| `VITE_DEV_HOST` | `127.0.0.1` | Interfaz del servidor de desarrollo. |

La URL del API y la API key también se pueden cambiar en **Ajustes**; la clave
se guarda en `sessionStorage` y se borra al cerrar la pestaña.

## API

| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/api/health` | Estado del API y de la conexión a la base de datos. |
| `GET` | `/api/active-processes` | Procesos de usuario activos (CPU, lecturas, duración y T-SQL). |
| `GET` | `/api/process-plan/{spid}` | Plan de ejecución bajo demanda para una sesión. |
| `GET` | `/api/blocked-processes` | Bloqueos activos con usuario, host y T-SQL del bloqueador. |
| `GET` | `/api/server-stats` | Sesiones, bloqueos, CPU, E/S e información de la instancia. |
| `GET` | `/api/history` | Muestras recientes del motor para las gráficas de tendencia. |
| `GET` | `/api/jobs` | Jobs del Agente con estado, bloqueo, BD y script en curso. |
| `POST` | `/api/jobs/stop` | Detiene un job. Cuerpo: `{"job_name": "...", "confirm": true}`. |
| `POST` | `/api/kill-process/{spid}` | Termina una sesión. Cuerpo: `{"confirm": true}`. |
| `WS` | `/ws/monitor?interval=5` | Snapshot combinado. La API key se envía en el primer mensaje: `{"type":"auth","api_key":"..."}`. |

### Consultas de diagnóstico

Estas rutas ejecutan las consultas del catálogo [backend/sql_queries.py](backend/sql_queries.py) y respetan API key, rate limit, timeout y concurrencia:

| Método | Ruta | Uso |
|---|---|---|
| `GET` | `/api/bloqueos/arbol` | Árbol recursivo de bloqueos en cascada. |
| `GET` | `/api/top-sql/cpu` | Consultas con más CPU acumulada y media por ejecución. |
| `GET` | `/api/top-sql/lecturas` | Consultas con más lecturas lógicas. |
| `GET` | `/api/top-sql/frecuencia` | Consultas que más se ejecutan. |
| `GET` | `/api/waits` | Wait types relevantes con porcentaje y espera de recurso/CPU. |
| `GET` | `/api/jobs/activos` | Jobs del Agente ejecutándose ahora. |
| `GET` | `/api/jobs/historial` | Últimas 50 ejecuciones de jobs. |
| `GET` | `/api/top-sp` | Stored Procedures con más CPU. |
| `GET` | `/api/tablas/acceso` | Tablas con más lecturas/escrituras. |
| `GET` | `/api/indices/faltantes` | Índices sugeridos por el optimizador, con script. |
| `GET` | `/api/indices/fragmentacion?table=esquema.tabla` | Fragmentación de una tabla concreta. |

La fragmentación exige `?table=` porque recorrer toda la base puede tardar
demasiado en servidores grandes. Las consultas de índices son las más costosas:
espácialas (por ejemplo, cada 5 minutos) y revisa los scripts de
`CREATE INDEX` antes de ejecutarlos.

Los endpoints que consultan SQL Server son síncronos (`def`), de modo que
FastAPI los ejecuta en su pool de hilos y no bloquea el bucle de eventos. Un
semáforo limita cuántas consultas simultáneas llegan al motor.

## Funcionalidades

### Panel (`/`)

- Manifiesto de la instancia: nombre, edición, versión, arranque, núcleos y memoria.
- **Traza del motor**: sesiones y bloqueos con una línea vertical por lectura.
  Las lecturas con bloqueo se marcan en rojo y las lentas en ámbar.
- **Inspector de la traza**: al seleccionar un punto se ve la fecha/hora, el
  usuario, el SPID, la base de datos, el host, el programa y el script del
  proceso que explica esa lectura (bloqueador, consulta lenta o mayor CPU).
- Rack de lecturas: sesiones, bloqueos, CPU, jobs del Agente y E/S lógica.
- **Franja de atención** derivada de la lectura: bloqueos, jobs fallidos,
  consultas lentas, CPU alta y jobs en ejecución.
- Tabla de jobs del Agente con estado, script, última ejecución y errores.
- Tabla de procesos activos ordenable, filtrable y buscable (máximo de 300 filas).
- Modales de detalle con T-SQL, plan de ejecución y script del job.
- Banner de conexión: aviso de datos parciales o sin conexión con reintento.

### Análisis (`/analisis`)

- **CPU por proceso** y **lecturas lógicas por proceso**: barras verticales
  ordenadas de mayor a menor, con un color estable por SPID. Al hacer clic en
  una barra se abre la ficha del proceso.
- **E/S ejecutada** y **consumo de lectura/escritura**: líneas con puntos,
  doble eje cuando hace falta y líneas verticales rojas/ámbar en cada lectura
  con bloqueo o lentitud.
- Resumen de la ventana: minutos, lecturas, eventos, umbral y última lectura.
- El histórico lo produce el backend cada `HISTORY_INTERVAL_SECONDS`; la SPA lo
  recupera al cargar y sigue acumulando sus propias lecturas.

### Bloqueos (`/bloqueos`)

- Cadenas visuales **bloqueador ➔ bloqueado** con el tiempo de espera como
  intensidad y el tipo de espera.
- Umbrales configurables de advertencia y espera crítica (ámbar/rojo).
- Acceso al detalle de las sesiones implicadas y a la acción `KILL`.

### Ajustes (`/ajustes`)

- Conexión al backend: URL, API key con visibilidad controlada, guardado y
  prueba de conexión.
- Umbrales de consulta lenta, advertencia de espera y espera crítica.
- Auto-refresco configurable: 3 s, 5 s, 10 s o pausa.
- Restauración de valores por defecto y recordatorios de seguridad.

## Registros operativos

El backend escribe dos archivos de texto en `logs/`:

| Archivo | Contenido |
|---|---|
| `logs/bloqueos.txt` | Inicio de cada episodio de bloqueo: fecha/hora, SPID bloqueador, BD, consulta, usuario, SPID bloqueado y espera. |
| `logs/lentitudes.txt` | Inicio de cada consulta que supera `SLOW_QUERY_MS`: fecha/hora, SPID, BD, consulta, usuario y duración. |

Se escribe una línea al **inicio** del episodio; no se repite en cada muestreo mientras el bloqueo o la lentitud persiste. Los archivos se excluyen de Git porque pueden contener SQL y usuarios. Se controlan con `EVENT_LOG_ENABLED`, `EVENT_LOG_DIR` y `EVENT_LOG_QUERY_MAX_CHARS`.

## Seguridad

El monitor muestra texto de consultas, usuarios y hosts, y puede ejecutar
`KILL`. Los controles implementados son:

- **API key obligatoria en producción** y comparación en tiempo constante.
- **Arranque encapsulado en loopback** por defecto; CORS y `Host` por listas
  blancas, con rechazo explícito de `*`.
- **Acciones destructivas con confirmación en el cuerpo JSON** (`confirm: true`),
  lo que obliga a un preflight CORS y evita CSRF cuando no hay API key.
- `KILL` valida rango, `is_user_process`, que no sea la sesión del propio
  monitor y que el login no esté en la lista de cuentas de servicio protegidas.
- Rate limit por cliente para lecturas y acciones; semáforo de concurrencia
  contra SQL Server; timeouts de login y de consulta.
- Recorte de SQL, planes y mensajes para que una respuesta no crezca sin límite.
- Errores internos registrados en servidor y mensajes genéricos al cliente.
- Cabeceras `nosniff`, `DENY`, `no-referrer`, CSP cerrada en `/api` y
  `Cache-Control: no-store`.
- WebSocket autenticado en el primer mensaje, nunca por query string.

En el frontend:

- Sin `dangerouslySetInnerHTML`; SweetAlert2 escapa todo valor de la base de datos.
- `sanitizeBaseUrl` rechaza esquemas no http(s), credenciales embebidas y rutas
  protocol-relativas (`//otro-origen`), que podrían enviar la API key fuera.
- La API key vive en `sessionStorage` y no se escribe en la URL.
- El servidor de desarrollo escucha en `127.0.0.1` y añade cabeceras defensivas.

Antes de exponerlo fuera de la máquina: define `API_KEY`, usa HTTPS, restringe
`CORS_ORIGINS` y `ALLOWED_HOSTS`, y emplea un login de SQL Server con el mínimo
privilegio.

## Calidad y compilación

```bash
cd frontend
npm run lint      # ESLint
npm run build     # build de producción en dist/
npm run preview   # sirve el build
```

## Documentación adicional

- [`backend/README.md`](backend/README.md) — API, variables y controles de seguridad.
- [`frontend/README.md`](frontend/README.md) — arquitectura, sistema de diseño y accesibilidad.
