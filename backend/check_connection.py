"""
Valida la conexión a SQL Server usando exactamente el `.env` del backend.

Uso:
    python check_connection.py
    python check_connection.py --timeout 8
    python check_connection.py --json

No imprime la contraseña ni ejecuta acciones destructivas. Solo abre una
conexión, consulta metadatos y comprueba permisos de lectura/KILL.

Códigos de salida:
    0  conexión y permisos básicos correctos
    1  configuración inválida (.env incompleto)
    2  driver ODBC no instalado
    3  error de red / host / puerto
    4  error de autenticación
    5  conexión correcta pero faltan permisos
    6  otro error de consulta
"""

from __future__ import annotations

import argparse
import json
import socket
import sys
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

# Carga el .env del backend incluso si el script se ejecuta desde la raíz del
# repositorio. Debe ocurrir antes de importar config/database.
load_dotenv(Path(__file__).resolve().parent / ".env")

STATUS = {"ok": "OK", "warn": "AVISO", "error": "ERROR", "info": "INFO"}


def line(status: str, message: str) -> None:
    print(f"[{STATUS.get(status, status)}] {message}")


def mask(value: str, visible: int = 0) -> str:
    if not value:
        return "(vacio)"
    if visible <= 0:
        return "*" * min(max(len(value), 8), 24)
    return value[:visible] + "*" * max(0, len(value) - visible)


def parse_server(server: str) -> tuple[str, int, str | None]:
    """Extrae host, puerto e instancia de formatos ODBC habituales."""
    value = (server or "").strip()
    if value.lower().startswith("tcp:"):
        value = value[4:]
    instance = None
    port = 1433
    if "\\" in value:
        value, instance = value.split("\\", 1)
    if "," in value:
        value, raw_port = value.rsplit(",", 1)
        try:
            port = int(raw_port)
        except ValueError:
            port = 1433
    return value.strip(), port, instance


def check_tcp(host: str, port: int, timeout: float) -> tuple[bool, str]:
    if not host:
        return False, "DB_SERVER no define un host."
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True, f"TCP {host}:{port} alcanzable."
    except socket.timeout:
        return False, f"TCP {host}:{port} agotó el tiempo de espera ({timeout:g}s)."
    except OSError as exc:
        return False, f"TCP {host}:{port} falló: {exc}"


