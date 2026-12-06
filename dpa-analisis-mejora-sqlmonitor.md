# DPA SolarWinds — Análisis Funcional y Especificación de Mejora para SQL Monitor (React + Python)

> **Fecha:** 2026-12-05  
> **Proyecto base:** SQL Monitor (ReactJS + Python)  
> **Objetivo:** Documentar el funcionamiento de DPA SolarWinds como referencia para construir un dashboard de monitoreo SQL Server en tiempo real, superior en UX/claridad al DPA original.

---

## 1. ¿Qué es SolarWinds DPA?

**Database Performance Analyzer (DPA)** es una herramienta de monitoreo de bases de datos desarrollada por SolarWinds. Su función principal es:

- Capturar y analizar el **tiempo de espera (wait time)** de las sentencias SQL ejecutadas contra una instancia de base de datos.
- Detectar **anomalías de rendimiento** mediante machine learning comparando comportamiento actual vs. comportamiento histórico predicho.
- Mostrar los **top SQL statements** ordenados por mayor impacto en el rendimiento.
- Correlacionar el rendimiento SQL con **métricas del sistema operativo**: CPU, Memoria, Disco, Red.

### Motor de análisis
DPA funciona mediante **muestreo activo cada segundo**: interroga la vista de sesiones activas del motor SQL (ej. `sys.dm_exec_requests` en SQL Server) y acumula el tiempo que cada sesión pasa en estado de espera. Ese tiempo se suma por sentencia SQL y se presenta en horas acumuladas por día.

> ⚠️ **Importante:** Las "horas de espera" en DPA **no son tiempo real de reloj**. Son la suma de todas las sesiones simultáneas. 10 sesiones esperando 1 hora cada una = 10 horas en el gráfico.

---

## 2. Interfaz y Flujo de Trabajo del DPA

### 2.1 Pantalla principal (Home)
- Lista de instancias de bases de datos monitoreadas (ej. SQL01).
- Indicador visual de estado por instancia (normal / warning / crítico).
- Acceso rápido a cada instancia con un clic.

### 2.2 Vista de instancia — Pestaña SQL (Trends)

**Gráfica principal: Top SQL Statements**
- Gráfico de barras apiladas por día.
- Eje Y: horas de espera acumuladas.
- Eje X: días del período seleccionado.
- Cada color representa una sentencia SQL distinta (hasta 15 por defecto).
- La leyenda identifica cada sentencia por nombre o hash.

**Interacción disponible:**
- Clic en una barra de día → desglosa por horas del día.
- Clic en una hora → muestra el detalle de sentencias en esa hora.
- Clic en una sentencia → abre el **Query Detail** con plan de ejecución y advisors.

### 2.3 Vista de instancia — Pestaña Resources

Muestra métricas del sistema operativo para la instancia seleccionada:

| Métrica | Descripción | Umbrales típicos DPA |
|---------|-------------|----------------------|
| **O/S CPU Utilization** | % de uso de CPU del servidor | Warning: 80% / Critical: 90% |
| **Memory Usage** | Memoria física usada vs. disponible | Warning: 85% / Critical: 95% |
| **Disk I/O Read** | MB/s de lecturas en disco | Según baseline |
| **Disk I/O Write** | MB/s de escrituras en disco | Según baseline |
| **Network I/O** | Tráfico de red entrante/saliente | Según baseline |

**Limitación del DPA aquí:** Los datos de Resources NO son en tiempo real — se actualizan cada 1-5 minutos y no permiten drill-down por query individual.

### 2.4 Anomaly Detection

Gráfica de barras que muestra el **delta entre tiempo de espera real vs. predicho**:
- 🟥 **Critical**: La espera superó significativamente la predicción del modelo ML.
- 🟧 **Warning**: Superó la predicción dentro de rango tolerable.
- 🟩 **Normal Range**: Dentro del comportamiento esperado (puede ser positivo o negativo).

**Limitación:** Solo muestra anomalías pasadas, no predice en tiempo real.

### 2.5 Query Detail (drill-down)

Al hacer clic en una sentencia SQL específica:
- Texto completo de la sentencia SQL.
- Plan de ejecución visual.
- Historial de tiempos de espera por día/hora.
- **Tuning Advisors**: sugerencias automáticas (índices faltantes, estadísticas desactualizadas, etc.).
- Tipos de espera predominantes (CPU, I/O, Locks, Memory, Network).

---

## 3. Limitaciones del DPA que la Mejora Debe Superar

| Limitación DPA | Mejora propuesta |
|----------------|-----------------|
| Datos con delay de 1-5 min | **Tiempo real** (WebSocket / SSE < 5 segundos) |
| UX anticuada y compleja | Dashboard moderno, limpio, intuitivo |
| No correlaciona SQL + Resources en la misma vista | **Vista unificada**: SQL + CPU + I/O en un solo panel |
| Horas de espera difíciles de interpretar | Traducir a métricas comprensibles (ms/query, queries/seg) |
| Sin alertas push | **Toast alerts en tiempo real** con SweetAlert2 |
| Sin filtros dinámicos | Filtros por base de datos, usuario, rango de tiempo |
| Drill-down en múltiples pasos | Todo accesible en 1-2 clics desde el dashboard principal |
| Sin info del servidor/BD | **Vista de Información del Servidor y Bases de Datos** |

---

## 4. Stack Tecnológico del Proyecto

### Frontend — ReactJS

| Librería | Versión recomendada | Uso específico |
|----------|--------------------|-|
| `react-router-dom` | v6+ | Navegación entre vistas (Dashboard, Resources, TopSQL, QueryDetail, Anomalías, Servidor) |
| `react-bootstrap` + `bootstrap` | v5+ | Layout, Cards, Tables, Badges, Modals, Navbar, Sidebar |
| `react-icons` | v5+ | Iconografía (FaServer, FaDatabase, FaExclamationTriangle, FaCpu, FaMemory, etc.) |
| `sweetalert2` | v11+ | Alertas críticas modales (confirmaciones, errores graves) |
| `react-hot-toast` | v2+ | Toast notifications en tiempo real (consumos altos, queries lentos, bloqueos) |
| `recharts` | v2+ | Gráficas de área, líneas, barras apiladas, donut, radial |
| `react-syntax-highlighter` | v15+ | Código SQL con syntax highlighting |
| `date-fns` | v3+ | Manejo de fechas, rangos, formateo |
| `react-query` (TanStack) | v5+ | Cache, polling y sincronización de datos REST |

### Backend — Python

| Librería | Uso específico |
|----------|---------------|
| `FastAPI` | API REST + WebSocket server |
| `uvicorn` | Servidor ASGI para FastAPI |
| `pyodbc` | Conexión a SQL Server |
| `psutil` | Métricas de CPU, Memoria, Disco del OS |
| `WMI` (Windows) | Métricas avanzadas del servidor Windows |
| `asyncio` | Colección de métricas asíncrona cada N segundos |
| `websockets` | Broadcast de datos en tiempo real al frontend |
| `pydantic` | Validación y serialización de modelos de datos |

---

## 5. Sistema de Alertas Toast y SweetAlert2

### 5.1 Lógica de Alertas Toast (`react-hot-toast`)

Los toasts son notificaciones no intrusivas que aparecen en la esquina de la pantalla y desaparecen solas. Se disparan automáticamente cuando el WebSocket recibe datos que superan umbrales configurados.

**Umbrales y tipos de toast:**

| Condición | Tipo Toast | Icono | Duración |
|-----------|-----------|-------|---------|
| CPU > 80% | ⚠️ Warning (amarillo) | `FaExclamationTriangle` | 8 seg |
| CPU > 90% | 🔴 Error (rojo) | `FaFire` | 15 seg |
| Memoria > 85% | ⚠️ Warning | `FaMemory` | 8 seg |
| Memoria > 95% | 🔴 Error | `FaMemory` | 15 seg |
| Query activo > 60 seg | ⚠️ Warning | `FaClock` | 10 seg |
| Query activo > 180 seg | 🔴 Error | `FaBan` | Permanente |
| Conexiones bloqueadas > 5 | ⚠️ Warning | `FaLock` | 10 seg |
| Conexiones bloqueadas > 15 | 🔴 Error | `FaLock` | Permanente |
| Deadlock detectado | 🔴 Critical | `FaSkull` | Permanente |
| Disco I/O > 90% | ⚠️ Warning | `FaHdd` | 8 seg |
| BD sin espacio < 500 MB | 🔴 Error | `FaDatabase` | Permanente |

**Implementación del hook de alertas:**

