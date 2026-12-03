import unittest

from assistant.confirmation import create_preview, validate_confirmation
from assistant.models import RiskLevel


class ConfirmationTests(unittest.TestCase):
    def setUp(self):
        self.target = {"sid": 412, "serial_number": 19827, "instance_id": 1, "username": "APP_USER"}
        self.preview = create_preview("KILL_SESSION", self.target, {"database_name": "DB1", "service_name": "PDB1"}, RiskLevel.MEDIUM, 60)

    def test_exact_identity_and_case_insensitive_keyword(self):
        self.assertTrue(validate_confirmation(self.preview, " kill 412,19827,@1 ", True, now=self.preview["created_at"] + 1)[0])

    def test_wrong_sid_serial_instance_and_acknowledgement_are_rejected(self):
        for text in ("KILL 413,19827,@1", "KILL 412,19828,@1", "KILL 412,19827,@2"):
            with self.subTest(text=text):
                self.assertFalse(validate_confirmation(self.preview, text, True, now=self.preview["created_at"] + 1)[0])
        self.assertFalse(validate_confirmation(self.preview, self.preview["confirmation_text"], False, now=self.preview["created_at"] + 1)[0])

    def test_expired_and_stale_preview_are_rejected(self):
        self.assertFalse(validate_confirmation(self.preview, self.preview["confirmation_text"], True, now=self.preview["expires_at"])[0])
        stale = {**self.preview, "stale": True}
        self.assertFalse(validate_confirmation(stale, stale["confirmation_text"], True, now=stale["created_at"] + 1)[0])
        self.assertFalse(validate_confirmation(self.preview, self.preview["confirmation_text"], True, target_refreshed=False)[0])

    def test_cancel_confirmation_is_a_distinct_exact_phrase(self):
        preview = create_preview("CANCEL_SQL", self.target, {"database_name": "DB1", "service_name": "PDB1"}, RiskLevel.MEDIUM)
        self.assertTrue(validate_confirmation(preview, "cancel sql 412,19827,@1", True, now=preview["created_at"] + 1)[0])
        self.assertFalse(validate_confirmation(preview, "KILL 412,19827,@1", True, now=preview["created_at"] + 1)[0])


if __name__ == "__main__":
    unittest.main()