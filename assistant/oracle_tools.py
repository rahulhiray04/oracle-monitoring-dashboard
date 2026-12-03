from __future__ import annotations

import re
import time
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from typing import Any

import pandas as pd

from db.connection import get_oracle_error_code, sanitize_oracle_error
from monitoring.database_monitor import execute_query

from .confirmation import build_kill_statement, create_preview, validate_confirmation
from .models import AccountProfile, ExecutionContext, RiskLevel, ToolResult
from .risk_engine import assess_session_risk
from .response_formatter import explain_execution_plan
from .sql_validator import SQLValidationError, validate_select
from .tool_executor import (
    create_monitoring_connection,
    create_operator_connection,
    create_profile_connection,
    database_identity_matches,
    revalidate_target,
)


_TOOL_QUERIES = {
    "get_database_health": ("database_info", {}),
    "get_active_sessions": ("active_sessions", {}),
    "get_blocking_sessions": ("blocking_sessions", {}),
    "get_session_details": ("session_details", {"sid", "serial_number", "instance_id"}),
    "get_sql_details": ("sql_details", {"sql_id", "instance_id"}),
    "get_display_cursor_plan": ("display_cursor_plan", {"sql_id", "child_number"}),
    "get_query_eta": ("query_eta", {"sid", "serial_number", "instance_id"}),
    "get_tablespace_status": ("tablespace_usage", {}),
    "get_recent_alerts": ("recent_alerts", {"hours", "limit"}),
}
_PRIVILEGE_CODES = {"ORA-00942", "ORA-01031"}


