# Frontend — SQL Monitor

SPA en **React 19 + Vite** para operar SQL Server en tiempo real: procesos
activos, bloqueos, jobs del Agente y salud del motor. Consume el API de
`../backend`.

## Puesta en marcha

```bash
npm install
npm run dev        # http://127.0.0.1:5173
npm run build      # build de producción en dist/
npm run lint       # ESLint
```

En desarrollo, Vite redirige `/api` y `/ws` a `http://localhost:8000` (ver
`vite.config.js`), así que no hay que tocar CORS ni la URL del API.

## Variables de entorno

Copia `.env.example` a `.env` solo si sirves el backend en otro origen:

```text
VITE_API_BASE_URL=          # vacío = mismo origen (proxy de Vite)
VITE_PROXY_TARGET=http://localhost:8000
VITE_DEV_HOST=127.0.0.1
```

La URL y la API key también se pueden cambiar en caliente desde **Ajustes**.

## Estructura

```text
src/
├── assets/styles/custom.css      Sistema de diseño (tokens + componentes)
├── components/
│   ├── common/                   BrandMark, Navbar, Sidebar, StatCard, Pill,
│   │                             EmptyState, Skeleton, ConnectionBadge…
│   ├── dashboard/                PulsePanel, AlertFeed, DashboardWorkbench,
│   │                             AgentJobsPanel, ActiveProcessesTable,
│   │                             BlockingChain, ProcessDetailModal,
│   │                             JobDetailModal, EngineStrip
│   ├── analysis/                 ProcessBarChart, MetricLineChart
│   └── layout/DashboardLayout.jsx
├── context/                      Estado global y polling (MonitorProvider)
├── hooks/                        useNow, useKillProcess, useStopJob, useProcessDetail
├── pages/                        DashboardPage, AnalysisPage, BlockedPage, SettingsPage
├── services/                     api.js (cliente HTTP), settings.js (preferencias)
├── utils/                        format, process, colors, escape, alerts
├── App.jsx
└── main.jsx
```

## Rutas

| Ruta | Vista |
|---|---|
| `/` | Panel: traza del motor, lecturas, alertas, jobs y procesos activos. |
| `/analisis` | Barras de CPU/lecturas y líneas de E/S con eventos de bloqueo. |
| `/bloqueos` | Cadenas de contención bloqueador ➔ bloqueado. |
| `/ajustes` | Conexión, API key, umbrales y seguridad. |

## Sistema de diseño

Modo **Operate**: densidad alta, escaneo rápido y señalización de severidad
clara. La dirección es la de un **instrumento de sala de control**: superficies
planas, rejilla tipográfica, datos tabulares y una única señal viva, la traza
del motor.

| Token | Valor | Uso |
|---|---|---|
| `--bg` | `#0F172A` | Fondo principal |
| `--surface` | `#1E293B` | Paneles y tarjetas |
| `--text` | `#F8FAFC` | Texto principal |
| `--primary` | `#2563EB` | Acción principal |
| `--danger` | `#EF4444` | Bloqueos y acciones destructivas |
| `--warning` | `#F59E0B` | Esperas y consultas lentas |
| `--success` | `#10B981` | Estado normal |
| `--cyan` | `#38BDF8` | Señal viva y foco |

**Tipografía**:
- `Archivo` — títulos y cifras grandes.
- `Instrument Sans` — interfaz y texto.
- `IBM Plex Mono` — datos: SPID, ms, lecturas, T-SQL y etiquetas de medición.

**Elementos firma**:
- La **traza del motor** en el panel: sesiones y bloqueos sobre una rejilla de
  instrumento, con una vertical por lectura y un inspector que muestra fecha,
  usuario, base de datos y script del proceso que explica ese punto.
- La **cadena de contención** en `/bloqueos`: bloqueador ➔ bloqueado, con el
  tiempo de espera como intensidad.
- La **vista de análisis** en `/analisis`: barras por proceso y series de E/S
  con verticales rojas/ámbar en cada bloqueo o lentitud.

## Vista de análisis

- Dos rankings de barras verticales (CPU y lecturas lógicas), ordenados de mayor
  a menor y con color estable por SPID. Cada barra abre la ficha del proceso.
- Dos series temporales (`E/S ejecutada` y `consumo de lectura/escritura`) con
  puntos, doble eje cuando las magnitudes difieren y verticales de incidente.
- Los datos históricos llegan de `GET /api/history` y se combinan con las
  lecturas que la SPA sigue acumulando en `MonitorProvider`.

## Accesibilidad

- Foco visible en todo el producto y enlace «Saltar al contenido».
- Tablas ordenables con `aria-sort` y botones de cabecera accesibles por teclado.
- Estados con color **+** icono **+** texto (nunca solo color).
- `role="status"` para la conexión y estados de carga.
- `prefers-reduced-motion` desactiva animaciones y el flujo de las cadenas.
- Contraste de texto secundario ≥ 4,5:1 sobre sus superficies.
- Objetivos táctiles de 38–44 px en controles de acción.

## Seguridad

- La **API key** se guarda en `sessionStorage` (se borra al cerrar la pestaña) y
  se envía en la cabecera `X-API-Key`. Úsala siempre con HTTPS y una red interna
  o VPN.
- No se usa `dangerouslySetInnerHTML`. Todo el contenido que viene de la base de
  datos lo escapa React; los diálogos de SweetAlert2 usan `utils/escape.js`.
- `sanitizeBaseUrl` solo admite rutas relativas o URLs `http(s)`; rechaza
  credenciales embebidas, query/fragmento y rutas protocol-relativas
  (`//otro-origen`), que podrían exfiltrar la API key.
- `KILL` exige **dos confirmaciones** en el cliente y un cuerpo JSON
  `{"confirm": true}` en el servidor.
- El servidor de desarrollo escucha en `127.0.0.1` y añade cabeceras defensivas.