```jsx
// hooks/useAlertToast.js
import toast from 'react-hot-toast';
import { FaExclamationTriangle, FaFire, FaLock, FaClock } from 'react-icons/fa';

const alertaCooldown = new Map(); // evitar repetir la misma alerta cada 3 seg

export const useAlertToast = () => {
  const dispararAlerta = (tipo, mensaje, duracion = 8000) => {
    const ahora = Date.now();
    const ultimaVez = alertaCooldown.get(tipo) || 0;
    
    // No repetir la misma alerta antes de 30 segundos
    if (ahora - ultimaVez < 30000) return;
    alertaCooldown.set(tipo, ahora);

    if (tipo.includes('critical') || tipo.includes('error')) {
      toast.error(mensaje, { duration: duracion, icon: '🔴' });
    } else {
      toast(mensaje, { duration: duracion, icon: '⚠️',
        style: { background: '#fff3cd', color: '#856404', border: '1px solid #ffc107' }
      });
    }
  };

  const evaluarMetricas = (metricas) => {
    const { cpu, memoria, conexionesBloqueadas, queriesLentos, deadlocks } = metricas;

    if (cpu >= 90) dispararAlerta('cpu_critical', `🔴 CPU CRÍTICO: ${cpu}% — Servidor bajo presión extrema`, 15000);
    else if (cpu >= 80) dispararAlerta('cpu_warning', `⚠️ CPU alto: ${cpu}% — Revisar queries activos`, 8000);

    if (memoria >= 95) dispararAlerta('mem_critical', `🔴 MEMORIA CRÍTICA: ${memoria}% en uso`, 15000);
    else if (memoria >= 85) dispararAlerta('mem_warning', `⚠️ Memoria alta: ${memoria}% en uso`, 8000);

    if (conexionesBloqueadas >= 15) dispararAlerta('lock_critical', `🔴 ${conexionesBloqueadas} conexiones BLOQUEADAS`, 0);
    else if (conexionesBloqueadas >= 5) dispararAlerta('lock_warning', `⚠️ ${conexionesBloqueadas} conexiones bloqueadas`, 10000);

    if (deadlocks > 0) dispararAlerta('deadlock', `🔴 DEADLOCK detectado — Revisar Query Detail`, 0);

    queriesLentos?.forEach(q => {
      if (q.duracion_seg >= 180) dispararAlerta(`query_${q.session_id}`, `🔴 Query lleva ${Math.round(q.duracion_seg/60)} min ejecutando: ${q.sql_preview}`, 0);
      else if (q.duracion_seg >= 60) dispararAlerta(`query_w_${q.session_id}`, `⚠️ Query lento (${q.duracion_seg}s): ${q.sql_preview}`, 10000);
    });
  };

  return { evaluarMetricas };
};
```

### 5.2 SweetAlert2 — Para alertas críticas y confirmaciones

SweetAlert2 se usa para situaciones que **requieren atención inmediata del usuario** o confirmación antes de una acción:

```jsx
// utils/alertas.js
import Swal from 'sweetalert2';

// Alerta de Deadlock detectado
export const alertaDeadlock = (queryInfo) => {
  Swal.fire({
    title: '🔴 DEADLOCK DETECTADO',
    html: `
      <p><strong>Base de datos:</strong> ${queryInfo.base_datos}</p>
      <p><strong>Sesión bloqueante:</strong> ${queryInfo.blocking_session_id}</p>
      <p><strong>Query involucrado:</strong></p>
      <code style="font-size:11px">${queryInfo.sql_preview}</code>
    `,
    icon: 'error',
    confirmButtonText: 'Ver Query Detail',
    showCancelButton: true,
    cancelButtonText: 'Ignorar',
    confirmButtonColor: '#dc3545',
  });
};

// Alerta de CPU crítico sostenido
export const alertaCPUCritico = (porcentaje, minutos) => {
  Swal.fire({
    title: '⚠️ CPU Crítico Sostenido',
    text: `El CPU ha estado al ${porcentaje}% por más de ${minutos} minutos.`,
    icon: 'warning',
    confirmButtonText: 'Ver Recursos',
    confirmButtonColor: '#ffc107',
    timer: 30000,
    timerProgressBar: true,
  });
};

// Confirmación antes de matar una sesión (si se implementa)
export const confirmarKillSession = async (sessionId) => {
  return await Swal.fire({
    title: '¿Terminar sesión?',
    text: `¿Seguro que deseas terminar la sesión ${sessionId}? Esta acción no se puede deshacer.`,
    icon: 'question',
    showCancelButton: true,
    confirmButtonText: 'Sí, terminar',
    cancelButtonText: 'Cancelar',
    confirmButtonColor: '#dc3545',
  });
};
```

---

## 6. Especificación de Vistas

### 6.1 Vista 1 — Dashboard Principal (Home)

**Propósito:** Panorama general del estado del servidor SQL Server en tiempo real.

**Ruta:** `/` → componente `Dashboard.jsx`

```
┌─────────────────────────────────────────────────────────────────┐
│  🟢 SQL01 — En línea | Última actualización: hace 2 seg         │
├──────────────┬──────────────┬──────────────┬────────────────────┤
│  CPU         │  Memoria     │  Disco I/O   │  Conexiones activas│
│  [Gauge 45%] │  [Gauge 62%] │  [Gauge 30%] │  [Número: 48]      │
├──────────────┴──────────────┴──────────────┴────────────────────┤
│  ALERTAS ACTIVAS                                                  │
│  🟡 2 queries superaron 30 seg de ejecución                      │
│  🔴 CPU > 80% hace 3 minutos                                     │
├─────────────────────────────────────────────────────────────────┤
│  TOP 5 QUERIES LENTOS (últimos 5 min)                            │
│  [Mini tabla con query, duración, base de datos, usuario]        │
└─────────────────────────────────────────────────────────────────┘
```

**Componentes React Bootstrap:**
- `Container`, `Row`, `Col` para el layout responsivo.
- `Card` con `Card.Header` y badge de estado (`Badge bg="success/warning/danger"`).
- `ProgressBar` animado para gauges simples o `recharts RadialBarChart` para gauges circulares.
- `Alert variant="warning/danger"` para el panel de alertas activas.
- `Table striped hover responsive` para el top 5 de queries.
- `react-icons`: `FaServer`, `FaCpu`, `FaMemory`, `FaHdd`, `FaNetworkWired`.

---

### 6.2 Vista 2 — CPU & Recursos del Sistema

**Ruta:** `/recursos` → componente `Resources.jsx`

```
┌────────────────────────────────────────────────────────────────┐
│  Rango: [15 min] [1 hora] [6 horas] [1 día] [Custom]           │
├──────────────────────────────┬─────────────────────────────────┤
│  CPU Utilization %           │  Memory Usage                   │
│  [AreaChart tiempo real]     │  [AreaChart tiempo real]        │
│  Referencia: ---- 80% warn   │  Referencia: ---- 85% warn      │
│              ---- 90% crit   │              ---- 95% crit      │
├──────────────────────────────┼─────────────────────────────────┤
│  Disk I/O (MB/s Read/Write)  │  Conexiones Activas             │
│  [LineChart: Read vs Write]  │  [LineChart: Total/Bloqueadas]  │
├──────────────────────────────┴─────────────────────────────────┤
│  Wait Types Distribution (últimos 5 min)                        │
│  [PieChart: CPU / I/O / Locks / Memory / Network / Other]      │
└────────────────────────────────────────────────────────────────┘
```

**Toast automáticos en esta vista:**
- Si CPU supera 80% mientras el usuario está en esta pantalla → toast ⚠️ inmediato.
- Si alguna métrica supera el threshold crítico → SweetAlert2 modal.

---

### 6.3 Vista 3 — Top SQL Statements (Tiempo Real)

**Ruta:** `/top-sql` → componente `TopSQL.jsx`

```
┌────────────────────────────────────────────────────────────────┐
│  Filtros: [Base de datos ▼] [Usuario ▼] [Tipo de espera ▼]    │
│           [Duración mín. ___seg] [🔄 Actualizar cada: 3s ▼]   │
├────────────────────────────────────────────────────────────────┤
│  EJECUTANDO AHORA (live) — 12 sesiones activas                  │
│  ┌────┬──────────────────┬──────┬──────────┬──────┬────────┐  │
│  │ #  │ Query (preview)  │ BD   │ Duración │ Wait │ Estado │  │
│  ├────┼──────────────────┼──────┼──────────┼──────┼────────┤  │
│  │ 1  │ SELECT INTO si…  │ GYJE │ 00:02:14 │ I/O  │🔴 Lento│  │
│  │ 2  │ EXEC PRC_ACC_MA… │ GYJE │ 00:01:08 │ CPU  │🟡 Watch│  │
│  │ 3  │ SELECT * FROM…   │ CI   │ 00:00:45 │ Lock │🔴 Block│  │
│  └────┴──────────────────┴──────┴──────────┴──────┴────────┘  │
├────────────────────────────────────────────────────────────────┤
│  HISTÓRICO DEL DÍA — Top Queries por tiempo de espera (horas)  │
│  [BarChart apilado por hora del día]                            │
│  [Tooltip: query, avg ms, ejecuciones, wait type]              │
└────────────────────────────────────────────────────────────────┘
```

