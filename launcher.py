import os
import sys
import time
import socket
import threading
import webbrowser
from pathlib import Path

from streamlit.web import cli as stcli


HOST = os.environ.get("ORACLE_MONITORING_HOST", "127.0.0.1")
PORT = int(os.environ.get("ORACLE_MONITORING_PORT", "8501"))


def resource_path(relative_path: str) -> Path:
    """Return resource path for normal Python and PyInstaller."""
    if getattr(sys, "frozen", False):
        base_path = Path(sys._MEIPASS)
    else:
        base_path = Path(__file__).resolve().parent

    return base_path / relative_path


def is_port_open(host: str, port: int) -> bool:
    """Check whether the local Streamlit port is already open."""
    try:
        with socket.create_connection((host, port), timeout=1):
            return True
    except OSError:
        return False


def open_browser_when_ready():
    """Wait for Streamlit and then open the dashboard."""
    url = f"http://{HOST}:{PORT}"

    for _ in range(30):
        if is_port_open(HOST, PORT):
            webbrowser.open(url)
            return

        time.sleep(1)


def main():
    app_path = resource_path("app.py")

    if not app_path.exists():
        raise FileNotFoundError(
            f"Application file not found: {app_path}"
        )

    # If the application is already running, just open it.
    if is_port_open(HOST, PORT):
        webbrowser.open(f"http://{HOST}:{PORT}")
        return

    browser_thread = threading.Thread(
        target=open_browser_when_ready,
        daemon=True,
    )
    browser_thread.start()

    sys.argv = [
        "streamlit",
        "run",
        str(app_path),
        "--global.developmentMode=false",
        f"--server.address={HOST}",
        f"--server.port={PORT}",
        "--server.headless=true",
        "--browser.gatherUsageStats=false",
    ]

    stcli.main()


if __name__ == "__main__":
    main()