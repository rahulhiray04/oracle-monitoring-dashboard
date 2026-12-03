from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.express as px
import streamlit as st

from components.database_panel import (
    format_duration,
    format_megabytes,
    grant_review_hint,
    render_table,
    render_unavailable,
    result_frame,
    status_for_percent,
)
from db.connection import test_connection, validate_port
from monitoring.database_monitor import QUERY_REGISTRY, collect_metrics, load_config
from mock_data import DEMO_IDENTITY, collect_demo_metrics
from assistant.ui import render_assistant_page, render_audit_history, render_settings_page
from assistant.help import render_assistant_help


st.set_page_config(page_title="Oracle Monitoring Dashboard", layout="wide")

CONFIG = load_config()
PAGES = (
    "Overview",
    "Performance",
    "Storage",
    "Sessions",
    "Locks",
    "Alerts",
    "Diagnostics",
    "DBA Assistant",
    "Assistant Help",
    "Settings",
    "Audit History",
)
FORM_KEYS = (
    "form_connection_name",
    "form_host",
    "form_port",
    "form_service_name",
    "form_username",
    "form_password",
)


def validate_connection_values(values: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    connection_name = str(values.get("connection_name", "")).strip()
    host = str(values.get("host", "")).strip()
    service_name = str(values.get("service_name", "")).strip()
    username = str(values.get("username", "")).strip()
    password = str(values.get("password", ""))
    try:
        port = validate_port(values.get("port"))
    except ValueError as exception:
        return None, str(exception)
    if not connection_name:
        return None, "Connection Name is required."
    if not host:
        return None, "Hostname or IP address is required."
    if not service_name:
        return None, "Service Name is required."
    if not username:
        return None, "Username is required."
    if not password:
        return None, "Password is required."
    return {
        "connection_name": connection_name,
        "host": host,
        "port": port,
        "service_name": service_name,
        "username": username,
        "password": password,
    }, None


def clear_form() -> None:
    for key in FORM_KEYS:
        st.session_state.pop(key, None)
    st.session_state.pop("last_connection_test", None)


def disconnect() -> None:
    for key in (
        "connected",
        "demo_mode",
        "connection_details",
        "connection_identity",
        "metrics_snapshot",
        "last_refresh",
        "last_successful_refresh",
        "last_demo_refresh",
        "refresh_duration",
        "assistant_profiles",
        "assistant_chat_history",
        "assistant_selected_profile",
        "assistant_action_preview",
        "assistant_preview_profile",
        "assistant_preview_tool",
        "assistant_demo_state",
        "assistant_last_request",
        "assistant_action_result",
        "assistant_sql_lab_text",
        "assistant_sql_lab_row_limit",
        "assistant_typed_confirmation",
        "assistant_action_acknowledgement",
        "assistant_preview_confirmation_ready",
        "assistant_safety_level",
    ):
        st.session_state.pop(key, None)
    for key in list(st.session_state.keys()):
        if key.startswith("assistant_profile_") or key.startswith("assistant_copy_"):
            st.session_state.pop(key, None)
    clear_form()


def launch_demo_mode() -> None:
    disconnect()
    st.session_state["connected"] = False
    st.session_state["demo_mode"] = True


def connection_page() -> None:
    st.title("Oracle Database Connection")
    st.caption("Connect using a read-only monitoring account. Credentials remain in this browser session only.")
    if CONFIG.get("_warning"):
        st.warning(CONFIG["_warning"])

    with st.container(border=True):
        with st.form("oracle_connection_form", clear_on_submit=False):
            st.subheader("Connection details")
            name = st.text_input("Connection Name", key=FORM_KEYS[0], placeholder="Development DB")
            host = st.text_input("Hostname or IP address", key=FORM_KEYS[1], placeholder="dbserver.company.net")
            port = st.number_input("Port", min_value=1, max_value=65535, value=1521, step=1, key=FORM_KEYS[2])
            service = st.text_input("Service Name", key=FORM_KEYS[3], placeholder="ORCLPDB1")
            username = st.text_input("Username", key=FORM_KEYS[4], placeholder="dashboard_monitor")
            password = st.text_input("Password", key=FORM_KEYS[5], type="password", placeholder="Enter database password")
            test_clicked = st.form_submit_button("Test Connection", icon=":material/lan:")
            connect_clicked = st.form_submit_button("Connect and Open Dashboard", type="primary", icon=":material/arrow_forward:")
            clear_clicked = st.form_submit_button("Clear", on_click=clear_form)

    left_rule, separator, right_rule = st.columns([1, 0.25, 1])
    with left_rule:
        st.divider()
    with separator:
        st.markdown("**OR**")
    with right_rule:
        st.divider()
    st.caption("Explore the monitoring dashboard using synthetic demonstration data. No Oracle database connection is required.")
    st.button(
        "Launch demo mode",
        key="launch_demo_mode",
        icon=":material/visibility:",
        width="stretch",
        on_click=launch_demo_mode,
    )
    if st.button("Assistant Help", key="open_assistant_help_without_connection", icon=":material/help:", width="stretch"):
        st.session_state["show_assistant_help_without_connection"] = True
        st.rerun()

    if clear_clicked:
        st.info("Connection fields cleared.")
    submitted = test_clicked or connect_clicked
    if submitted:
        details, validation_error = validate_connection_values({
            "connection_name": name,
            "host": host,
            "port": port,
            "service_name": service,
            "username": username,
            "password": password,
        })
        if validation_error:
            st.error(validation_error)
        else:
            with st.spinner("Testing Oracle connection..."):
                result = test_connection(details)
            st.session_state["last_connection_test"] = {
                key: value for key, value in result.items() if key != "password"
            }
            if result.get("ok"):
                st.success("Oracle connection successful.")
                first, second, third = st.columns(3)
                first.metric("Database name", result.get("database_name") or "Unavailable", border=True)
                second.metric("Service name", result.get("service_name") or "Unavailable", border=True)
                third.metric("Instance name", result.get("instance_name") or "Unavailable", border=True)
                if connect_clicked:
                    st.session_state["demo_mode"] = False
                    st.session_state["connection_details"] = details
                    st.session_state["connection_identity"] = {
                        "database_name": result.get("database_name"),
                        "service_name": result.get("service_name"),
                        "instance_name": result.get("instance_name"),
                    }
                    st.session_state["connected"] = True
                    st.rerun()
            else:
                st.error(result.get("error", "Oracle connection could not be completed."))

    if st.session_state.get("last_connection_test", {}).get("ok") and not submitted:
        st.caption("The last connection test succeeded. Submit again to retest or connect.")


def get_result(results: dict[str, Any], name: str) -> dict[str, Any]:
    return results.get(name, {"ok": False, "data": None, "error": "Metric has not been refreshed.", "expected_views": []})


def record_for(results: dict[str, Any], name: str) -> dict[str, Any]:
    result = get_result(results, name)
    data = result.get("data")
    return data if result.get("ok") and isinstance(data, dict) else {}


def metric_value(results: dict[str, Any], query: str, column: str, fallback: Any = "Unavailable") -> Any:
    record = record_for(results, query)
    value = record.get(column)
    return value if value is not None else fallback


def render_metric(label: str, value: Any, help_text: str | None = None) -> None:
    st.metric(label, value, help=help_text, border=True)


def dataframe_or_warning(results: dict[str, Any], query: str, label: str) -> pd.DataFrame:
    return render_table(label, get_result(results, query), alt=label)


def plot_bar(frame: pd.DataFrame, x: str, y: str, title: str, alt: str, color: str | None = None) -> None:
    if frame.empty or x not in frame or y not in frame:
        return
    figure = px.bar(
        frame,
        x=x,
        y=y,
        color=color,
        title=title,
        text_auto=".2s",
        color_discrete_map={"healthy": "#2E7D32", "warning": "#D18B00", "critical": "#C62828"},
    )
    figure.update_layout(margin={"t": 50, "b": 20, "l": 10, "r": 10}, legend_title_text="")
    st.plotly_chart(figure, width="stretch", alt=alt)


def count_or_unavailable(result: dict[str, Any]) -> int | str:
    return len(result_frame(result)) if result.get("ok") else "Unavailable"


def render_overview(
    results: dict[str, Any],
    connection_identity: dict[str, Any],
    connection_ok: bool,
    demo_mode: bool = False,
) -> None:
    st.title("Overview")
    info = record_for(results, "database_info")
    overview = record_for(results, "overview_metrics")
    identity = {**connection_identity, **info}
    if demo_mode:
        st.info("Connection Status: DEMO · synthetic monitoring data")
    elif connection_ok:
        st.success("Database UP · connection established for this refresh")
    else:
        st.error("Database DOWN or unreachable · latest monitoring refresh could not connect")

    active_result = get_result(results, "active_sessions")
    blocking_result = get_result(results, "blocking_sessions")
    invalid_result = get_result(results, "invalid_objects")
    scheduler_result = get_result(results, "scheduler_failures")
    active_count = overview.get("active_sessions")
    if active_count is None:
        active_count = count_or_unavailable(active_result)
    blocked_count = overview.get("blocked_sessions")
    if blocked_count is None:
        blocked_count = count_or_unavailable(blocking_result)
    invalid_frame = result_frame(invalid_result)
    invalid_count = int(invalid_frame["invalid_object_count"].sum()) if invalid_result.get("ok") and not invalid_frame.empty else (0 if invalid_result.get("ok") else "Unavailable")
    tablespace_result = get_result(results, "tablespace_usage")
    tablespace_frame = result_frame(tablespace_result)
    warning_percent = CONFIG["tablespace_warning_percent"]
    critical_percent = CONFIG["tablespace_critical_percent"]
    warning_count = "Unavailable"
    critical_count = "Unavailable"
    if tablespace_result.get("ok"):
        statuses = tablespace_frame.get("used_percent", pd.Series(dtype=float)).map(
            lambda value: status_for_percent(value, warning_percent, critical_percent)
        )
        warning_count = int((statuses == "warning").sum())
        critical_count = int((statuses == "critical").sum())

    metrics = [
        ("Database name", identity.get("database_name") or "Unavailable"),
        ("Oracle version", identity.get("oracle_version") or "Unavailable"),
        ("Instance", identity.get("instance_name") or "Unavailable"),
        ("Hostname", identity.get("hostname") or "Unavailable"),
        ("Uptime", format_duration(identity.get("uptime_seconds"))),
        ("Active sessions", active_count),
        ("Blocking sessions", blocked_count),
        ("Oracle host CPU", f"{overview['oracle_host_cpu_percent']:.1f}%" if isinstance(overview.get("oracle_host_cpu_percent"), (int, float)) else "Unavailable"),
        ("Tablespaces warning", warning_count),
        ("Tablespaces critical", critical_count),
        ("Invalid objects", invalid_count),
        ("Failed recent jobs", count_or_unavailable(scheduler_result)),
        ("Open mode", identity.get("open_mode") or "Unavailable"),
    ]
    for offset in range(0, len(metrics), 4):
        columns = st.columns(4)
        for column, (label, value) in zip(columns, metrics[offset:offset + 4]):
            with column:
                render_metric(label, value)

    if not get_result(results, "database_info").get("ok"):
        render_unavailable("Database identity details", get_result(results, "database_info"))


def render_performance(results: dict[str, Any]) -> None:
    st.title("Performance")
    st.caption("Current database snapshot only. No historical time-series data is stored.")
    overview = record_for(results, "overview_metrics")
    first, second, third, fourth = st.columns(4)
    first.metric("Active sessions", overview.get("active_sessions", count_or_unavailable(get_result(results, "active_sessions"))), border=True)
    second.metric("Inactive sessions", overview.get("inactive_sessions", "Unavailable"), border=True)
    second_help = "Current resource usage relative to numeric Oracle limits. UNLIMITED values have no percentage."
    resource_result = get_result(results, "resource_limits")
    resources = result_frame(resource_result)
    sessions_util = overview.get("sessions_utilization_percent")
    processes_util = overview.get("processes_utilization_percent")
    third.metric("Sessions limit use", f"{sessions_util:.1f}%" if isinstance(sessions_util, (int, float)) else "Unavailable", help=second_help, border=True)
    fourth.metric("Processes limit use", f"{processes_util:.1f}%" if isinstance(processes_util, (int, float)) else "Unavailable", help=second_help, border=True)

    wait_result = get_result(results, "wait_events")
    top_sql_result = get_result(results, "top_sql")
    long_result = get_result(results, "long_running_queries")
    waits = result_frame(wait_result)
    top_sql = result_frame(top_sql_result)
    if not resource_result.get("ok"):
        render_unavailable("Resource limits", resource_result)
    elif not resources.empty:
        numeric_resources = resources.dropna(subset=["utilization_percent"])
        plot_bar(numeric_resources.head(12), "resource_name", "utilization_percent", "Resource utilization", "Oracle resource utilization percentage")
    if not wait_result.get("ok"):
        render_unavailable("Top non-idle wait events", wait_result)
    else:
        plot_bar(waits.head(10), "event", "total_wait_seconds", "Top non-idle wait events (snapshot totals)", "Oracle non-idle wait event time in seconds", "wait_class")
    if not top_sql_result.get("ok"):
        render_unavailable("Top SQL", top_sql_result)
    else:
        plot_bar(top_sql.head(10), "sql_id", "elapsed_seconds", "Top SQL by elapsed time", "Top Oracle SQL statements by accumulated elapsed seconds")
    st.subheader("Long-running SQL")
    dataframe_or_warning(results, "long_running_queries", "Long-running SQL")
    st.subheader("Top wait events")
    dataframe_or_warning(results, "wait_events", "Top wait events")
    st.subheader("Top SQL")
    dataframe_or_warning(results, "top_sql", "Top SQL")


def render_storage(results: dict[str, Any]) -> None:
    st.title("Storage")
    st.caption(f"Thresholds: green below {CONFIG['tablespace_warning_percent']:.0f}%, amber from warning to below critical, red at or above {CONFIG['tablespace_critical_percent']:.0f}%.")
    tablespace_result = get_result(results, "tablespace_usage")
    tablespaces = result_frame(tablespace_result)
    if not tablespace_result.get("ok"):
        render_unavailable("Permanent tablespace utilization", tablespace_result)
    elif not tablespaces.empty:
        view = tablespaces.copy()
        view["status"] = view["used_percent"].map(
            lambda value: status_for_percent(value, CONFIG["tablespace_warning_percent"], CONFIG["tablespace_critical_percent"])
        )
        plot_bar(view, "tablespace_name", "used_percent", "Permanent tablespace utilization", "Permanent tablespace used percentage", "status")
        render_table("Permanent tablespace usage", {"ok": True, "data": view}, alt="Permanent tablespace usage with warning status")
    else:
        st.info("No permanent tablespaces were returned.")

    col_temp, col_undo = st.columns(2)
    with col_temp:
        st.subheader("TEMP utilization")
        temp_result = get_result(results, "temp_usage")
        temp = result_frame(temp_result)
        if not temp_result.get("ok"):
            render_unavailable("TEMP utilization", temp_result)
        elif temp.empty:
            st.info("No temporary tablespaces were returned.")
        else:
            render_table("TEMP utilization", {"ok": True, "data": temp}, alt="Temporary tablespace used, free, and total megabytes")
            plot_bar(temp, "temporary_tablespace", "used_percent", "TEMP used percentage", "Temporary tablespace utilization percentage")
    with col_undo:
        st.subheader("UNDO utilization")
        undo_result = get_result(results, "undo_usage")
        undo = result_frame(undo_result)
        if not undo_result.get("ok"):
            render_unavailable("UNDO utilization", undo_result)
        elif undo.empty:
            st.info("No UNDO tablespaces were returned.")
        else:
            render_table("UNDO utilization", {"ok": True, "data": undo}, alt="Undo tablespace used and allocated megabytes")
            plot_bar(undo, "undo_tablespace", "used_percent", "UNDO used percentage", "Undo tablespace utilization percentage")


def render_sessions(results: dict[str, Any]) -> None:
    st.title("Sessions")
    result = get_result(results, "active_sessions")
    frame = result_frame(result)
    if not result.get("ok"):
        render_unavailable("Active sessions", result)
    elif frame.empty:
        st.info("No active user sessions were returned.")
    else:
        filtered = frame.copy()
        filters = st.columns(4)
        filter_columns = (("Username", "username"), ("Machine", "machine"), ("Program", "program"), ("SQL ID", "sql_id"))
        for column, (label, field) in zip(filters, filter_columns):
            with column:
                value = st.text_input(label, key=f"session_filter_{field}", persist_state="session")
            if value and field in filtered:
                filtered = filtered[filtered[field].astype(str).str.contains(value.strip(), case=False, na=False)]
        render_table("Active sessions", {"ok": True, "data": filtered}, alt="Filtered active Oracle user sessions")
    st.subheader("Long-running sessions")
    dataframe_or_warning(results, "long_running_queries", "Long-running sessions")


def render_locks(results: dict[str, Any]) -> None:
    st.title("Locks")
    result = get_result(results, "blocking_sessions")
    frame = result_frame(result)
    if not result.get("ok"):
        render_unavailable("Blocking sessions", result)
    elif frame.empty:
        st.success("No blocking sessions detected.")
    else:
        st.error(f"{len(frame)} blocked session(s) detected. Review the blocker mapping; session termination is not available here.")
        st.dataframe(frame, hide_index=True, width="stretch", alt="Blocked and blocking Oracle sessions with wait duration and SQL ID")


def render_alerts(results: dict[str, Any]) -> None:
    st.title("Alerts")
    blockers = get_result(results, "blocking_sessions")
    if blockers.get("ok") and not result_frame(blockers).empty:
        st.error(f"Blocking warning: {len(result_frame(blockers))} session(s) are blocked.")
    elif not blockers.get("ok"):
        render_unavailable("Blocking-session alert", blockers)
    tablespaces = get_result(results, "tablespace_usage")
    if tablespaces.get("ok"):
        frame = result_frame(tablespaces)
        if not frame.empty:
            critical = frame[frame["used_percent"] >= CONFIG["tablespace_critical_percent"]]
            warning = frame[(frame["used_percent"] >= CONFIG["tablespace_warning_percent"]) & (frame["used_percent"] < CONFIG["tablespace_critical_percent"])]
            if not critical.empty:
                st.error(f"Critical tablespaces: {', '.join(critical['tablespace_name'].astype(str))}")
            if not warning.empty:
                st.warning(f"Tablespaces approaching capacity: {', '.join(warning['tablespace_name'].astype(str))}")
    else:
        render_unavailable("Tablespace alert check", tablespaces)
    st.subheader("Recent Oracle alert log")
    dataframe_or_warning(results, "recent_alerts", "Recent Oracle alert messages")
    st.subheader("Scheduler failures")
    dataframe_or_warning(results, "scheduler_failures", "Recent Scheduler failures")


def render_diagnostics(results: dict[str, Any], batch: dict[str, Any], demo_mode: bool = False) -> None:
    st.title("Diagnostics")
    if demo_mode:
        st.info("Synthetic demonstration results only. Oracle views were not queried.")
    else:
        st.caption("Required SELECT grants are suggestions for DBA review only. The app never executes grants.")
    diagnostic_rows = []
    metrics = batch.get("metrics", results)
    for name in QUERY_REGISTRY:
        result = metrics.get(name, {})
        views = result.get("expected_views", QUERY_REGISTRY[name]["views"])
        grants = "\n".join(grant_review_hint(view) for view in views)
        diagnostic_rows.append({
            "metric": name,
            "status": "Synthetic" if demo_mode and result.get("ok") else "Available" if result.get("ok") else "Unavailable",
            "duration_seconds": round(float(result.get("duration_seconds", 0)), 3),
            "expected_views": ", ".join(views),
            "sanitized_error": result.get("error", ""),
            "DBA review grant example": grants,
        })
    st.dataframe(pd.DataFrame(diagnostic_rows), hide_index=True, width="stretch", alt="Per-query Oracle monitoring diagnostics and required views")
    st.metric("Refresh duration", f"{batch.get('duration_seconds', 0):.2f} seconds", border=True)
    st.caption(f"Last refresh: {st.session_state.get('last_refresh', 'Not refreshed yet')}")
    st.caption(f"Last successful refresh: {st.session_state.get('last_successful_refresh', 'None yet')}")


def render_dashboard() -> None:
    demo_mode = bool(st.session_state.get("demo_mode", False))
    if demo_mode:
        connection_details = {
            "connection_name": "Synthetic demonstration",
            "host": DEMO_IDENTITY["hostname"],
            "port": 1521,
            "service_name": DEMO_IDENTITY["service_name"],
            "username": "DEMO_USER",
        }
        connection_identity = {
            **DEMO_IDENTITY,
        }
        with st.container(border=True):
            banner_text, banner_tag = st.columns([4, 1])
            with banner_text:
                st.warning("DEMO MODE • SYNTHETIC DATA • NOT CONNECTED TO ORACLE")
            with banner_tag:
                st.badge("SYNTHETIC ONLY", color="blue", width="stretch")
    else:
        connection_details = st.session_state["connection_details"]
        connection_identity = st.session_state.get("connection_identity", {})
    st.session_state.setdefault("refresh_interval", CONFIG["refresh_seconds"])
    st.session_state.setdefault("auto_refresh", True)
    with st.sidebar:
        st.title("Oracle Monitoring")
        st.badge(
            "Connection Status: DEMO" if demo_mode else "Connection Status: CONNECTED",
            icon=":material/visibility:" if demo_mode else ":material/check_circle:",
            color="orange" if demo_mode else "green",
            width="stretch",
        )
        st.caption(f"{connection_details['connection_name']} · {connection_details['host']}:{connection_details['port']}")
        st.caption(f"Database: {connection_identity.get('database_name') or 'Checking...'}")
        st.selectbox("Refresh interval", (15, 30, 60, 300), key="refresh_interval", format_func=lambda value: f"{value} seconds")
        st.toggle("Auto refresh", key="auto_refresh")
        if st.button("Refresh now", icon=":material/refresh:", width="stretch"):
            st.rerun()
        refresh_label = "Last demo snapshot" if demo_mode else "Last successful refresh"
        refresh_key = "last_demo_refresh" if demo_mode else "last_successful_refresh"
        st.caption(f"{refresh_label}: {st.session_state.get(refresh_key, 'Not yet')}")
        page = st.radio("Page", PAGES, key="active_page")
        exit_label = "Exit demo mode" if demo_mode else "Change database"
        exit_key = "exit_demo_mode" if demo_mode else "change_database"
        if st.button(exit_label, icon=":material/swap_horiz:", width="stretch", key=exit_key):
            disconnect()
            st.rerun()
        if not demo_mode and st.button("Disconnect", icon=":material/link_off:", width="stretch", key="disconnect_dashboard"):
            disconnect()
            st.rerun()
        if CONFIG.get("_warning"):
            st.warning(CONFIG["_warning"])

    run_every = f"{st.session_state['refresh_interval']}s" if st.session_state["auto_refresh"] else None

    @st.fragment(run_every=run_every, key="oracle_dashboard_refresh")
    def dashboard_content() -> None:
        if demo_mode:
            batch = collect_demo_metrics(CONFIG)
        else:
            with st.spinner("Refreshing Oracle metrics..."):
                batch = collect_metrics(connection_details, CONFIG)
        results = batch["metrics"]
        st.session_state["metrics_snapshot"] = results
        st.session_state["last_refresh"] = batch["refreshed_at"]
        st.session_state["refresh_duration"] = batch["duration_seconds"]
        if demo_mode:
            st.session_state["last_demo_refresh"] = batch["refreshed_at"]
        elif batch.get("connection_ok") or any(result.get("ok") for result in results.values()):
            st.session_state["last_successful_refresh"] = batch["refreshed_at"]
        identity_result = results.get("database_info", {})
        if identity_result.get("ok") and identity_result.get("data"):
            st.session_state["connection_identity"] = {
                **connection_identity,
                **identity_result["data"],
            }
        if page == "Overview":
            render_overview(
                results,
                st.session_state.get("connection_identity", connection_identity),
                batch.get("connection_ok", False),
                demo_mode,
            )
        elif page == "Performance":
            render_performance(results)
        elif page == "Storage":
            render_storage(results)
        elif page == "Sessions":
            render_sessions(results)
        elif page == "Locks":
            render_locks(results)
        elif page == "Alerts":
            render_alerts(results)
        elif page == "Diagnostics":
            render_diagnostics(results, batch, demo_mode)
        elif page == "DBA Assistant":
            render_assistant_page(
                demo_mode,
                st.session_state.get("connection_identity", connection_identity),
                CONFIG.get("assistant", {}),
            )
        elif page == "Assistant Help":
            render_assistant_help(CONFIG.get("assistant", {}), demo_mode)
        elif page == "Settings":
            render_settings_page(
                demo_mode,
                st.session_state.get("connection_identity", connection_identity),
            )
        else:
            render_audit_history(int(CONFIG.get("assistant", {}).get("audit_retention_days", 180)))

    dashboard_content()


st.session_state.setdefault("connected", False)
st.session_state.setdefault("demo_mode", False)
if st.session_state["demo_mode"]:
    render_dashboard()
elif st.session_state["connected"] and st.session_state.get("connection_details"):
    render_dashboard()
elif st.session_state.get("show_assistant_help_without_connection"):
    render_assistant_help(CONFIG.get("assistant", {}), demo_mode=False)
    if st.button("Return to database connection", key="return_to_connection"):
        st.session_state["show_assistant_help_without_connection"] = False
        st.rerun()
else:
    connection_page()