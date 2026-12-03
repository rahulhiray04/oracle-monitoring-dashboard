from __future__ import annotations

import hmac
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Mapping

import pandas as pd
import streamlit as st

from mock_data import DEMO_IDENTITY

from .audit import audit_events_csv, list_audit_events, record_audit, update_audit_event
from .confirmation import validate_confirmation
from .demo_tools import execute_demo_action, reset_demo_state, run_demo_tool
from .help import get_help_commands, queue_assistant_command
from .intent_parser import parse_intent
from .models import AccountProfile, AssistantIntent, ExecutionContext, RiskLevel, ToolResult
from .oracle_tools import build_oracle_handlers, execute_operator_kill, prepare_oracle_action
from .response_formatter import format_tool_result, unknown_intent_response, unsupported_operation_response
from .tool_executor import authorize_tool, database_identity_matches, execute_registered_tool, test_profile_connection
from .tool_registry import INTENT_TO_TOOL, TOOL_REGISTRY


PROFILE_LABELS = {
    AccountProfile.MONITORING: "MONITORING • READ ONLY",
    AccountProfile.SQL_LAB: "SQL LAB • RESTRICTED SELECT",
    AccountProfile.OPERATOR: "OPERATOR • PRIVILEGED ACTIONS",
}
PROFILE_NAMES = {
    AccountProfile.MONITORING: "Monitoring Account",
    AccountProfile.SQL_LAB: "SQL Lab Account",
    AccountProfile.OPERATOR: "Operator Account",
}
PROFILE_COLORS = {
    AccountProfile.MONITORING: "green",
    AccountProfile.SQL_LAB: "blue",
    AccountProfile.OPERATOR: "orange",
}
_PROFILE_FIELDS = ("profile_name", "host", "port", "service_name", "username", "password")
_ADDRESS_FIELDS = ("host", "port", "service_name")


def initialize_state() -> None:
    st.session_state.setdefault("assistant_profiles", {})
    st.session_state.setdefault("assistant_selected_profile", AccountProfile.MONITORING)
    st.session_state.setdefault("assistant_chat_history", [])
    st.session_state.setdefault("assistant_safety_level", "READ ONLY")
    st.session_state.setdefault("assistant_last_request", "Not yet")
    st.session_state.setdefault("assistant_preview_confirmation_ready", False)
    st.session_state.setdefault("assistant_pending_command", None)


def _profile_key(profile: AccountProfile, field: str) -> str:
    return f"assistant_profile_{profile.value.lower()}_{field}"


def _clear_profile(profile: AccountProfile) -> None:
    st.session_state.setdefault("assistant_profiles", {}).pop(profile.value, None)
    for field in _PROFILE_FIELDS:
        st.session_state.pop(_profile_key(profile, field), None)


def _clear_chat() -> None:
    st.session_state["assistant_chat_history"] = []


def _profile_changed() -> None:
    st.session_state["assistant_preview_confirmation_ready"] = False
    st.session_state.pop("assistant_typed_confirmation", None)
    st.session_state["assistant_action_acknowledgement"] = False


def _profile_store() -> dict[str, Any]:
    return st.session_state.setdefault("assistant_profiles", {})


def _copy_address(source: AccountProfile, target: AccountProfile) -> None:
    profiles = _profile_store()
    source_details = profiles.get(source.value)
    if not source_details or source is target:
        st.session_state["assistant_copy_message"] = "Test and configure a different source profile before copying its connection address."
        return
    target_details = dict(profiles.get(target.value, {}))
    for field in _ADDRESS_FIELDS:
        target_details[field] = source_details.get(field)
        st.session_state[_profile_key(target, field)] = source_details.get(field)
    target_details["connected"] = False
    target_details.pop("database_identity", None)
    target_details.pop("tested_at", None)
    profiles[target.value] = target_details
    st.session_state["assistant_copy_message"] = "Host, port, and service name copied. Username and password were not copied; the target profile must be tested separately."


def _active_profile_state(demo_mode: bool, active_database_identity: Mapping[str, Any]) -> tuple[AccountProfile, bool, Mapping[str, Any] | None, Mapping[str, Any] | None]:
    selected = st.session_state.get("assistant_selected_profile", AccountProfile.MONITORING)
    if not isinstance(selected, AccountProfile):
        selected = AccountProfile.MONITORING
        st.session_state["assistant_selected_profile"] = selected
    if demo_mode:
        return selected, True, DEMO_IDENTITY, None
    stored = _profile_store().get(selected.value, {})
    connected = bool(stored.get("connected"))
    return selected, connected, stored.get("database_identity"), stored


