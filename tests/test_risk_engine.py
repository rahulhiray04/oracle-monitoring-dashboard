import unittest

from assistant.models import RiskLevel
from assistant.risk_engine import assess_session_risk


class RiskEngineTests(unittest.TestCase):
    def target(self, **updates):
        value = {"sid": 4, "serial_number": 9, "instance_id": 1, "username": "APP_USER", "session_type": "USER", "program": "JDBC Thin Client", "module": "orders", "status": "INACTIVE", "transaction_active": False, "blocking_sessions": 0}
        value.update(updates)
        return value

    def test_protected_and_own_sessions_are_blocked(self):
        for user in ("SYS", "SYSTEM", "DBSNMP"):
            with self.subTest(user=user):
                self.assertIs(assess_session_risk(self.target(username=user))["risk"], RiskLevel.BLOCKED)
        self.assertIs(assess_session_risk(self.target(session_type="BACKGROUND"))["risk"], RiskLevel.BLOCKED)
        self.assertIs(assess_session_risk(self.target(), is_own_connection=True)["risk"], RiskLevel.BLOCKED)
        self.assertIs(assess_session_risk(self.target(serial_number=None))["risk"], RiskLevel.BLOCKED)
        self.assertIs(assess_session_risk(self.target(instance_id=None), is_rac=True)["risk"], RiskLevel.BLOCKED)

    def test_active_transaction_parallel_and_many_blockers_are_high(self):
        self.assertIs(assess_session_risk(self.target(transaction_active=True))["risk"], RiskLevel.HIGH)
        self.assertIs(assess_session_risk(self.target(program="P000", transaction_active=False))["risk"], RiskLevel.HIGH)
        self.assertIs(assess_session_risk(self.target(blocking_sessions=3, transaction_active=False))["risk"], RiskLevel.HIGH)

    def test_active_or_single_blocked_session_is_medium(self):
        self.assertIs(assess_session_risk(self.target(status="ACTIVE", transaction_active=False))["risk"], RiskLevel.MEDIUM)
        self.assertIs(assess_session_risk(self.target(blocking_sessions=1, transaction_active=False))["risk"], RiskLevel.MEDIUM)

    def test_inactive_test_session_can_be_low(self):
        self.assertIs(assess_session_risk(self.target())["risk"], RiskLevel.LOW)


if __name__ == "__main__":
    unittest.main()