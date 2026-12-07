# Registros de bloqueos y lentitudes

Esta carpeta la escribe el backend en tiempo de ejecución.

| Archivo | Contenido |
|---|---|
| `bloqueos.txt` | Una línea por cada episodio nuevo de bloqueo. |
| `lentitudes.txt` | Una línea por cada consulta que empieza a superar `SLOW_QUERY_MS`. |

Formato:

```text
FECHA HORA | SPID | BD | QUERY | USUARIO | BLOQUEADO_SPID | ESPERA_MS
FECHA HORA | SPID | BD | QUERY | USUARIO | DURACION_MS
```

- `SPID` es el proceso bloqueador en `bloqueos.txt` y el proceso lento en `lentitudes.txt`.
- `QUERY` es el texto T-SQL en una sola línea, recortado a `EVENT_LOG_QUERY_MAX_CHARS`.
- La misma línea no se repite mientras el episodio persiste; si desaparece y vuelve, se registra de nuevo.
- Los `.txt` están excluidos de Git porque pueden contener información sensible.

Variables relacionadas en `backend/.env`:

```text
EVENT_LOG_ENABLED=yes
# Opcional; por defecto es <raiz del proyecto>/logs
# EVENT_LOG_DIR=logs
EVENT_LOG_QUERY_MAX_CHARS=2000
SLOW_QUERY_MS=5000
```