**Badges de estado:**
- `Badge bg="danger"` → query bloqueado o > 3 min.
- `Badge bg="warning"` → query lento (60-180 seg).
- `Badge bg="success"` → normal.

---

### 6.4 Vista 4 — Query Detail (Drill-down)

**Ruta:** `/query/:sessionId` → componente `QueryDetail.jsx`

```
┌────────────────────────────────────────────────────────────────┐
│  ← Volver  |  Sesión #1042 | BD: GYJE | Usuario: sa           │
├────────────────────────────────────────────────────────────────┤
│  CÓDIGO SQL  [📋 Copiar]                                        │
│  [Bloque con react-syntax-highlighter — tema "dark"]           │
│  SELECT INTO siscal_recaudosAyM FROM recaudos WHERE...         │
├──────────────────────┬─────────────────────────────────────────┤
│  ESTADÍSTICAS HOY    │  TENDENCIA (últimos 7 días)             │
│  Ejecuciones: 142    │  [LineChart: avg ms por día]            │
│  Duración avg: 1.2s  │                                         │
│  Duración max: 8.4s  │                                         │
│  CPU acum: 4.2 hrs   │                                         │
│  Lecturas lógicas: 2.1M│                                       │
│  Escrituras: 180K    │                                         │
├──────────────────────┴─────────────────────────────────────────┤
│  DISTRIBUCIÓN DE WAIT TYPES                                     │
│  [BarChart horizontal: I/O 45% / CPU 35% / Lock 20%]          │
├────────────────────────────────────────────────────────────────┤
│  DIAGNÓSTICO — ¿Por qué va lento?                              │
│  🔴 Full Table Scan en tabla recaudos (1.2M filas)             │
│  🟡 Falta índice en columna fecha_documento                    │
│  🟡 Lectura de 2.1M páginas — operación muy costosa en I/O    │
│  ✅ Sin bloqueos externos actualmente                           │
│  ✅ Plan de ejecución estable                                   │
└────────────────────────────────────────────────────────────────┘
```

---

### 6.5 Vista 5 — Anomaly Detection

**Ruta:** `/anomalias` → componente `Anomalies.jsx`

```
┌────────────────────────────────────────────────────────────────┐
│  ANOMALÍAS — Últimas 24 horas   [🔔 Configurar alertas]        │
├────────────────────────────────────────────────────────────────┤
│  Timeline:                                                       │
│  🔴 30 nov 14:00 — CRÍTICA: CPU 82%, wait time +190 hrs        │
│  🟡 01 dic 09:00 — WARNING: I/O elevado por SELECT INTO        │
│  🟡 04 dic 11:30 — WARNING: Locks en tabla recaudos            │
├────────────────────────────────────────────────────────────────┤
│  [AreaChart: línea real vs banda de predicción (±σ)]           │
│  [Zonas rojas donde supera el rango normal]                    │
├────────────────────────────────────────────────────────────────┤
│  CONFIGURACIÓN DE ALERTAS TOAST/SWEETALERT                     │
│  CPU > [80]%            [Toggle 🟢] [Toast ▼]                  │
│  Query > [60]seg        [Toggle 🟢] [SweetAlert ▼]             │
│  Bloqueos > [5]         [Toggle 🟢] [Toast ▼]                  │
│  Deadlock detectado     [Toggle 🟢] [SweetAlert ▼]             │
└────────────────────────────────────────────────────────────────┘
```

---

### 6.6 Vista 6 — Información del Servidor y Bases de Datos *(NUEVA)*

**Ruta:** `/servidor` → componente `ServerInfo.jsx`

**Propósito:** Mostrar toda la información estática y dinámica del servidor SQL Server y de cada base de datos, esencial para diagnosticar problemas de rendimiento.

```
┌────────────────────────────────────────────────────────────────┐
│  🖥️  INFORMACIÓN DEL SERVIDOR — SQL01                          │
├──────────────────────────────┬─────────────────────────────────┤
│  HARDWARE & OS               │  SQL SERVER                     │
│  Nombre: SQL01               │  Versión: SQL Server 2019       │
│  OS: Windows Server 2019     │  Edición: Standard              │
│  CPU: 8 cores / 16 threads   │  Service Pack: CU18             │
│  RAM Total: 64 GB            │  Collation: Modern_Spanish_CI_AS│
│  RAM disponible: 24 GB       │  Puerto: 1433                   │
│  Discos: C:\ D:\             │  Inicio: hace 42 días           │
│  Uptime servidor: 42d 6h     │  Max memory: 48 GB config       │
├──────────────────────────────┴─────────────────────────────────┤
│  BASES DE DATOS — 8 bases monitoreadas                          │
│  ┌──────────────┬────────┬───────┬────────┬────────┬────────┐  │
│  │ Nombre       │ Estado │ Tamaño│ Log %  │ Compat │ Backup │  │
│  ├──────────────┼────────┼───────┼────────┼────────┼────────┤  │
│  │ GYJE         │ 🟢 OK  │ 45 GB │ 23%    │ 150    │ hoy    │  │
│  │ CI           │ 🟢 OK  │ 12 GB │ 45%    │ 150    │ ayer   │  │
│  │ siscal       │ 🟡 Log │ 8 GB  │ 87%    │ 140    │ 3d ago │  │
│  │ tempdb       │ 🟢 OK  │ 2 GB  │ 12%    │ 150    │ N/A    │  │
│  └──────────────┴────────┴───────┴────────┴────────┴────────┘  │
├────────────────────────────────────────────────────────────────┤
│  DETALLE BD SELECCIONADA — GYJE                                 │
│  Tablas: 342 | Índices: 1,205 | Stored Procs: 89               │
│  Fragmentación promedio: 34% ⚠️                                 │
│  Estadísticas desactualizadas: 12 tablas ⚠️                    │
│  Último DBCC CHECKDB: hace 7 días                              │
│  Conexiones activas ahora: 18                                   │
└────────────────────────────────────────────────────────────────┘
```

**Iconos `react-icons`:** `FaServer`, `FaDatabase`, `FaHdd`, `FaMemory`, `FaCogs`, `FaShieldAlt`, `FaExclamationTriangle`, `FaCheckCircle`.

**Toasts automáticos en esta vista:**
- Si el log de una BD supera 85% → toast ⚠️ `"Log de BD [nombre] al 87% — Revisar jobs de mantenimiento"`.
- Si el último backup supera 2 días → toast ⚠️ `"BD [nombre] sin backup hace 3 días"`.

---

## 7. Consultas SQL Server — Backend Python

### 7.1 Información del Servidor

```sql
-- Propiedades del servidor SQL Server
SELECT
    SERVERPROPERTY('ServerName')           AS nombre_servidor,
    SERVERPROPERTY('ProductVersion')       AS version_sql,
    SERVERPROPERTY('ProductLevel')         AS service_pack,
    SERVERPROPERTY('Edition')              AS edicion,
    SERVERPROPERTY('Collation')            AS collation,
    SERVERPROPERTY('IsClustered')          AS es_cluster,
    SERVERPROPERTY('IsHadrEnabled')        AS always_on_habilitado,
    @@LANGUAGE                             AS idioma,
    @@MAX_CONNECTIONS                      AS max_conexiones;

-- Uptime del servicio SQL Server
SELECT
    sqlserver_start_time,
    DATEDIFF(DAY, sqlserver_start_time, GETDATE())    AS dias_activo,
    DATEDIFF(HOUR, sqlserver_start_time, GETDATE())   AS horas_activo
FROM sys.dm_os_sys_info;

-- Configuración de memoria SQL Server
SELECT
    name,
    value_in_use
FROM sys.configurations
WHERE name IN ('max server memory (MB)', 'min server memory (MB)',
               'max degree of parallelism', 'cost threshold for parallelism',
               'optimize for ad hoc workloads');

-- Núcleos de CPU y schedulers
SELECT
    cpu_count                AS nucleos_logicos,
    hyperthread_ratio,
    cpu_count / hyperthread_ratio AS nucleos_fisicos,
    physical_memory_kb / 1024 / 1024 AS ram_total_gb,
    available_physical_memory_kb / 1024 / 1024 AS ram_disponible_gb,
    virtual_memory_in_use_kb / 1024  AS memoria_virtual_mb
FROM sys.dm_os_sys_info;
```