def render_profile_settings(demo_mode: bool, active_database_identity: Mapping[str, Any]) -> None:
    initialize_state()
    st.title("Database Account Profiles")
    st.caption("Each profile has separate session-only credentials and a separate connection context. Selecting a profile never connects it.")
    if demo_mode:
        st.info("Demo Mode is isolated from Oracle. Profile forms and connection tests are disabled while synthetic data is active.")
        for profile in AccountProfile:
            st.badge(PROFILE_LABELS[profile], color=PROFILE_COLORS[profile], width="stretch")
            st.caption(f"{PROFILE_NAMES[profile]} · DEMO SIMULATED · no Oracle credentials used")
        return

    with st.container(border=True):
        st.subheader("COPY CONNECTION ADDRESS")
        st.caption("Copies only Host, Port, and Service Name. Usernames and passwords are never copied.")
        source_col, target_col, copy_col = st.columns([1, 1, 1])
        source = source_col.selectbox("Copy address from", list(AccountProfile), key="assistant_copy_source", format_func=lambda item: PROFILE_NAMES[item])
        target = target_col.selectbox("Copy address to", list(AccountProfile), key="assistant_copy_target", format_func=lambda item: PROFILE_NAMES[item])
        if copy_col.button("COPY CONNECTION ADDRESS", key="copy_profile_address", width="stretch"):
            _copy_address(source, target)
        if st.session_state.get("assistant_copy_message"):
            st.caption(st.session_state.pop("assistant_copy_message"))

    for profile in AccountProfile:
        stored = _profile_store().get(profile.value, {})
        for field in _PROFILE_FIELDS:
            default = stored.get(field, PROFILE_NAMES[profile] if field == "profile_name" else 1521 if field == "port" else "")
            st.session_state.setdefault(_profile_key(profile, field), default)
        status_col, name_col = st.columns([1, 4])
        with status_col:
            st.badge(PROFILE_LABELS[profile], color=PROFILE_COLORS[profile], width="stretch")
            if stored.get("connected"):
                st.success("Connected / test passed")
            else:
                st.caption("Disconnected")
        with name_col:
            st.subheader(PROFILE_NAMES[profile])
        if profile is AccountProfile.OPERATOR:
            st.warning("Privileged credentials are held only for the current application session. Use a dedicated audited operator account. Do not use SYS or SYSTEM.")

        with st.form(f"assistant_profile_form_{profile.value}"):
            name = st.text_input("Profile name", key=_profile_key(profile, "profile_name"), placeholder=PROFILE_NAMES[profile])
            host = st.text_input("Host", key=_profile_key(profile, "host"), placeholder="dbserver.company.net")
            port = st.number_input("Port", min_value=1, max_value=65535, step=1, key=_profile_key(profile, "port"))
            service = st.text_input("Service name", key=_profile_key(profile, "service_name"), placeholder="ORCLPDB1")
            username = st.text_input("Username", key=_profile_key(profile, "username"), placeholder="Dedicated least-privilege account")
            password = st.text_input("Password", key=_profile_key(profile, "password"), type="password", placeholder="Stored in session memory only")
            test_clicked = st.form_submit_button(
                "Test Connection",
                icon=":material/lan:",
                key=f"test_assistant_profile_{profile.value}",
            )
            clear_clicked = st.form_submit_button(
                "Clear profile",
                on_click=_clear_profile,
                args=(profile,),
                key=f"clear_assistant_profile_{profile.value}",
            )

        if clear_clicked:
            st.info(f"{PROFILE_NAMES[profile]} cleared from this browser session.")
        elif test_clicked:
            trimmed = {"profile_name": name.strip(), "host": host.strip(), "port": int(port), "service_name": service.strip(), "username": username.strip(), "password": password}
            missing = next((field for field in ("profile_name", "host", "service_name", "username", "password") if not trimmed[field]), None)
            reused_password = any(
                other is not profile
                and bool(_profile_store().get(other.value, {}).get("password"))
                and hmac.compare_digest(
                    str(_profile_store()[other.value]["password"]),
                    trimmed["password"],
                )
                for other in AccountProfile
            )
            if missing:
                st.error(f"{missing.replace('_', ' ').title()} is required.")
            elif reused_password:
                st.error("Use a unique password for each account profile. This profile was not tested.")
            elif profile is AccountProfile.OPERATOR and trimmed["username"].upper() in {"SYS", "SYSTEM"}:
                st.error("Do not use SYS or SYSTEM for the Operator profile. Use a dedicated audited operator account.")
            else:
                with st.spinner(f"Testing {PROFILE_NAMES[profile]}..."):
                    result = test_profile_connection(profile, trimmed)
                if result.get("ok") and database_identity_matches(result.get("database_identity"), active_database_identity):
                    _profile_store()[profile.value] = {
                        **trimmed,
                        "connected": True,
                        "database_identity": result["database_identity"],
                        "tested_at": result.get("tested_at"),
                    }
                    st.success(f"{PROFILE_NAMES[profile]} test succeeded and matches the active dashboard database.")
                elif result.get("ok"):
                    _profile_store()[profile.value] = {
                        **trimmed,
                        "connected": False,
                        "database_identity": result.get("database_identity"),
                        "tested_at": None,
                    }
                    st.error("Profile connected to a different database identity. It is not available to the Assistant.")
                else:
                    _profile_store()[profile.value] = {**trimmed, "connected": False, "last_error": result.get("error")}
                    st.error(result.get("error", "Profile connection failed."))
        current = _profile_store().get(profile.value, {})
        st.caption(f"Last successful test: {current.get('tested_at') or 'Never'}")
        st.divider()


