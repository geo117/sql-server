"""
Capa de acceso a SQL Server.

Responsabilidades:
- Construir la cadena de conexion ODBC a partir de la configuracion validada.
- Entregar conexiones nuevas con tiempo máximo de consulta; el llamador las
  cierra con `contextlib.closing`.
- Serializar filas de pyodbc a tipos JSON-seguros y recortar texto libre.

Notas de seguridad:
- Ninguna credencial se escribe en el codigo: todo viene de entorno (.env).
- `Encrypt` y `TrustServerCertificate` son configurables por entorno.
- El recorte de texto se aplica aqui para que ningun campo de la base de datos
  pueda inflar una respuesta HTTP más allá de los límites configurados.
"""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

import pyodbc

from config import (
    DB_DRIVER,
    DB_ENCRYPT,
    DB_NAME,
    DB_PASSWORD,
    DB_QUERY_TIMEOUT,
    DB_SERVER,
    DB_TIMEOUT,
    DB_TRUST_SERVER_CERTIFICATE,
    DB_TRUSTED_CONNECTION,
    DB_USER,
    MAX_MESSAGE_CHARS,
    MAX_PLAN_CHARS,
    MAX_SQL_CHARS,
)


def build_connection_string() -> str:
    """Construye la cadena ODBC segun el modo de autenticacion activo."""
    parts = [
        f"DRIVER={DB_DRIVER}",
        f"SERVER={DB_SERVER}",
        f"DATABASE={DB_NAME}",
        f"Encrypt={DB_ENCRYPT}",
        f"TrustServerCertificate={DB_TRUST_SERVER_CERTIFICATE}",
    ]

    if DB_TRUSTED_CONNECTION:
        parts.append("Trusted_Connection=yes")
    else:
        parts.append(f"UID={DB_USER}")
        parts.append(f"PWD={DB_PASSWORD}")

    return ";".join(parts) + ";"


def get_db_connection(autocommit: bool = False) -> pyodbc.Connection:
    """Abre una conexion nueva con timeout de login y de consulta.

    Devuelve la conexion directamente (como en la especificacion). El llamador
    es responsable de cerrarla, p. ej. con `contextlib.closing(get_db_connection())`.

    Con ``autocommit=False`` (por defecto) la primera sentencia abre una
    transaccion implicita que solo termina con commit/rollback o al cerrar la
    conexion. Algunas sentencias, como ``KILL``, no pueden ejecutarse dentro de
    una transaccion de usuario (SQL Server error 6115), por lo que esos casos
    deben usar ``autocommit=True``.
    """
    connection = pyodbc.connect(
        build_connection_string(),
        timeout=DB_TIMEOUT,
        autocommit=autocommit,
    )
    # pyodbc.Connection.timeout limita la ejecución de cada sentencia. Sin esto,
    # una DMV bloqueada podría retener un hilo y una conexión indefinidamente.
    connection.timeout = DB_QUERY_TIMEOUT
    return connection


def _decode_bytes(value: bytes | bytearray) -> str:
    """Decodifica XML/bytes de SQL Server sin asumir siempre UTF-8.

    Los planes de ejecución suelen llegar como XML UTF-16 con BOM. Decodificar
    esos bytes como UTF-8 producía texto ilegible en el modal.
    """
    raw = bytes(value)
    if raw.startswith(b"\xff\xfe"):
        return raw.decode("utf-16-le", errors="replace")
    if raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16-be", errors="replace")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig", errors="replace")
    return raw.decode("utf-8", errors="replace")


def clip_text(value: Any, limit: int) -> str | None:
    """Normaliza y recorta un texto. Los vacíos se devuelven como None."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if len(text) <= limit:
        return text
    return text[:limit] + "\n… [texto truncado por el monitor]"


def _to_json_safe(value: Any) -> Any:
    """Convierte tipos de pyodbc a algo serializable por JSON."""
    if value is None:
        return None
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (bytes, bytearray)):
        return _decode_bytes(value)
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


# Campos que pueden venir de la base de datos con tamaño no acotado. El orden
# importa: los planes tienen un límite mayor que el texto T-SQL.
_TEXT_LIMITS = {
    "query_plan": MAX_PLAN_CHARS,
    "statement_text": MAX_SQL_CHARS,
    "BlockingQuery": MAX_SQL_CHARS,
    "WaitingQuery": MAX_SQL_CHARS,
    "sql_text": MAX_SQL_CHARS,
    "create_index_script": MAX_SQL_CHARS,
    "script": MAX_SQL_CHARS,
    "current_command": MAX_SQL_CHARS,
    "step_command": MAX_SQL_CHARS,
    "live_command": MAX_SQL_CHARS,
    "last_run_message": MAX_MESSAGE_CHARS,
    "last_failed_message": MAX_MESSAGE_CHARS,
    "message": MAX_MESSAGE_CHARS,
    "job_description": MAX_MESSAGE_CHARS,
}


def sanitize_row(row: dict[str, Any]) -> dict[str, Any]:
    """Aplica límites de tamaño a los campos de texto conocidos."""
    for field, limit in _TEXT_LIMITS.items():
        if field in row and isinstance(row[field], str):
            text = row[field].strip()
            row[field] = (text[:limit] + "\n… [texto truncado]") if len(text) > limit else text
    return row


def fetch_all(cursor: pyodbc.Cursor) -> list[dict[str, Any]]:
    """Serializa todas las filas del cursor a una lista de diccionarios."""
    if cursor.description is None:
        return []

    columns = [column[0] for column in cursor.description]
    rows: list[dict[str, Any]] = []
    for row in cursor.fetchall():
        record = {col: _to_json_safe(row[idx]) for idx, col in enumerate(columns)}
        rows.append(sanitize_row(record))
    return rows