### 7.2 Información de Bases de Datos

```sql
-- Listado de bases de datos con estado, tamaño y backup
SELECT
    d.database_id,
    d.name                                              AS nombre_bd,
    d.state_desc                                        AS estado,
    d.recovery_model_desc                               AS modelo_recuperacion,
    d.compatibility_level,
    d.collation_name,
    d.is_read_only,
    d.is_auto_shrink_on,
    d.is_auto_update_stats_on,
    -- Tamaño total
    ROUND(SUM(mf.size) * 8.0 / 1024 / 1024, 2)        AS tamanio_total_gb,
    -- Último backup completo
    MAX(bs.backup_finish_date)                          AS ultimo_backup_completo,
    DATEDIFF(HOUR, MAX(bs.backup_finish_date), GETDATE()) AS horas_sin_backup
FROM sys.databases d
LEFT JOIN sys.master_files mf ON d.database_id = mf.database_id
LEFT JOIN msdb.dbo.backupset bs ON d.name = bs.database_name
    AND bs.type = 'D'
WHERE d.database_id > 4  -- excluir BDs del sistema
GROUP BY d.database_id, d.name, d.state_desc, d.recovery_model_desc,
         d.compatibility_level, d.collation_name, d.is_read_only,
         d.is_auto_shrink_on, d.is_auto_update_stats_on
ORDER BY tamanio_total_gb DESC;

-- Espacio usado vs disponible por base de datos
SELECT
    DB_NAME(database_id)                               AS nombre_bd,
    file_id,
    type_desc,
    name                                               AS nombre_archivo,
    physical_name                                      AS ruta_fisica,
    ROUND(size * 8.0 / 1024, 2)                       AS tamanio_mb,
    ROUND(FILEPROPERTY(name, 'SpaceUsed') * 8.0/1024, 2) AS usado_mb,
    ROUND((size - FILEPROPERTY(name,'SpaceUsed')) * 8.0/1024, 2) AS libre_mb,
    ROUND(100.0 * FILEPROPERTY(name,'SpaceUsed') / NULLIF(size,0), 2) AS pct_uso
FROM sys.master_files
ORDER BY nombre_bd, type_desc;

-- Fragmentación de índices por base de datos
SELECT
    DB_NAME()                                           AS base_datos,
    OBJECT_NAME(i.object_id)                           AS tabla,
    i.name                                             AS indice,
    ips.index_type_desc,
    ROUND(ips.avg_fragmentation_in_percent, 2)         AS fragmentacion_pct,
    ips.page_count
FROM sys.dm_db_index_physical_stats(DB_ID(), NULL, NULL, NULL, 'LIMITED') ips
JOIN sys.indexes i ON ips.object_id = i.object_id AND ips.index_id = i.index_id
WHERE ips.avg_fragmentation_in_percent > 10
  AND ips.page_count > 100
ORDER BY fragmentacion_pct DESC;
```

### 7.3 Queries Activos en Tiempo Real

```sql
-- Sesiones activas con todo el detalle para diagnóstico
SELECT
    r.session_id,
    r.start_time,
    DATEDIFF(SECOND, r.start_time, GETDATE())          AS duracion_seg,
    r.status,
    r.command,
    r.wait_type,
    r.wait_time / 1000.0                               AS wait_seg,
    r.last_wait_type,
    r.blocking_session_id,
    r.cpu_time,
    r.logical_reads,
    r.writes,
    r.granted_query_memory * 8 / 1024                 AS memoria_concedida_mb,
    r.percent_complete,
    DB_NAME(r.database_id)                             AS base_datos,
    s.login_name                                       AS usuario,
    s.host_name                                        AS equipo_cliente,
    s.program_name                                     AS aplicacion,
    s.client_interface_name,
    s.login_time,
    SUBSTRING(t.text, 1, 500)                          AS sql_preview,
    t.text                                             AS sql_completo
FROM sys.dm_exec_requests r
JOIN sys.dm_exec_sessions s ON r.session_id = s.session_id
CROSS APPLY sys.dm_exec_sql_text(r.sql_handle) t
WHERE r.session_id != @@SPID
  AND s.is_user_process = 1
ORDER BY duracion_seg DESC;
```

### 7.4 Bloqueos y Deadlocks

```sql
-- Cadena de bloqueos completa (quién bloquea a quién)
SELECT
    bloqueante.session_id                              AS sesion_bloqueante,
    bloqueado.session_id                               AS sesion_bloqueada,
    DATEDIFF(SECOND, bloqueado.start_time, GETDATE())  AS seg_bloqueado,
    bloqueado.wait_type,
    bloqueado.wait_time / 1000.0                       AS wait_seg,
    DB_NAME(bloqueado.database_id)                     AS base_datos,
    s_bloqueante.login_name                            AS usuario_bloqueante,
    s_bloqueado.login_name                             AS usuario_bloqueado,
    s_bloqueante.host_name                             AS equipo_bloqueante,
    s_bloqueado.host_name                              AS equipo_bloqueado,
    SUBSTRING(t_bloqueante.text, 1, 300)               AS sql_bloqueante,
    SUBSTRING(t_bloqueado.text, 1, 300)                AS sql_bloqueado
FROM sys.dm_exec_requests bloqueado
JOIN sys.dm_exec_requests bloqueante
    ON bloqueado.blocking_session_id = bloqueante.session_id
JOIN sys.dm_exec_sessions s_bloqueante ON bloqueante.session_id = s_bloqueante.session_id
JOIN sys.dm_exec_sessions s_bloqueado  ON bloqueado.session_id  = s_bloqueado.session_id
CROSS APPLY sys.dm_exec_sql_text(bloqueante.sql_handle) t_bloqueante
CROSS APPLY sys.dm_exec_sql_text(bloqueado.sql_handle)  t_bloqueado
WHERE bloqueado.blocking_session_id > 0;

-- Historial de deadlocks (System Health Extended Events)
SELECT
    xdr.value('@timestamp', 'datetime2')               AS fecha_deadlock,
    xdr.query('.')                                     AS xml_deadlock_completo
FROM (
    SELECT CAST(target_data AS XML) AS target_data
    FROM sys.dm_xe_session_targets xst
    JOIN sys.dm_xe_sessions xs ON xs.address = xst.event_session_address
    WHERE xs.name = 'system_health'
      AND xst.target_name = 'ring_buffer'
) AS data
CROSS APPLY target_data.nodes('//RingBufferTarget/event[@name="xml_deadlock_report"]') AS xdt(xdr)
ORDER BY fecha_deadlock DESC;
```

### 7.5 Top SQL por Consumo

```sql
-- Top queries por CPU acumulado (caché del plan)
SELECT TOP 20
    qs.execution_count,
    qs.total_worker_time / qs.execution_count / 1000   AS avg_cpu_ms,
    qs.total_elapsed_time / qs.execution_count / 1000  AS avg_duracion_ms,
    qs.total_logical_reads / qs.execution_count        AS avg_lecturas,
    qs.total_logical_writes / qs.execution_count       AS avg_escrituras,
    qs.total_physical_reads / qs.execution_count       AS avg_lecturas_fisicas,
    qs.creation_time                                   AS plan_creado,
    qs.last_execution_time                             AS ultima_ejecucion,
    DB_NAME(qt.dbid)                                   AS base_datos,
    SUBSTRING(qt.text, 1, 300)                         AS sql_preview,
    qt.text                                            AS sql_completo
FROM sys.dm_exec_query_stats qs
CROSS APPLY sys.dm_exec_sql_text(qs.sql_handle) qt
ORDER BY qs.total_worker_time DESC;

-- Wait Types del servidor — para donut chart
SELECT TOP 15
    wait_type,
    wait_time_ms / 1000.0                             AS wait_seg,
    waiting_tasks_count,
    ROUND(100.0 * wait_time_ms / SUM(wait_time_ms) OVER(), 2) AS pct
FROM sys.dm_os_wait_stats
WHERE wait_type NOT IN (
    'SLEEP_TASK','BROKER_TO_FLUSH','BROKER_TASK_STOP','CLR_AUTO_EVENT',
    'DISPATCHER_QUEUE_SEMAPHORE','FT_IFTS_SCHEDULER_IDLE_WAIT',
    'HADR_FILESTREAM_IOMGR_IOCOMPLETION','HADR_WORK_QUEUE',
    'LAZYWRITER_SLEEP','LOGMGR_QUEUE','ONDEMAND_TASK_QUEUE',
    'REQUEST_FOR_DEADLOCK_SEARCH','RESOURCE_QUEUE','SERVER_IDLE_CHECK',
    'SLEEP_DBSTARTUP','SLEEP_DBRECOVER','SLEEP_MASTERDBREADY',
    'SLEEP_MASTERMDREADY','SLEEP_MASTERUPGRADED','SLEEP_MSDBSTARTUP',
    'SLEEP_SYSTEMTASK','SLEEP_TEMPDBSTARTUP','SNI_HTTP_ACCEPT',
    'SP_SERVER_DIAGNOSTICS_SLEEP','SQLTRACE_BUFFER_FLUSH','WAITFOR',
    'XE_DISPATCHER_WAIT','XE_TIMER_EVENT','WAITFOR','WAIT_XTP_OFFLINE_CKPT_NEW_LOG'
)
ORDER BY wait_time_ms DESC;
```