def _safe_request_summary(intent) -> str:
    if intent.intent is AssistantIntent.RUN_SAFE_SELECT:
        return "RUN_SAFE_SELECT · query text omitted from session history"
    if intent.intent is AssistantIntent.UNKNOWN:
        return "Unmapped request · original text omitted from session history"
    values = {key: value for key, value in intent.parameters.items() if key != "sql"}
    suffix = ", ".join(f"{key}={value}" for key, value in values.items())
    return intent.intent.value + (f" · {suffix}" if suffix else "")


def _make_context(profile: AccountProfile, connected: bool, profile_identity, active_identity, demo_mode: bool) -> ExecutionContext:
    now = time.time()
    return ExecutionContext(
        selected_profile=profile,
        profile_connected=connected,
        demo_mode=demo_mode,
        profile_database_identity=profile_identity,
        active_database_identity=active_identity,
        request_timestamp=now,
        request_expires_at=now + 60,
    )


def _audit_preview(
    profile: AccountProfile,
    tool_name: str,
    preview: Mapping[str, Any],
    demo_mode: bool,
    config: Mapping[str, Any],
) -> None:
    target = preview.get("target", {})
    record_audit({
        "profile": profile.value,
        "database_name": preview.get("database_identity", {}).get("database_name"),
        "database_unique_name": preview.get("database_identity", {}).get("database_unique_name"),
        "service_name": preview.get("database_identity", {}).get("service_name"),
        "instance_name": preview.get("database_identity", {}).get("instance_name"),
        "oracle_username": _profile_store().get(profile.value, {}).get("username") if not demo_mode else "DEMO_USER",
        "tool": tool_name,
        "intent": tool_name.upper(),
        "target_sid": target.get("sid"),
        "target_serial": target.get("serial_number"),
        "target_instance": target.get("instance_id"),
        "target_username": target.get("username"),
        "target_sql_id": target.get("sql_id"),
        "risk": preview.get("risk"),
        "execution_result": "PREVIEWED",
        "demo_mode": demo_mode,
        "execution_attempted": False,
        "before_state_summary": f"{target.get('status', 'UNKNOWN')} session previewed",
    }, retention_days=int(config.get("audit_retention_days", 180)))


def _handle_request(prompt: str, profile: AccountProfile, connected: bool, profile_identity, profile_details, active_identity, demo_mode: bool, config: Mapping[str, Any]) -> tuple[str, ToolResult | None, str | None]:
    intent = parse_intent(prompt)
    safe_summary = _safe_request_summary(intent)
    if intent.unsupported_operation:
        return unsupported_operation_response(intent.unsupported_operation), None, None
    if intent.intent is AssistantIntent.UNKNOWN:
        return unknown_intent_response(), None, None
    if intent.missing_parameters:
        return "Missing required identifiers: " + ", ".join(intent.missing_parameters) + ". No identifiers were guessed.", None, None
    if intent.intent in {AssistantIntent.EXECUTE_KILL_SESSION, AssistantIntent.EXECUTE_CANCEL_SQL}:
        return "Privileged actions are never executed from chat text. Prepare a preview, select the Operator profile, and use the typed confirmation panel below.", None, INTENT_TO_TOOL[intent.intent.value]

    tool_name = INTENT_TO_TOOL.get(intent.intent.value)
    if not tool_name:
        return unknown_intent_response(), None, None
    context = _make_context(profile, connected, profile_identity, active_identity, demo_mode)
    allowed, reason = authorize_tool(tool_name, profile, context, intent.parameters, config)
    if not allowed:
        return reason, None, tool_name

    if tool_name in {"prepare_kill_session", "prepare_cancel_sql"}:
        if demo_mode:
            result = run_demo_tool(tool_name, profile, intent.parameters, st.session_state, config)
        else:
            result = prepare_oracle_action(tool_name, profile, intent.parameters, _profile_store(), active_identity, config)
        if result.ok and isinstance(result.data, dict) and result.data.get("preview_id"):
            st.session_state["assistant_action_preview"] = result.data
            st.session_state["assistant_preview_tool"] = tool_name
            st.session_state["assistant_preview_profile"] = profile
            st.session_state["assistant_preview_confirmation_ready"] = False
            st.session_state.pop("assistant_typed_confirmation", None)
            st.session_state.pop("assistant_action_acknowledgement", None)
            _audit_preview(profile, tool_name, result.data, demo_mode, config)
        return result.message, result, tool_name

    if demo_mode:
        result = run_demo_tool(tool_name, profile, intent.parameters, st.session_state, config)
    else:
        handlers = build_oracle_handlers(_profile_store(), config)
        result = execute_registered_tool(
            tool_name,
            profile,
            context,
            intent.parameters,
            config,
            handlers,
        )
    return result.message, result, tool_name