def _read_query(
    profile: AccountProfile,
    details: Mapping[str, Any],
    query_name: str,
    parameters: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    connection = None
    try:
        connection = create_profile_connection(profile, details)
        result = execute_query(connection, query_name, parameters)
        if result.get("ok"):
            result["database_identity"] = details.get("database_identity")
        return result
    except Exception as exception:
        return {
            "ok": False,
            "data": None,
            "error": sanitize_oracle_error(exception),
            "code": get_oracle_error_code(exception),
            "expected_views": [],
            "duration_seconds": 0.0,
        }
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:
                pass


def _query_parameters(
    tool_name: str,
    parameters: Mapping[str, Any],
    config: Mapping[str, Any],
) -> dict[str, Any]:
    query_name, allowed = _TOOL_QUERIES[tool_name]
    result = {key: value for key, value in parameters.items() if key in allowed}
    if tool_name == "get_session_details":
        result.setdefault("serial_number", None)
        result.setdefault("instance_id", None)
    elif tool_name == "get_sql_details":
        result.setdefault("instance_id", None)
    elif tool_name == "get_display_cursor_plan":
        result.setdefault("child_number", None)
    elif tool_name == "get_recent_alerts":
        result.setdefault("hours", int(config.get("scheduler_failure_hours", 24)))
        result.setdefault("limit", int(config.get("recent_alert_limit", 50)))
    return result


def _metadata_result(
    result: Mapping[str, Any],
    details: Mapping[str, Any],
    *,
    limitations: tuple[str, ...] = (),
    safety_level: str = "READ ONLY",
) -> ToolResult:
    data = result.get("data")
    rows = len(data) if isinstance(data, (pd.DataFrame, list, tuple)) else (1 if data else 0)
    return ToolResult(
        bool(result.get("ok")),
        "Oracle query completed." if result.get("ok") else str(result.get("error") or "Metric unavailable."),
        data=data,
        warning=None if result.get("ok") else str(result.get("error") or "Oracle query failed."),
        data_source="ORACLE · READ ONLY",
        database=str(details.get("database_identity", {}).get("database_name") or "Active database"),
        instance_scope=str(details.get("database_identity", {}).get("instance_name") or "Instance scope from query"),
        observed_at=datetime.now(timezone.utc).isoformat(),
        rows_returned=rows,
        duration_seconds=float(result.get("duration_seconds", 0.0)),
        limitations=limitations,
        missing_privilege=(
            ", ".join(result.get("expected_views", []))
            if not result.get("ok") and result.get("code") in _PRIVILEGE_CODES
            else None
        ),
        safety_level=safety_level,
    )


def _read_tool(
    tool_name: str,
    profile: AccountProfile,
    parameters: Mapping[str, Any],
    profiles: Mapping[str, Any],
    config: Mapping[str, Any],
) -> ToolResult:
    if tool_name == "get_database_health":
        details = profiles[profile.value]
        identity = _read_query(profile, details, "database_info")
        overview = _read_query(
            profile,
            details,
            "overview_metrics",
            {"scheduler_failure_hours": int(config.get("scheduler_failure_hours", 24))},
        )
        identity_data = identity.get("data") if identity.get("ok") else None
        overview_data = overview.get("data") if overview.get("ok") else None
        return ToolResult(
            identity.get("ok") or overview.get("ok"),
            "Database health snapshot collected." if identity.get("ok") or overview.get("ok") else "Database health is unavailable for this account.",
            data={"database_identity": identity_data, "overview_metrics": overview_data},
            warning="; ".join(value["error"] for value in (identity, overview) if not value.get("ok")) or None,
            data_source="ORACLE · READ ONLY",
            database=str((identity_data or {}).get("database_name") or details.get("database_identity", {}).get("database_name") or "Active database"),
            instance_scope=str((identity_data or {}).get("instance_name") or "Database-wide snapshot"),
            observed_at=datetime.now(timezone.utc).isoformat(),
            rows_returned=int(bool(identity_data)) + int(bool(overview_data)),
            duration_seconds=float(identity.get("duration_seconds", 0)) + float(overview.get("duration_seconds", 0)),
            limitations=("Each component may be unavailable independently due to Oracle grants.",),
            safety_level="READ ONLY",
        )
    query_name, _ = _TOOL_QUERIES[tool_name]
    details = profiles[profile.value]
    result = _read_query(profile, details, query_name, _query_parameters(tool_name, parameters, config))
    if tool_name == "get_tablespace_status" and result.get("ok"):
        frame = result.get("data")
        if isinstance(frame, pd.DataFrame) and "used_percent" in frame.columns:
            threshold = float(parameters.get("minimum_percent", config.get("tablespace_warning_percent", 80)))
            result["data"] = frame[frame["used_percent"] >= threshold].copy()
    limitations: tuple[str, ...] = ()
    if tool_name == "get_display_cursor_plan":
        limitations = ("TYPICAL plan format; bind values are omitted.", "An existing cursor plan may not be present in the shared pool.")
    if tool_name == "get_sql_details":
        limitations = ("SQL text is scrubbed and truncated to 500 characters.", "Statistics are cumulative cursor statistics, not a time series.")
    if tool_name == "get_recent_alerts":
        limitations = ("Alert-log access depends on V$DIAG_ALERT_EXT privileges.",)
    if tool_name == "get_display_cursor_plan":
        formatted = _metadata_result(result, details, limitations=limitations)
        return ToolResult(
            **{
                **formatted.__dict__,
                "message": (
                    "ESTIMATED PLAN · existing cursor plan from the shared pool. "
                    "Actual cursor statistics were not requested by the TYPICAL format."
                ) if result.get("ok") else formatted.message,
                "data": {
                    "plan_type": "ESTIMATED PLAN · no actual row statistics requested",
                    "plan": result.get("data"),
                    "review_suggestions": explain_execution_plan(result.get("data")),
                },
            }
        )
    if tool_name == "get_query_eta" and result.get("ok"):
        frame = result.get("data")
        if not isinstance(frame, pd.DataFrame) or frame.empty:
            return ToolResult(
                True,
                "ETA unavailable. Oracle is not reporting measurable progress for this operation.",
                data=pd.DataFrame(),
                data_source="ORACLE GV$SESSION_LONGOPS",
                database=str(details.get("database_identity", {}).get("database_name") or "Active database"),
                observed_at=datetime.now(timezone.utc).isoformat(),
                limitations=("No fresh long-operation progress row matched the complete session identity.",),
            )
        row = frame.iloc[0].to_dict()
        totalwork = row.get("totalwork")
        sofar = row.get("sofar")
        age = row.get("data_age_seconds")
        remaining = row.get("time_remaining")
        if not totalwork or sofar is None or remaining is None or age is None or age > 300:
            return ToolResult(True, "ETA unavailable. Oracle is not reporting measurable progress for this operation.", data=frame, data_source="ORACLE GV$SESSION_LONGOPS", database=str(details.get("database_identity", {}).get("database_name") or "Active database"), observed_at=datetime.now(timezone.utc).isoformat(), rows_returned=len(frame), duration_seconds=float(result.get("duration_seconds", 0.0)), limitations=("Progress data is missing, invalid, or older than 5 minutes.",), safety_level="READ ONLY")
        completion = datetime.now(timezone.utc) + timedelta(seconds=int(remaining))
        row["estimated_completion_utc"] = completion.isoformat()
        row["confidence"] = "Oracle-reported"
        frame = pd.DataFrame([row])
        return ToolResult(True, "Oracle reports measurable operation progress; remaining time is an estimate, not a promise.", data=frame, data_source="ORACLE GV$SESSION_LONGOPS", database=str(details.get("database_identity", {}).get("database_name") or "Active database"), instance_scope=str(row.get("instance_id")), observed_at=datetime.now(timezone.utc).isoformat(), rows_returned=1, duration_seconds=float(result.get("duration_seconds", 0.0)), limitations=("ETA reflects Oracle's latest progress sample and may change.",), safety_level="READ ONLY")
    return _metadata_result(result, details, limitations=limitations)


def _run_safe_select(profile: AccountProfile, parameters: Mapping[str, Any], context: ExecutionContext, profiles: Mapping[str, Any], config: Mapping[str, Any]) -> ToolResult:
    if profile is not AccountProfile.SQL_LAB:
        return ToolResult(False, "Operation requires the SQL LAB profile.", safety_level="BLOCKED")
    sql = str(parameters.get("sql", ""))
    default_limit = int(config.get("sql_lab_default_row_limit", 100))
    max_limit = int(config.get("sql_lab_max_row_limit", 1000))
    try:
        validated = validate_select(
            sql,
            row_limit=int(parameters.get("row_limit", default_limit)),
            maximum_row_limit=max_limit,
            maximum_text_length=int(config.get("sql_lab_max_text_length", 10000)),
            allow_database_links=bool(config.get("allow_database_links_in_sql_lab", False)),
        )
    except SQLValidationError as exception:
        return ToolResult(False, str(exception), data_source="LOCAL SQL VALIDATOR", safety_level="BLOCKED")

    details = profiles[AccountProfile.SQL_LAB.value]
    connection = None
    cursor = None
    started = time.perf_counter()
    statement_submitted = False
    try:
        connection = create_profile_connection(AccountProfile.SQL_LAB, details)
        connection.call_timeout = int(config.get("sql_lab_timeout_seconds", 30)) * 1000
        cursor = connection.cursor()
        cursor.execute(validated.sql)
        columns = [str(column[0]).lower() for column in (cursor.description or [])]
        rows = cursor.fetchmany(validated.row_limit)
        truncated = len(rows) == validated.row_limit
        data = pd.DataFrame.from_records(rows, columns=columns)
        return ToolResult(
            True,
            f"Fetched {len(data)} row(s)." + (f" Only the first {validated.row_limit} rows were fetched." if truncated else ""),
            data=data,
            warning="The row cap limits rows fetched by the application, not work performed inside Oracle." if truncated else None,
            data_source="SQL LAB · RESTRICTED SELECT",
            database=str(details.get("database_identity", {}).get("database_name") or "Active database"),
            instance_scope=str(details.get("database_identity", {}).get("instance_name") or "SQL Lab profile"),
            observed_at=datetime.now(timezone.utc).isoformat(),
            rows_returned=len(data),
            duration_seconds=time.perf_counter() - started,
            limitations=("Cursor fetch was stopped at the configured row limit.", "No query result was written to chat history."),
            safety_level="RESTRICTED SELECT",
        )
    except Exception as exception:
        return ToolResult(False, sanitize_oracle_error(exception), data_source="SQL LAB · RESTRICTED SELECT", database=str(details.get("database_identity", {}).get("database_name") or "Active database"), observed_at=datetime.now(timezone.utc).isoformat(), duration_seconds=time.perf_counter() - started, warning="Driver details were suppressed.", safety_level="RESTRICTED SELECT")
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


def build_oracle_handlers(profiles: Mapping[str, Any], config: Mapping[str, Any]) -> dict[str, Any]:
    handlers: dict[str, Any] = {}
    for tool_name in _TOOL_QUERIES:
        handlers[tool_name] = lambda *, profile, parameters, context, preview, name=tool_name: _read_tool(name, profile, parameters, profiles, config)
    handlers["run_safe_select"] = lambda *, profile, parameters, context, preview: _run_safe_select(profile, parameters, context, profiles, config)
    return handlers


def prepare_oracle_action(
    tool_name: str,
    profile: AccountProfile,
    parameters: Mapping[str, Any],
    profiles: Mapping[str, Any],
    active_database_identity: Mapping[str, Any],
    config: Mapping[str, Any],
) -> ToolResult:
    if tool_name not in {"prepare_kill_session", "prepare_cancel_sql"}:
        return ToolResult(False, "Action is not registered for preview.", safety_level="BLOCKED")
    details = profiles.get(profile.value)
    if not details:
        return ToolResult(False, "Selected profile is not connected.", safety_level="BLOCKED")
    query = _read_query(
        profile,
        details,
        "session_details",
        {
            "sid": parameters.get("sid"),
            "serial_number": parameters.get("serial_number"),
            "instance_id": parameters.get("instance_id"),
        },
    )
    frame = query.get("data")
    if not query.get("ok"):
        return _metadata_result(query, details, safety_level="PREPARE ONLY")
    if not isinstance(frame, pd.DataFrame) or len(frame) != 1:
        return ToolResult(False, "Target identifiers did not resolve to exactly one session. No action was prepared.", data_source="ORACLE · READ ONLY", safety_level="BLOCKED")
    target = frame.iloc[0].to_dict()
    if not database_identity_matches(details.get("database_identity"), active_database_identity):
        return ToolResult(False, "Profile database does not match the active dashboard database.", safety_level="BLOCKED")
    target["transaction_active"] = (
        True if str(target.get("transaction_active", "")).upper() == "YES"
        else False if str(target.get("transaction_active", "")).upper() == "NO"
        else None
    )
    risk = assess_session_risk(
        target,
        protected_users=config.get("protected_users", ("SYS", "SYSTEM", "DBSNMP")),
        protected_modules=config.get("protected_modules", ("ORACLE_MONITORING_TOOL",)),
        critical_application_users=config.get("critical_application_users", ()),
    )
    action = "KILL_SESSION" if tool_name == "prepare_kill_session" else "CANCEL_SQL"
    preview = create_preview(
        action,
        target,
        active_database_identity,
        risk["risk"],
        int(config.get("action_preview_expiry_seconds", 60)),
    )
    preview["risk_reasons"] = list(risk["reasons"])
    preview["real_execution_enabled"] = bool(
        config.get("enable_kill_session" if action == "KILL_SESSION" else "enable_cancel_sql", False)
    )
    if action == "CANCEL_SQL":
        preview["statement_preview"] = None
        preview["limitations"] = [
            "Cancel SQL remains prepare-only until Oracle-version-specific syntax is validated.",
            "No fallback to KILL SESSION is permitted.",
        ]
    return ToolResult(
        True,
        "Action preview prepared. No Oracle action was executed.",
        data=preview,
        data_source="ORACLE · READ ONLY SESSION INSPECTION",
        database=str(active_database_identity.get("database_name") or "Active database"),
        instance_scope=str(target.get("instance_id")),
        observed_at=datetime.now(timezone.utc).isoformat(),
        rows_returned=1,
        duration_seconds=float(query.get("duration_seconds", 0.0)),
        limitations=tuple(preview.get("limitations", ())),
        safety_level=risk["risk"].value,
    )


def execute_operator_kill(
    details: Mapping[str, Any],
    preview: Mapping[str, Any],
    active_database_identity: Mapping[str, Any],
    typed_confirmation: str,
    acknowledged: bool,
    config: Mapping[str, Any],
) -> ToolResult:
    """Revalidate and execute only a fixed numeric KILL SESSION template."""
    if not bool(config.get("enable_kill_session", False)):
        return ToolResult(False, "Real kill-session action is disabled in local configuration.", safety_level="BLOCKED")
    valid, message = validate_confirmation(preview, typed_confirmation, acknowledged)
    if not valid:
        return ToolResult(False, message, safety_level="BLOCKED")
    if preview.get("risk") == "BLOCKED":
        return ToolResult(False, "Blocked risk level cannot be executed.", safety_level="BLOCKED")

    connection = None
    cursor = None
    started = time.perf_counter()
    try:
        connection = create_operator_connection(details)
        cursor = connection.cursor()
        cursor.execute("SELECT SYS_CONTEXT('USERENV','DB_NAME'), SYS_CONTEXT('USERENV','SERVICE_NAME') FROM dual")
        row = cursor.fetchone()
        current_database = {"database_name": row[0], "service_name": row[1]} if row else None
        if not database_identity_matches(preview.get("database_identity"), current_database):
            return ToolResult(False, "Database identity changed since preview. Execution was stopped.", safety_level="BLOCKED")

        target = preview["target"]
        parameters = {key: int(target[key]) for key in ("sid", "serial_number", "instance_id")}
        query = execute_query(connection, "session_details", parameters)
        if not query.get("ok"):
            return ToolResult(False, "Target revalidation failed. Execution was stopped.", warning=query.get("error"), safety_level="BLOCKED")
        frame = query.get("data")
        if not isinstance(frame, pd.DataFrame) or len(frame) != 1:
            return ToolResult(False, "Target did not resolve to exactly one current session. Execution was stopped.", safety_level="BLOCKED")
        current_target = frame.iloc[0].to_dict()
        same, reason = revalidate_target(preview, current_target, preview.get("database_identity"), current_database)
        if not same:
            return ToolResult(False, reason, safety_level="BLOCKED")
        target_risk = {
            **current_target,
            "transaction_active": str(current_target.get("transaction_active", "UNKNOWN")).upper() == "YES" if current_target.get("transaction_active") is not None else None,
        }
        from .risk_engine import assess_session_risk
        risk = assess_session_risk(
            target_risk,
            protected_users=config.get("protected_users", ("SYS", "SYSTEM", "DBSNMP")),
            protected_modules=config.get("protected_modules", ("ORACLE_MONITORING_TOOL",)),
            critical_application_users=config.get("critical_application_users", ()),
        )
        if risk["risk"].value == "BLOCKED":
            return ToolResult(False, "Target is protected by current risk policy. Execution was stopped.", warning="; ".join(risk["reasons"]), safety_level="BLOCKED")

        sid, serial, instance = parameters["sid"], parameters["serial_number"], parameters["instance_id"]
        if sid <= 0 or serial < 0 or instance <= 0:
            return ToolResult(False, "Target numeric identifiers are invalid.", safety_level="BLOCKED")
        statement = build_kill_statement(target, preview.get("database_identity", {}))
        statement_submitted = True
        cursor.execute(statement)
        result_message = "Kill request submitted. The session may be marked for kill while transaction rollback continues."
        error_code = None
        try:
            cursor.execute(
                "SELECT status FROM gv$session WHERE sid=:sid AND serial#=:serial_number AND inst_id=:instance_id",
                parameters,
            )
            after = cursor.fetchone()
            if after and str(after[0]).upper() == "KILLED":
                result_message = "Oracle reports ORA-00031 semantics: the session is marked for kill; rollback may continue."
            elif after:
                result_message = f"Kill request submitted; session status is {after[0]}. Rollback/completion is not guaranteed."
            else:
                result_message = "Target session is no longer visible after the kill request; rollback may continue."
        except Exception:
            result_message = "Kill request submitted. Follow-up status could not be read; rollback may continue."
        return ToolResult(True, result_message, data={"statement": statement, "execution_attempted": statement_submitted, "executed_at_utc": datetime.now(timezone.utc).isoformat(), "sanitized_error_code": error_code}, data_source="ORACLE · OPERATOR ACTION", database=current_database.get("database_name"), instance_scope=str(instance), observed_at=datetime.now(timezone.utc).isoformat(), duration_seconds=time.perf_counter() - started, limitations=("A kill request does not guarantee immediate session termination.", "Transaction rollback duration cannot be guaranteed."), safety_level="HIGH")
    except Exception as exception:
        code = get_oracle_error_code(exception)
        if code == "ORA-00031" and cursor is not None:
            after_status = "not confirmed by follow-up status"
            try:
                target = preview["target"]
                cursor.execute(
                    "SELECT status FROM gv$session WHERE sid=:sid AND serial#=:serial_number AND inst_id=:instance_id",
                    {
                        "sid": int(target["sid"]),
                        "serial_number": int(target["serial_number"]),
                        "instance_id": int(target["instance_id"]),
                    },
                )
                after = cursor.fetchone()
                if after:
                    after_status = str(after[0])
                else:
                    after_status = "session no longer visible"
            except Exception:
                pass
            return ToolResult(
                True,
                f"Oracle returned ORA-00031: the session was marked for kill ({after_status}); rollback may continue and completion is not immediate.",
                data={"execution_attempted": True, "sanitized_error_code": code, "executed_at_utc": datetime.now(timezone.utc).isoformat()},
                data_source="ORACLE · OPERATOR ACTION",
                database=str(preview.get("database_identity", {}).get("database_name") or "Active database"),
                instance_scope=str(preview.get("target", {}).get("instance_id")),
                observed_at=datetime.now(timezone.utc).isoformat(),
                duration_seconds=time.perf_counter() - started,
                limitations=("The session may be marked for kill while transaction rollback continues.", "Completion time cannot be guaranteed."),
                safety_level="HIGH",
            )
        return ToolResult(False, sanitize_oracle_error(exception), data={"execution_attempted": statement_submitted, "sanitized_error_code": code}, data_source="ORACLE · OPERATOR ACTION", observed_at=datetime.now(timezone.utc).isoformat(), duration_seconds=time.perf_counter() - started, warning=f"Sanitized Oracle code: {code or 'unavailable'}", safety_level="HIGH")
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