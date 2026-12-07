"""
Registro persistente de bloqueos y lentitudes.

Escribe dos archivos de texto en `logs/`:

- `bloqueos.txt`: una línea por cada episodio nuevo de bloqueo.
- `lentitudes.txt`: una línea por cada consulta que empieza a superar el
  umbral `SLOW_QUERY_MS`.

Cada línea conserva fecha/hora, SPID, base de datos, consulta y usuario. Se
escribe solo al inicio del episodio: mientras el bloqueo o la lentitud
persista no se repite la misma línea en cada muestreo.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

import config

logger = logging.getLogger("sql-monitor.event-log")

BLOCK_HEADER = """# SQL Monitor - Registro de bloqueos
# Formato: FECHA HORA | SPID | BD | QUERY | USUARIO | BLOQUEADO_SPID | ESPERA_MS
# Se registra el inicio de cada episodio de bloqueo.
"""

SLOW_HEADER = """# SQL Monitor - Registro de lentitudes
# Formato: FECHA HORA | SPID | BD | QUERY | USUARIO | DURACION_MS
# Se registra el inicio de cada consulta que supera SLOW_QUERY_MS.
"""


def _to_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


class EventLogWriter:
    """Escritor thread-safe y con deduplicación por episodio."""

    def __init__(
        self,
        directory: Path,
        slow_query_ms: int,
        query_max_chars: int,
    ) -> None:
        self.directory = Path(directory)
        self.block_path = self.directory / "bloqueos.txt"
        self.slow_path = self.directory / "lentitudes.txt"
        self.slow_query_ms = slow_query_ms
        self.query_max_chars = query_max_chars
        self._lock = threading.Lock()
        self._active_blocks: set[str] = set()
        self._active_slows: set[str] = set()
        self.enabled = True
        self._prepare()

    def _prepare(self) -> None:
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            self._ensure_file(self.block_path, BLOCK_HEADER)
            self._ensure_file(self.slow_path, SLOW_HEADER)
        except OSError as exc:
            self.enabled = False
            logger.warning(
                "No se pudo preparar el registro de eventos en %s: %s",
                self.directory,
                exc,
            )

    @staticmethod
    def _ensure_file(path: Path, header: str) -> None:
        if path.exists() and path.stat().st_size > 0:
            return
        path.write_text(header, encoding="utf-8", newline="\n")

    def _clean(self, value: Any, limit: int | None = None) -> str:
        text = " ".join(str(value or "").split())
        text = text.replace("|", "/")
        if limit is not None:
            text = text[:limit]
        return text or "—"

    def _append(self, path: Path, line: str) -> None:
        try:
            with path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(line + "\n")
        except OSError as exc:
            logger.warning("No se pudo escribir %s: %s", path, exc)

    def record(self, snapshot: dict[str, Any]) -> None:
        if not self.enabled:
            return
        active = snapshot.get("active") or []
        blocked = snapshot.get("blocked") or []
        with self._lock:
            self._record_blocks(blocked)
            self._record_slow(active)

    def _record_blocks(self, blocked: list[dict[str, Any]]) -> None:
        current: set[str] = set()
        for row in blocked:
            blocking_spid = _to_int(row.get("BlockingSpid"))
            waiting_spid = _to_int(row.get("WaitingSpid"))
            database = self._clean(row.get("DBName"))
            user = self._clean(row.get("BlockingUser"))
            query = self._clean(
                row.get("BlockingQuery"), limit=self.query_max_chars
            )
            wait_ms = _to_int(row.get("WaitTime_ms"))
            signature = f"{blocking_spid}|{waiting_spid}|{database}|{user}|{query[:200]}"
            current.add(signature)
            if signature in self._active_blocks:
                continue

            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            line = (
                f"{timestamp} | SPID={blocking_spid} | BD={database} | "
                f"QUERY={query} | USUARIO={user} | "
                f"BLOQUEADO_SPID={waiting_spid} | ESPERA_MS={wait_ms}"
            )
            self._append(self.block_path, line)

        self._active_blocks = current

    def _record_slow(self, active: list[dict[str, Any]]) -> None:
        current: set[str] = set()
        for row in active:
            elapsed_ms = _to_int(row.get("elapsed_time_ms"))
            if elapsed_ms <= self.slow_query_ms:
                continue

            spid = _to_int(row.get("session_id"))
            database = self._clean(row.get("database_name"))
            user = self._clean(row.get("login_name"))
            query = self._clean(
                row.get("statement_text"), limit=self.query_max_chars
            )
            signature = f"{spid}|{database}|{user}|{query[:200]}"
            current.add(signature)
            if signature in self._active_slows:
                continue

            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            line = (
                f"{timestamp} | SPID={spid} | BD={database} | "
                f"QUERY={query} | USUARIO={user} | DURACION_MS={elapsed_ms}"
            )
            self._append(self.slow_path, line)

        self._active_slows = current


_writer = EventLogWriter(
    directory=config.EVENT_LOG_DIR,
    slow_query_ms=config.SLOW_QUERY_MS,
    query_max_chars=config.EVENT_LOG_QUERY_MAX_CHARS,
)


def record_snapshot(snapshot: dict[str, Any]) -> None:
    """Registra los eventos nuevos de un snapshot del motor."""
    if not config.EVENT_LOG_ENABLED:
        return
    _writer.record(snapshot)
