import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from assistant.audit import audit_events_csv, list_audit_events, record_audit, update_audit_event


class AuditTests(unittest.TestCase):
    def test_event_is_recorded_without_password_sql_or_result_content(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "audit.db"
            audit_id = record_audit({
                "profile": "OPERATOR",
                "tool": "execute_kill_session",
                "intent": "EXECUTE_KILL_SESSION",
                "execution_result": "SIMULATED",
                "demo_mode": True,
                "password": "NeverStoreThis",
                "sql": "SELECT secret column",
                "query_result": "private rows",
            }, path)
            event = list_audit_events(path=path)[0]
        self.assertEqual(event["audit_id"], audit_id)
        self.assertEqual(event["execution_result"], "SIMULATED")
        self.assertEqual(event["demo_mode"], 1)
        self.assertNotIn("password", event)
        self.assertNotIn("sql", event)
        self.assertNotIn("query_result", event)
        self.assertNotIn("NeverStoreThis", str(event))

    def test_csv_export_uses_only_audit_fields(self):
        csv_text = audit_events_csv([{"audit_id": "1", "tool": "execute_kill_session", "password": "NeverStoreThis"}])
        self.assertIn("audit_id", csv_text)
        self.assertNotIn("password", csv_text)
        self.assertNotIn("NeverStoreThis", csv_text)

    def test_retention_prunes_only_expired_events(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "audit.db"
            expired = (datetime.now(timezone.utc) - timedelta(days=200)).isoformat()
            record_audit({
                "audit_id": "expired-event",
                "timestamp_utc": expired,
                "profile": "OPERATOR",
                "tool": "execute_kill_session",
                "execution_result": "SUCCESS",
            }, path, retention_days=180)
            record_audit({
                "audit_id": "current-event",
                "profile": "OPERATOR",
                "tool": "execute_kill_session",
                "execution_result": "SUCCESS",
            }, path, retention_days=180)
            events = list_audit_events(path=path)
        self.assertEqual([event["audit_id"] for event in events], ["current-event"])

    def test_action_audit_can_be_updated_with_only_safe_outcome_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "audit.db"
            audit_id = record_audit({
                "profile": "OPERATOR",
                "tool": "execute_kill_session",
                "intent": "EXECUTE_KILL_SESSION",
                "execution_result": "PENDING",
                "demo_mode": False,
            }, path)
            self.assertTrue(update_audit_event(audit_id, {
                "execution_result": "SUCCESS",
                "execution_attempted": True,
                "after_state_summary": "session marked for kill",
                "password": "NeverStoreThis",
            }, path))
            event = list_audit_events(path=path)[0]
        self.assertEqual(event["execution_result"], "SUCCESS")
        self.assertEqual(event["execution_attempted"], 1)
        self.assertNotIn("password", event)
        self.assertNotIn("NeverStoreThis", str(event))


if __name__ == "__main__":
    unittest.main()