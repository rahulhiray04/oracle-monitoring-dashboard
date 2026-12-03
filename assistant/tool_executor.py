from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from typing import Any

from db.connection import create_connection, get_oracle_error_code, sanitize_oracle_error

from .audit import record_audit
from .confirmation import validate_confirmation
from .models import AccountProfile, ExecutionContext, ToolResult
from .tool_registry import TOOL_REGISTRY


_PROFILE_TAGS = {
    AccountProfile.MONITORING: ("MONITORING", "ORACLE_MONITORING_TOOL"),
    AccountProfile.SQL_LAB: ("SQL_LAB", "ORACLE_MONITORING_TOOL"),
    AccountProfile.OPERATOR: ("OPERATOR", "ORACLE_MONITORING_TOOL"),
}
_IDENTITY_KEYS = ("database_unique_name", "database_name", "service_name")
_TARGET_KEYS = (
    "sid", "serial_number", "instance_id", "username", "session_type", "program",
    "module", "sql_id", "status",
)


def _validated_profile(profile: AccountProfile) -> AccountProfile:
    if not isinstance(profile, AccountProfile):
        raise ValueError("An explicit AccountProfile enum value is required.")
    return profile


def create_profile_connection(profile: AccountProfile, details: Mapping[str, Any]):
    selected = _validated_profile(profile)
    action, program = _PROFILE_TAGS[selected]
    return create_connection(
        host=str(details["host"]),
        port=int(details["port"]),
        service_name=str(details["service_name"]),
        username=str(details["username"]),
        password=str(details["password"]),
        timeout_seconds=5,
        program=program,
        module=program,
        action=action,
    )


def create_monitoring_connection(details: Mapping[str, Any]):
    return create_profile_connection(AccountProfile.MONITORING, details)


def create_sql_lab_connection(details: Mapping[str, Any]):
    return create_profile_connection(AccountProfile.SQL_LAB, details)


def create_operator_connection(details: Mapping[str, Any]):
    return create_profile_connection(AccountProfile.OPERATOR, details)


