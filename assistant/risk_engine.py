from __future__ import annotations

import re
from typing import Any, Iterable, Mapping

from .models import RiskLevel


def assess_session_risk(
    target: Mapping[str, Any],
    *,
    protected_users: Iterable[str] = ("SYS", "SYSTEM", "DBSNMP"),
    protected_modules: Iterable[str] = ("ORACLE_MONITORING_TOOL",),
    critical_application_users: Iterable[str] = (),
    is_own_connection: bool = False,
    is_rac: bool = True,
) -> dict[str, Any]:
    reasons: list[str] = []
    username = str(target.get("username") or "").upper()
    module = str(target.get("module") or "").upper()
    program = str(target.get("program") or "").upper()
    session_type = str(target.get("session_type") or "").upper()

    if username in {value.upper() for value in protected_users}:
        reasons.append("Protected database account.")
    if session_type and session_type != "USER":
        reasons.append("Oracle background or non-user session.")
    if module in {value.upper() for value in protected_modules} or "ORACLE_MONITORING_TOOL" in program:
        reasons.append("Application monitoring connection is protected.")
    if is_own_connection or target.get("is_own_connection"):
        reasons.append("Target is the current application connection.")
    if target.get("active_dashboard_connection"):
        reasons.append("Target is an active dashboard connection.")
    if target.get("identity_changed"):
        reasons.append("Target session identity changed since preview.")
    if target.get("missing_serial") or target.get("serial_number") is None:
        reasons.append("Serial number is missing.")
    if is_rac and target.get("instance_id") is None:
        reasons.append("Instance ID is required for RAC session identity.")
    if reasons:
        return {"risk": RiskLevel.BLOCKED, "reasons": tuple(reasons)}

    high: list[str] = []
    medium: list[str] = []
    critical_users = {value.upper() for value in critical_application_users}
    if username in critical_users:
        high.append("Configured critical application account.")
    if target.get("transaction_active") is True:
        high.append("Session has an active transaction; rollback may follow.")
    elif target.get("transaction_active") is None:
        high.append("Transaction state is unknown.")
    blocking_sessions = target.get("blocking_sessions")
    if isinstance(blocking_sessions, int) and blocking_sessions > 1:
        high.append("Multiple sessions are blocked by this session.")
    elif isinstance(blocking_sessions, int) and blocking_sessions == 1:
        medium.append("One blocked session is reported.")
    elapsed = target.get("elapsed_seconds")
    if isinstance(elapsed, (int, float)) and elapsed >= 1800:
        high.append("Long-running operation may represent significant business work.")
    if re.search(r"\b(?:P\d{3}|PX COORDINATOR)\b", f"{program} {module}"):
        high.append("Parallel query process/coordinator detected.")
    if str(target.get("status", "")).upper() == "ACTIVE":
        medium.append("Current SQL is active.")
    if high:
        return {"risk": RiskLevel.HIGH, "reasons": tuple(high + medium)}
    if medium:
        return {"risk": RiskLevel.MEDIUM, "reasons": tuple(medium)}
    return {"risk": RiskLevel.LOW, "reasons": ("Inactive, non-protected session with no known active transaction.",)}