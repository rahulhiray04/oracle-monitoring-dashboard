"""Synthetic, self-contained Oracle monitoring data for management demos."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pandas as pd

from monitoring.database_monitor import QUERY_REGISTRY


DEMO_IDENTITY = {
    "database_name": "DEMO_ORCL",
    "database_unique_name": "DEMO_ORCL",
    "service_name": "DEMOPDB1",
    "database_role": "PRIMARY",
    "open_mode": "READ WRITE",
    "log_mode": "ARCHIVELOG",
    "platform_name": "Synthetic Linux x86 64-bit",
    "instance_name": "DEMO_ORCL1",
    "instance_number": 1,
    "hostname": "demo-db.local",
    "oracle_version": "19.23.0.0.0",
    "rac_instance_count": 2,
    "rac_instances": "DEMO_ORCL1, DEMO_ORCL2",
}


def _result(name: str, data: Any, duration_seconds: float) -> dict[str, Any]:
    return {
        "ok": True,
        "data": data,
        "expected_views": QUERY_REGISTRY[name]["views"],
        "duration_seconds": duration_seconds,
        "synthetic": True,
    }


def collect_demo_metrics(config: dict[str, Any], demo_state: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return a coherent synthetic snapshot without opening an Oracle connection."""
    now = datetime.now().replace(microsecond=0)
    demo_state = demo_state or {}
    terminated_sessions = set(demo_state.get("terminated_sessions", []))
    cancelled_sessions = set(demo_state.get("cancelled_sessions", []))
    uptime_seconds = 42 * 24 * 60 * 60 + 8 * 60 * 60 + 17 * 60
    identity = {
        **DEMO_IDENTITY,
        "startup_time": now - timedelta(seconds=uptime_seconds),
        "uptime_seconds": uptime_seconds,
    }

    active_sessions = pd.DataFrame([
        {"instance_id": 1, "sid": 184, "serial_number": 39012, "username": "APP_USER", "status": "ACTIVE", "machine": "demo-app-01.local", "program": "orders-api", "module": "orders.read", "sql_id": "demo8a1b2c3d", "event": "db file sequential read", "wait_class": "User I/O", "logon_time": now - timedelta(hours=5), "last_call_elapsed_seconds": 14},
        {"instance_id": 1, "sid": 207, "serial_number": 61108, "username": "REPORT_USER", "status": "ACTIVE", "machine": "demo-report-01.local", "program": "report-worker", "module": "monthly.summary", "sql_id": "demo4e5f6a7b", "event": "SQL*Net message to client", "wait_class": "Network", "logon_time": now - timedelta(hours=2), "last_call_elapsed_seconds": 8},
        {"instance_id": 2, "sid": 319, "serial_number": 45103, "username": "BATCH_USER", "status": "ACTIVE", "machine": "demo-batch-02.local", "program": "batch-loader", "module": "inventory.sync", "sql_id": "democ8d9e0f1", "event": "direct path read", "wait_class": "User I/O", "logon_time": now - timedelta(hours=11), "last_call_elapsed_seconds": 126},
        {"instance_id": 1, "sid": 412, "serial_number": 19827, "username": "APP_USER", "status": "ACTIVE", "machine": "demo-app-02.local", "program": "orders-api", "module": "orders.write", "sql_id": "demo2a3b4c5d", "event": "enq: TX - row lock contention", "wait_class": "Application", "logon_time": now - timedelta(minutes=48), "last_call_elapsed_seconds": 94},
        {"instance_id": 2, "sid": 536, "serial_number": 90213, "username": "APP_USER", "status": "ACTIVE", "machine": "demo-app-01.local", "program": "orders-api", "module": "orders.read", "sql_id": "demo6e7f8a9b", "event": "db file scattered read", "wait_class": "User I/O", "logon_time": now - timedelta(minutes=31), "last_call_elapsed_seconds": 21},
        {"instance_id": 1, "sid": 617, "serial_number": 77742, "username": "REPORT_USER", "status": "ACTIVE", "machine": "demo-report-02.local", "program": "report-worker", "module": "finance.rollup", "sql_id": "democ1d2e3f4", "event": "CPU time", "wait_class": "CPU", "logon_time": now - timedelta(hours=1), "last_call_elapsed_seconds": 43},
    ])
    active_sessions["session_key"] = active_sessions.apply(
        lambda row: f"{row['instance_id']}:{row['sid']}:{row['serial_number']}", axis=1
    )
    active_sessions = active_sessions[~active_sessions["session_key"].isin(terminated_sessions)].copy()
    if cancelled_sessions:
        cancelled_mask = active_sessions["session_key"].isin(cancelled_sessions)
        active_sessions.loc[cancelled_mask, "status"] = "INACTIVE"
        active_sessions.loc[cancelled_mask, "event"] = "SQL CANCELLED (SIMULATION)"

    blocking_sessions = pd.DataFrame([
        {"blocked_instance": 1, "blocked_sid": 412, "blocked_serial_number": 19827, "blocked_username": "APP_USER", "blocking_instance": 2, "blocking_sid": 711, "wait_event": "enq: TX - row lock contention", "seconds_in_wait": 94, "sql_id": "demo2a3b4c5d"},
    ])
    if terminated_sessions:
        blocking_sessions = blocking_sessions[
            ~blocking_sessions.apply(
                lambda row: f"{row['blocked_instance']}:{row['blocked_sid']}:{row['blocked_serial_number']}" in terminated_sessions,
                axis=1,
            )
        ].copy()
    session_details = active_sessions.drop(columns=["session_key"], errors="ignore").copy()
    session_details["session_type"] = "USER"
    session_details["seconds_in_wait"] = session_details["last_call_elapsed_seconds"]
    session_details["elapsed_seconds"] = session_details["last_call_elapsed_seconds"]
    session_details["transaction_active"] = session_details["sid"].map(lambda sid: "YES" if sid == 412 else "NO")
    session_details["blocking_sessions"] = session_details["sid"].map(lambda sid: 2 if sid == 412 else 0)

    long_running = pd.DataFrame([
        {"instance_id": 2, "sid": 319, "serial_number": 45103, "username": "BATCH_USER", "sql_id": "democ8d9e0f1", "elapsed_seconds": 126, "event": "direct path read", "wait_class": "User I/O", "machine": "demo-batch-02.local", "program": "batch-loader", "sql_preview": "SELECT product_id, SUM(quantity) FROM synthetic_inventory GROUP BY product_id"},
        {"instance_id": 1, "sid": 412, "serial_number": 19827, "username": "APP_USER", "sql_id": "demo2a3b4c5d", "elapsed_seconds": 94, "event": "enq: TX - row lock contention", "wait_class": "Application", "machine": "demo-app-02.local", "program": "orders-api", "sql_preview": "UPDATE synthetic_orders SET status = :redacted WHERE order_id = :redacted"},
    ])

    tablespaces = pd.DataFrame([
        {"tablespace_name": "DEMO_APP_DATA", "used_mb": 18944.0, "allocated_mb": 24576.0, "maximum_mb": 32768.0, "used_percent": 77.0, "tablespace_status": "ONLINE", "contents": "PERMANENT", "bigfile": "YES", "calculation_basis": "Synthetic demonstration capacity"},
        {"tablespace_name": "DEMO_APP_INDEX", "used_mb": 11008.0, "allocated_mb": 12288.0, "maximum_mb": 16384.0, "used_percent": 89.0, "tablespace_status": "ONLINE", "contents": "PERMANENT", "bigfile": "NO", "calculation_basis": "Synthetic demonstration capacity"},
        {"tablespace_name": "DEMO_AUDIT", "used_mb": 9100.0, "allocated_mb": 10000.0, "maximum_mb": 10000.0, "used_percent": 91.0, "tablespace_status": "ONLINE", "contents": "PERMANENT", "bigfile": "NO", "calculation_basis": "Synthetic demonstration capacity"},
        {"tablespace_name": "DEMO_USERS", "used_mb": 1228.8, "allocated_mb": 8192.0, "maximum_mb": 16384.0, "used_percent": 15.0, "tablespace_status": "ONLINE", "contents": "PERMANENT", "bigfile": "NO", "calculation_basis": "Synthetic demonstration capacity"},
    ])

    temp_usage = pd.DataFrame([
        {"temporary_tablespace": "DEMO_TEMP", "used_mb": 6144.0, "free_mb": 10240.0, "total_mb": 16384.0, "used_percent": 37.5},
        {"temporary_tablespace": "DEMO_TEMP_BATCH", "used_mb": 3584.0, "free_mb": 4608.0, "total_mb": 8192.0, "used_percent": 43.75},
    ])

    undo_usage = pd.DataFrame([
        {"undo_tablespace": "DEMO_UNDO", "used_mb": 10240.0, "allocated_mb": 32768.0, "used_percent": 31.25, "calculation_basis": "Synthetic active and unexpired extents"},
    ])

    resource_limits = pd.DataFrame([
        {"instance_id": 1, "resource_name": "sessions", "current_utilization": 74, "max_utilization": 138, "initial_allocation": "500", "limit_value": "500", "utilization_percent": 14.8},
        {"instance_id": 2, "resource_name": "sessions", "current_utilization": 61, "max_utilization": 122, "initial_allocation": "500", "limit_value": "500", "utilization_percent": 12.2},
        {"instance_id": 1, "resource_name": "processes", "current_utilization": 118, "max_utilization": 191, "initial_allocation": "800", "limit_value": "800", "utilization_percent": 14.75},
        {"instance_id": 2, "resource_name": "processes", "current_utilization": 103, "max_utilization": 177, "initial_allocation": "800", "limit_value": "800", "utilization_percent": 12.875},
        {"instance_id": 1, "resource_name": "transactions", "current_utilization": 22, "max_utilization": 73, "initial_allocation": "UNLIMITED", "limit_value": "UNLIMITED", "utilization_percent": None},
    ])

    wait_events = pd.DataFrame([
        {"event": "db file sequential read", "wait_class": "User I/O", "total_waits": 184033, "total_wait_seconds": 928.4, "average_wait_ms": 5.05},
        {"event": "log file sync", "wait_class": "Commit", "total_waits": 58210, "total_wait_seconds": 436.2, "average_wait_ms": 7.49},
        {"event": "enq: TX - row lock contention", "wait_class": "Application", "total_waits": 148, "total_wait_seconds": 121.7, "average_wait_ms": 822.97},
        {"event": "direct path read", "wait_class": "User I/O", "total_waits": 32011, "total_wait_seconds": 88.6, "average_wait_ms": 2.77},
    ])

    top_sql = pd.DataFrame([
        {"sql_id": "demo8a1b2c3d", "executions": 84210, "elapsed_seconds": 1824.6, "cpu_seconds": 1044.2, "buffer_gets": 48122190, "disk_reads": 391220, "rows_processed": 1193400, "sql_preview": "SELECT order_id, status FROM synthetic_orders WHERE customer_id = :redacted"},
        {"sql_id": "democ8d9e0f1", "executions": 1820, "elapsed_seconds": 1433.1, "cpu_seconds": 812.4, "buffer_gets": 22019340, "disk_reads": 820120, "rows_processed": 2874300, "sql_preview": "SELECT product_id, SUM(quantity) FROM synthetic_inventory GROUP BY product_id"},
        {"sql_id": "demo4e5f6a7b", "executions": 740, "elapsed_seconds": 991.8, "cpu_seconds": 702.6, "buffer_gets": 13009220, "disk_reads": 210400, "rows_processed": 394200, "sql_preview": "SELECT month_key, SUM(net_amount) FROM synthetic_sales GROUP BY month_key"},
        {"sql_id": "demo2a3b4c5d", "executions": 12500, "elapsed_seconds": 710.3, "cpu_seconds": 244.1, "buffer_gets": 9180420, "disk_reads": 10120, "rows_processed": 12500, "sql_preview": "UPDATE synthetic_orders SET status = :redacted WHERE order_id = :redacted"},
    ])
    sql_details = top_sql.copy()
    sql_details.insert(0, "instance_id", [1, 2, 1, 1])
    cursor_plan = pd.DataFrame([
        {"plan_table_output": "Plan hash value: 1042809173"},
        {"plan_table_output": "| Id | Operation           | Name             | Rows | Cost |"},
        {"plan_table_output": "|  0 | SELECT STATEMENT    |                  |   42 |   18 |"},
        {"plan_table_output": "|  1 |  HASH JOIN          |                  |   42 |   18 |"},
        {"plan_table_output": "|  2 |   TABLE ACCESS FULL | SYNTHETIC_ORDERS |  120 |   11 |"},
        {"plan_table_output": "|  3 |   INDEX RANGE SCAN  | DEMO_CUSTOMER_IX |   42 |    4 |"},
        {"plan_table_output": "Predicate Information: illustrative synthetic predicates; no bind values."},
    ])
    query_eta = pd.DataFrame([
        {"instance_id": 2, "sid": 319, "serial_number": 45103, "opname": "Synthetic inventory aggregation", "sofar": 720, "totalwork": 1000, "units": "Blocks", "elapsed_seconds": 126, "time_remaining": 52, "start_time": now - timedelta(seconds=126), "last_update_time": now, "sql_id": "democ8d9e0f1", "progress_percent": 72.0, "data_age_seconds": 1.0},
    ])

    invalid_objects = pd.DataFrame([
        {"owner": "DEMO_APP", "object_type": "VIEW", "invalid_object_count": 7},
        {"owner": "DEMO_REPORT", "object_type": "PACKAGE BODY", "invalid_object_count": 5},
    ])

    scheduler_failures = pd.DataFrame([
        {"log_date": now - timedelta(hours=2), "owner": "DEMO_APP", "job_name": "DEMO_NIGHTLY_ROLLUP", "status": "FAILED", "error_number": 1, "run_duration": "0 00:04:18"},
        {"log_date": now - timedelta(hours=9), "owner": "DEMO_REPORT", "job_name": "DEMO_REFRESH_SUMMARY", "status": "FAILED", "error_number": 1, "run_duration": "0 00:00:42"},
    ])

    recent_alerts = pd.DataFrame([
        {"originating_timestamp": now - timedelta(minutes=8), "message_type": 3, "message_level": 16, "component_id": "DEMO_TABLESPACE", "message_preview": "Synthetic warning: DEMO_AUDIT tablespace reached 91 percent used."},
        {"originating_timestamp": now - timedelta(minutes=31), "message_type": 3, "message_level": 16, "component_id": "DEMO_SCHEDULER", "message_preview": "Synthetic error: DEMO_NIGHTLY_ROLLUP job failed during the demonstration window."},
        {"originating_timestamp": now - timedelta(hours=2), "message_type": 4, "message_level": 8, "component_id": "DEMO_INSTANCE", "message_preview": "Synthetic warning: instance DEMO_ORCL2 reports elevated I/O wait activity."},
    ])
    overview = {
        "active_sessions": max(0, 38 - len(terminated_sessions)),
        "inactive_sessions": 97 + len(cancelled_sessions),
        "blocked_sessions": 0 if "1:412:19827" in terminated_sessions else 1,
        "invalid_objects": 12,
        "failed_scheduler_jobs": 2,
        "current_sessions": 135,
        "sessions_limit": 1000,
        "sessions_utilization_percent": 13.5,
        "current_processes": 221,
        "processes_limit": 1600,
        "processes_utilization_percent": 13.81,
        "oracle_host_cpu_percent": 34.6,
    }

    data = {
        "database_info": identity,
        "overview_metrics": overview,
        "active_sessions": active_sessions.drop(columns=["session_key"], errors="ignore"),
        "blocking_sessions": blocking_sessions,
        "long_running_queries": long_running,
        "tablespace_usage": tablespaces,
        "temp_usage": temp_usage,
        "undo_usage": undo_usage,
        "resource_limits": resource_limits,
        "wait_events": wait_events,
        "top_sql": top_sql.head(int(config.get("top_sql_limit", 10))),
        "invalid_objects": invalid_objects,
        "scheduler_failures": scheduler_failures,
        "recent_alerts": recent_alerts.head(int(config.get("recent_alert_limit", 50))),
        "session_details": session_details,
        "sql_details": sql_details,
        "display_cursor_plan": cursor_plan,
        "query_eta": query_eta,
    }
    metrics = {
        name: _result(name, value, 0.002 + index * 0.0003)
        for index, (name, value) in enumerate(data.items())
    }
    refreshed_at = now.strftime("%Y-%m-%d %H:%M:%S")
    return {
        "metrics": metrics,
        "connection_ok": False,
        "duration_seconds": 0.04,
        "refreshed_at": refreshed_at,
        "demo_mode": True,
        "synthetic": True,
    }