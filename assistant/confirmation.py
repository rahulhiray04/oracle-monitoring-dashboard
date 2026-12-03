from __future__ import annotations

import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping

from .models import RiskLevel


def build_confirmation_text(action: str, target: Mapping[str, Any]) -> str:
    sid = int(target["sid"])
    serial = int(target["serial_number"])
    instance = int(target["instance_id"])
    if action == "KILL_SESSION":
        return f"KILL {sid},{serial},@{instance}"
    if action == "CANCEL_SQL":
        return f"CANCEL SQL {sid},{serial},@{instance}"
    raise ValueError("Unsupported confirmation action.")


def build_kill_statement(target: Mapping[str, Any], database_identity: Mapping[str, Any]) -> str:
    sid = int(target["sid"])
    serial = int(target["serial_number"])
    instance = int(target["instance_id"])
    rac_count = database_identity.get("rac_instance_count")
    try:
        is_rac = rac_count is None or int(rac_count) > 1
    except (TypeError, ValueError):
        is_rac = True
    instance_suffix = f",@{instance}" if is_rac else ""
    return f"ALTER SYSTEM KILL SESSION '{sid},{serial}{instance_suffix}' IMMEDIATE"


def create_preview(
    action: str,
    target: Mapping[str, Any],
    database_identity: Mapping[str, Any],
    risk: RiskLevel,
    expiry_seconds: int = 60,
    *,
    demo_mode: bool = False,
) -> dict[str, Any]:
    now = time.time()
    safe_target = {
        key: target.get(key)
        for key in (
            "sid", "serial_number", "instance_id", "username", "session_type",
            "machine", "program", "module", "sql_id", "status", "event",
            "blocking_sessions", "transaction_active", "undo_blocks", "elapsed_seconds",
        )
    }
    expires_at = now + max(1, int(expiry_seconds))
    statement = None
    if action == "KILL_SESSION":
        statement = build_kill_statement(target, database_identity)
    return {
        "preview_id": str(uuid.uuid4()),
        "action": action,
        "database_identity": {
            key: database_identity.get(key)
            for key in ("database_name", "database_unique_name", "service_name", "instance_name", "rac_instance_count")
        },
        "target": safe_target,
        "risk": risk.value,
        "created_at": now,
        "expires_at": expires_at,
        "created_at_utc": datetime.fromtimestamp(now, timezone.utc).isoformat(),
        "expires_at_utc": datetime.fromtimestamp(expires_at, timezone.utc).isoformat(),
        "confirmation_text": build_confirmation_text(action, safe_target),
        "statement_preview": statement,
        "demo_mode": bool(demo_mode),
        "stale": False,
        "executed": False,
    }


def validate_confirmation(
    preview: Mapping[str, Any] | None,
    typed_text: str,
    acknowledged: bool,
    *,
    now: float | None = None,
    target_refreshed: bool = True,
) -> tuple[bool, str]:
    if not preview:
        return False, "Action preview is missing. Refresh the target and prepare a new preview."
    current_time = time.time() if now is None else now
    if current_time >= float(preview.get("expires_at", 0)):
        return False, "Action preview expired. Refresh the target and prepare it again."
    if preview.get("stale"):
        return False, "Action preview is stale. Refresh the target and prepare it again."
    if not target_refreshed:
        return False, "Target has not been refreshed. Refresh it before confirmation."
    if not acknowledged:
        return False, "Acknowledge the operational impact before confirmation."
    expected = str(preview.get("confirmation_text", ""))
    supplied = str(typed_text or "").strip()
    # Only the action words are case-insensitive; identifiers must match exactly.
    if supplied.casefold() != expected.casefold():
        return False, "Typed confirmation does not exactly match the displayed target identity."
    command = "KILL" if preview.get("action") == "KILL_SESSION" else "CANCEL SQL"
    if not re.fullmatch(rf"{command}\s+\d+,\d+,@\d+", supplied, re.IGNORECASE):
        return False, "Confirmation syntax is invalid."
    return True, "Confirmation accepted. Target must still be revalidated before execution."