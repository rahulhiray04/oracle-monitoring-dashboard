import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from assistant.demo_tools import execute_demo_action, reset_demo_state, run_demo_tool
from assistant.models import AccountProfile
from mock_data import collect_demo_metrics
from monitoring.database_monitor import load_config
from streamlit.testing.v1 import AppTest


class AssistantDemoTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config()["assistant"]
        self.state = {}
        self.parameters = {"sid": 412, "serial_number": 19827, "instance_id": 1}

    def test_demo_metrics_do_not_connect_or_execute_sql(self):
        with (
            patch("oracledb.connect", side_effect=AssertionError("Oracle connect called")) as connect,
        ):
            snapshot = collect_demo_metrics(self.config)
            result = run_demo_tool("get_active_sessions", AccountProfile.MONITORING, {}, self.state, self.config)
        self.assertTrue(snapshot["synthetic"])
        self.assertTrue(result.ok)
        connect.assert_not_called()

    def test_synthetic_kill_and_cancel_workflows_and_reset(self):
        with TemporaryDirectory() as directory:
            previous = os.environ.get("LOCALAPPDATA")
            os.environ["LOCALAPPDATA"] = directory
            try:
                prepared = run_demo_tool("prepare_kill_session", AccountProfile.MONITORING, self.parameters, self.state, self.config)
                self.assertIn("SIMULATION ONLY", prepared.message)
                kill = execute_demo_action("KILL_SESSION", AccountProfile.OPERATOR, self.parameters, prepared.data, prepared.data["confirmation_text"], True, self.state, self.config)
                self.assertTrue(kill.ok)
                self.assertIn("No Oracle command was executed", kill.message)
                self.assertEqual(self.state["assistant_demo_state"]["terminated_sessions"], ["1:412:19827"])

                reset_demo_state(self.state)
                cancel_params = {"sid": 319, "serial_number": 45103, "instance_id": 2}
                prepared_cancel = run_demo_tool("prepare_cancel_sql", AccountProfile.MONITORING, cancel_params, self.state, self.config)
                cancel = execute_demo_action("CANCEL_SQL", AccountProfile.OPERATOR, cancel_params, prepared_cancel.data, prepared_cancel.data["confirmation_text"], True, self.state, self.config)
                self.assertTrue(cancel.ok)
                self.assertEqual(self.state["assistant_demo_state"]["cancelled_sessions"], ["2:319:45103"])
                reset_demo_state(self.state)
                self.assertEqual(self.state["assistant_demo_state"], {"terminated_sessions": [], "cancelled_sessions": []})
            finally:
                if previous is None:
                    os.environ.pop("LOCALAPPDATA", None)
                else:
                    os.environ["LOCALAPPDATA"] = previous

    def test_operator_profile_required_for_simulated_execution(self):
        prepared = run_demo_tool("prepare_kill_session", AccountProfile.MONITORING, self.parameters, self.state, self.config)
        result = execute_demo_action("KILL_SESSION", AccountProfile.MONITORING, self.parameters, prepared.data, prepared.data["confirmation_text"], True, self.state, self.config)
        self.assertFalse(result.ok)
        self.assertEqual(result.message, "Operation requires the Operator profile.")

    def test_audit_failure_prevents_demo_state_mutation(self):
        prepared = run_demo_tool("prepare_kill_session", AccountProfile.MONITORING, self.parameters, self.state, self.config)
        with patch("assistant.demo_tools.record_audit", side_effect=OSError("audit store unavailable")):
            result = execute_demo_action(
                "KILL_SESSION",
                AccountProfile.OPERATOR,
                self.parameters,
                prepared.data,
                prepared.data["confirmation_text"],
                True,
                self.state,
                self.config,
            )
        self.assertFalse(result.ok)
        self.assertEqual(self.state.get("assistant_demo_state", {}).get("terminated_sessions", []), [])
        self.assertFalse(prepared.data["executed"])

    def test_complete_app_demo_chat_sql_lab_and_operator_simulation(self):
        app_path = Path(__file__).resolve().parents[1] / "app.py"
        app = AppTest.from_file(str(app_path))
        with TemporaryDirectory() as directory:
            previous = os.environ.get("LOCALAPPDATA")
            os.environ["LOCALAPPDATA"] = directory
            try:
                with (
                    patch("monitoring.database_monitor.collect_metrics", side_effect=AssertionError("Oracle monitoring query called in Demo Mode")) as collector,
                    patch("oracledb.connect", side_effect=AssertionError("Oracle connection opened in Demo Mode")) as connect,
                ):
                    app.run(timeout=20)
                    app.button(key="launch_demo_mode").click().run(timeout=20)
                    app.radio(key="active_page").set_value("DBA Assistant").run(timeout=20)
                    app.chat_input[0].set_value("show blockers").run(timeout=20)
                    self.assertFalse(app.exception, [str(item.value) for item in app.exception])
                    app.selectbox(key="assistant_selected_profile").set_value(AccountProfile.SQL_LAB).run(timeout=20)
                    app.text_area(key="assistant_sql_lab_text").set_value("SELECT order_id, status FROM synthetic_orders")
                    app.form_submit_button[0].click().run(timeout=20)
                    self.assertFalse(app.exception, [str(item.value) for item in app.exception])
                    self.assertTrue(app.download_button)
                    app.selectbox(key="assistant_selected_profile").set_value(AccountProfile.MONITORING).run(timeout=20)
                    app.chat_input[0].set_value("prepare kill session SID 412 serial 19827 instance 1").run(timeout=20)
                    self.assertEqual(app.session_state["assistant_action_preview"]["risk"], "HIGH")
                    app.selectbox(key="assistant_selected_profile").set_value(AccountProfile.OPERATOR).run(timeout=20)
                    self.assertNotIn("assistant_typed_confirmation", app.session_state)
                    app.button(key="assistant_continue_confirmation").click().run(timeout=20)
                    app.text_input(key="assistant_typed_confirmation").set_value("KILL 412,19827,@1").run(timeout=20)
                    app.checkbox(key="assistant_action_acknowledgement").check().run(timeout=20)
                    app.button(key="assistant_execute_action").click().run(timeout=20)
                    self.assertFalse(app.exception, [str(item.value) for item in app.exception])
                    self.assertEqual(app.session_state["assistant_demo_state"]["terminated_sessions"], ["1:412:19827"])
                    collector.assert_not_called()
                    connect.assert_not_called()
                from assistant.audit import list_audit_events
                events = list_audit_events()
                self.assertTrue(any(event["execution_result"] == "SIMULATED" and event["demo_mode"] == 1 for event in events))
            finally:
                if previous is None:
                    os.environ.pop("LOCALAPPDATA", None)
                else:
                    os.environ["LOCALAPPDATA"] = previous


if __name__ == "__main__":
    unittest.main()