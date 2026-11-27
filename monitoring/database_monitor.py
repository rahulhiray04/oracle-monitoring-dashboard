import re
import time
from pathlib import Path
from collections.abc import Mapping
from typing import Any

import pandas as pd
import yaml

from db.connection import (
	create_connection,
	get_oracle_error_code,
	sanitize_oracle_error,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
QUERY_DIRECTORY = PROJECT_ROOT / "db" / "queries"
CONFIG_PATH = PROJECT_ROOT / "config" / "config.yaml"

DEFAULT_CONFIG: dict[str, Any] = {
	"refresh_seconds": 30,
	"tablespace_warning_percent": 80.0,
	"tablespace_critical_percent": 90.0,
	"long_running_query_seconds": 60,
	"top_sql_limit": 10,
	"recent_alert_limit": 50,
	"scheduler_failure_hours": 24,
}

QUERY_REGISTRY: dict[str, dict[str, Any]] = {
	"database_info": {"file": "database_info.sql", "shape": "record", "views": ["V$DATABASE", "V$INSTANCE", "GV$INSTANCE"]},
	"overview_metrics": {"file": "overview_metrics.sql", "shape": "record", "views": ["GV$SESSION", "DBA_OBJECTS", "DBA_SCHEDULER_JOB_RUN_DETAILS", "GV$RESOURCE_LIMIT", "GV$SYSMETRIC"]},
	"active_sessions": {"file": "active_sessions.sql", "shape": "table", "views": ["GV$SESSION"]},
	"blocking_sessions": {"file": "blocking_sessions.sql", "shape": "table", "views": ["GV$SESSION"]},
	"long_running_queries": {"file": "long_running_queries.sql", "shape": "table", "views": ["GV$SESSION", "GV$SQL"]},
	"tablespace_usage": {"file": "tablespace_usage.sql", "shape": "table", "views": ["DBA_TABLESPACE_USAGE_METRICS", "DBA_TABLESPACES", "DBA_DATA_FILES"]},
	"temp_usage": {"file": "temp_usage.sql", "shape": "table", "views": ["V$TEMP_SPACE_HEADER", "DBA_TABLESPACES"]},
	"undo_usage": {"file": "undo_usage.sql", "shape": "table", "views": ["DBA_UNDO_EXTENTS", "DBA_DATA_FILES", "DBA_TABLESPACES"]},
	"resource_limits": {"file": "resource_limits.sql", "shape": "table", "views": ["GV$RESOURCE_LIMIT"]},
	"wait_events": {"file": "wait_events.sql", "shape": "table", "views": ["GV$SYSTEM_EVENT"]},
	"top_sql": {"file": "top_sql.sql", "shape": "table", "views": ["GV$SQLSTATS"]},
	"invalid_objects": {"file": "invalid_objects.sql", "shape": "table", "views": ["DBA_OBJECTS"]},
	"scheduler_failures": {"file": "scheduler_failures.sql", "shape": "table", "views": ["DBA_SCHEDULER_JOB_RUN_DETAILS"]},
	"recent_alerts": {"file": "recent_alerts.sql", "shape": "table", "views": ["V$DIAG_ALERT_EXT"]},
}

_ALLOWED_PARAMETERS: dict[str, set[str]] = {
	"overview_metrics": {"scheduler_failure_hours"},
	"long_running_queries": {"threshold_seconds"},
	"top_sql": {"top_n"},
	"scheduler_failures": {"hours"},
	"recent_alerts": {"hours", "limit"},
}
_FORBIDDEN_SQL = re.compile(
	r"\b(INSERT|UPDATE|DELETE|MERGE|CREATE|ALTER|DROP|TRUNCATE|GRANT|REVOKE|"
	r"BEGIN|DECLARE|COMMIT|ROLLBACK|CALL|EXECUTE|LOCK|FOR\s+UPDATE)\b",
	re.IGNORECASE,
)
_PERMISSION_CODES = {"ORA-00942", "ORA-01031"}


def load_config(path: str | Path = CONFIG_PATH) -> dict[str, Any]:
	"""Load supported settings, falling back safely for missing/invalid config."""
	values = DEFAULT_CONFIG.copy()
	warning = None
	try:
		with Path(path).open("r", encoding="utf-8") as config_file:
			document = yaml.safe_load(config_file) or {}
		if not isinstance(document, dict):
			raise ValueError("Configuration root must be a mapping.")
		application = document.get("application", {})
		thresholds = document.get("thresholds", {})
		tablespace = thresholds.get("tablespace", {}) if isinstance(thresholds, dict) else {}
		monitoring = document.get("monitoring", {})
		if not isinstance(application, dict) or not isinstance(monitoring, dict):
			raise ValueError("Configuration sections must be mappings.")
		values["refresh_seconds"] = int(application.get("refresh_seconds", values["refresh_seconds"]))
		values["tablespace_warning_percent"] = float(
			tablespace.get("warning", values["tablespace_warning_percent"])
		)
		values["tablespace_critical_percent"] = float(
			tablespace.get("critical", values["tablespace_critical_percent"])
		)
		for key in (
			"long_running_query_seconds",
			"top_sql_limit",
			"recent_alert_limit",
			"scheduler_failure_hours",
		):
			if key in monitoring:
				values[key] = int(monitoring[key])
		if "long_running_query_seconds" not in monitoring:
			legacy_minutes = thresholds.get("long_query_minutes", {})
			if isinstance(legacy_minutes, dict) and "warning" in legacy_minutes:
				values["long_running_query_seconds"] = int(legacy_minutes["warning"]) * 60
	except (OSError, UnicodeError, yaml.YAMLError, TypeError, ValueError, AttributeError):
		values = DEFAULT_CONFIG.copy()
		warning = "Configuration could not be loaded; safe built-in defaults are active."

	if values["refresh_seconds"] not in {15, 30, 60, 300}:
		values["refresh_seconds"] = DEFAULT_CONFIG["refresh_seconds"]
		warning = warning or "Invalid refresh interval; the 30-second default is active."
	warning_percent = values["tablespace_warning_percent"]
	critical_percent = values["tablespace_critical_percent"]
	if not (0 <= warning_percent < critical_percent <= 100):
		values["tablespace_warning_percent"] = DEFAULT_CONFIG["tablespace_warning_percent"]
		values["tablespace_critical_percent"] = DEFAULT_CONFIG["tablespace_critical_percent"]
		warning = warning or "Invalid tablespace thresholds; the 80/90 percent defaults are active."
	for key in ("long_running_query_seconds", "top_sql_limit", "recent_alert_limit", "scheduler_failure_hours"):
		if values[key] <= 0:
			values[key] = DEFAULT_CONFIG[key]
			warning = warning or "Invalid monitoring limit; safe built-in defaults are active."
	values["top_sql_limit"] = min(values["top_sql_limit"], 100)
	values["recent_alert_limit"] = min(values["recent_alert_limit"], 500)
	values["_warning"] = warning
	return values


def get_query_sql(query_name: str) -> str:
	"""Load only a registered query and reject anything except a read-only SELECT."""
	definition = QUERY_REGISTRY.get(query_name)
	if definition is None:
		raise ValueError("Unknown monitoring query.")
	query_path = (QUERY_DIRECTORY / definition["file"]).resolve()
	if query_path.parent != QUERY_DIRECTORY.resolve():
		raise ValueError("Invalid monitoring query path.")
	sql = query_path.read_text(encoding="utf-8").strip()
	if not re.match(r"^(?:SELECT|WITH)\b", sql, re.IGNORECASE) or ";" in sql or _FORBIDDEN_SQL.search(sql):
		raise ValueError("Registered monitoring query is not a read-only SELECT.")
	return sql


def _validate_parameters(query_name: str, parameters: Mapping[str, Any] | None) -> dict[str, Any]:
	supplied = dict(parameters or {})
	allowed = _ALLOWED_PARAMETERS.get(query_name, set())
	if set(supplied) - allowed:
		raise ValueError("Unsupported monitoring query parameters.")
	for value in supplied.values():
		if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
			raise ValueError("Monitoring query parameters must be positive numbers.")
	return supplied


def execute_query(
	connection: Any,
	query_name: str,
	parameters: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
	"""Execute a registered query and return one isolated metric result."""
	started = time.perf_counter()
	definition = QUERY_REGISTRY.get(query_name)
	cursor = None
	try:
		if definition is None:
			raise ValueError("Unknown monitoring query.")
		sql = get_query_sql(query_name)
		binds = _validate_parameters(query_name, parameters)
		cursor = connection.cursor()
		cursor.execute(sql, binds)
		columns = [str(column[0]).lower() for column in (cursor.description or [])]
		rows = cursor.fetchall()
		if definition["shape"] == "record":
			data: Any = dict(zip(columns, rows[0])) if rows else {}
		else:
			data = pd.DataFrame.from_records(rows, columns=columns)
		return {
			"ok": True,
			"data": data,
			"expected_views": definition["views"],
			"duration_seconds": time.perf_counter() - started,
		}
	except Exception as exception:
		code = get_oracle_error_code(exception)
		return {
			"ok": False,
			"data": None,
			"code": code,
			"error": sanitize_oracle_error(exception),
			"permission_problem": code in _PERMISSION_CODES,
			"expected_views": definition["views"] if definition else [],
			"duration_seconds": time.perf_counter() - started,
		}
	finally:
		if cursor is not None:
			try:
				cursor.close()
			except Exception:
				pass


def fetch_metric(
	connection_details: Mapping[str, Any],
	query_name: str,
	parameters: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
	"""Fetch one metric with a private short-lived connection."""
	connection = None
	try:
		connection = create_connection(
			host=str(connection_details["host"]),
			port=int(connection_details["port"]),
			service_name=str(connection_details["service_name"]),
			username=str(connection_details["username"]),
			password=str(connection_details["password"]),
		)
		return execute_query(connection, query_name, parameters)
	except Exception as exception:
		return {
			"ok": False,
			"data": None,
			"code": get_oracle_error_code(exception),
			"error": sanitize_oracle_error(exception),
			"permission_problem": False,
			"expected_views": QUERY_REGISTRY.get(query_name, {}).get("views", []),
			"duration_seconds": 0.0,
		}
	finally:
		if connection is not None:
			try:
				connection.close()
			except Exception:
				pass


def collect_metrics(
	connection_details: Mapping[str, Any],
	config: Mapping[str, Any],
) -> dict[str, Any]:
	"""Run the fixed metric batch on one connection; isolate individual query failures."""
	connection = None
	started = time.perf_counter()
	query_parameters = {
		"long_running_queries": {"threshold_seconds": int(config["long_running_query_seconds"])},
		"top_sql": {"top_n": int(config["top_sql_limit"])},
		"scheduler_failures": {"hours": int(config["scheduler_failure_hours"])},
		"recent_alerts": {
			"hours": int(config["scheduler_failure_hours"]),
			"limit": int(config["recent_alert_limit"]),
		},
	}
	results: dict[str, Any] = {}
	connection_ok = False
	try:
		connection = create_connection(
			host=str(connection_details["host"]),
			port=int(connection_details["port"]),
			service_name=str(connection_details["service_name"]),
			username=str(connection_details["username"]),
			password=str(connection_details["password"]),
		)
		connection_ok = True
		for query_name in QUERY_REGISTRY:
			results[query_name] = execute_query(
				connection,
				query_name,
				query_parameters.get(query_name),
			)
	except Exception as exception:
		error = sanitize_oracle_error(exception)
		code = get_oracle_error_code(exception)
		for query_name, definition in QUERY_REGISTRY.items():
			results.setdefault(
				query_name,
				{
					"ok": False,
					"data": None,
					"code": code,
					"error": error,
					"permission_problem": False,
					"expected_views": definition["views"],
					"duration_seconds": 0.0,
				},
			)
	finally:
		if connection is not None:
			try:
				connection.close()
			except Exception:
				pass
	return {
		"metrics": results,
		"connection_ok": connection_ok,
		"duration_seconds": time.perf_counter() - started,
		"refreshed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
	}