def collect_diagnostics(timeout: float, do_tcp: bool = True) -> dict[str, Any]:
    report: dict[str, Any] = {
        "ok": False,
        "exit_code": 6,
        "checks": [],
        "error": None,
        "elapsed_seconds": None,
    }

    try:
        import config
    except Exception as exc:  # noqa: BLE001
        report["error"] = f"Configuración inválida: {exc}"
        report["exit_code"] = 1
        return report

    try:
        import pyodbc
    except Exception as exc:  # noqa: BLE001
        report["error"] = f"No se pudo importar pyodbc: {exc}"
        report["exit_code"] = 2
        return report

    try:
        from database import build_connection_string
    except Exception as exc:  # noqa: BLE001
        report["error"] = f"No se pudo cargar database.py: {exc}"
        report["exit_code"] = 1
        return report

    report["config"] = {
        "environment": config.ENVIRONMENT,
        "server": config.DB_SERVER,
        "database": config.DB_NAME,
        "auth": "Windows" if config.DB_TRUSTED_CONNECTION else "SQL Server",
        "user": config.DB_USER if not config.DB_TRUSTED_CONNECTION else "(Windows)",
        "password": "(definida)" if config.DB_PASSWORD else "(vacia)",
        "driver": config.DB_DRIVER,
        "encrypt": config.DB_ENCRYPT,
        "trust_server_certificate": config.DB_TRUST_SERVER_CERTIFICATE,
        "login_timeout": config.DB_TIMEOUT,
        "query_timeout": config.DB_QUERY_TIMEOUT,
    }

    driver_name = config.DB_DRIVER.strip().strip("{}")
    installed = pyodbc.drivers()
    driver_ok = any(item.strip().lower() == driver_name.lower() for item in installed)
    report["checks"].append(
        {
            "name": "driver",
            "ok": driver_ok,
            "detail": (
                f"Driver encontrado: {config.DB_DRIVER}"
                if driver_ok
                else f"No está instalado {config.DB_DRIVER}. Disponibles: {', '.join(installed) or 'ninguno'}"
            ),
        }
    )
    if not driver_ok:
        report["error"] = "Driver ODBC no instalado."
        report["exit_code"] = 2
        return report

    host, port, instance = parse_server(config.DB_SERVER)
    report["config"]["host"] = host
    report["config"]["port"] = port
    report["config"]["instance"] = instance

    if do_tcp:
        tcp_ok, tcp_detail = check_tcp(host, port, min(5.0, timeout))
        report["checks"].append({"name": "tcp", "ok": tcp_ok, "detail": tcp_detail})
        if instance:
            report["checks"].append(
                {
                    "name": "instance",
                    "ok": None,
                    "detail": (
                        f"Instancia con nombre '{instance}'. La comprobación TCP usa el puerto "
                        f"{port}; si es dinámico, confirma SQL Browser o define el puerto en DB_SERVER."
                    ),
                }
            )
        if not tcp_ok:
            report["error"] = tcp_detail
            report["exit_code"] = 3
            return report

    started = time.perf_counter()
    connection = None
    login_timeout = int(max(1, round(timeout)))
    try:
        connection = pyodbc.connect(
            build_connection_string(),
            timeout=login_timeout,
            autocommit=True,
        )
        connection.timeout = login_timeout
        elapsed = time.perf_counter() - started
        report["elapsed_seconds"] = round(elapsed, 3)
        report["checks"].append(
            {"name": "login", "ok": True, "detail": f"Conexión establecida en {elapsed:.2f}s."}
        )
    except Exception as exc:  # noqa: BLE001
        elapsed = time.perf_counter() - started
        message = str(exc)
        lower = message.lower()
        if "18456" in message or "login failed" in lower or "28000" in message:
            code, kind = 4, "Autenticación rechazada"
        elif "08001" in message or "network" in lower or "timeout" in lower:
            code, kind = 3, "Error de red o tiempo de espera"
        elif "im002" in message or "data source name not found" in lower:
            code, kind = 2, "Driver ODBC no disponible"
        else:
            code, kind = 6, "Error al conectar"
        report["error"] = f"{kind}: {message[:600]}"
        report["exit_code"] = code
        report["elapsed_seconds"] = round(elapsed, 3)
        report["checks"].append(
            {"name": "login", "ok": False, "detail": f"{kind} tras {elapsed:.2f}s."}
        )
        return report

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    CAST(@@SERVERNAME AS nvarchar(256)) AS server_name,
                    DB_NAME() AS database_name,
                    SUSER_SNAME() AS login_name,
                    CAST(SERVERPROPERTY('ProductVersion') AS nvarchar(64)) AS product_version,
                    CAST(SERVERPROPERTY('Edition') AS nvarchar(256)) AS edition
                """
            )
            row = cursor.fetchone()
            if row:
                report["server"] = {
                    "server_name": row[0],
                    "database_name": row[1],
                    "login_name": row[2],
                    "product_version": row[3],
                    "edition": row[4],
                }
                report["checks"].append(
                    {
                        "name": "query",
                        "ok": True,
                        "detail": f"Consulta de metadatos correcta: {row[0]} / {row[1]}",
                    }
                )

            cursor.execute("SELECT COUNT(*) FROM sys.dm_exec_sessions")
            sessions = cursor.fetchone()[0]
            report["checks"].append(
                {
                    "name": "dmv",
                    "ok": True,
                    "detail": f"sys.dm_exec_sessions accesible ({sessions} sesiones).",
                }
            )

            cursor.execute(
                """
                SELECT
                    HAS_PERMS_BY_NAME(NULL, NULL, 'VIEW SERVER STATE') AS view_server_state,
                    HAS_PERMS_BY_NAME(NULL, NULL, 'ALTER ANY CONNECTION') AS alter_any_connection,
                    IS_SRVROLEMEMBER('sysadmin') AS is_sysadmin
                """
            )
            permissions = cursor.fetchone()
            report["permissions"] = {
                "view_server_state": bool(permissions[0]),
                "alter_any_connection": bool(permissions[1]),
                "sysadmin": bool(permissions[2]),
            }
            if not permissions[0]:
                report["checks"].append(
                    {
                        "name": "permissions",
                        "ok": False,
                        "detail": "Falta VIEW SERVER STATE: las DMV principales pueden fallar.",
                    }
                )
            elif not permissions[1]:
                report["checks"].append(
                    {
                        "name": "permissions",
                        "ok": None,
                        "detail": "VIEW SERVER STATE OK, pero falta ALTER ANY CONNECTION: KILL fallará.",
                    }
                )
            else:
                report["checks"].append(
                    {
                        "name": "permissions",
                        "ok": True,
                        "detail": "VIEW SERVER STATE y ALTER ANY CONNECTION disponibles.",
                    }
                )

            try:
                cursor.execute("SELECT COUNT(*) FROM msdb.dbo.sysjobs")
                jobs = cursor.fetchone()[0]
                report["checks"].append(
                    {
                        "name": "msdb",
                        "ok": True,
                        "detail": f"msdb accesible ({jobs} jobs del Agente).",
                    }
                )
            except Exception as exc:  # noqa: BLE001
                report["checks"].append(
                    {
                        "name": "msdb",
                        "ok": None,
                        "detail": f"No se pudo leer msdb (jobs no disponibles): {str(exc)[:300]}",
                    }
                )
    except Exception as exc:  # noqa: BLE001
        report["error"] = f"La conexión abrió, pero una consulta falló: {str(exc)[:600]}"
        report["exit_code"] = 6
        return report
    finally:
        try:
            connection.close()
        except Exception:  # noqa: BLE001
            pass

    report["ok"] = True
    report["exit_code"] = 0
    return report


def print_report(report: dict[str, Any]) -> None:
    config = report.get("config") or {}
    if config:
        print("Configuracion efectiva (sin secretos):")
        for key in (
            "environment",
            "server",
            "host",
            "port",
            "instance",
            "database",
            "auth",
            "user",
            "password",
            "driver",
            "encrypt",
            "trust_server_certificate",
            "login_timeout",
            "query_timeout",
        ):
            if key in config and config[key] is not None:
                print(f"  {key}: {config[key]}")
        print("")

    for check in report.get("checks", []):
        status = "ok" if check.get("ok") is True else "warn" if check.get("ok") is None else "error"
        line(status, check.get("detail", ""))

    server = report.get("server")
    if server:
        print("")
        print("Servidor:")
        for key, value in server.items():
            print(f"  {key}: {value}")

    permissions = report.get("permissions")
    if permissions:
        print("")
        print("Permisos:")
        for key, value in permissions.items():
            print(f"  {key}: {'si' if value else 'no'}")

    if report.get("elapsed_seconds") is not None:
        print("")
        print(f"Tiempo de conexion: {report['elapsed_seconds']}s")

    print("")
    if report.get("ok"):
        line("ok", "La conexion a SQL Server y los permisos basicos son correctos.")
    else:
        line("error", report.get("error") or "La validacion no pudo completarse.")
        print("")
        print("Sugerencias:")
        print("  - Revisa DB_SERVER, DB_NAME, DB_USER y DB_PASSWORD en backend/.env.")
        print("  - Si usas una instancia con nombre, confirma SQL Browser o agrega el puerto.")
        print("  - Verifica VPN, firewall y que el puerto 1433 sea alcanzable.")
        print("  - Si el login es Windows, usa DB_TRUSTED_CONNECTION=yes y ejecuta el backend con esa cuenta.")
        print("  - Si el error es de certificado, revisa DB_ENCRYPT y DB_TRUST_SERVER_CERTIFICATE.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Valida la conexión del backend a SQL Server.")
    parser.add_argument(
        "--timeout",
        type=float,
        default=None,
        help="Timeout de conexión en segundos (por defecto DB_TIMEOUT del .env).",
    )
    parser.add_argument("--json", action="store_true", help="Emite el informe en JSON.")
    parser.add_argument(
        "--skip-tcp",
        action="store_true",
        help="Omite la comprobación TCP previa y conecta directamente por ODBC.",
    )
    args = parser.parse_args()

    try:
        import config

        timeout = args.timeout if args.timeout is not None else float(config.DB_TIMEOUT)
    except Exception as exc:  # noqa: BLE001
        report = {"ok": False, "exit_code": 1, "error": f"Configuración inválida: {exc}"}
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            line("error", report["error"])
        return 1

    report = collect_diagnostics(timeout=max(1.0, timeout), do_tcp=not args.skip_tcp)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    else:
        print_report(report)

    return int(report.get("exit_code", 6))


if __name__ == "__main__":
    sys.exit(main())
