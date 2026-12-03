from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Mapping

import pandas as pd

from mock_data import DEMO_IDENTITY, collect_demo_metrics

from .audit import record_audit
from .confirmation import create_preview, validate_confirmation
from .models import AccountProfile, ExecutionContext, RiskLevel, ToolResult
from .risk_engine import assess_session_risk
from .sql_validator import SQLValidationError, validate_select
from .tool_executor import authorize_tool, revalidate_target


def _snapshot(config: Mapping[str, Any], session_state: Mapping[str, Any]) -> dict[str, Any]:
    state = session_state.get("assistant_demo_state", {"terminated_sessions": [], "cancelled_sessions": []})
    return collect_demo_metrics(dict(config), dict(state))


def _frame(batch: Mapping[str, Any], query_name: str) -> pd.DataFrame:
    result = batch["metrics"][query_name]
    data = result.get("data")
    if isinstance(data, pd.DataFrame):
        return data.copy()
    return pd.DataFrame([data]) if isinstance(data, dict) else pd.DataFrame()


def _target_for(batch: Mapping[str, Any], parameters: Mapping[str, Any]) -> dict[str, Any] | None:
    frame = _frame(batch, "session_details")
    for key in ("sid", "serial_number", "instance_id"):
        if key not in parameters:
            return None
        frame = frame[frame[key] == int(parameters[key])]
    if len(frame) != 1:
        return None
    target = frame.iloc[0].to_dict()
    transaction = str(target.get("transaction_active", "UNKNOWN")).upper()
    target["transaction_active"] = True if transaction == "YES" else False if transaction == "NO" else None
    return target


def _tool_payload(tool_name: str, parameters: Mapping[str, Any], batch: Mapping[str, Any], config: Mapping[str, Any]) -> Any:
    metrics = batch["metrics"]
    if tool_name == "get_database_health":
        return {"database": metrics["database_info"]["data"], "overview": metrics["overview_metrics"]["data"]}
    if tool_name == "get_active_sessions":
        return metrics["active_sessions"]["data"]
    if tool_name == "get_blocking_sessions":
        return metrics["blocking_sessions"]["data"]
    if tool_name == "get_session_details":
        frame = _frame(batch, "session_details")
        frame = frame[frame["sid"] == int(parameters["sid"])]
        if parameters.get("serial_number") is not None:
            frame = frame[frame["serial_number"] == int(parameters["serial_number"])]
        if parameters.get("instance_id") is not None:
            frame = frame[frame["instance_id"] == int(parameters["instance_id"])]
        return frame
    if tool_name == "get_sql_details":
        frame = _frame(batch, "sql_details")
        return frame[frame["sql_id"].str.lower() == str(parameters["sql_id"]).lower()]
    if tool_name == "get_display_cursor_plan":
        known_ids = set(_frame(batch, "top_sql")["sql_id"].astype(str).str.lower())
        if str(parameters.get("sql_id", "")).lower() not in known_ids:
            return {"message": "No synthetic plan is available for that SQL ID.", "plan": pd.DataFrame()}
        return metrics["display_cursor_plan"]["data"]
    if tool_name == "get_query_eta":
        frame = _frame(batch, "query_eta")
        for key in ("sid", "serial_number", "instance_id"):
            frame = frame[frame[key] == int(parameters[key])]
        if frame.empty:
            return {"message": "ETA unavailable. Oracle is not reporting measurable progress for this operation.", "basis": "Synthetic demo has no matching long operation."}
        row = frame.iloc[0].to_dict()
        if row.get("totalwork", 0) <= 0 or row.get("sofar") is None or row.get("data_age_seconds", 9999) > 300:
            return {"message": "ETA unavailable. Oracle is not reporting measurable progress for this operation.", "basis": "No fresh, valid progress sample."}
        percent = min(100.0, max(0.0, 100.0 * float(row["sofar"]) / float(row["totalwork"])))
        remaining = max(0, int(row["time_remaining"]))
        return {
            "message": "Synthetic ETA demonstration only; not an Oracle-reported live estimate.",
            "progress_percent": round(percent, 2),
            "elapsed_seconds": row["elapsed_seconds"],
            "remaining_seconds": remaining,
            "estimated_completion": (datetime.now(timezone.utc) + timedelta(seconds=remaining)).isoformat(),
            "data_age_seconds": row["data_age_seconds"],
            "basis": "Synthetic GV$SESSION_LONGOPS-like values",
            "confidence": "SIMULATED",
        }
    if tool_name == "get_tablespace_status":
        frame = _frame(batch, "tablespace_usage")
        threshold = float(parameters.get("minimum_percent", config.get("tablespace_warning_percent", 80)))
        return frame[frame["used_percent"] >= threshold]
    if tool_name == "get_recent_alerts":
        return metrics["recent_alerts"]["data"]
    if tool_name == "run_safe_select":
        query = validate_select(
            str(parameters.get("sql", "")),
            row_limit=int(parameters.get("row_limit", config.get("sql_lab_default_row_limit", 100))),
            maximum_row_limit=int(config.get("sql_lab_max_row_limit", 1000)),
            allow_database_links=bool(config.get("allow_database_links_in_sql_lab", False)),
        )
        sample = pd.DataFrame([
            {"order_id": "DEMO-10021", "status": "PROCESSING", "net_amount": 164.25},
            {"order_id": "DEMO-10022", "status": "SHIPPED", "net_amount": 82.10},
        ]).head(query.row_limit)
        return sample
    raise ValueError("No synthetic handler is registered for this tool.")


