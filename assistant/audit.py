from __future__ import annotations

import csv
import getpass
import io
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping


_FIELDS = (
    "audit_id", "timestamp_utc", "timestamp_local", "application_version", "windows_username",
    "database_name", "database_unique_name", "service_name", "instance_name", "profile",
    "oracle_username", "tool", "intent", "target_sid", "target_serial", "target_instance",
    "target_username", "target_sql_id", "risk", "confirmation_received", "execution_attempted",
    "execution_result", "sanitized_error_code", "duration_seconds", "demo_mode",
    "before_state_summary", "after_state_summary",
)
_UPDATABLE_FIELDS = frozenset({
    "confirmation_received", "execution_attempted", "execution_result",
    "sanitized_error_code", "duration_seconds", "risk",
    "before_state_summary", "after_state_summary",
})
_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS assistant_audit (
    audit_id TEXT PRIMARY KEY,
    timestamp_utc TEXT NOT NULL,
    timestamp_local TEXT NOT NULL,
    application_version TEXT NOT NULL,
    windows_username TEXT,
    database_name TEXT,
    database_unique_name TEXT,
    service_name TEXT,
    instance_name TEXT,
    profile TEXT NOT NULL,
    oracle_username TEXT,
    tool TEXT NOT NULL,
    intent TEXT NOT NULL,
    target_sid INTEGER,
    target_serial INTEGER,
    target_instance INTEGER,
    target_username TEXT,
    target_sql_id TEXT,
    risk TEXT,
    confirmation_received INTEGER NOT NULL,
    execution_attempted INTEGER NOT NULL,
    execution_result TEXT NOT NULL,
    sanitized_error_code TEXT,
    duration_seconds REAL,
    demo_mode INTEGER NOT NULL,
    before_state_summary TEXT,
    after_state_summary TEXT
)
"""


def audit_database_path() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        base = Path(local_app_data)
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "OracleMonitoringTool" / "audit" / "assistant_audit.db"


@contextmanager
def _connection(path: str | Path | None = None):
    database_path = Path(path) if path is not None else audit_database_path()
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path, timeout=5)
    try:
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute(_CREATE_TABLE)
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _safe_event(event: Mapping[str, Any]) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    safe = {field: event.get(field) for field in _FIELDS}
    safe["audit_id"] = str(event.get("audit_id") or uuid.uuid4())
    safe["timestamp_utc"] = str(event.get("timestamp_utc") or now.isoformat())
    safe["timestamp_local"] = str(event.get("timestamp_local") or datetime.now().astimezone().isoformat())
    safe["application_version"] = str(event.get("application_version") or "local")[:40]
    safe["windows_username"] = str(event.get("windows_username") or getpass.getuser())[:128]
    for field in ("database_name", "database_unique_name", "service_name", "instance_name", "profile", "oracle_username", "tool", "intent", "target_username", "target_sql_id", "risk", "execution_result", "sanitized_error_code"):
        if safe[field] is not None:
            safe[field] = str(safe[field])[:256]
    for field in ("before_state_summary", "after_state_summary"):
        if safe[field] is not None:
            safe[field] = str(safe[field])[:1000]
    for field in ("target_sid", "target_serial", "target_instance"):
        if safe[field] is not None:
            safe[field] = int(safe[field])
    safe["confirmation_received"] = int(bool(safe["confirmation_received"]))
    safe["execution_attempted"] = int(bool(safe["execution_attempted"]))
    safe["demo_mode"] = int(bool(safe["demo_mode"]))
    if safe["duration_seconds"] is not None:
        safe["duration_seconds"] = max(0.0, float(safe["duration_seconds"]))
    safe["profile"] = str(safe["profile"] or "UNKNOWN")[:32]
    safe["tool"] = str(safe["tool"] or "UNKNOWN")[:128]
    safe["intent"] = str(safe["intent"] or "UNKNOWN")[:64]
    safe["execution_result"] = str(safe["execution_result"] or "NOT_ATTEMPTED")[:128]
    return safe


def record_audit(
    event: Mapping[str, Any],
    path: str | Path | None = None,
    retention_days: int = 180,
) -> str:
    safe = _safe_event(event)
    placeholders = ",".join("?" for _ in _FIELDS)
    fields = ",".join(_FIELDS)
    with _connection(path) as connection:
        connection.execute(
            f"INSERT INTO assistant_audit ({fields}) VALUES ({placeholders})",
            tuple(safe[field] for field in _FIELDS),
        )
        cutoff = (datetime.now(timezone.utc) - timedelta(days=max(1, int(retention_days)))).isoformat()
        connection.execute("DELETE FROM assistant_audit WHERE timestamp_utc < ?", (cutoff,))
    return str(safe["audit_id"])


def list_audit_events(limit: int = 200, path: str | Path | None = None) -> list[dict[str, Any]]:
    bounded_limit = max(1, min(int(limit), 1000))
    with _connection(path) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            "SELECT * FROM assistant_audit ORDER BY timestamp_utc DESC LIMIT ?",
            (bounded_limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def update_audit_event(
    audit_id: str,
    changes: Mapping[str, Any],
    path: str | Path | None = None,
) -> bool:
    """Update only outcome fields for an existing internal action audit event."""
    updates = {key: value for key, value in changes.items() if key in _UPDATABLE_FIELDS}
    if not updates:
        return False
    sanitized: dict[str, Any] = {}
    for key, value in updates.items():
        if key in {"confirmation_received", "execution_attempted"}:
            sanitized[key] = int(bool(value))
        elif key == "duration_seconds":
            sanitized[key] = max(0.0, float(value)) if value is not None else None
        elif key in {"execution_result", "sanitized_error_code", "risk"}:
            sanitized[key] = str(value)[:128] if value is not None else None
        else:
            sanitized[key] = str(value)[:1000] if value is not None else None
    assignments = ", ".join(f"{field} = ?" for field in sanitized)
    values = [sanitized[field] for field in sanitized]
    values.append(str(audit_id))
    with _connection(path) as connection:
        cursor = connection.execute(
            f"UPDATE assistant_audit SET {assignments} WHERE audit_id = ?",
            values,
        )
        return cursor.rowcount == 1


def audit_events_csv(events: list[Mapping[str, Any]]) -> str:
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=_FIELDS, extrasaction="ignore")
    writer.writeheader()
    for event in events:
        writer.writerow({field: event.get(field) for field in _FIELDS})
    return output.getvalue()


def prune_expired_audit(retention_days: int = 180, path: str | Path | None = None) -> int:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=max(1, int(retention_days)))).isoformat()
    with _connection(path) as connection:
        cursor = connection.execute(
            "DELETE FROM assistant_audit WHERE timestamp_utc < ?",
            (cutoff,),
        )
        return int(cursor.rowcount)