def _render_result(result: ToolResult, *, allow_csv: bool = False) -> None:
    st.markdown(result.message)
    metadata = [
        f"Source: {result.data_source}",
        f"Database: {result.database or 'Unavailable'}",
        f"Instance scope: {result.instance_scope or 'Not specified'}",
        f"Observed: {result.observed_at or 'Unavailable'}",
        f"Rows: {result.rows_returned}",
        f"Duration: {result.duration_seconds:.3f}s",
        f"Safety: {result.safety_level}",
    ]
    st.caption(" · ".join(metadata))
    if result.warning:
        st.warning(result.warning)
    if result.missing_privilege:
        st.caption(f"Expected view(s): {result.missing_privilege}")
    for limitation in result.limitations:
        st.caption(f"Limitation: {limitation}")
    data = result.data
    if isinstance(data, pd.DataFrame):
        st.dataframe(data, hide_index=True, width="stretch", alt="DBA Assistant tool result")
        if allow_csv and result.ok and not data.empty:
            st.download_button(
                "Download fetched rows as CSV",
                data=data.to_csv(index=False).encode("utf-8"),
                file_name="sql_lab_results.csv",
                mime="text/csv",
                key=f"assistant_csv_{uuid.uuid4().hex}",
            )
    elif isinstance(data, dict):
        for key, value in data.items():
            if isinstance(value, pd.DataFrame):
                st.subheader(str(key).replace("_", " ").title())
                st.dataframe(value, hide_index=True, width="stretch", alt=f"{key} Assistant result")
            elif isinstance(value, (str, int, float, bool)) or value is None:
                st.caption(f"{str(key).replace('_', ' ').title()}: {value if value is not None else 'Unavailable'}")
            else:
                st.write(value)


def _render_chat(profile: AccountProfile, connected: bool, profile_identity, profile_details, active_identity, demo_mode: bool, config: Mapping[str, Any]) -> None:
    if st.button("Clear chat", key="clear_assistant_chat", icon=":material/delete_sweep:"):
        _clear_chat()
        st.rerun()
    history = st.session_state["assistant_chat_history"]
    pending_command = st.session_state.get("assistant_pending_command")
    if pending_command:
        st.info("Example staged from Assistant Help. Review or edit it below. Nothing runs until you explicitly send it.")
        with st.form("assistant_review_staged_command"):
            reviewed_command = st.text_input(
                "Review/edit command",
                key="assistant_review_command",
                max_chars=12000,
            )
            send_staged = st.form_submit_button("Send command", type="primary", icon=":material/send:")
            cancel_staged = st.form_submit_button("Cancel example")
        if cancel_staged:
            st.session_state["assistant_pending_command"] = None
            st.session_state.pop("assistant_review_command", None)
            st.rerun()
        if send_staged:
            prompt = reviewed_command
            st.session_state["assistant_pending_command"] = None
        else:
            prompt = None
    else:
        prompt = st.chat_input("Ask a controlled Oracle DBA question", key="assistant_chat_input", max_chars=12000)
    last_result = None
    current_safe_summary = None
    response_text = None
    selected_tool = None
    if prompt:
        parsed = parse_intent(prompt)
        current_safe_summary = _safe_request_summary(parsed)
        response_text, last_result, selected_tool = _handle_request(
            prompt,
            profile,
            connected,
            profile_identity,
            profile_details,
            active_identity,
            demo_mode,
            config,
        )
        history.append({"role": "user", "content": current_safe_summary})
        history.append({"role": "assistant", "content": response_text[:1600]})
        limit = max(2, int(config.get("chat_history_limit", 50)))
        st.session_state["assistant_chat_history"] = history[-limit:]
        st.session_state["assistant_last_request"] = datetime.now(timezone.utc).isoformat()
        st.session_state["assistant_safety_level"] = last_result.safety_level if last_result else ("PREVIEW ONLY" if selected_tool and selected_tool.startswith("prepare_") else "BLOCKED" if not selected_tool else "READ ONLY")

    visible_history = st.session_state["assistant_chat_history"]
    if prompt:
        visible_history = visible_history[:-2]
    for message in visible_history:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    if prompt:
        with st.chat_message("user"):
            st.markdown(prompt)
        with st.chat_message("assistant"):
            st.caption(f"Parsed intent: {current_safe_summary} · Tool: {selected_tool or 'none'} · Profile: {PROFILE_LABELS[profile]}")
            st.markdown(response_text or "No response.")
            if last_result is not None:
                _render_result(last_result, allow_csv=selected_tool == "run_safe_select")

    st.caption("Supported examples: show health · show blockers · show session 412 · SQL details for SQL ID abc123 · plan for SQL ID abc123 · estimate SID 412 serial 19827 instance 1 · tablespaces above 80% · prepare kill session SID 412 serial 19827 instance 1")


