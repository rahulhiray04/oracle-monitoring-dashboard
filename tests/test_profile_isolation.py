import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest
from unittest.mock import Mock, patch

from assistant.models import AccountProfile
from assistant.tool_executor import create_profile_connection


_SETTINGS_SCRIPT = """
from assistant.ui import render_profile_settings
render_profile_settings(False, {"database_name": "DB1", "service_name": "PDB1"})
"""


class ProfileIsolationTests(unittest.TestCase):
    def test_profile_connections_are_tagged_and_use_only_their_own_credentials(self):
        profiles = {
            AccountProfile.MONITORING: {"host":"db","port":1521,"service_name":"PDB1","username":"monitor","password":"monitor-only"},
            AccountProfile.SQL_LAB: {"host":"db","port":1521,"service_name":"PDB1","username":"sql_lab","password":"sql-lab-only"},
            AccountProfile.OPERATOR: {"host":"db","port":1521,"service_name":"PDB1","username":"operator","password":"operator-only"},
        }
        with patch("assistant.tool_executor.create_connection", side_effect=[Mock(), Mock(), Mock()]) as create:
            for profile, details in profiles.items():
                create_profile_connection(profile, details)
        calls = create.call_args_list
        self.assertEqual([call.kwargs["action"] for call in calls], ["MONITORING", "SQL_LAB", "OPERATOR"])
        self.assertEqual([call.kwargs["username"] for call in calls], ["monitor", "sql_lab", "operator"])
        self.assertEqual([call.kwargs["password"] for call in calls], ["monitor-only", "sql-lab-only", "operator-only"])
        with self.assertRaises(ValueError):
            create_profile_connection("OPERATOR", profiles[AccountProfile.OPERATOR])

    def test_address_copy_never_copies_credentials(self):
        app = AppTest.from_string(_SETTINGS_SCRIPT)
        app.session_state["assistant_profiles"] = {
            "MONITORING": {
                "profile_name": "Monitoring",
                "host": "db.internal.invalid",
                "port": 1521,
                "service_name": "PDB1",
                "username": "monitor_user",
                "password": "NeverCopyMonitoringPassword",
                "connected": True,
                "database_identity": {"database_name": "DB1", "service_name": "PDB1"},
            }
        }
        app.session_state["assistant_copy_source"] = "MONITORING"
        app.session_state["assistant_copy_target"] = "SQL_LAB"
        app.run(timeout=20)
        app.button(key="copy_profile_address").click().run(timeout=20)
        target = app.session_state["assistant_profiles"]["SQL_LAB"]
        self.assertEqual(target["host"], "db.internal.invalid")
        self.assertEqual(target["port"], 1521)
        self.assertEqual(target["service_name"], "PDB1")
        self.assertNotIn("username", target)
        self.assertNotIn("password", target)
        self.assertEqual(app.session_state["assistant_profiles"]["MONITORING"]["password"], "NeverCopyMonitoringPassword")
        self.assertNotIn("NeverCopyMonitoringPassword", str(target))
        self.assertFalse(target["connected"])

    def test_testing_sql_lab_does_not_connect_other_profiles(self):
        app = AppTest.from_string(_SETTINGS_SCRIPT)
        prefix = "assistant_profile_sql_lab_"
        for field, value in {
            "profile_name": "Separate SQL Lab",
            "host": "db.internal.invalid",
            "port": 1521,
            "service_name": "PDB1",
            "username": "sql_lab_user",
            "password": "DistinctSqlLabPassword",
        }.items():
            app.session_state[prefix + field] = value
        app.run(timeout=20)
        with patch(
            "assistant.ui.test_profile_connection",
            return_value={
                "ok": True,
                "database_identity": {"database_name": "DB1", "service_name": "PDB1"},
                "tested_at": "2026-12-02T00:00:00+00:00",
            },
        ) as test_connection:
            app.form_submit_button(key="test_assistant_profile_SQL_LAB").click().run(timeout=20)
        self.assertFalse(app.exception, [str(item.value) for item in app.exception])
        test_connection.assert_called_once()
        profiles = app.session_state["assistant_profiles"]
        self.assertTrue(profiles["SQL_LAB"]["connected"])
        self.assertNotIn("MONITORING", profiles)
        self.assertNotIn("OPERATOR", profiles)
        self.assertEqual(profiles["SQL_LAB"]["password"], "DistinctSqlLabPassword")

    def test_operator_profile_rejects_sys_before_connection_attempt(self):
        app = AppTest.from_string(_SETTINGS_SCRIPT)
        prefix = "assistant_profile_operator_"
        for field, value in {
            "profile_name": "Operator",
            "host": "db.internal.invalid",
            "port": 1521,
            "service_name": "PDB1",
            "username": "SYS",
            "password": "NeverUseSysPassword",
        }.items():
            app.session_state[prefix + field] = value
        app.run(timeout=20)
        with patch("assistant.ui.test_profile_connection") as test_connection:
            app.form_submit_button(key="test_assistant_profile_OPERATOR").click().run(timeout=20)
        test_connection.assert_not_called()
        self.assertTrue(any("Do not use SYS or SYSTEM" in str(item.value) for item in app.error))

    def test_password_cannot_be_reused_across_profiles(self):
        app = AppTest.from_string(_SETTINGS_SCRIPT)
        app.session_state["assistant_profiles"] = {
            "MONITORING": {"username": "monitor", "password": "SharedProfilePassword", "connected": True}
        }
        prefix = "assistant_profile_sql_lab_"
        for field, value in {
            "profile_name": "SQL Lab",
            "host": "db.internal.invalid",
            "port": 1521,
            "service_name": "PDB1",
            "username": "sql_lab",
            "password": "SharedProfilePassword",
        }.items():
            app.session_state[prefix + field] = value
        app.run(timeout=20)
        with patch("assistant.ui.test_profile_connection") as test_connection:
            app.form_submit_button(key="test_assistant_profile_SQL_LAB").click().run(timeout=20)
        test_connection.assert_not_called()
        self.assertTrue(any("unique password" in str(item.value) for item in app.error))


if __name__ == "__main__":
    unittest.main()