"""
Configuración central del servicio.

Todo valor operativo se lee del entorno y se valida al arrancar. La idea es que
una configuración insegura falle de forma explícita antes de aceptar tráfico, en
lugar de descubrirse cuando el servicio ya está expuesto.

Principios:
- Ningún secreto vive en el código.
- En producción (ENVIRONMENT=production) la API key es obligatoria.
- Los orígenes CORS y los hosts permitidos son listas blancas explícitas.
- Los límites de tiempo, tamaño y concurrencia tienen topes duros.
"""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class ConfigurationError(RuntimeError):
    """La configuración del proceso es inválida o insegura."""


def _env_text(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _env_int(
    name: str,
    default: int,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int:
    raw = os.getenv(name)
    if raw is None or not str(raw).strip():
        value = default
    else:
        try:
            value = int(str(raw).strip())
        except ValueError as exc:
            raise ConfigurationError(f"{name} debe ser un número entero.") from exc
    if minimum is not None and value < minimum:
        raise ConfigurationError(f"{name} debe ser >= {minimum}.")
    if maximum is not None and value > maximum:
        raise ConfigurationError(f"{name} debe ser <= {maximum}.")
    return value


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None or not str(raw).strip():
        return default
    return str(raw).strip().lower() in {"1", "true", "yes", "y", "on"}


def _split_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in _env_text(name, default).split(",") if item.strip()]


# --------------------------------------------------------------------------- #
# Entorno
# --------------------------------------------------------------------------- #
ENVIRONMENT = _env_text("ENVIRONMENT", "development").lower()
IS_PRODUCTION = ENVIRONMENT in {"production", "prod"}
IS_DEVELOPMENT = not IS_PRODUCTION

API_HOST = _env_text("API_HOST", "127.0.0.1")
API_PORT = _env_int("API_PORT", 8000, minimum=1, maximum=65535)
# En producción conviene desactivar /docs: describe toda la superficie del API.
EXPOSE_DOCS = _env_bool("EXPOSE_DOCS", default=not IS_PRODUCTION)

# --------------------------------------------------------------------------- #
# Autenticación y red
# --------------------------------------------------------------------------- #
API_KEY = _env_text("API_KEY")
if API_KEY and len(API_KEY) < 16:
    raise ConfigurationError(
        "API_KEY es demasiado corta. Usa al menos 16 caracteres aleatorios "
        "(por ejemplo: python -c \"import secrets; print(secrets.token_urlsafe(32))\")."
    )
if IS_PRODUCTION and not API_KEY:
    raise ConfigurationError(
        "ENVIRONMENT=production exige API_KEY. Sin ella, cualquiera que alcance "
        "el puerto podría leer consultas y ejecutar KILL."
    )

CORS_ORIGINS = [
    origin.rstrip("/")
    for origin in _split_list(
        "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    )
]
if not CORS_ORIGINS:
    raise ConfigurationError("CORS_ORIGINS no puede quedar vacío.")
for origin in CORS_ORIGINS:
    if origin == "*":
        raise ConfigurationError(
            "CORS_ORIGINS no admite '*': define los orígenes reales del frontend."
        )
    parsed = urlparse(origin)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ConfigurationError(
            f"Origen CORS inválido: {origin!r}. Debe ser http(s)://host[:puerto]."
        )
    if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        raise ConfigurationError(
            f"Origen CORS inválido: {origin!r}. No incluyas ruta, query ni fragmento."
        )

# Vacío desactiva TrustedHostMiddleware (útil detrás de un proxy que ya valida).
ALLOWED_HOSTS = _split_list("ALLOWED_HOSTS")

# --------------------------------------------------------------------------- #
# Base de datos
# --------------------------------------------------------------------------- #
DB_SERVER = _env_text("DB_SERVER", "localhost")
DB_NAME = _env_text("DB_NAME", "master")
DB_USER = _env_text("DB_USER")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_DRIVER = _env_text("DB_DRIVER", "{ODBC Driver 17 for SQL Server}")
DB_TRUSTED_CONNECTION = _env_bool("DB_TRUSTED_CONNECTION")
DB_ENCRYPT = _env_text("DB_ENCRYPT", "yes")
DB_TRUST_SERVER_CERTIFICATE = _env_text("DB_TRUST_SERVER_CERTIFICATE", "no")
# Tiempo máximo para establecer el login.
DB_TIMEOUT = _env_int("DB_TIMEOUT", 15, minimum=1, maximum=120)
# Tiempo máximo que una consulta puede retener un hilo del motor.
DB_QUERY_TIMEOUT = _env_int("DB_QUERY_TIMEOUT", 20, minimum=1, maximum=300)
# Número máximo de llamadas simultáneas a SQL Server. Protege el pool del
# backend y evita que varios operadores con auto-refresco saturen la instancia.
DB_MAX_CONCURRENCY = _env_int("DB_MAX_CONCURRENCY", 8, minimum=1, maximum=64)

if DB_TRUSTED_CONNECTION and (DB_USER or DB_PASSWORD):
    raise ConfigurationError(
        "DB_TRUSTED_CONNECTION=yes (autenticación Windows) exige dejar "
        "DB_USER y DB_PASSWORD vacíos."
    )
if not DB_TRUSTED_CONNECTION and (not DB_USER or not DB_PASSWORD):
    raise ConfigurationError(
        "DB_TRUSTED_CONNECTION=no requiere DB_USER y DB_PASSWORD definidos."
    )

# --------------------------------------------------------------------------- #
# Límites de la API
# --------------------------------------------------------------------------- #
READ_RATE_LIMIT_PER_MINUTE = _env_int(
    "READ_RATE_LIMIT_PER_MINUTE", 600, minimum=10, maximum=10000
)
KILL_MIN_USER_SPID = _env_int("KILL_MIN_USER_SPID", 51, minimum=1, maximum=32767)
KILL_RATE_LIMIT_PER_MINUTE = _env_int(
    "KILL_RATE_LIMIT_PER_MINUTE", 10, minimum=1, maximum=600
)
STOP_JOB_RATE_LIMIT_PER_MINUTE = _env_int(
    "STOP_JOB_RATE_LIMIT_PER_MINUTE", 10, minimum=1, maximum=600
)
JOB_STUCK_MINUTES = _env_int("JOB_STUCK_MINUTES", 60, minimum=1, maximum=1440)

# Histórico en memoria para las gráficas de tendencia. El muestreador consulta
# las DMV cada N segundos aunque no haya un navegador abierto; se puede
# desactivar con HISTORY_ENABLED=no.
HISTORY_ENABLED = _env_bool("HISTORY_ENABLED", True)
HISTORY_INTERVAL_SECONDS = _env_int(
    "HISTORY_INTERVAL_SECONDS", 10, minimum=2, maximum=300
)
HISTORY_MAX_SAMPLES = _env_int(
    "HISTORY_MAX_SAMPLES", 120, minimum=10, maximum=2000
)
# Umbral de consulta lenta para clasificar las muestras del histórico. El
# frontend puede ajustar su propio umbral, pero las muestras se etiquetan con
# este valor para que la vista de análisis tenga datos desde el primer momento.
SLOW_QUERY_MS = _env_int("SLOW_QUERY_MS", 5000, minimum=100, maximum=600000)

# Registro en archivos de texto de bloqueos y lentitudes. Los archivos se
# escriben solo cuando aparece un incidente nuevo (no en cada muestreo).
EVENT_LOG_ENABLED = _env_bool("EVENT_LOG_ENABLED", True)
_event_log_dir = os.getenv("EVENT_LOG_DIR", "").strip()
EVENT_LOG_DIR = (
    Path(_event_log_dir).expanduser()
    if _event_log_dir
    else PROJECT_ROOT / "logs"
)
if not EVENT_LOG_DIR.is_absolute():
    EVENT_LOG_DIR = PROJECT_ROOT / EVENT_LOG_DIR
EVENT_LOG_QUERY_MAX_CHARS = _env_int(
    "EVENT_LOG_QUERY_MAX_CHARS", 2000, minimum=100, maximum=100000
)

# Recorte de campos de texto libre. Evita que una consulta o un plan gigantesco
# se convierta en una respuesta de decenas de megabytes.
MAX_SQL_CHARS = _env_int("MAX_SQL_CHARS", 20000, minimum=512, maximum=200000)
MAX_PLAN_CHARS = _env_int("MAX_PLAN_CHARS", 262144, minimum=4096, maximum=2097152)
MAX_MESSAGE_CHARS = _env_int(
    "MAX_MESSAGE_CHARS", 8000, minimum=256, maximum=100000
)

# Logins que nunca se pueden terminar con KILL, además de las sesiones de
# sistema que ya detecta is_user_process / KILL_MIN_USER_SPID.
KILL_PROTECTED_LOGINS = {
    login.lower()
    for login in _split_list(
        "KILL_PROTECTED_LOGINS",
        r"NT AUTHORITY\SYSTEM,NT SERVICE\MSSQLSERVER,NT SERVICE\SQLSERVERAGENT",
    )
}

# --------------------------------------------------------------------------- #
# Registro de la configuración efectiva (sin secretos)
# --------------------------------------------------------------------------- #
def describe() -> dict[str, object]:
    """Resumen seguro para el log de arranque."""
    return {
        "environment": ENVIRONMENT,
        "api_key": "configurada" if API_KEY else "sin configurar",
        "cors_origins": CORS_ORIGINS,
        "allowed_hosts": ALLOWED_HOSTS or "sin restricción de Host",
        "db_server": DB_SERVER,
        "db_name": DB_NAME,
        "db_encrypt": DB_ENCRYPT,
        "db_query_timeout": DB_QUERY_TIMEOUT,
        "db_max_concurrency": DB_MAX_CONCURRENCY,
        "read_rate_limit": READ_RATE_LIMIT_PER_MINUTE,
        "history": (
            f"cada {HISTORY_INTERVAL_SECONDS}s, {HISTORY_MAX_SAMPLES} muestras"
            if HISTORY_ENABLED
            else "desactivado"
        ),
        "event_log": (
            f"activo en {EVENT_LOG_DIR}" if EVENT_LOG_ENABLED else "desactivado"
        ),
    }