def _render_sql_lab(profile: AccountProfile, connected: bool, profile_identity, active_identity, demo_mode: bool, config: Mapping[str, Any]) -> None:
    st.subheader("SQL LAB • RESTRICTED SELECT")
    st.caption("Local layered validator; the Oracle SQL Lab account remains the primary security boundary. Results are not stored in chat history.")
    st.warning("Only the first configured number of rows are fetched by the application; this does not limit work performed inside Oracle.")
    st.caption(f"Driver call timeout: {int(config.get('sql_lab_timeout_seconds', 30))} seconds. Cancellation is not exposed because this synchronous local runner cannot guarantee safe per-request Oracle cancellation.")
    with st.form("assistant_sql_lab_form"):
        sql = st.text_area("One SELECT or WITH...SELECT statement", key="assistant_sql_lab_text", height=180, placeholder="SELECT order_id, status FROM approved_schema.orders")
        row_limit = st.number_input(
            "Maximum rows to fetch",
            min_value=1,
            max_value=int(config.get("sql_lab_max_row_limit", 1000)),
            value=int(config.get("sql_lab_default_row_limit", 100)),
            step=1,
            key="assistant_sql_lab_row_limit",
        )
        run_clicked = st.form_submit_button("Validate and run SELECT", type="primary", icon=":material/play_arrow:")
    if run_clicked:
        profile, current_connected, profile_identity, profile_details = _active_profile_state(demo_mode, active_identity)
        parameters = {"sql": sql, "row_limit": int(row_limit)}
        context = _make_context(profile, current_connected, profile_identity, active_identity, demo_mode)
        allowed, reason = authorize_tool("run_safe_select", profile, context, parameters, config)
        if not allowed:
            st.error(reason)
        elif demo_mode:
            result = run_demo_tool("run_safe_select", profile, parameters, st.session_state, config)
            _render_result(result, allow_csv=True)
        else:
            handler = build_oracle_handlers(_profile_store(), config)["run_safe_select"]
            result = handler(profile=profile, parameters=parameters, context=context, preview=None)
            _render_result(result, allow_csv=True)