### 7.6 Métricas del OS desde Python

```python
# collectors/os_collector.py
import psutil
import wmi  # solo Windows

def obtener_metricas_os():
    cpu_pct = psutil.cpu_percent(interval=1, percpu=False)
    mem = psutil.virtual_memory()
    discos = []
    for particion in psutil.disk_partitions():
        try:
            uso = psutil.disk_usage(particion.mountpoint)
            io = psutil.disk_io_counters(perdisk=True).get(particion.device.replace('\\\\','').replace(':','').strip())
            discos.append({
                "unidad": particion.mountpoint,
                "total_gb": round(uso.total / 1e9, 2),
                "usado_gb": round(uso.used / 1e9, 2),
                "libre_gb": round(uso.free / 1e9, 2),
                "pct_uso": uso.percent,
            })
        except PermissionError:
            continue

    return {
        "cpu_pct": cpu_pct,
        "cpu_por_nucleo": psutil.cpu_percent(percpu=True),
        "ram_total_gb": round(mem.total / 1e9, 2),
        "ram_usada_gb": round(mem.used / 1e9, 2),
        "ram_pct": mem.percent,
        "ram_disponible_gb": round(mem.available / 1e9, 2),
        "discos": discos,
        "conexiones_red": len(psutil.net_connections()),
    }
```

---

## 8. Arquitectura Técnica

### Estructura de Carpetas — Frontend

```
sql-monitor-frontend/
├── public/
├── src/
│   ├── App.jsx                        # Router principal
│   ├── index.js
│   ├── pages/
│   │   ├── Dashboard.jsx              # Vista 1 — Home
│   │   ├── Resources.jsx              # Vista 2 — CPU & Recursos
│   │   ├── TopSQL.jsx                 # Vista 3 — Top Statements
│   │   ├── QueryDetail.jsx            # Vista 4 — Drill-down
│   │   ├── Anomalies.jsx              # Vista 5 — Anomaly Detection
│   │   └── ServerInfo.jsx             # Vista 6 — Info Servidor y BDs
│   ├── components/
│   │   ├── layout/
│   │   │   ├── Navbar.jsx             # Barra de navegación
│   │   │   ├── Sidebar.jsx            # Menú lateral
│   │   │   └── ToastContainer.jsx     # Contenedor de toasts
│   │   ├── charts/
│   │   │   ├── GaugeCard.jsx          # Tarjeta con gauge circular
│   │   │   ├── RealtimeAreaChart.jsx  # Área chart tiempo real
│   │   │   ├── WaitTypeDonut.jsx      # Donut tipos de espera
│   │   │   └── TopSqlBarChart.jsx     # Barras apiladas Top SQL
│   │   ├── tables/
│   │   │   ├── ActiveSessionsTable.jsx # Tabla sesiones vivas
│   │   │   ├── DatabasesTable.jsx      # Tabla bases de datos
│   │   │   └── BlockingChainTable.jsx  # Tabla cadena de bloqueos
│   │   └── ui/
│   │       ├── StatusBadge.jsx         # Badge verde/amarillo/rojo
│   │       ├── SqlCodeBlock.jsx        # SQL con highlighting
│   │       └── AlertPanel.jsx          # Panel de alertas activas
│   ├── hooks/
│   │   ├── useWebSocket.js             # WebSocket tiempo real
│   │   ├── useAlertToast.js            # Lógica de toasts
│   │   └── useMetricsHistory.js        # Histórico via REST
│   ├── services/
│   │   ├── api.js                      # Axios REST al backend
│   │   └── websocket.js                # Cliente WebSocket
│   └── utils/
│       ├── alertas.js                  # SweetAlert2 helpers
│       ├── formatters.js               # Formateo de números/fechas
│       └── thresholds.js               # Constantes de umbrales
```

### Estructura de Carpetas — Backend

```
sql-monitor-backend/
├── main.py                            # FastAPI + WebSocket server
├── config.py                          # Configuración BD, umbrales
├── collectors/
│   ├── os_collector.py                # CPU, Memoria, Disco (psutil)
│   ├── sql_collector.py               # Top SQL, Query stats
│   ├── sessions_collector.py          # Sesiones activas en tiempo real
│   ├── waits_collector.py             # Wait types
│   ├── blocks_collector.py            # Bloqueos y cadena de bloqueos
│   ├── deadlock_collector.py          # Historial deadlocks
│   └── server_info_collector.py       # Info servidor y BDs
├── websocket/
│   └── broadcaster.py                 # Broadcast a todos los clientes WS
├── anomaly/
│   └── detector.py                    # Baseline + detección de anomalías
└── api/
    ├── resources.py                   # GET /api/resources/history
    ├── queries.py                     # GET /api/top-sql
    ├── sessions.py                    # GET /api/sessions/active
    ├── blocks.py                      # GET /api/blocks
    └── server.py                      # GET /api/server-info
```

---

## 9. Flujo de Datos en Tiempo Real

```
SQL Server (sys.dm_exec_* / sys.dm_os_*)
         │
         │ pyodbc — cada 3-5 seg (async)
         ▼
Python Collectors (FastAPI + asyncio)
         │
         ├── WebSocket /ws/realtime  ──────► React useWebSocket()
         │     └── payload: { cpu, memoria, sesiones,         │
         │                    wait_types, bloqueos }           │
         │                                                     ▼
         ├── REST GET /api/top-sql   ──────► useQuery (react-query)
         ├── REST GET /api/server-info ────► ServerInfo.jsx
         ├── REST GET /api/blocks  ────────► BlockingChainTable
         └── REST GET /api/resources/history► RealtimeAreaChart
                                             │
                                             ▼
                                    useAlertToast.js
                                    ├── toast ⚠️ Warning
                                    ├── toast 🔴 Error
                                    └── SweetAlert2 🔴 Critical
```

---

## 10. Mejoras de UX vs DPA Original

| Aspecto | DPA SolarWinds | SQL Monitor Mejorado |
|---------|---------------|----------------------|
| Latencia de datos | 1-5 minutos | < 5 segundos (WebSocket) |
| Curva de aprendizaje | Alta (menús complejos) | Baja (dashboard único) |
| Correlación SQL + OS | 2 pantallas distintas | Vista unificada |
| Alertas | Email diferido | Toast instantáneo + SweetAlert2 |
| Acceso al detalle | 4-5 clics | 1-2 clics |
| Legibilidad de queries | Hash o nombre truncado | Syntax highlight + tooltip |
| Info del servidor/BD | Pantalla separada difícil | Vista 6 integrada y clara |
| Bloqueos / Deadlocks | Requiere configuración | Detección automática siempre activa |
| Responsive / móvil | No | Sí (Bootstrap 5 responsivo) |
| Personalización alertas | Limitada | Umbrales configurables por usuario |
| Iconografía | Anticuada | react-icons moderna y semántica |

---

## 11. Prioridad de Implementación

| Fase | Vista / Componente | Prioridad |
|------|--------------------|-----------|
| 1 | WebSocket backend + hook `useWebSocket` | 🔴 Alta |
| 2 | Dashboard Principal + Gauges + Toast alerts | 🔴 Alta |
| 3 | CPU & Recursos en tiempo real | 🔴 Alta |
| 4 | Top SQL Statements live + tabla sesiones | 🔴 Alta |
| 5 | Vista Servidor & Bases de Datos | 🟡 Media |
| 6 | Query Detail drill-down | 🟡 Media |
| 7 | Bloqueos y cadena de deadlocks | 🟡 Media |
| 8 | Anomaly Detection + configuración alertas | 🟡 Media |
| 9 | Exportación CSV/PDF + reportes históricos | 🟢 Baja |

