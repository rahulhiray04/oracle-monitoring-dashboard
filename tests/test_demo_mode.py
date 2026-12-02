import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from mock_data import collect_demo_metrics
from monitoring.database_monitor import QUERY_REGISTRY


class DemoModeTests(unittest.TestCase):
    def test_demo_snapshot_matches_registry_and_uses_synthetic_identity(self):
        batch = collect_demo_metrics({"top_sql_limit": 10, "recent_alert_limit": 50})
        self.assertTrue(batch["demo_mode"])
        self.assertTrue(batch["synthetic"])
        self.assertFalse(batch["connection_ok"])
        self.assertEqual(set(batch["metrics"]), set(QUERY_REGISTRY))
        self.assertTrue(all(result["ok"] and result["synthetic"] for result in batch["metrics"].values()))
        identity = batch["metrics"]["database_info"]["data"]
        self.assertEqual(identity["database_name"], "DEMO_ORCL")
        self.assertEqual(identity["service_name"], "DEMOPDB1")
        self.assertEqual(identity["instance_name"], "DEMO_ORCL1")
        self.assertEqual(identity["hostname"], "demo-db.local")

    def test_launch_demo_renders_every_page_without_calling_oracle(self):
        app_path = Path(__file__).resolve().parents[1] / "app.py"
        app = AppTest.from_file(str(app_path))
        app.session_state["form_connection_name"] = "Unsubmitted connection"
        app.session_state["form_host"] = "private.example.invalid"
        app.session_state["form_service_name"] = "UNSUBMITTED"
        app.session_state["form_username"] = "unsubmitted_user"
        app.session_state["form_password"] = "DemoTransitionSecret"
        with patch(
            "monitoring.database_monitor.collect_metrics",
            side_effect=AssertionError("The Oracle collector must not run in demo mode."),
        ) as live_collector:
            app.run(timeout=20)
            app.button(key="launch_demo_mode").click().run(timeout=20)
            self.assertFalse(app.exception, [str(item.value) for item in app.exception])
            self.assertTrue(app.session_state["demo_mode"])
            self.assertFalse(app.session_state["connected"])
            self.assertNotIn("connection_details", app.session_state)
            self.assertNotIn("form_password", app.session_state)
            self.assertNotIn("DemoTransitionSecret", str(app.session_state))

            for page in ("Overview", "Performance", "Storage", "Sessions", "Locks", "Alerts", "Diagnostics"):
                with self.subTest(page=page):
                    app.radio(key="active_page").set_value(page).run(timeout=20)
                    self.assertFalse(app.exception, [str(item.value) for item in app.exception])
                    self.assertTrue(
                        any(
                            "DEMO MODE" in str(item.value)
                            and "SYNTHETIC DATA" in str(item.value)
                            and "NOT CONNECTED TO ORACLE" in str(item.value)
                            for item in app.warning
                        )
                    )
            live_collector.assert_not_called()

            app.button(key="exit_demo_mode").click().run(timeout=20)
            self.assertFalse(app.session_state["demo_mode"])
            self.assertFalse(app.session_state["connected"])
            self.assertNotIn("metrics_snapshot", app.session_state)
            self.assertTrue(any("Oracle Database Connection" in str(item.value) for item in app.title))

    def test_real_connect_still_validates_and_disables_demo_mode(self):
        app_path = Path(__file__).resolve().parents[1] / "app.py"
        app = AppTest.from_file(str(app_path))
        app.run(timeout=20)
        app.text_input(key="form_connection_name").set_value("QA Oracle")
        app.text_input(key="form_host").set_value("oracle.example.invalid")
        app.text_input(key="form_service_name").set_value("QA_PDB")
        app.text_input(key="form_username").set_value("dashboard_monitor")
        app.text_input(key="form_password").set_value("TestOnlyPassword")
        app.number_input(key="form_port").set_value(1521)
        metrics = {
            "metrics": {
                name: {
                    "ok": False,
                    "data": None,
                    "error": "Unavailable in test",
                    "expected_views": item["views"],
                    "duration_seconds": 0.0,
                }
                for name, item in QUERY_REGISTRY.items()
            },
            "connection_ok": True,
            "duration_seconds": 0.01,
            "refreshed_at": "test snapshot",
        }
        with (
            patch(
                "db.connection.test_connection",
                return_value={
                    "ok": True,
                    "database_name": "QA_DB",
                    "service_name": "QA_PDB",
                    "instance_name": "QA_DB1",
                },
            ) as test_connection,
            patch("monitoring.database_monitor.collect_metrics", return_value=metrics),
        ):
            app.form_submit_button[1].click().run(timeout=20)
        self.assertFalse(app.exception, [str(item.value) for item in app.exception])
        test_connection.assert_called_once()
        self.assertTrue(app.session_state["connected"])
        self.assertFalse(app.session_state["demo_mode"])
        self.assertEqual(app.session_state["connection_details"]["host"], "oracle.example.invalid")


if __name__ == "__main__":
    unittest.main()