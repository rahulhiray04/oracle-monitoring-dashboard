from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st


def result_frame(result: dict[str, Any]) -> pd.DataFrame:
	if not result.get("ok") or not isinstance(result.get("data"), pd.DataFrame):
		return pd.DataFrame()
	return result["data"]


def grant_review_hint(view: str) -> str:
	qualified_view = f"SYS.{view.replace('$', '_$')}" if "$" in view else f"SYS.{view}"
	return f"GRANT SELECT ON {qualified_view} TO dashboard_monitor;"


def render_unavailable(label: str, result: dict[str, Any]) -> None:
	detail = result.get("error") or "No data was returned."
	st.warning(f"{label} unavailable. {detail}")
	views = result.get("expected_views", [])
	if result.get("permission_problem") and views:
		with st.expander(f"Access required for {label}"):
			st.caption("Ask a DBA to review the minimum SELECT privilege for the view in use:")
			for view in views:
				st.code(grant_review_hint(view), language="sql")


def render_table(label: str, result: dict[str, Any], alt: str | None = None) -> pd.DataFrame:
	if not result.get("ok"):
		render_unavailable(label, result)
		return pd.DataFrame()
	frame = result_frame(result)
	if frame.empty:
		st.info(f"No {label.lower()} found.")
		return frame
	display_frame = frame.rename(columns=lambda column: str(column).replace("_", " ").title())
	column_config = {}
	for column in frame.columns:
		display_name = str(column).replace("_", " ").title()
		if column.endswith("_percent"):
			column_config[display_name] = st.column_config.NumberColumn(display_name, format="%.1f%%")
		elif column.endswith("_mb"):
			column_config[display_name] = st.column_config.NumberColumn(display_name, format="%.2f MB")
		elif column.endswith("_seconds") or column.endswith("_seconds_wait"):
			column_config[display_name] = st.column_config.NumberColumn(display_name, format="%.0f s")
	st.dataframe(
		display_frame,
		hide_index=True,
		width="stretch",
		column_config=column_config,
		alt=alt or label,
	)
	return frame


def status_for_percent(value: Any, warning: float, critical: float) -> str:
	try:
		percent = float(value)
	except (TypeError, ValueError):
		return "unavailable"
	if percent >= critical:
		return "critical"
	if percent >= warning:
		return "warning"
	return "healthy"


def format_duration(seconds: Any) -> str:
	try:
		total_seconds = max(0, int(float(seconds)))
	except (TypeError, ValueError):
		return "Unavailable"
	days, remainder = divmod(total_seconds, 86400)
	hours, remainder = divmod(remainder, 3600)
	minutes, seconds_left = divmod(remainder, 60)
	if days:
		return f"{days}d {hours}h {minutes}m"
	if hours:
		return f"{hours}h {minutes}m"
	if minutes:
		return f"{minutes}m {seconds_left}s"
	return f"{seconds_left}s"


def format_megabytes(value: Any) -> str:
	try:
		megabytes = float(value)
	except (TypeError, ValueError):
		return "Unavailable"
	if megabytes >= 1024:
		return f"{megabytes / 1024:.2f} GB"
	return f"{megabytes:.2f} MB"