def _render_action_preview(demo_mode: bool, active_identity: Mapping[str, Any], config: Mapping[str, Any]) -> None:
    preview = st.session_state.get("assistant_action_preview")
    if not preview:
        return
    st.divider()
    with st.container(border=True):
        st.subheader("ACTION PREVIEW")
        if demo_mode:
            st.warning("SIMULATION ONLY · SYNTHETIC TARGET · NO ORACLE COMMAND WILL BE EXECUTED")
        elif preview.get("action") == "CANCEL_SQL":
            st.warning("Cancel SQL is prepare-only until Oracle-version-specific syntax has been verified. No fallback to Kill Session is allowed.")
        target = preview.get("target", {})
        identity = preview.get("database_identity", {})
        cols = st.columns(3)
        cols[0].metric("Action", "Kill Oracle session" if preview.get("action") == "KILL_SESSION" else "Cancel SQL")
        cols[1].metric("Risk level", preview.get("risk", "UNKNOWN"))
        expires_in = max(0, int(float(preview.get("expires_at", 0)) - time.time()))
        cols[2].metric("Preview expires in", f"{expires_in}s")
        st.write({
            "Database": identity.get("database_name"),
            "Service": identity.get("service_name"),
            "Instance": target.get("instance_id"),
            "SID": target.get("sid"),
            "Serial#": target.get("serial_number"),
            "Database User": target.get("username"),
            "Machine": target.get("machine"),
            "Program": target.get("program"),
            "Module": target.get("module"),
            "SQL ID": target.get("sql_id"),
            "Status": target.get("status"),
            "Current Wait": target.get("event"),
            "Blocking Sessions": target.get("blocking_sessions", "Unknown"),
            "Transaction Active": target.get("transaction_active", "Unknown"),
            "Undo Blocks": target.get("undo_blocks", "Unavailable"),
            "Elapsed Time": target.get("elapsed_seconds", "Unavailable"),
        })
        st.markdown("**Expected effect**")
        st.markdown("- The target session may be disconnected or interrupted.\n- An active transaction may roll back.\n- Blocked sessions may resume after rollback.\n- Application retry or connection-pool recovery may occur.\n- Business work may be lost; rollback duration cannot be guaranteed.")
        if preview.get("statement_preview"):
            st.markdown("**Fixed statement preview; not submitted at this stage**")
            st.code(preview["statement_preview"], language="sql")
        else:
            st.caption("No executable statement is available for this action in the current mode/version policy.")
        if preview.get("risk_reasons"):
            st.warning("Risk factors: " + "; ".join(preview["risk_reasons"]))

        cancel_col, refresh_col, continue_col = st.columns(3)
        if cancel_col.button("Cancel preview", key="assistant_cancel_preview"):
            st.session_state.pop("assistant_action_preview", None)
            st.session_state["assistant_preview_confirmation_ready"] = False
            st.session_state.pop("assistant_typed_confirmation", None)
            st.session_state.pop("assistant_action_acknowledgement", None)
            st.rerun()
        if refresh_col.button("Refresh target", key="assistant_refresh_preview"):
            profile, connected, _, _ = _active_profile_state(demo_mode, active_identity)
            tool = "prepare_kill_session" if preview.get("action") == "KILL_SESSION" else "prepare_cancel_sql"
            parameters = {key: target.get(key) for key in ("sid", "serial_number", "instance_id")}
            if demo_mode:
                result = run_demo_tool(tool, profile, parameters, st.session_state, config)
            else:
                result = prepare_oracle_action(tool, profile, parameters, _profile_store(), active_identity, config) if connected else ToolResult(False, "Selected profile is not connected.")
            if result.ok and isinstance(result.data, dict):
                st.session_state["assistant_action_preview"] = result.data
                st.session_state["assistant_preview_profile"] = profile
                st.session_state["assistant_preview_confirmation_ready"] = False
                st.session_state.pop("assistant_typed_confirmation", None)
                st.session_state.pop("assistant_action_acknowledgement", None)
                st.rerun()
            else:
                preview["stale"] = True
                st.error(result.message)
        if continue_col.button(
            "Continue to confirmation",
            key="assistant_continue_confirmation",
            disabled=bool(preview.get("stale")) or expires_in <= 0 or preview.get("risk") == RiskLevel.BLOCKED.value,
        ):
            st.session_state["assistant_preview_confirmation_ready"] = True

        if st.session_state.get("assistant_preview_confirmation_ready"):
            expected = preview.get("confirmation_text", "")
            st.caption(f"Type exactly: `{expected}`. The value is not prefilled.")
            typed = st.text_input("Typed confirmation", key="assistant_typed_confirmation", placeholder="Enter the exact command shown above")
            acknowledged = st.checkbox("I understand this can interrupt database work and trigger rollback or application errors.", key="assistant_action_acknowledgement")
            confirmation_valid, confirmation_message = validate_confirmation(preview, typed, acknowledged)
            profile, connected, profile_identity, _ = _active_profile_state(demo_mode, active_identity)
            operator_ready = profile is AccountProfile.OPERATOR and connected
            if not operator_ready:
                st.info("Operation requires the Operator profile.")
            is_kill = preview.get("action") == "KILL_SESSION"
            enabled = demo_mode or bool(config.get("enable_kill_session" if is_kill else "enable_cancel_sql", False))
            supported = demo_mode or (is_kill and enabled)
            execute_ready = (
                operator_ready
                and confirmation_valid
                and preview.get("risk") != RiskLevel.BLOCKED.value
                and not preview.get("stale")
                and supported
            )
            validate_col, execute_col = st.columns(2)
            if validate_col.button("Validate confirmation", key="assistant_validate_confirmation"):
                if not confirmation_valid:
                    record_audit({
                        "profile": profile.value,
                        "database_name": identity.get("database_name"),
                        "tool": "execute_kill_session" if is_kill else "execute_cancel_sql",
                        "intent": "confirmation validation",
                        "target_sid": target.get("sid"),
                        "target_serial": target.get("serial_number"),
                        "target_instance": target.get("instance_id"),
                        "risk": preview.get("risk"),
                        "confirmation_received": bool(typed and acknowledged),
                        "execution_attempted": False,
                        "execution_result": "CONFIRMATION_REJECTED",
                        "sanitized_error_code": "CONFIRMATION_BLOCKED",
                        "demo_mode": demo_mode,
                    }, retention_days=int(config.get("audit_retention_days", 180)))
                    st.error(confirmation_message)
                else:
                    st.success("Typed confirmation matches. The target will still be revalidated before execution.")
            button_label = "Simulate action" if demo_mode else "Execute kill session" if is_kill else "Cancel SQL (prepare only)"
            if preview.get("risk") != RiskLevel.BLOCKED.value and execute_col.button(
                button_label,
                key="assistant_execute_action",
                type="primary",
                disabled=not execute_ready,
            ):
                if demo_mode:
                    result = execute_demo_action(
                        preview["action"], profile,
                        {key: target[key] for key in ("sid", "serial_number", "instance_id")},
                        preview, typed, acknowledged, st.session_state, config,
                    )
                elif is_kill:
                    operator_profile = _profile_store().get(AccountProfile.OPERATOR.value, {})
                    audit_event = {
                        "profile": profile.value,
                        "database_name": active_identity.get("database_name"),
                        "database_unique_name": active_identity.get("database_unique_name"),
                        "service_name": active_identity.get("service_name"),
                        "instance_name": active_identity.get("instance_name"),
                        "oracle_username": operator_profile.get("username"),
                        "tool": "execute_kill_session",
                        "intent": "EXECUTE_KILL_SESSION",
                        "target_sid": target.get("sid"),
                        "target_serial": target.get("serial_number"),
                        "target_instance": target.get("instance_id"),
                        "target_username": target.get("username"),
                        "target_sql_id": target.get("sql_id"),
                        "risk": preview.get("risk"),
                        "confirmation_received": True,
                        "execution_attempted": False,
                        "execution_result": "PENDING",
                        "demo_mode": False,
                        "before_state_summary": f"{target.get('status')} session previewed",
                    }
                    try:
                        audit_id = record_audit(
                            audit_event,
                            retention_days=int(config.get("audit_retention_days", 180)),
                        )
                    except Exception:
                        result = ToolResult(
                            False,
                            "Local audit storage is unavailable. The Operator action was not submitted.",
                            safety_level="BLOCKED",
                        )
                    else:
                        result = execute_operator_kill(
                            operator_profile, preview, active_identity, typed, acknowledged, config,
                        ) if operator_profile.get("connected") else ToolResult(False, "Operation requires the Operator profile.", safety_level="BLOCKED")
                        error_match = re.search(r"ORA-\d{4,5}|DPY-\d{4,5}", result.warning or "")
                        execution_attempted = bool((result.data or {}).get("execution_attempted"))
                        audit_changes = {
                            "execution_attempted": execution_attempted,
                            "execution_result": "SUCCESS" if result.ok else "FAILED" if execution_attempted else "BLOCKED",
                            "sanitized_error_code": (result.data or {}).get("sanitized_error_code") or (error_match.group(0) if error_match else None),
                            "duration_seconds": result.duration_seconds,
                            "after_state_summary": result.message,
                        }
                        try:
                            audit_updated = update_audit_event(audit_id, audit_changes)
                        except Exception:
                            audit_updated = False
                        if audit_updated:
                            result = ToolResult(
                                **{
                                    **result.__dict__,
                                    "message": f"{result.message} Audit ID: {audit_id}",
                                }
                            )
                        else:
                            result = ToolResult(
                                **{
                                    **result.__dict__,
                                    "message": f"{result.message} Initial audit record: {audit_id}. Outcome update failed; review local audit storage.",
                                }
                            )
                else:
                    result = ToolResult(False, "Cancel SQL is prepare-only until Oracle-version-specific syntax is validated. No kill-session fallback is available.", safety_level="BLOCKED")
                st.session_state["assistant_action_result"] = result.message
                st.session_state.pop("assistant_action_preview", None)
                st.session_state["assistant_preview_confirmation_ready"] = False
                st.session_state.pop("assistant_typed_confirmation", None)
                st.session_state.pop("assistant_action_acknowledgement", None)
                st.rerun()
            if preview.get("risk") == RiskLevel.BLOCKED.value:
                st.error("Blocked risk. No execute control is available.")
            elif not demo_mode and not enabled:
                st.caption("Real privileged actions are disabled by local configuration and require an application restart after an authorized configuration change.")
            elif not demo_mode and not is_kill:
                st.caption("Cancel SQL has no real execution path until Oracle-version compatibility is reviewed.")
            if not confirmation_valid:
                st.caption(confirmation_message)


