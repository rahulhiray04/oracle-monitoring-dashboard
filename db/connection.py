import re
from collections.abc import Mapping
from typing import Any

import oracledb


_TEST_QUERY = """
SELECT
    SYS_CONTEXT('USERENV', 'DB_NAME') AS database_name,
    SYS_CONTEXT('USERENV', 'SERVICE_NAME') AS service_name,
    SYS_CONTEXT('USERENV', 'INSTANCE_NAME') AS instance_name
FROM dual
"""

_ERROR_MESSAGES = {
    "ORA-01017": "Invalid Oracle username or password.",
    "ORA-12154": "Oracle could not resolve the service identifier. Verify the host, port, and service name.",
    "ORA-12514": "The Oracle listener does not recognize this service name. Verify the service name with your DBA.",
    "ORA-12541": "The Oracle listener is unavailable at the specified host and port.",
    "DPY-6005": "python-oracledb could not establish a connection. Verify network access and connection details.",
    "ORA-00942": "The account cannot access a required Oracle view or object. Ask a DBA to review the required SELECT privilege.",
    "ORA-01031": "The account lacks a required Oracle privilege. Ask a DBA to review the required SELECT privilege.",
    "ORA-00031": "Oracle marked the session for kill. Transaction rollback may continue and completion is not immediate.",
}


def validate_port(value: Any) -> int:
    if isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
        raise ValueError("Port must be an integer from 1 through 65535.")
    try:
        port = int(value)
    except (TypeError, ValueError, OverflowError) as exception:
        raise ValueError("Port must be an integer from 1 through 65535.") from exception
    if not 1 <= port <= 65535:
        raise ValueError("Port must be an integer from 1 through 65535.")
    return port


def build_dsn(host: str, port: int, service_name: str) -> str:
    """Build a service-name DSN after validating user-supplied network fields."""
    normalized_host = host.strip()
    normalized_service = service_name.strip()
    if not normalized_host:
        raise ValueError("Host is required.")
    if not normalized_service:
        raise ValueError("Service name is required.")
    validated_port = validate_port(port)
    return oracledb.makedsn(normalized_host, validated_port, service_name=normalized_service)


def create_connection(
    host: str,
    port: int,
    service_name: str,
    username: str,
    password: str,
    timeout_seconds: float = 5,
    program: str = "OracleMonitoringDashboard",
    module: str | None = None,
    action: str | None = None,
) -> oracledb.Connection:
    """Create one short-lived Thin-mode connection; callers own its cleanup."""
    if not oracledb.is_thin_mode():
        raise RuntimeError("The Oracle driver is not running in Thin mode.")
    if not username.strip():
        raise ValueError("Username is required.")
    if not password:
        raise ValueError("Password is required.")
    dsn = build_dsn(host, port, service_name)
    connection = oracledb.connect(
        user=username.strip(),
        password=password,
        dsn=dsn,
        tcp_connect_timeout=timeout_seconds,
        program=program,
    )
    try:
        if module is not None and hasattr(connection, "module"):
            connection.module = module
        if action is not None and hasattr(connection, "action"):
            connection.action = action
    except Exception:
        connection.close()
        raise
    return connection


def get_oracle_error_code(exception: BaseException) -> str | None:
    for argument in getattr(exception, "args", ()):
        full_code = getattr(argument, "full_code", None)
        if full_code:
            match = re.search(r"\b(?:ORA|DPY)-\d{4,5}\b", str(full_code), re.IGNORECASE)
            if match:
                return match.group(0).upper()
        message = getattr(argument, "message", None)
        if message:
            match = re.search(r"\b(?:ORA|DPY)-\d{4,5}\b", str(message), re.IGNORECASE)
            if match:
                return match.group(0).upper()
        code = getattr(argument, "code", None)
        if code:
            code_text = str(code).upper()
            match = re.search(r"\b(?:ORA|DPY)-\d{4,5}\b", code_text, re.IGNORECASE)
            if match:
                return match.group(0).upper()
            if code_text.isdigit():
                return f"ORA-{int(code_text):05d}"
    match = re.search(r"\b(?:ORA|DPY)-\d{4,5}\b", str(exception), re.IGNORECASE)
    return match.group(0).upper() if match else None


def sanitize_oracle_error(exception: BaseException) -> str:
    """Return a safe explanation without echoing driver messages or credentials."""
    code = get_oracle_error_code(exception)
    if code in _ERROR_MESSAGES:
        return f"{_ERROR_MESSAGES[code]} ({code})"
    if "timeout" in type(exception).__name__.lower() or "timed out" in str(exception).lower():
        return "The Oracle connection timed out. Verify network access and listener availability."
    if code:
        return f"Oracle reported {code}. Verify the connection settings, database availability, and account privileges."
    return "The Oracle connection could not be completed. Verify the connection settings and database availability."


def test_connection(connection_details: Mapping[str, Any]) -> dict[str, Any]:
    """Open, identify, and always close a test connection."""
    connection = None
    cursor = None
    try:
        connection = create_connection(
            host=str(connection_details["host"]),
            port=int(connection_details["port"]),
            service_name=str(connection_details["service_name"]),
            username=str(connection_details["username"]),
            password=str(connection_details["password"]),
        )
        cursor = connection.cursor()
        cursor.execute(_TEST_QUERY)
        row = cursor.fetchone()
        if row is None:
            return {"ok": False, "error": "Oracle connected but returned no database identity."}
        return {
            "ok": True,
            "database_name": row[0],
            "service_name": row[1],
            "instance_name": row[2],
        }
    except Exception as exception:
        return {
            "ok": False,
            "code": get_oracle_error_code(exception),
            "error": sanitize_oracle_error(exception),
        }
    finally:
        if cursor is not None:
            try:
                cursor.close()
            except Exception:
                pass
        if connection is not None:
            try:
                connection.close()
            except Exception:
                pass


def close_connection(connection: Any) -> None:
    if connection is not None:
        connection.close()