def run_demo_tool(
    tool_name: str,
    profile: AccountProfile,
    parameters: Mapping[str, Any],
    session_state: Mapping[str, Any],
    config: Mapping[str, Any],
) -> ToolResult:
    if profile not in AccountProfile:
        return ToolResult(False, "Selected account profile is invalid.", safety_level="BLOCKED")
    batch = _snapshot(config, session_state)
    if tool_name in {"prepare_kill_session", "prepare_cancel_sql"}:
        target = _target_for(batch, parameters)
        if target is None:
            return ToolResult(False, "No unique synthetic session matches SID, serial number, and instance.", safety_level="BLOCKED")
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
            DEMO_IDENTITY,
            risk["risk"],
            int(config.get("action_preview_expiry_seconds", 60)),
            demo_mode=True,
        )
        preview["risk_reasons"] = list(risk["reasons"])
        return ToolResult(
            True,
            "SIMULATION ONLY · action preview prepared. No Oracle command was executed.",
            data=preview,
            data_source="SYNTHETIC DEMO DATA",
            database=DEMO_IDENTITY["database_name"],
            instance_scope=str(target.get("instance_id")),
            observed_at=datetime.now(timezone.utc).isoformat(),
            rows_returned=1,
            safety_level=risk["risk"].value,
            limitations=("Synthetic session identifiers are demonstration data only.", "This preview does not contact Oracle."),
        )
    try:
        payload = _tool_payload(tool_name, parameters, batch, config)
    except SQLValidationError as exception:
        return ToolResult(False, str(exception), data_source="LOCAL SQL VALIDATOR", safety_level="BLOCKED")
    except (KeyError, ValueError, TypeError) as exception:
        return ToolResult(False, "The requested synthetic tool could not be safely resolved.", warning=type(exception).__name__, safety_level="BLOCKED")
    rows = len(payload) if isinstance(payload, (pd.DataFrame, list, tuple)) else (1 if payload else 0)
    message = "Synthetic demonstration result. No Oracle connection or query was made."
    limitations = ("All displayed data is generated synthetic content.",)
    if tool_name == "run_safe_select":
        message = "SIMULATION ONLY · SELECT was validated but not executed."
        limitations = ("No Oracle connection was opened.", "Rows are illustrative and are not query results.")
    return ToolResult(
        True,
        message,
        data=payload,
        data_source="SYNTHETIC DEMO DATA",
        database=DEMO_IDENTITY["database_name"],
        instance_scope=DEMO_IDENTITY["instance_name"],
        observed_at=batch["refreshed_at"],
        rows_returned=rows,
        duration_seconds=batch["duration_seconds"],
        limitations=limitations,
        safety_level="SIMULATED SELECT" if tool_name == "run_safe_select" else "READ ONLY DEMONSTRATION",
    )