def render_assistant_page(demo_mode: bool, active_database_identity: Mapping[str, Any], assistant_config: Mapping[str, Any]) -> None:
    initialize_state()
    if not assistant_config.get("enabled", True):
        st.warning("The local DBA Assistant is disabled in config.yaml.")
        return
    st.title("ORACLE DBA ASSISTANT // LOCAL CONTROL MODE")
    st.caption("Deterministic local rules · no LLM, cloud, or external AI service")
    selected = st.selectbox(
        "Active account profile",
        list(AccountProfile),
        key="assistant_selected_profile",
        format_func=lambda item: PROFILE_LABELS[item],
        on_change=_profile_changed,
    )
    selected, connected, profile_identity, profile_details = _active_profile_state(demo_mode, active_database_identity)
    st.badge(PROFILE_LABELS[selected], color=PROFILE_COLORS[selected], width="stretch")
    st.caption("Current profile is selected only; changing it does not connect or copy credentials.")
    if selected is AccountProfile.OPERATOR:
        st.warning("Operator profile exposes only registered actions. It does not grant unrestricted administrative SQL.")
    mode_label = "DEMO · SYNTHETIC" if demo_mode else "REAL"
    connection_label = "SIMULATED READY" if demo_mode else "TESTED / READY" if connected else "DISCONNECTED"
    metrics = st.columns(5)
    metrics[0].metric("Database", active_database_identity.get("database_name", "Unavailable"))
    metrics[1].metric("Service", active_database_identity.get("service_name", "Unavailable"))
    metrics[2].metric("Instance", active_database_identity.get("instance_name", "Unavailable"))
    metrics[3].metric("Mode", mode_label)
    metrics[4].metric("Connection", connection_label)
    st.caption(f"Profile: {PROFILE_LABELS[selected]} · Last request: {st.session_state.get('assistant_last_request', 'Not yet')} · Current tool safety level: {st.session_state.get('assistant_safety_level', 'READ ONLY')}")
    if selected is AccountProfile.OPERATOR:
        st.caption("Privileged credentials are session-only. Use an audited dedicated operator account; never SYS or SYSTEM.")
    shortcuts = [
        command
        for command in get_help_commands(assistant_config, demo_mode)
        if command["quick_start"] and command["try_command"]
    ][:4]
    with st.container(horizontal=True):
        for command in shortcuts:
            st.button(
                command["display_name"],
                key=f"assistant_shortcut_{command['tool_name']}",
                on_click=queue_assistant_command,
                args=(command["try_command"],),
            )
    if demo_mode and st.button("RESET DEMO STATE", key="assistant_reset_demo_state"):
        reset_demo_state(st.session_state)
        st.session_state.pop("assistant_action_result", None)
        st.session_state.pop("assistant_typed_confirmation", None)
        st.session_state.pop("assistant_action_acknowledgement", None)
        st.session_state["assistant_preview_confirmation_ready"] = False
        st.rerun()
    if st.session_state.get("assistant_action_result"):
        st.success(st.session_state.pop("assistant_action_result"))

    chat_tab, sql_lab_tab = st.tabs(["Assistant chat", "SQL Lab"])
    with chat_tab:
        _render_chat(selected, connected, profile_identity, profile_details, active_database_identity, demo_mode, assistant_config)
    with sql_lab_tab:
        _render_sql_lab(selected, connected, profile_identity, active_database_identity, demo_mode, assistant_config)

    _render_action_preview(demo_mode, active_database_identity, assistant_config)


def render_audit_history(retention_days: int = 180) -> None:
    st.title("DBA Assistant Audit History")
    st.caption("Local, append-only through the normal UI. Passwords, full SQL text, bind values, query result sets, and chat messages are not included.")
    st.caption(f"Retention: {retention_days} days. Only events older than this period are pruned when a new event is recorded.")
    events = list_audit_events(limit=500)
    if not events:
        st.info("No Assistant audit events have been recorded yet.")
        return
    frame = pd.DataFrame(events)
    st.dataframe(frame, hide_index=True, width="stretch", alt="Local DBA Assistant audit events")
    confirmed = st.checkbox("I confirm export of the displayed audit metadata.", key="audit_export_confirmed")
    if confirmed:
        st.download_button(
            "Export audit history as CSV",
            data=audit_events_csv(events).encode("utf-8"),
            file_name="oracle_dba_assistant_audit.csv",
            mime="text/csv",
            key="audit_export_csv",
        )


def render_settings_page(demo_mode: bool, active_database_identity: Mapping[str, Any]) -> None:
    render_profile_settings(demo_mode, active_database_identity)