---

---

## 12. Componentes Gráficos — Código JSX con Recharts

Esta sección contiene el código funcional listo para usar de cada gráfico del proyecto. Todos usan **Recharts** con datos de ejemplo que se reemplazan por los datos reales del WebSocket o la API REST.

---

### 12.1 Gauge de CPU / Memoria / Disco — `GaugeCard.jsx`

Muestra el porcentaje actual con color dinámico (verde → amarillo → rojo según umbral).

```jsx
// components/charts/GaugeCard.jsx
import { RadialBarChart, RadialBar, PolarAngleAxis } from 'recharts';
import { FaCpu, FaMemory, FaHdd } from 'react-icons/fa';
import { Card, Badge } from 'react-bootstrap';

const iconosPorTipo = { cpu: FaCpu, memoria: FaMemory, disco: FaHdd };

const colorPorValor = (valor, warnThreshold = 80, critThreshold = 90) => {
  if (valor >= critThreshold) return '#dc3545'; // rojo Bootstrap danger
  if (valor >= warnThreshold) return '#ffc107'; // amarillo Bootstrap warning
  return '#198754';                              // verde Bootstrap success
};

const badgePorValor = (valor, w = 80, c = 90) => {
  if (valor >= c) return 'danger';
  if (valor >= w) return 'warning';
  return 'success';
};

export default function GaugeCard({
  titulo = 'CPU',
  valor = 0,
  unidad = '%',
  tipo = 'cpu',
  warnThreshold = 80,
  critThreshold = 90,
}) {
  const Icono = iconosPorTipo[tipo] || FaCpu;
  const color = colorPorValor(valor, warnThreshold, critThreshold);
  const data = [{ value: valor }];

  return (
    <Card className="h-100 shadow-sm text-center">
      <Card.Body className="d-flex flex-column align-items-center justify-content-center">
        <div className="d-flex align-items-center gap-2 mb-2">
          <Icono color={color} size={18} />
          <span className="fw-semibold text-muted">{titulo}</span>
        </div>

        <RadialBarChart
          width={150} height={150}
          cx={75} cy={75}
          innerRadius={45} outerRadius={70}
          startAngle={180} endAngle={0}
          data={data}
        >
          <PolarAngleAxis type="number" domain={[0, 100]} tick={false} />
          <RadialBar
            dataKey="value"
            cornerRadius={6}
            fill={color}
            background={{ fill: '#e9ecef' }}
          />
        </RadialBarChart>

        <div style={{ marginTop: -55 }}>
          <span style={{ fontSize: 28, fontWeight: 700, color }}>{valor}</span>
          <span className="text-muted" style={{ fontSize: 14 }}>{unidad}</span>
        </div>

        <div style={{ marginTop: 40 }}>
          <Badge bg={badgePorValor(valor, warnThreshold, critThreshold)}>
            {valor >= critThreshold ? 'CRÍTICO' : valor >= warnThreshold ? 'ADVERTENCIA' : 'NORMAL'}
          </Badge>
        </div>
      </Card.Body>
    </Card>
  );
}

// Uso en Dashboard.jsx:
// <GaugeCard titulo="CPU" valor={cpuPct} tipo="cpu" />
// <GaugeCard titulo="Memoria" valor={memPct} tipo="memoria" warnThreshold={85} critThreshold={95} />
// <GaugeCard titulo="Disco" valor={discoPct} tipo="disco" warnThreshold={85} critThreshold={95} />
```

---

### 12.2 Gráfica de Área en Tiempo Real — `RealtimeAreaChart.jsx`

Muestra las últimas N muestras de CPU, Memoria u otra métrica con líneas de umbral. El array de datos crece con cada tick del WebSocket (ventana deslizante de 60 puntos).

```jsx
// components/charts/RealtimeAreaChart.jsx
import {
  AreaChart, Area, XAxis, YAxis, CartesianGrid,
  Tooltip, ReferenceLine, ResponsiveContainer, Legend
} from 'recharts';
import { Card } from 'react-bootstrap';

// Datos de ejemplo (se reemplazan por el estado del WebSocket)
const datosEjemplo = Array.from({ length: 30 }, (_, i) => ({
  tiempo: `${String(i).padStart(2, '0')}:${String(Math.floor(Math.random() * 60)).padStart(2,'0')}`,
  cpu: Math.round(30 + Math.random() * 50),
  memoria: Math.round(55 + Math.random() * 30),
}));

export default function RealtimeAreaChart({
  datos = datosEjemplo,
  series = [
    { key: 'cpu',     nombre: 'CPU %',      color: '#0d6efd' },
    { key: 'memoria', nombre: 'Memoria %',  color: '#6f42c1' },
  ],
  warnLevel = 80,
  critLevel = 90,
  titulo = 'CPU & Memoria en Tiempo Real',
  yDomain = [0, 100],
}) {
  return (
    <Card className="shadow-sm mb-4">
      <Card.Header className="fw-semibold">{titulo}</Card.Header>
      <Card.Body>
        <ResponsiveContainer width="100%" height={260}>
          <AreaChart data={datos} margin={{ top: 10, right: 20, left: 0, bottom: 0 }}>
            <defs>
              {series.map(s => (
                <linearGradient key={s.key} id={`grad_${s.key}`} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%"  stopColor={s.color} stopOpacity={0.3} />
                  <stop offset="95%" stopColor={s.color} stopOpacity={0.02} />
                </linearGradient>
              ))}
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#dee2e6" />
            <XAxis dataKey="tiempo" tick={{ fontSize: 11 }} interval="preserveStartEnd" />
            <YAxis domain={yDomain} tick={{ fontSize: 11 }} unit="%" />
            <Tooltip
              formatter={(val, name) => [`${val}%`, name]}
              contentStyle={{ fontSize: 12, borderRadius: 6 }}
            />
            <Legend iconType="circle" />
            {/* Líneas de umbral */}
            <ReferenceLine y={warnLevel} stroke="#ffc107" strokeDasharray="6 3"
              label={{ value: `⚠ ${warnLevel}%`, fill: '#ffc107', fontSize: 11, position: 'insideTopRight' }} />
            <ReferenceLine y={critLevel} stroke="#dc3545" strokeDasharray="6 3"
              label={{ value: `🔴 ${critLevel}%`, fill: '#dc3545', fontSize: 11, position: 'insideTopRight' }} />
            {series.map(s => (
              <Area
                key={s.key}
                type="monotone"
                dataKey={s.key}
                name={s.nombre}
                stroke={s.color}
                strokeWidth={2}
                fill={`url(#grad_${s.key})`}
                dot={false}
                activeDot={{ r: 4 }}
                isAnimationActive={false}  // desactivado para tiempo real fluido
              />
            ))}
          </AreaChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card>
  );
}

// Uso en Resources.jsx:
// <RealtimeAreaChart datos={historialCPU} series={[{ key:'cpu', nombre:'CPU %', color:'#0d6efd' }]}
//   titulo="CPU en Tiempo Real" warnLevel={80} critLevel={90} />
```

---

### 12.3 Gráfica de Líneas Dobles — Disk I/O Read vs Write

```jsx
// components/charts/DiskIOChart.jsx
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid,
  Tooltip, Legend, ResponsiveContainer
} from 'recharts';
import { Card } from 'react-bootstrap';
import { FaHdd } from 'react-icons/fa';

const datosEjemplo = Array.from({ length: 30 }, (_, i) => ({
  tiempo: `${i}s`,
  lecturas_mbs: parseFloat((Math.random() * 80).toFixed(1)),
  escrituras_mbs: parseFloat((Math.random() * 40).toFixed(1)),
}));

