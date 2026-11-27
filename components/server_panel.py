from typing import Any

import streamlit as st

from monitoring.linux_monitor import get_dashboard_host_metrics


def render_server_panel() -> None:
	"""Render optional local dashboard-host data with an explicit scope label."""
	with st.expander("Dashboard host metrics (not Oracle database server metrics)"):
		metrics: dict[str, Any] = get_dashboard_host_metrics()
		st.caption(metrics["label"])
		first, second, third = st.columns(3)
		first.metric("Host CPU", f"{metrics['cpu_percent']:.1f}%")
		second.metric("Host memory", f"{metrics['memory_percent']:.1f}%")
		third.metric("Host disk", f"{metrics['disk_percent']:.1f}%")
		if metrics["load_average"] is not None:
			st.caption("Load average: " + ", ".join(f"{value:.2f}" for value in metrics["load_average"]))
