import unittest

from assistant.models import AccountProfile, ExecutionContext
from assistant.tool_executor import authorize_tool


def context(profile, *, connected=True, demo=False, identity=None):
    database = identity or {"database_name": "DB1", "service_name": "PDB1"}
    return ExecutionContext(profile, connected, demo, database, database, 1, 9999999999)


class PermissionMatrixTests(unittest.TestCase):
    def authorize(self, tool, profile, params=None, *, cfg=None, ctx=None, **kwargs):
        return authorize_tool(tool, profile, ctx or context(profile), params or {}, cfg or {}, **kwargs)

    def test_monitoring_cannot_run_sql_lab_or_action(self):
        ok, reason = self.authorize("run_safe_select", AccountProfile.MONITORING, {"sql": "SELECT 1 FROM dual"})
        self.assertFalse(ok)
        self.assertIn("not permitted", reason)
        ok, reason = self.authorize("execute_kill_session", AccountProfile.MONITORING, {"sid": 1, "serial_number": 2, "instance_id": 1})
        self.assertFalse(ok)
        self.assertEqual(reason, "Operation requires the Operator profile.")

    def test_sql_lab_cannot_execute_operator_action(self):
        ok, reason = self.authorize("execute_cancel_sql", AccountProfile.SQL_LAB, {"sid": 1, "serial_number": 2, "instance_id": 1})
        self.assertFalse(ok)
        self.assertEqual(reason, "Operation requires the Operator profile.")

    def test_operator_does_not_inherit_sql_lab_permission(self):
        ok, reason = self.authorize("run_safe_select", AccountProfile.OPERATOR, {"sql": "SELECT 1 FROM dual"})
        self.assertFalse(ok)
        self.assertIn("not permitted", reason)

    def test_unregistered_tool_profile_disconnect_identity_and_expiry_rejected(self):
        ok, _ = self.authorize("execute_anything", AccountProfile.OPERATOR)
        self.assertFalse(ok)
        ok, _ = self.authorize("get_active_sessions", AccountProfile.MONITORING, ctx=context(AccountProfile.MONITORING, connected=False))
        self.assertFalse(ok)
        different = ExecutionContext(AccountProfile.MONITORING, True, False, {"database_name": "OTHER", "service_name": "PDB1"}, {"database_name": "DB1", "service_name": "PDB1"}, 1, 9999999999)
        ok, _ = self.authorize("get_active_sessions", AccountProfile.MONITORING, ctx=different)
        self.assertFalse(ok)
        expired = ExecutionContext(AccountProfile.MONITORING, True, False, {"database_name": "DB1", "service_name": "PDB1"}, {"database_name": "DB1", "service_name": "PDB1"}, 1, 2)
        ok, _ = self.authorize("get_active_sessions", AccountProfile.MONITORING, ctx=expired, now=3)
        self.assertFalse(ok)

    def test_real_operator_kill_is_disabled_by_default(self):
        ok, reason = self.authorize("execute_kill_session", AccountProfile.OPERATOR, {"sid": 1, "serial_number": 2, "instance_id": 1})
        self.assertFalse(ok)
        self.assertIn("disabled", reason)


if __name__ == "__main__":
    unittest.main()