def test_profile_connection(profile: AccountProfile, details: Mapping[str, Any]) -> dict[str, Any]:
    connection = None
    cursor = None
    try:
        connection = create_profile_connection(profile, details)
        cursor = connection.cursor()
        cursor.execute(
            "SELECT SYS_CONTEXT('USERENV','DB_NAME'), "
            "SYS_CONTEXT('USERENV','SERVICE_NAME'), "
            "SYS_CONTEXT('USERENV','INSTANCE_NAME') FROM dual"
        )
        row = cursor.fetchone()
        if not row:
            return {"ok": False, "error": "Profile connection returned no database identity."}
        return {
            "ok": True,
            "database_identity": {
                "database_name": row[0],
                "service_name": row[1],
                "instance_name": row[2],
            },
            "tested_at": datetime.now(timezone.utc).isoformat(),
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


def database_identity_matches(
    profile_identity: Mapping[str, Any] | None,
    active_identity: Mapping[str, Any] | None,
) -> bool:
    if not profile_identity or not active_identity:
        return False
    compared = 0
    for key in _IDENTITY_KEYS:
        left = profile_identity.get(key)
        right = active_identity.get(key)
        if left is not None and right is not None:
            compared += 1
            if str(left).strip().upper() != str(right).strip().upper():
                return False
    return compared >= 2


def authorize_tool(
    tool_name: str,
    profile: AccountProfile,
    context: ExecutionContext,
    parameters: Mapping[str, Any],
    config: Mapping[str, Any],
    *,
    preview: Mapping[str, Any] | None = None,
    typed_confirmation: str = "",
    acknowledged: bool = False,
    target_refreshed: bool = True,
    revalidated: bool = False,
    now: float | None = None,
) -> tuple[bool, str]:
    definition = TOOL_REGISTRY.get(tool_name)
    if definition is None:
        return False, "Tool is not registered."
    if not isinstance(profile, AccountProfile) or profile is not context.selected_profile:
        return False, "Selected profile is invalid or changed."
    if profile not in definition.allowed_profiles:
        if profile is not AccountProfile.OPERATOR and tool_name.startswith("execute_"):
            return False, "Operation requires the Operator profile."
        return False, "Selected profile is not permitted to use this tool."
    if not context.profile_connected:
        return False, "The selected account profile is not connected. Test that profile first."
    if not context.demo_mode and not database_identity_matches(
        context.profile_database_identity,
        context.active_database_identity,
    ):
        return False, "Account profile database identity does not match the active dashboard database."
    if context.request_expires_at <= (time.time() if now is None else now):
        return False, "Assistant request expired. Submit it again."
    if not context.required_fields_present or any(
        key not in parameters or parameters[key] is None or parameters[key] == ""
        for key in definition.required_parameters
    ):
        return False, "Required tool parameters are missing. No identifiers were guessed."
    if definition.enabled_config_key and not context.demo_mode:
        if not bool(config.get(definition.enabled_config_key, False)):
            return False, f"{tool_name} is disabled in local configuration."
    if definition.preview_required:
        if not preview:
            return False, "Action preview is required before proceeding."
        if preview.get("stale"):
            return False, "Action preview is stale. Refresh the target and prepare it again."
        if (time.time() if now is None else now) >= float(preview.get("expires_at", 0)):
            return False, "Action preview expired. Refresh the target and prepare it again."
    if definition.typed_confirmation_required:
        valid, reason = validate_confirmation(
            preview,
            typed_confirmation,
            acknowledged,
            now=now,
            target_refreshed=target_refreshed,
        )
        if not valid:
            return False, reason
    if definition.revalidation_required and not revalidated:
        return False, "Target must be revalidated immediately before execution."
    if definition.risk_level.value == "BLOCKED":
        return False, "Blocked risk level cannot be executed."
    return True, "Authorized by local tool policy."


def revalidate_target(
    preview: Mapping[str, Any],
    current_target: Mapping[str, Any] | None,
    preview_database: Mapping[str, Any] | None,
    current_database: Mapping[str, Any] | None,
) -> tuple[bool, str]:
    if not current_target:
        return False, "Target session no longer exists."
    if not database_identity_matches(preview_database, current_database):
        return False, "Database identity changed since action preview."
    expected = preview.get("target", {})
    for key in _TARGET_KEYS:
        old_value = expected.get(key)
        new_value = current_target.get(key)
        if old_value is None or new_value is None:
            return False, f"Target identity field {key} is missing; execution is blocked."
        if key in {"username", "session_type", "program", "module", "sql_id", "status"}:
            matches = str(old_value).strip().upper() == str(new_value).strip().upper()
        else:
            matches = int(old_value) == int(new_value)
        if not matches:
            return False, f"Target field {key} changed since preview. Prepare a new preview."
    if current_target.get("is_own_connection") or current_target.get("active_dashboard_connection"):
        return False, "Target is an active application connection."
    return True, "Target session identity revalidated."


def execute_registered_tool(
    tool_name: str,
    profile: AccountProfile,
    context: ExecutionContext,
    parameters: Mapping[str, Any],
    config: Mapping[str, Any],
    handlers: Mapping[str, Callable[..., Any]],
    *,
    preview: Mapping[str, Any] | None = None,
    typed_confirmation: str = "",
    acknowledged: bool = False,
    target_refreshed: bool = True,
    revalidated: bool = False,
    audit_event: Mapping[str, Any] | None = None,
    audit_path: str | None = None,
) -> ToolResult:
    started = time.perf_counter()
    allowed, reason = authorize_tool(
        tool_name,
        profile,
        context,
        parameters,
        config,
        preview=preview,
        typed_confirmation=typed_confirmation,
        acknowledged=acknowledged,
        target_refreshed=target_refreshed,
        revalidated=revalidated,
    )
    definition = TOOL_REGISTRY.get(tool_name)
    if not allowed:
        if definition and definition.audit_required and audit_event is not None:
                record_audit(
                    {**audit_event, "tool": tool_name, "execution_result": "BLOCKED", "sanitized_error_code": "POLICY_BLOCK"},
                    audit_path,
                    retention_days=int(config.get("audit_retention_days", 180)),
                )
        return ToolResult(False, reason, safety_level=definition.risk_level.value if definition else "BLOCKED")
    handler = handlers.get(tool_name)
    if handler is None:
        return ToolResult(False, "No approved handler is registered for this tool.", safety_level="BLOCKED")
    try:
        data = handler(profile=profile, parameters=dict(parameters), context=context, preview=preview)
        result = ToolResult(
            True,
            "Tool completed.",
            data=data,
            duration_seconds=time.perf_counter() - started,
            safety_level=definition.risk_level.value,
        )
        outcome = "SIMULATED" if context.demo_mode and not definition.read_only else "SUCCESS"
    except Exception as exception:
        code = get_oracle_error_code(exception)
        result = ToolResult(
            False,
            sanitize_oracle_error(exception),
            warning="Detailed driver text was suppressed.",
            duration_seconds=time.perf_counter() - started,
            safety_level=definition.risk_level.value,
        )
        outcome = "FAILED"
    if definition.audit_required and audit_event is not None:
        record_audit({
            **audit_event,
            "tool": tool_name,
            "execution_attempted": not definition.read_only,
            "execution_result": outcome,
            "duration_seconds": result.duration_seconds,
            "demo_mode": context.demo_mode,
            "sanitized_error_code": code if not result.ok else None,
            "confirmation_received": bool(typed_confirmation and acknowledged),
            "risk": preview.get("risk") if preview else definition.risk_level.value,
            }, audit_path, retention_days=int(config.get("audit_retention_days", 180)))
    return result