import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from streamlit.testing.v1 import AppTest

from monitoring.database_monitor import DEFAULT_CONFIG, load_config


class ConfigTests(unittest.TestCase):
    def test_existing_config_loads_requested_defaults(self):
        config = load_config()
        self.assertEqual(config["refresh_seconds"], 30)
        self.assertEqual(config["long_running_query_seconds"], 60)
        self.assertEqual(config["top_sql_limit"], 10)
        self.assertEqual(config["recent_alert_limit"], 50)
        self.assertEqual(config["scheduler_failure_hours"], 24)

    def test_missing_config_uses_safe_defaults_and_warning(self):
        with TemporaryDirectory() as directory:
            config = load_config(Path(directory) / "missing.yaml")
        self.assertEqual(config["refresh_seconds"], DEFAULT_CONFIG["refresh_seconds"])
        self.assertTrue(config["_warning"])

    def test_malformed_config_discards_partial_values(self):
        with TemporaryDirectory() as directory:
            config_path = Path(directory) / "invalid.yaml"
            config_path.write_text("application:\n  refresh_seconds: 99\nthresholds: [", encoding="utf-8")
            config = load_config(config_path)
        self.assertEqual(config["refresh_seconds"], DEFAULT_CONFIG["refresh_seconds"])
        self.assertTrue(config["_warning"])

    def test_invalid_thresholds_fall_back_as_a_pair(self):
        with TemporaryDirectory() as directory:
            config_path = Path(directory) / "thresholds.yaml"
            config_path.write_text(
                "thresholds:\n  tablespace:\n    warning: 95\n    critical: 90\n",
                encoding="utf-8",
            )
            config = load_config(config_path)
        self.assertEqual(config["tablespace_warning_percent"], 80.0)
        self.assertEqual(config["tablespace_critical_percent"], 90.0)
        self.assertTrue(config["_warning"])

    def test_connection_page_renders_without_oracle(self):
        app_path = Path(__file__).resolve().parents[1] / "app.py"
        app = AppTest.from_file(str(app_path)).run(timeout=20)
        self.assertFalse(app.exception)
        self.assertTrue(any("Oracle Database Connection" in str(item.value) for item in app.title))
        self.assertTrue(any(item.label == "Password" for item in app.text_input))


if __name__ == "__main__":
    unittest.main()