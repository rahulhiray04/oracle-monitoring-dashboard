from types import MappingProxyType

from .models import AccountProfile, RiskLevel, ToolDefinition


PROFILE_DISPLAY_LABELS = MappingProxyType({
    AccountProfile.MONITORING: "MONITORING • READ ONLY",
    AccountProfile.SQL_LAB: "SQL LAB • RESTRICTED SELECT",
    AccountProfile.OPERATOR: "OPERATOR • PRIVILEGED ACTIONS",
})


_MONITORING = frozenset({AccountProfile.MONITORING, AccountProfile.OPERATOR})
_OPERATOR = frozenset({AccountProfile.OPERATOR})
_READ = RiskLevel.LOW
_PREPARE = RiskLevel.MEDIUM
_ACTION = RiskLevel.HIGH


_DEFINITIONS = {
    "get_database_health": ToolDefinition(
        "get_database_health", "Database and instance health snapshot", _MONITORING, True, _READ,
        display_name="Database health", category="DATABASE HEALTH",
        example_phrases=("Show database health", "Show health"),
        keywords=("health", "status", "instance", "uptime", "version"), quick_start=True,
        demo_behavior="synthetic health snapshot",
    ),
    "get_active_sessions": ToolDefinition(
        "get_active_sessions", "Active user sessions", _MONITORING, True, _READ,
        display_name="Active sessions", category="SESSIONS & LOCKS",
        example_phrases=("Show active sessions", "List sessions"),
        keywords=("sessions", "sid", "user", "machine", "program"), quick_start=True,
        demo_behavior="synthetic session list",
    ),
    "get_blocking_sessions": ToolDefinition(
        "get_blocking_sessions", "Blocked sessions and blockers", _MONITORING, True, _READ,
        display_name="Blocking sessions", category="SESSIONS & LOCKS",
        example_phrases=("Show blocking sessions", "Who is blocking?", "Show blockers", "Show blocking chain"),
        keywords=("blocking", "blockers", "locks", "wait", "chain"), quick_start=True,
        demo_behavior="synthetic blocker map",
    ),
    "get_session_details": ToolDefinition(
        "get_session_details", "One identified Oracle session", _MONITORING, True, _READ, ("sid",),
        display_name="Session details", category="SESSIONS & LOCKS",
        example_phrases=("Show session {demo_sid}",),
        keywords=("session", "sid", "serial", "instance", "wait", "transaction"), quick_start=True,
        demo_behavior="synthetic session detail",
    ),
    "get_sql_details": ToolDefinition(
        "get_sql_details", "SQL statistics and scrubbed text preview", _MONITORING, True, _READ, ("sql_id",),
        display_name="SQL details", category="SQL ANALYSIS",
        example_phrases=("Show SQL details for SQL ID {demo_sql_id}", "Show statistics for SQL ID {demo_sql_id}"),
        keywords=("sql", "sql id", "executions", "elapsed", "cpu", "buffer gets", "disk reads"), quick_start=True,
        demo_behavior="synthetic SQL statistics",
    ),
    "get_display_cursor_plan": ToolDefinition(
        "get_display_cursor_plan", "Existing cursor plan without bind values; SQL Lab is denied unless ownership can be established", _MONITORING, True, _READ, ("sql_id",),
        display_name="Existing cursor plan", category="SQL ANALYSIS",
        example_phrases=("Show execution plan for SQL ID {demo_sql_id}", "Show cursor plan for SQL ID {demo_sql_id}"),
        keywords=("plan", "execution plan", "cursor", "cost", "estimated rows"), quick_start=True,
        demo_behavior="synthetic cursor plan",
    ),
    "get_query_eta": ToolDefinition(
        "get_query_eta", "Oracle-reported long-operation progress", _MONITORING, True, _READ, ("sid", "serial_number", "instance_id"),
        display_name="Query completion estimate", category="PERFORMANCE & ETA",
        example_phrases=("Estimate completion time for SID {demo_eta_sid} serial {demo_eta_serial} instance {demo_eta_instance}",),
        keywords=("eta", "completion", "time remaining", "longops", "progress"), quick_start=True,
        demo_behavior="synthetic progress estimate",
    ),
    "get_tablespace_status": ToolDefinition(
        "get_tablespace_status", "Tablespace utilization snapshot", _MONITORING, True, _READ,
        display_name="Tablespace status", category="STORAGE",
        example_phrases=("Show tablespaces above 80 percent", "Show tablespace usage"),
        keywords=("tablespace", "storage", "used percent", "capacity", "temp", "undo"), quick_start=True,
        demo_behavior="synthetic tablespace status",
    ),
    "get_recent_alerts": ToolDefinition(
        "get_recent_alerts", "Recent Oracle diagnostic alert rows", _MONITORING, True, _READ,
        display_name="Recent Oracle errors and alerts", category="ALERTS & ERRORS",
        example_phrases=("Show recent Oracle errors", "Show recent alerts"),
        keywords=("errors", "alerts", "diagnostic", "scheduler failures", "warnings"), quick_start=True,
        demo_behavior="synthetic alert rows",
    ),
    "run_safe_select": ToolDefinition(
        "run_safe_select", "Validated SELECT through the separate SQL Lab account", frozenset({AccountProfile.SQL_LAB}), True, RiskLevel.MEDIUM, ("sql",),
        display_name="Run a controlled SELECT", category="SQL LAB",
        example_phrases=("SELECT order_id, status FROM approved_schema.orders",),
        keywords=("sql lab", "select", "query", "rows", "csv"),
        demo_behavior="simulated SELECT result", timeout_seconds=30, maximum_rows=1000,
    ),
    "prepare_kill_session": ToolDefinition(
        "prepare_kill_session", "Read-only target review and kill recommendation", frozenset({AccountProfile.MONITORING, AccountProfile.OPERATOR}), True, _PREPARE, ("sid", "serial_number", "instance_id"),
        display_name="Prepare kill session", category="OPERATOR ACTIONS",
        example_phrases=("Prepare kill session for SID {demo_sid} serial {demo_serial} instance {demo_instance}",),
        keywords=("kill", "terminate", "disconnect", "preview", "rollback"),
        demo_behavior="synthetic action preview", audit_required=True,
    ),
    "execute_kill_session": ToolDefinition(
        "execute_kill_session", "Kill a revalidated Oracle session", _OPERATOR, False, _ACTION, ("sid", "serial_number", "instance_id"),
        display_name="Confirm kill session from preview", category="OPERATOR ACTIONS",
        example_phrases=(), keywords=("typed confirmation", "operator", "revalidation"),
        preview_required=True, typed_confirmation_required=True, revalidation_required=True, audit_required=True,
        demo_behavior="simulation only", timeout_seconds=10, enabled_config_key="enable_kill_session",
    ),
    "prepare_cancel_sql": ToolDefinition(
        "prepare_cancel_sql", "Read-only target review and cancel recommendation", frozenset({AccountProfile.MONITORING, AccountProfile.OPERATOR}), True, _PREPARE, ("sid", "serial_number", "instance_id"),
        display_name="Prepare cancel SQL", category="OPERATOR ACTIONS",
        example_phrases=("Cancel SQL for SID {demo_sid} serial {demo_serial} instance {demo_instance}",),
        keywords=("cancel", "interrupt", "preview", "sql"),
        demo_behavior="synthetic action preview", audit_required=True,
    ),
    "execute_cancel_sql": ToolDefinition(
        "execute_cancel_sql", "Cancel SQL only where version compatibility is verified", _OPERATOR, False, _ACTION, ("sid", "serial_number", "instance_id"),
        display_name="Confirm cancel SQL from preview", category="OPERATOR ACTIONS",
        example_phrases=(), keywords=("typed confirmation", "operator", "version compatibility"),
        preview_required=True, typed_confirmation_required=True, revalidation_required=True, audit_required=True,
        demo_behavior="simulation only", timeout_seconds=10, enabled_config_key="enable_cancel_sql",
        available_in_real=False,
    ),
}

TOOL_REGISTRY = MappingProxyType(_DEFINITIONS)

INTENT_TO_TOOL = MappingProxyType({
    "DATABASE_HEALTH": "get_database_health",
    "ACTIVE_SESSIONS": "get_active_sessions",
    "BLOCKING_SESSIONS": "get_blocking_sessions",
    "SESSION_DETAILS": "get_session_details",
    "SQL_DETAILS": "get_sql_details",
    "DISPLAY_CURSOR_PLAN": "get_display_cursor_plan",
    "QUERY_ETA": "get_query_eta",
    "TABLESPACE_STATUS": "get_tablespace_status",
    "RECENT_ALERTS": "get_recent_alerts",
    "RUN_SAFE_SELECT": "run_safe_select",
    "PREPARE_KILL_SESSION": "prepare_kill_session",
    "EXECUTE_KILL_SESSION": "execute_kill_session",
    "PREPARE_CANCEL_SQL": "prepare_cancel_sql",
    "EXECUTE_CANCEL_SQL": "execute_cancel_sql",
})


def get_tool_definition(tool_name: str) -> ToolDefinition | None:
    return TOOL_REGISTRY.get(tool_name)