def execute_demo_action(
    action: str,
    profile: AccountProfile,
    parameters: Mapping[str, Any],
    preview: dict[str, Any] | None,
    typed_confirmation: str,
    acknowledged: bool,
    session_state: dict[str, Any],
    config: Mapping[str, Any],
) -> ToolResult:
    tool_name = "execute_kill_session" if action == "KILL_SESSION" else "execute_cancel_sql"
    if profile is not AccountProfile.OPERATOR:
        return ToolResult(False, "Operation requires the Operator profile.", safety_level="BLOCKED")
    if not preview or preview.get("action") != action:
        return ToolResult(False, "Action preview is missing or does not match the requested action.", safety_level="BLOCKED")
    valid, reason = validate_confirmation(preview, typed_confirmation, acknowledged)
    if not valid:
        record_audit({
            "profile": profile.value,
            "tool": tool_name,
            "intent": action,
            "target_sid": preview.get("target", {}).get("sid"),
            "target_serial": preview.get("target", {}).get("serial_number"),
            "target_instance": preview.get("target", {}).get("instance_id"),
            "risk": preview.get("risk"),
            "confirmation_received": bool(typed_confirmation and acknowledged),
            "execution_attempted": False,
            "execution_result": "CONFIRMATION_REJECTED",
            "sanitized_error_code": "CONFIRMATION_BLOCKED",
            "demo_mode": True,
        }, retention_days=int(config.get("audit_retention_days", 180)))
        return ToolResult(False, reason, data_source="SYNTHETIC DEMO DATA", safety_level="BLOCKED")
    if preview.get("risk") == RiskLevel.BLOCKED.value:
        return ToolResult(False, "Blocked risk level cannot be executed.", safety_level="BLOCKED")

    batch = _snapshot(config, session_state)
    current_target = _target_for(batch, preview.get("target", {}))
    same, reason = revalidate_target(preview, current_target, preview.get("database_identity"), DEMO_IDENTITY)
    if not same:
        preview["stale"] = True
        return ToolResult(False, f"SIMULATION ONLY · revalidation failed: {reason}", data_source="SYNTHETIC DEMO DATA", safety_level="BLOCKED")
    context = ExecutionContext(
        selected_profile=profile,
        profile_connected=True,
        demo_mode=True,
        profile_database_identity=DEMO_IDENTITY,
        active_database_identity=DEMO_IDENTITY,
        request_timestamp=datetime.now(timezone.utc).timestamp(),
        request_expires_at=datetime.now(timezone.utc).timestamp() + 30,
    )
    allowed, reason = authorize_tool(
        tool_name,
        profile,
        context,
        parameters,
        config,
        preview=preview,
        typed_confirmation=typed_confirmation,
        acknowledged=acknowledged,
        target_refreshed=True,
        revalidated=True,
    )
    if not allowed:
        return ToolResult(False, reason, safety_level="BLOCKED")

    target = preview["target"]
    key = f"{int(target['instance_id'])}:{int(target['sid'])}:{int(target['serial_number'])}"
    state = session_state.setdefault("assistant_demo_state", {"terminated_sessions": [], "cancelled_sessions": []})
    if action == "KILL_SESSION":
        after = "TERMINATED (SIMULATED)"
    else:
        after = "SQL CANCELLED (SIMULATED)"
    try:
        audit_id = record_audit({
            "profile": profile.value,
            "database_name": DEMO_IDENTITY["database_name"],
            "database_unique_name": DEMO_IDENTITY["database_unique_name"],
            "service_name": DEMO_IDENTITY["service_name"],
            "instance_name": DEMO_IDENTITY["instance_name"],
            "tool": tool_name,
            "intent": action,
            "target_sid": int(target["sid"]),
            "target_serial": int(target["serial_number"]),
            "target_instance": int(target["instance_id"]),
            "target_username": target.get("username"),
            "target_sql_id": target.get("sql_id"),
            "risk": preview.get("risk"),
            "confirmation_received": True,
            "execution_attempted": False,
            "execution_result": "SIMULATED",
            "duration_seconds": 0.0,
            "demo_mode": True,
            "before_state_summary": f"{target.get('status')} session {key}",
            "after_state_summary": after,
        }, retention_days=int(config.get("audit_retention_days", 180)))
    except Exception:
        return ToolResult(False, "Local audit storage is unavailable. The simulated action was not applied.", safety_level="BLOCKED")
    if action == "KILL_SESSION" and key not in state["terminated_sessions"]:
        state["terminated_sessions"].append(key)
    elif action == "CANCEL_SQL" and key not in state["cancelled_sessions"]:
        state["cancelled_sessions"].append(key)
    preview["executed"] = True
    return ToolResult(
        True,
        "SIMULATION ONLY · No Oracle command was executed.",
        data={"audit_id": audit_id, "session_state": after},
        data_source="SYNTHETIC DEMO DATA",
        database=DEMO_IDENTITY["database_name"],
        instance_scope=str(target["instance_id"]),
        observed_at=datetime.now(timezone.utc).isoformat(),
        rows_returned=1,
        safety_level="SIMULATED ACTION",
        limitations=("No Oracle cursor or connection was created.", "Only current browser-session demo data changed."),
    )


def reset_demo_state(session_state: dict[str, Any]) -> None:
    session_state["assistant_demo_state"] = {"terminated_sessions": [], "cancelled_sessions": []}
    session_state.pop("assistant_action_preview", None)
    session_state.pop("assistant_typed_confirmation", None)
    session_state.pop("assistant_action_acknowledgement", None)
    session_state["assistant_preview_confirmation_ready"] = False
    session_state.pop("assistant_action_result", None)