export default function DiskIOChart({ datos = datosEjemplo }) {
  return (
    <Card className="shadow-sm mb-4">
      <Card.Header className="d-flex align-items-center gap-2 fw-semibold">
        <FaHdd color="#6c757d" /> Disk I/O — Lectura vs Escritura (MB/s)
      </Card.Header>
      <Card.Body>
        <ResponsiveContainer width="100%" height={220}>
          <LineChart data={datos} margin={{ top: 5, right: 20, left: 0, bottom: 5 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#dee2e6" />
            <XAxis dataKey="tiempo" tick={{ fontSize: 11 }} interval="preserveStartEnd" />
            <YAxis tick={{ fontSize: 11 }} unit=" MB/s" />
            <Tooltip formatter={(v, n) => [`${v} MB/s`, n]} contentStyle={{ fontSize: 12 }} />
            <Legend iconType="circle" />
            <Line type="monotone" dataKey="lecturas_mbs"  name="Lecturas"   stroke="#0dcaf0"
              strokeWidth={2} dot={false} isAnimationActive={false} />
            <Line type="monotone" dataKey="escrituras_mbs" name="Escrituras" stroke="#fd7e14"
              strokeWidth={2} dot={false} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card>
  );
}
```

---

### 12.4 Donut de Wait Types — `WaitTypeDonut.jsx`

Muestra la distribución de tipos de espera (CPU, I/O, Locks, Memory, Network) como porcentaje del total.

```jsx
// components/charts/WaitTypeDonut.jsx
import { PieChart, Pie, Cell, Tooltip, Legend, ResponsiveContainer } from 'recharts';
import { Card } from 'react-bootstrap';

const COLORES = {
  'CPU':     '#0d6efd',
  'DISK IO': '#fd7e14',
  'LOCK':    '#dc3545',
  'MEMORY':  '#6f42c1',
  'NETWORK': '#20c997',
  'OTHER':   '#adb5bd',
};

// Datos de ejemplo — llegan del endpoint /api/waits
const datosEjemplo = [
  { wait_type: 'CPU',     pct: 38 },
  { wait_type: 'DISK IO', pct: 27 },
  { wait_type: 'LOCK',    pct: 18 },
  { wait_type: 'MEMORY',  pct: 10 },
  { wait_type: 'NETWORK', pct:  4 },
  { wait_type: 'OTHER',   pct:  3 },
];

const etiquetaPersonalizada = ({ cx, cy, midAngle, outerRadius, percent }) => {
  const RAD = Math.PI / 180;
  const x = cx + (outerRadius + 20) * Math.cos(-midAngle * RAD);
  const y = cy + (outerRadius + 20) * Math.sin(-midAngle * RAD);
  if (percent < 0.05) return null;
  return (
    <text x={x} y={y} fill="#495057" textAnchor="middle" dominantBaseline="central" fontSize={12}>
      {`${(percent * 100).toFixed(0)}%`}
    </text>
  );
};

export default function WaitTypeDonut({ datos = datosEjemplo }) {
  return (
    <Card className="shadow-sm mb-4">
      <Card.Header className="fw-semibold">Distribución de Wait Types</Card.Header>
      <Card.Body>
        <ResponsiveContainer width="100%" height={260}>
          <PieChart>
            <Pie
              data={datos}
              dataKey="pct"
              nameKey="wait_type"
              cx="50%" cy="50%"
              innerRadius={55} outerRadius={90}
              labelLine={false}
              label={etiquetaPersonalizada}
            >
              {datos.map((entry) => (
                <Cell key={entry.wait_type}
                  fill={COLORES[entry.wait_type] || COLORES['OTHER']} />
              ))}
            </Pie>
            <Tooltip formatter={(val, name) => [`${val}%`, name]}
              contentStyle={{ fontSize: 12, borderRadius: 6 }} />
            <Legend iconType="circle" formatter={(v) => (
              <span style={{ fontSize: 12 }}>{v}</span>
            )} />
          </PieChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card>
  );
}
```

---

### 12.5 Top SQL — Barras Apiladas por Hora — `TopSqlBarChart.jsx`

Replica y mejora la gráfica principal de DPA: barras apiladas por hora del día, cada color es una sentencia SQL.

```jsx
// components/charts/TopSqlBarChart.jsx
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid,
  Tooltip, Legend, ResponsiveContainer, Cell
} from 'recharts';
import { Card } from 'react-bootstrap';

// Colores para hasta 12 sentencias distintas
const PALETA = [
  '#0d6efd','#198754','#dc3545','#ffc107','#6f42c1',
  '#0dcaf0','#fd7e14','#20c997','#d63384','#6c757d',
  '#0d3b66','#f72585',
];

// Datos de ejemplo — llegan del endpoint /api/top-sql/hourly
const datosEjemplo = [
  { hora: '08:00', 'SELECT INTO siscal': 12, 'PRC_ACC_MAIL': 8,  'GYJ Factura': 5  },
  { hora: '09:00', 'SELECT INTO siscal': 18, 'PRC_ACC_MAIL': 14, 'GYJ Factura': 9  },
  { hora: '10:00', 'SELECT INTO siscal': 35, 'PRC_ACC_MAIL': 20, 'GYJ Factura': 15 },
  { hora: '11:00', 'SELECT INTO siscal': 42, 'PRC_ACC_MAIL': 18, 'GYJ Factura': 12 },
  { hora: '12:00', 'SELECT INTO siscal': 28, 'PRC_ACC_MAIL': 10, 'GYJ Factura': 8  },
  { hora: '13:00', 'SELECT INTO siscal': 15, 'PRC_ACC_MAIL': 7,  'GYJ Factura': 4  },
  { hora: '14:00', 'SELECT INTO siscal': 55, 'PRC_ACC_MAIL': 30, 'GYJ Factura': 20 },
  { hora: '15:00', 'SELECT INTO siscal': 48, 'PRC_ACC_MAIL': 25, 'GYJ Factura': 18 },
  { hora: '16:00', 'SELECT INTO siscal': 30, 'PRC_ACC_MAIL': 15, 'GYJ Factura': 10 },
  { hora: '17:00', 'SELECT INTO siscal': 20, 'PRC_ACC_MAIL': 12, 'GYJ Factura': 7  },
];

const tooltipPersonalizado = ({ active, payload, label }) => {
  if (!active || !payload?.length) return null;
  const total = payload.reduce((s, p) => s + (p.value || 0), 0);
  return (
    <div style={{ background: '#fff', border: '1px solid #dee2e6',
      borderRadius: 8, padding: '10px 14px', fontSize: 12, maxWidth: 260 }}>
      <p className="fw-bold mb-1">🕐 {label}</p>
      {payload.map((p) => (
        <div key={p.name} className="d-flex justify-content-between gap-3">
          <span style={{ color: p.color }}>■ {p.name}</span>
          <span className="fw-semibold">{p.value} min</span>
        </div>
      ))}
      <hr className="my-1" />
      <div className="d-flex justify-content-between">
        <span className="text-muted">Total</span>
        <span className="fw-bold">{total} min</span>
      </div>
    </div>
  );
};

export default function TopSqlBarChart({ datos = datosEjemplo }) {
  // Extrae los nombres de las sentencias (todas las keys excepto 'hora')
  const sentencias = Object.keys(datos[0] || {}).filter(k => k !== 'hora');

  return (
    <Card className="shadow-sm mb-4">
      <Card.Header className="fw-semibold">
        Top SQL — Tiempo de Espera por Hora (minutos acumulados)
      </Card.Header>
      <Card.Body>
        <ResponsiveContainer width="100%" height={300}>
          <BarChart data={datos} margin={{ top: 10, right: 20, left: 0, bottom: 5 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#dee2e6" vertical={false} />
            <XAxis dataKey="hora" tick={{ fontSize: 11 }} />
            <YAxis tick={{ fontSize: 11 }} unit=" min" />
            <Tooltip content={tooltipPersonalizado} />
            <Legend iconType="square" wrapperStyle={{ fontSize: 11 }} />
            {sentencias.map((nombre, i) => (
              <Bar key={nombre} dataKey={nombre} stackId="a"
                fill={PALETA[i % PALETA.length]} radius={i === sentencias.length - 1 ? [4,4,0,0] : [0,0,0,0]} />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card>
  );
}
```

---

### 12.6 Gráfica de Anomalías — Banda de Predicción — `AnomalyChart.jsx`

Muestra la línea real vs. la banda de predicción (±σ), con zonas rojas donde hay anomalía crítica.

```jsx
// components/charts/AnomalyChart.jsx
import {
  ComposedChart, Area, Line, XAxis, YAxis,
  CartesianGrid, Tooltip, Legend, ResponsiveContainer, ReferenceLine
} from 'recharts';
import { Card, Badge } from 'react-bootstrap';

// Datos de ejemplo — baseline ± desviación estándar vs. valor real
const datosEjemplo = [
  { dia: 'Nov 26', real: 13,  predicho: 30, min_pred: 15, max_pred: 45 },
  { dia: 'Nov 27', real: 63,  predicho: 35, min_pred: 20, max_pred: 50 },
  { dia: 'Nov 28', real: 53,  predicho: 38, min_pred: 22, max_pred: 54 },
  { dia: 'Nov 29', real: 55,  predicho: 40, min_pred: 25, max_pred: 55 },
  { dia: 'Nov 30', real: 69,  predicho: 36, min_pred: 20, max_pred: 52 }, // anomalía
  { dia: 'Dic 1',  real: 65,  predicho: 38, min_pred: 22, max_pred: 54 },
  { dia: 'Dic 2',  real: 58,  predicho: 40, min_pred: 24, max_pred: 56 },
  { dia: 'Dic 3',  real: 65,  predicho: 39, min_pred: 23, max_pred: 55 },
  { dia: 'Dic 4',  real: 53,  predicho: 37, min_pred: 21, max_pred: 53 },
];

export default function AnomalyChart({ datos = datosEjemplo, umbralCritico = 60 }) {
  const anomalias = datos.filter(d => d.real > d.max_pred);

  return (
    <Card className="shadow-sm mb-4">
      <Card.Header className="d-flex justify-content-between align-items-center fw-semibold">
        <span>Detección de Anomalías — Wait Time Real vs. Predicción</span>
        <div className="d-flex gap-2">
          {anomalias.length > 0
            ? <Badge bg="danger">🔴 {anomalias.length} anomalía{anomalias.length > 1 ? 's' : ''}</Badge>
            : <Badge bg="success">✅ Sin anomalías</Badge>}
        </div>
      </Card.Header>
      <Card.Body>
        <ResponsiveContainer width="100%" height={300}>
          <ComposedChart data={datos} margin={{ top: 10, right: 20, left: 0, bottom: 5 }}>
            <defs>
              <linearGradient id="gradBanda" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%"  stopColor="#0d6efd" stopOpacity={0.15} />
                <stop offset="95%" stopColor="#0d6efd" stopOpacity={0.03} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#dee2e6" />
            <XAxis dataKey="dia" tick={{ fontSize: 11 }} />
            <YAxis tick={{ fontSize: 11 }} unit=" hrs" />
            <Tooltip contentStyle={{ fontSize: 12, borderRadius: 6 }}
              formatter={(val, name) => [`${val} hrs`, name]} />
            <Legend iconType="circle" wrapperStyle={{ fontSize: 12 }} />

            {/* Banda de predicción (área entre min y max) */}
            <Area type="monotone" dataKey="max_pred" name="Límite superior"
              stroke="none" fill="url(#gradBanda)" legendType="none" />
            <Area type="monotone" dataKey="min_pred" name="Límite inferior"
              stroke="none" fill="#fff" legendType="none" />

            {/* Línea de baseline predicho */}
            <Line type="monotone" dataKey="predicho" name="Predicción baseline"
              stroke="#0d6efd" strokeWidth={2} strokeDasharray="5 3"
              dot={false} isAnimationActive={false} />

            {/* Línea real */}
            <Line type="monotone" dataKey="real" name="Wait Time Real"
              stroke="#dc3545" strokeWidth={2.5}
              dot={(props) => {
                const { cx, cy, payload } = props;
                const esAnomalia = payload.real > payload.max_pred;
                return esAnomalia
                  ? <circle key={`dot-${payload.dia}`} cx={cx} cy={cy} r={6}
                      fill="#dc3545" stroke="#fff" strokeWidth={2} />
                  : <circle key={`dot-${payload.dia}`} cx={cx} cy={cy} r={3}
                      fill="#dc3545" />;
              }}
              isAnimationActive={false}
            />

            {/* Línea de umbral crítico */}
            <ReferenceLine y={umbralCritico} stroke="#fd7e14" strokeDasharray="4 2"
              label={{ value: `Umbral crítico (${umbralCritico}h)`, fill: '#fd7e14',
                fontSize: 11, position: 'insideTopLeft' }} />
          </ComposedChart>
        </ResponsiveContainer>

        {/* Tabla de anomalías detectadas */}
        {anomalias.length > 0 && (
          <div className="mt-3">
            <p className="text-muted small fw-semibold mb-2">Días con anomalía detectada:</p>
            {anomalias.map(a => (
              <div key={a.dia} className="d-flex align-items-center gap-2 mb-1">
                <Badge bg="danger">🔴</Badge>
                <span className="small">
                  <strong>{a.dia}</strong> — Real: {a.real}h | Esperado: {a.predicho}h
                  (límite máx: {a.max_pred}h) → Exceso: +{a.real - a.max_pred}h
                </span>
              </div>
            ))}
          </div>
        )}
      </Card.Body>
    </Card>
  );
}
```

---

### 12.7 Gráfica de Conexiones Activas y Bloqueadas — `ConnectionsChart.jsx`

```jsx
// components/charts/ConnectionsChart.jsx
import {
  AreaChart, Area, XAxis, YAxis, CartesianGrid,
  Tooltip, Legend, ResponsiveContainer, ReferenceLine
} from 'recharts';
import { Card } from 'react-bootstrap';
import { FaNetworkWired } from 'react-icons/fa';

const datosEjemplo = Array.from({ length: 20 }, (_, i) => ({
  tiempo: `${i * 15}s`,
  total:      Math.round(40 + Math.random() * 20),
  bloqueadas: Math.round(Math.random() * 8),
  en_espera:  Math.round(Math.random() * 15),
}));

export default function ConnectionsChart({ datos = datosEjemplo, umbralBloqueo = 10 }) {
  return (
    <Card className="shadow-sm mb-4">
      <Card.Header className="d-flex align-items-center gap-2 fw-semibold">
        <FaNetworkWired color="#0d6efd" />
        Conexiones Activas / Bloqueadas / En Espera
      </Card.Header>
      <Card.Body>
        <ResponsiveContainer width="100%" height={220}>
          <AreaChart data={datos} margin={{ top: 10, right: 20, left: 0, bottom: 0 }}>
            <defs>
              <linearGradient id="gTotal"     x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%"  stopColor="#0d6efd" stopOpacity={0.25} />
                <stop offset="95%" stopColor="#0d6efd" stopOpacity={0} />
              </linearGradient>
              <linearGradient id="gBloqueadas" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%"  stopColor="#dc3545" stopOpacity={0.4} />
                <stop offset="95%" stopColor="#dc3545" stopOpacity={0} />
              </linearGradient>
              <linearGradient id="gEspera"    x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%"  stopColor="#ffc107" stopOpacity={0.3} />
                <stop offset="95%" stopColor="#ffc107" stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#dee2e6" />
            <XAxis dataKey="tiempo" tick={{ fontSize: 11 }} interval="preserveStartEnd" />
            <YAxis tick={{ fontSize: 11 }} />
            <Tooltip contentStyle={{ fontSize: 12, borderRadius: 6 }} />
            <Legend iconType="circle" wrapperStyle={{ fontSize: 12 }} />
            <ReferenceLine y={umbralBloqueo} stroke="#dc3545" strokeDasharray="4 2"
              label={{ value: `Alerta bloqueos (${umbralBloqueo})`, fill: '#dc3545',
                fontSize: 10, position: 'insideTopRight' }} />
            <Area type="monotone" dataKey="total"      name="Total activas"
              stroke="#0d6efd" fill="url(#gTotal)"      strokeWidth={2} dot={false} isAnimationActive={false} />
            <Area type="monotone" dataKey="en_espera"  name="En espera"
              stroke="#ffc107" fill="url(#gEspera)"     strokeWidth={2} dot={false} isAnimationActive={false} />
            <Area type="monotone" dataKey="bloqueadas" name="Bloqueadas"
              stroke="#dc3545" fill="url(#gBloqueadas)" strokeWidth={2} dot={false} isAnimationActive={false} />
          </AreaChart>
        </ResponsiveContainer>
      </Card.Body>
    </Card>
  );
}
```

---

### 12.8 Resumen de Uso de Componentes por Vista

| Vista | Componentes gráficos utilizados |
|-------|---------------------------------|
| **Dashboard (Home)** | `GaugeCard` × 3 (CPU, Memoria, Disco) |
| **CPU & Recursos** | `RealtimeAreaChart` (CPU+Mem), `DiskIOChart`, `ConnectionsChart`, `WaitTypeDonut` |
| **Top SQL** | `TopSqlBarChart` (histórico por hora) + tabla live |
| **Query Detail** | `RealtimeAreaChart` (tendencia 7 días), BarChart horizontal wait types |
| **Anomaly Detection** | `AnomalyChart` (banda predicción vs real) |
| **Info Servidor/BDs** | Tablas Bootstrap + `GaugeCard` para espacio en disco por BD |

---

*Documento generado como referencia técnica para la mejora del proyecto SQL Monitor (ReactJS + Python), basado en el análisis funcional de SolarWinds DPA y en las sesiones de análisis de SQL01 — diciembre 2026.*
