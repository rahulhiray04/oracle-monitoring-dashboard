import os
from pathlib import Path
from typing import Any

import psutil


def get_dashboard_host_metrics() -> dict[str, Any]:
	"""Return metrics for the machine running Streamlit, never the Oracle host."""
	root = Path.home().anchor or "/"
	memory = psutil.virtual_memory()
	disk = psutil.disk_usage(root)
	try:
		load_average = os.getloadavg()
	except (AttributeError, OSError):
		load_average = None
	return {
		"label": "Dashboard host metrics - not Oracle database server metrics",
		"cpu_percent": psutil.cpu_percent(interval=None),
		"memory_percent": memory.percent,
		"disk_percent": disk.percent,
		"load_average": load_average,
	}
